from __future__ import annotations

import errno
import hashlib
import hmac
import json
import math
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, jsonify, request, session
from sqlalchemy import and_, case, delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from .auth import (USERNAME_RE, audit, csrf_token, current_user, owns, password_hash,
                   password_valid, rate_limit, require_admin, require_user, sign_in, user_json)
from .db import database, set_setting, setting
from .import_inbox import BY_KIND as IMPORT_INBOXES
from . import robots
from .models import (Album, AlbumItem, Audit, Claim, Comment, Evidence, FaceEnrollment,
                     Job, Media, Model, Reaction, Report, Setting, User, now)

bp = Blueprint("manager_api", __name__, url_prefix="/api/v1")


def body():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        abort(400, "A JSON object is required")
    return value


def text(value, maximum=2000, required=False):
    if not isinstance(value, str):
        abort(400, "Expected text")
    value = value.strip()
    if len(value) > maximum or (required and not value) or "\x00" in value:
        abort(400, f"Text must contain {'1' if required else '0'}–{maximum} characters")
    return value


def integer(value, minimum=1, maximum=2_147_483_647):
    if isinstance(value, bool) or not re.fullmatch(r"-?\d+", str(value)):
        abort(400, "Expected an integer")
    value = int(value)
    if not minimum <= value <= maximum:
        abort(400, f"Integer must be between {minimum} and {maximum}")
    return value


def boolean(value):
    if not isinstance(value, bool):
        abort(400, "Expected true or false")
    return value


def choice(value, choices):
    if not isinstance(value, str) or value not in choices:
        abort(400, "Choose one of: " + ", ".join(sorted(choices)))
    return value


def tags(value):
    if not isinstance(value, list) or len(value) > 30:
        abort(400, "Use a list of at most 30 tags")
    return list(dict.fromkeys(text(item, 60, True) for item in value))


def url(value, required=False):
    value = text(value, 2048, required)
    if not value:
        return ""
    try:
        p = urlsplit(value)
        if p.scheme not in {"https", "http"} or not p.hostname or p.username or p.password or p.port not in (None, 80, 443):
            raise ValueError
    except ValueError:
        abort(400, "Use an HTTP(S) URL without credentials or custom ports")
    return value


def parsed(value, default=None):
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return [] if default is None else default


def active_owner(column):
    return exists(select(User.id).where(User.id == column, User.status == "active"))


def public_model():
    return and_(Model.status == "published", Model.visibility == "public",
                Model.consent_status == "granted", Model.adult_confirmed.is_(True), active_owner(Model.owner_id))


def public_media():
    model_visible = exists(select(Model.id).where(Model.id == Media.model_id, public_model()))
    return and_(Media.visibility == "public", Media.rights_confirmed.is_(True),
                or_(Media.model_id.is_(None), model_visible), active_owner(Media.owner_id))


def managed_model(column, user):
    return exists(select(Model.id).where(Model.id == column, Model.owner_id == user.id))


def visible_clause(cls, user=None):
    user = user or current_user()
    if cls is Model:
        public = public_model()
        owner = Model.owner_id == user.id if user else False
    elif cls is Media:
        public = public_media()
        owner = or_(Media.owner_id == user.id, managed_model(Media.model_id, user)) if user else False
    else:
        public = and_(Album.visibility == "public", active_owner(Album.owner_id), or_(Album.model_id.is_(None),
                     exists(select(Model.id).where(Model.id == Album.model_id, public_model()))))
        owner = or_(Album.owner_id == user.id, managed_model(Album.model_id, user)) if user else False
    if user and user.role == "administrator":
        return True
    return or_(public, owner)


def can_edit(obj, user=None):
    user = user or current_user()
    if owns(obj, user):
        return True
    if user and isinstance(obj, (Media, Album)) and obj.model_id:
        model = database().get(Model, obj.model_id)
        return bool(model and model.owner_id == user.id)
    return False


def get_object(cls, object_id, edit=False):
    stmt = select(cls).where(cls.id == object_id)
    if cls is Media:
        stmt = stmt.where(Media.status == "active")
    if not edit:
        stmt = stmt.where(visible_clause(cls))
    obj = database().scalar(stmt)
    if obj is None:
        abort(404, "Item not found")
    if edit and not can_edit(obj):
        abort(403, "You do not manage this item")
    return obj


def target(kind, target_id, edit=False):
    kind = choice(kind, {"model", "media", "album"})
    cls = {"model": Model, "media": Media, "album": Album}.get(kind)
    if cls is None:
        abort(400, "Unknown target type")
    return get_object(cls, integer(target_id), edit=edit)


def stats(kind, target_id):
    db = database()
    row = db.execute(select(
        func.coalesce(func.sum(case((Reaction.vote == 1, 1), else_=0)), 0),
        func.coalesce(func.sum(case((Reaction.vote == -1, 1), else_=0)), 0),
        func.avg(Reaction.rating), func.count(Reaction.rating)
    ).where(Reaction.target_type == kind, Reaction.target_id == target_id)).one()
    result = {"likes": int(row[0]), "dislikes": int(row[1]), "rating_avg": round(float(row[2]), 2) if row[2] else 0,
              "rating_count": row[3], "mine": {"like": 0, "rating": None, "favorite": False}}
    user = current_user()
    if user:
        own = db.scalar(select(Reaction).where(Reaction.user_id == user.id, Reaction.target_type == kind, Reaction.target_id == target_id))
        if own:
            result["mine"] = {"like": own.vote, "rating": own.rating, "favorite": own.favorite}
    return result


def model_json(obj):
    editable = can_edit(obj)
    result = {key: getattr(obj, key) for key in ("id", "owner_id", "name", "slug", "bio", "status", "visibility",
              "height_cm", "weight_kg", "measurements", "appearance", "likes", "dislikes", "avatar_media_id", "created_at", "updated_at")}
    result.update(tags=parsed(obj.tags_json), categories=parsed(obj.categories_json), links=parsed(obj.links_json),
                  can_edit=editable, stats=stats("model", obj.id))
    result["media_count"] = database().scalar(select(func.count()).select_from(Media).where(Media.model_id == obj.id, Media.status == "active", visible_clause(Media)))
    if obj.avatar_media_id:
        avatar = database().scalar(select(Media).where(Media.id == obj.avatar_media_id, Media.status == "active", visible_clause(Media)))
        result["avatar_url"] = f"/api/v1/media/{avatar.id}/thumbnail" if avatar and avatar.path else None
    if editable:
        result.update(consent_status=obj.consent_status, consent_note=obj.consent_note,
                      adult_confirmed=obj.adult_confirmed, biometric_consent=obj.biometric_consent)
    return result


def media_json(obj):
    editable = can_edit(obj)
    model = database().get(Model, obj.model_id) if obj.model_id else None
    result = {key: getattr(obj, key) for key in ("id", "owner_id", "title", "description", "kind", "model_id", "visibility",
              "status", "category", "mime", "size_bytes", "width", "height", "duration", "created_at", "updated_at")}
    result.update(model_name=model.name if model else None, tags=parsed(obj.tags_json),
                  source_platform=obj.source_platform, can_edit=editable,
                  file_url=f"/api/v1/media/{obj.id}/file" if obj.path else None,
                  thumbnail_url=f"/api/v1/media/{obj.id}/thumbnail" if obj.path and obj.kind == "image" else None,
                  stats=stats("media", obj.id))
    result["album_ids"] = list(database().scalars(select(AlbumItem.album_id).join(Album, Album.id == AlbumItem.album_id).where(AlbumItem.media_id == obj.id, visible_clause(Album))))
    if obj.kind == "link" and obj.visibility == "public" and obj.source_url:
        from .connectors import validate_public_url
        try:
            result["link_url"] = validate_public_url(obj.source_url)
        except ValueError:
            result["link_url"] = None
    if editable:
        result.update(source_url=obj.source_url, rights_confirmed=obj.rights_confirmed,
                      biometric_consent=obj.biometric_consent, review_state=obj.review_state,
                      name_hints=parsed(obj.name_hints_json), face_score=obj.face_score)
    return result


def album_json(obj):
    result = {key: getattr(obj, key) for key in ("id", "owner_id", "model_id", "title", "description", "visibility", "created_at", "updated_at")}
    result.update(can_edit=can_edit(obj), stats=stats("album", obj.id))
    result["media_count"] = database().scalar(select(func.count()).select_from(AlbumItem).join(Media, Media.id == AlbumItem.media_id).where(AlbumItem.album_id == obj.id, Media.status == "active", visible_clause(Media)))
    return result


def job_json(obj):
    result = parsed(obj.result, {})
    if obj.kind == "face_check":
        # Historical job results may contain scores even after consent withdrawal.
        # Only the current scoped media view can report a comparison.
        count = len(result.get("items", [])) if "items" in result else result.get("checked", 0)
        result = {"checked": count}
    data = {"id": obj.id, "owner_id": obj.owner_id, "kind": obj.kind, "status": obj.status,
            "progress": obj.progress, "result": result, "error": obj.error,
            "attempts": obj.attempts, "created_at": obj.created_at, "updated_at": obj.updated_at,
            "cancel_requested": obj.cancel_requested}
    if obj.kind == "import":
        payload = parsed(obj.payload, {})
        if payload.get("mode") == "public_media":
            data.update(mode="public_media", platform=payload.get("platform"), model_id=payload.get("model_id"))
            if payload.get("reddit_bulk") is True:
                data.update(reddit_bulk=True, reddit_source=payload.get("url"))
        elif payload.get("mode") == "crawl":
            data.update(mode="crawl", unlimited=payload.get("unlimited") is True,
                        crawl_host=urlsplit(payload.get("url", "")).hostname or "")
    if current_user() and current_user().role == "administrator":
        shared_id = parsed(obj.payload, {}).get("shared_page_id")
        if shared_id:
            data["shared_page_id"] = shared_id
    if obj.kind == "source_archive":
        data["platform"] = parsed(obj.payload, {}).get("platform")
    if obj.kind in {"facebook", "facebook_archive", "facebook_direct"}:
        from .facebook_jobs import public_details
        data.update(public_details(obj, result))
    if obj.kind == "duckduckgo_images":
        from .duckduckgo_jobs import public_details
        data.update(public_details(obj, result))
    return data


def paginate(stmt, serializer):
    page = integer(request.args.get("page", 1), 1, 100000)
    size = integer(request.args.get("per_page", 24), 1, 100)
    total = database().scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    objects = database().scalars(stmt.limit(size).offset((page - 1) * size)).all()
    return jsonify(items=[serializer(x) for x in objects], total=total, page=page, per_page=size)


def clear_enrollment(model_id):
    if model_id is None:
        return
    db = database()
    db.execute(delete(FaceEnrollment).where(FaceEnrollment.model_id == model_id))
    db.execute(update(Media).where(Media.model_id == model_id).values(
        biometric_consent=False, face_score=None, review_state="assigned"))


def withdraw_input(media):
    """Any comparison may have used this reference. Invalidate stale results."""
    db = database()
    removed = db.execute(delete(FaceEnrollment).where(FaceEnrollment.media_id == media.id))
    if removed.rowcount and media.model_id:
        from .face_daemon import invalidate
        invalidate(db, [media.model_id])
    # A daemon result may have committed since this request read the media.
    # Always clear it in SQL, including when the in-memory score is already null.
    db.execute(update(Media).where(Media.id == media.id).values(
        biometric_consent=False, face_score=None,
        review_state=case((Media.model_id.is_(None), "unreviewed"), else_="assigned")
    ).execution_options(synchronize_session=False))
    db.refresh(media, ["biometric_consent", "face_score", "review_state"])


def apply_model(obj, data):
    previously_enrolled = obj.biometric_consent
    for field, limit in {"name": 120, "bio": 10000, "measurements": 120, "appearance": 2000,
                         "likes": 2000, "dislikes": 2000, "consent_note": 2000}.items():
        if field in data:
            setattr(obj, field, text(data[field], limit, field == "name"))
    for field in ("height_cm", "weight_kg"):
        if field in data:
            val = data[field]
            if val in (None, ""):
                setattr(obj, field, None)
            else:
                try:
                    val = float(val)
                except (TypeError, ValueError):
                    abort(400, "Measurements must be numbers")
                if not math.isfinite(val) or not 20 <= val <= 300:
                    abort(400, "Measurements must be between 20 and 300")
                setattr(obj, field, val)
    if "status" in data:
        obj.status = choice(data["status"], {"draft", "published", "unassigned", "archived"})
    if "visibility" in data:
        obj.visibility = choice(data["visibility"], {"private", "public"})
    for field in ("tags", "categories"):
        if field in data:
            setattr(obj, field + "_json", json.dumps(tags(data[field])))
    if "links" in data:
        if not isinstance(data["links"], list) or len(data["links"]) > 30:
            abort(400, "Use at most 30 profile links")
        links = []
        for item in data["links"]:
            if not isinstance(item, dict):
                abort(400, "Each link needs a label and URL")
            links.append({"label": text(item.get("label", "Website"), 80, True), "url": url(item.get("url"), True)})
        obj.links_json = json.dumps(links)
    if "adult_confirmed" in data:
        obj.adult_confirmed = boolean(data["adult_confirmed"])
    if "consent_status" in data:
        obj.consent_status = choice(data["consent_status"], {"unconfirmed", "granted", "revoked"})
    if "biometric_consent" in data:
        obj.biometric_consent = boolean(data["biometric_consent"])
    if "owner_id" in data:
        if current_user().role != "administrator":
            abort(403, "Only administrators can transfer model ownership")
        owner = database().get(User, integer(data["owner_id"]))
        if not owner or owner.status != "active" or owner.role not in ("administrator", "model"):
            abort(400, "Choose an active model or administrator account")
        obj.owner_id = owner.id
    if "avatar_media_id" in data:
        mid = data["avatar_media_id"]
        if mid in (None, ""):
            obj.avatar_media_id = None
        else:
            media = get_object(Media, integer(mid), edit=True)
            if media.kind != "image" or media.model_id != obj.id:
                abort(400, "Profile photo must be an image assigned to this model")
            obj.avatar_media_id = media.id
    if obj.consent_status == "revoked":
        obj.visibility, obj.status, obj.biometric_consent = "private", "draft", False
        if obj.id is not None:
            database().execute(update(Media).where(Media.model_id == obj.id).values(visibility="private"))
    if obj.biometric_consent and obj.status not in {"draft", "published"}:
        abort(400, "Temporary or archived profiles cannot use face comparisons")
    if obj.consent_status == "revoked" or (previously_enrolled and not obj.biometric_consent):
        clear_enrollment(obj.id)
    if obj.consent_status == "granted" and not obj.consent_note:
        abort(400, "Record the source of the model's consent")
    if obj.biometric_consent and (obj.consent_status != "granted" or not obj.adult_confirmed):
        abort(400, "Face enrollment requires documented consent from an adult model")
    if obj.visibility == "public" and (obj.status != "published" or not obj.adult_confirmed or obj.consent_status != "granted"):
        abort(400, "To publish, confirm adult status and consent, and choose Published")
    obj.updated_at = now()


@bp.get("/health")
def health():
    database().execute(select(1))
    return jsonify(status="ok", version=current_app.config["VERSION"], upload_retries=True)


@bp.get("/session")
def session_view():
    from .faces import engine_status
    db = database()
    return jsonify(user=user_json(current_user()), csrf=csrf_token(), setup_required=setting(db, "setup_complete") != "true",
                   registration_open=setting(db, "registration_open") == "true", version=current_app.config["VERSION"],
                   legacy_available=current_app.config.get("LEGACY_AVAILABLE", False), face_engine_available=engine_status()["available"])


def credentials(data):
    username = text(data.get("username", ""), 32, True).lower()
    if not USERNAME_RE.fullmatch(username):
        abort(400, "Username must be 3–32 letters, digits, dots, underscores or hyphens")
    password = data.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        abort(400, "Password must contain 12–256 characters")
    email = text(data.get("email", ""), 254).lower() or None
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        abort(400, "Enter a valid email address")
    return username, password, email


@bp.post("/setup")
def setup():
    rate_limit("setup", 10, 3600)
    data = body()
    db = database()
    if setting(db, "setup_complete") == "true":
        abort(409, "Administrator setup has already been completed")
    token = text(data.get("token", ""), 200, True)
    if not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), setting(db, "setup_token_hash")):
        abort(403, "Enter the setup token printed by the init command")
    username, password, email = credentials(data)
    claimed = db.execute(update(Setting).where(Setting.key == "setup_complete", Setting.value == "false").values(value="true"))
    if claimed.rowcount != 1:
        abort(409, "Setup was completed in another session")
    user = User(username=username, display_name=username, email=email, password_hash=password_hash(password), role="administrator")
    db.add(user)
    db.flush()
    audit("account.setup", "user", user.id, actor_id=user.id)
    set_setting(db, "setup_token_hash", "consumed")
    db.commit()
    (Path(current_app.config["DATA_DIR"]) / "setup-token.txt").unlink(missing_ok=True)
    return jsonify(user=user_json(user), csrf=sign_in(user)), 201


@bp.post("/register")
def register():
    rate_limit("register", 6, 3600)
    data = body()
    db = database()
    if setting(db, "setup_complete") != "true" or setting(db, "registration_open") != "true":
        abort(403, "Registration is closed")
    username, password, email = credentials(data)
    role = choice(data.get("role", "user"), {"user", "model"})
    user = User(username=username, display_name=username, email=email, password_hash=password_hash(password), role=role)
    db.add(user)
    db.flush()
    audit("account.register", "user", user.id, actor_id=user.id)
    db.commit()
    return jsonify(user=user_json(user), csrf=sign_in(user)), 201


@bp.post("/login")
def login():
    data = body()
    username = text(data.get("username", ""), 254, True).lower()
    password = data.get("password", "")
    rate_limit("login-ip", 30, 900)
    rate_limit("login-account", 15, 900, username)
    user = database().scalar(select(User).where(or_(User.username == username, User.email == username)))
    # Equal-cost hash for unknown usernames avoids a cheap timing oracle.
    encoded = user.password_hash if user else current_app.config["DUMMY_PASSWORD_HASH"]
    verified = password_valid(encoded, password)
    if not user or not verified or user.status != "active":
        abort(401, "Invalid username or password")
    audit("account.login", "user", user.id, actor_id=user.id)
    database().commit()
    return jsonify(user=user_json(user), csrf=sign_in(user))


@bp.post("/logout")
@require_user
def logout():
    user = current_user()
    user.session_version += 1
    audit("account.logout", "user", user.id)
    database().commit()
    session.clear()
    return jsonify(ok=True, csrf=csrf_token())


@bp.get("/settings")
def public_settings():
    db = database()
    return jsonify(site_name=setting(db, "site_name"), theme=setting(db, "theme"))


@bp.get("/dashboard")
@require_user
def dashboard():
    db = database()
    user = current_user()
    job_filter = True if user.role == "administrator" else Job.owner_id == user.id
    def count(cls, *filters):
        return db.scalar(select(func.count()).select_from(cls).where(*filters))
    return jsonify(models=count(Model, visible_clause(Model)), media=count(Media, Media.status == "active", visible_clause(Media)),
                   albums=count(Album, visible_clause(Album)), unassigned=count(Media, Media.status == "active", Media.model_id.is_(None), True if user.role == "administrator" else Media.owner_id == user.id),
                   jobs_running=count(Job, job_filter, Job.status.in_(["running", "queued"])),
                   storage_bytes=db.scalar(select(func.coalesce(func.sum(Media.size_bytes), 0)).where(Media.status == "active", visible_clause(Media))),
                   recent_jobs=[job_json(j) for j in db.scalars(select(Job).where(job_filter).order_by(Job.id.desc()).limit(5))],
                   activity=[audit_json(a) for a in db.scalars(select(Audit).where(True if user.role == "administrator" else Audit.actor_id == user.id).order_by(Audit.id.desc()).limit(8))], role=user.role)


@bp.get("/models")
def models_list():
    stmt = select(Model).where(visible_clause(Model), Model.status != "archived")
    if request.args.get("q"):
        q = text(request.args["q"], 200)
        stmt = stmt.where(or_(Model.name.contains(q, autoescape=True), Model.bio.contains(q, autoescape=True)))
    for key in ("status", "owner_id"):
        if request.args.get(key):
            stmt = stmt.where(getattr(Model, key) == request.args[key])
    for key in ("tag", "category"):
        if request.args.get(key):
            column = Model.tags_json if key == "tag" else Model.categories_json
            stmt = stmt.where(column.contains(json.dumps(request.args[key]), autoescape=True))
    return paginate(stmt.order_by(Model.updated_at.desc(), Model.id.desc()), model_json)


def _source_signature(name, provider, source, method, field, value):
    # A preview contains no durable server state. Bind each selectable value
    # to its source, method, requesting editor and display name until saved.
    record = ["model-profile-v1", current_user().id, name, provider, source, method, field, value]
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode()
    return hmac.new(key, json.dumps(record).encode(), hashlib.sha256).hexdigest()


@bp.post("/models/profile-lookup")
@require_user
def profile_lookup():
    from .profile_lookup import HOSTS, EVIDENCE_FIELDS, preview
    user = current_user()
    if user.role not in ("administrator", "model"):
        abort(403, "A model or administrator account is required.")
    data = body()
    name = text(data.get("name"), 120, True)
    provider = choice(data.get("provider"), HOSTS)
    target = text(data.get("target", ""), 2048)
    pasted = text(data["profile_text"], 50000, True) if "profile_text" in data else None
    if any(0xd800 <= ord(c) <= 0xdfff for c in (name + target + (pasted or ""))):
        abort(400, "Invalid text encoding.")
    if pasted is None:
        rate_limit("profile-public", 24, 300, str(user.id))
        rate_limit("profile-site-" + provider, 30, 60)
    else:
        rate_limit("profile-paste", 60, 300, str(user.id))
    # Release the read transaction before the bounded network request.
    database().commit()
    result = preview(provider, name, target, pasted)
    result["signatures"] = {
        field: _source_signature(name, provider, result["url"], result["method"], field, value)
        for field, value in result["fields"].items() if field in EVIDENCE_FIELDS
    }
    return jsonify(result)


def _save_profile_sources(obj, data):
    """Save only explicitly selected, unchanged suggestions in the model transaction."""
    entries = data.get("profile_sources", [])
    if not isinstance(entries, list) or len(entries) > 60:
        abort(400, "Choose up to 60 sourced details.")
    if not entries:
        return
    from .profile_lookup import EVIDENCE_FIELDS, HOSTS
    source_rows = {}
    for entry in entries:
        if not isinstance(entry, dict):
            abort(400, "Invalid profile source.")
        provider = choice(entry.get("provider"), HOSTS)
        method = choice(entry.get("method"), ("public", "pasted"))
        field = choice(entry.get("field"), EVIDENCE_FIELDS)
        value = text(entry.get("value"), 2000, True)
        source = url(entry.get("url"), True)
        signature = text(entry.get("signature"), 64, True)
        actual = _source_signature(obj.name, provider, source, method, field, value)
        if not re.fullmatch("[0-9a-f]{64}", signature) or not hmac.compare_digest(signature, actual):
            abort(400, "A suggestion no longer matches the preview. Look up the profile again.")
        source_rows[(source, field, value)] = ("Pasted profile text" if method == "pasted" else "Public profile lookup")
    db = database()
    existing = set(db.execute(select(Evidence.source_url, Evidence.field, Evidence.value).where(
        Evidence.model_id == obj.id, Evidence.source_url.in_({key[0] for key in source_rows}))))
    count = 0
    for key, label in source_rows.items():
        if key in existing:
            continue
        source, field, value = key
        db.add(Evidence(model_id=obj.id, actor_id=current_user().id, field=field,
                        value=value, source_url=source, note=label + " · Selected by the editor."))
        count += 1
    if count:
        audit("profile.evidence", "model", obj.id, f"{count} source details")


@bp.post("/models")
@require_user
def model_create():
    if current_user().role not in ("administrator", "model"):
        abort(403, "A model or administrator account is required to create a model bio")
    data = body()
    name = text(data.get("name", ""), 120, True)
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:130] or "model"
    obj = Model(owner_id=current_user().id, name=name, slug=slug + "-" + secrets.token_hex(4),
                status="draft", visibility="private", consent_status="unconfirmed", biometric_consent=False, adult_confirmed=False, consent_note="")
    database().add(obj)
    apply_model(obj, data)
    database().flush()
    _save_profile_sources(obj, data)
    audit("model.create", "model", obj.id)
    database().commit()
    return jsonify(model_json(obj)), 201


@bp.get("/models/<int:model_id>")
def model_detail(model_id):
    result = model_json(get_object(Model, model_id))
    if result["can_edit"]:
        result["reference_ids"] = list(database().scalars(select(FaceEnrollment.media_id).where(
            FaceEnrollment.model_id == model_id).order_by(FaceEnrollment.id)))
    return jsonify(result)


@bp.patch("/models/<int:model_id>")
@require_user
def model_update(model_id):
    obj = get_object(Model, model_id, edit=True)
    data = body()
    apply_model(obj, data)
    _save_profile_sources(obj, data)
    audit("model.update", "model", obj.id)
    database().commit()
    return jsonify(model_json(obj))


@bp.delete("/models/<int:model_id>")
@require_user
def model_delete(model_id):
    obj = get_object(Model, model_id, edit=True)
    obj.visibility, obj.status, obj.biometric_consent = "private", "archived", False
    db = database()
    db.execute(update(Media).where(Media.model_id == obj.id).values(visibility="private"))
    clear_enrollment(obj.id)
    audit("model.archive", "model", obj.id)
    db.commit()
    return jsonify(ok=True)


@bp.get("/models/<int:model_id>/evidence")
@require_user
def evidence_list(model_id):
    get_object(Model, model_id, edit=True)
    return jsonify(items=[evidence_json(x) for x in database().scalars(select(Evidence).where(Evidence.model_id == model_id).order_by(Evidence.id.desc()))])


def scoped_name(obj):
    # Earlier crawls attached summary names to unrelated items. Keep that
    # record visible, but require new sourced evidence to rename a profile.
    return (obj.field == "name" and bool(obj.source_url) and 0 < len(obj.value.strip()) <= 120
            and not obj.note.startswith("Unverified import suggestion; method="))


def evidence_json(obj):
    result = {key: getattr(obj, key) for key in ("id", "model_id", "field", "value", "source_url", "note", "status", "reviewer_id", "created_at", "reviewed_at")}
    result["can_adopt"] = obj.status == "pending" and scoped_name(obj)
    return result


@bp.post("/models/<int:model_id>/evidence")
@require_user
def evidence_add(model_id):
    get_object(Model, model_id, edit=True)
    data = body()
    obj = Evidence(model_id=model_id, actor_id=current_user().id, field=text(data.get("field", ""), 80, True),
                   value=text(data.get("value", ""), 2000, True), source_url=url(data.get("source_url", "")), note=text(data.get("note", ""), 2000))
    database().add(obj)
    database().flush()
    audit("evidence.submit", "model", model_id)
    database().commit()
    return jsonify(evidence_json(obj)), 201


@bp.patch("/evidence/<int:evidence_id>")
@require_user
def evidence_review(evidence_id):
    obj = database().get(Evidence, evidence_id)
    if not obj:
        abort(404)
    get_object(Model, obj.model_id, edit=True)
    decision = choice(body().get("status"), {"approved", "rejected"})
    changed = database().execute(update(Evidence).where(Evidence.id == evidence_id, Evidence.status == "pending").values(
        status=decision, reviewer_id=current_user().id, reviewed_at=now()))
    if not changed.rowcount:
        abort(409, "This suggestion has already been reviewed")
    audit("evidence." + decision, "evidence", obj.id)
    database().commit()
    return jsonify(evidence_json(obj))


@bp.post("/models/<int:model_id>/claims")
@require_user
def claim_create(model_id):
    get_object(Model, model_id)
    if current_user().role != "model":
        abort(403, "Use a model account to request model ownership")
    rate_limit("claim", 10, 3600, str(current_user().id))
    if database().scalar(select(Claim.id).where(Claim.model_id == model_id, Claim.user_id == current_user().id, Claim.status == "pending")):
        abort(409, "An ownership claim is already pending")
    obj = Claim(model_id=model_id, user_id=current_user().id, evidence=text(body().get("evidence", ""), 4000, True))
    database().add(obj)
    database().commit()
    return jsonify(ok=True, id=obj.id), 201


@bp.get("/media")
def media_list():
    stmt = select(Media).where(Media.status == "active", visible_clause(Media))
    for key in ("model_id", "kind", "category", "owner_id"):
        if request.args.get(key):
            stmt = stmt.where(getattr(Media, key) == request.args[key])
    if "biometric_consent" in request.args or "reference" in request.args:
        if not current_user():
            abort(401, "Sign in to view comparison inputs")
        if request.args.get("biometric_consent") != "1":
            abort(400, "Filter by a managed model and opted-in images")
        model = get_object(Model, integer(request.args.get("model_id")), edit=True)
        stmt = stmt.where(Media.model_id == model.id, Media.kind == "image", Media.path.is_not(None),
                          Media.path != "", func.length(Media.sha256) == 64,
                          Media.biometric_consent.is_(True), Media.rights_confirmed.is_(True))
        if "reference" in request.args:
            flag = choice(request.args["reference"], {"0", "1"})
            ref = exists(select(FaceEnrollment.id).where(
                FaceEnrollment.model_id == model.id, FaceEnrollment.media_id == Media.id))
            stmt = stmt.where(ref if flag == "1" else ~ref)
    if request.args.get("unassigned") == "1":
        stmt = stmt.where(Media.model_id.is_(None))
    if request.args.get("q"):
        q = text(request.args["q"], 200)
        stmt = stmt.where(or_(Media.title.contains(q, autoescape=True), Media.description.contains(q, autoescape=True)))
    if request.args.get("tag"):
        stmt = stmt.where(Media.tags_json.contains(json.dumps(request.args["tag"]), autoescape=True))
    if request.args.get("album_id"):
        album_id = integer(request.args["album_id"])
        get_object(Album, album_id)
        stmt = stmt.join(AlbumItem, AlbumItem.media_id == Media.id).where(AlbumItem.album_id == album_id)
    return paginate(stmt.order_by(Media.id.desc()), media_json)


@bp.get("/media/<int:media_id>")
def media_detail(media_id):
    return jsonify(media_json(get_object(Media, media_id)))


@bp.post("/media/upload")
@require_user
def media_upload():
    user = current_user()
    owner_id = user.id
    # Bulk library maintenance uses a short window. Keep the existing
    # per-account budget for self-registered and other non-admin users.
    limit, window = (240, 60) if user.role == "administrator" else (120, 3600)
    rate_limit("upload", limit, window, str(owner_id))
    token = request.headers.get("X-Upload-ID")
    if token is not None and not re.fullmatch(r"[0-9a-f]{32}", token):
        abort(400, "Invalid upload identifier")
    # Reuse the unique key already used to prevent duplicate imports. Each
    # separate selection gets a fresh ID, even for two copies of the same file.
    key = f"upload:{owner_id}:{token}" if token else None
    try:
        return _save_upload(owner_id, key)
    except MemoryError:
        return jsonify(error="Not enough memory to process this file. Try a smaller image."), 507
    except OSError as error:
        if error.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
            return jsonify(error="Server storage is full. Free space before retrying."), 507
        raise


def _save_upload(owner_id, key):
    from .media import store_upload, verify_upload_retry
    from .connectors import SOURCE_NAMES
    source = choice(request.form.get("source_platform") or "upload", {*SOURCE_NAMES, "upload"})
    incoming = request.files.get("file")
    if incoming is None or not incoming.filename:
        abort(400, "Choose an image or video file")
    if request.form.get("rights_confirmed") not in ("1", "true", "on"):
        abort(400, "Confirm permission to import this media")
    skip_existing = choice(request.form.get("skip_existing", "0"), {"0", "1"}) == "1"
    mid = request.form.get("model_id")
    model = get_object(Model, integer(mid), edit=True) if mid and mid != "null" else None
    flag = request.form.get("biometric_consent", "0")
    if flag not in ("0", "false", "1", "true", "on"):
        abort(400, "Invalid comparison permission")
    opted_in = flag in ("1", "true", "on")
    if opted_in:
        if (not model or not model.biometric_consent or model.status not in ("draft", "published")
                or not model.adult_confirmed or model.consent_status != "granted" or not model.consent_note.strip()):
            abort(400, "Choose a known adult model with documented permission for face comparison")
        if Path(incoming.filename).suffix.lower() in {".mp4", ".m4v", ".mov", ".webm"}:
            abort(400, "Face comparison is available for images only")
    title = text(request.form.get("title") or incoming.filename, 300, True)
    db = database()
    model_id = model.id if model else None
    lookup = select(Media).where(Media.legacy_key == key, Media.owner_id == owner_id)
    previous = db.scalar(lookup) if key else None
    obj = store_upload(incoming.stream, incoming.filename, owner_id, title=title,
                       model_id=model_id, previous=previous, source_platform=source)
    if previous is not None:
        if previous.source_platform != source:
            abort(409, "A previous upload used a different source.")
        if opted_in != previous.biometric_consent:
            abort(409, "This upload was already saved with different comparison permission. Review the existing media.")
        return jsonify(media_json(previous)), 200
    if skip_existing:
        # A new picker selection has fresh upload IDs. Match only the same
        # owner's saved bytes at this destination after normal validation.
        # Never change another item's title, permissions or album membership.
        existing = db.scalar(select(Media).where(
            Media.owner_id == owner_id, Media.model_id == model_id,
            Media.status == "active", Media.rights_confirmed.is_(True),
            Media.biometric_consent.is_(opted_in), Media.source_platform == source,
            Media.kind == obj.kind, Media.sha256 == obj.sha256, Media.path == obj.path,
        ).order_by(Media.id).limit(1))
        if existing is not None:
            return jsonify(**media_json(existing), already_saved=True), 200
    if opted_in:
        from .faces import require_enrollment_consent
        obj.status, obj.biometric_consent = "active", True
        db.refresh(model, with_for_update=True)
        if not can_edit(model):
            abort(403, "You no longer manage this profile")
        require_enrollment_consent(model, obj)
    obj.legacy_key = key
    digest = obj.sha256
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        # A retry can race the original request if the response timed out.
        db.rollback()
        previous = db.scalar(lookup) if key else None
        if previous is None:
            raise
        verify_upload_retry(previous, owner_id, model_id, title, digest)
        if previous.source_platform != source:
            abort(409, "A previous upload used a different source.")
        if opted_in != previous.biometric_consent:
            abort(409, "The previous upload has different comparison permission")
        return jsonify(media_json(previous)), 200
    audit("media.upload", "media", obj.id)
    if opted_in:
        audit("face.opt_in", "media", obj.id)
    db.commit()
    return jsonify(media_json(obj)), 201


@bp.patch("/media/<int:media_id>")
@require_user
def media_update(media_id):
    obj = get_object(Media, media_id, edit=True)
    data = body()
    for key, limit in {"title": 300, "description": 5000, "category": 100}.items():
        if key in data:
            setattr(obj, key, text(data[key], limit, key == "title"))
    if "tags" in data:
        obj.tags_json = json.dumps(tags(data["tags"]))
    if "model_id" in data:
        mid = data["model_id"]
        model = get_object(Model, integer(mid), edit=True) if mid not in (None, "") else None
        if obj.model_id != (model.id if model else None):
            withdraw_input(obj)
            database().execute(update(Model).where(Model.avatar_media_id == obj.id).values(avatar_media_id=None))
            obj.model_id = model.id if model else None
            obj.review_state = "assigned" if model else "unreviewed"
    if "rights_confirmed" in data:
        obj.rights_confirmed = boolean(data["rights_confirmed"])
    if "biometric_consent" in data:
        obj.biometric_consent = boolean(data["biometric_consent"])
        model = database().get(Model, obj.model_id) if obj.model_id else None
        if obj.biometric_consent and (not model or not model.biometric_consent or model.consent_status != "granted"):
            abort(400, "Biometric processing requires enrollment and consent for this known model")
        if obj.biometric_consent:
            from .faces import require_enrollment_consent, consent_digest
            require_enrollment_consent(model, obj)
            if not obj.sha256:
                obj.sha256 = consent_digest(obj)
        else:
            withdraw_input(obj)
    if "visibility" in data:
        obj.visibility = choice(data["visibility"], {"private", "public"})
    if not obj.rights_confirmed:
        obj.visibility = "private"
        withdraw_input(obj)
    if obj.visibility == "public":
        if not obj.rights_confirmed:
            abort(400, "Confirm media rights before publishing")
        if obj.model_id:
            model = database().scalar(select(Model).where(Model.id == obj.model_id, public_model()))
            if not model:
                abort(400, "Publish the consenting model profile before publishing assigned media")
    obj.updated_at = now()
    audit("media.update", "media", obj.id)
    database().commit()
    return jsonify(media_json(obj))


@bp.delete("/media/<int:media_id>")
@require_user
def media_delete(media_id):
    obj = get_object(Media, media_id, edit=True)
    obj.status, obj.visibility = "deleted", "private"
    withdraw_input(obj)
    database().execute(delete(AlbumItem).where(AlbumItem.media_id == obj.id))
    database().execute(update(Model).where(Model.avatar_media_id == obj.id).values(avatar_media_id=None))
    audit("media.delete", "media", obj.id)
    database().commit()
    return jsonify(ok=True)


@bp.get("/media/<int:media_id>/file")
def media_file(media_id):
    from .media import serve_media
    return serve_media(get_object(Media, media_id), thumbnail=False)


@bp.get("/media/<int:media_id>/thumbnail")
def media_thumbnail(media_id):
    from .media import serve_media
    return serve_media(get_object(Media, media_id), thumbnail=True)


@bp.post("/media/<int:media_id>/similar")
@require_user
def media_similar(media_id):
    from .media import ensure_hash
    obj = get_object(Media, media_id)
    if obj.kind != "image" or not obj.path:
        abort(400, "Similarity search requires a local image")
    query_hash = ensure_hash(obj)
    if not query_hash:
        abort(422, "Image cannot be decoded")
    candidates = database().scalars(select(Media).where(Media.status == "active", Media.kind == "image", Media.id != obj.id, visible_clause(Media)).order_by(Media.id.desc()).limit(2000)).all()
    found = []
    for other in candidates:
        digest = ensure_hash(other)
        if digest:
            distance = (int(query_hash, 16) ^ int(digest, 16)).bit_count()
            if distance <= 12:
                item = media_json(other)
                item["distance"] = distance
                found.append(item)
    database().commit()
    return jsonify(items=sorted(found, key=lambda x: x["distance"])[:50], scanned=len(candidates), method="Perceptual image similarity; not facial identity")


def enqueue(kind, payload, owner=None):
    user = current_user()
    job = Job(owner_id=owner or user.id, kind=kind, payload=json.dumps(payload), status="queued")
    database().add(job)
    database().flush()
    audit("job.queue", "job", job.id, kind)
    return job


@bp.post("/media/<int:media_id>/enhance")
@require_user
def media_enhance(media_id):
    obj = get_object(Media, media_id, edit=True)
    if obj.kind != "image" or not obj.path:
        abort(400, "Enhancement needs a local image")
    data = body()
    scale = integer(data.get("scale", 4), 2, 4)
    if scale not in (2, 4):
        abort(400, "Scale must be 2 or 4")
    job = enqueue("enhance", {"media_id": media_id, "scale": scale})
    database().commit()
    return jsonify(job=job_json(job)), 202


@bp.get("/albums")
def albums_list():
    stmt = select(Album).where(visible_clause(Album))
    if request.args.get("model_id"):
        stmt = stmt.where(Album.model_id == integer(request.args["model_id"]))
    if request.args.get("q"):
        stmt = stmt.where(Album.title.contains(text(request.args["q"], 200), autoescape=True))
    return paginate(stmt.order_by(Album.updated_at.desc(), Album.id.desc()), album_json)


def apply_album(obj, data):
    if "title" in data:
        obj.title = text(data["title"], 180, True)
    if "description" in data:
        obj.description = text(data["description"], 5000)
    if "model_id" in data:
        model = get_object(Model, integer(data["model_id"]), edit=True) if data["model_id"] not in (None, "") else None
        obj.model_id = model.id if model else None
    if "visibility" in data:
        obj.visibility = choice(data["visibility"], {"private", "public"})
    obj.updated_at = now()


@bp.post("/albums")
@require_user
def album_create():
    data = body()
    obj = Album(owner_id=current_user().id, title=text(data.get("title", ""), 180, True))
    apply_album(obj, data)
    database().add(obj)
    database().flush()
    audit("album.create", "album", obj.id)
    database().commit()
    return jsonify(album_json(obj)), 201


@bp.get("/albums/<int:album_id>")
def album_detail(album_id):
    obj = get_object(Album, album_id)
    items = database().scalars(select(Media).join(AlbumItem, AlbumItem.media_id == Media.id).where(AlbumItem.album_id == obj.id, Media.status == "active", visible_clause(Media)).order_by(AlbumItem.position, Media.id).limit(500))
    return jsonify(album=album_json(obj), media=[media_json(x) for x in items])


@bp.patch("/albums/<int:album_id>")
@require_user
def album_update(album_id):
    obj = get_object(Album, album_id, edit=True)
    apply_album(obj, body())
    audit("album.update", "album", obj.id)
    database().commit()
    return jsonify(album_json(obj))


@bp.delete("/albums/<int:album_id>")
@require_user
def album_delete(album_id):
    obj = get_object(Album, album_id, edit=True)
    database().delete(obj)
    audit("album.delete", "album", obj.id)
    database().commit()
    return jsonify(ok=True)


@bp.post("/albums/<int:album_id>/items")
@require_user
def album_items_add(album_id):
    obj = get_object(Album, album_id, edit=True)
    ids = body().get("media_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        abort(400, "Choose 1–100 media items")
    ids = list(dict.fromkeys(integer(x) for x in ids))
    for mid in ids:
        get_object(Media, mid, edit=True)
    existing_count = database().scalar(select(func.count()).select_from(AlbumItem).where(AlbumItem.album_id == album_id))
    if existing_count + len(ids) > 500:
        abort(400, "An album can contain at most 500 items")
    for i, mid in enumerate(ids):
        if not database().get(AlbumItem, (album_id, mid)):
            database().add(AlbumItem(album_id=album_id, media_id=mid, position=existing_count+i))
    audit("album.add_items", "album", obj.id)
    database().commit()
    return jsonify(ok=True)


@bp.delete("/albums/<int:album_id>/items/<int:media_id>")
@require_user
def album_item_delete(album_id, media_id):
    get_object(Album, album_id, edit=True)
    database().execute(delete(AlbumItem).where(AlbumItem.album_id == album_id, AlbumItem.media_id == media_id))
    database().commit()
    return jsonify(ok=True)


@bp.get("/integrations")
@require_user
def integrations():
    from .connectors import provider_apis_enabled, registry
    return jsonify(default_mode="keyless", requires_credentials=False,
                   api_enabled=provider_apis_enabled(), items=registry())


@bp.post("/imports/archive")
@require_user
def import_archive():
    from .source_archive import queue
    return queue()


@bp.post("/imports/tiktok")
@require_user
def tiktok_album():
    from .tiktok_albums import queue
    return queue()


@bp.post("/imports/facebook")
@require_user
def facebook_bulk():
    from .facebook_jobs import queue_public
    return queue_public()


@bp.post("/imports/facebook/direct")
@require_user
def facebook_direct():
    from .facebook_jobs import queue_direct
    return queue_direct()


@bp.post("/imports/facebook/archive")
@require_user
def facebook_archive():
    from .facebook_jobs import queue_archive
    return queue_archive()


@bp.post("/imports/reddit")
@require_user
def reddit_bulk():
    from .reddit_bulk import normalize_source
    actor = current_user()
    if actor.role not in {"administrator", "model"}:
        abort(403, "Choose an administrator or model account.")
    rate_limit("reddit.bulk", 8, 3600, str(actor.id))
    data = body()
    if data.get("reddit_agreement") is not True or data.get("rights_confirmed") is not True:
        abort(400, "Confirm written authorization from Reddit and rights to the media. Otherwise import saved files.")
    sources = data.get("sources")
    if not isinstance(sources, list) or not 1 <= len(sources) <= 10:
        abort(400, "Submit 1–10 Reddit sources.")
    try:
        urls = list(dict.fromkeys(normalize_source(text(raw, 2048, True)) for raw in sources))
    except ValueError as exc:
        abort(400, str(exc))
    mid = data.get("model_id")
    model = get_object(Model, integer(mid), edit=True) if mid not in (None, "") else None
    if model and (model.status == "archived" or model.consent_status == "revoked" or not database().scalar(select(User.id).where(User.id == model.owner_id, User.status == "active"))):
        abort(409, "Choose an active model whose consent has not been revoked.")
    active = database().scalar(select(func.count()).select_from(Job).where(Job.owner_id == actor.id, Job.kind == "import", Job.status.in_(("queued", "running"))))
    if active + len(urls) > 20:
        abort(429, "Finish earlier imports before adding another batch.")
    options = dict(mode="public_media", platform="reddit", reddit_bulk=True, reddit_agreement=True,
                   rights_confirmed=True, download=True, model_id=model.id if model else None,
                   model_owner=model.owner_id if model else None,
                   kind=choice(data.get("kind", "all"), {"all", "image", "video"}),
                   limit=integer(data.get("limit", 50), 1, 100), max_pages=integer(data.get("max_pages", 3), 1, 10))
    jobs = [enqueue("import", dict(options, url=url)) for url in urls]
    database().commit()
    return jsonify(jobs=[job_json(job) for job in jobs]), 202


@bp.post("/imports")
@require_user
def import_urls():
    return _queue_urls(body())


def _queue_urls(data, *, single=False):
    from .connectors import SOURCE_NAMES, platform_for_url, validate_public_url
    from .public_import import validate_source
    rate_limit("import", 40, 3600, str(current_user().id))
    urls = data.get("urls")
    if not isinstance(urls, list) or not 1 <= len(urls) <= 20:
        abort(400, "Submit 1–20 URLs")
    if data.get("rights_confirmed") is not True:
        abort(400, "Confirm authorization to import the submitted URLs")
    mode = choice(data.get("mode", "metadata"), {"public_media", "metadata", "crawl", "bookmark"})
    platform = choice(data["platform"], SOURCE_NAMES) if data.get("platform") else None
    if mode == "crawl" and current_user().role != "administrator":
        abort(403, "Website crawling requires administrator permission")
    unlimited = boolean(data.get("unlimited", False))
    if unlimited and mode != "crawl":
        abort(400, "Unlimited is available in Crawl the same website.")
    mid = data.get("model_id")
    model = get_object(Model, integer(mid), edit=True) if mid not in (None, "") else None
    if unlimited and model and (model.status == "archived" or model.consent_status == "revoked"
                               or not database().scalar(select(User.id).where(
                                   User.id == model.owner_id, User.status == "active"))):
        abort(409, "Choose an active model whose permission has not been withdrawn.")
    limit = None if unlimited else integer(data.get("max_pages", 10), 1, 30)
    download = boolean(data.get("download", False))
    payloads = []
    for raw in urls:
        link = validate_public_url(text(raw, 2048, True))
        detected = platform_for_url(link)
        if unlimited and (detected != "web" or platform not in (None, "web")):
            abort(400, "Use a regular website URL for an unlimited crawl. Choose Download media for platform links.")
        if unlimited:
            link = validate_source("web", link)
        # Older clients could explicitly ask to download and receive just a
        # bookmark. Keep metadata-only requests offline on recognized hosts.
        public = mode == "public_media" or (not unlimited and
            download and mode != "bookmark" and (detected != "web" or platform is not None))
        params = dict(url=link, mode=mode, platform=platform if mode == "bookmark" else None,
                      model_id=model.id if model else None, max_pages=limit,
                      download=download and mode != "bookmark", rights_confirmed=True)
        if unlimited:
            params.update(unlimited=True, model_owner=model.owner_id if model else None)
        if public:
            if model:
                if current_user().role not in {"administrator", "model"}:
                    abort(403, "Choose a profile you manage or leave the media unassigned.")
                if (model.status == "archived" or model.consent_status == "revoked"
                        or not database().scalar(select(User.id).where(
                            User.id == model.owner_id, User.status == "active"))):
                    abort(409, "Choose an active model whose permission has not been withdrawn.")
            source = platform or detected
            params.update(url=validate_source(source, link), platform=source, mode="public_media",
                          model_owner=model.owner_id if model else None, download=True,
                          kind=choice(data.get("kind", "all"), {"all", "image", "video"}),
                          limit=integer(data.get("limit", 10), 1, 50))
        payloads.append(params)
    jobs = [enqueue("import", params) for params in payloads]
    database().commit()
    if single:
        return jsonify(job=job_json(jobs[0])), 202
    return jsonify(jobs=[job_json(x) for x in jobs]), 202


@bp.post("/integrations/<platform>/collect")
@require_admin
def integration_collect(platform):
    from .connectors import SOURCE_NAMES, provider_apis_enabled, registry
    data = body()
    if platform not in SOURCE_NAMES:
        abort(404, "Unknown integration")
    # A submitted URL is always public input, even on installations that
    # explicitly enable historical account sync. Never mix in account tokens.
    account = data.get("account")
    if ("url" in data or "urls" in data or data.get("mode") == "public_media"
            or isinstance(account, str) and account.strip().lower().startswith(("https://", "http://"))):
        if "url" in data and "urls" in data:
            abort(400, "Submit either url or urls.")
        return _queue_urls(dict(data, mode="public_media", platform=platform,
                                urls=data.get("urls", [data.get("url", account)])), single="urls" not in data)
    if not provider_apis_enabled():
        abort(409, "Account sync is off. Submit a public URL, upload media or import an archive.")
    match = next((x for x in registry() if x["id"] == platform), None)
    if not match:
        abort(404, "Unknown integration")
    if not match.get("api_configured"):
        abort(409, "The optional API connection is unavailable. Use Upload media, Import archive or Save a link.")
    if data.get("rights_confirmed") is not True:
        abort(400, "Confirm authorization for this account")
    mid = data.get("model_id")
    model = get_object(Model, integer(mid), edit=True) if mid not in (None, "") else None
    payload = {"platform": platform, "account": text(data.get("account", ""), 300),
               "limit": integer(data.get("limit", 20), 1, 100), "model_id": model.id if model else None,
               "download": boolean(data.get("download", False)), "rights_confirmed": True}
    if platform == "tiktok":
        from .tiktok_store import bind_job
        if payload["account"] not in ("", "me"):
            abort(400, "Use me for the authorized TikTok account.")
        if model and model.status == "archived":
            abort(400, "Choose an active model.")
        payload["account"] = "me"
        # Existing API clients still get media links unless they request a snapshot only.
        payload["metadata_only"] = boolean(data.get("metadata_only", False))
        if payload["metadata_only"] and (model or payload["download"]):
            abort(400, "Enable media import before assigning a model or downloading covers.")
        rate_limit("tiktok.sync", 30, 3600, str(current_user().id))
        bind_job(database(), payload)
    job = enqueue("connector", payload)
    database().commit()
    return jsonify(job=job_json(job)), 202


@bp.get("/integrations/tiktok/accounts")
@require_admin
def tiktok_accounts():
    from .models import TikTokAccount, TikTokVideo
    from .connectors import provider_apis_enabled
    from .tiktok_store import account_json, public_config
    page = integer(request.args.get("page", 1), 1, 100000)
    size = integer(request.args.get("per_page", 20), 1, 100)
    count = select(func.count()).where(TikTokVideo.account_id == TikTokAccount.id).scalar_subquery()
    rows = database().execute(select(TikTokAccount, count).order_by(
        TikTokAccount.updated_at.desc(), TikTokAccount.id.desc()).limit(size).offset((page - 1) * size))
    return jsonify(items=[account_json(account, n) for account, n in rows],
                   total=database().scalar(select(func.count()).select_from(TikTokAccount)),
                   page=page, per_page=size, api_enabled=provider_apis_enabled(), **public_config())


@bp.get("/integrations/tiktok/accounts/<int:account_id>/videos")
@require_admin
def tiktok_videos(account_id):
    from .models import TikTokAccount, TikTokVideo
    from .tiktok_store import account_json, video_json
    account = database().get(TikTokAccount, account_id)
    if account is None:
        abort(404, "TikTok account not found.")
    page = integer(request.args.get("page", 1), 1, 100000)
    size = integer(request.args.get("per_page", 20), 1, 100)
    stmt = select(TikTokVideo).where(TikTokVideo.account_id == account_id)
    count = database().scalar(select(func.count()).select_from(stmt.subquery()))
    records = database().scalars(stmt.order_by(TikTokVideo.create_time.desc(), TikTokVideo.video_id.desc())
                                 .limit(size).offset((page - 1) * size))
    return jsonify(account=account_json(account, count), items=[video_json(v) for v in records],
                   total=count, page=page, per_page=size)


@bp.delete("/integrations/tiktok/accounts/<int:account_id>")
@require_admin
def tiktok_clear(account_id):
    from .tiktok_store import erase_snapshot
    if body().get("confirm") is not True:
        abort(400, "Confirm removal of this account's saved TikTok data.")
    if not erase_snapshot(database(), account_id):
        database().rollback()
        abort(404, "TikTok account not found.")
    audit("tiktok.clear", "tiktok_account", account_id)
    database().commit()
    return jsonify(ok=True)


@bp.get("/jobs")
@require_user
def jobs_list():
    stmt = select(Job).where(True if current_user().role == "administrator" else Job.owner_id == current_user().id)
    if request.args.get("status"):
        stmt = stmt.where(Job.status == request.args["status"])
    return paginate(stmt.order_by(Job.id.desc()), job_json)


def own_job(job_id):
    obj = database().get(Job, job_id)
    if not obj:
        abort(404)
    if not owns(obj):
        abort(403)
    return obj


@bp.get("/jobs/<int:job_id>/facebook.zip")
@require_user
def facebook_zip(job_id):
    from .facebook_jobs import download_zip
    return download_zip(own_job(job_id))


@bp.post("/jobs/<int:job_id>/retry")
@require_user
def job_retry(job_id):
    obj = own_job(job_id)
    payload = parsed(obj.payload, {})
    if obj.kind == "import" and payload.get("mode") == "crawl" and current_user().role != "administrator":
        abort(403, "Website crawling requires administrator permission")
    if obj.kind == "removed_share":
        abort(409, "This URL has been removed.")
    if parsed(obj.payload, {}).get("shared_page_id") and current_user().role != "administrator":
        abort(403, "Administrator permission required")
    if obj.status not in ("failed", "cancelled"):
        abort(409, "Only failed or cancelled jobs can be retried")
    if obj.kind == "import" and payload.get("mode") == "crawl" and payload.get("unlimited") is True:
        if payload.get("model_id"):
            model = get_object(Model, payload["model_id"], edit=True)
            if (model.owner_id != payload.get("model_owner") or model.status == "archived"
                    or model.consent_status == "revoked" or not database().scalar(select(User.id).where(
                        User.id == model.owner_id, User.status == "active"))):
                abort(409, "The crawl destination has changed. Choose an active model and start a new crawl.")
        changed = database().execute(update(Job).where(
            Job.id == job_id, Job.status == obj.status, Job.attempts == obj.attempts
        ).values(status="queued", error="", progress=0, result="{}", cancel_requested=False,
                 lease_token=None, lease_until=None).execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            abort(409, "This crawl changed. Refresh and try again.")
        database().commit()
        database().refresh(obj)
        return jsonify(job=job_json(obj))
    if obj.kind == "duckduckgo_images":
        from .duckduckgo_jobs import check_retry
        prior_status, prior_updated, prior_attempts = obj.status, obj.updated_at, obj.attempts
        check_retry(obj)
        changed = database().execute(update(Job).where(
            Job.id == job_id, Job.kind == "duckduckgo_images", Job.status == prior_status,
            Job.updated_at == prior_updated, Job.attempts == prior_attempts
        ).values(status="queued", error="", progress=0, result="{}", cancel_requested=False,
                 lease_token=None, lease_until=None).execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            abort(409, "This search job changed. Refresh and try again.")
        database().commit()
        database().refresh(obj)
        return jsonify(job=job_json(obj))
    if parsed(obj.payload, {}).get("shared_page_id"):
        changed = database().execute(update(Job).where(
            Job.id == job_id, Job.kind == obj.kind, Job.status == obj.status,
            Job.updated_at == obj.updated_at, Job.attempts == obj.attempts
        ).values(status="queued", error="", progress=0, cancel_requested=False, lease_token=None, lease_until=None))
        if changed.rowcount != 1:
            abort(409, "This shared job changed. Refresh and try again.")
        database().commit()
        database().refresh(obj)
        return jsonify(job=job_json(obj))
    if obj.kind == "connector":
        from .connectors import provider_apis_enabled
        if not provider_apis_enabled():
            abort(409, "Account sync is off. Start a new import with public URLs or files.")
    if payload.get("reddit_bulk") is True:
        abort(409, "Start a new Reddit bulk import to reconfirm authorization, or choose Import archive.")
    if obj.kind == "source_archive":
        abort(409, "Choose Import archive again and reselect the file. The temporary copy was removed.")
    if obj.kind == "tiktok_album":
        abort(409, "Choose Import TikTok posts again to confirm the source and destination.")
    if obj.kind in {"facebook", "facebook_archive", "facebook_direct"}:
        from .facebook_jobs import check_retry
        check_retry(obj)
        obj.result = "{}"
    obj.status, obj.error, obj.progress, obj.cancel_requested = "queued", "", 0, False
    obj.lease_token, obj.lease_until = None, None
    database().commit()
    return jsonify(job=job_json(obj))


@bp.post("/jobs/<int:job_id>/cancel")
@require_user
def job_cancel(job_id):
    obj = own_job(job_id)
    if obj.status not in ("queued", "running"):
        abort(409, "Job is already finished")
    payload = parsed(obj.payload, {})
    if payload.get("shared_page_id") or (obj.kind == "import" and payload.get("mode") == "crawl"):
        if current_user().role != "administrator":
            abort(403, "Administrator permission required")
        changed = database().execute(update(Job).where(
            Job.id == job_id, Job.kind == obj.kind, Job.status.in_(("queued", "running")),
            Job.attempts == obj.attempts if obj.status == "running" else Job.attempts.in_((obj.attempts, obj.attempts + 1))
        ).values(cancel_requested=True, status=case((Job.status == "queued", "cancelled"), else_=Job.status))
          .execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            abort(409, "This job changed. Refresh and try again.")
        database().commit()
        database().refresh(obj)
        return jsonify(job=job_json(obj))
    obj.cancel_requested = True
    if obj.status == "queued":
        obj.status = "cancelled"
    database().commit()
    if obj.kind in IMPORT_INBOXES and obj.status == "cancelled":
        IMPORT_INBOXES[obj.kind].discard(current_app, parsed(obj.payload, {}))
    return jsonify(job=job_json(obj))


@bp.get("/review")
@require_user
def review_queue():
    db = database()
    user = current_user()
    model_ids = select(Model.id).where(True if user.role == "administrator" else Model.owner_id == user.id)
    media = db.scalars(select(Media).where(Media.status == "active", Media.model_id.is_(None), True if user.role == "administrator" else Media.owner_id == user.id).order_by(Media.id.desc()).limit(100))
    evidence = db.scalars(select(Evidence).where(Evidence.status == "pending", Evidence.model_id.in_(model_ids)).order_by(Evidence.id.desc()).limit(100))
    claims = db.scalars(select(Claim).where(Claim.status == "pending", True if user.role == "administrator" else Claim.user_id == user.id).limit(100))
    return jsonify(media=[media_json(x) for x in media], evidence=[evidence_json(x) for x in evidence], claims=[claim_json(x) for x in claims])


@bp.post("/reactions")
@require_user
def react():
    data = body()
    kind = choice(data.get("target_type"), {"model", "media", "album"})
    obj = target(kind, data.get("target_id"))
    row = database().scalar(select(Reaction).where(Reaction.target_type == kind, Reaction.target_id == obj.id, Reaction.user_id == current_user().id))
    if not row:
        row = Reaction(user_id=current_user().id, target_type=kind, target_id=obj.id)
        database().add(row)
    if "like" in data:
        row.vote = integer(data["like"], -1, 1)
    if "rating" in data:
        row.rating = integer(data["rating"], 1, 5) if data["rating"] is not None else None
    if "favorite" in data:
        row.favorite = boolean(data["favorite"])
    database().commit()
    return jsonify(stats=stats(kind, obj.id))


@bp.get("/favorites")
@require_user
def favorites():
    db = database()
    rows = db.scalars(select(Reaction).where(Reaction.user_id == current_user().id, Reaction.favorite.is_(True)).order_by(Reaction.id.desc()).limit(500))
    items = []
    for row in rows:
        cls, serializer = {"model": (Model, model_json), "media": (Media, media_json), "album": (Album, album_json)}[row.target_type]
        stmt = select(cls).where(cls.id == row.target_id, visible_clause(cls))
        if cls is Media:
            stmt = stmt.where(Media.status == "active")
        obj = db.scalar(stmt)
        if obj:
            items.append({"target_type": row.target_type, "target_id": row.target_id, "item": serializer(obj)})
    return jsonify(items=items, total=len(items))


def comment_json(obj):
    author = database().get(User, obj.user_id)
    return {"id": obj.id, "user_id": obj.user_id, "username": author.display_name if author and author.status != "deleted" else "Deleted account",
            "body": obj.body, "created_at": obj.created_at, "can_delete": bool(current_user() and (current_user().id == obj.user_id or current_user().role == "administrator"))}


@bp.get("/comments")
def comments_list():
    kind = request.args.get("target_type")
    obj = target(kind, request.args.get("target_id"))
    stmt = select(Comment).where(Comment.target_type == kind, Comment.target_id == obj.id, Comment.status == "visible").order_by(Comment.id.desc())
    return paginate(stmt, comment_json)


@bp.post("/comments")
@require_user
def comment_create():
    data = body()
    kind = data.get("target_type")
    obj = target(kind, data.get("target_id"))
    rate_limit("comment", 30, 3600, str(current_user().id))
    row = Comment(user_id=current_user().id, target_type=kind, target_id=obj.id, body=text(data.get("body", ""), 2000, True))
    database().add(row)
    database().commit()
    return jsonify(comment_json(row)), 201


@bp.delete("/comments/<int:comment_id>")
@require_user
def comment_delete(comment_id):
    obj = database().get(Comment, comment_id)
    if not obj:
        abort(404)
    if obj.user_id != current_user().id and current_user().role != "administrator":
        abort(403)
    obj.status = "deleted"
    audit("comment.delete", "comment", obj.id)
    database().commit()
    return jsonify(ok=True)


@bp.post("/reports")
@require_user
def report_create():
    data = body()
    kind = data.get("target_type")
    obj = target(kind, data.get("target_id"))
    rate_limit("report", 15, 3600, str(current_user().id))
    row = Report(user_id=current_user().id, target_type=kind, target_id=obj.id, reason=text(data.get("reason", ""), 3000, True))
    database().add(row)
    database().commit()
    return jsonify(ok=True, id=row.id), 201


@bp.get("/admin/users")
@require_admin
def admin_users():
    return paginate(select(User).order_by(User.id.desc()), lambda u: {**user_json(u), "created_at": u.created_at})


@bp.patch("/admin/users/<int:user_id>")
@require_admin
def admin_user_update(user_id):
    db = database()
    obj = db.get(User, user_id, with_for_update=True)
    if not obj or obj.status == "deleted":
        abort(404)
    data = body()
    role = choice(data.get("role", obj.role), {"administrator", "model", "user"})
    status = choice(data.get("status", obj.status), {"active", "suspended"})
    if obj.id == current_user().id and (role != "administrator" or status != "active"):
        abort(409, "You cannot remove your own administrator access")
    obj.role, obj.status = role, status
    obj.session_version += 1
    audit("account.admin_update", "user", obj.id, f"role={role};status={status}")
    db.commit()
    if obj.id == current_user().id:
        session["mm_sv"] = obj.session_version
    return jsonify(user=user_json(obj))


def claim_json(obj):
    model = database().get(Model, obj.model_id)
    user = database().get(User, obj.user_id)
    return {"id": obj.id, "model_id": obj.model_id, "model_name": model.name if model else None,
            "user_id": obj.user_id, "username": user.username if user else None, "evidence": obj.evidence,
            "status": obj.status, "created_at": obj.created_at}


@bp.get("/admin/claims")
@require_admin
def claims_list():
    return paginate(select(Claim).order_by(Claim.id.desc()), claim_json)


@bp.patch("/admin/claims/<int:claim_id>")
@require_admin
def claim_decide(claim_id):
    obj = database().get(Claim, claim_id, with_for_update=True)
    if not obj:
        abort(404)
    if obj.status != "pending":
        abort(409, "Claim already reviewed")
    obj.status = choice(body().get("status"), {"approved", "rejected"})
    if obj.status == "approved":
        claimant = database().get(User, obj.user_id)
        if claimant.status != "active" or claimant.role != "model":
            abort(409, "Claimant must have an active model account")
        model = database().get(Model, obj.model_id)
        model.owner_id = obj.user_id
        database().execute(update(Claim).where(Claim.model_id == obj.model_id, Claim.id != obj.id, Claim.status == "pending").values(status="rejected", reviewer_id=current_user().id, reviewed_at=now()))
    obj.reviewer_id, obj.reviewed_at = current_user().id, now()
    audit("claim." + obj.status, "model", obj.model_id)
    database().commit()
    return jsonify(claim_json(obj))


def audit_json(obj):
    return {key: getattr(obj, key) for key in ("id", "actor_id", "action", "target_type", "target_id", "detail", "created_at")}


@bp.get("/admin/audit")
@require_admin
def audit_list():
    return paginate(select(Audit).order_by(Audit.id.desc()), audit_json)


def report_json(obj):
    return {key: getattr(obj, key) for key in ("id", "user_id", "target_type", "target_id", "reason", "note", "status", "created_at", "updated_at")}


@bp.get("/admin/reports")
@require_admin
def reports_list():
    return paginate(select(Report).order_by(Report.id.desc()), report_json)


@bp.patch("/admin/reports/<int:report_id>")
@require_admin
def report_review(report_id):
    obj = database().get(Report, report_id)
    if not obj:
        abort(404)
    data = body()
    obj.status = choice(data.get("status"), {"open", "reviewing", "resolved", "dismissed"})
    obj.note, obj.reviewer_id = text(data.get("note", ""), 2000), current_user().id
    audit("report." + obj.status, "report", obj.id)
    database().commit()
    return jsonify(report_json(obj))


@bp.get("/admin/settings")
@require_admin
def admin_settings():
    db = database()
    return jsonify(site_name=setting(db, "site_name"), theme=setting(db, "theme"),
                   registration_open=setting(db, "registration_open") == "true",
                   ignore_robots=robots.configured(db))


@bp.patch("/admin/settings")
@require_admin
def settings_update():
    data = body()
    if "site_name" in data:
        set_setting(database(), "site_name", text(data["site_name"], 80, True))
    if "theme" in data:
        set_setting(database(), "theme", choice(data["theme"], {"violet", "ocean", "rose"}))
    if "registration_open" in data:
        set_setting(database(), "registration_open", "true" if boolean(data["registration_open"]) else "false")
    if "ignore_robots" in data:
        robots.configure(database(), boolean(data["ignore_robots"]), actor_id=current_user().id)
    if "ignore_robots" not in data or len(data) > 1:
        audit("settings.update")
    database().commit()
    return admin_settings()


@bp.get("/admin/health")
@require_admin
def admin_health():
    import shutil
    from .faces import engine_status
    engine = current_app.extensions["mm_engine"]
    db = database()
    heartbeat = int(setting(db, "worker_heartbeat", "0"))
    free = shutil.disk_usage(current_app.config["DATA_DIR"]).free
    return jsonify(status="ok", database=engine.dialect.name, worker_alive=now()-heartbeat < 45,
                   worker_heartbeat=heartbeat, disk_free_bytes=free, ffmpeg=bool(shutil.which("ffmpeg")),
                   faces=engine_status(), legacy_available=current_app.config.get("LEGACY_AVAILABLE", False))


@bp.patch("/account")
@require_user
def account_update():
    data = body()
    user = current_user()
    if "display_name" in data:
        user.display_name = text(data["display_name"], 120, True)
    if "email" in data or "new_password" in data:
        if not password_valid(user.password_hash, data.get("current_password", "")):
            abort(403, "Current password is required")
        if "email" in data:
            email = text(data["email"], 254).lower() or None
            if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
                abort(400, "Enter a valid email address")
            user.email = email
        if data.get("new_password"):
            password = data["new_password"]
            if not isinstance(password, str) or not 12 <= len(password) <= 256:
                abort(400, "Password must contain 12–256 characters")
            user.password_hash = password_hash(password)
            user.session_version += 1
            session["mm_sv"] = user.session_version
            session["mm_csrf"] = secrets.token_urlsafe(32)
    audit("account.update", "user", user.id)
    database().commit()
    return jsonify(user=user_json(user), csrf=csrf_token())


@bp.get("/account/export")
@require_user
def account_export():
    user = current_user()
    db = database()
    payload = {"version": current_app.config["VERSION"], "exported_at": now(), "account": user_json(user),
               "models": [model_json(x) for x in db.scalars(select(Model).where(Model.owner_id == user.id))],
               "media": [media_json(x) for x in db.scalars(select(Media).where(Media.owner_id == user.id, Media.status == "active"))],
               "albums": [album_json(x) for x in db.scalars(select(Album).where(Album.owner_id == user.id))],
               "comments": [comment_json(x) for x in db.scalars(select(Comment).where(Comment.user_id == user.id))],
               "reports": [report_json(x) for x in db.scalars(select(Report).where(Report.user_id == user.id))]}
    response = jsonify(payload)
    response.headers["Content-Disposition"] = 'attachment; filename="modelmanager-account.json"'
    return response


@bp.delete("/account")
@require_user
def account_delete():
    user = current_user()
    if not password_valid(user.password_hash, body().get("password", "")):
        abort(403, "Current password required")
    if user.role == "administrator":
        abort(409, "Transfer administration and have another administrator remove your admin role before deleting your account")
    db = database()
    model_ids = list(db.scalars(select(Model.id).where(Model.owner_id == user.id)))
    from .face_daemon import invalidate
    affected = or_(FaceEnrollment.actor_id == user.id, FaceEnrollment.model_id.in_(model_ids),
                   FaceEnrollment.media_id.in_(select(Media.id).where(Media.owner_id == user.id)))
    affected_profiles = list(db.scalars(select(FaceEnrollment.model_id).where(affected).distinct()))
    db.execute(delete(FaceEnrollment).where(affected))
    if affected_profiles:
        invalidate(db, affected_profiles)
    db.execute(update(Model).where(Model.owner_id == user.id).values(visibility="private", status="archived", biometric_consent=False, consent_status="revoked"))
    db.execute(update(Media).where(or_(Media.owner_id == user.id, Media.model_id.in_(model_ids))).values(visibility="private", status="deleted", biometric_consent=False, face_score=None))
    db.execute(update(Album).where(Album.owner_id == user.id).values(visibility="private"))
    db.execute(delete(Reaction).where(Reaction.user_id == user.id))
    db.execute(update(Comment).where(Comment.user_id == user.id).values(status="deleted", body="[deleted]"))
    archives = list(db.execute(select(Job.kind, Job.payload).where(
        Job.owner_id == user.id, Job.kind.in_(tuple(IMPORT_INBOXES)), Job.status == "queued")))
    db.execute(update(Job).where(Job.owner_id == user.id, Job.status.in_(["queued", "running"])).values(cancel_requested=True))
    user.status, user.username, user.display_name, user.email = "deleted", f"deleted-{user.id}-{secrets.token_hex(4)}", "Deleted account", None
    user.password_hash = password_hash(secrets.token_urlsafe(48))
    user.session_version += 1
    audit("account.delete", "user", user.id)
    db.commit()
    for kind, raw in archives:
        IMPORT_INBOXES[kind].discard(current_app, parsed(raw, {}))
    session.clear()
    return jsonify(ok=True, message="Account disabled and personal access removed. Archived records and backups follow operator retention policy.")


@bp.get("/face-daemon")
@require_admin
def face_daemon_status():
    from .face_daemon import status
    return jsonify(status(database()))


@bp.post("/face-daemon")
@require_admin
def face_daemon_change():
    from .face_daemon import PAUSED, retry_failed, status
    data = body()
    db = database()
    if set(data) == {"paused"}:
        paused = boolean(data["paused"])
        set_setting(db, PAUSED, "1" if paused else "0")
        audit("face.pause" if paused else "face.resume")
    elif set(data) == {"retry_failed"} and data["retry_failed"] is True:
        retry_failed(db)
        audit("face.retry_failed")
    else:
        abort(400, "Choose pause, resume or retry failed checks")
    db.commit()
    return jsonify(status(db))


@bp.post("/models/<int:model_id>/face-enroll")
@require_user
def face_enroll(model_id):
    from .faces import require_enrollment_consent, face_vector
    model = get_object(Model, model_id, edit=True)
    data = body()
    media = get_object(Media, integer(data.get("media_id")), edit=True)
    note = text(data.get("consent_note", ""), 2000, True)
    require_enrollment_consent(model, media)
    face_vector(media)  # Validates runtime, local file, and exactly one face.
    # Inference can take time. Reacquire permissions after it completes.
    db = database()
    db.rollback()
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    db.refresh(model, with_for_update=True)
    db.refresh(media, with_for_update=True)
    if not can_edit(model) or not can_edit(media) or current_user().status != "active":
        abort(403, "Enrollment permission changed")
    require_enrollment_consent(model, media)
    if database().scalar(select(func.count()).select_from(FaceEnrollment).where(FaceEnrollment.model_id == model.id)) >= 5:
        abort(400, "At most five enrollment samples per model")
    row = FaceEnrollment(model_id=model.id, media_id=media.id, actor_id=current_user().id, consent_note=note)
    from .face_daemon import invalidate
    database().add(row)
    invalidate(database(), [model.id])
    audit("face.enroll", "model", model.id)
    database().commit()
    return jsonify(ok=True, enrollment_id=row.id), 201


@bp.delete("/models/<int:model_id>/face-enroll")
@require_user
def face_revoke(model_id):
    model = get_object(Model, model_id, edit=True)
    model.biometric_consent = False
    clear_enrollment(model.id)
    audit("face.revoke", "model", model.id)
    database().commit()
    return jsonify(ok=True)


@bp.post("/models/<int:model_id>/face-check")
@require_user
def face_check(model_id):
    from .faces import require_enrollment_consent, engine_status
    model = get_object(Model, model_id, edit=True)
    ids = body().get("media_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 50:
        abort(400, "Choose 1–50 consented images of this model")
    ids = list(dict.fromkeys(integer(x) for x in ids))
    for mid in ids:
        require_enrollment_consent(model, get_object(Media, mid, edit=True))
    if database().scalar(select(FaceEnrollment.id).where(
            FaceEnrollment.model_id == model.id, FaceEnrollment.media_id.in_(ids))):
        abort(400, "Choose comparison images other than the enrolled references")
    if not engine_status()["available"]:
        abort(409, "Install the optional local face engine and verified model files first")
    if not database().scalar(select(FaceEnrollment.id).where(FaceEnrollment.model_id == model.id)):
        abort(409, "Enroll at least one consented reference image first")
    job = enqueue("face_check", {"model_id": model.id, "media_ids": ids})
    database().commit()
    return jsonify(job=job_json(job)), 202
