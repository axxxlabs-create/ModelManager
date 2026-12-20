"""API-free Facebook imports. Job payloads contain no credentials or CDN URLs."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import zipfile

from flask import Response, abort, current_app, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from .api import body, choice, enqueue, get_object, integer, job_json, text
from .auth import current_user, rate_limit
from .db import database, set_setting, setting
from .media import MAX_FILE, permitted_path, store_upload
from .models import Audit, Job, Media, Model, User, now
from .safe_http import NetworkError
from .robots import ignore_robots

from .import_inbox import LowSpace, facebook as inbox, require_space as _space

TEMPORARY = inbox.kinds
_path, discard, clean_inbox = inbox.path, inbox.discard, inbox.clean
NETWORK_FILE = 32 * 1024**2
NETWORK_TOTAL = 256 * 1024**2
COOLDOWN = "facebook_public_retry_after"


def _target(model_id):
    model = get_object(Model, integer(model_id), edit=True)
    if (model.status == "archived" or model.consent_status == "revoked" or
            not database().scalar(select(User.id).where(User.id == model.owner_id, User.status == "active"))):
        abort(409, "Choose an active model whose consent has not been revoked.")
    return model


def _admit(archive=False):
    user = current_user()
    if user.role not in {"administrator", "model"}:
        abort(403, "An administrator or model account is required.")
    rate_limit("facebook.archive" if archive else "facebook.public", 12, 3600, str(user.id))


def _options(data):
    model = _target(data.get("model_id"))
    return {"model_id": model.id, "kind": choice(data.get("kind", "both"), {"both", "image", "video"}),
            "limit": integer(data.get("limit", 25), 1, 100), "rights_confirmed": True}


def _capacity(user_id, kind, count):
    active = database().scalar(select(func.count()).select_from(Job).where(
        Job.owner_id == user_id, Job.kind == kind, Job.status.in_({"queued", "running"})))
    if active + count > (4 if kind == "facebook_archive" else 40):
        abort(429, "Let earlier Facebook jobs finish or cancel them before submitting more.")


def _cooldown(db):
    seconds = int(setting(db, COOLDOWN, "0")) - now()
    if seconds > 0:
        abort(429, f"Facebook requested a pause. Retry in {(seconds + 59) // 60} min or import a saved file.")


def queue_public():
    from .facebook_public import normalize_source
    _admit()
    data = body()
    if data.get("rights_confirmed") is not True:
        abort(400, "Confirm permission to collect and save these files.")
    options = _options(data)
    options["max_pages"] = integer(data.get("max_pages", 8), 1, 15)
    sources = data.get("sources")
    if not isinstance(sources, list) or not 1 <= len(sources) <= 20:
        abort(400, "Submit 1–20 Facebook sources, one per line.")
    validated = {}
    for i, raw in enumerate(sources, 1):
        try:
            source = normalize_source(text(raw, 2048, True))
            if len(source) > 2048:
                raise ValueError("The Facebook link is too long.")
        except ValueError:
            abort(400, f"Source {i} is invalid. Use a Facebook username, ID or public HTTPS link.")
        validated[source] = None
    _cooldown(database())
    _capacity(current_user().id, "facebook", len(validated))
    jobs = [enqueue("facebook", dict(options, url=source)) for source in validated]
    database().commit()
    return jsonify(jobs=[job_json(job) for job in jobs]), 202


def check_retry(job):
    if job.kind == "facebook_direct":
        abort(409, "Submit fresh direct links to retry this download.")
    if job.kind == "facebook_archive":
        abort(409, "Select the saved Facebook file again to retry this import.")
    _admit()
    payload = json.loads(job.payload)
    _target(payload["model_id"])
    _cooldown(database())
    _capacity(job.owner_id, job.kind, 1)


def public_details(job, result):
    """Only the queue owner and administrators may see the source that was submitted."""
    from .facebook_public import POLICY_DENIED
    payload = json.loads(job.payload)
    mid = payload["model_id"]
    row = database().execute(select(Model, User.status).outerjoin(User, User.id == Model.owner_id)
                             .where(Model.id == mid)).first()
    model, owner_status = row or (None, None)
    if job.kind == "facebook_direct":
        source = "Direct media links"
    elif job.kind == "facebook_archive":
        source = "Media ZIP" if payload["staged"].endswith(".zip") else "Saved Facebook page"
    else:
        source = payload["url"]
    actor = current_user()
    allowed = model and (actor.role == "administrator" or model.owner_id == actor.id)
    can_import = bool(allowed and actor.role in {"administrator", "model"} and owner_status == "active"
                      and model.status != "archived" and model.consent_status != "revoked")
    # Also recognize denials saved by 1.4.0, without rewriting job history.
    denied = job.kind == "facebook" and job.status == "failed" and (
        POLICY_DENIED in (job.error or "") or any(POLICY_DENIED in msg for msg in result.get("warnings", [])))
    details = dict(model_id=mid, model_name=model.name if allowed else "Former destination", source=source)
    return dict(facebook=details, can_import=can_import, policy_blocked=denied,
                can_retry_online=denied and can_import and ignore_robots())


def queue_direct():
    from .facebook_public import is_media_url
    _admit()
    data = body()
    if data.get("rights_confirmed") is not True:
        abort(400, "Confirm permission to download and store these files.")
    options = _options(data)
    links = data.get("links")
    if not isinstance(links, list) or not 1 <= len(links) <= 100:
        abort(400, "Submit 1–100 direct Facebook media links.")
    unique = {}
    for index, raw in enumerate(links, 1):
        link = text(raw, 4096, True)
        if not is_media_url(link):
            abort(400, f"Link {index} must be an HTTPS Facebook media link on fbcdn.net or fbsbx.com.")
        unique[link] = None
    _cooldown(database())
    _capacity(current_user().id, "facebook_direct", 1)
    return _queue_staged("facebook_direct", options, ".links", io.BytesIO("\n".join(unique).encode()))


def queue_archive():
    _admit(archive=True)
    if request.form.get("rights_confirmed") != "1":
        abort(400, "Confirm permission to import and save these files.")
    options = _options(request.form)
    _capacity(current_user().id, "facebook_archive", 1)
    files = request.files.getlist("file")
    if len(files) != 1:
        abort(400, "Select one saved Facebook page or a media ZIP.")
    upload = files[0]
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in {".zip", ".mht", ".mhtml"}:
        abort(400, "Choose a .zip, .mht or .mhtml file.")
    return _queue_staged("facebook_archive", options, suffix, upload.stream)


def _queue_staged(kind, options, suffix, stream):
    job = inbox.enqueue(kind, options, suffix, stream)
    return jsonify(jobs=[job_json(job)]), 202


def _save(ctx, item, budget):
    from . import facebook_public as public
    p = ctx.payload
    kind = item.get("kind")
    source = public.normalize_source(item["source"]) if item.get("source") else p.get("url", "")
    if ctx.kind != "facebook_archive":
        # Reserve the full allowance before a request. Some failures do not
        # report how many bytes the server delivered before they were rejected.
        allowance = min(NETWORK_FILE, budget["left"])
        budget["left"] -= allowance
        raw, mime = public.download(item["url"], max_bytes=allowance)
        budget["left"] += allowance - len(raw)
        if ctx.kind == "facebook_direct":
            kind = mime.partition("/")[0]
            if p["kind"] not in ("both", kind):
                return None
        if not mime.lower().startswith(kind + "/"):
            raise ValueError("The response type changed.")
        suffix = ".webm" if mime.split(";")[0] == "video/webm" else ".mp4"
    else:
        raw = item.pop("raw")
        suffix = Path(item["filename"]).suffix.lower()
    if kind not in ("image", "video") or p["kind"] not in ("both", kind):
        raise ValueError("Unexpected media type.")
    if kind == "image":
        suffix = ".jpg"
    elif suffix not in (".mp4", ".webm", ".mov", ".m4v"):
        raise ValueError("Unsupported video type.")
    ctx.check()
    _space(ctx.app, max(len(raw) * 2, MAX_FILE))
    title = " ".join(str(item.get("title") or "").split())[:300] or f"Facebook {kind}"
    # Sanitize images and remux videos through the same private pipeline as uploads.
    obj = store_upload(io.BytesIO(raw), "facebook" + suffix, ctx.owner_id, title=title,
                       model_id=p["model_id"], source_url=source, source_platform="facebook")
    del raw
    key = f"facebook:{ctx.owner_id}:{obj.model_id}:{obj.sha256}"
    obj.legacy_key = key
    factory = ctx.app.extensions["mm_session"]
    try:
        with factory.begin() as db:
            ctx.check(transaction=db)
            if db.scalar(select(Media.id).where(Media.legacy_key == key)):
                return None
            db.add(obj)
            db.flush()
            mid = obj.id
            db.add(Audit(actor_id=ctx.owner_id, action="media.import", target_type="media",
                         target_id=mid, detail=f"Facebook job {ctx.id}, model {obj.model_id}"))
        return mid
    except IntegrityError:
        with factory() as db:
            if not db.scalar(select(Media.id).where(Media.legacy_key == key)):
                raise
        return None


def _warn(summary, message):
    if len(summary["warnings"]) < 10 and message not in summary["warnings"]:
        summary["warnings"].append(message[:220])


def _consume(ctx, candidates, count, summary):
    from .facebook_public import RateLimited
    budget = {"left": NETWORK_TOTAL}
    for index, item in enumerate(candidates):
        if index >= count:
            break
        if ctx.kind != "facebook_archive" and budget["left"] < 1:
            _warn(summary, "Reached the job's download budget. Choose more specific sources for the remaining media.")
            break
        ctx.check(progress=20 + int(75 * index / count), partial=summary)
        try:
            mid = _save(ctx, item, budget)
        except (RateLimited, LowSpace):
            raise
        except (HTTPException, ValueError) as exc:
            summary["failed"] += 1
            if isinstance(exc, NetworkError):
                reason = str(exc)
            elif isinstance(exc, HTTPException):
                reason = exc.description
            else:
                reason = "Unsupported or invalid media."
            _warn(summary, f"Item {index + 1}. {reason}")
            continue
        if mid is None:
            summary["skipped"] += 1
        else:
            summary["created"] += 1
            summary["media_ids"].append(mid)
        ctx.check(progress=20 + int(75 * (index + 1) / count), partial=summary)


def _direct_items(ctx):
    p = ctx.payload
    path = _path(ctx.app, p["staged"])
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 512 * 1024:
        raise ValueError("The submitted links are no longer available. Submit fresh links.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "r", encoding="utf-8") as stream:
        links = stream.read(512 * 1024).split("\n")
    return [{"url": link} for link in links]


def run(ctx):
    from . import facebook_archive, facebook_public as public
    p = ctx.payload
    if p.get("rights_confirmed") is not True:
        raise ValueError("Facebook import permission is missing.")
    summary = dict(platform="facebook", pages=0, created=0, skipped=0, failed=0, media_ids=[], warnings=[])
    ctx.check(progress=2, partial=summary)
    try:
        if ctx.kind == "facebook_archive":
            path = _path(ctx.app, p["staged"])
            if path.is_symlink() or not path.is_file():
                raise ValueError("The staged file is missing. Select the original file again.")
            if path.suffix in {".mht", ".mhtml"}:
                summary["archive_stats"] = {}
            candidates = facebook_archive.iter_media(path, kind=p["kind"], limit=p["limit"],
                                                     checkpoint=ctx.check, warnings=summary["warnings"],
                                                     stats=summary.get("archive_stats"))
            _consume(ctx, candidates, p["limit"], summary)
        else:
            with ctx.app.extensions["mm_session"]() as db:
                _cooldown(db)
            with public.batch():
                if ctx.kind == "facebook_direct":
                    result = {"media": _direct_items(ctx)}
                    if len(result["media"]) > p["limit"]:
                        result["warnings"] = ["Only the first requested number of links were processed."]
                else:
                    result = public.discover(p["url"], kind=p["kind"], limit=p["limit"],
                                             max_pages=p["max_pages"], checkpoint=ctx.check)
                summary["pages"] = result.get("pages", 0)
                summary["warnings"] = result.get("warnings", [])[:10]
                items = result["media"][:p["limit"]]
                _consume(ctx, items, len(items), summary)
    except public.RateLimited as exc:
        wait = exc.retry_after
        with ctx.app.extensions["mm_session"].begin() as db:
            set_setting(db, COOLDOWN, max(now() + wait, int(setting(db, COOLDOWN, "0"))))
        raise ValueError(f"Facebook rate limit reached. Retry in {(wait + 59) // 60} minutes or import a saved file.") from None
    except OSError:
        raise ValueError("Facebook import could not read or save files. Check storage and permissions.") from None
    finally:
        summary["warnings"] = [str(w)[:220] for w in summary["warnings"][:10]]
        ctx.check(partial=summary)
    if not (summary["created"] or summary["skipped"]):
        if summary["failed"]:
            raise ValueError("No files could be saved. Check the job warnings.")
        if ctx.kind == "facebook_archive":
            raise ValueError(facebook_archive.empty_reason(summary.get("archive_stats")))
        raise ValueError("No matching public media found. Try an individual post or import a saved file.")
    return summary


class _ZipBuffer:
    """Non-seekable writer for ZipFile. Drain between each 128 KiB read."""
    def __init__(self):
        self.pending = bytearray()

    def write(self, data):
        self.pending.extend(data)
        return len(data)

    def flush(self):
        pass

    def drain(self):
        chunk = bytes(self.pending)
        self.pending.clear()
        return chunk


def _zip_stream(files):
    out = _ZipBuffer()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as bundle:
        for name, path in files:
            with path.open("rb") as src, bundle.open(name, "w") as dst:
                while block := src.read(128 * 1024):
                    dst.write(block)
                    yield out.drain()
            yield out.drain()
    yield out.drain()


def download_zip(job):
    """Download only normalized files created by this job and still assigned."""
    if job.kind not in ("facebook", *TEMPORARY):
        abort(404)
    if job.status not in ("succeeded", "failed", "cancelled"):
        abort(409, "Wait for this job to finish before downloading.")
    if current_user().role not in {"administrator", "model"}:
        abort(403)
    rate_limit("facebook.export", 60, 3600, str(current_user().id))
    model = _target(json.loads(job.payload)["model_id"])
    ids = json.loads(job.result).get("media_ids", [])[:100]
    if not ids:
        abort(404, "This job did not add any new files.")
    media = database().scalars(select(Media).where(
        Media.id.in_(ids), Media.owner_id == job.owner_id, Media.model_id == model.id,
        Media.source_platform == "facebook", Media.status == "active", Media.rights_confirmed.is_(True)
    ).order_by(Media.id)).all()
    files = []
    for obj in media:
        path = permitted_path(obj)
        if (path.suffix not in {".jpg", ".png", ".mp4", ".webm"} or path.stem != obj.sha256
                or path.stat().st_size != obj.size_bytes or not 0 < obj.size_bytes <= MAX_FILE):
            abort(409, "An imported file has changed. Review the media on the model profile.")
        files.append((f"facebook-{model.id}-{obj.id}{path.suffix}", path))
    if len(files) != len(ids):
        abort(409, "Some items were removed, reassigned or had their permissions changed. Review the model profile.")
    name = f"Facebook-model-{model.id}-job-{job.id}.zip"
    return Response(_zip_stream(files), mimetype="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})
