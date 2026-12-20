"""Independent privacy, storage and schema regressions for the integrated CMS."""
from __future__ import annotations

import errno
import io
from pathlib import Path
import sqlite3

from PIL import Image
import pytest
from sqlalchemy import select
from sqlalchemy.dialects.mysql import dialect as mysql_dialect
from sqlalchemy.dialects.mysql.mariadb import MariaDBDialect
from sqlalchemy.schema import CreateIndex, CreateTable
from werkzeug.exceptions import HTTPException

from modelmanager import create_app
from modelmanager.auth import password_hash
from modelmanager.db import backup_sqlite, set_setting
from modelmanager.media import image_data, permitted_path
from modelmanager.models import Audit, Base, FaceEnrollment, Media, Model, User


@pytest.fixture
def storage_app(tmp_path):
    app = create_app({"TESTING": True, "INCLUDE_LEGACY": False, "IMPORT_LEGACY_ACCOUNTS": False,
                      "DATA_DIR": str(tmp_path / "data"), "SECRET_KEY": "storage-regression-secret-key-32-chars",
                      "DISABLE_RATE_LIMIT": True})
    with app.extensions["mm_session"].begin() as db:
        encoded = password_hash("test-password-12345")
        people = [User(username=name, display_name=name, role=role, password_hash=encoded)
                  for name, role in [("administrator", "administrator"), ("owner", "model"), ("outsider", "model")]]
        db.add_all(people)
        db.flush()
        app.config["TEST_IDENTITIES"] = {u.username: u.id for u in people}
        set_setting(db, "setup_complete", "true")
    yield app
    app.extensions["mm_engine"].dispose()


def client_for(app, username=None):
    client = app.test_client()
    if username:
        with client.session_transaction() as session:
            session["mm_uid"] = app.config["TEST_IDENTITIES"][username]
            session["mm_sv"] = 1
            session["mm_csrf"] = "storage-test-csrf"
    return client


def mutate(client, method, path, payload=None, data=None, headers=None):
    arguments = {"headers": {"X-CSRF-Token": "storage-test-csrf", **(headers or {})}}
    if data is not None:
        arguments["data"] = data
    else:
        arguments["json"] = payload or {}
    return client.open("/api/v1" + path, method=method, **arguments)


def sample_image(alpha=False, exif=False):
    output = io.BytesIO()
    image = Image.new("RGBA" if alpha else "RGB", (24, 16), (200, 120, 70, 128) if alpha else (200, 120, 70))
    metadata = Image.Exif()
    if exif:
        metadata[315] = "PRIVATE-TEST-ARTIST"
        metadata[270] = "PRIVATE-TEST-DESCRIPTION"
        metadata[274] = 6
    image.save(output, format="PNG" if alpha else "JPEG", exif=metadata)
    return output.getvalue()


def upload(client, *, model_id=None, title="Example", raw=None, name="photo.jpg", headers=None, rights="1"):
    data = {"file": (io.BytesIO(sample_image() if raw is None else raw), name), "rights_confirmed": rights, "title": title}
    if model_id:
        data["model_id"] = str(model_id)
    return mutate(client, "POST", "/media/upload", data=data, headers=headers)


def model_create(client, **fields):
    response = mutate(client, "POST", "/models", {"name": "Example Model", **fields})
    assert response.status_code == 201, response.get_json()
    return response.get_json()


@pytest.mark.parametrize("alpha", [False, True])
def test_normalized_upload_removes_exif_from_persisted_image(storage_app, alpha):
    with storage_app.app_context():
        raw, mime, extension, width, height, _hash = image_data(sample_image(alpha=alpha, exif=True))
    assert (width, height) == (16, 24), "EXIF rotation must be applied before deleting metadata"
    with Image.open(io.BytesIO(raw)) as normalized:
        assert not dict(normalized.getexif()), "Normalized stored files must not retain private EXIF"
        assert b"PRIVATE-TEST" not in raw


def test_upload_rejects_svg_and_malformed_content(storage_app):
    owner = client_for(storage_app, "owner")
    for filename, raw in [("image.jpg", b"not an image"), ("active.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')]:
        response = upload(owner, raw=raw, name=filename)
        assert response.status_code == 415
    with storage_app.extensions["mm_session"]() as db:
        assert db.scalar(select(Media.id)) is None


def test_upload_retry_recovers_one_committed_record_and_one_audit(storage_app):
    owner = client_for(storage_app, "owner")
    model_id = model_create(owner)["id"]
    headers = {"X-Upload-ID": "0123456789abcdef" * 2}
    first = upload(owner, model_id=model_id, headers=headers)
    assert first.status_code == 201
    saved_id = first.get_json()["id"]
    replay = upload(owner, model_id=model_id, headers=headers)
    assert replay.status_code == 200
    assert replay.get_json()["id"] == saved_id
    with storage_app.extensions["mm_session"]() as db:
        assert db.scalars(select(Media.id)).all() == [saved_id]
        assert db.scalars(select(Audit.target_id).where(Audit.action == "media.upload")).all() == [saved_id]


def test_overlapping_upload_retry_uses_the_first_commit(storage_app, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from modelmanager import media

    # Both requests have found no prior record when they reach this barrier.
    original = media.write_blob
    ready = Barrier(2, timeout=10)

    def synchronized_write(*args, **kwargs):
        result = original(*args, **kwargs)
        ready.wait()
        return result

    monkeypatch.setattr(media, "write_blob", synchronized_write)
    headers = {"X-Upload-ID": "d" * 32}
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(upload, client_for(storage_app, "owner"), headers=headers) for _ in range(2)]
        responses = [task.result() for task in requests]
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert len({response.get_json()["id"] for response in responses}) == 1
    with storage_app.extensions["mm_session"]() as db:
        assert len(db.scalars(select(Audit.id).where(Audit.action == "media.upload")).all()) == 1


def test_upload_retry_rejects_changed_input_and_never_restores_deleted_media(storage_app):
    owner = client_for(storage_app, "owner")
    headers = {"X-Upload-ID": "a" * 32}
    original = upload(owner, headers=headers).get_json()
    assert upload(owner, headers=headers, raw=sample_image(alpha=True)).status_code == 409
    assert upload(owner, headers=headers, title="Different").status_code == 409
    assert upload(owner, headers=headers, model_id=model_create(owner)["id"]).status_code == 409
    assert mutate(owner, "DELETE", f"/media/{original['id']}").status_code == 200
    assert upload(owner, headers=headers).status_code == 409
    with storage_app.extensions["mm_session"]() as db:
        assert db.scalars(select(Media.status)).all() == ["deleted"]


def test_upload_retry_checks_current_permissions_and_is_scoped_to_owner(storage_app):
    owner, outsider = client_for(storage_app, "owner"), client_for(storage_app, "outsider")
    headers = {"X-Upload-ID": "b" * 32}
    first = upload(owner, headers=headers).get_json()
    assert upload(owner, headers={**headers, "X-CSRF-Token": "wrong"}).status_code == 403
    assert upload(owner, headers=headers, rights="0").status_code == 400
    assert upload(owner, headers=headers, model_id=model_create(outsider)["id"]).status_code == 403
    second = upload(outsider, headers=headers)
    assert second.status_code == 201
    assert second.get_json()["id"] != first["id"]
    assert second.get_json()["owner_id"] == storage_app.config["TEST_IDENTITIES"]["outsider"]
    assert second.get_json()["visibility"] == "private"
    assert outsider.get(first["file_url"]).status_code == 404


def test_upload_id_is_optional_and_validated_when_present(storage_app):
    owner = client_for(storage_app, "owner")
    for invalid in ("", "a" * 31, "b" * 33, "F" * 32, "g" * 32):
        assert upload(owner, headers={"X-Upload-ID": invalid}).status_code == 400
    first, second = upload(owner), upload(owner)
    assert first.status_code == second.status_code == 201
    assert first.get_json()["id"] != second.get_json()["id"]


@pytest.mark.parametrize("stage", ["write_blob", "image_data"])
def test_upload_resource_failure_is_private_and_retryable(storage_app, monkeypatch, stage):
    owner = client_for(storage_app, "owner")
    headers = {"X-Upload-ID": "c" * 32}

    def fail(*args, **kwargs):
        if stage == "write_blob":
            raise OSError(errno.ENOSPC, "No space left on device", "/private-test-path/media")
        raise MemoryError("private-test-path")

    with monkeypatch.context() as patch:
        patch.setattr(f"modelmanager.media.{stage}", fail)
        response = upload(owner, headers=headers)
    assert response.status_code == 507
    assert response.get_json()["error"]
    assert b"private-test-path" not in response.data
    with storage_app.extensions["mm_session"]() as db:
        assert db.scalar(select(Media.id)) is None
        assert db.scalar(select(Audit.id).where(Audit.action == "media.upload")) is None
    assert upload(owner, headers=headers).status_code == 201


def test_private_upload_bytes_and_metadata_require_owner(storage_app):
    owner = client_for(storage_app, "owner")
    response = upload(owner)
    assert response.status_code == 201
    item = response.get_json()
    outsider = client_for(storage_app, "outsider")
    public = client_for(storage_app)
    for client in [outsider, public]:
        assert client.get(f"/api/v1/media/{item['id']}").status_code == 404
        assert client.get(item["file_url"]).status_code == 404
        assert client.get(item["thumbnail_url"]).status_code == 404
    assert owner.get(item["file_url"]).status_code == 200
    assert owner.get(item["file_url"]).headers["Cache-Control"] == "no-store"
    assert "path" not in item and "sha256" not in item


def test_cannot_upload_or_assign_to_another_private_model(storage_app):
    owner, outsider = client_for(storage_app, "owner"), client_for(storage_app, "outsider")
    model = model_create(owner)
    assert upload(outsider, model_id=model["id"]).status_code == 403
    own_upload = upload(outsider).get_json()
    response = mutate(outsider, "PATCH", f"/media/{own_upload['id']}", {"model_id": model["id"]})
    assert response.status_code == 403


def test_public_album_does_not_publish_private_media(storage_app):
    owner = client_for(storage_app, "owner")
    media = upload(owner).get_json()
    album = mutate(owner, "POST", "/albums", {"title": "Public container", "visibility": "public"}).get_json()
    result = mutate(owner, "POST", f"/albums/{album['id']}/items", {"media_ids": [media["id"]]})
    assert result.status_code == 200
    public = client_for(storage_app)
    detail = public.get(f"/api/v1/albums/{album['id']}")
    assert detail.status_code == 200
    assert detail.get_json()["media"] == []
    assert public.get(media["file_url"]).status_code == 404


def test_cannot_attach_another_users_media_to_own_album(storage_app):
    owner, outsider = client_for(storage_app, "owner"), client_for(storage_app, "outsider")
    media = upload(owner).get_json()
    album = mutate(outsider, "POST", "/albums", {"title": "Outsider album"}).get_json()
    response = mutate(outsider, "POST", f"/albums/{album['id']}/items", {"media_ids": [media["id"]]})
    assert response.status_code == 403


def test_revoke_public_model_hides_bytes_and_removes_enrollments(storage_app):
    owner = client_for(storage_app, "owner")
    model = model_create(owner, status="published", visibility="public", adult_confirmed=True,
                         consent_status="granted", consent_note="Test-only documented authorization", biometric_consent=True)
    media = upload(owner, model_id=model["id"]).get_json()
    published = mutate(owner, "PATCH", f"/media/{media['id']}", {"visibility": "public", "biometric_consent": True})
    assert published.status_code == 200
    with storage_app.extensions["mm_session"].begin() as db:
        db.add(FaceEnrollment(model_id=model["id"], media_id=media["id"], actor_id=storage_app.config["TEST_IDENTITIES"]["owner"], consent_note="Synthetic test record; no biometric engine used"))
    public = client_for(storage_app)
    assert public.get(media["file_url"]).status_code == 200
    revoked = mutate(owner, "PATCH", f"/models/{model['id']}", {"consent_status": "revoked"})
    assert revoked.status_code == 200, revoked.get_json()
    assert public.get(f"/api/v1/models/{model['id']}").status_code == 404
    assert public.get(media["file_url"]).status_code == 404
    with storage_app.extensions["mm_session"]() as db:
        assert db.scalar(select(FaceEnrollment.id)) is None
        current = db.get(Media, media["id"])
        assert not current.biometric_consent and current.visibility == "private"


def test_revoking_media_rights_unpublishes_existing_public_media(storage_app):
    owner = client_for(storage_app, "owner")
    media = upload(owner).get_json()
    assert mutate(owner, "PATCH", f"/media/{media['id']}", {"visibility": "public"}).status_code == 200
    revoked = mutate(owner, "PATCH", f"/media/{media['id']}", {"rights_confirmed": False})
    assert revoked.status_code == 200, revoked.get_json()
    assert client_for(storage_app).get(media["file_url"]).status_code == 404


def test_storage_rejects_traversal_and_symlink_escape(storage_app, tmp_path):
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(sample_image())
    root = Path(storage_app.config["DATA_DIR"]) / "managed-media"
    root.mkdir(exist_ok=True)
    linked = root / "linked.jpg"
    linked.symlink_to(outside)
    linked_folder = root / "escape"
    linked_folder.symlink_to(tmp_path, target_is_directory=True)
    with storage_app.app_context():
        for path in [outside, linked, linked_folder / "outside.jpg", root / ".." / ".." / "outside.jpg"]:
            with pytest.raises(HTTPException) as exc:
                permitted_path(Media(path=str(path), kind="image"))
            assert exc.value.code == 404


def test_upload_filename_never_controls_storage_path(storage_app):
    owner = client_for(storage_app, "owner")
    response = upload(owner, name="../../outside.jpg")
    assert response.status_code == 201
    with storage_app.extensions["mm_session"]() as db:
        record = db.get(Media, response.get_json()["id"])
        assert Path(record.path).is_relative_to(Path(storage_app.config["DATA_DIR"]) / "managed-media")
        assert Path(record.path).name == record.sha256 + ".jpg"


def test_additive_migration_preserves_legacy_table_and_backups(tmp_path):
    directory = tmp_path / "migration"
    directory.mkdir()
    path = directory / "imagespider.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE legacy_contract (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("INSERT INTO legacy_contract (id,value) VALUES (?,?)", (7, "keep-this-row"))
    app = create_app({"TESTING": True, "INCLUDE_LEGACY": False, "IMPORT_LEGACY_ACCOUNTS": False,
                      "DATA_DIR": str(directory), "SECRET_KEY": "migration-regression-secret-key-32-chars"})
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id,value FROM legacy_contract").fetchall() == [(7, "keep-this-row")]
        assert db.execute("SELECT version FROM mm_schema_migrations").fetchall() == [(1,), (2,), (3,)]
    backups = list((directory / "backups").glob("*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as backup:
        assert backup.execute("SELECT id,value FROM legacy_contract").fetchall() == [(7, "keep-this-row")]
        assert backup.execute("SELECT name FROM sqlite_master WHERE name='mm_users'").fetchone() is None
    app.extensions["mm_engine"].dispose()


def test_sqlite_backup_contains_committed_wal_rows(tmp_path):
    source = tmp_path / "source.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO sample VALUES (1,'kept')")
        db.commit()
        snapshot = backup_sqlite(source, tmp_path / "backups")
    with sqlite3.connect(snapshot) as db:
        assert db.execute("SELECT value FROM sample").fetchone() == ("kept",)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert snapshot.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("dialect", [mysql_dialect(), MariaDBDialect()])
def test_entire_schema_compiles_for_mariadb_family(dialect):
    # This is DDL compilation evidence only, not a live MariaDB integration test.
    statements = [str(CreateTable(table).compile(dialect=dialect)) for table in Base.metadata.sorted_tables]
    statements += [str(CreateIndex(index).compile(dialect=dialect)) for table in Base.metadata.sorted_tables for index in table.indexes]
    assert len(statements) >= 25
    assert all("mm_" in statement for statement in statements)
    assert not any("PRAGMA" in statement or "AUTOINCREMENT" in statement for statement in statements)


def test_person_measurements_are_explicit_sourced_pending_evidence():
    from modelmanager.connectors import _extract_page
    html = '<script type="application/ld+json">' + __import__("json").dumps({
        "@type": "Person", "name": "Example Person", "height": {"@type": "QuantitativeValue", "value": 1.75, "unitCode": "MTR"},
        "weight": {"@type": "QuantitativeValue", "value": 140, "unitCode": "LBR"}, "knowsAbout": "Do not interpret topics as preferences"
    }) + '</script>'
    data = _extract_page(html, "https://example.com/profile")
    evidence = {item["field"]: item for item in data["evidence_hints"]}
    assert evidence["height_cm"]["value"] == "175"
    assert abs(float(evidence["weight_kg"]["value"]) - 63.5029318) < 0.01
    assert all(item["status"] == "unverified" and item["source_url"] == "https://example.com/profile" for item in evidence.values())
    assert not any("likes" in item["field"] for item in evidence.values())


def test_person_measurements_do_not_guess_missing_units():
    from modelmanager.connectors import _extract_page
    data = _extract_page('<script type="application/ld+json">{"@type":"Person","height":175,"weight":"unknown"}</script>', "https://example.com/")
    assert data["evidence_hints"][0]["field"] == "height"
    assert data["evidence_hints"][0]["value"] == "175"
    assert not any(item["field"] in {"height_cm", "weight_kg"} for item in data["evidence_hints"])


def test_legacy_network_wrapper_always_uses_pinned_bounded_transport(monkeypatch):
    # Extract only the helper; importing the old Flask module would start a
    # second database/configuration outside this fixture's factory.
    import ast
    import httpx
    from modelmanager import safe_http
    source = Path(__file__).resolve().parents[1] / "app/main.py"
    module = ast.parse(source.read_text())
    node = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "bounded_public_response")
    namespace = {"httpx": httpx}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), namespace)
    seen = []
    def fake_fetch(url, **kwargs):
        seen.append((url, kwargs))
        return safe_http.Response(200, {"content-type": "text/plain"}, b"example", url)
    monkeypatch.setattr(safe_http, "fetch", fake_fetch)
    response = namespace["bounded_public_response"]("https://example.com/image", max_bytes=512, timeout=4, method="HEAD")
    assert response.status_code == 200
    assert response.content == b"example"
    assert seen == [("https://example.com/image", {"method": "HEAD", "max_bytes": 512, "timeout": 4, "max_redirects": 0})]


def test_legacy_main_has_no_remaining_direct_httpx_network_calls():
    import ast
    source = Path(__file__).resolve().parents[1] / "app/main.py"
    module = ast.parse(source.read_text())
    calls = [node for node in ast.walk(module) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and isinstance(node.func.value, ast.Name) and node.func.value.id == "client" and node.func.attr in {"get", "head", "stream", "post"}]
    assert calls == [], "Legacy network operations must use the bounded pinned transport"


def test_legacy_queued_social_job_cannot_bypass_disabled_feature(monkeypatch):
    import ast
    import os
    source = Path(__file__).resolve().parents[1] / "app/main.py"
    module = ast.parse(source.read_text())
    node = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "execute_tiktok_job")
    namespace = {"os": os}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), namespace)
    monkeypatch.delenv("MM_ENABLE_LEGACY_SOCIAL", raising=False)
    with pytest.raises(RuntimeError, match="disabled"):
        namespace["execute_tiktok_job"](1, "tiktok_profile", {})
