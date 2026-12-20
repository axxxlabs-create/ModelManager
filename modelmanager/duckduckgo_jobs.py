"""Private per-model image searches and bounded background downloads."""
from __future__ import annotations

import hashlib
import io
import json
import time

from flask import Blueprint, abort, current_app, jsonify
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from . import duckduckgo_images as search
from .api import body, get_object, job_json
from .auth import current_user, rate_limit, require_user
from .db import database, set_setting, setting
from .import_inbox import LowSpace, require_space
from .jobs import Cancelled
from .media import store_upload
from .models import Audit, Job, Media, Model, User, now
from .public_import import batch, download_media

KIND = "duckduckgo_images"
COOLDOWN = "duckduckgo_retry_after"
MAX_FILE = 20 * 1024**2
MAX_JOB_SECONDS = 600
bp = Blueprint("duckduckgo_images", __name__, url_prefix="/api/v1/models")


def _key(model_id):
    return "duckduckgo_model_" + str(model_id)


def _target(model_id):
    user = current_user()
    if not user or user.role not in {"administrator", "model"}:
        abort(403, "An administrator or model account is required.")
    model = get_object(Model, model_id, edit=True)
    if (model.status == "archived" or model.consent_status == "revoked"
            or not database().scalar(select(User.id).where(User.id == model.owner_id, User.status == "active"))):
        abort(409, "Choose an active model whose consent has not been revoked.")
    return model


def _settings(model_id):
    try:
        return search.options(json.loads(setting(database(), _key(model_id), "{}")))
    except (ValueError, TypeError):
        return search.options({})


def _options(data):
    try:
        return search.options(data)
    except ValueError as exc:
        abort(400, str(exc))


def _queries(model, settings):
    try:
        return search.queries_for(model.name, settings["keywords"])
    except ValueError as exc:
        abort(400, str(exc))


def _active(model_id, exclude=None):
    stmt = select(Job).where(Job.kind == KIND, Job.status.in_(("queued", "running")))
    if exclude is not None:
        stmt = stmt.where(Job.id != exclude)
    # Payload inspection is portable to both supported database backends.
    for job in database().scalars(stmt.order_by(Job.id)):
        if json.loads(job.payload).get("model_id") == model_id:
            return job
    return None


def _cooldown():
    try:
        remaining = int(setting(database(), COOLDOWN, "0")) - now()
    except ValueError:
        remaining = 0
    if remaining > 0:
        abort(429, f"DuckDuckGo requested a pause. Try again in {(remaining + 59) // 60} minutes.")


def _lock_target(model_id, *, release=False):
    """Serialize settings/start/retry against the destination on SQLite and MariaDB."""
    db = database()
    user = current_user()
    uid, version = user.id, user.session_version
    if release:
        db.commit()
    changed = db.execute(update(Model).where(Model.id == model_id).values(updated_at=Model.updated_at))
    if changed.rowcount != 1:
        abort(404, "Model profile not found.")
    db.expire_all()
    actor = db.scalar(select(User).where(User.id == uid, User.status == "active",
                                        User.session_version == version).with_for_update())
    if not actor:
        abort(403, "Your account access changed. Sign in again.")
    return _target(model_id)


def _reply(model, settings):
    active = _active(model.id)
    can_view = not active or current_user().role == "administrator" or active.owner_id == current_user().id
    active_json = job_json(active) if active and can_view else (
        {"id": active.id, "kind": KIND, "status": active.status, "can_view": False} if active else None)
    return dict(model_id=model.id, model_name=model.name, settings=settings,
                queries=_queries(model, settings), active_job=active_json)


@bp.get("/<int:model_id>/duckduckgo")
@require_user
def config_get(model_id):
    model = _target(model_id)
    return jsonify(_reply(model, _settings(model.id)))


@bp.put("/<int:model_id>/duckduckgo")
@require_user
def config_save(model_id):
    _target(model_id)
    settings = _options({**_settings(model_id), **body()})
    rate_limit("duckduckgo.settings", 60, 300, str(current_user().id))
    model = _lock_target(model_id, release=True)
    _queries(model, settings)
    set_setting(database(), _key(model_id), json.dumps(settings))
    database().add(Audit(actor_id=current_user().id, action="duckduckgo.settings", target_type="model", target_id=model_id))
    database().commit()
    return jsonify(_reply(model, settings))


def _capacity(model_id, owner_id, exclude=None):
    if _active(model_id, exclude):
        abort(409, "An image search is already queued or running for this model. Open Job queue to follow or cancel it.")
    count = database().scalar(select(func.count()).select_from(Job).where(
        Job.kind == KIND, Job.owner_id == owner_id, Job.status.in_(("queued", "running"))))
    if count >= 4:
        abort(429, "Let a DuckDuckGo search finish or cancel one before queuing more.")


@bp.post("/<int:model_id>/duckduckgo/scrape")
@require_user
def queue(model_id):
    from .api import enqueue
    _target(model_id)
    data = body()
    if data.get("rights_confirmed") is not True:
        abort(400, "Confirm permission to collect and save these images.")
    settings = _options({**_settings(model_id), **data})
    uid = current_user().id
    rate_limit("duckduckgo.search", 12, 3600, str(uid))
    model = _lock_target(model_id, release=True)
    _cooldown()
    _capacity(model.id, uid)
    queries = _queries(model, settings)
    set_setting(database(), _key(model_id), json.dumps(settings))
    payload = dict(settings, model_id=model.id, model_owner=model.owner_id,
                   model_name=model.name, queries=queries, rights_confirmed=True)
    job = enqueue(KIND, payload)
    database().commit()
    return jsonify(job=job_json(job)), 202


def public_details(job, result):
    payload = json.loads(job.payload)
    model = database().get(Model, payload.get("model_id"))
    user = current_user()
    allowed = bool(user and model and (user.role == "administrator" or model.owner_id == user.id))
    active_owner = bool(model and database().scalar(select(User.id).where(User.id == model.owner_id, User.status == "active")))
    can_import = bool(allowed and user.role in {"administrator", "model"} and active_owner
                      and model.status != "archived" and model.consent_status != "revoked")
    details = {key: payload.get(key) for key in ("model_id", "queries", "keywords", "limit", "safesearch")}
    details["model_name"] = payload.get("model_name", "") if allowed else "Former destination"
    return dict(details, duckduckgo=details, can_import=can_import)


def check_retry(job):
    payload = json.loads(job.payload)
    model = _lock_target(payload["model_id"])
    if model.owner_id != payload.get("model_owner") or model.name != payload.get("model_name"):
        abort(409, "The model name or owner changed. Open the profile and start a fresh image search.")
    if payload.get("rights_confirmed") is not True:
        abort(409, "Open the model profile and confirm a new image search.")
    _cooldown()
    _capacity(model.id, job.owner_id, exclude=job.id)
    # Root's retry endpoint performs a compare-and-set in this same transaction.


def _store_cooldown(ctx, error):
    with ctx.app.extensions["mm_session"].begin() as db:
        until = now() + error.retry_after
        try:
            until = max(until, int(setting(db, COOLDOWN, "0")))
        except ValueError:
            pass
        set_setting(db, COOLDOWN, until)


def run(ctx):
    payload = ctx.payload
    if payload.get("rights_confirmed") is not True:
        raise ValueError("Confirm permission before starting an image search.")
    settings = search.options(payload)
    queries = search.queries_for(payload["model_name"], settings["keywords"])
    factory = ctx.app.extensions["mm_session"]
    summary = dict(created=0, saved=0, skipped=0, failed=0, examined=0, pages=0,
                   media_ids=[], warnings=[], platform=KIND, model_id=payload["model_id"], queries=queries)
    ctx.check(progress=1, partial=summary)
    with factory() as db:
        try:
            remaining = int(setting(db, COOLDOWN, "0")) - now()
        except ValueError:
            remaining = 0
        if remaining > 0:
            raise ValueError("DuckDuckGo is paused after an access restriction. Retry this job later.")
    deadline = time.monotonic() + MAX_JOB_SECONDS

    def checkpoint():
        ctx.check()
        if time.monotonic() >= deadline:
            raise ValueError("The ten-minute import limit was reached. Use fewer keywords or a smaller image limit.")

    discovery = search.Search(checkpoint=checkpoint)
    try:
        with batch():
            for row in discovery.results(queries, settings["limit"], settings["safesearch"]):
                checkpoint()
                summary["examined"] += 1
                summary["pages"] = discovery.pages
                index = summary["examined"]
                digest = hashlib.sha256(row["image_url"].encode()).hexdigest()
                prefix = f"ddg:{payload['model_id']}:{digest}"
                key = f"{prefix}:{ctx.id}"
                with factory() as db:
                    duplicate = db.scalar(select(Media.id).where(Media.model_id == payload["model_id"],
                        Media.legacy_key.like(prefix + ":%"),
                        or_(Media.status == "active", Media.legacy_key == key)))
                if duplicate:
                    summary["skipped"] += 1
                    ctx.check(progress=5 + int(index / settings["limit"] * 85), partial=summary)
                    continue
                try:
                    require_space(ctx.app, MAX_FILE)
                    raw, mime = download_media(row["image_url"], max_bytes=MAX_FILE)
                    if not mime.startswith("image/"):
                        raise ValueError("The source did not return an image.")
                    obj = store_upload(io.BytesIO(raw), "duckduckgo.img", ctx.owner_id,
                        title=row["title"], model_id=payload["model_id"],
                        source_url=row["source_url"], source_platform=KIND)
                    del raw
                    obj.visibility, obj.review_state, obj.biometric_consent = "private", "unreviewed", False
                    obj.description = "DuckDuckGo image-search candidate. Query: " + row["query"] + ". Review the source and subject before publishing."
                    obj.legacy_key = key
                    checkpoint()
                    with factory.begin() as db:
                        ctx.check(transaction=db)
                        existing = db.scalar(select(Media.id).where(Media.model_id == payload["model_id"],
                            Media.status == "active", Media.kind == "image", Media.sha256 == obj.sha256))
                        if existing:
                            summary["skipped"] += 1
                        else:
                            db.add(obj)
                            db.flush()
                            media_id = obj.id
                            db.add(Audit(actor_id=ctx.owner_id, action="duckduckgo.import", target_type="media", target_id=media_id))
                            summary["created"] += 1
                            summary["saved"] += 1
                            summary["media_ids"].append(media_id)
                        # A cancellation after this commit still shows exactly
                        # which images this transaction saved or skipped.
                        ctx.check(transaction=db, partial=summary)
                except (Cancelled, LowSpace):
                    raise
                except IntegrityError:
                    with factory() as db:
                        if not db.scalar(select(Media.id).where(Media.legacy_key == key)):
                            raise
                    summary["skipped"] += 1
                except (ValueError, HTTPException, OSError) as exc:
                    summary["failed"] += 1
                    if len(summary["warnings"]) < 10:
                        message = exc.description if isinstance(exc, HTTPException) else (
                            "Storage is unavailable." if isinstance(exc, OSError) else str(exc)[:180])
                        summary["warnings"].append(f"Image {index}: {message}")
                ctx.check(progress=5 + int(index / settings["limit"] * 85), partial=summary)
    except search.SearchBlocked as exc:
        _store_cooldown(ctx, exc)
        summary["warnings"].append(str(exc))
        ctx.check(partial=summary)
        raise
    summary["pages"] = discovery.pages
    if not summary["examined"]:
        summary["warnings"].append("No downloadable image results were returned. Try different keywords.")
    ctx.check(progress=95, partial=summary)
    if summary["failed"] and not summary["created"] and not summary["skipped"]:
        raise ValueError("No images could be saved. Review the job warnings or try different keywords.")
    return summary
