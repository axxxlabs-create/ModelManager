"""Sequential local verification for opted-in images of known enrolled models.

The worklist is a view of current permissions and review state. It contains no
file copies or stale queue payloads. A short transaction publishes one result
only if the exact inputs are still eligible. No inference under database locks.
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
from pathlib import Path
from sqlalchemy.engine import make_url

from sqlalchemy import and_, case, exists, func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import aliased
from werkzeug.exceptions import HTTPException

from . import BASE, create_app, faces, load_environment
from .db import set_setting, setting
from .models import Audit, FaceEnrollment, Media, Model, Setting, User, now

LOG = logging.getLogger(__name__)
PAUSED = "face_daemon_paused"
HEARTBEAT = "face_daemon_status"
PENDING = ("unreviewed", "assigned", "face_retry")
FINISHED = ("similar_reference", "needs_review", "face_retry", "face_error")
RETRY_SECONDS = 300
BATCH = 8
INTERVAL = 15
STALE = 75


class SetupError(RuntimeError):
    """Messages in this exception are suitable for display by the launcher."""


def poll_seconds():
    try:
        return max(5, min(300, int(os.getenv("MM_FACE_INTERVAL", INTERVAL))))
    except ValueError:
        return INTERVAL


def _active(uid):
    return exists(select(User.id).where(User.id == uid, User.status == "active"))


def _image(cls):
    return (cls.kind == "image", cls.status == "active", cls.path.is_not(None), cls.path != "",
            func.length(cls.sha256) == 64, cls.biometric_consent.is_(True), cls.rights_confirmed.is_(True))


def candidates():
    """Exclude the whole model if even one of its enrolled samples is ineligible."""
    ref = aliased(Media)
    actor, owner = aliased(User), aliased(User)
    valid = and_(ref.model_id == FaceEnrollment.model_id, *_image(ref),
                 func.length(func.trim(FaceEnrollment.consent_note)) > 0,
                 actor.status == "active", owner.status == "active")
    links = (select(FaceEnrollment.model_id)
             .join(ref, ref.id == FaceEnrollment.media_id)
             .join(actor, actor.id == FaceEnrollment.actor_id)
             .join(owner, owner.id == ref.owner_id)
             .group_by(FaceEnrollment.model_id)
             .having(func.count().between(1, 5), func.min(case((valid, 1), else_=0)) == 1))
    return select(Media).join(Model, Model.id == Media.model_id).where(
        *_image(Media), _active(Media.owner_id), Model.status.in_(("draft", "published")), Model.adult_confirmed.is_(True),
        Model.consent_status == "granted", Model.biometric_consent.is_(True),
        func.length(func.trim(Model.consent_note)) > 0, _active(Model.owner_id),
        Model.id.in_(links),
        ~exists(select(FaceEnrollment.id).where(FaceEnrollment.media_id == Media.id)))


def status(db):
    weights = faces.engine_status()
    message = json.loads(setting(db, HEARTBEAT, "{}"))
    beat = message.get("heartbeat", 0)
    state = message.get("state", "stopped")
    running = state != "stopped" and 0 <= now() - beat <= STALE
    paused = setting(db, PAUSED) == "1"
    counts = dict(db.execute(candidates().with_only_columns(
        Media.review_state, func.count()).group_by(Media.review_state)).all())
    return dict(available=weights["available"], running=running, heartbeat=beat,
                paused=paused, state=("paused" if paused else state) if running else "stopped",
                interval=message.get("interval", poll_seconds()) if running else poll_seconds(),
                last_error=message.get("last_error", ""),
                eligible=sum(counts.values()), pending=sum(counts.get(s, 0) for s in PENDING),
                compared=counts.get("similar_reference", 0), review=counts.get("needs_review", 0),
                failed=counts.get("face_error", 0))


def retry_failed(db):
    db.execute(update(Media).where(Media.review_state == "face_error", Media.biometric_consent.is_(True),
                                  Media.status == "active").values(review_state="assigned", face_score=None))


def invalidate(db, model_ids):
    """All prior comparisons may depend on a changed set of references."""
    db.execute(update(Media).where(Media.model_id.in_(model_ids), Media.review_state.in_(FINISHED))
               .values(review_state="assigned", face_score=None))


def _snapshot(db, mid, lock=False):
    # SQLite needs a reserved write lock before the final read. On MariaDB use
    # current locking reads of the target, model, enrollment range and owners.
    if lock and db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    def stmt(q):
        return q.with_for_update() if lock else q
    if db.scalar(stmt(select(Setting.value).where(Setting.key == PAUSED))) == "1":
        return
    target = db.scalar(stmt(select(Media).where(Media.id == mid)))
    if not target or not target.model_id or target.review_state not in PENDING:
        return
    model = db.scalar(stmt(select(Model).where(Model.id == target.model_id)))
    if not model:
        return
    pairs = db.execute(stmt(select(FaceEnrollment, Media).join(Media, Media.id == FaceEnrollment.media_id)
                            .where(FaceEnrollment.model_id == model.id)
                            .order_by(FaceEnrollment.id).limit(6))).all()
    if not 1 <= len(pairs) <= 5 or any(e.media_id == mid or not e.consent_note.strip() for e, _ in pairs):
        return
    people = {model.owner_id, target.owner_id}
    for e, sample in pairs:
        people.update((e.actor_id, sample.owner_id))
    enabled = set(db.scalars(stmt(select(User.id).where(User.id.in_(people), User.status == "active"))))
    if people != enabled or not model.consent_note.strip():
        return
    try:
        for image in [target, *(m for _, m in pairs)]:
            if len(image.sha256 or "") != 64:
                return
            faces.require_enrollment_consent(model, image)
    except HTTPException:
        return
    def identity(m):
        return (m.id, m.path, m.sha256, m.owner_id, m.updated_at)
    key = (model.id, model.owner_id, model.consent_note,
           tuple((e.id, e.actor_id, e.created_at, e.consent_note, identity(m)) for e, m in pairs))
    return target, [m for _, m in pairs], (key, identity(target), target.review_state)


def _publish(factory, mid, expected, score, state, stop):
    with factory.begin() as db:
        check = _snapshot(db, mid, lock=True)
        if not check or check[2] != expected or stop.is_set():
            return False
        target = check[0]
        target.face_score, target.review_state = score, state
        target.updated_at = now()
        db.add(Audit(action="face.auto_check", target_type="media", target_id=mid))
        return True


def _compare(factory, engine, mid, stop, cache):
    """Use reference vectors only within one small batch, rechecking every input."""
    with factory() as db:
        current = _snapshot(db, mid)
    if not current or stop.is_set():
        cache.clear()
        return False
    target, samples, expected = current
    score = None
    try:
        if not engine.current():
            raise SetupError("Face weights changed. Verify them and restart the service.")
        if cache.get("key") != expected[0]:
            cache.clear()
            vectors = []
            for i, sample in enumerate(samples):
                if i and not _unchanged(factory, mid, expected, stop):
                    return False
                vectors.append(engine.vector(sample))
            if not _unchanged(factory, mid, expected, stop):
                return False
            cache.update(key=expected[0], vectors=vectors)
        try:
            vector = engine.vector(target)
            value = max(float(faces.cosine(vector, ref)) for ref in cache["vectors"])
            if not math.isfinite(value):
                raise ValueError("Non-finite comparison")
            score = max(-1.0, min(value, 1.0))
            state = "similar_reference" if score >= 0.363 else "needs_review"
        except HTTPException as exc:
            if exc.code != 422:
                raise
            state = "needs_review"
    except SetupError:
        raise
    except Exception as exc:
        if isinstance(exc, SQLAlchemyError):
            raise
        if isinstance(exc, HTTPException) and exc.code == 409:
            raise SetupError("The local engine is unavailable. Run bash mm.sh compare and restart.") from None
        state = "face_error" if target.review_state == "face_retry" else "face_retry"
        LOG.warning("Image or reference check failed (%s). Outcome %s.", type(exc).__name__, state)
        cache.clear()
    if not engine.current():
        raise SetupError("Face weights changed. Verify them and restart the service.")
    return _publish(factory, mid, expected, score, state, stop)


def _unchanged(factory, mid, expected, stop):
    if stop.is_set():
        return False
    with factory() as db:
        check = _snapshot(db, mid)
        return bool(check and check[2] == expected)


def scan_batch(factory, engine, stop, cursor=0, ceiling=None, on_check=None):
    with factory() as db:
        if setting(db, PAUSED) == "1":
            return 0, 0
        query = candidates().with_only_columns(Media.id).where(
            Media.id > cursor, Media.review_state.in_(PENDING),
            or_(Media.review_state != "face_retry", Media.updated_at <= now() - RETRY_SECONDS))
        if ceiling is not None:
            query = query.where(Media.id <= ceiling)
        ids = db.scalars(query.order_by(Media.id).limit(BATCH)).all()
    cache = {}
    count = 0
    try:
        for mid in ids:
            if stop.is_set():
                break
            if on_check:
                on_check()
            count += int(_compare(factory, engine, mid, stop, cache))
    finally:
        cache.clear()
    return (ids[-1] if len(ids) == BATCH else 0), count


def _record(factory, state, error=""):
    with factory.begin() as db:
        set_setting(db, HEARTBEAT, json.dumps(dict(heartbeat=now(), state=state,
                                                  last_error=error, interval=poll_seconds())))


def _configuration():
    path = BASE / ".env"
    return path.stat().st_mtime_ns if path.exists() else None


def serve(stop, ready, once=False):
    stamp = _configuration()
    load_environment()
    try:
        data = Path(os.getenv("MM_DATA_DIR") or os.getenv("IMAGESPIDER_DATA_DIR") or Path.home()/".imagespider")
        url = make_url(os.getenv("MM_DATABASE_URL") or "sqlite:///" + str(data.expanduser() / "imagespider.sqlite3"))
        if url.get_backend_name() == "sqlite" and (not url.database or not Path(url.database).is_file()):
            raise SetupError("No initialized SQLite database. Check .env and run bash full_setup.sh first.")
        app = create_app({"INCLUDE_LEGACY": False, "IMPORT_LEGACY_ACCOUNTS": False})
        factory = app.extensions["mm_session"]
        with factory() as db:
            if setting(db, "setup_complete") != "true" or not db.scalar(select(User.id).where(
                    User.status == "active", User.role == "administrator").limit(1)):
                raise SetupError("Finish Model Manager setup and create an administrator first.")
            ceiling = (db.scalar(select(func.max(Media.id))) or 0) if once else None
    except SetupError:
        raise
    except Exception:
        raise SetupError("Cannot open Model Manager. Check database settings and run bash mm.sh check.") from None
    try:
        engine = faces.FaceEngine()
    except Exception as exc:
        message = faces.startup_message(exc)
        _record(factory, "stopped", message)
        raise SetupError(message) from None

    error, previous, last = "", "", 0
    cursor = total = 0
    def beat(state):
        nonlocal previous, last
        if previous != state or time.monotonic() - last >= 20:
            _record(factory, state, error)
            previous, last = state, time.monotonic()
    def checking():
        if stamp != _configuration():
            raise SetupError("Local settings changed. Restart the face service.")
        beat("checking")
    try:
        beat("starting")
        ready()
        with app.app_context():
            while not stop.is_set():
                try:
                    if stamp != _configuration() or not engine.current():
                        raise SetupError("Local settings or weights changed. Restart the face service.")
                    with factory() as db:
                        paused = setting(db, PAUSED) == "1"
                    error = ""
                    if paused:
                        beat("paused")
                        cursor = 0
                    else:
                        cursor, count = scan_batch(factory, engine, stop, cursor, ceiling, checking)
                        total += count
                        beat("checking" if cursor else "idle")
                        if count:
                            LOG.info("Saved %d automatic check outcomes.", count)
                    if once and not cursor:
                        break
                    wait = 0.35 if cursor else poll_seconds()
                    # Keep the heartbeat live even for long user-chosen idle polls.
                    while wait > 0 and not stop.is_set():
                        delay = min(wait, 20)
                        if stop.wait(delay):
                            break
                        wait -= delay
                        if wait > 0:
                            beat(previous)
                except SQLAlchemyError:
                    error = "Database temporarily unavailable. Retrying."
                    LOG.warning(error)
                    if once:
                        raise SetupError("Database unavailable. Check settings and retry.") from None
                    try:
                        beat("error")
                    except SQLAlchemyError:
                        pass
                    stop.wait(15)
        LOG.info("Face checks stopped. Saved %d outcomes this run.", total)
    except SetupError as exc:
        error = str(exc)
        raise
    finally:
        try:
            _record(factory, "stopped", error)
        except SQLAlchemyError:
            LOG.warning("Could not save final service status.")
        app.extensions["mm_engine"].dispose()
