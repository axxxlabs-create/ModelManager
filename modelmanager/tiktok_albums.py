"""Import a TikTok profile into one model's private album. The catalog commit is atomic."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import re
import tempfile

from flask import abort, jsonify, request
from sqlalchemy import func, select, update
from werkzeug.exceptions import HTTPException

from . import connectors, tiktok_archive, tiktok_profile, tiktok_store
from .api import body, boolean, choice, enqueue, get_object, integer, job_json, text
from .auth import current_user, rate_limit
from .db import database
from .import_inbox import LowSpace, require_space, tiktok as inbox
from .jobs import Cancelled
from .media import MAX_FILE, managed_dir, store_upload
from .models import (Album, AlbumItem, Audit, Job, Media, Model, Setting, TikTokAccount,
                     TikTokVideo, User, now)

KIND = "tiktok_album"
ACCOUNT_MODES = {"saved", "live"}
MAX_ITEMS = 500


def _matching_album(db, uid, mid, title, lock=False):
    stmt = select(Album).where(Album.owner_id == uid, Album.model_id == mid,
                               Album.visibility == "private", Album.title == title).limit(2)
    albums = db.scalars(stmt.with_for_update() if lock else stmt).all()
    if len(albums) > 1 or (albums and albums[0].title != title):
        raise ValueError("Several albums have similar names. Select an existing album or use another title.")
    return albums[0] if albums else None


def _album_version(db, album_id):
    # SQLite can recycle the largest deleted ID even in the same second.
    return db.scalar(select(func.max(Audit.id)).where(
        Audit.target_type == "album", Audit.target_id == album_id,
        Audit.action.in_(("album.create", "album.delete")))) or 0


def _destination(db, user, data, options):
    model = get_object(Model, integer(data.get("model_id")), edit=True)
    if (model.status == "archived" or model.consent_status == "revoked"
            or db.get(User, model.owner_id).status != "active"):
        abort(409, "Choose an active model whose consent has not been revoked.")
    options.update(model_id=model.id, model_owner=model.owner_id)
    if data.get("album_id") not in (None, ""):
        if data.get("album_title") not in (None, ""):
            abort(400, "Select one existing album or supply a title for a new one.")
        album = get_object(Album, integer(data["album_id"]), edit=True)
        if album.model_id != model.id or album.visibility != "private":
            abort(409, "Choose a private album on the selected model.")
    else:
        title = text(data.get("album_title", ""), 180, True)
        if re.search(r"[\ud800-\udfff]", title):
            abort(400, "Invalid album title.")
        album = _matching_album(db, user.id, model.id, title)
        if album is None:
            options["album_title"] = title
    if album is not None:
        options.update(album_id=album.id, album_owner=album.owner_id,
                       album_version=_album_version(db, album.id))


def _saved_selection(db, data, options):
    aid = integer(data.get("account_id"))
    account = db.get(TikTokAccount, aid)
    if not account:
        abort(404, "Saved TikTok profile not found.")
    videos = list(db.scalars(select(TikTokVideo.video_id).where(TikTokVideo.account_id == aid)
                             .order_by(TikTokVideo.create_time.desc(), TikTokVideo.video_id.desc()).limit(100)))
    if not videos:
        abort(409, "This saved profile has no posts. Sync TikTok data first.")
    if "video_ids" in data:
        selected = data["video_ids"]
        if (not isinstance(selected, list) or not 1 <= len(selected) <= 100 or
                any(not isinstance(v, str) or v not in videos for v in selected)):
            abort(400, "Choose 1–100 saved posts from this profile using their text IDs.")
        chosen = set(selected)
        videos = [v for v in videos if v in chosen]
    options.update(account_id=aid, fetched_ns=account.fetched_ns, video_ids=videos[:options["limit"]],
                   has_more=len(videos) > options["limit"] or account.has_more,
                   generation=db.get(Setting, tiktok_store.GENERATION).value)


def queue():
    user = current_user()
    if user.role not in {"administrator", "model"}:
        abort(403, "Use an administrator or model account.")
    multipart = request.mimetype == "multipart/form-data"
    data = request.form if multipart else body()
    mode = choice(data.get("mode"), {"live", "saved", "archive", "links", "profile"})
    if (mode == "archive") != multipart:
        abort(400, "ZIP imports require a file upload. Other sources use JSON.")
    if mode in ACCOUNT_MODES and user.role != "administrator":
        abort(403, "Only administrators may import connected or saved TikTok accounts.")
    if not (data.get("rights_confirmed") == "1" if multipart else data.get("rights_confirmed") is True):
        abort(400, "Confirm permission to import these posts.")
    db = database()
    options = dict(mode=mode, rights_confirmed=True, limit=integer(data.get("limit", 100), 1, 100),
                   download=False if multipart else boolean(data.get("download", False)))
    _destination(db, user, data, options)
    if mode == "live" and not connectors.provider_apis_enabled():
        abort(409, "Account sync is off. Choose a public profile, post links or a media ZIP.")
    if mode in {"archive", "profile"}:
        options["handle"] = tiktok_archive.normalize_handle(data.get("profile"))
    elif mode == "links":
        posts = tiktok_profile.parse_links(data.get("links"))
        options["links"] = [p["share_url"] for p in posts[:options["limit"]]]
        options["has_more"] = len(posts) > options["limit"]
        options["duplicates"] = len(data["links"]) - len(posts)
    elif mode == "live":
        tiktok_store.bind_job(db, options)
    elif mode == "saved":
        if options["download"]:
            abort(400, "Saved posts contain links. Use the connected account for fresh covers.")
        _saved_selection(db, data, options)
    rate_limit("tiktok.album", 30, 3600, str(user.id))
    pending = db.scalar(select(func.count()).select_from(Job).where(
        Job.kind == KIND, Job.owner_id == user.id, Job.status.in_(("queued", "running"))))
    if pending >= 4:
        abort(429, "Let a TikTok album job finish or cancel it before queuing more.")
    if mode == "archive":
        files = request.files.getlist("file")
        if len(files) != 1 or Path(files[0].filename or "").suffix.lower() != ".zip":
            abort(400, "Choose one ZIP containing media for this profile.")
        job = inbox.enqueue(KIND, options, ".zip", files[0].stream)
    else:
        job = enqueue(KIND, options)
        db.commit()
    return jsonify(job=job_json(job)), 202


def _guard_saved(db, p, lock=False):
    epoch = db.get(Setting, tiktok_store.GENERATION, with_for_update=lock)
    account = db.get(TikTokAccount, p["account_id"], with_for_update=lock)
    if not account or epoch.value != p["generation"] or account.fetched_ns != p["fetched_ns"]:
        raise Cancelled("Saved TikTok data changed. Review the posts and queue a fresh import.")


def _posts(ctx, summary, rules):
    p = ctx.payload
    if p["mode"] == "links":
        return tiktok_profile.parse_links(p["links"]), {}
    if p["mode"] == "profile":
        return tiktok_profile.discover(p["handle"], limit=p["limit"], rules=rules), {}
    if p["mode"] == "saved":
        with ctx.app.extensions["mm_session"]() as db:
            _guard_saved(db, p)
            videos = db.scalars(select(TikTokVideo).where(TikTokVideo.account_id == p["account_id"],
                                  TikTokVideo.video_id.in_(p["video_ids"])))
            by_id = {v.video_id: tiktok_store.video_json(v) for v in videos}
            if set(by_id) != set(p["video_ids"]):
                raise Cancelled("The saved TikTok posts changed. Select the posts again.")
            return [by_id[vid] for vid in p["video_ids"]], {}
    with ctx.app.extensions["mm_session"]() as db:
        config = tiktok_store.check_binding(db, p)
    result = connectors.collect("tiktok", "me", p["limit"], tiktok_config=config)
    snapshot = tiktok_store.prepare_snapshot(result.get("tiktok"), config["scopes"], 0)
    summary["has_more"] = snapshot["has_more"]
    covers = {item["tiktok_id"]: item["url"] for item in result.get("media", [])
              if item["kind"] == "image" and item.get("tiktok_id")}
    return list(result["tiktok"]["videos"]), covers


def _warn(summary, message):
    if len(summary["warnings"]) < 10 and message not in summary["warnings"]:
        summary["warnings"].append(message)


def _file(ctx, raw, filename, title, source, key):
    require_space(ctx.app, max(MAX_FILE, 2 * len(raw)))
    obj = store_upload(io.BytesIO(raw), filename, ctx.owner_id, title=title,
                       model_id=ctx.payload["model_id"], source_url=source, source_platform="tiktok",
                       staging=ctx.tiktok_staging)
    obj.legacy_key = f"tiktok:{ctx.owner_id}:{key}"
    return obj


def _local_items(ctx, summary):
    p = ctx.payload
    items = tiktok_archive.iter_media(inbox.path(ctx.app, p["staged"]), handle=p["handle"],
                                     limit=p["limit"], checkpoint=ctx.check, warnings=summary["warnings"])
    for i, item in enumerate(items):
        summary["posts"] = item["posts"]
        ctx.check(progress=5 + int(85 * i / item["total"]), partial=summary)
        slot = 1 if item["kind"] == "video" else item["slide"]
        try:
            yield _file(ctx, item.pop("raw"), item["filename"], item["title"], item["source"],
                        f"post:{item['tiktok_id']}:{item['kind']}:{slot}")
        except LowSpace:
            raise
        except (HTTPException, ValueError) as exc:
            summary["failed"] += 1
            reason = exc.description if isinstance(exc, HTTPException) else "Invalid media."
            _warn(summary, f"Item {i + 1}. {reason}")


def _online_items(ctx, summary):
    from .tiktok_files import PublicFiles
    p = ctx.payload
    files = PublicFiles(ctx.check)
    posts, covers = _posts(ctx, summary, files.page_rules)
    summary["posts"] = len(posts)
    for i, post in enumerate(posts):
        ctx.check(progress=5 + int(85 * i / len(posts)), partial=summary)
        vid = post["id"]
        source = connectors._tiktok_link(post.get("share_url") or "", "share_url", vid)
        if not source:
            summary["failed"] += 1
            _warn(summary, "Some posts lacked a usable TikTok share link.")
            continue
        name = source.split("/")[3]
        description = post.get("video_description") or ""
        title = (post.get("title") or description or f"TikTok {name} · {vid}")[:300]
        yield Media(owner_id=ctx.owner_id, model_id=p["model_id"], title=title, kind="link",
                    description=description[:5000], source_url=source, source_platform="tiktok",
                    legacy_key=f"tiktok:{ctx.owner_id}:link:{vid}", visibility="private",
                    rights_confirmed=True, review_state="assigned")
        if not p["download"]:
            continue
        try:
            if p["mode"] == "live":
                refs = [("cover", 1, covers.get(vid))]
            else:
                refs = files.post(source)
            if not refs:
                raise ValueError
        except (ValueError, AssertionError, RecursionError):
            _warn(summary, files.notice or "Some public files were unavailable. Their post links were kept.")
            summary["failed"] += 1
            continue
        for kind, slot, url in refs:
            try:
                raw, filename = files.fetch(url, kind)
                key = f"image:{vid}" if kind == "cover" else f"post:{vid}:{kind}:{slot}"
                subtitle = "Cover" if kind == "cover" else f"Photo {slot}" if kind == "image" else "Video"
                obj = _file(ctx, raw, filename, f"{subtitle} · {title}", source, key)
                obj.description = description[:5000]
                yield obj
            except LowSpace:
                raise
            except (ValueError, HTTPException):
                summary["failed"] += 1
                _warn(summary, files.notice or "Some files could not be saved. Their post links were kept.")
            finally:
                raw = None  # Never hold the previous response during the next download.


def _locked_album(ctx, db):
    p = ctx.payload
    model = db.get(Model, p["model_id"], with_for_update=True)
    if (not model or model.owner_id != p["model_owner"] or model.status == "archived"
            or model.consent_status == "revoked"):
        raise Cancelled("The model changed. Review the destination and try again.")
    if "album_id" in p:
        album = db.get(Album, p["album_id"], with_for_update=True)
        if (not album or album.model_id != model.id or album.visibility != "private"
                or album.owner_id != p["album_owner"] or _album_version(db, album.id) != p["album_version"]):
            raise Cancelled("The album changed. Choose a private album on this model again.")
    else:
        album = _matching_album(db, ctx.owner_id, model.id, p["album_title"], lock=True)
    return album


def _prior_items(db, candidates, uid):
    # Support links created by the older URL bookmark or TikTok data workflows.
    keys = {}
    for obj in candidates:
        keys[obj.legacy_key] = obj.legacy_key
        if obj.kind == "link":
            digest = hashlib.sha256(obj.source_url.encode()).hexdigest()
            keys[f"import:{uid}:{digest}"] = obj.legacy_key
    prior = {}
    rows = db.scalars(select(Media).where(Media.legacy_key.in_(list(keys))).with_for_update())
    for row in rows:
        target = keys[row.legacy_key]
        if target not in prior or row.legacy_key == target:
            prior[target] = row
    return prior


def _commit(ctx, candidates, summary):
    p = ctx.payload
    with ctx.app.extensions["mm_session"].begin() as db:
        # Lock the lease first. SQLite's write lock and MariaDB's row locks cover
        # destination checks, album capacity, inserts and success as one unit.
        ctx.check(transaction=db)
        if p["mode"] == "saved":
            _guard_saved(db, p, lock=True)
        elif p["mode"] == "live":
            tiktok_store.guard_import(ctx, db)
        album = _locked_album(ctx, db)
        positions = dict(db.execute(select(AlbumItem.media_id, AlbumItem.position)
                                     .where(AlbumItem.album_id == album.id).with_for_update()).all()) if album else {}
        prior = _prior_items(db, candidates, ctx.owner_id)
        pending, new = [], []
        for obj in candidates:
            old = prior.get(obj.legacy_key)
            if old is not None:
                if (old.owner_id != ctx.owner_id or old.status != "active" or not old.rights_confirmed
                        or old.model_id not in (None, p["model_id"]) or old.kind != obj.kind
                        or (old.model_id is None and old.visibility != "private")
                        or (":post:" in obj.legacy_key and old.sha256 != obj.sha256)):
                    summary["skipped"] += 1
                    _warn(summary, "Skipped conflicting, removed or reassigned items. Existing records were preserved.")
                    continue
                if old.model_id is None:
                    old.model_id, old.review_state = p["model_id"], "assigned"
                    db.add(Audit(actor_id=ctx.owner_id, action="media.assign", target_type="media", target_id=old.id))
                if old.id in positions:
                    summary["skipped"] += 1
                    summary["existing"] += 1
                    continue
                obj = old
            else:
                new.append(obj)
                summary["created"] += 1
            pending.append(obj)
        if len(positions) + len(pending) > MAX_ITEMS:
            raise ValueError("This batch would exceed 500 album items. Use a new album or a smaller batch.")
        if not pending and not summary["existing"]:
            raise ValueError("No items could be added. Check job warnings and existing media assignments.")
        # Publish only validated new blobs after resolving duplicates and capacity.
        # Content paths may be shared. Existing files are never removed on rollback.
        for obj in new:
            if obj.path:
                staged = Path(obj.path)
                target = managed_dir() / staged.relative_to(ctx.tiktok_staging)
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if not target.exists():
                    staged.replace(target)
                obj.path = str(target)
        db.add_all(new)
        if not album:
            album = Album(owner_id=ctx.owner_id, model_id=p["model_id"], title=p["album_title"], visibility="private")
            db.add(album)
            db.flush()
            db.add(Audit(actor_id=ctx.owner_id, action="album.create", target_type="album", target_id=album.id))
        if pending:
            album.updated_at = now()
        db.flush()
        base = max(positions.values(), default=-1) + 1
        for index, obj in enumerate(pending):
            db.add(AlbumItem(album_id=album.id, media_id=obj.id, position=base + index))
            if obj in new:
                db.add(Audit(actor_id=ctx.owner_id, action="media.import", target_type="media",
                             target_id=obj.id, detail=f"TikTok album job {ctx.id}"))
        summary.update(album_id=album.id, added=len(pending))
        db.add(Audit(actor_id=ctx.owner_id, action="album.tiktok", target_type="album",
                     target_id=album.id, detail=f"Job {ctx.id}, {len(pending)} items added"))
        db.flush()
        ctx.check(transaction=db)
        db.execute(update(Job).where(Job.id == ctx.id, Job.lease_token == ctx.token).values(
            status="succeeded", progress=100, lease_token=None, lease_until=None,
            result=json.dumps(summary), error="", updated_at=now()))


def _run(ctx):
    p = ctx.payload
    if p.get("rights_confirmed") is not True:
        raise ValueError("Confirm permission before importing TikTok posts.")
    summary = dict(platform="tiktok", posts=0, added=0, created=0, existing=0, failed=0,
                   skipped=p.get("duplicates", 0), has_more=p.get("has_more", False), warnings=[])
    ctx.check(progress=2, partial=summary)
    try:
        source = _local_items if p["mode"] == "archive" else _online_items
        candidates = []
        for item in source(ctx, summary):
            candidates.append(item)
            if len(candidates) > MAX_ITEMS:
                raise ValueError("This batch exceeds 500 album items. Select fewer posts.")
        ctx.check(progress=95, partial=summary)
        if not candidates:
            raise ValueError("No usable posts were found. Check the source or choose another import method.")
        _commit(ctx, candidates, summary)
    except (ValueError, HTTPException, OSError) as exc:
        summary.update(created=0, added=0)
        summary.pop("album_id", None)
        ctx.check(partial=summary)
        if isinstance(exc, OSError):
            raise ValueError("Could not process the files. Check storage space and permissions.") from None
        raise


def run(ctx):
    if ctx.payload.get("download") or ctx.payload.get("mode") == "archive":
        with tempfile.TemporaryDirectory(dir=managed_dir(), prefix=".tiktok-batch-") as folder:
            ctx.tiktok_staging = Path(folder)
            _run(ctx)
    else:
        _run(ctx)
