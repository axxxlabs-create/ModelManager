"""Read one profile's local TikTok media ZIP without extracting archive paths."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import struct
import zipfile
import zlib

from .facebook_archive import _IMAGE, _VIDEO, _check_directory, _check_members, _read_member, _warn
from .media import MAX_FILE


_PROFILE = re.compile(
    r"(?:https://(?:(?:www|m)\.)?tiktok\.com/@(?P<url>[a-z0-9._]{1,30})/?(?:[?#]\S*)?"
    r"|@?(?P<name>[a-z0-9._]{1,30}))", re.I | re.ASCII)
_ID = r"[1-9][0-9]{14,19}"
_POST = re.compile(rf"(?:tiktok[_-])?({_ID})(?:[_-]([0-9]{{1,3}}))?", re.I | re.ASCII)
_MEDIA = _IMAGE | _VIDEO


def normalize_handle(value):
    """Return a plain handle. Discard query strings and fragments from shared profile URLs."""
    if isinstance(value, str) and len(value) <= 2048 and not re.search(r"[\x00-\x1f\x7f]", value):
        match = _PROFILE.fullmatch(value.strip())
        if match:
            name = match["url"] or match["name"]
            if not name.endswith(".") and ".." not in name:
                return name.lower()
    raise ValueError("Enter the TikTok @handle or HTTPS profile link.")


def _post_slot(path, handle):
    # A slide filename can carry its own post ID or use a post-ID folder.
    match = _POST.fullmatch(path.stem)
    folder = path.parent.name
    if match:
        post_id, number = match.groups()
        if re.fullmatch(_ID, folder) and post_id != folder:
            raise ValueError("A media filename and its folder identify different TikTok posts.")
    elif re.fullmatch(_ID, folder) and re.fullmatch(r"[0-9]{1,3}", path.stem):
        post_id, number = folder, path.stem
    else:
        return None
    for part in path.parts[:-1]:
        if part.startswith("@") and part.lower() != "@" + handle:
            raise ValueError("A ZIP folder names another account. Choose files from one TikTok profile.")
    return post_id, int(number or "1")


def _plan(archive, handle, limit, warnings):
    """Check the whole directory before returning a single media item."""
    posts = {}
    for info in archive.infolist():
        path = Path(info.filename)
        suffix = path.suffix.lower()
        if (info.is_dir() or suffix not in _MEDIA
                or any(part.startswith(".") or part == "__MACOSX" for part in path.parts)):
            continue
        slot = _post_slot(path, handle)
        if not slot:
            _warn(warnings, "Skipped media without a recognizable TikTok post ID.")
            continue
        if not info.file_size:
            _warn(warnings, "Skipped empty media in the ZIP.")
            continue
        post_id, slide = slot
        video = suffix in _VIDEO
        first_video, slides = posts.setdefault(post_id, (video, {}))
        if len(posts) > 100:
            raise ValueError("Split the ZIP into batches of at most 100 TikTok posts.")
        if slides and (video or first_video or slide in slides):
            raise ValueError("Use one video or uniquely numbered photos for each TikTok post ID.")
        slides[slide] = (info, suffix)
    if not posts:
        raise ValueError("No matching media. Use a 15–20 digit post ID, like 7123456789012345678.mp4 or 7123456789012345678_1.jpg.")
    if len(posts) > limit:
        _warn(warnings, "Only the requested number of posts were selected from the ZIP.")
    return [(post_id, slides) for post_id, (_, slides) in posts.items()][:limit]


def iter_media(path, *, handle, limit=100, checkpoint=lambda: None, warnings=None):
    """Yield one candidate at a time for store_upload. Each post counts once toward limit."""
    handle = normalize_handle(handle)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Choose a limit of 1–100 TikTok posts.")
    warnings = [] if warnings is None else warnings
    path = Path(path)
    checkpoint()
    if path.suffix.lower() != ".zip" or path.is_symlink():
        raise ValueError("Select a regular TikTok media ZIP.")
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_FILE:
                raise ValueError("Choose a nonempty ZIP up to 64 MiB.")
            count = _check_directory(stream, info.st_size)
            if count > 500:
                raise ValueError("Use at most 500 ZIP entries including folders.")
            with zipfile.ZipFile(stream) as archive:
                _check_members(archive, count, info.st_size)
                posts = _plan(archive, handle, limit, warnings)
                total = sum(len(slides) for _, slides in posts)
                for post_id, slides in posts:
                    for slide, (member, suffix) in sorted(slides.items()):
                        checkpoint()
                        section = "video" if suffix in _VIDEO else "photo"
                        title = f"TikTok @{handle} · {post_id}"
                        if len(slides) > 1:
                            title += f" · Photo {slide}"
                        yield dict(tiktok_id=post_id, slide=slide, total=total, posts=len(posts),
                                   kind="video" if section == "video" else "image",
                                   source=f"https://www.tiktok.com/@{handle}/{section}/{post_id}",
                                   title=title, filename="media" + suffix, raw=_read_member(archive, member))
    except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, UnicodeError,
            NotImplementedError, struct.error, zlib.error) as exc:
        raise ValueError("Cannot read the TikTok media ZIP. Save a new copy and try again.") from exc
