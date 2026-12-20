"""Exercise the queue and persistence boundary with real SQLite and synthetic provider I/O."""
import io
import json
import sqlite3
from types import SimpleNamespace

from PIL import Image
import pytest
from sqlalchemy import event, select

from modelmanager import create_app, jobs
from modelmanager.models import Audit, Job, TikTokAccount, TikTokVideo, User

API = "/api/v1"
ROOT = API + "/integrations/tiktok"
ACCOUNTS = ROOT + "/accounts"
TOKEN = "test-opaque-credential"
SCOPES = "user.info.basic,user.info.profile,user.info.stats,video.list"
VID = "98765432101234567898"


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", TOKEN)
    monkeypatch.setenv("MM_TIKTOK_SCOPES", SCOPES)
    app = create_app({"TESTING": True, "DATA_DIR": str(tmp_path), "INCLUDE_LEGACY": False,
                      "DATABASE_URL": f"sqlite:///{tmp_path}/imagespider.sqlite3",
                      "REGISTRATION_OPEN": True})
    client = app.test_client()
    setup = client.post(API + "/setup", json={
        "token": (tmp_path / "setup-token.txt").read_text().strip(), "username": "test_owner",
        "password": "offline admin test only"},
        headers={"X-CSRF-Token": client.get(API + "/session").json["csrf"]})
    assert setup.status_code == 201, setup.json
    headers = {"X-CSRF-Token": setup.json["csrf"]}
    user = {"open_id": "OpenID-AAA", "display_name": "Snow Studio", "username": "snow.studio",
            "bio_description": "Snow and light", "follower_count": 150, "following_count": 0,
            "likes_count": 2**53 + 1, "video_count": 2, "is_verified": False, "extra": TOKEN}
    video = {"id": VID, "share_url": f"https://www.tiktok.com/@snow.studio/video/{VID}?tracking=private",
             "cover_image_url": "https://p1.tiktokcdn.com/f.jpg?x-signature=cover-secret",
             "title": "Clouds", "video_description": "Sky over the lake", "create_time": 1797031234,
             "view_count": 2**63 - 1, "comment_count": 0, "like_count": 11, "share_count": 2,
             "embed_html": "SHOULD_NOT_PERSIST"}
    videos = [video, {"id": "10", "title": "Snow", "create_time": 1000}]
    calls = []

    def provider(url, host, *, token, payload=None):
        calls.append(url)
        assert token == TOKEN
        if "/user/info/" in url:
            return {"data": {"user": user}}
        assert "/video/list/" in url
        return {"data": {"videos": videos[:payload["max_count"]], "has_more": len(videos) > payload["max_count"]}}

    monkeypatch.setattr("modelmanager.connectors._api_json", provider)

    def queue(**options):
        data = {"account": "me", "rights_confirmed": True, "metadata_only": True, **options}
        r = client.post(ROOT + "/collect", json=data, headers=headers)
        assert r.status_code == 202, r.json
        return r.json["job"]["id"]

    def sync(status="succeeded", **options):
        jid = queue(**options)
        assert jobs.run_once(app)
        with app.extensions["mm_session"]() as db:
            row = db.get(Job, jid)
            assert row.status == status, row.error
            return json.loads(row.result)

    yield SimpleNamespace(app=app, client=client, headers=headers, queue=queue, sync=sync,
                          user=user, videos=videos, calls=calls, path=tmp_path / "imagespider.sqlite3")
    app.extensions["mm_engine"].dispose()


def test_exact_ids_counters_and_private_fields(ws):
    result = ws.sync()
    assert result["videos"] == 2 and result["created"] == 0
    listing = ws.client.get(ACCOUNTS)
    assert listing.headers["Cache-Control"] == "no-store"
    account, = listing.json["items"]
    assert account["is_verified"] is False and account["following_count"] == 0
    assert account["likes_count"] == str(2**53 + 1)
    assert account["stored_videos"] == 2 and account["scopes"] == SCOPES.split(",")
    assert "open_id" not in account and "access_token" not in listing.json
    endpoint = f"{ACCOUNTS}/{account['id']}/videos"
    video, = ws.client.get(endpoint + "?per_page=1").json["items"]
    assert video["id"] == VID and video["view_count"] == str(2**63 - 1)
    assert video["comment_count"] == 0 and "?" not in video["share_url"]
    assert ws.client.get(endpoint + "?per_page=1&page=2").json["items"][0]["view_count"] is None
    assert ws.client.get(endpoint + "?per_page=999").status_code == 400
    assert ws.client.get(API + "/media").json["total"] == 0
    with sqlite3.connect(ws.path) as db:
        saved = "\n".join(db.iterdump())
    assert not any(secret in saved for secret in [TOKEN, "cover-secret", "tracking=private", "SHOULD_NOT_PERSIST"])
    assert "OpenID-AAA" in saved
    assert "OpenID-AAA" not in ws.client.get(API + "/account/export").get_data(as_text=True)


def test_replace_snapshot_and_clear_lost_permissions(ws, monkeypatch):
    ws.sync()
    account_id = ws.client.get(ACCOUNTS).json["items"][0]["id"]
    ws.user.update(display_name="New name", follower_count=0)
    ws.videos[0]["like_count"] = 15
    assert ws.sync(limit=1)["has_more"]
    data = ws.client.get(f"{ACCOUNTS}/{account_id}/videos").json
    assert data["total"] == 1 and data["items"][0]["like_count"] == 15
    assert data["account"]["display_name"] == "New name" and data["account"]["follower_count"] == 0
    monkeypatch.setenv("MM_TIKTOK_SCOPES", "user.info.basic")
    ws.calls.clear()
    ws.sync()
    assert len(ws.calls) == 1
    item, = ws.client.get(ACCOUNTS).json["items"]
    assert item["id"] == account_id and item["stored_videos"] == 0
    assert item["username"] is item["bio_description"] is item["follower_count"] is None
    ws.user["open_id"] = "openid-aaa"
    ws.sync()
    assert ws.client.get(ACCOUNTS).json["total"] == 2


def test_failed_fetch_or_commit_preserves_previous_snapshot(ws):
    ws.sync()
    prior = ws.client.get(ACCOUNTS + "/1/videos").json
    ws.user["display_name"] = "Invalid update"
    original = ws.user.pop("open_id")
    ws.sync(status="failed")
    ws.user["open_id"] = original
    ws.videos.pop()
    engine = ws.app.extensions["mm_engine"]

    def simulate_fault(conn, cursor, sql, params, context, many):
        if sql.startswith("INSERT INTO mm_tiktok_videos"):
            raise RuntimeError("simulated storage failure")

    event.listen(engine, "before_cursor_execute", simulate_fault)
    try:
        ws.sync(status="failed")
    finally:
        event.remove(engine, "before_cursor_execute", simulate_fault)
    assert ws.client.get(ACCOUNTS + "/1/videos").json == prior
    assert jobs.run_once(ws.app) is False


def test_clearing_data_cascades_and_invalidates_queued_import(ws):
    ws.sync()
    ws.queue()
    path = ACCOUNTS + "/1"
    assert ws.client.delete(path, json={"confirm": True}).status_code == 403
    assert ws.client.delete(path, json={"confirm": "yes"}, headers=ws.headers).status_code == 400
    assert ws.client.delete(path, json={"confirm": True}, headers=ws.headers).status_code == 200
    ws.calls.clear()
    assert jobs.run_once(ws.app)
    assert not ws.calls and ws.client.get(ACCOUNTS).json["total"] == 0
    assert ws.client.get(path + "/videos").status_code == 404
    with ws.app.extensions["mm_session"]() as db:
        assert db.scalar(select(TikTokVideo)) is None
        assert db.scalar(select(Audit.id).where(Audit.action == "tiktok.clear"))
    ws.sync()
    assert ws.client.get(ACCOUNTS).json["items"][0]["id"] != 1


@pytest.mark.parametrize("role", ["user", "model"])
def test_admin_only_even_for_published_model_owners(ws, role):
    ws.sync()
    other = ws.app.test_client()
    assert other.get(ACCOUNTS).status_code == 401
    with ws.app.extensions["mm_session"].begin() as db:
        user = User(username="viewer", role=role, password_hash="unused")
        db.add(user)
        db.flush()
        with other.session_transaction() as session:
            session.update(mm_uid=user.id, mm_sv=user.session_version, mm_csrf="csrf")
    for method, path in [("GET", ACCOUNTS), ("GET", ACCOUNTS + "/1/videos"),
                         ("POST", ROOT + "/collect"), ("DELETE", ACCOUNTS + "/1")]:
        r = other.open(path, method=method, json={"confirm": True}, headers={"X-CSRF-Token": "csrf"})
        assert r.status_code == 403 and TOKEN not in r.get_data(as_text=True)


@pytest.mark.parametrize("invalid", [
    {"account": "another_person"}, {"account": TOKEN}, {"rights_confirmed": False},
    {"metadata_only": "true"}, {"metadata_only": True, "download": True}, {"limit": 101}])
def test_invalid_requests_are_rejected_before_queueing(ws, invalid):
    r = ws.client.post(ROOT + "/collect", json={"rights_confirmed": True, **invalid}, headers=ws.headers)
    assert r.status_code == 400 and TOKEN not in r.get_data(as_text=True)
    assert not jobs.run_once(ws.app)


def test_rotation_never_silently_changes_the_authorized_account(ws, monkeypatch):
    ws.queue()
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", "rotated-token")
    assert jobs.run_once(ws.app)
    assert not ws.calls and ws.client.get(ACCOUNTS).json["total"] == 0
    job = ws.client.get(API + "/jobs").json["items"][0]
    assert job["status"] == "failed" and "queue a new import" in job["error"]
    assert "rotated-token" not in str(job) and TOKEN not in str(job)


def test_cancel_during_snapshot_finalization(ws, monkeypatch):
    from modelmanager import tiktok_store
    original = tiktok_store.finish_snapshot

    def cancel(ctx, summary):
        with ctx.app.extensions["mm_session"].begin() as db:
            db.get(Job, ctx.id).cancel_requested = True
        return original(ctx, summary)

    monkeypatch.setattr(tiktok_store, "finish_snapshot", cancel)
    ws.sync(status="cancelled")
    assert ws.client.get(ACCOUNTS).json["total"] == 0


def test_stable_link_and_cover_keys_and_independent_removal(ws, monkeypatch):
    raw = io.BytesIO()
    Image.new("RGB", (60, 80), "#225577").save(raw, "JPEG")
    monkeypatch.setattr("modelmanager.connectors.download_media", lambda *a, **kw: (raw.getvalue(), "image/jpeg"))
    assert ws.sync(metadata_only=False)["created"] == 1
    assert ws.sync(metadata_only=False, download=True)["created"] == 1
    ws.videos[0].update(share_url=f"https://www.tiktok.com/@newname/video/{VID}",
                        cover_image_url="https://p1.tiktokcdn.com/f.jpg?x-signature=rotated")
    assert ws.sync(metadata_only=False, download=True)["skipped"] == 2
    assert ws.client.delete(ACCOUNTS + "/1", json={"confirm": True}, headers=ws.headers).status_code == 200
    rows = ws.client.get(API + "/media").json["items"]
    assert len(rows) == 2 and all(row["visibility"] == "private" for row in rows)
    assert {row["kind"] for row in rows} == {"link", "image"}
    assert "x-signature" not in str(rows)


@pytest.mark.parametrize("stage", ["fetch", "media"])
def test_rotation_while_importing_stops_new_media_rows(ws, monkeypatch, stage):
    from modelmanager import connectors
    if stage == "fetch":
        collect = connectors.collect

        def before_response(*args, **kwargs):
            response = collect(*args, **kwargs)
            monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", "new-token")
            return response
        monkeypatch.setattr(connectors, "collect", before_response)
    else:
        def during_download(*args, **kwargs):
            monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", "new-token")
            raw = io.BytesIO()
            Image.new("RGB", (50, 50)).save(raw, "JPEG")
            return raw.getvalue(), "image/jpeg"
        monkeypatch.setattr(connectors, "download_media", during_download)
    ws.sync(status="cancelled", metadata_only=False, download=True)
    assert ws.client.get(ACCOUNTS).json["total"] == 0
    # A link already committed before a credential change remains in the catalog.
    rows = ws.client.get(API + "/media").json["items"]
    assert [row["kind"] for row in rows] == ([] if stage == "fetch" else ["link"])


def test_slower_earlier_request_cannot_replace_a_newer_snapshot(ws, monkeypatch):
    from modelmanager import connectors
    collect = connectors.collect
    first = ws.queue()
    second = ws.queue()

    def overlapping(*args, **kwargs):
        response = collect(*args, **kwargs)
        monkeypatch.setattr(connectors, "collect", collect)
        ws.user["display_name"] = "Updated during old import"
        assert jobs.run_once(ws.app)
        return response

    monkeypatch.setattr(connectors, "collect", overlapping)
    assert jobs.run_once(ws.app)
    with ws.app.extensions["mm_session"]() as db:
        assert db.get(Job, first).status == "cancelled"
        assert db.get(Job, second).status == "succeeded"
        assert db.scalar(select(TikTokAccount.display_name)) == "Updated during old import"


def test_version_one_migration_is_backed_up_transactional_and_idempotent(tmp_path):
    from modelmanager.models import Base
    from sqlalchemy import create_engine
    path = tmp_path / "imagespider.sqlite3"
    url = f"sqlite:///{path}"
    old = create_engine(url)
    Base.metadata.create_all(old, tables=[table for table in Base.metadata.sorted_tables
                                          if not table.name.startswith("mm_tiktok")])
    old.dispose()
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO mm_schema_migrations VALUES (1,'baseline',1)")
        db.execute("INSERT INTO mm_settings VALUES ('site_name','Keep Me')")
    config = dict(TESTING=True, INCLUDE_LEGACY=False, DATABASE_URL=url, DATA_DIR=str(tmp_path))

    def fail(*args, **kwargs):
        raise RuntimeError("simulated v2 migration failure")

    event.listen(TikTokVideo.__table__, "before_create", fail)
    try:
        with pytest.raises(RuntimeError, match="simulated"):
            create_app(config)
    finally:
        event.remove(TikTokVideo.__table__, "before_create", fail)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'mm_tiktok%'").fetchall() == []
        assert db.execute("SELECT version FROM mm_schema_migrations").fetchall() == [(1,)]
    for _ in range(2):
        app = create_app(config)
        app.extensions["mm_engine"].dispose()
    backups = list((tmp_path / "backups").glob("*.sqlite3"))
    assert len(backups) == 2  # one before the failure, one before the retry, none on restart
    for backup in backups:
        with sqlite3.connect(backup) as db:
            assert db.execute("SELECT version FROM mm_schema_migrations").fetchall() == [(1,)]
            assert db.execute("SELECT value FROM mm_settings WHERE key='site_name'").fetchone() == ("Keep Me",)
    with sqlite3.connect(path) as db:
        versions = dict(db.execute("SELECT version,checksum FROM mm_schema_migrations"))
        assert versions[1] == "baseline" and 2 in versions
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
