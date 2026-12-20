"""Inbox integration tests against a fresh SQLite database and independent sessions.

All examples are synthetic. Comparison rows are fixtures, with no face processing.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier

import pytest
from sqlalchemy import func, select

from modelmanager import create_app
from modelmanager.models import (Album, AlbumItem, Audit, Claim, Evidence, FaceEnrollment,
                                 Media, Model, User)


ADMIN, OWNER, OTHER, VIEWER, SUSPENDED = range(1, 6)
ROOT = "/api/v1/review/"
SOURCE = "https://example.test/post/17"


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True, "DATA_DIR": str(tmp_path), "INCLUDE_LEGACY": False,
        "DATABASE_URL": f"sqlite:///{tmp_path / 'inbox.sqlite3'}", "SESSION_COOKIE_SECURE": False,
        "SECRET_KEY": "test-only-review-session-secret",
    })
    with app.extensions["mm_session"].begin() as db:
        for uid, role in enumerate(("administrator", "model", "model", "user", "model"), 1):
            db.add(User(id=uid, username=f"account-{uid}", role=role, password_hash="unused",
                        status="suspended" if uid == SUSPENDED else "active"))
    yield app
    app.extensions["mm_engine"].dispose()


def client(app, uid=OWNER):
    actor = app.test_client()
    if uid:
        with actor.session_transaction() as session:
            session.update(mm_uid=uid, mm_sv=1)
    return actor


def post(actor, route, **data):
    csrf = actor.get("/api/v1/session").get_json()["csrf"]
    return actor.post(ROOT + route, json=data, headers={"X-CSRF-Token": csrf})


def get(actor, route="inbox", **query):
    response = actor.get(ROOT + route, query_string=query)
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def insert(app, *rows):
    with app.extensions["mm_session"].begin() as db:
        db.add_all(rows)
        db.flush()
        return [row.id for row in rows]


def media(owner=OWNER, source_url=SOURCE, **values):
    return Media(owner_id=owner, kind="image", source_url=source_url, **values)


def profile(slug="studio", owner=OWNER, **values):
    return Model(owner_id=owner, slug=slug, name=values.pop("name", slug), **values)


def hint(name="Studio Example", method="media.model_label", source_url=SOURCE):
    return dict(name=name, source_url=source_url, method=method, scope="item")


def count(db, table):
    return db.scalar(select(func.count()).select_from(table))


def test_private_temporary_profile_album_provenance_and_explicit_adoption(app):
    actor = client(app)
    hints = [hint(), hint("Publisher", "authorized_api.username"),
             {"name": "Older entry", "source_url": SOURCE, "method": "media.model_label"},
             None, {"name": 7}, {"name": "Invalid", "source_url": "javascript:void(0)"}]
    a, b, c = insert(app,
        media(name_hints_json=json.dumps(hints), visibility="public", rights_confirmed=True),
        media(name_hints_json=json.dumps([hint()])),
        media(name_hints_json="malformed", biometric_consent=True, face_score=0.7))
    cards = {item["id"]: item for item in get(actor)["items"]}
    assert [h["category"] for h in cards[a]["name_hints"]] == ["subject", "context", "legacy"]
    assert cards[c]["name_hints"] == []

    # Extra client fields must never grant rights, name someone or publish data.
    response = post(actor, "assign", media_ids=[b, c, a], temporary=True, confirmed=True,
                    album_title="  Studio studies  ", name="Injected", visibility="public",
                    biometric_consent=True, rights_confirmed=True, adult_confirmed=True)
    assert response.status_code == 200, response.get_json()
    result = response.get_json()
    mid, aid = result["model_id"], result["album_id"]
    assert result["assigned"] == 3 and result["evidence_added"] == 1
    assert result["name"] == f"Unidentified #{mid:06d}"
    temporary = get(actor, section="temporary")
    assert temporary["counts"] == dict(media=0, temporary=1, evidence=1, claims=0, comparisons=0)
    item, = temporary["items"]
    assert (item["id"], item["media_count"], item["visibility"]) == (mid, 3, "private")
    assert not item["biometric_consent"] and not item["adult_confirmed"]
    assert item["consent_status"] == "unconfirmed" and item["status"] == "unassigned"

    album = actor.get(f"/api/v1/albums/{aid}").get_json()
    assert album["album"]["title"] == "Studio studies"
    assert album["album"]["visibility"] == "private" and album["album"]["model_id"] == mid
    assert [row["id"] for row in album["media"]] == [b, c, a]
    assert [row["rights_confirmed"] for row in album["media"]] == [False, False, True]
    for row in album["media"]:
        assert row["visibility"] == "private" and row["model_id"] == mid
        assert not row["biometric_consent"] and row["face_score"] is None
        assert row["review_state"] == "assigned"

    entry, = get(actor, section="evidence")["items"]
    eid = entry["id"]
    assert entry["model_id"] == mid and entry["field"] == "name"
    assert entry["value"] == "Studio Example" and entry["source_url"] == SOURCE
    assert "media.model_label" in entry["note"] and f"#{a}" in entry["note"]
    assert entry["status"] == "pending" and entry["reviewer_id"] is None
    assert get(client(app, OTHER), section="evidence")["total"] == 0
    for uid in (OTHER, None):
        outsider = client(app, uid)
        for path in (f"albums/{aid}", f"models/{mid}", f"media/{a}"):
            assert outsider.get("/api/v1/" + path).status_code == 404

    assert post(actor, "adopt-name", evidence_id=eid).status_code == 400
    assert post(client(app, OTHER), "adopt-name", evidence_id=eid, confirmed=True).status_code == 404
    adopted = post(actor, "adopt-name", evidence_id=eid, confirmed=True, name="Ignored")
    assert adopted.status_code == 200
    assert adopted.get_json() == {"name": "Studio Example", "status": "draft", "model_id": mid}
    assert post(actor, "adopt-name", evidence_id=eid, confirmed=True).status_code == 409
    assert not any(get(actor)["counts"].values())
    with app.extensions["mm_session"]() as db:
        model, evidence = db.get(Model, mid), db.get(Evidence, eid)
        assert (model.status, model.visibility, model.name) == ("draft", "private", "Studio Example")
        assert evidence.status == "approved" and evidence.actor_id == evidence.reviewer_id == OWNER
        assert evidence.reviewed_at is not None and evidence.source_url == SOURCE
        changes = db.scalars(select(Audit).where(Audit.action == "review.assign")).all()
        assert {row.target_id for row in changes if row.actor_id == OWNER} == {a, b, c}
        assert db.scalar(select(Audit.target_id).where(Audit.action == "model.adopt_name")) == mid


@pytest.mark.parametrize("reason", ["foreign", "assigned", "deleted", "missing"])
def test_mixed_batch_rolls_back_every_change(app, reason):
    existing, = insert(app, profile())
    good, foreign, taken, deleted = insert(app,
        media(visibility="public", rights_confirmed=True, name_hints_json=json.dumps([hint()])),
        media(OTHER), media(model_id=existing), media(status="deleted"))
    bad = {"foreign": foreign, "assigned": taken, "deleted": deleted, "missing": 123456}[reason]
    response = post(client(app), "assign", media_ids=[good, bad], temporary=True,
                    confirmed=True, album_title="Should roll back")
    assert response.status_code == 409
    with app.extensions["mm_session"]() as db:
        row = db.get(Media, good)
        assert row.model_id is None and row.visibility == "public" and row.review_state == "unreviewed"
        assert db.get(Media, taken).model_id == existing and db.get(Media, foreign).model_id is None
        assert count(db, Model) == 1
        assert all(count(db, table) == 0 for table in (Album, AlbumItem, Evidence, Audit))


def test_validation_roles_and_csrf(app):
    actor = client(app)
    uid, = insert(app, media())
    request = dict(media_ids=[uid], temporary=True, confirmed=True)
    for changes in ({"media_ids": []}, {"media_ids": [uid, str(uid)]}, {"media_ids": [True]},
                    {"media_ids": list(range(1, 52))}, {"temporary": False}, {"model_id": 1},
                    {"temporary": "yes"}, {"confirmed": 1}, {"save_hints": 1}, {"album_title": "x"*181}):
        assert post(actor, "assign", **(request | changes)).status_code == 400
    for endpoint in ("targets", "inbox"):
        for anonymous in (client(app, None), client(app, SUSPENDED)):
            assert anonymous.get(ROOT + endpoint).status_code == 401
    for endpoint, payload in (("assign", request), ("adopt-name", {"evidence_id": 1, "confirmed": True})):
        assert actor.post(ROOT + endpoint, json=payload).status_code == 403
        assert post(client(app, VIEWER), endpoint, **payload).status_code == 403
        assert post(client(app, None), endpoint, **payload).status_code == 401
    assert get(actor)["total"] == 1


def test_media_pagination_and_literal_filters_are_scoped(app):
    actor = client(app)
    ids = insert(app, *[media(title=f"Frame {i:03}") for i in range(100)],
                 media(title="study%"), media(source_platform="platform_7"), media(title="Final"),
                 media(OTHER, visibility="public", rights_confirmed=True, title="study%"),
                 media(status="deleted", title="study%"))
    result = []
    for page in range(1, 4):
        data = get(actor, page=page, per_page=50)
        result.extend(row["id"] for row in data["items"])
        assert data["page"] == page and data["total"] == data["counts"]["media"] == 103
    assert result == list(reversed(ids[:103]))
    assert get(actor, page=999, per_page=50)["page"] == 3
    for q, expected in (("%", [ids[100]]), ("_", [ids[101]]), ("missing", [])):
        filtered = get(actor, q=q, page=2)
        assert [row["id"] for row in filtered["items"]] == expected
        assert filtered["page"] == 1 and filtered["counts"]["media"] == 103
    assert get(actor, q="example.test/post")["total"] == 103
    assert get(client(app, ADMIN))["total"] == 104
    assert get(client(app, OTHER))["total"] == 1
    for invalid in ({"section": "all"}, {"per_page": 51}, {"page": 0}, {"q": "x"*161}):
        assert actor.get(ROOT + "inbox", query_string=invalid).status_code == 400


def test_target_search_excludes_ineligible_profiles_and_filters_before_limit(app):
    actor = client(app)
    wanted, archived, revoked, suspended, foreign = insert(app,
        profile("special", name="Only%_one", updated_at=1), profile("old", status="archived"),
        profile("withdrawn", consent_status="revoked"), profile("disabled", SUSPENDED),
        profile("other", OTHER))
    insert(app, *[profile(f"candidate-{i}") for i in range(55)])
    recent = get(actor, "targets")
    assert len(recent["items"]) == 50 and recent["more"]
    found = get(actor, "targets", q="%_")
    assert [row["id"] for row in found["items"]] == [wanted] and not found["more"]
    item, = insert(app, media(name_hints_json=json.dumps([hint()])))
    for mid in (archived, revoked, suspended, foreign):
        assert post(actor, "assign", media_ids=[item], model_id=mid, confirmed=True).status_code == 403
    admin = client(app, ADMIN)
    assert get(admin, "targets", q="disabled")["items"] == []
    assert post(admin, "assign", media_ids=[item], model_id=suspended, confirmed=True).status_code == 403
    response = post(admin, "assign", media_ids=[item], model_id=foreign, confirmed=True, save_hints=False)
    assert response.status_code == 200
    assert response.get_json()["album_id"] is None and response.get_json()["evidence_added"] == 0
    with app.extensions["mm_session"]() as db:
        assert db.get(Media, item).model_id == foreign
        assert db.get(Media, item).owner_id == OWNER
        assert count(db, Evidence) == 0


def test_adoption_rejects_invalid_evidence_and_rolls_back_if_target_changed(app):
    actor = client(app)
    temporary, draft, public, revoked = insert(app,
        profile("temp", status="unassigned"), profile("draft"),
        profile("public", status="unassigned", visibility="public"),
        profile("revoked", status="unassigned", consent_status="revoked"))
    for mid, field, status, source, expected in (
        (draft, "name", "pending", SOURCE, 409), (public, "name", "pending", SOURCE, 409),
        (revoked, "name", "pending", SOURCE, 404), (temporary, "name", "rejected", SOURCE, 409),
        (temporary, "name", "approved", SOURCE, 409), (temporary, "bio", "pending", SOURCE, 404),
        (temporary, "name", "pending", "", 400),
    ):
        eid, = insert(app, Evidence(model_id=mid, actor_id=OWNER, value="Suggestion", field=field,
                                    status=status, source_url=source))
        assert post(actor, "adopt-name", evidence_id=eid, confirmed=True).status_code == expected
        with app.extensions["mm_session"]() as db:
            evidence = db.get(Evidence, eid)
            assert evidence.status == status and evidence.reviewed_at is None
            assert db.get(Model, mid).name != "Suggestion" and count(db, Audit) == 0


def test_comparison_and_claim_visibility_follows_consent_and_ownership(app):
    mid, = insert(app, profile(status="draft", adult_confirmed=True, consent_status="granted",
                               biometric_consent=True, consent_note="Synthetic consent"))
    reference, candidate, _ = insert(app,
        media(model_id=mid, path="synthetic-ref.jpg", sha256="1"*64, biometric_consent=True, rights_confirmed=True),
        media(model_id=mid, path="synthetic.jpg", sha256="2"*64, biometric_consent=True, rights_confirmed=True,
              face_score=0.51, review_state="similar_reference"),
        media(model_id=mid, biometric_consent=False, rights_confirmed=True, review_state="needs_review"))
    insert(app,
        FaceEnrollment(model_id=mid, actor_id=OWNER, media_id=reference, consent_note="Fixture permission"),
        Claim(model_id=mid, user_id=OTHER, evidence="Synthetic ownership claim"))
    owner, other, admin = (client(app, uid) for uid in (OWNER, OTHER, ADMIN))
    assert get(owner, section="claims")["total"] == 0
    assert get(other, section="claims")["total"] == get(admin, section="claims")["total"] == 1
    assert get(other, section="comparisons")["total"] == 0
    for viewer in (owner, admin):
        row, = get(viewer, section="comparisons")["items"]
        assert row["media_id"] == candidate and row["score"] == pytest.approx(0.51)
    with app.extensions["mm_session"].begin() as db:
        db.get(Model, mid).biometric_consent = False
    assert get(owner, section="comparisons")["total"] == 0


def test_simultaneous_assignment_creates_exactly_one_profile_and_album(app):
    item, = insert(app, media(name_hints_json=json.dumps([hint()])))
    start = Barrier(2)

    def assign(uid):
        actor = client(app, uid)
        start.wait(timeout=10)
        return post(actor, "assign", media_ids=[item], temporary=True, confirmed=True, album_title="Batch")

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(assign, (OWNER, ADMIN)))
    assert sorted(response.status_code for response in replies) == [200, 409]
    winner = next(reply.get_json() for reply in replies if reply.status_code == 200)
    with app.extensions["mm_session"]() as db:
        assert db.get(Media, item).model_id == winner["model_id"]
        assert db.get(Album, winner["album_id"]).model_id == winner["model_id"]
        assert all(count(db, table) == 1 for table in (Model, Album, AlbumItem, Evidence))
        assert db.scalar(select(func.count()).where(Audit.action == "review.assign")) == 1


def test_full_batch_preserves_conflicting_sources_and_prior_review(app):
    actor = client(app)
    mid, = insert(app, profile(name="Profile stays unchanged"))
    old, = insert(app, Evidence(model_id=mid, actor_id=OWNER, field="name", value="Prior",
                                source_url=SOURCE, status="rejected", reviewer_id=ADMIN))
    first = media(name_hints_json=json.dumps([hint("Prior"), hint("Example A"), hint("Example B")]))
    other_source = SOURCE + "/other"
    second = media(source_url=other_source,
                   name_hints_json=json.dumps([hint("Example A", "caption.model_label", other_source)]))
    ids = insert(app, first, second, *[media() for _ in range(48)])
    response = post(actor, "assign", media_ids=ids, model_id=mid, confirmed=True)
    assert response.status_code == 200
    result = response.get_json()
    assert result["assigned"] == 50 and result["evidence_added"] == 3
    assert result["name"] == "Profile stays unchanged"
    assert get(actor)["total"] == 0
    entries = get(actor, section="evidence")["items"]
    assert {(row["value"], row["source_url"]) for row in entries} == {
        ("Example A", SOURCE), ("Example B", SOURCE), ("Example A", SOURCE + "/other")}
    with app.extensions["mm_session"]() as db:
        assert db.get(Evidence, old).status == "rejected"
        assert count(db, Evidence) == 4


def test_conflicting_adoptions_approve_only_the_winner(app):
    mid, = insert(app, profile(status="unassigned"))
    first, second = insert(app, *[
        Evidence(model_id=mid, actor_id=OWNER, field="name", value=name, source_url=SOURCE)
        for name in ("Example A", "Example B")])
    start = Barrier(2)

    def adopt(eid):
        actor = client(app)
        start.wait(timeout=10)
        return post(actor, "adopt-name", evidence_id=eid, confirmed=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(adopt, (first, second)))
    assert sorted(response.status_code for response in replies) == [200, 409]
    winner = next(response.get_json() for response in replies if response.status_code == 200)
    with app.extensions["mm_session"]() as db:
        assert db.get(Model, mid).name == winner["name"]
        entries = db.scalars(select(Evidence).where(Evidence.model_id == mid)).all()
        assert [entry.value for entry in entries if entry.status == "approved"] == [winner["name"]]
        assert sum(entry.status == "pending" and entry.reviewer_id is None for entry in entries) == 1
        assert db.scalar(select(func.count()).where(Audit.action == "model.adopt_name")) == 1
