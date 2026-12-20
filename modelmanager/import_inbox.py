"""Private, single-use queue attachments shared by the web and worker processes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import shutil
import time

from flask import abort, current_app, request
from sqlalchemy import exists, select

from .db import database
from .media import MAX_FILE
from .models import Job, Model, User


class LowSpace(ValueError):
    pass


def require_space(app, needed):
    if shutil.disk_usage(app.config["DATA_DIR"]).free < needed + 64 * 1024**2:
        raise LowSpace("Storage is low. Free space and try again.")


def permitted(ctx):
    """Check actor, model and active ownership as part of the worker's lease update."""
    target_owner = select(User.id).where(User.status == "active")
    return exists(select(Model.id).join(User, User.id == ctx.owner_id).where(
        Model.id == ctx.payload.get("model_id"), Model.status != "archived",
        Model.consent_status != "revoked", Model.owner_id.in_(target_owner),
        User.status == "active", User.role.in_(("administrator", "model")),
        (User.role == "administrator") | (Model.owner_id == User.id)))


class Inbox:
    def __init__(self, folder, kinds, extensions):
        self.folder, self.kinds = folder, kinds
        self.pattern = re.compile(r"[a-f0-9]{40}\.(?:" + extensions + ")")

    def root(self, app):
        root = Path(app.config["DATA_DIR"]) / self.folder
        if root.is_symlink():
            raise ValueError("The private import inbox cannot be a symbolic link.")
        return root

    def path(self, app, name):
        if not isinstance(name, str) or not self.pattern.fullmatch(name):
            raise ValueError("Invalid saved input identifier.")
        return self.root(app) / name

    def enqueue(self, kind, options, suffix, stream):
        from .api import enqueue
        require_space(current_app, min(request.content_length or MAX_FILE, MAX_FILE))
        name = secrets.token_hex(20) + suffix
        path = self.path(current_app, name)
        try:
            path.parent.mkdir(mode=0o700, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError:
            abort(503, "Cannot open the private import inbox. Check permissions and storage.")
        committed = False
        try:
            with os.fdopen(fd, "wb") as out:
                size = 0
                while block := stream.read(256 * 1024):
                    size += len(block)
                    if size > MAX_FILE:
                        abort(413, "The saved file exceeds 64 MiB.")
                    out.write(block)
                if not size:
                    abort(400, "The saved file is empty.")
                out.flush()
                os.fsync(out.fileno())
            job = enqueue(kind, dict(options, staged=name))
            database().commit()
            committed = True
            return job
        except OSError:
            abort(503, "Cannot write to the private import inbox. Check free space.")
        finally:
            if not committed:
                path.unlink(missing_ok=True)

    def discard(self, app, payload):
        if "staged" in payload:
            try:
                self.path(app, payload["staged"]).unlink(missing_ok=True)
            except (OSError, ValueError):
                app.logger.warning("Could not remove a staged import input.")

    def clean(self, app):
        """Expire abandoned uploads after a crash, preserving recoverable jobs."""
        try:
            root = self.root(app)
            if not root.is_dir():
                return
            old = time.time() - 3600
            stale = {p.name for p in root.iterdir() if self.pattern.fullmatch(p.name) and p.lstat().st_mtime < old}
            if not stale:
                return
            with app.extensions["mm_session"]() as db:
                for raw in db.scalars(select(Job.payload).where(Job.kind.in_(self.kinds),
                        Job.status.in_(("queued", "running")), Job.cancel_requested.is_(False))):
                    stale.discard(json.loads(raw).get("staged"))
            for name in stale:
                self.discard(app, {"staged": name})
        except (ValueError, OSError):
            app.logger.warning("Could not check the private import inbox.")


facebook = Inbox("facebook-inbox", ("facebook_archive", "facebook_direct"), "zip|mhtml|mht|links")
tiktok = Inbox("tiktok-inbox", ("tiktok_album",), "zip")
source_archive = Inbox("source-inbox", ("source_archive",), "zip|mhtml|mht")
BY_KIND = {kind: inbox for inbox in (facebook, tiktok, source_archive) for kind in inbox.kinds}
