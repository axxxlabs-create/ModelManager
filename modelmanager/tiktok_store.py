"""Private, bounded TikTok Display API snapshots and queue authorization."""
from __future__ import annotations

import hmac
import json
import re
import secrets

from flask import current_app
from sqlalchemy import delete, exists, select, update

from .models import Audit, Job, Model, Setting, TikTokAccount, TikTokVideo, User, now


BASIC = ("display_name", "avatar_url")
PROFILE = ("username", "bio_description", "profile_deep_link", "is_verified")
STATS = ("follower_count", "following_count", "likes_count", "video_count")
VIDEO = ("title", "video_description", "share_url", "create_time", "duration", "width",
         "height", "like_count", "comment_count", "share_count", "view_count", "is_aigc")
GENERATION = "tiktok_generation"


def public_config():
    """Only these non-secret fields are exposed, even to an administrator."""
    from .connectors import provider_apis_enabled
    if not provider_apis_enabled():
        return dict(configured=False, scopes=[], source="none")
    from .tiktok_credentials import get_credentials
    try:
        config = get_credentials()
    except ValueError:
        return dict(configured=False, scopes=[], source="none",
                    config_error="Check the TikTok configuration with the tiktok status command.")
    return dict(configured=bool(config["access_token"]), scopes=config["scopes"], source=config["source"])


def credential_tag(config, generation):
    # A queued job must never switch to a different token owner on rotation.
    if not config["access_token"]:
        raise ValueError("Configure TikTok before starting a new import.")
    value = json.dumps(["tiktok", generation, config["access_token"], sorted(config["scopes"])])
    return hmac.new(str(current_app.secret_key).encode(), value.encode(), "sha256").hexdigest()


def bind_job(db, payload):
    from .connectors import require_provider_apis
    from .tiktok_credentials import get_credentials
    require_provider_apis()
    config = get_credentials()
    if "video.list" not in config["scopes"] and (payload["download"] or payload.get("model_id")):
        raise ValueError("Saving links or covers requires video.list permission.")
    if "video.list" not in config["scopes"]:
        payload["metadata_only"] = True
    payload["config_tag"] = credential_tag(config, db.get(Setting, GENERATION).value)


def check_binding(db, payload, *, lock=False):
    from .connectors import require_provider_apis
    from .tiktok_credentials import get_credentials
    require_provider_apis()
    config = get_credentials()
    epoch = db.get(Setting, GENERATION, with_for_update=lock).value
    if not hmac.compare_digest(credential_tag(config, epoch), payload.get("config_tag", "")):
        raise ValueError("TikTok settings or saved data changed. Check authorization and queue a new import.")
    return config


def guard_import(ctx, db):
    """Reject new media writes after a disconnect, account change or clear."""
    from .jobs import Cancelled
    try:
        check_binding(db, ctx.payload, lock=True)
    except ValueError:
        raise Cancelled("TikTok configuration or saved data changed during import.") from None


def prepare_snapshot(data, scopes, started_ns):
    """The adapter validates individual fields. Reject incomplete envelopes before importing media."""
    user = data.get("user") if isinstance(data, dict) else None
    if not isinstance(user, dict) or not isinstance(user.get("open_id"), str) or not user["open_id"].strip():
        raise ValueError("TikTok did not return an account ID. Check user.info.basic access.")
    videos = data.get("videos")
    if (not isinstance(videos, list) or len(videos) > 100 or type(data.get("has_more")) is not bool
            or set(data.get("scopes", ())) != set(scopes) or (videos and "video.list" not in scopes)):
        raise ValueError("Incomplete TikTok response. Saved data was left unchanged.")
    rows = {}
    for video in videos:
        key = video.get("id") if isinstance(video, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[0-9]{1,64}", key):
            raise ValueError("A TikTok video did not have a valid ID.")
        rows[key] = {k: video.get(k) for k in VIDEO}
    profile = {k: user.get(k) for k in BASIC}
    for scope, fields in (("user.info.profile", PROFILE), ("user.info.stats", STATS)):
        profile.update({k: user.get(k) if scope in scopes else None for k in fields})
    return dict(open_id=user["open_id"], profile=profile, videos=rows, scopes=",".join(scopes),
                has_more=data["has_more"], fetched_ns=started_ns)


def finish_snapshot(ctx, summary):
    """Write account, videos, audit and job success in one short transaction."""
    from .jobs import Cancelled
    data = ctx.tiktok_snapshot
    with ctx.app.extensions["mm_session"].begin() as db:
        active_admin = exists(select(User.id).where(
            User.id == ctx.owner_id, User.status == "active", User.role == "administrator"))
        conditions = [Job.id == ctx.id, Job.status == "running", Job.lease_token == ctx.token,
                      Job.cancel_requested.is_(False), active_admin]
        if ctx.payload.get("model_id"):
            conditions.append(exists(select(Model.id).where(
                Model.id == ctx.payload["model_id"], Model.status != "archived")))
        won = db.execute(update(Job).where(*conditions).values(
            status="succeeded", progress=100, result=json.dumps(summary), error="",
            lease_token=None, lease_until=None, updated_at=now()
        ).execution_options(synchronize_session=False))
        if won.rowcount != 1:
            raise Cancelled("Job cancelled, lease lost, or management permission revoked")
        # Serialize snapshot replacement with deletion on both supported backends.
        check_binding(db, ctx.payload, lock=True)
        account = db.scalar(select(TikTokAccount).where(
            TikTokAccount.open_id == data["open_id"]).with_for_update())
        if account is None:
            account = TikTokAccount(open_id=data["open_id"])
            db.add(account)
        elif account.fetched_ns > data["fetched_ns"]:
            raise Cancelled("A newer TikTok snapshot was already saved")
        account.fetched_ns = data["fetched_ns"]
        account.updated_at = account.fetched_ns // 1_000_000_000
        account.scopes, account.has_more = data["scopes"], data["has_more"]
        for field, value in data["profile"].items():
            setattr(account, field, value)
        db.flush()
        db.execute(delete(TikTokVideo).where(TikTokVideo.account_id == account.id))
        for video_id, values in data["videos"].items():
            db.add(TikTokVideo(account_id=account.id, video_id=video_id,
                               updated_at=account.updated_at, **values))
        db.add(Audit(actor_id=ctx.owner_id, action="tiktok.sync", target_type="tiktok_account",
                     target_id=account.id, detail=f"Job {ctx.id}, {len(data['videos'])} videos"))


def erase_snapshot(db, account_id):
    # Invalidate prior queued or in-flight imports so a stale worker cannot
    # silently recreate an account the administrator just removed.
    db.execute(update(Setting).where(Setting.key == GENERATION).values(value=secrets.token_hex(16)))
    return db.execute(delete(TikTokAccount).where(TikTokAccount.id == account_id)).rowcount == 1


def _fields(row, names):
    result = {}
    for name in names:
        value = getattr(row, name)
        # JavaScript can't represent every signed 64-bit counter as a Number.
        if name.endswith("_count") and value is not None and value >= 2**53:
            value = str(value)
        result[name] = value
    return result


def account_json(account, count):
    fields = BASIC + PROFILE + STATS + ("id", "has_more", "updated_at")
    return dict(_fields(account, fields), scopes=account.scopes.split(","), stored_videos=count)


def video_json(video):
    return dict(_fields(video, VIDEO), id=video.video_id, updated_at=video.updated_at)
