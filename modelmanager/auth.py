from __future__ import annotations

import functools
import hashlib
import hmac
import ipaddress
import os
import re
import secrets

from flask import abort, current_app, g, request, session
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.exceptions import TooManyRequests

from .db import database
from .models import Audit, RateLimit, User, now

USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")


def password_hash(password):
    return generate_password_hash(password, method="scrypt:32768:8:1")


def password_valid(encoded, password):
    if not isinstance(password, str) or len(password) > 256:
        return False
    try:
        if encoded.startswith("scrypt$"):
            kind, n, r, p, salt, digest = encoded.split("$", 5)
            if (int(n), int(r), int(p)) != (16384, 8, 1):
                return False
            value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
            return hmac.compare_digest(value.hex(), digest)
        return check_password_hash(encoded, password)
    except (ValueError, TypeError):
        return False


def current_user():
    if "mm_user" not in g:
        uid = session.get("mm_uid")
        row = database().get(User, uid) if isinstance(uid, int) else None
        if not row or row.status != "active" or row.session_version != session.get("mm_sv"):
            row = None
            session.pop("mm_uid", None)
            session.pop("mm_sv", None)
        g.mm_user = row
    return g.mm_user


def user_json(user):
    if not user:
        return None
    return {"id": user.id, "username": user.username, "role": user.role,
            "display_name": user.display_name, "email": user.email, "status": user.status}


def csrf_token():
    if not session.get("mm_csrf"):
        session["mm_csrf"] = secrets.token_urlsafe(32)
    return session["mm_csrf"]


def sign_in(user):
    session.clear()
    session["mm_uid"] = user.id
    session["mm_sv"] = user.session_version
    session.permanent = True
    g.mm_user = user
    return csrf_token()


def require_user(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            abort(401, "Sign in to continue")
        return fn(*args, **kwargs)
    return wrapper


def require_admin(fn):
    @functools.wraps(fn)
    @require_user
    def wrapper(*args, **kwargs):
        if current_user().role != "administrator":
            abort(403, "Administrator permission required")
        return fn(*args, **kwargs)
    return wrapper


def owns(obj, user=None):
    user = user or current_user()
    return bool(user and (user.role == "administrator" or obj.owner_id == user.id))


def audit(action, target_type="", target_id=None, detail="", actor_id=None):
    user = current_user() if actor_id is None else None
    database().add(Audit(actor_id=actor_id if actor_id is not None else (user.id if user else None),
                         action=action, target_type=target_type, target_id=target_id, detail=str(detail)[:1000]))


def rate_limit(label, maximum=12, window=900, identity=None):
    if current_app.config.get("DISABLE_RATE_LIMIT", False):
        return
    subject = identity if identity is not None else (request.remote_addr or "unknown")
    key = hmac.new(str(current_app.secret_key).encode(), f"{label}:{subject}".encode(), hashlib.sha256).hexdigest()
    # Separate short transaction ensures failed authentication attempts persist.
    with current_app.extensions["mm_session"].begin() as db:
        row = db.get(RateLimit, key, with_for_update=True)
        if row is None:
            db.add(RateLimit(key=key, attempts=1, window_start=now()))
            return
        at = now()
        if at - row.window_start >= window:
            row.attempts, row.window_start = 1, at
            return
        if row.attempts >= maximum:
            if label == "upload":
                delay = max(1, row.window_start + window - at)
                raise TooManyRequests(f"Upload limit reached. Try again in {delay} seconds.",
                                      retry_after=delay)
            abort(429, "Too many requests. Try again after the rate-limit window.")
        row.attempts += 1


def security_hook():
    path = request.path
    if path.startswith("/api/v1/"):
        for value in (request.view_args or {}).values():
            if isinstance(value, int) and not 1 <= value <= 2_147_483_647:
                abort(400, "Identifier is out of range")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            expected = session.get("mm_csrf", "")
            received = request.headers.get("X-CSRF-Token", "")
            if not expected or not hmac.compare_digest(expected, received):
                abort(403, "Session expired or CSRF token missing. Refresh and try again.")
            origin = request.headers.get("Origin")
            if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
                abort(403, "Cross-origin mutations are not allowed")
        # Up to 100 signed HTTPS media links, each up to 4096 characters.
        kib = 512 if request.endpoint == "manager_api.facebook_direct" else 256
        # Bounded signed selections for three pages of directory entries.
        if request.endpoint == "eporner.import_models":
            kib = 6 * 1024
        if request.is_json and request.content_length and request.content_length > kib * 1024:
            abort(413, f"JSON request exceeds {kib} KiB")
        return
    if path.startswith("/api/cms/"):
        abort(410, "The original CMS API is archived. Use the unified /api/v1 interface; existing data is retained.")
    # Old toolset has broad filesystem authority: only administrators may use it.
    if path.startswith(("/api/", "/legacy", "/cms", "/search", "/player/")):
        user = current_user()
        if not user:
            abort(401, "Sign in as administrator to use legacy tools")
        if user.role != "administrator":
            abort(403, "Legacy tools require administrator permission")
        if path.startswith("/api/tiktok/"):
            try:
                local = ipaddress.ip_address(request.remote_addr or "").is_loopback
            except ValueError:
                local = False
            if (os.environ.get("MM_ENABLE_LEGACY_SOCIAL") != "1" or os.environ.get("MM_ENABLE_PROVIDER_APIS") != "1"
                    or not local or os.environ.get("MM_TRUST_PROXY") == "1"):
                abort(403, "The optional legacy downloader is disabled. Use Integrations → Import URLs for public media.")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            expected = session.get("mm_csrf", "")
            if not expected or not hmac.compare_digest(expected, request.headers.get("X-CSRF-Token", "")):
                abort(403, "CSRF token required")
