from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import warnings

from flask import abort, current_app, send_file
from PIL import Image, ImageOps, features

from .models import Media

MAX_FILE = 64 * 1024 * 1024
MAX_PIXELS = 32_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def managed_dir():
    directory = Path(current_app.config["DATA_DIR"]) / "managed-media"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory


def bounded_read(stream, limit=MAX_FILE):
    parts, size = [], 0
    while True:
        block = stream.read(min(1024 * 1024, limit + 1 - size))
        if not block:
            break
        size += len(block)
        if size > limit:
            abort(413, "Media file exceeds 64 MiB")
        parts.append(block)
    if not size:
        abort(400, "Media file is empty")
    return b"".join(parts)


def _image_failure(raw, detected):
    """Explain a failed decode using bounded hints, never file contents or names."""
    head = raw[:512]
    if not detected:
        if head.startswith(b"\xff\xd8\xff"):
            detected = "JPEG"
        elif head.startswith(b"\x89PNG\r\n\x1a\n"):
            detected = "PNG"
        elif head.startswith((b"GIF87a", b"GIF89a")):
            detected = "GIF"
        elif head.startswith((b"II*\x00", b"MM\x00*")):
            detected = "TIFF"
        elif head.startswith(b"RIFF") and head[8:12] == b"WEBP":
            detected = "WEBP"
        elif head[4:8] == b"ftyp":
            if head[8:12] in (b"avif", b"avis"):
                detected = "AVIF"
            elif head[8:12] in (b"heic", b"heix", b"hevc", b"hevx"):
                return "This looks like a HEIC image. Export it as JPEG or PNG."
    if detected:
        if detected in ("WEBP", "AVIF") and not features.check(detected.lower()):
            name = "WebP" if detected == "WEBP" else detected
            return f"{name} decoding is unavailable on this server. Export as JPEG or PNG."
        return f"Cannot read this {detected} image. Try a fresh download or export a new copy."
    prefix = head.removeprefix(b"\xef\xbb\xbf").strip().lower()
    if prefix.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return "This looks like an HTML page. Download the original image file."
    if prefix.startswith(b"<svg") or (prefix.startswith(b"<?xml") and b"<svg" in prefix):
        return "SVG images are unsupported. Export as PNG or JPEG."
    if prefix and all(c in b"\t\n\r" or 32 <= c <= 126 for c in prefix):
        return "This looks like text. Download the original image file."
    return "Unrecognized or incomplete image. Try a fresh download or export as JPEG or PNG."


def image_data(raw):
    detected = None
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with io.BytesIO(raw) as stream, io.BytesIO() as out:
                image = Image.open(stream)
                try:
                    detected = image.format
                    if detected not in {"JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF", "AVIF"}:
                        abort(415, f"{detected} images are unsupported. Export as JPEG or PNG.")
                    if image.width * image.height > MAX_PIXELS:
                        abort(413, "Image exceeds 32 million pixels")
                    image.seek(0)
                    # Ordinary RGB photos need no duplicate full-size pixel buffers.
                    ImageOps.exif_transpose(image, in_place=True)
                    alpha = image.mode in ("RGBA", "LA") or "transparency" in image.info
                    mode = "RGBA" if alpha else "RGB"
                    if image.mode != mode:
                        converted = image.convert(mode)
                        image.close()
                        image = converted
                    # Apply palette/color-key transparency before discarding metadata.
                    image.info.clear()
                    if alpha:
                        image.save(out, format="PNG", optimize=False, exif=b"")
                        mime, extension = "image/png", ".png"
                    else:
                        image.save(out, format="JPEG", quality=94, optimize=False, exif=b"")
                        mime, extension = "image/jpeg", ".jpg"
                    result = out.getvalue()
                    if len(result) > MAX_FILE:
                        abort(413, "Normalized image exceeds 64 MiB")
                    return result, mime, extension, image.width, image.height, perceptual_hash(image)
                finally:
                    image.close()
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            abort(413, "Image exceeds 32 million pixels")
        except (OSError, ValueError, SyntaxError, EOFError):
            # Pillow may recognize a header but fail when loading the first frame.
            abort(415, _image_failure(raw, detected))


def perceptual_hash(image):
    image = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    values = list(image.getdata())
    result = 0
    for y in range(8):
        for x in range(8):
            result = (result << 1) | (values[y*9+x] > values[y*9+x+1])
    return f"{result:016x}"


def write_blob(data, suffix, owner_id, *, staging=None):
    digest = hashlib.sha256(data).hexdigest()
    directory = (staging or managed_dir()) / str(owner_id) / digest[:2]
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = directory / (digest + suffix)
    if not target.exists():
        descriptor, temporary = tempfile.mkstemp(prefix=".upload-", dir=directory)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
            os.chmod(target, 0o600)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return str(target), digest


def video_data(raw, suffix):
    if suffix not in {".mp4", ".m4v", ".mov", ".webm"}:
        abort(415, "Use JPEG, PNG, WebP, GIF, BMP, TIFF, AVIF, MP4, MOV or WebM")
    # Do not let FFmpeg probe playlists, concat scripts or image sequences that
    # could reference unrelated local files, even with the file-only protocol.
    if suffix == ".webm":
        valid_magic = raw.startswith(b"\x1a\x45\xdf\xa3")
    else:
        valid_magic = len(raw) >= 12 and raw[4:8] == b"ftyp"
    if not valid_magic:
        abort(415, "Video content does not match an MP4/MOV/WebM container")
    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        abort(409, "Install FFmpeg to validate and import video files")
    directory = managed_dir()
    with tempfile.TemporaryDirectory(prefix=".video-", dir=directory) as tmp:
        source = Path(tmp) / ("source" + suffix)
        source.write_bytes(raw)
        try:
            result = subprocess.run([ffprobe, "-v", "error", "-protocol_whitelist", "file", "-show_streams", "-show_format", "-of", "json", str(source)],
                                    capture_output=True, timeout=20, check=True)
            info = json.loads(result.stdout)
            formats = set(str(info.get("format", {}).get("format_name", "")).split(","))
            expected_formats = {"webm", "matroska"} if suffix == ".webm" else {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"}
            if not formats.intersection(expected_formats):
                abort(415, "Unsupported video container")
            video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
            if not video or int(video.get("width", 0)) * int(video.get("height", 0)) > MAX_PIXELS:
                abort(415, "No supported bounded video stream found")
            if suffix == ".webm":
                extension, mime = ".webm", "video/webm"
            else:
                extension, mime = ".mp4", "video/mp4"
            target = Path(tmp) / ("sanitized" + extension)
            command = [ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(source),
                       "-map", "0:v:0", "-map", "0:a?", "-map_metadata", "-1", "-map_chapters", "-1", "-c", "copy", "-fs", str(MAX_FILE + 1)]
            if extension == ".mp4":
                command += ["-movflags", "+faststart"]
            subprocess.run(command + [str(target)], capture_output=True, timeout=45, check=True)
            if target.stat().st_size > MAX_FILE:
                abort(413, "Video exceeds 64 MiB")
            return target.read_bytes(), mime, extension, int(video.get("width", 0)), int(video.get("height", 0)), float(info.get("format", {}).get("duration", 0))
        except (subprocess.SubprocessError, ValueError, OSError, json.JSONDecodeError):
            abort(415, "Video could not be validated and sanitized by FFmpeg")


def verify_upload_retry(previous, owner_id, model_id, title, digest):
    if (previous.owner_id != owner_id or previous.model_id != model_id or previous.title != title
            or previous.status != "active" or not previous.rights_confirmed or previous.sha256 != digest):
        abort(409, "This upload was already saved with different details or later changed. Check your media library.")


def store_upload(stream, filename, owner_id, title=None, model_id=None, source_url="", source_platform="upload",
                 *, previous=None, staging=None):
    raw = bounded_read(stream)
    suffix = Path(filename or "image").suffix.lower()
    if suffix in {".mp4", ".m4v", ".mov", ".webm"}:
        data, mime, extension, width, height, duration = video_data(raw, suffix)
        kind, dhash = "video", None
    else:
        data, mime, extension, width, height, dhash = image_data(raw)
        kind, duration = "image", None
    del raw
    if previous is not None:
        verify_upload_retry(previous, owner_id, model_id, title, hashlib.sha256(data).hexdigest())
        return previous
    path, digest = write_blob(data, extension, owner_id, staging=staging)
    return Media(owner_id=owner_id, model_id=model_id, title=(title or filename or "Untitled")[:300],
                 kind=kind, path=path, sha256=digest, dhash=dhash, width=width, height=height,
                 duration=duration, mime=mime, size_bytes=len(data), rights_confirmed=True,
                 source_url=source_url, source_platform=source_platform, visibility="private",
                 review_state="assigned" if model_id else "unreviewed")


def permitted_path(obj):
    if not obj.path:
        abort(404, "This item is a source link; its bytes have not been imported")
    original = Path(obj.path).expanduser()
    if original.is_symlink():
        abort(404, "Symlink media paths are not served")
    resolved = original.resolve()
    if obj.legacy_key and obj.legacy_key.startswith(("images:", "videos:")):
        roots = current_app.config["LEGACY_MEDIA_ROOTS"]
    else:
        roots = [str(managed_dir())]
    if not any(resolved.is_relative_to(Path(root).expanduser().resolve()) for root in roots):
        abort(404, "Media is outside the configured allowed roots")
    if not resolved.is_file():
        abort(404, "Local media file is missing")
    # No symlink component may resolve outside the already checked roots.
    return resolved


def display_image(obj, thumbnail=False):
    source = permitted_path(obj)
    stat = source.stat()
    stamp = hashlib.sha256(f"{obj.id}:{stat.st_mtime_ns}:{stat.st_size}:{thumbnail}".encode()).hexdigest()
    directory = Path(current_app.config["DATA_DIR"]) / "previews"
    directory.mkdir(exist_ok=True, mode=0o700)
    target = directory / (stamp + ".jpg")
    if not target.exists():
        if stat.st_size > MAX_FILE:
            abort(413, "Image exceeds the preview size limit")
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                with Image.open(source) as original:
                    if original.width * original.height > MAX_PIXELS:
                        abort(413, "Image exceeds the preview pixel limit")
                    image = ImageOps.exif_transpose(original).convert("RGB")
                    if thumbnail:
                        image.thumbnail((640, 640), Image.Resampling.LANCZOS)
                    descriptor, temp = tempfile.mkstemp(prefix=".preview-", dir=directory)
                    try:
                        with os.fdopen(descriptor, "wb") as handle:
                            image.save(handle, format="JPEG", quality=85 if thumbnail else 94, exif=b"")
                        os.replace(temp, target)
                    finally:
                        Path(temp).unlink(missing_ok=True)
            except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
                abort(415, "Cannot decode this image")
    return target


def serve_media(obj, thumbnail=False):
    if obj.kind == "image":
        path = display_image(obj, thumbnail)
        mime = "image/jpeg"
    elif obj.kind == "video" and not thumbnail:
        path = permitted_path(obj)
        mime = "video/webm" if path.suffix.lower() == ".webm" else "video/mp4"
    else:
        abort(404, "No local preview is available")
    result = send_file(path, mimetype=mime, conditional=True, download_name=f"media-{obj.id}{path.suffix}")
    result.headers["Cache-Control"] = "private, no-store"
    return result


def ensure_hash(obj):
    if obj.dhash:
        return obj.dhash
    if not obj.path:
        return None
    try:
        path = permitted_path(obj)
        if path.stat().st_size > MAX_FILE:
            return None
        with Image.open(path) as image:
            if image.width * image.height > MAX_PIXELS:
                return None
            obj.dhash = perceptual_hash(ImageOps.exif_transpose(image))
            return obj.dhash
    except Exception:
        return None
