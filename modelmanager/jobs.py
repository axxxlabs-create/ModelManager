from __future__ import annotations

from contextlib import nullcontext
import hashlib
import io
import json
import mimetypes
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import urlsplit

from flask import current_app
from sqlalchemy import case, delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.exceptions import HTTPException

from .db import set_setting
from .import_inbox import BY_KIND as IMPORT_INBOXES, LowSpace, permitted, require_space
from .models import Audit, Evidence, FaceEnrollment, Job, Media, Model, Setting, User, now

LEASE_SECONDS = 300


class Cancelled(Exception):
    pass


def _heartbeat_in_transaction(db, timestamp):
    changed = db.execute(update(Setting).where(Setting.key == "worker_heartbeat").values(value=str(timestamp)))
    if not changed.rowcount:
        # Migration initializes this row. The fallback also supports older data
        # directories without turning concurrent first heartbeats into a crash.
        try:
            with db.begin_nested():
                db.add(Setting(key="worker_heartbeat", value=str(timestamp)))
                db.flush()
        except IntegrityError:
            db.execute(update(Setting).where(Setting.key == "worker_heartbeat").values(value=str(timestamp)))


def heartbeat(app):
    with app.extensions["mm_session"].begin() as db:
        _heartbeat_in_transaction(db, now())


def claim_job(app):
    factory = app.extensions["mm_session"]
    with factory.begin() as db:
        # Evaluate expiration in the same statement that changes the lease. A
        # stale ORM snapshot must never clear a lease another worker renewed.
        timestamp = now()
        db.execute(update(Job).where(Job.status == "running", Job.lease_until < timestamp).values(
            status=case((Job.cancel_requested.is_(True), "cancelled"), (Job.attempts >= 3, "failed"), else_="queued"),
            error=case((Job.attempts >= 3, "Worker lease expired; review partial results before retrying"), else_=""),
            lease_token=None, lease_until=None, updated_at=timestamp).execution_options(synchronize_session=False))
        db.execute(update(Job).where(Job.status == "queued", Job.cancel_requested.is_(True)).values(status="cancelled"))
    # Compare-and-set is the arbiter even when several processes select the same row.
    for _ in range(3):
        with factory.begin() as db:
            jid = db.scalar(select(Job.id).where(Job.status == "queued", Job.cancel_requested.is_(False)).order_by(Job.id).limit(1))
            if jid is None:
                return None
            token = secrets.token_hex(24)
            result = db.execute(update(Job).where(Job.id == jid, Job.status == "queued", Job.cancel_requested.is_(False)).values(
                status="running", progress=0, lease_token=token, lease_until=now()+LEASE_SECONDS,
                attempts=Job.attempts+1, updated_at=now()))
            if result.rowcount == 1:
                return jid, token
    return None


class Context:
    def __init__(self, app, job_id, token):
        self.app, self.id, self.token = app, job_id, token
        self.tiktok_snapshot = None
        self.cancelled = threading.Event()
        with app.extensions["mm_session"]() as db:
            obj = db.get(Job, job_id)
            self.owner_id, self.kind, self.payload = obj.owner_id, obj.kind, json.loads(obj.payload)

    def check(self, progress=None, partial=None, *, transaction=None):
        if self.cancelled.is_set():
            raise Cancelled("Job cancelled, lease lost, or management permission revoked")
        manager = self.app.extensions["mm_session"].begin() if transaction is None else nullcontext(transaction)
        with manager as db:
            owner_active = exists(select(User.id).where(User.id == self.owner_id, User.status == "active"))
            owner_admin = exists(select(User.id).where(User.id == self.owner_id, User.status == "active", User.role == "administrator"))
            conditions = [Job.id == self.id, Job.status == "running", Job.lease_token == self.token,
                          Job.cancel_requested.is_(False), owner_active]
            if self.kind in ("connector", "shared_page") or self.payload.get("shared_page_id") or (self.kind == "import" and self.payload.get("mode") == "crawl"):
                conditions.append(owner_admin)
            if self.payload.get("reddit_bulk") is True:
                conditions.append(exists(select(User.id).where(User.id == self.owner_id, User.status == "active", User.role.in_(("administrator", "model")))))
            model_id = self.payload.get("model_id")
            if model_id and (self.kind in ("source_archive", "duckduckgo_images") or (
                    self.kind == "import" and (self.payload.get("mode") == "public_media" or
                    self.payload.get("unlimited") is True))):
                conditions.extend((permitted(self), exists(select(Model.id).where(
                    Model.id == model_id, Model.owner_id == self.payload["model_owner"]))))
                if self.kind == "duckduckgo_images":
                    conditions.append(exists(select(Model.id).where(
                        Model.id == model_id, Model.name == self.payload["model_name"])))
            elif self.kind in ("facebook", "facebook_archive", "facebook_direct", "tiktok_album"):
                conditions.append(permitted(self))
                if self.kind == "tiktok_album" and self.payload.get("mode") in ("saved", "live"):
                    conditions.append(owner_admin)
            elif model_id and self.kind == "shared_page":
                conditions.append(exists(select(Model.id).where(
                    Model.id == model_id, Model.status != "archived", Model.consent_status != "revoked")))
            elif model_id:
                conditions.append(exists(select(Model.id).where(Model.id == model_id, Model.status != "archived",
                                                                or_(Model.owner_id == self.owner_id, owner_admin))))
            timestamp = now()
            values = {"lease_until": timestamp+LEASE_SECONDS, "updated_at": timestamp}
            if progress is not None:
                values["progress"] = progress
            if partial is not None:
                values["result"] = json.dumps(partial)
            renewed = db.execute(update(Job).where(*conditions).values(**values).execution_options(synchronize_session=False))
            if renewed.rowcount != 1:
                self.cancelled.set()
                raise Cancelled("Job cancelled, lease lost, or management permission revoked")
            _heartbeat_in_transaction(db, timestamp)

    def media(self, media_id):
        with self.app.extensions["mm_session"]() as db:
            obj = db.get(Media, media_id)
            user = db.get(User, self.owner_id)
            model = db.get(Model, obj.model_id) if obj and obj.model_id else None
            if not obj or obj.status != "active" or not user or user.status != "active" or not (
                user.role == "administrator" or obj.owner_id == user.id or (model and model.owner_id == user.id)
            ):
                raise Cancelled("Media management permission was revoked")
            db.expunge(obj)
            return obj


def safe_source(value):
    from .connectors import _valid_ref
    source = _valid_ref(value)
    return source if source and len(source) <= 2048 else ""


def _item_hints(item, source):
    """Persist only explicitly scoped suggestions, never the crawl summary."""
    from .connectors import ACCOUNT_HINT_METHODS, MAX_MEDIA_HINTS
    hints = []
    for hint in item.get("name_hints", [])[:MAX_MEDIA_HINTS]:
        name, method = hint.get("name"), hint.get("method")
        origin = safe_source(hint.get("source_url"))
        if not origin or not isinstance(name, str) or not 2 <= len(name) <= 120:
            continue
        if not isinstance(method, str) or not 1 <= len(method) <= 100:
            continue
        if origin != source and method not in ACCOUNT_HINT_METHODS:
            continue
        hints.append({"name": name, "method": method, "source_url": origin, "status": "unverified", "scope": "item"})
    return hints


def import_result(ctx, result, *, crawl=None):
    from .connectors import download_media
    from .media import store_upload
    from .review import SUBJECT_METHODS, pending_names
    factory = ctx.app.extensions["mm_session"]
    payload = ctx.payload
    model_id = payload.get("model_id")
    public = payload.get("mode") == "public_media"
    items = result.get("media") or []
    if crawl is None:
        items = list(items)[:200]
    if public:
        from .public_import import download_media
        items = [m for m in items if m.get("kind") in ("image", "video")
                 and payload["kind"] in ("all", m["kind"])][:payload["limit"]]
        if not items:
            raise ValueError("No matching public media found. Try a direct file URL or import an archive.")
    elif not items and crawl is None:
        links = result.get("links") or [payload.get("url")]
        for link in links[:30]:
            value = link.get("url") if isinstance(link, dict) else link
            if safe_source(value):
                items.append({"url": value, "source_url": value, "kind": "link", "title": result.get("title") or value})
    summary = crawl.summary if crawl is not None else {
        "created": 0, "skipped": 0, "failed": 0, "media_ids": [],
        "warnings": list(result.get("warnings", []))[:10], "platform": result.get("platform", "web")}
    # Older connectors have only a page summary. Retain it as pending
    # evidence for an explicitly chosen profile, never on individual media.
    legacy_hints = [] if any("name_hints" in item for item in items) else result.get("name_hints", [])[:30]
    names_remaining = 30 if crawl is None else crawl.names_remaining
    for i, item in enumerate(items):
        reference = item.get("url", "")
        if crawl is None:
            ctx.check(progress=10+int(i/max(len(items), 1)*80), partial=summary)
        else:
            if i % 32 == 0:
                ctx.check(partial=summary)
                crawl.queue.check_space()
            if not crawl.queue.mark(reference):
                summary["skipped"] += 1
                continue
        old_key = "import:" + str(ctx.owner_id) + ":" + hashlib.sha256(reference.encode()).hexdigest()
        key = old_key
        if ctx.tiktok_snapshot and item.get("tiktok_id"):
            # Share links change when a handle changes. Signed cover URLs expire.
            key = f"tiktok:{ctx.owner_id}:{item['kind']}:{item['tiktok_id']}"
        if not public:
            # Never count an earlier bookmark as an actual downloaded file.
            lookup = select(Media.id).where(Media.legacy_key.in_({old_key, key}))
            if payload.get("download") and item.get("kind") in ("image", "video") and not ctx.tiktok_snapshot:
                key = f"download:{ctx.owner_id}:{model_id or 0}:" + hashlib.sha256(reference.encode()).hexdigest()
                lookup = select(Media.id).where(Media.legacy_key.in_({old_key, key}),
                                                Media.kind != "link", Media.model_id == model_id)
            elif crawl is not None:
                key = f"crawl:{ctx.owner_id}:{model_id or 0}:" + hashlib.sha256(reference.encode()).hexdigest()
                lookup = select(Media.id).where(Media.legacy_key.in_({old_key, key}), Media.model_id == model_id)
            with factory() as db:
                if db.scalar(lookup):
                    if crawl is not None:
                        crawl.already_saved = True
                    summary["skipped"] += 1
                    continue
        title = str(item.get("title") or result.get("title") or "Unassigned source")[:300]
        source = safe_source(item.get("source_url")) or safe_source(payload.get("url")) or safe_source(reference)
        hints = _item_hints(item, source)
        kind = item.get("kind", "link")
        try:
            if payload.get("download") and kind in ("image", "video"):
                if public or crawl is not None:
                    require_space(ctx.app, 64 * 1024**2)
                if crawl is not None:
                    ctx.check(partial=summary)
                    raw, content_type = crawl.download(reference)
                else:
                    raw, content_type = download_media(reference, max_bytes=20*1024*1024)
                if (public or crawl is not None) and not content_type.startswith(kind + "/"):
                    raise ValueError("The returned file did not match the requested media type.")
                if ctx.tiktok_snapshot and not content_type.startswith("image/"):
                    raise ValueError("TikTok did not return a cover image")
                extension = Path(urlsplit(reference).path).suffix.lower()
                if public or crawl is not None:
                    extension = ".img" if kind == "image" else ""
                if kind == "video" and extension not in {".mp4", ".webm", ".mov", ".m4v"}:
                    extension = ".webm" if content_type == "video/webm" else ".mp4"
                obj = store_upload(io.BytesIO(raw), "download" + extension, ctx.owner_id,
                                   title=title, model_id=model_id, source_url=source, source_platform=result.get("platform", "web"))
                del raw
                if public:
                    # Signed CDN URLs change. Deduplicate normalized content
                    # within one destination, independently of link metadata.
                    key = f"public:{ctx.owner_id}:{payload['platform']}:{model_id or 0}:{obj.sha256}"
            else:
                # No remote hotlink or secret-bearing provider reference is exposed.
                obj = Media(owner_id=ctx.owner_id, model_id=model_id, title=title, kind="link",
                            description=str(item.get("description", result.get("description", "")))[:5000], source_url=source,
                            source_platform=result.get("platform", "web"), visibility="private", rights_confirmed=True,
                            review_state="assigned" if model_id else "unreviewed")
            # ASCII-escaped JSON keeps the byte count exact for MariaDB TEXT.
            serialized = json.dumps(hints, ensure_ascii=True)
            if len(serialized) > 65535:
                raise ValueError("Name hints exceed the storage limit")
            obj.legacy_key, obj.name_hints_json = key, serialized
            if crawl is None:
                ctx.check()
            with factory.begin() as db:
                if public:
                    ctx.check(transaction=db)
                    if db.scalar(select(Media.id).where(Media.legacy_key == key)):
                        summary["skipped"] += 1
                        continue
                db.add(obj)
                db.flush()
                if ctx.tiktok_snapshot:
                    from .tiktok_store import guard_import
                    guard_import(ctx, db)
                mid = obj.id
                db.add(Audit(actor_id=ctx.owner_id, action="media.import", target_type="media", target_id=mid))
                # Same subject-only eligibility as the review inbox. Keep names
                # and media atomic if a job is interrupted, cancelled or retried.
                added = 0
                if model_id and hints and names_remaining:
                    evidence_json = serialized if len(hints) <= names_remaining else json.dumps(hints[:names_remaining])
                    added = pending_names(db, model_id, [(mid, evidence_json)], ctx.owner_id)
                if crawl is not None:
                    # Recheck the lease and destination in the media transaction.
                    # Store an exact total with a small preview, even after cancellation.
                    saved = dict(summary, created=summary["created"] + 1,
                                 media_ids=(summary["media_ids"] + [mid])[:50],
                                 media_ids_truncated=summary["created"] >= 50)
                    ctx.check(partial=saved, transaction=db)
            names_remaining -= added
            if crawl is not None:
                summary.update(saved)
            else:
                summary["created"] += 1
                summary["media_ids"].append(mid)
        except Cancelled:
            raise
        except IntegrityError:
            with factory() as db:
                duplicate = db.scalar(select(Media.id).where(Media.legacy_key == key))
            if not duplicate:
                raise
            if crawl is not None:
                crawl.already_saved = True
            summary["skipped"] += 1
        except (ValueError, HTTPException, OSError) as exc:
            if (public or crawl is not None) and isinstance(exc, LowSpace):
                raise
            if crawl is not None and isinstance(exc, OSError):
                raise
            summary["failed"] += 1
            if len(summary["warnings"]) < 10:
                if public:
                    reason = exc.description if isinstance(exc, HTTPException) else (
                        "Storage unavailable" if isinstance(exc, OSError) else str(exc)[:160])
                    summary["warnings"].append(f"File {i+1} failed. {reason}")
                elif ctx.tiktok_snapshot:
                    summary["warnings"].append("A TikTok item could not be imported. Check cover availability and permissions.")
                else:
                    summary["warnings"].append("An item could not be imported: " + (exc.description if isinstance(exc, HTTPException) else str(exc))[:180])
    if crawl is not None:
        crawl.names_remaining = names_remaining
    if model_id and not ctx.tiktok_snapshot and (not public or summary["created"]):
        ctx.check()
        with factory.begin() as db:
            if public or crawl is not None:
                ctx.check(transaction=db)
            for hint in legacy_hints:
                if hint.get("method") not in SUBJECT_METHODS:
                    continue
                value = str(hint.get("name", ""))[:120]
                source = safe_source(hint.get("source_url"))
                if source and value and not db.scalar(select(Evidence.id).where(Evidence.model_id == model_id, Evidence.field == "name", Evidence.value == value, Evidence.source_url == source)):
                    db.add(Evidence(model_id=model_id, actor_id=ctx.owner_id, field="name", value=value,
                                    source_url=source, note="Unverified import suggestion; method=" + str(hint.get("method", "metadata"))[:100]))
            evidence_limit = 30 if crawl is None else crawl.evidence_remaining
            for hint in list(result.get("evidence_hints", []))[:evidence_limit]:
                field, value = str(hint.get("field", ""))[:80], str(hint.get("value", ""))[:2000]
                source = safe_source(hint.get("source_url"))
                if source and field and field != "name" and value and not db.scalar(select(Evidence.id).where(Evidence.model_id == model_id, Evidence.field == field, Evidence.value == value, Evidence.source_url == source)):
                    subject = str(hint.get("subject_name") or "")[:120]
                    db.add(Evidence(model_id=model_id, actor_id=ctx.owner_id, field=field, value=value, source_url=source,
                                    note="Imported source assertion for " + (subject or "an unspecified subject") + ". Review required."))
                    if crawl is not None:
                        crawl.evidence_remaining -= 1
    if crawl is not None:
        return summary
    ctx.check(progress=95, partial=summary)
    if summary["failed"] and not summary["created"] and not summary["skipped"]:
        raise ValueError("No files were saved. Review the warnings or try a media ZIP.")
    return summary


def run_import(ctx):
    from .connectors import collect, discover_url, platform_for_url
    p = ctx.payload
    if ctx.kind == "import" and p.get("mode") == "crawl" and p.get("unlimited") is True:
        from .website_crawl import run
        return run(ctx)
    if ctx.kind == "connector":
        from .connectors import require_provider_apis
        require_provider_apis()
    if ctx.kind == "import" and p.get("mode") == "public_media":
        from .public_import import batch, load_public
        if p.get("rights_confirmed") is not True or p.get("download") is not True:
            raise ValueError("Confirm permission before importing public media.")
        ctx.check(progress=2, partial={"platform": p["platform"], "created": 0, "skipped": 0,
                                       "failed": 0, "media_ids": [], "warnings": []})
        reddit = p.get("reddit_bulk") is True
        with batch(strict=True) if reddit else batch() as session:
            if reddit:
                from .reddit_bulk import load
                result = load(ctx, session)
            else:
                result = load_public(p["platform"], p["url"], p["limit"], kind=p["kind"])
            ctx.check(progress=10)
            return import_result(ctx, result)
    if ctx.kind == "connector" and p["platform"] == "tiktok":
        from .tiktok_store import check_binding, guard_import, prepare_snapshot
        with ctx.app.extensions["mm_session"]() as db:
            config = check_binding(db, p)
        started_ns = time.time_ns()
        result = collect("tiktok", p.get("account", ""), p.get("limit", 20), tiktok_config=config)
        ctx.check(progress=10)
        with ctx.app.extensions["mm_session"]() as db:
            guard_import(ctx, db)
        ctx.tiktok_snapshot = prepare_snapshot(result.get("tiktok"), config["scopes"], started_ns)
        if p.get("metadata_only"):
            summary = dict(platform="tiktok", created=0, skipped=0, failed=0, media_ids=[], warnings=[])
        else:
            if not p.get("download"):
                result["media"] = [item for item in result["media"] if item["kind"] == "link"]
            summary = import_result(ctx, result)
        summary.update(videos=len(ctx.tiktok_snapshot["videos"]), has_more=ctx.tiktok_snapshot["has_more"])
        return summary
    elif ctx.kind == "connector":
        result = collect(p["platform"], p.get("account", ""), p.get("limit", 20))
    elif p.get("mode") == "bookmark":
        result = {"title": p["url"], "platform": p.get("platform") or platform_for_url(p["url"]), "media": [], "links": [p["url"]], "name_hints": []}
    else:
        result = discover_url(p["url"], mode=p.get("mode", "metadata"), max_pages=p.get("max_pages", 10))
    ctx.check(progress=10)
    return import_result(ctx, result)


def run_enhance(ctx):
    from PIL import Image, ImageFilter
    from .media import display_image, MAX_PIXELS, store_upload
    obj = ctx.media(ctx.payload["media_id"])
    key = f"enhance:{ctx.id}"
    with ctx.app.extensions["mm_session"]() as db:
        existing = db.scalar(select(Media.id).where(Media.legacy_key == key))
    if existing:
        return {"media_id": existing, "engine": "Pillow Lanczos", "reused": True}
    source = display_image(obj)
    scale = int(ctx.payload["scale"])
    with Image.open(source) as image:
        if image.width * image.height * scale * scale > MAX_PIXELS:
            raise ValueError("Enhanced output exceeds 32 million pixels; use a smaller image or 2×")
        ctx.check(progress=20)
        output = image.resize((image.width*scale, image.height*scale), Image.Resampling.LANCZOS).filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=3))
        stream = io.BytesIO()
        output.save(stream, format="JPEG", quality=94)
        stream.seek(0)
        enhanced = store_upload(stream, "enhanced.jpg", obj.owner_id, title=f"{obj.title[:270]} · {scale}×", model_id=obj.model_id,
                                source_url=obj.source_url, source_platform="enhanced")
        enhanced.legacy_key = key
    ctx.check(progress=90)
    latest = ctx.media(obj.id)
    if not latest.rights_confirmed:
        raise Cancelled("Source media rights were withdrawn")
    enhanced.owner_id, enhanced.model_id = latest.owner_id, latest.model_id
    enhanced.rights_confirmed = latest.rights_confirmed
    with ctx.app.extensions["mm_session"].begin() as db:
        db.add(enhanced)
        db.flush()
        mid = enhanced.id
    return {"media_id": mid, "scale": scale, "engine": "Pillow Lanczos + restrained sharpening", "ai": False}


def run_face_check(ctx):
    from .faces import cosine, face_vector, require_enrollment_consent
    factory = ctx.app.extensions["mm_session"]
    model_id = ctx.payload["model_id"]
    with factory() as db:
        model = db.get(Model, model_id)
        reference_ids = list(db.scalars(select(FaceEnrollment.media_id).where(FaceEnrollment.model_id == model_id)))
        db.expunge(model)
    if not reference_ids:
        raise ValueError("No consented enrollment images remain")
    if set(reference_ids).intersection(ctx.payload["media_ids"]):
        raise Cancelled("A comparison image is now an enrolled reference")
    refs = []
    for mid in reference_ids:
        reference = ctx.media(mid)
        require_enrollment_consent(model, reference)
        refs.append(face_vector(reference))
    checked = 0
    ids = ctx.payload["media_ids"]
    for i, mid in enumerate(ids):
        ctx.check(progress=int(i/max(1, len(ids))*90))
        media = ctx.media(mid)
        # Consent is re-read before every comparison and before every write.
        with factory() as db:
            model = db.get(Model, model_id)
            db.expunge(model)
        require_enrollment_consent(model, media)
        try:
            vector = face_vector(media)
            score = max(cosine(vector, ref) for ref in refs)
            state = "similar_reference" if score >= 0.363 else "needs_review"
        except HTTPException as exc:
            if exc.code != 422:
                raise
            score, state = None, "needs_review"
        with factory.begin() as db:
            ctx.check(transaction=db)
            latest_model = db.get(Model, model_id, with_for_update=True)
            current = db.get(Media, mid, with_for_update=True)
            require_enrollment_consent(latest_model, current)
            still_enrolled = set(db.scalars(select(FaceEnrollment.media_id).where(
                FaceEnrollment.model_id == model_id).with_for_update()))
            if set(reference_ids) != still_enrolled:
                raise Cancelled("Reference enrollment changed")
            for reference_id in reference_ids:
                require_enrollment_consent(latest_model, db.get(Media, reference_id))
            # The final write must still satisfy consent checks if another
            # session changes the enrollment after the reads above.
            consent = exists(select(Model.id).where(
                Model.id == model_id, Model.biometric_consent.is_(True), Model.adult_confirmed.is_(True),
                Model.consent_status == "granted", Model.consent_note != "",
                Model.status.in_(["draft", "published"])))
            enrolled = [exists(select(FaceEnrollment.id).where(
                FaceEnrollment.model_id == model_id, FaceEnrollment.media_id == ref_id))
                for ref_id in set(reference_ids)]
            updated = db.execute(update(Media).where(
                Media.id == mid, Media.model_id == model_id, Media.status == "active",
                Media.biometric_consent.is_(True), Media.rights_confirmed.is_(True),
                consent, *enrolled, select(func.count()).select_from(FaceEnrollment).where(
                    FaceEnrollment.model_id == model_id).scalar_subquery() == len(reference_ids)
            ).values(face_score=score, review_state=state).execution_options(synchronize_session=False))
            if updated.rowcount != 1:
                raise Cancelled("Consent or enrollment changed during comparison")
        checked += 1
    return {"checked": checked}


def run_once(app):
    heartbeat(app)
    claimed = claim_job(app)
    if not claimed:
        return False
    jid, token = claimed
    ctx = Context(app, jid, token)
    renewal_stop = threading.Event()

    def renew_lease():
        # Renewal is independent of a slow HTTP request or image operation.
        # Every database operation is short; no transaction spans that work.
        interval = min(20.0, max(0.1, LEASE_SECONDS / 3))
        while not renewal_stop.wait(interval):
            try:
                ctx.check()
            except Cancelled:
                return
            except SQLAlchemyError as exc:
                app.logger.warning("Job %s lease renewal failed (%s)", jid, type(exc).__name__)

    renewer = threading.Thread(target=renew_lease, daemon=True, name=f"mm-lease-{jid}")
    renewer.start()
    try:
        with app.app_context():
            ctx.check()
            if ctx.kind == "shared_page":
                from .shared_pages import capture
                capture(ctx)
                return True
            if ctx.kind in ("import", "connector"):
                result = run_import(ctx)
            elif ctx.kind in ("facebook", "facebook_archive", "facebook_direct"):
                from .facebook_jobs import run as run_facebook
                result = run_facebook(ctx)
            elif ctx.kind == "tiktok_album":
                from .tiktok_albums import run
                run(ctx)  # Album, media and job success have one commit.
                IMPORT_INBOXES[ctx.kind].discard(app, ctx.payload)
                return True
            elif ctx.kind == "source_archive":
                from .source_archive import run as run_archive
                result = run_archive(ctx)
            elif ctx.kind == "duckduckgo_images":
                from .duckduckgo_jobs import run as run_duckduckgo
                result = run_duckduckgo(ctx)
            elif ctx.kind == "enhance":
                result = run_enhance(ctx)
            elif ctx.kind == "face_check":
                result = run_face_check(ctx)
            else:
                raise ValueError("Unknown job type")
            ctx.check()
            if ctx.tiktok_snapshot is not None:
                from .tiktok_store import finish_snapshot
                finish_snapshot(ctx, result)
                return True
        status, error = "succeeded", ""
    except Cancelled as exc:
        status, error, result = "cancelled", str(exc), None
    except (ValueError, HTTPException, OSError) as exc:
        status, result = "failed", None
        error = (exc.description if isinstance(exc, HTTPException) else str(exc))[:500]
    except Exception as exc:
        app.logger.error("Job %s failed (%s)", jid, type(exc).__name__)
        status, error, result = "failed", "Worker error: " + type(exc).__name__, None
    finally:
        renewal_stop.set()
        renewer.join(timeout=5)
    with app.extensions["mm_session"].begin() as db:
        cancelled = Job.cancel_requested.is_(True)
        values = {"status": case((cancelled, "cancelled"), else_=status),
                  "error": case((cancelled, "Job cancelled"), else_=error),
                  "lease_token": None, "lease_until": None, "updated_at": now()}
        if status == "succeeded":
            values["progress"] = case((cancelled, Job.progress), else_=100)
        if result is not None:
            values["result"] = case((cancelled, Job.result), else_=json.dumps(result))
        # A cancelled/reclaimed job cannot be completed by a stale worker. A
        # cancellation racing the final check wins at this atomic update.
        finished = db.execute(update(Job).where(Job.id == jid, Job.status == "running", Job.lease_token == token)
                              .values(**values).execution_options(synchronize_session=False))
    if finished.rowcount == 1 and ctx.kind in IMPORT_INBOXES:
        IMPORT_INBOXES[ctx.kind].discard(app, ctx.payload)
    return True


def worker_loop(app, stop_event=None):
    stop_event = stop_event or threading.Event()
    cleanup_at = 0
    while not stop_event.is_set():
        if time.monotonic() >= cleanup_at:
            for inbox in set(IMPORT_INBOXES.values()):
                inbox.clean(app)
            cleanup_at = time.monotonic() + 1800
        if not run_once(app):
            stop_event.wait(2)
