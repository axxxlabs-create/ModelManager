"""Local TikTok credential storage for the installation's web and worker processes."""
from __future__ import annotations

import getpass
import json
import os
from pathlib import Path
import secrets
import stat
import warnings

from flask import current_app, has_app_context

DEFAULT_SCOPES = "user.info.basic,video.list"
_SCOPES = {"user.info.basic", "user.info.profile", "user.info.stats", "video.list"}
_FILE = "tiktok-credentials.json"
_MAX_BYTES = 32768


def _scopes(value):
    if not isinstance(value, str):
        raise ValueError("Expected comma-separated TikTok scopes.")
    items = list(dict.fromkeys(part.strip() for part in value.split(",")))
    if "user.info.basic" not in items or not set(items) <= _SCOPES:
        raise ValueError("Include user.info.basic. Optional scopes are user.info.profile, user.info.stats and video.list.")
    return items


def _token(value):
    if not isinstance(value, str) or not (1 <= len(value) <= 8192) or not all("!" <= c <= "~" for c in value):
        raise ValueError("Enter the TikTok access token alone, without spaces or a Bearer prefix.")
    return value


def _directory(create=False):
    path = Path((current_app.config.get("DATA_DIR") if has_app_context() else None)
                or os.environ.get("MM_DATA_DIR") or os.environ.get("IMAGESPIDER_DATA_DIR")
                or Path.home() / ".imagespider").expanduser()
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Pin all operations to this directory, including temporary file cleanup.
    directory = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    info = os.fstat(directory)
    if info.st_uid != os.geteuid() or info.st_mode & 0o022:
        os.close(directory)
        raise ValueError("Use an owner-controlled TikTok data directory without group or public write access.")
    return directory


def _private_file(info):
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1:
        raise ValueError("Expected a regular TikTok credentials file without hard links owned by this account.")
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise ValueError("Set the TikTok credentials file permissions to 0600.")


def get_credentials():
    """Read on each collection. The environment token and scopes take precedence together."""
    token = os.environ.get("MM_TIKTOK_ACCESS_TOKEN", "").strip()
    if token:
        scopes = _scopes(os.environ.get("MM_TIKTOK_SCOPES") or DEFAULT_SCOPES)
        return {"source": "environment", "access_token": _token(token), "scopes": scopes}
    try:
        directory = _directory()
        try:
            fd = os.open(_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                _private_file(os.fstat(fd))
                raw = stream.read(_MAX_BYTES + 1)
        finally:
            os.close(directory)
    except FileNotFoundError:
        return {"source": "none", "access_token": "", "scopes": []}
    except OSError:
        raise ValueError("Cannot read the private TikTok credentials file. Check its location and permissions.") from None
    try:
        record = json.loads(raw.decode("utf-8")) if len(raw) <= _MAX_BYTES else None
        return {"source": "file", "access_token": _token(record["access_token"]), "scopes": _scopes(record["scopes"])}
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("Invalid TikTok credentials file. Run tiktok configure to replace it.") from None


def _write(directory, token, scopes):
    temporary = "." + _FILE + "." + secrets.token_hex(12)
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            os.fchmod(fd, 0o600)
            _private_file(os.fstat(fd))
            json.dump({"access_token": token, "scopes": ",".join(scopes)}, out)
            out.flush()
            os.fsync(fd)
        os.replace(temporary, _FILE, src_dir_fd=directory, dst_dir_fd=directory)
    except BaseException:
        os.unlink(temporary, dir_fd=directory)
        raise


def tiktok_command(args):
    if args.action == "status":
        config = get_credentials()
        print(f"TikTok source: {config['source']}. Scopes: {', '.join(config['scopes']) or 'none'}.")
        return
    override = bool(os.environ.get("MM_TIKTOK_ACCESS_TOKEN", "").strip())
    configure = args.action == "configure"
    if configure:
        if override:
            raise ValueError("MM_TIKTOK_ACCESS_TOKEN overrides the file. Remove it from the environment and .env first.")
        scopes = _scopes(args.scopes)
    try:
        directory = _directory(create=configure)
        try:
            try:
                _private_file(os.stat(_FILE, dir_fd=directory, follow_symlinks=False))
            except FileNotFoundError:
                if not configure:
                    raise
            if configure:
                # Fail closed if getpass cannot disable terminal echo.
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    token = getpass.getpass("TikTok access token (hidden): ")
                _write(directory, _token(token.strip()), scopes)
                print("TikTok access token saved locally. Scopes: " + ", ".join(scopes))
            else:
                os.unlink(_FILE, dir_fd=directory)
                print("Local TikTok credential file removed.")
        finally:
            os.close(directory)
    except FileNotFoundError:
        if configure:
            raise ValueError("Cannot save TikTok credentials. Check the private data directory.") from None
        print("No local TikTok credential file found.")
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        raise ValueError("TikTok configuration stopped. Use an interactive terminal with hidden input.") from None
    except OSError:
        raise ValueError("Cannot update the TikTok credentials file. Check its location and permissions.") from None
    if override:
        print("MM_TIKTOK_ACCESS_TOKEN is still set in the environment or .env.")
