"""Private review inbox. Suggestions never establish identity or publication rights."""
from __future__ import annotations

import secrets

from flask import Blueprint, abort, jsonify, request
from sqlalchemy import delete, func, or_, select, update
from werkzeug.exceptions import BadRequest

from .api import (active_owner, body, boolean, choice, claim_json, evidence_json, integer,
                  model_json, parsed, scoped_name, text, url)
from .auth import audit, current_user, require_user
from .db import database
from .models import Album, AlbumItem, Claim, Evidence, FaceEnrollment, Media, Model, now

bp = Blueprint("review", __name__, url_prefix="/api/v1/review")

# Account names describe publishers. Only explicit subjects may be offered as
# pending profile evidence, and only when linked to this particular item.
SUBJECT_METHODS = {"media.model_label", "caption.model_label",
                   "schema.org/Person.name", "profile_metadata"}


def item_hints(raw):
    hints = parsed(raw)
    if not isinstance(hints, list):
        return []
    result = []
    for hint in hints[:30]:
        if not isinstance(hint, dict):
            continue
        try:
            name = text(hint.get("name"), 120, True)
            method = text(hint.get("method", "metadata"), 100)
            source = url(hint.get("source_url", ""))
        except BadRequest:
            continue
        category = "legacy"
        if hint.get("scope") == "item":
            category = "subject" if method in SUBJECT_METHODS and source else "context"
        result.append(dict(name=name, method=method, source_url=source, category=category))
    return result


def owner_filter(column):
    user = current_user()
    return True if user.role == "administrator" else column == user.id


def available():
    return (Media.status == "active", Media.model_id.is_(None), owner_filter(Media.owner_id))


def review_media(row):
    # The inbox does not need per-card reaction, album or model lookups.
    return dict(id=row.id, title=row.title, kind=row.kind, size_bytes=row.size_bytes,
                source_url=row.source_url, source_platform=row.source_platform,
                visibility=row.visibility, owner_id=row.owner_id, name_hints=item_hints(row.name_hints_json),
                thumbnail_url=f"/api/v1/media/{row.id}/thumbnail" if row.kind == "image" and row.path else None)


def review_evidence(row):
    model = database().get(Model, row.model_id)
    return dict(evidence_json(row), model_name=model.name, model_status=model.status)


def review_comparison(row):
    return dict(media_id=row.id, title=row.title, model_id=row.model_id,
                model_name=database().get(Model, row.model_id).name,
                status=row.review_state, score=row.face_score)


@bp.get("/inbox")
@require_user
def inbox():
    db = database()
    model_filter = owner_filter(Model.owner_id)
    from .face_daemon import candidates
    sections = {
        "media": (select(Media).where(*available()).order_by(Media.id.desc()), review_media),
        "temporary": (select(Model).where(model_filter, Model.status == "unassigned")
                      .order_by(Model.updated_at.desc(), Model.id.desc()), model_json),
        "evidence": (select(Evidence).join(Model).where(
            model_filter, Evidence.status == "pending", Model.status != "archived"
        ).order_by(Evidence.id.desc()), review_evidence),
        "claims": (select(Claim).where(Claim.status == "pending", owner_filter(Claim.user_id))
                   .order_by(Claim.id.desc()), claim_json),
        "comparisons": (candidates().where(
            model_filter, Media.review_state.in_(["similar_reference", "needs_review"])
        ).order_by(Media.updated_at.desc(), Media.id.desc()), review_comparison),
    }
    section = choice(request.args.get("section", "media"), set(sections))
    page = integer(request.args.get("page", 1), 1, 100000)
    size = integer(request.args.get("per_page", 24), 1, 50)
    counts = {key: db.scalar(stmt.order_by(None).with_only_columns(func.count(), maintain_column_froms=True))
              for key, (stmt, _) in sections.items()}
    stmt, serializer = sections[section]
    total = counts[section]
    q = text(request.args.get("q", ""), 160)
    if section == "media" and q:
        stmt = stmt.where(or_(Media.title.contains(q, autoescape=True),
                              Media.source_platform.contains(q, autoescape=True),
                              Media.source_url.contains(q, autoescape=True)))
        total = db.scalar(stmt.order_by(None).with_only_columns(func.count(), maintain_column_froms=True))
    page = min(page, max(1, (total + size - 1) // size))
    rows = db.scalars(stmt.offset((page - 1) * size).limit(size))
    return jsonify(section=section, counts=counts, page=page, per_page=size, total=total,
                   items=[serializer(row) for row in rows])


def destinations():
    return (owner_filter(Model.owner_id), Model.status != "archived", Model.consent_status != "revoked",
            active_owner(Model.owner_id))


@bp.get("/targets")
@require_user
def targets():
    q = text(request.args.get("q", ""), 120)
    stmt = select(Model.id, Model.name, Model.status, Model.owner_id).where(*destinations())
    if q:
        stmt = stmt.where(Model.name.contains(q, autoescape=True))
    rows = database().execute(stmt.order_by(Model.updated_at.desc(), Model.id.desc()).limit(51)).all()
    return jsonify(items=[dict(row._mapping) for row in rows[:50]], more=len(rows) > 50)


def pending_names(db, model_id, rows, actor_id):
    seen = set()
    added = 0
    for mid, raw in rows:
        for hint in item_hints(raw):
            if hint["category"] != "subject":
                continue
            key = (hint["name"], hint["source_url"])
            if key in seen:
                continue
            seen.add(key)
            if db.scalar(select(Evidence.id).where(
                Evidence.model_id == model_id, Evidence.field == "name", Evidence.value == key[0],
                Evidence.source_url == key[1]).limit(1)):
                continue
            db.add(Evidence(model_id=model_id, actor_id=actor_id, field="name", value=key[0],
                            source_url=key[1], note=f"Unverified {hint['method']} on media #{mid}."))
            added += 1
    return added


@bp.post("/assign")
@require_user
def assign():
    data, db, user = body(), database(), current_user()
    if user.role not in {"administrator", "model"}:
        abort(403, "A model or administrator account is required")
    ids = data.get("media_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 50:
        abort(400, "Choose 1–50 unassigned items")
    ids = [integer(value) for value in ids]
    if len(ids) != len(set(ids)):
        abort(400, "Each item may be selected once")
    temporary = boolean(data.get("temporary", False))
    if temporary == (data.get("model_id") is not None):
        abort(400, "Choose one existing profile or create one temporary profile")
    if data.get("confirmed") is not True:
        abort(400, "Review the selected items and confirm the assignment")
    title = text(data.get("album_title", ""), 180)
    save_hints = boolean(data.get("save_hints", True))
    if temporary:
        model = Model(owner_id=user.id, name="Unidentified", slug="temporary-" + secrets.token_hex(12),
                      status="unassigned", visibility="private")
        db.add(model)
        db.flush()
        model.name = f"Unidentified #{model.id:06d}"
        audit("model.temporary", "model", model.id)
    else:
        mid = integer(data["model_id"])
        model = db.scalar(select(Model).where(Model.id == mid, *destinations()).with_for_update())
        if model is None:
            abort(403, "Choose an active profile you manage")
    # Lock and claim only still-unassigned, authorized rows in one statement.
    # A stale check or partial match aborts the transaction, including the new
    # profile, album and audit trail. Recheck the target at write time on SQLite.
    target_ok = select(Model.id).where(Model.id == model.id, *destinations()).exists()
    changed = db.execute(update(Media).where(Media.id.in_(ids), *available(), target_ok).values(
        model_id=model.id, visibility="private", review_state="assigned",
        biometric_consent=False, face_score=None, updated_at=now()
    ).execution_options(synchronize_session=False))
    if changed.rowcount != len(ids):
        db.rollback()
        abort(409, "Some items are unavailable or have already been assigned. Refresh the inbox and try again.")
    db.execute(delete(FaceEnrollment).where(FaceEnrollment.media_id.in_(ids)))
    added = 0
    if save_hints:
        rows = db.execute(select(Media.id, Media.name_hints_json).where(Media.id.in_(ids)).order_by(Media.id)).all()
        added = pending_names(db, model.id, rows, user.id)
    album_id = None
    if title:
        album = Album(owner_id=user.id, model_id=model.id, title=title, visibility="private")
        db.add(album)
        db.flush()
        album_id = album.id
        db.add_all(AlbumItem(album_id=album_id, media_id=mid, position=i) for i, mid in enumerate(ids))
        audit("album.create", "album", album_id)
    for mid in ids:
        audit("review.assign", "media", mid, f"model_id={model.id}")
    db.commit()
    return jsonify(model_id=model.id, name=model.name, album_id=album_id,
                   assigned=len(ids), evidence_added=added)


@bp.post("/adopt-name")
@require_user
def adopt_name():
    data, db, user = body(), database(), current_user()
    if user.role not in {"administrator", "model"}:
        abort(403, "A model or administrator account is required")
    if data.get("confirmed") is not True:
        abort(400, "Check the source and confirm this name")
    eid = integer(data.get("evidence_id"))
    entry = db.scalar(select(Evidence).where(Evidence.id == eid, Evidence.field == "name",
                      Evidence.model_id.in_(select(Model.id).where(*destinations()))).with_for_update())
    if entry is None:
        abort(404, "Name suggestion unavailable")
    name = text(entry.value, 120, True)
    url(entry.source_url, True)
    if not scoped_name(entry):
        abort(400, "Add new evidence with a verified source for this name")
    changed = db.execute(update(Evidence).where(Evidence.id == eid, Evidence.status == "pending").values(
        status="approved", reviewer_id=user.id, reviewed_at=now()))
    if changed.rowcount != 1:
        abort(409, "This suggestion has already been reviewed")
    changed = db.execute(update(Model).where(Model.id == entry.model_id, *destinations(),
        Model.status == "unassigned", Model.visibility == "private").values(
            name=name, status="draft", updated_at=now()).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback()
        abort(409, "Only a private temporary profile can be renamed here")
    audit("evidence.approved", "evidence", eid)
    audit("model.adopt_name", "model", entry.model_id, f"evidence_id={eid}")
    db.commit()
    return jsonify(model_id=entry.model_id, name=name, status="draft")
