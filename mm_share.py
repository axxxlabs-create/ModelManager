"""Private Termux URL receiver. Android input is always one literal argument."""
from __future__ import annotations

import argparse
import fcntl
import hmac
import json
import os
from pathlib import Path
import shlex
import stat
import sys
import tempfile

from flask import current_app
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from modelmanager.cli import cli_app
from modelmanager.db import database
from modelmanager.models import User

ROOT = Path(__file__).resolve().parent
OPENER = Path.home() / "bin/termux-url-opener"
HEADER = "#!/data/data/com.termux/files/usr/bin/bash\n# Model Manager URL receiver v1 "
INSTALL = "Run bash mm.sh share install in your current project."
CONFLICT = ("Another or edited ~/bin/termux-url-opener exists. It was left untouched. "
            "Keep it and use Administration → Shared URLs, or move it aside before installing.")


class ShareError(Exception):
    pass


def binding(user):
    """Pin the approval to this installation, database and active admin session."""
    details = [str(ROOT), current_app.config["DATA_DIR"], current_app.config["DATABASE_URL"],
               user.id, user.username, user.created_at, user.session_version]
    msg = b"mm.termux.v1\0" + json.dumps(details).encode()
    tag = hmac.digest(str(current_app.secret_key).encode(), msg, "sha256").hex()
    return {"root": str(ROOT), "user": user.id, "session": user.session_version, "tag": tag}


def launcher(meta):
    return (HEADER + json.dumps(meta, sort_keys=True) + "\n"
            "set -eu\numask 077\n"
            'if [ "$#" -ne 1 ]; then echo "Share one public URL at a time." >&2; exit 2; fi\n'
            f"cd -- {shlex.quote(meta['root'])}\n"
            'exec .venv/bin/python mm_share.py send -- "$1"\n').encode()


def read_opener():
    """Recognize an exact generated file only. Never source a shell script."""
    if not os.path.lexists(OPENER):
        return None
    info = OPENER.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_size > 32768 or info.st_mode & 0o077):
        raise ShareError(CONFLICT)
    with os.fdopen(os.open(OPENER, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        raw = stream.read(32769)
    if raw.startswith(HEADER.encode()):
        try:
            meta = json.loads(raw[len(HEADER):].split(b"\n", 1)[0])
            if (isinstance(meta, dict) and set(meta) == {"root", "user", "session", "tag"}
                    and isinstance(meta["root"], str) and Path(meta["root"]).is_absolute()
                    and type(meta["user"]) is int and 1 <= meta["user"] <= 2_147_483_647
                    and type(meta["session"]) is int and isinstance(meta["tag"], str)
                    and raw == launcher(meta)):
                return meta
        except (ValueError, RecursionError):
            pass
    raise ShareError(CONFLICT)


def _write_launcher(fd, raw):
    """Keep all access disabled on a new opener until its contents are complete."""
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
        os.fchmod(stream.fileno(), 0o700)


def publish(meta):
    """Called with the private bin directory locked. No hard links needed."""
    raw = launcher(meta)
    prior = read_opener()
    if prior is None:
        # Some Android Python builds omit os.link. Exclusive creation also
        # protects a handler that appeared after the last directory check.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            fd = os.open(OPENER, flags, 0o000)
        except FileExistsError:
            raise ShareError(CONFLICT) from None
        created = os.fstat(fd)
        try:
            _write_launcher(fd, raw)
        except BaseException:
            try:
                if os.path.samestat(created, OPENER.lstat()):
                    OPENER.unlink()
            except FileNotFoundError:
                pass
            raise
        return

    # For a known, unedited receiver, keep the previous file until the
    # replacement is ready. Revalidate it just before the atomic rename.
    fd, name = tempfile.mkstemp(dir=OPENER.parent, prefix=".mm-share-")
    try:
        _write_launcher(fd, raw)
        if read_opener() != prior:
            raise ShareError(CONFLICT)
        os.replace(name, OPENER)
    finally:
        Path(name).unlink(missing_ok=True)


def install(args):
    db = database()
    query = select(User).where(User.role == "administrator", User.status == "active")
    if args.admin is not None:
        query = query.where(User.username == args.admin.strip().lower())
    users = db.scalars(query.limit(2)).all()
    if not users:
        raise ShareError("No matching active administrator. Complete administrator setup first.")
    if len(users) > 1:
        raise ShareError("Multiple administrators. Use bash mm.sh share install --admin USERNAME.")
    user = users[0]
    meta = binding(user)
    print(f"Enable Android shares for administrator {ascii(user.username)}. "
          "Shared links can automatically save public HTML, profile details and permitted media.")
    db.rollback()
    if not args.allow_public:
        answer = input("I have permission to save what I share. Enable this receiver? [y/N] ")
        if answer.strip().lower() not in {"yes", "y"}:
            raise ShareError("No changes made.")
    publish(meta)
    print("Enabled Share → Termux. Review incoming links under Administration → Shared URLs.")


def send(meta, text):
    from modelmanager.shared_pages import enqueue_share

    db = database()
    # Serialize authorization and enqueue with logout, suspension or role changes.
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    actor = db.get(User, meta["user"], with_for_update=True)
    if (not actor or actor.status != "active" or actor.role != "administrator"
            or meta != binding(actor)):
        raise ShareError("Share authorization expired. " + INSTALL)
    try:
        result = enqueue_share(db, actor, text, origin="termux")
    except ValueError as exc:
        raise ShareError(str(exc)) from None
    db.commit()
    job = f" · job #{result['job_id']}" if result.get("job_id") else ""
    print(f"Shared URL #{result['id']} · {result['action']} · {result['status']}{job}")
    print("Open Administration → Shared URLs. Run bash mm.sh start if the worker is offline.")


def run(args):
    if args.action == "install":
        OPENER.parent.mkdir(mode=0o700, exist_ok=True)
    if not os.path.lexists(OPENER.parent):
        if args.action == "uninstall":
            return
        raise ShareError(INSTALL)
    info = OPENER.parent.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022
            or str(OPENER.parent.resolve()).startswith(("/storage/", "/sdcard/"))):
        raise ShareError("Use an owned, private ~/bin directory without symbolic links.")
    fd = os.open(OPENER.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        meta = read_opener()
        if args.action != "install" and meta and meta["root"] != str(ROOT):
            raise ShareError("The receiver belongs to another installation. " + INSTALL)
        if args.action == "uninstall":
            if meta:
                OPENER.unlink()
            print("Model Manager URL receiver disabled. Existing queue entries are unchanged.")
            return
        if args.action == "send" and not meta:
            raise ShareError(INSTALL)
        with cli_app().app_context():
            if args.action == "install":
                install(args)
            else:
                send(meta, args.text)
    finally:
        os.close(fd)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="bash mm.sh share", description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    setup = sub.add_parser("install", help="Connect Android Share → Termux to this installation")
    setup.add_argument("--admin", metavar="USERNAME", help="Choose an active administrator")
    setup.add_argument("--allow-public", action="store_true",
                       help="Confirm permission to store public pages and media I share")
    sub.add_parser("uninstall", help="Remove this installation's unedited receiver")
    sub.add_parser("send", help="Submit one shared URL offline").add_argument("text")
    try:
        run(parser.parse_args())
    except ShareError as exc:
        sys.exit(str(exc))
    except (EOFError, KeyboardInterrupt):
        sys.exit("Cancelled.")
    except (OSError, ValueError, RuntimeError, SQLAlchemyError):
        sys.exit("Cannot access the private receiver or database. Run bash mm.sh check.")


if __name__ == "__main__":
    main()
