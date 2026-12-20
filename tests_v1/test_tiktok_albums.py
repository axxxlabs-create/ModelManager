"""Real queue, database, authorization and codecs. No live profile or provider needed."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import sqlite3
import subprocess
import zipfile

import pytest
from PIL import Image
from sqlalchemy import event, select

from modelmanager import create_app, jobs, safe_http, tiktok_albums
from modelmanager.models import Album, AlbumItem, Job, Media, Model, User
from modelmanager.safe_http import Response

API = "/api/v1"
ROOT = API + "/imports/tiktok"
TOKEN = "token-only-for-offline-tests"
HEAD = {"X-CSRF-Token": "studio"}
FIRST = "7123456789012345678"
SECOND = "7123456789012345679"
TT = "https://www.tiktok.com"
PROFILE = TT + "/@studio"
ONE = PROFILE + "/video/" + FIRST
TWO = PROFILE + "/photo/" + SECOND
PHOTO = "https://p16.tiktokcdn.com/slide.jpg?temporary=token1"
MOVIE = "https://v16.tiktokcdn.com/public.mp4?temporary=token2"


def client(app, uid=1):
    c = app.test_client()
    with c.session_transaction() as s:
        s.update(mm_uid=uid, mm_sv=1, mm_csrf="studio")
    return c


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", TOKEN)
    monkeypatch.setenv("MM_TIKTOK_SCOPES", "user.info.basic,video.list")
    a = create_app({"DATA_DIR": str(tmp_path), "DATABASE_URL": f"sqlite:///{tmp_path}/db.sqlite",
                    "TESTING": True, "INCLUDE_LEGACY": False, "DISABLE_RATE_LIMIT": True})
    with a.extensions["mm_session"].begin() as db:
        for uid, role in enumerate(("model", "model", "user", "administrator"), 1):
            db.add(User(id=uid, username=f"test{uid}", role=role, password_hash="test"))
        db.flush()
        for mid, uid in ((1,1), (2,2), (3,1)):
            db.add(Model(id=mid, owner_id=uid, slug=f"model-{mid}", name=f"Model {mid}", bio="unchanged"))
    monkeypatch.setattr(safe_http, "_one_request", lambda *a: pytest.fail("Unexpected HTTP request"))
    monkeypatch.setattr("modelmanager.connectors.RobotsPolicy.wait", lambda *a: None)
    yield a
    a.extensions["mm_engine"].dispose()


def send(c, **data):
    args = dict(mode="links", model_id=1, links=[ONE, TWO], rights_confirmed=True)
    if "album_id" not in data:
        args["album_title"] = "TikTok posts"
    args.update(data)
    return c.post(ROOT, headers=HEAD, json=args)


def completed(app, response, status="succeeded"):
    assert response.status_code == 202, response.json
    assert jobs.run_once(app)
    with app.extensions["mm_session"]() as db:
        job = db.get(Job, response.json["job"]["id"])
        assert job.status == status, (job.status, job.error, job.result)
        payload = json.loads(job.result)
        return dict(payload, error=job.error)


def archive(c, entries=None):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for path, raw in (entries or [(SECOND + ".jpg", picture())]):
            z.writestr(path, raw)
    data.seek(0)
    return c.post(ROOT, headers=HEAD, data=dict(mode="archive", file=(data, "photos.zip"),
                  profile=PROFILE, model_id="1", album_title="From ZIP", rights_confirmed="1"))


def picture(color="blue"):
    out = io.BytesIO()
    Image.new("RGB", (80, 40), color).save(out, "PNG")
    return out.getvalue()


def movie(tmp_path):
    path = tmp_path / "test.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=green:size=64x64:r=2",
                    "-t", "1", "-c:v", "mpeg4", str(path)], check=True)
    return path.read_bytes()


def test_order_assignment_visibility_dedup_and_another_album(app, tmp_path):
    c = client(app)
    r = completed(app, send(c, links=[TWO+"?private=query", ONE, TWO]))
    assert (r["created"], r["added"], r["skipped"], r["posts"]) == (2,2,1,2)
    page = API + "/albums/" + str(r["album_id"])
    album = c.get(page).json
    assert album["album"]["visibility"] == "private" and album["album"]["model_id"] == 1
    assert [m["source_url"] for m in album["media"]] == [TWO, ONE]
    assert all(m["model_id"] == 1 and m["visibility"] == "private" for m in album["media"])
    assert c.get(API+"/models/1").json["bio"] == "unchanged"
    assert app.test_client().get(page).status_code == client(app, 2).get(page).status_code == 404
    assert completed(app, send(c))["existing"] == 2
    assert c.get(API+"/albums").json["total"] == 1
    r = completed(app, send(c, album_title="Second collection"))
    assert r["added"] == 2 and r["created"] == 0
    assert c.get(API+"/media").json["total"] == 2
    with sqlite3.connect(tmp_path/"db.sqlite") as db:
        assert "private=query" not in "\n".join(db.iterdump())
        assert not db.execute("pragma foreign_key_check").fetchall()


@pytest.mark.parametrize("uid,params,status", [
    (3, {}, 403), (2, {}, 403), (1, {"mode":"live"},403), (1, {"mode":"saved"},403),
    (1, {"model_id":0},400), (1, {"model_id":True},400), (1, {"album_title":" "},400),
    (1, {"album_id":4},404), (1, {"album_title":"x", "album_id":3},400),
    (1, {"mode":"archive"},400), (1, {"profile":"https://evil.test", "mode":"profile"},400),
    (1, {"rights_confirmed":1},400), (1, {"limit":101},400), (1, {"limit":0},400),
    (1, {"links":[ONE, "https://www.tiktok.com/@else/video/10"]},400),
    (1, {"download":"yes"},400), (1, {"links":[ONE]*101},400),
    (4, {"mode":"saved","account_id":1},404)
])
def test_queue_restrictions(app, uid, params, status):
    c = client(app, uid)
    assert send(c, **params).status_code == status
    assert not jobs.run_once(app)


def test_no_csrf_no_access_and_wrong_destination(app):
    c = client(app)
    assert c.post(ROOT, json={}).status_code == 403
    for mid, vis in ((1,"public"), (3,"private")):
        a = c.post(API+"/albums", headers=HEAD, json=dict(model_id=mid,title="X",visibility=vis))
        assert send(c, album_id=a.json["id"]).status_code == 409
    assert not jobs.run_once(app)


@pytest.mark.parametrize("what", ["archive", "revoke", "disable", "transfer", "demote"])
def test_loss_of_access(app, what):
    c = client(app)
    queued = send(c)
    with app.extensions["mm_session"].begin() as db:
        model = db.get(Model,1)
        if what == "archive":
            model.status = "archived"
        elif what == "revoke":
            model.consent_status = "revoked"
        elif what == "transfer":
            model.owner_id = 2
        elif what == "demote":
            db.get(User,1).role = "user"
        else:
            db.get(User,1).status = "suspended"
    completed(app, queued, "cancelled")
    with app.extensions["mm_session"]() as db:
        assert db.scalar(select(Album)) is None and db.scalar(select(Media)) is None


@pytest.mark.parametrize("action", ["publish", "reassign", "replace"])
def test_album_change_after_enqueue_cancels_catalog_writes(app, action):
    c = client(app)
    new = dict(title="Selected", model_id=1)
    aid = c.post(API+"/albums", headers=HEAD, json=new).json["id"]
    q = send(c, album_id=aid)
    page = API+f"/albums/{aid}"
    if action == "replace":
        assert c.delete(page, headers=HEAD).status_code == 200
        assert c.post(API+"/albums", headers=HEAD, json=new).json["id"] == aid
    else:
        update = {"visibility":"public"} if action == "publish" else {"model_id":3}
        assert c.patch(page, json=update, headers=HEAD).status_code == 200
    completed(app, q, "cancelled")
    assert c.get(API+"/media").json["total"] == 0


def test_provider_block_no_empty_album_and_file_link_fallback(app, monkeypatch):
    c = client(app)
    seen = []
    def fake(url, *args):
        seen.append(url)
        return Response(403, {}, b"", url)
    monkeypatch.setattr(safe_http, "_one_request", fake)
    completed(app, send(c,mode="profile",profile="@studio"), "failed")
    assert not c.get(API+"/albums").json["total"]
    seen.clear()
    result = completed(app, send(c, download=True))
    assert result["added"] == 2 and result["warnings"] and result["failed"] == 2
    assert seen == [TT + "/robots.txt"]


def test_profile_public_files_real_validators_and_clean_urls(app, tmp_path, monkeypatch):
    c = client(app)
    video = movie(tmp_path)
    def page(vid, *args, **info):
        item = dict(id=vid, author={"uniqueId":"studio"}, **info)
        data = {"__DEFAULT_SCOPE__":{"webapp.video-detail":{"itemInfo":{"itemStruct":item}}}}
        return ('<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">'+json.dumps(data)+'</script>').encode()
    urls = {PROFILE:("text/html", f'<a href="{TWO}">x</a><a href="{ONE}">y</a>'.encode()),
            TWO:("text/html", page(SECOND,imagePost={"images":[{"imageURL":{"urlList":[PHOTO]}}]})),
            ONE:("text/html", page(FIRST,video={"downloadAddr":MOVIE})),
            PHOTO:("image/png",picture()), MOVIE:("video/mp4",video)}
    def fake(url, *args):
        if url.endswith("/robots.txt"):
            return Response(404, {}, b"", url)
        mime, raw = urls[url]
        return Response(200, {"content-type":mime}, raw, url)
    monkeypatch.setattr(safe_http, "_one_request", fake)
    result = completed(app, send(c, mode="profile", profile="@Studio", download=True))
    assert result["added"] == 4 and not result["failed"]
    media = c.get(API+"/albums/1").json["media"]
    assert [x["kind"] for x in media] == ["link","image","link","video"]
    assert [x["source_url"] for x in media] == [TWO, TWO, ONE, ONE]
    assert c.get(media[3]["file_url"]).data[4:8] == b"ftyp"
    assert app.test_client().get(media[1]["file_url"]).status_code == 404
    with sqlite3.connect(tmp_path/"db.sqlite") as db:
        assert "temporary=" not in "\n".join(db.iterdump())


def test_zip_order_invalid_entry_and_cleanup(app, tmp_path):
    c = client(app)
    contents = [(SECOND+"_2.jpg",picture()), (SECOND+"_1.jpg",picture("red")),
                (FIRST+".mp4",movie(tmp_path)), ("7123456789012345680.jpg",b"invalid")]
    q = archive(c, contents)
    assert len(list((tmp_path/"tiktok-inbox").iterdir())) == 1
    result = completed(app, q)
    assert result["posts"] == 3 and result["added"] == 3 and result["failed"] == 1
    assert not list((tmp_path/"tiktok-inbox").iterdir())
    media = c.get(API+"/albums/1").json["media"]
    assert [x["kind"] for x in media] == ["image","image","video"]
    assert media[0]["title"].endswith("Photo 1")
    assert completed(app, archive(c, contents))["existing"] == 3


def test_cancel_zip_before_worker_and_no_blind_retry(app, tmp_path):
    c = client(app)
    path = API + "/jobs/" + str(archive(c).json["job"]["id"])
    assert c.post(path+"/cancel", headers=HEAD).status_code == 200
    assert not jobs.run_once(app)
    assert not list((tmp_path/"tiktok-inbox").iterdir())
    assert c.post(path+"/retry", headers=HEAD).status_code == 409


def test_cancellation_during_processing(app, monkeypatch, tmp_path):
    c = client(app)
    q = archive(c)
    original = tiktok_albums.store_upload
    def interrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        with app.extensions["mm_session"].begin() as db:
            db.get(Job, q.json["job"]["id"]).cancel_requested = True
        return result
    monkeypatch.setattr(tiktok_albums,"store_upload",interrupt)
    completed(app, q, "cancelled")
    assert not list((tmp_path/"managed-media").iterdir())
    assert c.get(API+"/albums").json["total"] == c.get(API+"/media").json["total"] == 0


def test_capacity_rollback_and_prior_model_protected(app, monkeypatch):
    c = client(app)
    first = completed(app,send(c, links=[ONE]))
    monkeypatch.setattr(tiktok_albums, "MAX_ITEMS", 1)
    completed(app, send(c, links=[TWO], album_id=first["album_id"]), "failed")
    assert c.get(API+"/media").json["total"] == 1
    assert completed(app, send(c, links=[ONE]))["existing"] == 1
    assert completed(app, send(c, links=[ONE], model_id=3), "failed")["skipped"] == 1
    assert c.get(API+"/media").json["items"][0]["model_id"] == 1


def test_atomic_failure_preserves_catalog(app):
    c = client(app)
    def interrupt(conn, cursor, sql, *args):
        if sql.startswith("INSERT INTO mm_album_items"):
            raise RuntimeError("Simulated write failure")
    engine = app.extensions["mm_engine"]
    event.listen(engine, "before_cursor_execute", interrupt)
    try:
        completed(app,send(c), "failed")
    finally:
        event.remove(engine, "before_cursor_execute", interrupt)
    assert c.get(API+"/albums").json["total"] == c.get(API+"/media").json["total"] == 0


def test_concurrent_replays(app):
    c = client(app)
    for i in range(2):
        assert send(c).status_code == 202
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(pool.map(jobs.run_once,[app,app]))
    assert c.get(API+"/albums").json["total"] == 1
    assert c.get(API+"/media").json["total"] == 2
    assert sorted(j["result"]["added"] for j in c.get(API+"/jobs").json["items"]) == [0,2]


def fake_api(monkeypatch):
    calls = []
    def provider(url, host, token, payload=None):
        calls.append(payload)
        assert token == TOKEN
        if "/user/info/" in url:
            return {"data":{"user":{"open_id":"test-id","display_name":"Studio"}}}
        start = payload.get("cursor", 0)
        end = start + payload["max_count"]
        return {"data":{"cursor":end, "has_more":True, "videos":[
            {"id":str(int(FIRST)+i), "title":f"Film {i}", "video_description":"A post",
             "share_url":PROFILE+f"/video/{int(FIRST)+i}?signature=neverstore", "create_time":5000-i}
            for i in range(start,end)]}}
    monkeypatch.setattr("modelmanager.connectors._api_json",provider)
    return calls


def sync(app, c, **params):
    return completed(app, c.post(API+"/integrations/tiktok/collect",headers=HEAD,
                     json=dict({"metadata_only":True,"rights_confirmed":True,"limit":25}, **params)))


def test_live_full_batch_pagination_and_snapshot_preserved(app, monkeypatch, tmp_path):
    calls = fake_api(monkeypatch)
    c = client(app,4)
    sync(app,c)
    previous = c.get(API+"/integrations/tiktok/accounts/1/videos").json
    calls.clear()
    result = completed(app,send(c, mode="live"))
    assert result["added"] == result["posts"] == 100 and result["has_more"]
    assert len(calls) == 6 and calls[-1] == {"max_count":20,"cursor":80}
    assert c.get(API+"/integrations/tiktok/accounts/1/videos").json == previous
    media = c.get(API+"/albums/1").json["media"]
    assert media[0]["title"] == "Film 0" and media[-1]["title"] == "Film 99"
    assert media[0]["description"] == "A post"
    with sqlite3.connect(tmp_path/"db.sqlite") as db:
        saved = "\n".join(db.iterdump())
        assert "neverstore" not in saved and TOKEN not in saved


def test_saved_selection_reuses_unassigned_and_does_not_require_current_token(app, monkeypatch):
    calls = fake_api(monkeypatch)
    c = client(app,4)
    sync(app,c,metadata_only=False)
    monkeypatch.delenv("MM_TIKTOK_ACCESS_TOKEN")
    calls.clear()
    params = dict(mode="saved", account_id=1)
    for invalid in ([],[int(FIRST)],["500"],[SECOND]*101):
        assert send(c,**params,video_ids=invalid).status_code == 400
    r = completed(app,send(c, **params,video_ids=[SECOND,FIRST]))
    assert r["added"] == 2 and r["created"] == 0 and not calls
    rows = c.get(API+"/albums/1").json["media"]
    assert [m["title"] for m in rows] == ["Film 0", "Film 1"]
    assert c.get(API+"/media?model_id=1").json["total"] == 2
    assert c.get(API+"/media").json["total"] == 25


def test_live_rotation_prevents_request(app, monkeypatch):
    calls = fake_api(monkeypatch)
    c = client(app,4)
    q = send(c, mode="live")
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN","another-issued-token")
    completed(app, q, "failed")
    assert not calls and c.get(API+"/albums").json["total"] == 0


@pytest.mark.parametrize("action",["clear","replace","demote"])
def test_stale_saved_jobs_cancelled(app, monkeypatch, action):
    fake_api(monkeypatch)
    c = client(app,4)
    sync(app,c)
    q = send(c,mode="saved",account_id=1)
    if action == "clear":
        r = c.delete(API+"/integrations/tiktok/accounts/1",headers=HEAD,json={"confirm":True})
        assert r.status_code == 200
    else:
        from modelmanager.models import TikTokAccount
        with app.extensions["mm_session"].begin() as db:
            if action == "demote":
                db.get(User,4).role = "model"
            else:
                db.get(TikTokAccount,1).fetched_ns += 1
    completed(app, q, "cancelled")
    with app.extensions["mm_session"]() as db:
        assert db.scalar(select(Album)) is None and db.scalar(select(Media)) is None


def test_no_reviving_deleted_or_revoked_media(app):
    c = client(app)
    completed(app,send(c))
    with app.extensions["mm_session"].begin() as db:
        db.get(Media,1).status="deleted"
        db.get(Media,2).rights_confirmed=False
    r = completed(app,send(c,album_title="Another album"),"failed")
    assert r["skipped"] == 2
    assert c.get(API+"/albums").json["total"] == 1
