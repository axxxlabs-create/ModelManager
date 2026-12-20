"""Private media-only ZIP and saved-page imports for every registered source.

The selected platform is an operator's label. Only embedded bytes are processed.
Never invoke a provider, browser, remote URL or external templating engine.
"""
from __future__ import annotations

import io
from pathlib import Path
from urllib.parse import urlsplit

from flask import abort, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from . import facebook_archive as reader
from .api import choice, get_object, integer, job_json
from .auth import current_user, rate_limit
from .connectors import SOURCE_NAMES
from .db import database
from .import_inbox import LowSpace, require_space, source_archive as inbox
from .media import MAX_FILE, store_upload
from .models import Audit, Job, Media, Model, User
from .safe_http import validate_public_url

KIND = "source_archive"


def queue():
    user = current_user()
    rate_limit("source.archive", 12, 3600, str(user.id))
    db = database()
    if request.form.get("rights_confirmed") != "1":
        abort(400, "Confirm permission to import and save these files.")
    platform = choice(request.form.get("platform"), SOURCE_NAMES)
    mid = request.form.get("model_id")
    model = None
    if mid:
        if user.role not in {"administrator", "model"}:
            abort(403, "Import unassigned media or choose a profile you manage as a model or administrator.")
        model = get_object(Model, integer(mid), edit=True)
        if (model.status == "archived" or model.consent_status == "revoked"
                or not db.scalar(select(User.id).where(User.id == model.owner_id, User.status == "active"))):
            abort(409, "Choose an active model whose permission has not been withdrawn.")
    params = dict(platform=platform, model_id=model.id if model else None,
                  model_owner=model.owner_id if model else None, rights_confirmed=True,
                  kind=choice(request.form.get("kind", "both"), {"both", "image", "video"}),
                  limit=integer(request.form.get("limit", 100), 1, 100))
    files = request.files.getlist("file")
    if len(files) != 1:
        abort(400, "Choose one ZIP or saved page.")
    ext = Path(files[0].filename or "").suffix.lower()
    if ext not in {".zip", ".mhtml", ".mht"}:
        abort(400, "Choose a media ZIP or a saved .mhtml or .mht page.")
    busy = db.scalar(select(func.count()).select_from(Job).where(
        Job.owner_id == user.id, Job.kind == KIND, Job.status.in_(("queued", "running"))))
    if busy >= 4:
        abort(429, "Let an earlier archive job finish before adding another.")
    job = inbox.enqueue(KIND, params, ext, files[0].stream)
    return jsonify(jobs=[job_json(job)]), 202


def _page_origin(sources):
    # The selected source can be a search engine and the actual page an
    # unrelated site. Keep only its web origin, never query strings or paths.
    origins = set()
    for site in filter(None, sources):
        parsed = urlsplit(validate_public_url(site))
        origins.add(f"{parsed.scheme}://{parsed.netloc}/")
    if len(origins) != 1:
        raise ValueError("Choose a saved HTML page with one web origin, or use a media ZIP.")
    return origins.pop()


def _save(ctx, item, index):
    p = ctx.payload
    raw = item.pop("raw")
    require_space(ctx.app, max(MAX_FILE, 2 * len(raw)))
    name = SOURCE_NAMES[p["platform"]]
    title = f"{name} {'photo' if item['kind'] == 'image' else 'video'} {index}"
    media = store_upload(io.BytesIO(raw), item["filename"], ctx.owner_id, title=title,
                         source_url=item.get("source", ""), source_platform=p["platform"],
                         model_id=p["model_id"])
    del raw
    key = f"archive:{ctx.owner_id}:{p['platform']}:{p['model_id'] or 0}:{media.sha256}"
    if p["platform"] == "facebook" and p["model_id"]:
        # Sharing the Facebook key keeps previous saved-file imports idempotent.
        key = f"facebook:{ctx.owner_id}:{p['model_id']}:{media.sha256}"
    media.legacy_key = key
    sessions = ctx.app.extensions["mm_session"]
    existing = select(Media.id).where(Media.legacy_key == key)
    try:
        with sessions.begin() as db:
            ctx.check(transaction=db)
            if db.scalar(existing):
                return None
            db.add(media)
            db.flush()
            db.add(Audit(actor_id=ctx.owner_id, action="media.import", target_type="media",
                         target_id=media.id, detail=f"{p['platform']} archive job {ctx.id}"))
            return media.id
    except IntegrityError:
        with sessions() as db:
            if not db.scalar(existing):
                raise
        return None


def run(ctx):
    p = ctx.payload
    if p.get("rights_confirmed") is not True or p.get("platform") not in SOURCE_NAMES:
        raise ValueError("Choose a supported source and confirm permission.")
    path = inbox.path(ctx.app, p["staged"])
    if path.is_symlink() or not path.is_file():
        raise ValueError("Select the original archive again.")
    result = dict(platform=p["platform"], created=0, skipped=0, failed=0, media_ids=[], warnings=[])
    if path.suffix != ".zip":
        result["archive_stats"] = {}
    ctx.check(progress=2, partial=result)
    try:
        stream = reader.iter_media(path, kind=p["kind"], limit=p["limit"], checkpoint=ctx.check,
                                   warnings=result["warnings"], stats=result.get("archive_stats"),
                                   page_validator=_page_origin)
        for index, item in enumerate(stream, 1):
            ctx.check()
            try:
                mid = _save(ctx, item, index)
            except LowSpace:
                raise
            except (HTTPException, ValueError):
                result["failed"] += 1
                if len(result["warnings"]) < 10:
                    result["warnings"].append(f"Item {index} failed validation. Check its format and dimensions.")
            else:
                if mid is None:
                    result["skipped"] += 1
                else:
                    result["media_ids"].append(mid)
                    result["created"] += 1
            ctx.check(progress=3 + int(93 * index / p["limit"]), partial=result)
    except OSError:
        raise ValueError("Storage error. Check permissions and free space.") from None
    finally:
        ctx.check(partial=result)
    if not result["created"] and not result["skipped"]:
        if result["failed"]:
            raise ValueError("No files passed validation. Check the job warnings or upload the originals.")
        stats = result.get("archive_stats")
        if stats and stats["filtered"] and not (stats["type_mismatch"] or stats["invalid"] or stats["unsupported"]):
            raise ValueError("No supported embedded photos or videos. Try a media-only ZIP.")
        raise ValueError(reader.empty_reason(stats))
    return result
