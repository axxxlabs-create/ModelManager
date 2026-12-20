"""One catalog setting for the CMS, worker and legacy crawler."""
from __future__ import annotations

from contextlib import closing
import sqlite3

from flask import current_app, g, has_app_context

from .db import set_setting, setting
from .models import Audit

KEY = "ignore_robots"


def configured(db):
    # Older catalogs with no row and unknown values keep the original checks.
    return setting(db, KEY, "false") == "true"


def configure(db, enabled, *, actor_id=None):
    if type(enabled) is not bool:
        raise ValueError("Ignore robots must be true or false.")
    value = "true" if enabled else "false"
    if setting(db, KEY) != value:
        set_setting(db, KEY, value)
        source = "local CLI" if actor_id is None else "admin settings"
        db.add(Audit(actor_id=actor_id, action="settings.ignore_robots", target_type="settings",
                     detail=f"ignore_robots={value} via {source}"))


def _snapshot(app):
    # Closing a short independent read keeps HTTP calls out of this transaction.
    with app.extensions["mm_session"]() as db:
        return configured(db)


def ignore_robots():
    """A fresh Flask app context is used for each request and worker job."""
    if not has_app_context() or "mm_session" not in current_app.extensions:
        return False
    if "mm_ignore_robots" not in g:
        g.mm_ignore_robots = _snapshot(current_app)
    return g.mm_ignore_robots


def legacy_snapshot(app, path):
    """The legacy queue runs on a separate thread with no Flask context."""
    if "mm_session" in app.extensions:
        return _snapshot(app)
    # Standalone ImageSpider may have no CMS tables. Never create a catalog here.
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT value FROM mm_settings WHERE key = ?", (KEY,)).fetchone()
            return row is not None and row[0] == "true"
    except sqlite3.Error:
        return False
