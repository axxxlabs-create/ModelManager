"""Black-box authentication, publication, and ownership regression tests.

Images are synthetic in-memory color blocks. No source-site requests or real
people's images are involved in this suite.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image
import pytest

from modelmanager import create_app


PASSWORD = "correct horse test battery staple"


class Actor:
    def __init__(self, app, client=None):
        self.client = client or app.test_client()
        self.user = None

    def get(self, path):
        return self.client.get("/api/v1" + path)

    def change(self, method, path, payload=None, *, csrf=True, headers=None, **kwargs):
        request_headers = dict(headers or {})
        if csrf:
            request_headers["X-CSRF-Token"] = self.get("/session").get_json()["csrf"]
        if payload is not None:
            kwargs["json"] = payload
        return self.client.open("/api/v1" + path, method=method, headers=request_headers, **kwargs)


def succeeded(response, status=200):
    assert response.status_code == status, response.get_json()
    return response.get_json()


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ("MM_DATABASE_URL", "MM_DATA_DIR", "MM_SECRET_KEY", "MM_TRUST_PROXY", "MM_COOKIE_SECURE"):
        monkeypatch.delenv(name, raising=False)
    return create_app({"TESTING": True, "DATA_DIR": str(tmp_path),
                       "INCLUDE_LEGACY": False, "DISABLE_RATE_LIMIT": True,
                       "REGISTRATION_OPEN": False})


def setup_admin(app):
    actor = Actor(app)
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    actor.user = succeeded(actor.change("POST", "/setup", {
        "token": token, "username": "administrator", "password": PASSWORD,
        "email": "administrator@example.test",
    }), 201)["user"]
    return actor


@pytest.fixture
def admin(app):
    return setup_admin(app)


def register(app, admin, username, role="model"):
    succeeded(admin.change("PATCH", "/admin/settings", {"registration_open": True}))
    actor = Actor(app)
    actor.user = succeeded(actor.change("POST", "/register", {
        "username": username, "password": PASSWORD, "role": role,
        "email": username + "@example.test",
    }), 201)["user"]
    return actor


def create_model(actor, name="Synthetic model", public=False):
    payload = {"name": name, "bio": "Synthetic test profile"}
    if public:
        payload.update(visibility="public", status="published", adult_confirmed=True,
                       consent_status="granted", consent_note="Synthetic enrollment permission")
    return succeeded(actor.change("POST", "/models", payload), 201)


def upload(actor, model_id=None, *, rights=True):
    stream = BytesIO()
    Image.new("RGB", (96, 64), (91, 42, 153)).save(stream, format="PNG")
    stream.seek(0)
    fields = {"file": (stream, "synthetic.png"), "title": "Synthetic private image"}
    if rights:
        fields["rights_confirmed"] = "1"
    if model_id is not None:
        fields["model_id"] = str(model_id)
    return actor.change("POST", "/media/upload", data=fields,
                        content_type="multipart/form-data")


def test_setup_requires_local_token_and_cannot_be_replayed(app):
    stranger = Actor(app)
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    public_session = succeeded(stranger.get("/session"))
    assert public_session["setup_required"] is True
    assert token not in str(public_session)
    wrong = stranger.change("POST", "/setup", {
        "token": "invalid token", "username": "takeover", "password": PASSWORD,
    })
    assert wrong.status_code == 403
    assert stranger.change("POST", "/register", {
        "username": "takeover", "password": PASSWORD, "role": "administrator",
    }).status_code == 403
    admin = setup_admin(app)
    assert admin.user["role"] == "administrator"
    assert not (Path(app.config["DATA_DIR"]) / "setup-token.txt").exists()
    replay = stranger.change("POST", "/setup", {
        "token": token, "username": "takeover", "password": PASSWORD,
    })
    assert replay.status_code == 409
    assert succeeded(stranger.get("/session"))["setup_required"] is False


def test_user_registration_cannot_create_or_promote_administrators(app, admin):
    user = register(app, admin, "ordinary", "user")
    attempted = Actor(app).change("POST", "/register", {
        "username": "pretend_admin", "password": PASSWORD, "role": "administrator",
    })
    assert attempted.status_code == 400
    assert user.get("/admin/users").status_code == 403
    assert user.change("PATCH", f"/admin/users/{user.user['id']}", {"role": "administrator"}).status_code == 403
    assert user.change("POST", "/models", {"name": "Unauthorized biography"}).status_code == 403
    # Extra account keys cannot silently grant privileges.
    succeeded(user.change("PATCH", "/account", {"display_name": "Ordinary", "role": "administrator"}))
    assert succeeded(user.get("/session"))["user"]["role"] == "user"


def test_model_owner_controls_only_their_bio_and_media(app, admin):
    owner = register(app, admin, "owner")
    outsider = register(app, admin, "outsider")
    model = create_model(owner)
    mid = model["id"]
    media = succeeded(upload(owner, mid), 201)
    assert outsider.get(f"/models/{mid}").status_code == 404
    assert outsider.change("PATCH", f"/models/{mid}", {"bio": "tampered"}).status_code == 403
    assert owner.change("PATCH", f"/models/{mid}", {"owner_id": outsider.user["id"]}).status_code == 403
    assert upload(outsider, mid).status_code == 403
    assert outsider.change("PATCH", f"/media/{media['id']}", {"title": "tampered"}).status_code == 403
    assert outsider.get("/media").get_json()["total"] == 0
    assert succeeded(admin.get(f"/models/{mid}"))["owner_id"] == owner.user["id"]


def test_private_media_and_thumbnails_are_protected_and_not_exported(app, admin):
    owner = register(app, admin, "owner")
    outsider = register(app, admin, "outsider", "user")
    media = succeeded(upload(owner), 201)
    anonymous = Actor(app)
    for viewer in (anonymous, outsider):
        for suffix in ("", "/file", "/thumbnail"):
            response = viewer.get(f"/media/{media['id']}" + suffix)
            assert response.status_code == 404
            assert response.is_json
    for suffix in ("/file", "/thumbnail"):
        response = owner.get(f"/media/{media['id']}" + suffix)
        assert response.status_code == 200
        assert response.content_type == "image/jpeg"
        assert "no-store" in response.headers["Cache-Control"]
    exported = succeeded(outsider.get("/account/export"))
    assert exported["media"] == []
    assert "password_hash" not in str(exported)
    assert "mm_session_secret" not in str(exported)


def test_public_album_cannot_disclose_private_or_foreign_media(app, admin):
    owner = register(app, admin, "owner")
    outsider = register(app, admin, "outsider")
    private_media = succeeded(upload(owner), 201)
    public_album = succeeded(owner.change("POST", "/albums", {
        "title": "Public shell", "visibility": "public",
    }), 201)
    succeeded(owner.change("POST", f"/albums/{public_album['id']}/items", {"media_ids": [private_media["id"]]}))
    anonymous = Actor(app)
    public = succeeded(anonymous.get(f"/albums/{public_album['id']}"))
    assert public["media"] == []
    assert public["album"]["media_count"] == 0
    foreign_album = succeeded(outsider.change("POST", "/albums", {"title": "Foreign"}), 201)
    denied = outsider.change("POST", f"/albums/{foreign_album['id']}/items", {"media_ids": [private_media["id"]]})
    assert denied.status_code == 403
    assert succeeded(outsider.get(f"/albums/{foreign_album['id']}"))["media"] == []


def test_publication_requires_permissions_and_revocation_hides_bytes(app, admin):
    owner = register(app, admin, "owner")
    model = create_model(owner)
    mid = model["id"]
    assert upload(owner, mid, rights=False).status_code == 400
    media = succeeded(upload(owner, mid), 201)
    assert owner.change("PATCH", f"/models/{mid}", {"visibility": "public", "status": "published"}).status_code == 400
    assert owner.change("PATCH", f"/media/{media['id']}", {"visibility": "public"}).status_code == 400
    succeeded(owner.change("PATCH", f"/models/{mid}", {
        "visibility": "public", "status": "published", "consent_status": "granted",
        "consent_note": "Synthetic model permission", "adult_confirmed": True,
    }))
    denied_publication = owner.change("PATCH", f"/media/{media['id']}", {"rights_confirmed": False, "visibility": "public"})
    assert denied_publication.status_code in (200, 400)
    if denied_publication.status_code == 200:
        assert denied_publication.get_json()["visibility"] == "private"
    succeeded(owner.change("PATCH", f"/media/{media['id']}", {"rights_confirmed": True, "visibility": "public"}))
    anonymous = Actor(app)
    assert anonymous.get(f"/models/{mid}").status_code == 200
    assert anonymous.get(f"/media/{media['id']}/file").status_code == 200
    # Withdrawing consent must work on a currently public profile in one action.
    revoked = owner.change("PATCH", f"/models/{mid}", {"consent_status": "revoked"})
    succeeded(revoked)
    assert anonymous.get(f"/models/{mid}").status_code == 404
    assert anonymous.get(f"/media/{media['id']}/file").status_code == 404


def test_logout_and_admin_suspension_invalidate_existing_sessions(app, admin):
    owner = register(app, admin, "owner")
    another = Actor(app)
    succeeded(another.change("POST", "/login", {"username": "owner", "password": PASSWORD}))
    succeeded(owner.change("POST", "/logout", {}))
    assert owner.get("/dashboard").status_code == 401
    assert another.get("/dashboard").status_code == 401
    succeeded(owner.change("POST", "/login", {"username": "owner", "password": PASSWORD}))
    succeeded(admin.change("PATCH", f"/admin/users/{owner.user['id']}", {"status": "suspended"}))
    assert owner.get("/dashboard").status_code == 401
    assert owner.change("POST", "/login", {"username": "owner", "password": PASSWORD}).status_code == 401
    assert admin.change("PATCH", f"/admin/users/{admin.user['id']}", {"role": "user"}).status_code == 409


def test_suspending_owner_removes_their_public_content(app, admin):
    owner = register(app, admin, "owner")
    model = create_model(owner, public=True)
    media = succeeded(upload(owner, model["id"]), 201)
    succeeded(owner.change("PATCH", f"/media/{media['id']}", {"visibility": "public"}))
    anonymous = Actor(app)
    assert anonymous.get(f"/media/{media['id']}/thumbnail").status_code == 200
    succeeded(admin.change("PATCH", f"/admin/users/{owner.user['id']}", {"status": "suspended"}))
    assert anonymous.get(f"/models/{model['id']}").status_code == 404
    assert anonymous.get(f"/media/{media['id']}/thumbnail").status_code == 404
    assert succeeded(anonymous.get("/models"))["total"] == 0


def test_csrf_origin_and_session_rotation_are_enforced(app, admin):
    owner = register(app, admin, "owner")
    assert owner.change("POST", "/models", {"name": "CSRF"}, csrf=False).status_code == 403
    assert owner.change("POST", "/models", {"name": "CSRF"}, headers={"Origin": "https://attacker.example"}).status_code == 403
    old_token = owner.get("/session").get_json()["csrf"]
    response = succeeded(owner.change("PATCH", "/account", {
        "current_password": PASSWORD, "new_password": "a different test-only password",
    }))
    assert response["csrf"] != old_token
    stale = owner.client.post("/api/v1/models", json={"name": "Stale"}, headers={"X-CSRF-Token": old_token})
    assert stale.status_code == 403
    assert succeeded(owner.get("/models"))["total"] == 0


def test_claim_requires_admin_decision_and_transfers_bio_control(app, admin):
    original = register(app, admin, "original")
    claimant = register(app, admin, "claimant")
    model = create_model(original, public=True)
    claim = succeeded(claimant.change("POST", f"/models/{model['id']}/claims", {"evidence": "Synthetic ownership evidence"}), 201)
    assert claimant.change("PATCH", f"/models/{model['id']}", {"bio": "too soon"}).status_code == 403
    assert claimant.change("PATCH", f"/admin/claims/{claim['id']}", {"status": "approved"}).status_code == 403
    succeeded(admin.change("PATCH", f"/admin/claims/{claim['id']}", {"status": "approved"}))
    succeeded(claimant.change("PATCH", f"/models/{model['id']}", {"bio": "Claim approved"}))
    assert original.change("PATCH", f"/models/{model['id']}", {"bio": "Former owner"}).status_code == 403
    assert admin.change("PATCH", f"/admin/claims/{claim['id']}", {"status": "approved"}).status_code == 409


def test_collection_crawl_and_jobs_enforce_authorization(app, admin):
    owner = register(app, admin, "owner", "user")
    outsider = register(app, admin, "outsider", "user")
    assert owner.change("POST", "/integrations/telegram/collect", {"rights_confirmed": True}).status_code == 403
    assert owner.change("POST", "/imports", {"urls": ["https://example.com"], "mode": "crawl", "rights_confirmed": True}).status_code == 403
    media = succeeded(upload(owner), 201)
    job_result = succeeded(owner.change("POST", f"/media/{media['id']}/enhance", {"scale": 2}), 202)
    job = job_result["job"]
    assert succeeded(outsider.get("/jobs"))["total"] == 0
    assert outsider.change("POST", f"/jobs/{job['id']}/cancel", {}).status_code == 403
    assert owner.change("POST", f"/jobs/{job['id']}/retry", {}).status_code == 409
    succeeded(owner.change("POST", f"/jobs/{job['id']}/cancel", {}))
    succeeded(owner.change("POST", f"/jobs/{job['id']}/retry", {}))


@pytest.mark.parametrize("payload", [[], "text", None])
def test_non_object_json_is_rejected_without_mutation(app, admin, payload):
    csrf = admin.get("/session").get_json()["csrf"]
    response = admin.client.post("/api/v1/models", json=payload, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 400
    assert succeeded(admin.get("/models"))["total"] == 0


@pytest.mark.parametrize("endpoint", ["/comments", "/reports"])
def test_malformed_target_type_is_validation_error_not_server_error(app, admin, endpoint):
    response = admin.change("POST", endpoint, {
        "target_type": ["media"], "target_id": 1, "body": "text", "reason": "reason",
    })
    assert response.status_code == 400
    assert response.is_json


@pytest.mark.parametrize("query", ["page=0", "page=-1", "per_page=101", "per_page=garbage"])
def test_list_limits_reject_invalid_values(app, query):
    response = Actor(app).get("/models?" + query)
    assert response.status_code == 400


@pytest.mark.parametrize("path", [
    "/models/999999999999999999999999999999",
    "/media/999999999999999999999999999999/file",
    "/albums/999999999999999999999999999999",
])
def test_oversized_route_ids_are_rejected_without_database_overflow(app, path):
    assert Actor(app).get(path).status_code in (400, 404)


def test_oversized_json_and_active_file_content_are_rejected(app, admin):
    too_large = admin.change("POST", "/models", {"name": "Oversize", "bio": "x" * (257 * 1024)})
    assert too_large.status_code == 413
    bad_image = admin.change("POST", "/media/upload", data={
        "file": (BytesIO(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'), "payload.svg"),
        "rights_confirmed": "1",
    }, content_type="multipart/form-data")
    assert bad_image.status_code == 415
    assert succeeded(admin.get("/media"))["total"] == 0


def test_face_checks_require_explicit_model_and_media_consent(app, admin):
    model = create_model(admin)
    media = succeeded(upload(admin, model["id"]), 201)
    denied = admin.change("POST", f"/models/{model['id']}/face-enroll", {
        "media_id": media["id"], "consent_note": "Synthetic record",
    })
    assert denied.status_code in (400, 403, 409)
    denied_media = admin.change("PATCH", f"/media/{media['id']}", {"biometric_consent": True})
    assert denied_media.status_code == 400
