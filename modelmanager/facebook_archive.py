"""Bounded local ZIP and MHTML readers. The Facebook adapter keeps its original
origin and media-host rules. A separate offline reader can supply an origin
validator for user-selected media archives. No network calls or path extraction.
"""
from __future__ import annotations

import base64
import binascii
from email.parser import BytesHeaderParser
from io import BytesIO
import mmap
import os
from pathlib import Path
import re
import stat
import struct
import zipfile
import zlib

from .facebook_public import is_media_url, normalize_source
from .media import MAX_FILE

_MAX_ENTRIES = 2000
_MAX_CONTENTS = 256 * 1024 * 1024
_CHUNK = 256 * 1024
_VIDEO = {".mp4", ".mov", ".webm", ".m4v"}
_IMAGE = {".jpg", ".jpeg", ".webp", ".gif", ".png", ".avif", ".bmp", ".tif", ".tiff"}
_MIME = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp",
    "image/gif": ".gif", "image/avif": ".avif", "image/bmp": ".bmp", "image/tiff": ".tiff",
    "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
}
_LIMIT_MESSAGE = "More files may be available. Raise the limit or submit a smaller selection."


def _warn(warnings, message):
    if len(warnings) < 10 and message not in warnings:
        warnings.append(message)


def _item(data, suffix, index, source=""):
    video = suffix in _VIDEO
    return {"raw": data, "kind": "video" if video else "image", "filename": "media" + suffix,
            "title": f"Facebook {'video' if video else 'photo'} {index}", "source": source}


def _check_directory(handle, size):
    # ZipFile allocates one object per record before infolist() can enforce a limit.
    # Cap both the footer count and the number of bytes available for records.
    handle.seek(max(0, size - 65535 - 22 - 20))
    tail = handle.read()
    pos = tail.rfind(b"PK\x05\x06")
    if pos < 0 or pos + 22 > len(tail):
        raise ValueError("Invalid ZIP directory.")
    disk, start, local, count, length, offset, comment = struct.unpack_from("<4H2IH", tail, pos + 4)
    if (disk or start or local != count or pos + 22 + comment != len(tail)
            or offset + length != size - len(tail) + pos
            or pos >= 20 and tail[pos - 20:pos - 16] == b"PK\x06\x07"):
        raise ValueError("Use a single standard ZIP without ZIP64 or split volumes.")
    if count > _MAX_ENTRIES or length > 512 * 1024 or length < count * 46:
        raise ValueError("ZIP directory is too large or invalid. Split the export into smaller ZIPs.")
    return count


def _check_members(archive, count, size):
    if len(archive.infolist()) != count:
        raise ValueError("ZIP directory count does not match its entries.")
    total = compressed = 0
    end = archive.start_dir
    for info in sorted(archive.infolist(), key=lambda entry: entry.header_offset, reverse=True):
        # Even duplicate local offsets must fail before any member is opened.
        if info.header_offset < 0 or info.header_offset + 30 + info.compress_size > end:
            raise ValueError("Invalid or overlapping ZIP entries.")
        end = info.header_offset
        name = info.orig_filename
        mode = stat.S_IFMT(info.external_attr >> 16)
        if (mode not in (0, stat.S_IFREG, stat.S_IFDIR) or info.filename != name
                or not name or name.startswith("/") or "\\" in name or ".." in name.split("/")
                or re.match(r"[A-Za-z]:", name) or any(ord(c) < 32 for c in name)):
            raise ValueError("ZIP contains a link, special file or unsafe path.")
        if info.flag_bits & 0x41 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ValueError("Use a ZIP with stored or deflated files and no encryption.")
        total += info.file_size
        compressed += info.compress_size
        if (total > _MAX_CONTENTS or compressed > size or info.file_size > MAX_FILE
                or info.file_size > 1024 * 1024 + 100 * info.compress_size):
            raise ValueError("ZIP content or compression ratio exceeds the import limits.")


def _read_member(archive, info):
    # Keep individual reads bounded even on a malformed deflate stream.
    with archive.open(info) as part, BytesIO() as buf:
        while chunk := part.read(_CHUNK):
            if buf.tell() + len(chunk) > info.file_size:
                raise ValueError("ZIP member exceeds its declared size.")
            buf.write(chunk)
        if buf.tell() != info.file_size:
            raise ValueError("Truncated ZIP member.")
        return buf.getvalue()


def _zip_media(handle, size, kind, limit, checkpoint, warnings):
    count = _check_directory(handle, size)
    with zipfile.ZipFile(handle) as archive:
        _check_members(archive, count, size)
        emitted = 0
        allowed = {"both": _IMAGE | _VIDEO, "image": _IMAGE, "video": _VIDEO}[kind]
        for info in archive.infolist():
            path = Path(info.filename)
            suffix = path.suffix.lower()
            if (info.is_dir() or suffix not in allowed
                    or any(part.startswith(".") or part == "__MACOSX" for part in path.parts)):
                continue
            if emitted == limit:
                _warn(warnings, _LIMIT_MESSAGE)
                break
            if not info.file_size:
                _warn(warnings, "Skipped empty media in the ZIP.")
                continue
            checkpoint()
            emitted += 1
            yield _item(_read_member(archive, info), suffix, emitted)


def _headers(data, start, stop):
    # Parse only small header blocks. Do not materialize an entire MIME tree.
    end = re.compile(br"\r?\n\r?\n").search(data, start, min(stop, start + 16384))
    if not end:
        raise ValueError("Missing or oversized MHTML headers.")
    message = BytesHeaderParser().parsebytes(data[start:end.end()])
    if message.defects:
        raise ValueError("Malformed MHTML headers.")
    fields = {}
    for name, value in message.raw_items():
        name = name.lower()
        if name in {"content-type", "content-location", "snapshot-content-location", "content-transfer-encoding"}:
            if name in fields:
                raise ValueError("Ambiguous MHTML headers.")
            fields[name] = re.sub(r"\r?\n[ \t]+", "", value).strip()
    return fields, end.end()


def _parts(data, page_validator=None):
    header, start = _headers(data, 0, len(data))
    content_type = header.get("content-type", "")
    boundary = re.search(r';\s*boundary\s*=\s*(?:"([ -~]{1,70})"|([^;\s]{1,70}))(?:\s*;|\s*$)',
                         content_type, re.I)
    if content_type.partition(";")[0].strip().lower() != "multipart/related" or not boundary:
        raise ValueError("Choose a Chrome MHTML page with embedded media.")
    token = (boundary[1] or boundary[2]).encode("ascii")
    marker = re.compile(br"^--" + re.escape(token) + br"(--)?[ \t]*\r?(?:\n|\Z)", re.M)
    offsets = []
    for match in marker.finditer(data, start):
        if len(offsets) > _MAX_ENTRIES:
            raise ValueError("MHTML contains too many parts. Save a smaller page.")
        offsets.append((match.start(), match.end()))
        if match[1]:
            break
    else:
        raise ValueError("Incomplete MHTML page. Save the page again.")
    if len(offsets) < 2:
        raise ValueError("Missing MHTML page content.")
    root, _ = _headers(data, offsets[0][1], offsets[1][0])
    sources = [header.get("snapshot-content-location"), root.get("content-location")]
    if page_validator is not None:
        if root.get("content-type", "").partition(";")[0].strip().lower() != "text/html":
            raise ValueError("The first part must be the saved HTML page.")
        return page_validator(sources), offsets
    origins = set()
    for location in filter(None, sources):
        if not location.lower().startswith("https://"):
            raise ValueError("Only HTTPS Facebook pages can be imported.")
        origins.add(normalize_source(location))
    if root.get("content-type", "").partition(";")[0].strip().lower() != "text/html" or len(origins) != 1:
        raise ValueError("The MHTML must identify one Facebook page.")
    return origins.pop(), offsets


def _decode(data, start, stop):
    # Decode in bounded groups across line wraps, preserving incomplete quartets.
    pending = b""
    with BytesIO() as buf:
        for i in range(start, stop, _CHUNK):
            block = pending + data[i:min(stop, i + _CHUNK)].translate(None, b" \t\r\n")
            split = max(0, (len(block) - 1) // 4 * 4)
            if b"=" in block[:split]:
                raise ValueError("Unexpected base64 padding.")
            buf.write(base64.b64decode(block[:split], validate=True))
            pending = block[split:]
        buf.write(base64.b64decode(pending, validate=True))
        if not buf.tell():
            raise ValueError("Empty media.")
        return buf.getvalue()


_BAD_QUOTED_ESCAPE = re.compile(br"=(?![0-9a-fA-F]{2}|\r?\n)")
_TRANSFERS = {"binary", "7bit", "8bit", "base64", "quoted-printable"}


def _quoted_printable(data, start, stop):
    # a2b_qp silently tolerates invalid escapes. Reject them before decoding
    # and carry at most two bytes so a chunk never splits an escape.
    if _BAD_QUOTED_ESCAPE.search(data, start, stop):
        raise ValueError("Malformed quoted-printable data.")
    pending = b""
    with BytesIO() as buf:
        for i in range(start, stop, _CHUNK):
            end = min(stop, i + _CHUNK)
            block = pending + data[i:end]
            at = block.rfind(b"=", max(0, len(block) - 2)) if end < stop else -1
            if at >= 0:
                block, pending = block[:at], block[at:]
            else:
                pending = b""
            buf.write(binascii.a2b_qp(block))
        return buf.getvalue()


def _part_bytes(data, marker_end, body, stop, encoding):
    # One line break belongs to the following boundary. Never rstrip a raw
    # payload. A final CR is data in a page framed with bare LF.
    if stop > body and data[stop - 1] == 10:
        stop -= 1
        if stop > body and data[stop - 1] == 13 and data[marker_end - 2:marker_end] == b"\r\n":
            stop -= 1
    if encoding == "base64":
        raw = _decode(data, body, stop)
    elif encoding == "quoted-printable":
        raw = _quoted_printable(data, body, stop)
    else:
        # Identity encodings and unlabelled binary parts are never decoded as text.
        raw = data[body:stop]
    if not raw:
        raise ValueError("Empty media.")
    return raw


def _mhtml_media(handle, kind, limit, checkpoint, warnings, stats, page_validator=None):
    with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
        source, offsets = _parts(data, page_validator)
        stats.update(embedded=0, filtered=0, type_mismatch=0, invalid=0,
                     unsupported=0, candidates=0, encodings={})
        emitted = 0
        for index in range(1, len(offsets) - 1):
            if index % 50 == 0:
                checkpoint()
            stop = offsets[index + 1][0]
            headers, body = _headers(data, offsets[index][1], stop)
            mime = headers.get("content-type", "").partition(";")[0].strip().lower()
            media_type = mime.partition("/")[0]
            if media_type not in {"image", "video"}:
                continue
            suffix = _MIME.get(mime)
            link = headers.get("content-location", "")
            if (not suffix or (page_validator is None and not is_media_url(link))
                    or re.search(r"/(?:emoji|icons?|static|assets)/|\b(?:avatar|favicon|sprite)\b"
                                 r"|[=/_]s\d{1,2}x\d{1,2}(?:[._&/]|$)", link, re.I)):
                stats["embedded"] += 1
                stats["filtered"] += 1
                continue
            if kind not in {"both", media_type}:
                stats["embedded"] += 1
                stats["filtered"] += 1
                stats["type_mismatch"] += 1
                continue
            if emitted == limit:
                _warn(warnings, _LIMIT_MESSAGE)
                break
            stats["embedded"] += 1
            # Only fixed labels enter diagnostics, never arbitrary header text or links.
            encoding = headers.get("content-transfer-encoding", "").lower()
            if "content-transfer-encoding" not in headers:
                encoding = "missing"
            elif encoding not in _TRANSFERS:
                stats["unsupported"] += 1
                _warn(warnings, "Skipped media with an unsupported transfer encoding. Try a media-only ZIP.")
                continue
            counts = stats["encodings"]
            counts[encoding] = counts.get(encoding, 0) + 1
            try:
                candidate = _item(_part_bytes(data, offsets[index][1], body, stop, encoding),
                                  suffix, emitted + 1, source)
            except (binascii.Error, ValueError):
                stats["invalid"] += 1
                _warn(warnings, "Skipped an empty, incomplete or malformed embedded media file.")
                continue
            checkpoint()
            emitted += 1
            stats["candidates"] = emitted
            yield candidate
            del candidate


def empty_reason(stats):
    """Give a next step for the actual gate that stopped a saved-file job."""
    if stats is None:
        return "No matching files in the ZIP. Check the media type and include the photos or videos themselves."
    if not stats["embedded"]:
        return ("This page contains no embedded photos or videos. Links alone cannot be imported. "
                "Use a media-only ZIP or upload the original files.")
    if stats["invalid"] or stats["unsupported"]:
        return ("No matching media could be decoded. Save a fresh copy or use a ZIP of the original files.")
    if stats["type_mismatch"]:
        return "The saved media did not match the selected type. Try Photos and videos."
    return ("All media parts were filtered out. Only supported Facebook media files are eligible. "
            "Use a ZIP of the original photos or videos.")


def iter_media(path: Path, *, kind: str = "both", limit: int = 25, checkpoint=lambda: None,
               warnings: list, stats: dict | None = None, page_validator=None):
    """Yield one candidate at a time for normal CMS media validation and private storage."""
    path = Path(path)
    if kind not in {"both", "image", "video"} or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Choose photos, videos or both and a limit of 1–100.")
    extension = path.suffix.lower()
    if extension not in {".zip", ".mhtml", ".mht"}:
        raise ValueError("Choose a ZIP or MHTML file.")
    checkpoint()
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_FILE:
                raise ValueError("Choose a nonempty archive up to 64 MiB.")
            if extension == ".zip":
                yield from _zip_media(handle, info.st_size, kind, limit, checkpoint, warnings)
            else:
                yield from _mhtml_media(handle, kind, limit, checkpoint, warnings,
                                        stats if stats is not None else {}, page_validator)
    except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, UnicodeError,
            NotImplementedError, struct.error, zlib.error) as exc:
        raise ValueError("Cannot read this archive. Save a new copy or upload the media files directly.") from exc
