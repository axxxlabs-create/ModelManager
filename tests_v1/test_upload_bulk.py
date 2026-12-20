"""Upload quotas and repeat folder selections, using temporary SQLite and synthetic pixels."""
from io import BytesIO

from PIL import Image
import pytest

from modelmanager import create_app
from tests_v1.test_api_security import Actor, create_model, register, setup_admin, succeeded


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("modelmanager.load_environment", lambda: None)
    app = create_app({"TESTING": True, "INCLUDE_LEGACY": False, "DATA_DIR": str(tmp_path),
                      "DATABASE_URL": f"sqlite:///{tmp_path}/uploads.sqlite3",
                      "SESSION_COOKIE_SECURE": False, "DISABLE_RATE_LIMIT": False})
    try:
        yield app, setup_admin(app)
    finally:
        app.extensions["mm_engine"].dispose()


def picture(color="blue", compression=6):
    stream = BytesIO()
    Image.new("RGB", (32, 32), color).save(stream, "PNG", compress_level=compression)
    return stream.getvalue()


def send(actor, *, raw=None, name="same.png", token=None, **fields):
    data = {"file": (BytesIO(picture() if raw is None else raw), name),
            "rights_confirmed": "1", **fields}
    headers = {"X-Upload-ID": token} if token else {}
    return actor.change("POST", "/media/upload", data=data, headers=headers)


@pytest.mark.parametrize("role,maximum,window", [
    ("administrator", 240, 60), ("model", 120, 3600), ("user", 120, 3600),
])
def test_account_window_includes_rejections_and_resets_on_boundary(
        workspace, monkeypatch, role, maximum, window):
    app, admin = workspace
    actor = admin if role == "administrator" else register(app, admin, "nonadmin", role)
    other = register(app, admin, "other")
    start = now = 1_800_000_000
    monkeypatch.setattr("modelmanager.auth.now", lambda: now)
    assert send(Actor(app)).status_code == 401
    assert actor.change("POST", "/media/upload", csrf=False).status_code == 403

    # Exercise real rejected POSTs without waiting for time to elapse or relying
    # on an internal rate-limit key. The last permitted request must still save.
    headers = {"X-CSRF-Token": actor.get("/session").json["csrf"]}
    for _ in range(maximum - 1):
        assert actor.client.post("/api/v1/media/upload", headers=headers, data={
            "file": (BytesIO(b"<html>Unavailable</html>"), "page.jpg"), "rights_confirmed": "1"
        }).status_code == 415
    assert send(actor).status_code == 201
    assert send(other).status_code == 201  # Same endpoint, client IP and pixels.

    for elapsed in (0, 7, window - 1):
        now = start + elapsed
        response = send(actor)
        assert response.status_code == 429
        assert response.json["retry_after"] == window - elapsed
        assert response.headers["Retry-After"] == str(window - elapsed)
    now = start + window
    assert send(actor).status_code == 201
    assert send(actor).status_code == 201


def test_reselection_matches_normalized_bytes_and_preserves_edits(workspace):
    _, actor = workspace
    model = create_model(actor)["id"]
    raw = picture(compression=0)
    repacked = picture(compression=9)
    assert raw != repacked
    saved = succeeded(send(actor, raw=raw, model_id=model, token="a" * 32), 201)
    path = f"/media/{saved['id']}"
    succeeded(actor.change("PATCH", path, {"title": "Edited caption"}))
    found = succeeded(send(actor, raw=repacked, name="copy.png", model_id=model,
                           skip_existing="1", token="b" * 32))
    assert found["already_saved"] is True and found["id"] == saved["id"]
    assert found["title"] == "Edited caption"
    assert actor.get("/media").json["total"] == 1

    # Matching filenames alone must never suppress different content.
    changed = succeeded(send(actor, raw=picture("red"), model_id=model, skip_existing="1"), 201)
    assert changed["id"] != saved["id"]
    # Existing clients can still intentionally save another item.
    assert send(actor, model_id=model).status_code == 201
    assert send(actor, model_id=model, skip_existing="0").status_code == 201
    assert send(actor, model_id=model, skip_existing="maybe").status_code == 400


def test_reselection_scope_and_permissions(workspace):
    app, admin = workspace
    owner = register(app, admin, "manager")
    model = succeeded(owner.change("POST", "/models", {
        "name": "Private fixture", "adult_confirmed": True, "consent_status": "granted",
        "consent_note": "Synthetic test only", "biometric_consent": True,
    }), 201)["id"]
    other = create_model(owner, "Another fixture")["id"]
    fields = {"model_id": model, "skip_existing": "1"}
    first = succeeded(send(owner, **fields), 201)
    assert send(owner, **fields, rights_confirmed="0").status_code == 400
    assert send(owner, model_id=other, skip_existing="1").status_code == 201
    assert send(owner, skip_existing="1").status_code == 201
    assert send(admin, **fields).status_code == 201  # Same model, different uploader.
    for variant in ({"source_platform": "instagram"}, {"biometric_consent": "1"}):
        additional = succeeded(send(owner, **fields, **variant), 201)
        assert succeeded(send(owner, **fields, **variant))["id"] == additional["id"]
    assert succeeded(send(owner, **fields))["id"] == first["id"]

    path = f"/media/{first['id']}"
    succeeded(owner.change("PATCH", path, {"rights_confirmed": False}))
    replacement = succeeded(send(owner, **fields), 201)
    succeeded(owner.change("DELETE", f"/media/{replacement['id']}"))
    assert send(owner, **fields).status_code == 201


def test_existing_upload_id_conflicts_take_priority_over_skip(workspace):
    _, actor = workspace
    fields = {"token": "f" * 32, "skip_existing": "1"}
    first = succeeded(send(actor, **fields), 201)
    assert succeeded(send(actor, **fields))["id"] == first["id"]
    assert send(actor, raw=picture("red")).status_code == 201
    # A separate row does match the red image. This ID still belongs to blue.
    assert send(actor, raw=picture("red"), **fields).status_code == 409
    assert send(actor, title="Unexpected edit", **fields).status_code == 409
    assert send(actor, source_platform="instagram", **fields).status_code == 409
    assert actor.get("/media").json["total"] == 2
