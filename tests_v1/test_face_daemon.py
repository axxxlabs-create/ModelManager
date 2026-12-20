"""End-to-end daemon policy with synthetic images and deterministic fake inference."""
import json
from io import BytesIO
from threading import Event

from flask import abort
import pytest
from sqlalchemy import select

from modelmanager import face_daemon as daemon, faces
from modelmanager.db import set_setting
from modelmanager.models import Audit, FaceEnrollment, Media, Model, User, now
from tests_v1.test_jobs_workflows import change, image_bytes, upload, workspace


class Engine:
    def __init__(self, hook=None):
        self.hook, self.calls = hook, []
        self.ok = True

    def current(self):
        return self.ok

    def vector(self, media):
        self.calls.append(media.id)
        if self.hook:
            self.hook(media.id)
        return media.id


def add(client, mid, token=None, opt=True):
    data = dict(file=(BytesIO(image_bytes()), "fixture.png"), rights_confirmed="1")
    if mid:
        data["model_id"] = str(mid)
    if opt:
        data["biometric_consent"] = "1"
    headers = {"X-CSRF-Token": client.get("/api/v1/session").json["csrf"]}
    if token:
        headers["X-Upload-ID"] = token
    return client.post("/api/v1/media/upload", data=data, headers=headers)


def profile(client):
    return change(client, "POST", "/models", {"name": "Synthetic", "adult_confirmed": True,
          "consent_status": "granted", "biometric_consent": True, "consent_note": "Test projection"}).json["id"]


def enroll(client, mid, rid):
    return change(client, "POST", f"/models/{mid}/face-enroll", {"media_id": rid, "consent_note": "Synthetic"})


@pytest.fixture
def enrolled(workspace, monkeypatch):
    app, client = workspace
    monkeypatch.setattr(faces, "face_vector", lambda media: media.id)
    monkeypatch.setattr(faces, "cosine", lambda target, ref: .71)
    mid = profile(client)
    rid, cid = [add(client, mid).json["id"] for _ in range(2)]
    assert enroll(client, mid, rid).status_code == 201
    return app.extensions["mm_session"], client, mid, rid, cid


def stats(client):
    resp = client.get("/api/v1/face-daemon")
    assert resp.status_code == 200, resp.json
    return resp.json


def test_incremental_batch_and_cached_samples(enrolled, monkeypatch):
    factory, client, mid, ref, cid = enrolled
    low, blank = [add(client, mid).json["id"] for _ in range(2)]
    upload(client)
    add(client, mid, opt=False)
    assert stats(client)["pending"] == 3

    def hook(media):
        if media == blank:
            abort(422, "No face")

    engine = Engine(hook)
    monkeypatch.setattr(faces, "cosine", lambda target, ref: .11 if target == low else .71)
    assert daemon.scan_batch(factory, engine, Event()) == (0, 3)
    assert daemon.scan_batch(factory, Engine(), Event()) == (0, 0)
    assert engine.calls == [ref, cid, low, blank]
    result = stats(client)
    assert [result[key] for key in ("eligible", "compared", "review", "pending", "failed")] == [3, 1, 2, 0, 0]
    with factory() as db:
        assert db.get(Media, ref).face_score is None
        assert db.get(Media, cid).face_score == .71
        assert db.get(Media, low).face_score == .11
        assert db.get(Media, blank).face_score is None
        assert db.get(Media, blank).review_state == "needs_review"
        assert db.get(Media, cid).visibility == "private"
        assert db.get(Model, mid).name == "Synthetic"
        assert len(db.scalars(select(Audit).where(Audit.action == "face.auto_check")).all()) == 3
    items = client.get("/api/v1/review/inbox?section=comparisons").json["items"]
    assert {r["media_id"] for r in items} == {cid, blank, low}


@pytest.mark.parametrize("which", ["rights", "ref", "photo", "adult", "model", "enrollment", "status", "unassigned",
                                  "temporary", "owner", "no_path", "video", "no_note"])
def test_ineligible_never_reaches_engine(enrolled, which):
    factory, client, mid, ref, cid = enrolled
    with factory.begin() as db:
        m, r, c = db.get(Model, mid), db.get(Media, ref), db.get(Media, cid)
        if which == "rights": c.rights_confirmed = False
        if which == "ref": r.biometric_consent = False
        if which == "photo": c.biometric_consent = False
        if which == "adult": m.adult_confirmed = False
        if which == "model": m.consent_status = "revoked"
        if which == "enrollment": db.delete(db.scalar(select(FaceEnrollment)))
        if which == "status": r.status = "deleted"
        if which == "unassigned": c.model_id = None
        if which == "temporary": m.status = "unassigned"
        if which == "owner": db.get(User, m.owner_id).status = "suspended"
        if which == "no_path": c.path = None
        if which == "video": c.kind = "video"
        if which == "no_note": m.consent_note = "   "
    engine = Engine()
    assert daemon.scan_batch(factory, engine, Event()) == (0, 0)
    assert not engine.calls


@pytest.mark.parametrize("mutation", ["model", "sample", "photo", "reassign", "pause", "stop", "reference_set", "manual"])
def test_recheck_before_commit(enrolled, mutation):
    factory, client, mid, ref, cid = enrolled
    stop = Event()
    def mutate(image):
        if image != cid:
            return
        if mutation == "stop":
            stop.set()
        elif mutation == "reference_set":
            assert enroll(client, mid, add(client, mid).json["id"]).status_code == 201
        elif mutation == "manual":
            with factory.begin() as db:
                m = db.get(Media, cid)
                m.face_score, m.review_state = 0.1, "needs_review"
        else:
            requests = {
                "model": ("DELETE", f"/models/{mid}/face-enroll", {}),
                "sample": ("PATCH", f"/media/{ref}", {"biometric_consent": False}),
                "photo": ("PATCH", f"/media/{cid}", {"rights_confirmed": False}),
                "reassign": ("PATCH", f"/media/{cid}", {"model_id": None}),
                "pause": ("POST", "/face-daemon", {"paused": True})}
            assert change(client, *requests[mutation]).status_code == 200
    assert daemon.scan_batch(factory, Engine(mutate), stop) == (0, 0)
    with factory() as db:
        assert db.get(Media, cid).face_score == (.1 if mutation == "manual" else None)
        assert db.scalar(select(Audit).where(Audit.action == "face.auto_check")) is None


def test_withdraw_during_sample_does_not_open_candidate(enrolled):
    factory, client, mid, ref, cid = enrolled
    def withdraw(_):
        assert change(client, "DELETE", f"/models/{mid}/face-enroll").status_code == 200
    engine = Engine(withdraw)
    assert daemon.scan_batch(factory, engine, Event()) == (0, 0)
    assert engine.calls == [ref]


def test_source_failure_retry_then_manual_recovery(enrolled, caplog):
    factory, client, mid, ref, cid = enrolled
    good = add(client, mid).json["id"]
    def fail(item):
        if item == cid:
            raise OSError("never-log-private-input")
    engine = Engine(fail)
    assert daemon.scan_batch(factory, engine, Event())[1] == 2
    assert daemon.scan_batch(factory, engine, Event())[1] == 0
    with factory.begin() as db:
        db.get(Media, cid).updated_at = now() - 301
        assert db.get(Media, good).face_score == .71
    assert daemon.scan_batch(factory, engine, Event())[1] == 1
    assert stats(client)["failed"] == 1 and stats(client)["pending"] == 0
    assert "never-log-private-input" not in caplog.text
    assert change(client, "POST", "/face-daemon", {"retry_failed": True}).json["pending"] == 1
    assert daemon.scan_batch(factory, Engine(), Event())[1] == 1
    assert stats(client)["compared"] == 2


def test_stale_engine_fails_closed(enrolled):
    factory, _, _, ref, cid = enrolled
    engine = Engine()
    engine.hook = lambda item: setattr(engine, "ok", item != cid)
    with pytest.raises(daemon.SetupError):
        daemon.scan_batch(factory, engine, Event())
    with factory() as db:
        assert db.get(Media, cid).review_state == "assigned"


def test_reference_add_remove_reset(enrolled):
    factory, client, mid, ref, cid = enrolled
    extra = add(client, mid).json["id"]
    assert daemon.scan_batch(factory, Engine(), Event())[1] == 2
    assert enroll(client, mid, extra).status_code == 201
    assert stats(client)["pending"] == 1
    engine = Engine()
    assert daemon.scan_batch(factory, engine, Event())[1] == 1
    assert engine.calls == [ref, extra, cid]
    assert change(client, "DELETE", f"/media/{extra}").status_code == 200
    assert stats(client)["pending"] == 1
    assert change(client, "DELETE", f"/models/{mid}/face-enroll").status_code == 200
    assert stats(client)["eligible"] == 0


def test_upload_opt_in_and_idempotency(enrolled):
    _, client, mid, ref, cid = enrolled
    assert add(client, None).status_code == 400
    other = change(client, "POST", "/models", {"name": "Unknown"}).json["id"]
    assert add(client, other).status_code == 400
    assert add(client, mid, opt=False).json["biometric_consent"] is False
    token = "a" * 32
    saved = add(client, mid, token)
    assert saved.status_code == 201 and saved.json["biometric_consent"]
    assert add(client, mid, token).status_code == 200
    assert change(client, "PATCH", f"/media/{saved.json['id']}", {"biometric_consent": False}).status_code == 200
    assert add(client, mid, token).status_code == 409
    assert client.get(f"/api/v1/models/{mid}").json["reference_ids"] == [ref]
    base = f"/api/v1/media?model_id={mid}&biometric_consent=1&reference="
    assert [x["id"] for x in client.get(base + "0").json["items"]] == [cid]
    assert [x["id"] for x in client.get(base + "1").json["items"]] == [ref]
    assert change(client, "POST", f"/models/{mid}/face-check", {"media_ids": [ref]}).status_code == 400


def test_controls_require_admin_and_csrf(workspace, enrolled):
    app, client = workspace
    factory, _, mid, _, _ = enrolled
    route = "/api/v1/face-daemon"
    assert app.test_client().get(route).status_code == 401
    assert client.post(route, json={"paused": True}).status_code == 403
    for payload in ({"paused": "true"}, {}, {"retry_failed": False}, {"paused": True, "retry_failed": True}):
        assert change(client, "POST", "/face-daemon", payload).status_code == 400
    daemon._record(factory, "idle")
    assert stats(client)["running"]
    assert change(client, "POST", "/face-daemon", {"paused": True}).json["paused"]
    assert daemon.scan_batch(factory, Engine(), Event()) == (0, 0)
    assert not change(client, "POST", "/face-daemon", {"paused": False}).json["paused"]
    with factory.begin() as db:
        set_setting(db, daemon.HEARTBEAT, json.dumps({"state":"idle", "heartbeat":now()-200}))
        db.add(User(username="normal", password_hash="unused"))
        db.flush()
        uid = db.scalar(select(User.id).where(User.username == "normal"))
    assert not stats(client)["running"]
    other = app.test_client()
    with other.session_transaction() as session:
        session["mm_uid"], session["mm_sv"] = uid, 1
    assert other.get(route).status_code == 403
    assert change(other, "POST", "/face-daemon", {"paused": True}).status_code == 403
    assert other.get(f"/api/v1/media?biometric_consent=1&model_id={mid}").status_code == 403


def test_serve_once_paginates_and_resumes(enrolled, workspace, monkeypatch):
    app, client = workspace
    _, _, mid, ref, cid = enrolled
    ids = [cid] + [add(client, mid).json["id"] for _ in range(9)]
    engine = Engine()
    monkeypatch.setattr(daemon, "create_app", lambda config: app)
    monkeypatch.setattr(faces, "FaceEngine", lambda: engine)
    monkeypatch.setenv("MM_DATA_DIR", app.config["DATA_DIR"])
    ready = []
    for _ in range(2):
        daemon.serve(Event(), lambda: ready.append(True), once=True)
    assert len(ready) == 2
    assert [item for item in engine.calls if item != ref] == ids
    assert engine.calls.count(ref) == 2
    assert not stats(client)["running"] and stats(client)["compared"] == len(ids)


@pytest.mark.parametrize("during", [False, True])
def test_manual_queue_cannot_score_a_new_reference(workspace, enrolled, monkeypatch, during):
    from modelmanager.jobs import run_once
    from modelmanager.models import Job
    app, client = workspace
    factory, client, mid, rid, cid = enrolled
    monkeypatch.setattr(faces, "engine_status", lambda: {"available": True})
    resp = change(client, "POST", f"/models/{mid}/face-check", {"media_ids": [cid]})
    assert resp.status_code == 202
    if during:
        extra = add(client, mid).json["id"]
        def cosine(target, sample):
            assert enroll(client, mid, extra).status_code == 201
            return .95
        monkeypatch.setattr(faces, "cosine", cosine)
    else:
        assert enroll(client, mid, cid).status_code == 201
    assert run_once(app)
    with factory() as db:
        assert db.scalar(select(Job)).status == "cancelled"
        assert db.get(Media, cid).face_score is None


def test_service_rejects_missing_database_before_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("MM_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MM_DATABASE_URL", raising=False)
    with pytest.raises(daemon.SetupError, match="initialized"):
        daemon.serve(Event(), lambda: pytest.fail("not ready"), once=True)
    assert not (tmp_path / "imagespider.sqlite3").exists()


def test_withdrawal_clears_result_committed_after_edit_form_load(enrolled, monkeypatch):
    from modelmanager import api
    factory, client, mid, ref, cid = enrolled
    original = api.get_object
    ran = []
    def interleave(*args, **kwargs):
        obj = original(*args, **kwargs)
        if isinstance(obj, Media) and obj.id == cid and not ran:
            ran.append(daemon.scan_batch(factory, Engine(), Event()))
        return obj
    monkeypatch.setattr(api, "get_object", interleave)
    response = change(client, "PATCH", f"/media/{cid}", {"biometric_consent": False})
    assert response.status_code == 200 and ran == [(0, 1)]
    with factory() as db:
        media = db.get(Media, cid)
        assert not media.biometric_consent and media.face_score is None and media.review_state == "assigned"


def test_legacy_opt_in_binds_the_reviewed_file(workspace, enrolled, tmp_path):
    app, client = workspace
    factory, _, mid, ref, cid = enrolled
    source = tmp_path / "example-legacy.png"
    source.write_bytes(image_bytes())
    with factory.begin() as db:
        obj = db.get(Media, cid)
        obj.path, obj.legacy_key, obj.sha256 = str(source), "images:100", None
    assert stats(client)["eligible"] == 0
    assert change(client, "PATCH", f"/media/{cid}", {"biometric_consent": True}).status_code == 200
    assert stats(client)["eligible"] == 1
    with factory() as db, app.app_context():
        obj = db.get(Media, cid)
        assert obj.sha256 == faces.consent_digest(obj)
        source.write_bytes(b"changed")
        assert obj.sha256 != faces.consent_digest(obj)
