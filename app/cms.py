from __future__ import annotations

import functools
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from datetime import timedelta
from flask import Blueprint, abort, current_app, jsonify, make_response, redirect, render_template_string, request, session
from werkzeug.exceptions import HTTPException

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
VISIBILITIES = {"private", "unlisted", "public"}
ROLES = {"member", "moderator", "administrator"}
MAX_BODY = 16 * 1024

SCHEMA = r"""
CREATE TABLE IF NOT EXISTS cms_schema_migrations(
 version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL, checksum TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_users(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 username TEXT NOT NULL COLLATE NOCASE UNIQUE,
 email TEXT COLLATE NOCASE UNIQUE,
 password_hash TEXT NOT NULL,
 role TEXT NOT NULL DEFAULT 'member' CHECK(role IN ('member','moderator','administrator')),
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','suspended','deleted')),
 session_version INTEGER NOT NULL DEFAULT 1,
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_profiles(
 user_id INTEGER PRIMARY KEY REFERENCES cms_users(id) ON DELETE CASCADE,
 display_name TEXT NOT NULL DEFAULT '',
 bio TEXT NOT NULL DEFAULT '',
 avatar_image_id INTEGER,
 visibility TEXT NOT NULL DEFAULT 'private' CHECK(visibility IN ('private','unlisted','public')),
 consent_state TEXT NOT NULL DEFAULT 'not_provided',
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_galleries(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 owner_id INTEGER NOT NULL REFERENCES cms_users(id) ON DELETE CASCADE,
 slug TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
 visibility TEXT NOT NULL DEFAULT 'private' CHECK(visibility IN ('private','unlisted','public')),
 share_token_hash TEXT,
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','hidden','deleted')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
 UNIQUE(owner_id,slug)
);
CREATE TABLE IF NOT EXISTS cms_gallery_items(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 gallery_id INTEGER NOT NULL REFERENCES cms_galleries(id) ON DELETE CASCADE,
 media_type TEXT NOT NULL CHECK(media_type IN ('image','video')),
 media_id INTEGER NOT NULL, sort_order INTEGER NOT NULL DEFAULT 0,
 caption TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL,
 UNIQUE(gallery_id,media_type,media_id)
);
CREATE TABLE IF NOT EXISTS cms_metadata_evidence(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 owner_id INTEGER NOT NULL REFERENCES cms_users(id) ON DELETE CASCADE,
 subject_type TEXT NOT NULL, subject_id INTEGER NOT NULL,
 field_name TEXT NOT NULL, value TEXT NOT NULL,
 source_type TEXT NOT NULL, source_ref TEXT NOT NULL DEFAULT '',
 confidence REAL, verification TEXT NOT NULL DEFAULT 'unverified',
 reviewer_id INTEGER REFERENCES cms_users(id), notes TEXT NOT NULL DEFAULT '',
 visibility TEXT NOT NULL DEFAULT 'private', created_at INTEGER NOT NULL,
 CHECK(confidence IS NULL OR (confidence >= 0 AND confidence <= 1))
);
CREATE TABLE IF NOT EXISTS cms_face_candidates(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 owner_id INTEGER NOT NULL REFERENCES cms_users(id) ON DELETE CASCADE,
 candidate_code TEXT NOT NULL UNIQUE,
 status TEXT NOT NULL DEFAULT 'needs_review'
 CHECK(status IN ('needs_review','accepted_as_cluster','split','merged','rejected','uncertain')),
 detector_version TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_face_candidate_media(
 candidate_id INTEGER NOT NULL REFERENCES cms_face_candidates(id) ON DELETE CASCADE,
 image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 x REAL, y REAL, width REAL, height REAL, similarity REAL,
 PRIMARY KEY(candidate_id,image_id),
 CHECK(similarity IS NULL OR (similarity >= 0 AND similarity <= 1))
);
CREATE TABLE IF NOT EXISTS cms_candidate_reviews(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 candidate_id INTEGER NOT NULL REFERENCES cms_face_candidates(id) ON DELETE CASCADE,
 reviewer_id INTEGER NOT NULL REFERENCES cms_users(id),
 decision TEXT NOT NULL, rationale TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_identity_claims(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 candidate_id INTEGER NOT NULL REFERENCES cms_face_candidates(id) ON DELETE CASCADE,
 claimant_id INTEGER NOT NULL REFERENCES cms_users(id),
 proposed_label TEXT NOT NULL,
 consent_basis TEXT NOT NULL,
 consent_confirmed INTEGER NOT NULL CHECK(consent_confirmed IN (0,1)),
 adult_subject_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(adult_subject_confirmed IN (0,1)),
 public_display_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(public_display_confirmed IN (0,1)),
 evidence_text TEXT NOT NULL,
 evidence_ref TEXT NOT NULL DEFAULT '',
 visibility TEXT NOT NULL DEFAULT 'private' CHECK(visibility IN ('private','trusted','public')),
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','revoked')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_identity_reviews(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 claim_id INTEGER NOT NULL REFERENCES cms_identity_claims(id) ON DELETE CASCADE,
 reviewer_id INTEGER NOT NULL REFERENCES cms_users(id),
 decision TEXT NOT NULL CHECK(decision IN ('approved','rejected','more_evidence','revoked')),
 rationale TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_favorites(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES cms_users(id) ON DELETE CASCADE,
 target_type TEXT NOT NULL, target_id INTEGER NOT NULL, created_at INTEGER NOT NULL,
 UNIQUE(user_id,target_type,target_id)
);
CREATE TABLE IF NOT EXISTS cms_comments(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 author_id INTEGER NOT NULL REFERENCES cms_users(id),
 target_type TEXT NOT NULL, target_id INTEGER NOT NULL,
 body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'visible'
 CHECK(status IN ('visible','hidden','deleted')), created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_reports(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 reporter_id INTEGER NOT NULL REFERENCES cms_users(id),
 target_type TEXT NOT NULL, target_id INTEGER NOT NULL,
 reason TEXT NOT NULL, details TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','reviewing','resolved','dismissed')),
 moderator_id INTEGER REFERENCES cms_users(id), resolution TEXT NOT NULL DEFAULT '',
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_moderation_actions(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 moderator_id INTEGER NOT NULL REFERENCES cms_users(id),
 target_type TEXT NOT NULL, target_id INTEGER NOT NULL,
 action TEXT NOT NULL, reason TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_audit_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 actor_id INTEGER REFERENCES cms_users(id),
 action TEXT NOT NULL, target_type TEXT NOT NULL DEFAULT '',
 target_id INTEGER, metadata_json TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cms_auth_limits(
 bucket TEXT PRIMARY KEY, attempts INTEGER NOT NULL, window_start INTEGER NOT NULL, blocked_until INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS cms_galleries_owner_idx ON cms_galleries(owner_id,status,updated_at);
CREATE INDEX IF NOT EXISTS cms_gallery_items_gallery_idx ON cms_gallery_items(gallery_id,sort_order,id);
CREATE INDEX IF NOT EXISTS cms_evidence_subject_idx ON cms_metadata_evidence(subject_type,subject_id,created_at);
CREATE INDEX IF NOT EXISTS cms_candidates_owner_idx ON cms_face_candidates(owner_id,status,updated_at);
CREATE INDEX IF NOT EXISTS cms_candidate_media_image_idx ON cms_face_candidate_media(image_id);
CREATE INDEX IF NOT EXISTS cms_identity_status_idx ON cms_identity_claims(status,created_at);
CREATE INDEX IF NOT EXISTS cms_reports_status_idx ON cms_reports(status,created_at);
CREATE INDEX IF NOT EXISTS cms_audit_target_idx ON cms_audit_events(target_type,target_id,created_at);
"""

def _now():
    return int(time.time())

def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + salt.hex() + "$" + digest.hex()

def _password_verify(encoded: str, password: str) -> bool:
    try:
        kind, n, r, p, salt_hex, digest_hex = encoded.split("$", 5)
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
                             n=int(n), r=int(r), p=int(p), dklen=len(bytes.fromhex(digest_hex)))
        return hmac.compare_digest(got.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

def _json_error(message, status=400):
    return jsonify(ok=False, error=message), status

def _body_limit_error(method, content_length):
    """Return a (message, status) rejection or None for a permitted request body."""
    if method in {"POST", "PUT", "PATCH"} and content_length is None:
        return ("Content-Length is required for this CMS mutation", 411)
    if content_length is not None and content_length > MAX_BODY:
        return ("Request body is too large", 413)
    return None

def _safe_text(value, limit, required=False):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if (required and not value) or len(value) > limit:
        return None
    return value

def _audit(db, actor, action, target_type="", target_id=None, metadata=None):
    db.execute(
        "INSERT INTO cms_audit_events(actor_id,action,target_type,target_id,metadata_json,created_at) VALUES(?,?,?,?,?,?)",
        (actor, action, target_type, target_id, json.dumps(metadata or {}, separators=(",", ":"), ensure_ascii=True)[:2000], _now())
    )

def _rate_limit(db, key, max_attempts=8, window=900, lockout=900):
    now = _now()
    row = db.execute("SELECT * FROM cms_auth_limits WHERE bucket=?", (key,)).fetchone()
    if row and row["blocked_until"] > now:
        return False
    if not row or now - row["window_start"] >= window:
        db.execute("INSERT OR REPLACE INTO cms_auth_limits(bucket,attempts,window_start,blocked_until) VALUES(?,?,?,0)", (key, 1, now))
        return True
    attempts = row["attempts"] + 1
    blocked = now + lockout if attempts > max_attempts else 0
    db.execute("UPDATE cms_auth_limits SET attempts=?,blocked_until=? WHERE bucket=?", (attempts, blocked, key))
    return blocked == 0

def init_cms(app, connection_factory, data_dir):
    """Install the additive CMS schema and register routes on the existing Flask app."""
    data_dir = Path(data_dir)
    secret_path = data_dir / "cms_session_secret"
    data_dir.mkdir(parents=True, exist_ok=True)
    if secret_path.is_symlink():
        raise RuntimeError("CMS session secret must not be a symlink")
    if not secret_path.exists():
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(str(secret_path), flags, 0o600)
        except FileExistsError:
            fd = None
        if fd is not None:
            with os.fdopen(fd, "wb") as secret_file:
                secret_file.write(secrets.token_bytes(48))
                secret_file.flush()
                os.fsync(secret_file.fileno())
    if secret_path.is_symlink() or not secret_path.is_file() or secret_path.stat().st_size != 48:
        raise RuntimeError("CMS session secret is invalid; restore the original 48-byte key or move the invalid file aside")
    try:
        os.chmod(secret_path, 0o600)
    except OSError:
        pass
    if not app.secret_key:
        app.secret_key = secret_path.read_bytes()
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    app.config.setdefault("PERMANENT_SESSION_LIFETIME", timedelta(hours=8))
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("IMAGESPIDER_CMS_COOKIE_SECURE", "0") == "1"

    # Back up the canonical database using SQLite's online backup API before the first CMS migration.
    with connection_factory() as db:
        migrations_exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cms_schema_migrations'").fetchone()
        applied = db.execute("SELECT version FROM cms_schema_migrations WHERE version=1").fetchone() if migrations_exists else None
        if not applied:
            backup_dir = data_dir / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(backup_dir, 0o700)
            except OSError:
                pass
            backup_path = backup_dir / f"before-cms-v1-{_now()}-{secrets.token_hex(3)}.sqlite3"
            target = sqlite3.connect(str(backup_path))
            try:
                db.backup(target)
            finally:
                target.close()
            try:
                os.chmod(backup_path, 0o600)
            except OSError:
                pass
            db.executescript(SCHEMA)
            checksum = hashlib.sha256(SCHEMA.encode()).hexdigest()
            db.execute("INSERT OR IGNORE INTO cms_schema_migrations(version,applied_at,checksum) VALUES(1,?,?)", (_now(), checksum))
        db.commit()

    bp = Blueprint("model_cms", __name__)

    @bp.after_request
    def cms_response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    def current_user(db=None):
        uid = session.get("cms_uid")
        ver = session.get("cms_sv")
        if not uid or not ver:
            return None
        own = db is None
        db = db or connection_factory()
        try:
            row = db.execute("SELECT id,username,email,role,status,session_version FROM cms_users WHERE id=?", (uid,)).fetchone()
            if not row or row["status"] != "active" or row["session_version"] != ver:
                session.clear()
                return None
            return {k: row[k] for k in ("id","username","email","role")}
        finally:
            if own:
                db.close()

    def login_required(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                return _json_error("Authentication required", 401)
            request.cms_user = user
            return fn(*args, **kwargs)
        return wrapped

    def roles_required(*roles):
        def decorate(fn):
            @functools.wraps(fn)
            @login_required
            def wrapped(*args, **kwargs):
                if request.cms_user["role"] not in roles:
                    return _json_error("Insufficient permission", 403)
                return fn(*args, **kwargs)
            return wrapped
        return decorate

    @bp.before_request
    def cms_security():
        if request.path.startswith("/api/"):
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                token = session.get("cms_csrf")
                supplied = request.headers.get("X-CSRF-Token", "")
                if not token or not supplied or not hmac.compare_digest(token, supplied):
                    return _json_error("CSRF validation failed", 403)
            rejection = _body_limit_error(request.method, request.content_length)
            if rejection:
                return _json_error(*rejection)

    @bp.get("/cms")
    def cms_home():
        return current_app.send_static_file("cms.html")

    @bp.get("/api/cms/session")
    def cms_session():
        user = current_user()
        if not session.get("cms_csrf"):
            session["cms_csrf"] = secrets.token_urlsafe(32)
        with connection_factory() as db:
            count = db.execute("SELECT COUNT(*) FROM cms_users").fetchone()[0]
        return jsonify(authenticated=bool(user), user=user, csrf=session["cms_csrf"],
                       registration_open=(count == 0 or os.environ.get("IMAGESPIDER_CMS_REGISTRATION") == "1"))

    @bp.post("/api/cms/register")
    def register():
        data = request.get_json(silent=True) or {}
        username = _safe_text(data.get("username"), 32, True)
        password = data.get("password")
        email = _safe_text(data.get("email", ""), 254)
        if not username or not USERNAME_RE.fullmatch(username):
            return _json_error("Username must be 3–32 letters, numbers, dots, underscores, or hyphens")
        if not isinstance(password, str) or len(password) < 12 or len(password) > 256:
            return _json_error("Password must be 12–256 characters")
        if email is None or (email and ("@" not in email or len(email) > 254)):
            return _json_error("Enter a valid email address")
        remote = request.remote_addr or "local"
        bucket = hashlib.sha256((remote + str(app.secret_key)).encode()).hexdigest()
        with connection_factory() as db:
            if not _rate_limit(db, "register:" + bucket, 5, 3600, 3600):
                db.commit()
                return _json_error("Registration temporarily rate-limited", 429)
            count = db.execute("SELECT COUNT(*) FROM cms_users").fetchone()[0]
            if count and os.environ.get("IMAGESPIDER_CMS_REGISTRATION") != "1":
                return _json_error("Registration is closed", 403)
            role = "administrator" if count == 0 else "member"
            now = _now()
            try:
                cur = db.execute("INSERT INTO cms_users(username,email,password_hash,role,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                                 (username,email or None,_password_hash(password),role,now,now))
                uid = cur.lastrowid
                db.execute("INSERT INTO cms_profiles(user_id,display_name,created_at,updated_at) VALUES(?,?,?,?)",(uid,username,now,now))
                _audit(db, uid, "account.registered", "user", uid, {"role": role})
            except sqlite3.IntegrityError:
                return _json_error("Username or email is already registered", 409)
            db.commit()
        session.clear()
        session["cms_uid"] = uid
        session["cms_sv"] = 1
        session["cms_csrf"] = secrets.token_urlsafe(32)
        session.permanent = True
        return jsonify(ok=True,user={"id":uid,"username":username,"role":role},csrf=session["cms_csrf"]),201

    @bp.post("/api/cms/login")
    def login():
        data = request.get_json(silent=True) or {}
        username = _safe_text(data.get("username"), 254, True)
        password = data.get("password")
        if not username or not isinstance(password,str) or len(password)>256:
            return _json_error("Invalid username or password",400)
        remote = request.remote_addr or "local"
        bucket = hashlib.sha256((remote + ":" + username.casefold() + str(app.secret_key)).encode()).hexdigest()
        with connection_factory() as db:
            if not _rate_limit(db, "login:" + bucket, 8, 900, 900):
                db.commit()
                return _json_error("Too many login attempts. Try again later.",429)
            row = db.execute("SELECT * FROM cms_users WHERE username=? COLLATE NOCASE",(username,)).fetchone()
            if not row or row["status"]!="active" or not _password_verify(row["password_hash"],password):
                db.commit()
                return _json_error("Invalid username or password",401)
            _audit(db,row["id"],"account.login","user",row["id"])
            user = dict(row)
            db.commit()
        session.clear()
        session["cms_uid"] = user["id"]
        session["cms_sv"] = user["session_version"]
        session["cms_csrf"] = secrets.token_urlsafe(32)
        session.permanent = True
        return jsonify(ok=True,user={"id":user["id"],"username":user["username"],"role":user["role"]},csrf=session["cms_csrf"])


    @bp.post("/api/cms/account/password")
    @login_required
    def change_password():
        d=request.get_json(silent=True) or {}
        old=d.get("current_password"); new=d.get("new_password")
        if not isinstance(old,str) or not isinstance(new,str) or len(new)<12 or len(new)>256:
            return _json_error("Current password and a new 12–256 character password are required")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            row=db.execute("SELECT password_hash,session_version FROM cms_users WHERE id=?",(uid,)).fetchone()
            if not row or not _password_verify(row["password_hash"],old):
                return _json_error("Current password is incorrect",403)
            version=row["session_version"]+1
            db.execute("UPDATE cms_users SET password_hash=?,session_version=?,updated_at=? WHERE id=?",(_password_hash(new),version,_now(),uid))
            _audit(db,uid,"account.password_changed","user",uid);db.commit()
        session["cms_sv"]=version
        session["cms_csrf"]=secrets.token_urlsafe(32)
        return jsonify(ok=True,csrf=session["cms_csrf"])

    @bp.post("/api/cms/logout")
    @login_required
    def logout():
        uid=request.cms_user["id"]
        with connection_factory() as db:
            db.execute("UPDATE cms_users SET session_version=session_version+1,updated_at=? WHERE id=?",(_now(),uid))
            _audit(db,uid,"account.logout","user",uid);db.commit()
        session.clear()
        return jsonify(ok=True)

    @bp.get("/api/cms/dashboard")
    @login_required
    def dashboard():
        u=request.cms_user
        with connection_factory() as db:
            galleries=db.execute("SELECT COUNT(*) FROM cms_galleries WHERE owner_id=? AND status='active'",(u["id"],)).fetchone()[0]
            candidates=db.execute("SELECT COUNT(*) FROM cms_face_candidates WHERE owner_id=? AND status IN ('needs_review','uncertain')",(u["id"],)).fetchone()[0]
            claims=db.execute("SELECT COUNT(*) FROM cms_identity_claims WHERE claimant_id=? AND status='pending'",(u["id"],)).fetchone()[0]
            reports=db.execute("SELECT COUNT(*) FROM cms_reports WHERE status IN ('open','reviewing')").fetchone()[0] if u["role"] in ("moderator","administrator") else None
            media=db.execute("SELECT (SELECT COUNT(*) FROM images)+(SELECT COUNT(*) FROM videos)").fetchone()[0]
        return jsonify(galleries=galleries,candidates=candidates,pending_claims=claims,open_reports=reports,indexed_media=media,role=u["role"])

    @bp.get("/api/cms/profile")
    @login_required
    def get_profile():
        with connection_factory() as db:
            row=db.execute("SELECT p.*,u.username FROM cms_profiles p JOIN cms_users u ON u.id=p.user_id WHERE p.user_id=?",(request.cms_user["id"],)).fetchone()
        return jsonify(profile=dict(row) if row else None)

    @bp.patch("/api/cms/profile")
    @login_required
    def update_profile():
        data=request.get_json(silent=True) or {}
        display=_safe_text(data.get("display_name",""),80)
        bio=_safe_text(data.get("bio",""),2000)
        visibility=data.get("visibility","private")
        if display is None or bio is None or visibility not in ("private","public"):
            return _json_error("Invalid profile fields")
        uid=request.cms_user["id"]; now=_now()
        with connection_factory() as db:
            db.execute("UPDATE cms_profiles SET display_name=?,bio=?,visibility=?,updated_at=? WHERE user_id=?",(display,bio,visibility,now,uid))
            _audit(db,uid,"profile.updated","profile",uid,{"visibility":visibility})
            db.commit()
        return jsonify(ok=True)

    @bp.get("/api/cms/galleries")
    @login_required
    def galleries():
        uid=request.cms_user["id"]
        with connection_factory() as db:
            rows=db.execute("""SELECT g.id,g.slug,g.title,g.description,g.visibility,g.status,g.created_at,g.updated_at,
                COUNT(i.id) AS item_count FROM cms_galleries g LEFT JOIN cms_gallery_items i ON i.gallery_id=g.id
                WHERE g.owner_id=? AND g.status='active' GROUP BY g.id ORDER BY g.updated_at DESC""",(uid,)).fetchall()
        return jsonify(galleries=[dict(r) for r in rows])

    @bp.post("/api/cms/galleries")
    @login_required
    def create_gallery():
        data=request.get_json(silent=True) or {}
        title=_safe_text(data.get("title"),100,True); desc=_safe_text(data.get("description",""),1000)
        visibility=data.get("visibility","private")
        if not title or desc is None or visibility not in VISIBILITIES:
            return _json_error("A title and valid visibility are required")
        slug=re.sub(r"[^a-z0-9]+","-",title.lower()).strip("-")[:80] or secrets.token_hex(4)
        uid=request.cms_user["id"]; now=_now()
        share_token=secrets.token_urlsafe(32) if visibility=="unlisted" else None
        share_hash=hashlib.sha256(share_token.encode()).hexdigest() if share_token else None
        with connection_factory() as db:
            if not _rate_limit(db,f"gallery:user:{uid}",20,3600,3600):
                db.commit();return _json_error("Gallery creation rate limit reached",429)
            try:
                cur=db.execute("INSERT INTO cms_galleries(owner_id,slug,title,description,visibility,share_token_hash,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",(uid,slug,title,desc,visibility,share_hash,now,now))
            except sqlite3.IntegrityError:
                slug += "-" + secrets.token_hex(3)
                cur=db.execute("INSERT INTO cms_galleries(owner_id,slug,title,description,visibility,share_token_hash,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",(uid,slug,title,desc,visibility,share_hash,now,now))
            gid=cur.lastrowid; _audit(db,uid,"gallery.created","gallery",gid,{"visibility":visibility}); db.commit()
        share_url=f"/cms#share={share_token}" if share_token else None
        return jsonify(ok=True,id=gid,slug=slug,share_url=share_url),201

    def _gallery_access(db, gallery_id, user):
        row=db.execute("SELECT * FROM cms_galleries WHERE id=? AND status='active'",(gallery_id,)).fetchone()
        if not row:return None
        if row["owner_id"]==user["id"] or user["role"]=="administrator":return row
        if row["visibility"]=="public":return row
        return None

    @bp.get("/api/cms/galleries/<int:gallery_id>")
    @login_required
    def get_gallery(gallery_id):
        with connection_factory() as db:
            g=_gallery_access(db,gallery_id,request.cms_user)
            if not g:return _json_error("Gallery not found",404)
            rows=db.execute("SELECT * FROM cms_gallery_items WHERE gallery_id=? ORDER BY sort_order,id",(gallery_id,)).fetchall()
            items=[]
            for item in rows:
                r=dict(item)
                if r["media_type"]=="image":
                    media=db.execute("SELECT id,title,alt,filename,added_at FROM images WHERE id=?",(r["media_id"],)).fetchone()
                    r["media"]=dict(media) if media else None
                    r["preview"]=f"/api/local/{r['media_id']}" if media else None
                else:
                    media=db.execute("SELECT id,title,filename,added_at FROM videos WHERE id=?",(r["media_id"],)).fetchone()
                    r["media"]=dict(media) if media else None
                    r["preview"]=f"/api/local-video/{r['media_id']}" if media else None
                if r["media"]:items.append(r)
        result=dict(g); result.pop("owner_id",None); result.pop("share_token_hash",None)
        return jsonify(gallery=result,items=items)

    @bp.post("/api/cms/galleries/<int:gallery_id>/items")
    @login_required
    def add_gallery_item(gallery_id):
        data=request.get_json(silent=True) or {}
        media_type=data.get("media_type"); media_id=data.get("media_id")
        caption=_safe_text(data.get("caption",""),500)
        try: media_id=int(media_id)
        except (TypeError,ValueError): return _json_error("media_id must be an integer")
        if media_type not in ("image","video") or media_id<1 or caption is None:return _json_error("Invalid media item")
        uid=request.cms_user["id"]; now=_now()
        with connection_factory() as db:
            g=db.execute("SELECT * FROM cms_galleries WHERE id=? AND owner_id=? AND status='active'",(gallery_id,uid)).fetchone()
            if not g and request.cms_user["role"]=="administrator":g=db.execute("SELECT * FROM cms_galleries WHERE id=? AND status='active'",(gallery_id,)).fetchone()
            if not g:return _json_error("Gallery not found",404)
            table="images" if media_type=="image" else "videos"
            if not db.execute(f"SELECT id FROM {table} WHERE id=?",(media_id,)).fetchone():return _json_error("Indexed media not found",404)
            try:
                db.execute("INSERT INTO cms_gallery_items(gallery_id,media_type,media_id,caption,created_at) VALUES(?,?,?,?,?)",(gallery_id,media_type,media_id,caption,now))
            except sqlite3.IntegrityError:return _json_error("Media is already in this gallery",409)
            db.execute("UPDATE cms_galleries SET updated_at=? WHERE id=?",(now,gallery_id))
            _audit(db,uid,"gallery.item_added","gallery",gallery_id,{"media_type":media_type,"media_id":media_id})
            db.commit()
        return jsonify(ok=True),201

    @bp.delete("/api/cms/galleries/<int:gallery_id>/items/<int:item_id>")
    @login_required
    def remove_gallery_item(gallery_id,item_id):
        uid=request.cms_user["id"]
        with connection_factory() as db:
            g=db.execute("SELECT owner_id FROM cms_galleries WHERE id=?",(gallery_id,)).fetchone()
            if not g or (g["owner_id"]!=uid and request.cms_user["role"]!="administrator"):return _json_error("Gallery not found",404)
            db.execute("DELETE FROM cms_gallery_items WHERE id=? AND gallery_id=?",(item_id,gallery_id))
            db.execute("UPDATE cms_galleries SET updated_at=? WHERE id=?",(_now(),gallery_id))
            _audit(db,uid,"gallery.item_removed","gallery",gallery_id,{"item_id":item_id});db.commit()
        return jsonify(ok=True)

    @bp.patch("/api/cms/galleries/<int:gallery_id>")
    @login_required
    def update_gallery(gallery_id):
        data=request.get_json(silent=True) or {}
        title=_safe_text(data.get("title"),100,True); desc=_safe_text(data.get("description",""),1000)
        visibility=data.get("visibility","private")
        if not title or desc is None or visibility not in VISIBILITIES:return _json_error("Invalid gallery fields")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            g=db.execute("SELECT owner_id FROM cms_galleries WHERE id=? AND status='active'",(gallery_id,)).fetchone()
            if not g or (g["owner_id"]!=uid and request.cms_user["role"]!="administrator"):return _json_error("Gallery not found",404)
            share_token=None
            if visibility=="unlisted":
                existing=db.execute("SELECT share_token_hash FROM cms_galleries WHERE id=?",(gallery_id,)).fetchone()
                if not existing["share_token_hash"]:
                    share_token=secrets.token_urlsafe(32)
                    share_hash=hashlib.sha256(share_token.encode()).hexdigest()
                else:
                    share_hash=existing["share_token_hash"]
            else:
                share_hash=None
            db.execute("UPDATE cms_galleries SET title=?,description=?,visibility=?,share_token_hash=?,updated_at=? WHERE id=?",(title,desc,visibility,share_hash,_now(),gallery_id))
            _audit(db,uid,"gallery.updated","gallery",gallery_id,{"visibility":visibility});db.commit()
        return jsonify(ok=True,share_url=(f"/cms#share={share_token}" if share_token else None))

    @bp.delete("/api/cms/galleries/<int:gallery_id>")
    @login_required
    def delete_gallery(gallery_id):
        uid=request.cms_user["id"]
        with connection_factory() as db:
            g=db.execute("SELECT owner_id FROM cms_galleries WHERE id=? AND status='active'",(gallery_id,)).fetchone()
            if not g or (g["owner_id"]!=uid and request.cms_user["role"]!="administrator"):return _json_error("Gallery not found",404)
            db.execute("UPDATE cms_galleries SET status='deleted',updated_at=? WHERE id=?",(_now(),gallery_id))
            _audit(db,uid,"gallery.deleted","gallery",gallery_id);db.commit()
        return jsonify(ok=True)


    @bp.get("/api/cms/directory")
    def public_directory():
        limit=max(1,min(request.args.get("limit",60,type=int),100))
        with connection_factory() as db:
            rows=db.execute("""SELECT u.id AS profile_id,u.username,p.display_name,p.bio,p.updated_at
                FROM cms_profiles p JOIN cms_users u ON u.id=p.user_id
                WHERE p.visibility='public' AND u.status='active'
                ORDER BY p.display_name COLLATE NOCASE LIMIT ?""",(limit,)).fetchall()
        return jsonify(profiles=[dict(r) for r in rows])


    @bp.get("/api/cms/public/galleries")
    def public_galleries():
        limit=max(1,min(request.args.get("limit",60,type=int),100))
        with connection_factory() as db:
            rows=db.execute("""SELECT g.id,g.title,g.description,g.updated_at,u.username,
                CASE WHEN p.visibility='public' THEN p.display_name ELSE u.username END AS display_name,
                COUNT(i.id) AS item_count FROM cms_galleries g
                JOIN cms_users u ON u.id=g.owner_id JOIN cms_profiles p ON p.user_id=u.id
                LEFT JOIN cms_gallery_items i ON i.gallery_id=g.id
                WHERE g.visibility='public' AND g.status='active' AND u.status='active'
                GROUP BY g.id ORDER BY g.updated_at DESC LIMIT ?""",(limit,)).fetchall()
        return jsonify(galleries=[dict(r) for r in rows])

    @bp.get("/api/cms/public/<username>")
    def public_profile(username):
        with connection_factory() as db:
            row=db.execute("""SELECT u.username,p.display_name,p.bio,p.visibility
                FROM cms_users u JOIN cms_profiles p ON p.user_id=u.id
                WHERE u.username=? COLLATE NOCASE AND u.status='active'""",(username,)).fetchone()
            if not row or row["visibility"]!="public":return _json_error("Profile not found",404)
            galleries=db.execute("""SELECT id,slug,title,description,updated_at
                FROM cms_galleries WHERE owner_id=(SELECT user_id FROM cms_profiles
                JOIN cms_users ON cms_users.id=cms_profiles.user_id WHERE cms_users.username=? COLLATE NOCASE)
                AND visibility='public' AND status='active' ORDER BY updated_at DESC""",(username,)).fetchall()
        return jsonify(profile=dict(row),galleries=[dict(g) for g in galleries])

    @bp.get("/api/cms/public/galleries/<int:gallery_id>")
    def public_gallery(gallery_id):
        with connection_factory() as db:
            g=db.execute("SELECT id,title,description,visibility,owner_id FROM cms_galleries WHERE id=? AND status='active' AND visibility='public'",(gallery_id,)).fetchone()
            if not g:return _json_error("Gallery not found",404)
            items=db.execute("SELECT id,media_type,media_id,sort_order,caption FROM cms_gallery_items WHERE gallery_id=? ORDER BY sort_order,id",(gallery_id,)).fetchall()
            output=[]
            for item in items:
                x=dict(item)
                if x["media_type"]=="image":
                    m=db.execute("SELECT id,title,alt,filename FROM images WHERE id=?",(x["media_id"],)).fetchone()
                    x["preview"]=f"/api/local/{x['media_id']}" if m else None
                else:
                    m=db.execute("SELECT id,title,filename FROM videos WHERE id=?",(x["media_id"],)).fetchone()
                    x["preview"]=f"/api/local-video/{x['media_id']}" if m else None
                if m:
                    x["media"]=dict(m);output.append(x)
        result=dict(g);result.pop("owner_id",None)
        return jsonify(gallery=result,items=output)


    @bp.get("/api/cms/shared/galleries")
    def shared_gallery():
        token=request.headers.get("X-Gallery-Share","")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,64}",token):return _json_error("Gallery not found",404)
        token_hash=hashlib.sha256(token.encode()).hexdigest()
        with connection_factory() as db:
            g=db.execute("SELECT id,title,description,visibility FROM cms_galleries WHERE share_token_hash=? AND visibility='unlisted' AND status='active'",(token_hash,)).fetchone()
            if not g:return _json_error("Gallery not found",404)
            rows=db.execute("SELECT id,media_type,media_id,sort_order,caption FROM cms_gallery_items WHERE gallery_id=? ORDER BY sort_order,id",(g["id"],)).fetchall()
            items=[]
            for item in rows:
                x=dict(item)
                if x["media_type"]=="image":
                    m=db.execute("SELECT id,title,alt,filename FROM images WHERE id=?",(x["media_id"],)).fetchone()
                    x["preview"]=f"/api/local/{x['media_id']}" if m else None
                else:
                    m=db.execute("SELECT id,title,filename FROM videos WHERE id=?",(x["media_id"],)).fetchone()
                    x["preview"]=f"/api/local-video/{x['media_id']}" if m else None
                if m:x["media"]=dict(m);items.append(x)
        return jsonify(gallery=dict(g),items=items)

    @bp.get("/api/cms/galleries/<int:gallery_id>/comments")
    @login_required
    def list_comments(gallery_id):
        uid=request.cms_user["id"]
        with connection_factory() as db:
            g=_gallery_access(db,gallery_id,request.cms_user)
            if not g:return _json_error("Gallery not found",404)
            rows=db.execute("""SELECT c.id,c.author_id,u.username,c.body,c.created_at
                FROM cms_comments c JOIN cms_users u ON u.id=c.author_id
                WHERE c.target_type='gallery' AND c.target_id=? AND c.status='visible'
                ORDER BY c.created_at LIMIT 100""",(gallery_id,)).fetchall()
        return jsonify(comments=[dict(r) for r in rows])

    @bp.post("/api/cms/galleries/<int:gallery_id>/comments")
    @login_required
    def add_comment(gallery_id):
        d=request.get_json(silent=True) or {}; body=_safe_text(d.get("body"),2000,True)
        if not body:return _json_error("Comment cannot be empty")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if not _rate_limit(db,f"comment:user:{uid}",20,600,600):
                db.commit();return _json_error("Comment rate limit reached",429)
            g=_gallery_access(db,gallery_id,request.cms_user)
            if not g:return _json_error("Gallery not found",404)
            cur=db.execute("INSERT INTO cms_comments(author_id,target_type,target_id,body,created_at) VALUES(?,'gallery',?,?,?)",(uid,gallery_id,body,_now()))
            _audit(db,uid,"comment.created","gallery",gallery_id,{"comment_id":cur.lastrowid});db.commit()
        return jsonify(ok=True,id=cur.lastrowid),201

    @bp.post("/api/cms/favorites")
    @login_required
    def favorite():
        d=request.get_json(silent=True) or {}; target_type=d.get("target_type")
        try: target_id=int(d.get("target_id"))
        except (TypeError,ValueError):return _json_error("target_id must be an integer")
        if target_type not in ("gallery","profile") or target_id<1:return _json_error("Invalid favorite target")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if target_type=="gallery":
                exists=db.execute("SELECT id FROM cms_galleries WHERE id=? AND status='active' AND visibility='public'",(target_id,)).fetchone()
            else:
                exists=db.execute("SELECT user_id FROM cms_profiles WHERE user_id=? AND visibility='public'",(target_id,)).fetchone()
            if not exists:return _json_error("Target not found",404)
            row=db.execute("SELECT id FROM cms_favorites WHERE user_id=? AND target_type=? AND target_id=?",(uid,target_type,target_id)).fetchone()
            if row:
                db.execute("DELETE FROM cms_favorites WHERE id=?",(row["id"],));active=False
            else:
                db.execute("INSERT INTO cms_favorites(user_id,target_type,target_id,created_at) VALUES(?,?,?,?)",(uid,target_type,target_id,_now()));active=True
            db.commit()
        return jsonify(ok=True,favorited=active)

    @bp.get("/api/cms/favorites")
    @login_required
    def list_favorites():
        with connection_factory() as db:
            rows=db.execute("""SELECT f.target_type,f.target_id,f.created_at,
                CASE WHEN f.target_type='gallery' THEN g.title ELSE p.display_name END AS label,
                u.username FROM cms_favorites f
                LEFT JOIN cms_galleries g ON f.target_type='gallery' AND g.id=f.target_id
                LEFT JOIN cms_profiles p ON f.target_type='profile' AND p.user_id=f.target_id
                LEFT JOIN cms_users u ON f.target_type='profile' AND u.id=f.target_id
                WHERE f.user_id=? ORDER BY f.created_at DESC""",(request.cms_user["id"],)).fetchall()
        return jsonify(favorites=[dict(r) for r in rows])

    @bp.post("/api/cms/moderation/comments/<int:comment_id>")
    @roles_required("moderator","administrator")
    def moderate_comment(comment_id):
        d=request.get_json(silent=True) or {}; action=d.get("action")
        reason=_safe_text(d.get("reason"),1000,True)
        if action not in ("hide","restore","delete") or not reason:return _json_error("Action and reason are required")
        status={"hide":"hidden","restore":"visible","delete":"deleted"}[action]
        uid=request.cms_user["id"]
        with connection_factory() as db:
            row=db.execute("SELECT * FROM cms_comments WHERE id=?",(comment_id,)).fetchone()
            if not row:return _json_error("Comment not found",404)
            db.execute("UPDATE cms_comments SET status=? WHERE id=?",(status,comment_id))
            db.execute("INSERT INTO cms_moderation_actions(moderator_id,target_type,target_id,action,reason,created_at) VALUES(?,?,?,?,?,?)",(uid,"comment",comment_id,action,reason,_now()))
            _audit(db,uid,"moderation.comment_"+action,"comment",comment_id);db.commit()
        return jsonify(ok=True,status=status)

    @bp.post("/api/cms/evidence")
    @login_required
    def add_evidence():
        d=request.get_json(silent=True) or {}
        subject_type=d.get("subject_type"); subject_id=d.get("subject_id")
        field=_safe_text(d.get("field_name"),80,True); value=_safe_text(d.get("value"),1000,True)
        source_type=_safe_text(d.get("source_type"),40,True); source_ref=_safe_text(d.get("source_ref",""),500)
        notes=_safe_text(d.get("notes",""),1000); confidence=d.get("confidence")
        if subject_type not in ("profile","gallery","candidate") or not field or not value or not source_type or source_ref is None or notes is None:return _json_error("Invalid evidence fields")
        try: subject_id=int(subject_id)
        except (TypeError,ValueError):return _json_error("subject_id must be an integer")
        if confidence is not None and (not isinstance(confidence,(int,float)) or not 0<=confidence<=1):return _json_error("confidence must be between 0 and 1")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if not _rate_limit(db,f"evidence:user:{uid}",40,3600,3600):
                db.commit();return _json_error("Evidence submission rate limit reached",429)
            cur=db.execute("INSERT INTO cms_metadata_evidence(owner_id,subject_type,subject_id,field_name,value,source_type,source_ref,confidence,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(uid,subject_type,subject_id,field,value,source_type,source_ref,confidence,notes,_now()))
            _audit(db,uid,"metadata.evidence_added",subject_type,subject_id,{"field":field,"source_type":source_type});db.commit()
            eid=cur.lastrowid
        return jsonify(ok=True,id=eid,verification="unverified"),201

    @bp.get("/api/cms/evidence/<subject_type>/<int:subject_id>")
    @login_required
    def list_evidence(subject_type,subject_id):
        if subject_type not in ("profile","gallery","candidate"):return _json_error("Invalid subject",400)
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if request.cms_user["role"]=="administrator":
                rows=db.execute("SELECT * FROM cms_metadata_evidence WHERE subject_type=? AND subject_id=? ORDER BY created_at DESC",(subject_type,subject_id)).fetchall()
                _audit(db,uid,"metadata.evidence_accessed",subject_type,subject_id);db.commit()
            else:
                rows=db.execute("SELECT * FROM cms_metadata_evidence WHERE subject_type=? AND subject_id=? AND (owner_id=? OR visibility='public') ORDER BY created_at DESC",(subject_type,subject_id,uid)).fetchall()
        return jsonify(evidence=[dict(r) for r in rows])

    @bp.post("/api/cms/candidates")
    @login_required
    def create_candidate():
        d=request.get_json(silent=True) or {}
        ids=d.get("image_ids"); version=_safe_text(d.get("detector_version",""),80)
        if not isinstance(ids,list) or not ids or len(ids)>100 or version is None:return _json_error("Provide 1–100 indexed image_ids")
        try: ids=list(dict.fromkeys(int(x) for x in ids))
        except (ValueError,TypeError):return _json_error("Every image_id must be an integer")
        if any(x<1 for x in ids):return _json_error("Image IDs must be positive")
        uid=request.cms_user["id"]; code="Candidate-"+secrets.token_hex(6).upper(); now=_now()
        with connection_factory() as db:
            if not _rate_limit(db,f"candidate:user:{uid}",30,3600,3600):
                db.commit();return _json_error("Candidate creation rate limit reached",429)
            rows=db.execute(f"SELECT id FROM images WHERE id IN ({','.join('?' for _ in ids)})",ids).fetchall()
            if len(rows)!=len(ids):return _json_error("One or more images are not indexed",404)
            cur=db.execute("INSERT INTO cms_face_candidates(owner_id,candidate_code,detector_version,created_at,updated_at) VALUES(?,?,?,?,?)",(uid,code,version,now,now))
            cid=cur.lastrowid
            db.executemany("INSERT INTO cms_face_candidate_media(candidate_id,image_id) VALUES(?,?)",[(cid,x) for x in ids])
            _audit(db,uid,"candidate.created","candidate",cid,{"image_count":len(ids)});db.commit()
        return jsonify(ok=True,id=cid,candidate_code=code,status="needs_review"),201

    @bp.get("/api/cms/candidates")
    @login_required
    def list_candidates():
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if request.cms_user["role"]=="administrator":
                rows=db.execute("""SELECT c.*,COUNT(m.image_id) image_count FROM cms_face_candidates c
                    LEFT JOIN cms_face_candidate_media m ON m.candidate_id=c.id
                    GROUP BY c.id ORDER BY c.updated_at DESC""").fetchall()
                _audit(db,uid,"candidate.listed","candidate",None,{"scope":"all"});db.commit()
            else:
                rows=db.execute("""SELECT c.*,COUNT(m.image_id) image_count FROM cms_face_candidates c
                    LEFT JOIN cms_face_candidate_media m ON m.candidate_id=c.id
                    WHERE c.owner_id=? GROUP BY c.id ORDER BY c.updated_at DESC""",(uid,)).fetchall()
        return jsonify(candidates=[dict(r) for r in rows])

    @bp.get("/api/cms/candidates/<int:candidate_id>")
    @login_required
    def get_candidate(candidate_id):
        uid=request.cms_user["id"]
        with connection_factory() as db:
            c=db.execute("SELECT * FROM cms_face_candidates WHERE id=? AND (owner_id=? OR ?='administrator')",(candidate_id,uid,request.cms_user["role"])).fetchone()
            if not c:return _json_error("Candidate not found",404)
            _audit(db,uid,"candidate.viewed","candidate",candidate_id,{"owner_id":c["owner_id"]});db.commit()
            media=db.execute("""SELECT m.image_id,m.x,m.y,m.width,m.height,m.similarity,i.title,i.filename,i.added_at
                FROM cms_face_candidate_media m JOIN images i ON i.id=m.image_id WHERE m.candidate_id=?""",(candidate_id,)).fetchall()
            reviews=db.execute("SELECT decision,rationale,created_at FROM cms_candidate_reviews WHERE candidate_id=? ORDER BY id DESC",(candidate_id,)).fetchall()
        return jsonify(candidate=dict(c),media=[dict(x) for x in media],reviews=[dict(x) for x in reviews],
                       warning="Visual grouping is approximate and does not establish identity.")

    @bp.post("/api/cms/candidates/<int:candidate_id>/review")
    @login_required
    def review_candidate(candidate_id):
        d=request.get_json(silent=True) or {}
        decision=d.get("decision"); rationale=_safe_text(d.get("rationale",""),1000)
        allowed={"accepted_as_cluster","split","merged","rejected","uncertain"}
        if decision not in allowed or rationale is None:return _json_error("Invalid review decision")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            c=db.execute("SELECT * FROM cms_face_candidates WHERE id=? AND (owner_id=? OR ?='administrator')",(candidate_id,uid,request.cms_user["role"])).fetchone()
            if not c:return _json_error("Candidate not found",404)
            db.execute("UPDATE cms_face_candidates SET status=?,updated_at=? WHERE id=?",(decision,_now(),candidate_id))
            db.execute("INSERT INTO cms_candidate_reviews(candidate_id,reviewer_id,decision,rationale,created_at) VALUES(?,?,?,?,?)",(candidate_id,uid,decision,rationale,_now()))
            _audit(db,uid,"candidate.reviewed","candidate",candidate_id,{"decision":decision});db.commit()
        return jsonify(ok=True,status=decision)


    @bp.post("/api/cms/candidates/<int:candidate_id>/split")
    @login_required
    def split_candidate(candidate_id):
        d=request.get_json(silent=True) or {}; selected=d.get("image_ids")
        rationale=_safe_text(d.get("rationale",""),1000,True)
        if not isinstance(selected,list) or not selected or len(selected)>1000 or not rationale:
            return _json_error("Select one or more images and provide a review note")
        try: selected=list(dict.fromkeys(int(x) for x in selected))
        except (ValueError,TypeError):return _json_error("Every image_id must be an integer")
        uid=request.cms_user["id"]; now=_now()
        with connection_factory() as db:
            parent=db.execute("SELECT * FROM cms_face_candidates WHERE id=? AND owner_id=?",(candidate_id,uid)).fetchone()
            if not parent:return _json_error("Candidate not found",404)
            if db.execute("SELECT 1 FROM cms_identity_claims WHERE candidate_id=? LIMIT 1",(candidate_id,)).fetchone():
                return _json_error("Resolve or revoke identity claims before splitting this candidate",409)
            placeholders=",".join("?" for _ in selected)
            existing=db.execute(f"SELECT image_id FROM cms_face_candidate_media WHERE candidate_id=? AND image_id IN ({placeholders})",(candidate_id,*selected)).fetchall()
            actual={r["image_id"] for r in existing}
            if len(actual)!=len(selected):return _json_error("Selected media must all belong to this candidate")
            if len(actual)==db.execute("SELECT COUNT(*) FROM cms_face_candidate_media WHERE candidate_id=?",(candidate_id,)).fetchone()[0]:
                return _json_error("A split must leave at least one media item in the original candidate")
            code="Candidate-"+secrets.token_hex(6).upper()
            cur=db.execute("INSERT INTO cms_face_candidates(owner_id,candidate_code,status,detector_version,created_at,updated_at) VALUES(?,?,'needs_review',?,?,?)",(uid,code,parent["detector_version"],now,now))
            new_id=cur.lastrowid
            db.execute(f"UPDATE cms_face_candidate_media SET candidate_id=? WHERE candidate_id=? AND image_id IN ({placeholders})",(new_id,candidate_id,*selected))
            db.execute("UPDATE cms_face_candidates SET status='split',updated_at=? WHERE id=?",(now,candidate_id))
            db.execute("INSERT INTO cms_candidate_reviews(candidate_id,reviewer_id,decision,rationale,created_at) VALUES(?,?,?,?,?)",(candidate_id,uid,"split",rationale,now))
            _audit(db,uid,"candidate.split","candidate",candidate_id,{"new_candidate_id":new_id,"moved_media_count":len(actual)})
            db.commit()
        return jsonify(ok=True,new_candidate_id=new_id,candidate_code=code),201

    @bp.post("/api/cms/candidates/merge")
    @login_required
    def merge_candidates():
        d=request.get_json(silent=True) or {}; ids=d.get("candidate_ids")
        rationale=_safe_text(d.get("rationale",""),1000,True)
        if not isinstance(ids,list) or len(ids)<2 or len(ids)>20 or not rationale:
            return _json_error("Choose 2–20 candidates and provide a review note")
        try:ids=list(dict.fromkeys(int(x) for x in ids))
        except (ValueError,TypeError):return _json_error("Candidate IDs must be integers")
        if len(ids)<2:return _json_error("Choose at least two distinct candidates")
        try: target_id=int(d.get("target_candidate_id",min(ids)))
        except (ValueError,TypeError):return _json_error("target_candidate_id must be an integer")
        if target_id not in ids:return _json_error("Target candidate must be included in candidate_ids")
        uid=request.cms_user["id"];now=_now()
        with connection_factory() as db:
            rows=db.execute(f"SELECT * FROM cms_face_candidates WHERE owner_id=? AND id IN ({','.join('?' for _ in ids)})",(uid,*ids)).fetchall()
            if len(rows)!=len(ids):return _json_error("One or more candidates were not found",404)
            if any(r["status"] in ("rejected","merged") for r in rows):return _json_error("Rejected or already-merged candidates cannot be merged",409)
            if db.execute(f"SELECT 1 FROM cms_identity_claims WHERE candidate_id IN ({','.join('?' for _ in ids)}) LIMIT 1",ids).fetchone():
                return _json_error("Resolve or revoke identity claims before merging these candidates",409)
            keep=target_id
            for cid in ids:
                if cid==keep:continue
                db.execute("INSERT OR IGNORE INTO cms_face_candidate_media(candidate_id,image_id,x,y,width,height,similarity) SELECT ?,image_id,x,y,width,height,similarity FROM cms_face_candidate_media WHERE candidate_id=?",(keep,cid))
                db.execute("DELETE FROM cms_face_candidate_media WHERE candidate_id=?",(cid,))
                db.execute("UPDATE cms_face_candidates SET status='merged',updated_at=? WHERE id=?",(now,cid))
                db.execute("INSERT INTO cms_candidate_reviews(candidate_id,reviewer_id,decision,rationale,created_at) VALUES(?,?,?,?,?)",(cid,uid,"merged",rationale,now))
            db.execute("UPDATE cms_face_candidates SET status='needs_review',updated_at=? WHERE id=?",(now,keep))
            db.execute("INSERT INTO cms_candidate_reviews(candidate_id,reviewer_id,decision,rationale,created_at) VALUES(?,?,?,?,?)",(keep,uid,"merge_received",rationale,now))
            _audit(db,uid,"candidate.merged","candidate",keep,{"source_candidate_ids":ids})
            db.commit()
        return jsonify(ok=True,merged_into=keep)

    @bp.post("/api/cms/evidence/<int:evidence_id>/review")
    @roles_required("administrator")
    def review_evidence(evidence_id):
        d=request.get_json(silent=True) or {}; decision=d.get("decision")
        notes=_safe_text(d.get("notes"),1000,True)
        if decision not in ("verified","rejected","unverified") or not notes:
            return _json_error("Evidence decision and reviewer notes are required")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            row=db.execute("SELECT * FROM cms_metadata_evidence WHERE id=?",(evidence_id,)).fetchone()
            if not row:return _json_error("Evidence not found",404)
            db.execute("UPDATE cms_metadata_evidence SET verification=?,reviewer_id=?,notes=? WHERE id=?",(decision,uid,notes,evidence_id))
            _audit(db,uid,"metadata.evidence_"+decision,"metadata_evidence",evidence_id,{"owner_id":row["owner_id"]})
            db.commit()
        return jsonify(ok=True,verification=decision)

    @bp.post("/api/cms/identity-claims")
    @login_required
    def submit_identity_claim():
        d=request.get_json(silent=True) or {}
        try: cid=int(d.get("candidate_id"))
        except (ValueError,TypeError):return _json_error("candidate_id must be an integer")
        label=_safe_text(d.get("proposed_label"),100,True)
        basis=_safe_text(d.get("consent_basis"),300,True)
        evidence=_safe_text(d.get("evidence_text"),2000,True)
        ref=_safe_text(d.get("evidence_ref",""),500)
        visibility=d.get("visibility","private")
        if not label or not basis or not evidence or ref is None or visibility not in ("private","public"):return _json_error("Identity claim requires a label, consent basis, and evidence")
        if d.get("consent_confirmed") is not True or d.get("adult_subject_confirmed") is not True:
            return _json_error("Explicit consent and adult-subject confirmation are required")
        public_confirmed = d.get("public_display_confirmed") is True
        if visibility=="public" and not public_confirmed:
            return _json_error("Public identity display requires separate explicit confirmation")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if not _rate_limit(db,f"identity-claim:user:{uid}",5,3600,3600):
                db.commit();return _json_error("Identity-claim rate limit reached",429)
            candidate=db.execute("SELECT id,status FROM cms_face_candidates WHERE id=? AND owner_id=?",(cid,uid)).fetchone()
            if not candidate:return _json_error("Candidate not found",404)
            if candidate["status"]!="accepted_as_cluster":return _json_error("Review and accept the anonymous cluster before submitting an identity claim",409)
            cur=db.execute("""INSERT INTO cms_identity_claims(candidate_id,claimant_id,proposed_label,consent_basis,consent_confirmed,adult_subject_confirmed,public_display_confirmed,evidence_text,evidence_ref,visibility,created_at,updated_at)
                VALUES(?,?,?,?,1,?,?,?,?,?,?,?)""",(cid,uid,label,basis,1,int(public_confirmed),evidence,ref,visibility,_now(),_now()))
            _audit(db,uid,"identity.claim_submitted","identity_claim",cur.lastrowid,{"visibility":visibility});db.commit()
        return jsonify(ok=True,id=cur.lastrowid,status="pending"),201

    @bp.get("/api/cms/identity-claims")
    @login_required
    def list_identity_claims():
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if request.cms_user["role"]=="administrator":
                rows=db.execute("SELECT c.*,f.candidate_code,u.username claimant FROM cms_identity_claims c JOIN cms_face_candidates f ON f.id=c.candidate_id JOIN cms_users u ON u.id=c.claimant_id ORDER BY c.created_at DESC LIMIT 200").fetchall()
                _audit(db,uid,"identity.claims_accessed","identity_claim",None,{"scope":"all"});db.commit()
            else:
                rows=db.execute("SELECT c.*,f.candidate_code FROM cms_identity_claims c JOIN cms_face_candidates f ON f.id=c.candidate_id WHERE c.claimant_id=? ORDER BY c.created_at DESC",(uid,)).fetchall()
        return jsonify(claims=[dict(r) for r in rows])

    @bp.post("/api/cms/identity-claims/<int:claim_id>/review")
    @roles_required("administrator")
    def review_identity_claim(claim_id):
        d=request.get_json(silent=True) or {}
        decision=d.get("decision"); rationale=_safe_text(d.get("rationale"),1000,True)
        if decision not in ("approved","rejected","more_evidence","revoked") or not rationale:return _json_error("Decision and rationale are required")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            row=db.execute("SELECT * FROM cms_identity_claims WHERE id=?",(claim_id,)).fetchone()
            if not row:return _json_error("Claim not found",404)
            if decision=="approved" and row["claimant_id"]==uid:
                return _json_error("A different administrator must approve your own identity claim",409)
            if decision=="approved" and (not row["consent_confirmed"] or not row["adult_subject_confirmed"] or not row["consent_basis"] or not row["evidence_text"] or (row["visibility"]=="public" and not row["public_display_confirmed"])):
                return _json_error("Claim lacks required consent, adult-subject, or public-display evidence",409)
            status="pending" if decision=="more_evidence" else decision
            db.execute("UPDATE cms_identity_claims SET status=?,updated_at=? WHERE id=?",(status,_now(),claim_id))
            db.execute("INSERT INTO cms_identity_reviews(claim_id,reviewer_id,decision,rationale,created_at) VALUES(?,?,?,?,?)",(claim_id,uid,decision,rationale,_now()))
            _audit(db,uid,"identity.claim_"+decision,"identity_claim",claim_id,{"claimant_id":row["claimant_id"]});db.commit()
        return jsonify(ok=True,status=status)

    @bp.post("/api/cms/reports")
    @login_required
    def create_report():
        d=request.get_json(silent=True) or {}
        target_type=d.get("target_type"); reason=_safe_text(d.get("reason"),80,True); details=_safe_text(d.get("details",""),1000)
        try: target_id=int(d.get("target_id"))
        except (ValueError,TypeError):return _json_error("target_id must be an integer")
        if target_type not in ("profile","gallery","comment") or not reason or details is None or target_id<1:return _json_error("Invalid report")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            if not _rate_limit(db,f"report:user:{uid}",5,3600,3600):
                db.commit();return _json_error("Report rate limit reached",429)
            table={"profile":"cms_profiles","gallery":"cms_galleries","comment":"cms_comments"}[target_type]
            if not db.execute(f"SELECT 1 FROM {table} WHERE "+("user_id=?" if target_type=="profile" else "id=?"),(target_id,)).fetchone():
                return _json_error("Report target not found",404)
            cur=db.execute("INSERT INTO cms_reports(reporter_id,target_type,target_id,reason,details,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",(uid,target_type,target_id,reason,details,_now(),_now()))
            _audit(db,uid,"report.created",target_type,target_id,{"report_id":cur.lastrowid});db.commit()
        return jsonify(ok=True,id=cur.lastrowid),201

    @bp.get("/api/cms/moderation/reports")
    @roles_required("moderator","administrator")
    def moderation_reports():
        with connection_factory() as db:
            rows=db.execute("SELECT r.*,u.username reporter FROM cms_reports r JOIN cms_users u ON u.id=r.reporter_id WHERE r.status IN ('open','reviewing') ORDER BY r.created_at LIMIT 200").fetchall()
        return jsonify(reports=[dict(r) for r in rows])

    @bp.post("/api/cms/moderation/reports/<int:report_id>")
    @roles_required("moderator","administrator")
    def resolve_report(report_id):
        d=request.get_json(silent=True) or {}
        status=d.get("status"); resolution=_safe_text(d.get("resolution"),1000,True)
        if status not in ("reviewing","resolved","dismissed") or not resolution:return _json_error("Valid status and resolution are required")
        uid=request.cms_user["id"]
        with connection_factory() as db:
            row=db.execute("SELECT * FROM cms_reports WHERE id=?",(report_id,)).fetchone()
            if not row:return _json_error("Report not found",404)
            db.execute("UPDATE cms_reports SET status=?,moderator_id=?,resolution=?,updated_at=? WHERE id=?",(status,uid,resolution,_now(),report_id))
            db.execute("INSERT INTO cms_moderation_actions(moderator_id,target_type,target_id,action,reason,created_at) VALUES(?,?,?,?,?,?)",(uid,row["target_type"],row["target_id"],"report_"+status,resolution,_now()))
            _audit(db,uid,"moderation.report_"+status,row["target_type"],row["target_id"],{"report_id":report_id});db.commit()
        return jsonify(ok=True)

    @bp.get("/api/cms/admin/users")
    @roles_required("administrator")
    def admin_users():
        with connection_factory() as db:
            rows=db.execute("SELECT id,username,email,role,status,created_at,updated_at FROM cms_users ORDER BY id").fetchall()
            _audit(db,request.cms_user["id"],"admin.users_accessed","user",None);db.commit()
        return jsonify(users=[dict(r) for r in rows])

    @bp.patch("/api/cms/admin/users/<int:user_id>")
    @roles_required("administrator")
    def admin_update_user(user_id):
        d=request.get_json(silent=True) or {}
        role=d.get("role"); status=d.get("status")
        if role not in ROLES or status not in ("active","suspended"):return _json_error("Invalid role or status")
        if user_id==request.cms_user["id"] and (role!="administrator" or status!="active"):return _json_error("Cannot remove your own administrator access")
        with connection_factory() as db:
            row=db.execute("SELECT id FROM cms_users WHERE id=?",(user_id,)).fetchone()
            if not row:return _json_error("User not found",404)
            if role!="administrator" or status!="active":
                active_admins=db.execute("SELECT COUNT(*) FROM cms_users WHERE role='administrator' AND status='active'").fetchone()[0]
                target_admin=db.execute("SELECT role,status FROM cms_users WHERE id=?",(user_id,)).fetchone()
                if target_admin["role"]=="administrator" and target_admin["status"]=="active" and active_admins<=1:
                    return _json_error("Cannot remove the last active administrator",409)
            db.execute("UPDATE cms_users SET role=?,status=?,session_version=session_version+1,updated_at=? WHERE id=?",(role,status,_now(),user_id))
            _audit(db,request.cms_user["id"],"user.permissions_changed","user",user_id,{"role":role,"status":status});db.commit()
        return jsonify(ok=True)

    @bp.get("/api/cms/admin/audit")
    @roles_required("administrator")
    def admin_audit():
        limit=max(1,min(request.args.get("limit",100,type=int),500))
        with connection_factory() as db:
            rows=db.execute("SELECT id,actor_id,action,target_type,target_id,metadata_json,created_at FROM cms_audit_events ORDER BY id DESC LIMIT ?",(limit,)).fetchall()
            _audit(db,request.cms_user["id"],"admin.audit_accessed","audit",None,{"limit":limit});db.commit()
        return jsonify(events=[dict(r) for r in rows])

    @bp.errorhandler(Exception)
    def cms_error(exc):
        if isinstance(exc, HTTPException):
            return exc
        current_app.logger.exception("Model CMS request failed")
        return _json_error("CMS request failed",500)

    app.register_blueprint(bp)
