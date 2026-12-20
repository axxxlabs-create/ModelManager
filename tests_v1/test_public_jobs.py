"""End-to-end public imports using Flask, SQLite, Pillow and fixture HTTP responses."""
import json
import subprocess

import pytest
from sqlalchemy import select

from modelmanager import connectors, jobs, tiktok_credentials, safe_http
from modelmanager.models import Audit, Job, Model, Media, Evidence
from tests_v1.test_facebook_jobs import studio, login, post, latest, picture, rows, respond, HEADERS, BASE

PAGE = "https://www.instagram.com/p/Sample/"
FILE = "https://media.example.org/photo.png"
SOURCES = {
    "telegram": "t.me", "tiktok": "www.tiktok.com", "facebook": "www.facebook.com",
    "instagram": "www.instagram.com", "bigo": "www.bigo.tv", "scoopz": "scoopzapp.com",
    "tinder": "tinder.com", "pof": "www.pof.com", "onlyfans": "onlyfans.com",
    "freeones": "www.freeones.com", "babes": "www.babes.com", "sexcom": "www.sex.com",
    "babepedia": "www.babepedia.com", "babology": "babology.com", "pinterest": "www.pinterest.com",
    "tumblr": "studio.tumblr.com", "pornhub": "www.pornhub.com", "eporner": "www.eporner.com",
    "xhamster": "www.xhamster.com", "google_images": "studio.example.org",
    "duckduckgo_images": "studio.example.org", "yandex_images": "studio.example.org", "web": "studio.example.org"
}


@pytest.fixture(autouse=True)
def no_accounts(monkeypatch):
    monkeypatch.delenv("MM_ENABLE_PROVIDER_APIS", raising=False)
    for _, _, _, keys, *_ in connectors.SOURCES:
        for key in keys:
            monkeypatch.delenv(key, raising=False)

    def blocked(*args, **kwargs):
        pytest.fail("Public import attempted account access")
    monkeypatch.setattr(connectors, "_api_json", blocked)
    monkeypatch.setattr(connectors, "collect", blocked)
    monkeypatch.setattr(tiktok_credentials, "get_credentials", blocked)


def submit(client, url=PAGE, **options):
    return post(client, "/imports", **dict({"urls": [url], "mode": "public_media",
                                          "rights_confirmed": True}, **options))


@pytest.mark.parametrize("platform,host", SOURCES.items())
def test_page_to_private_media_for_every_source(studio, monkeypatch, platform, host):
    app, c = studio
    page = "https://" + host + "/public/post"
    signed = FILE + "?sig=short-lived-secret"
    markup = f'<title>Example</title><img data-src="{signed}" alt="Model: Studio Example">'
    calls = respond(monkeypatch, {page: (200, "text/html", markup.encode()), signed: (200, "image/png", picture())})
    catalog = c.get(BASE + "/integrations").json
    assert {s["id"] for s in catalog["items"]} == set(SOURCES) | {"reddit"}
    assert all(s["keyless_actions"][0] == ("reddit_bulk" if s["id"] == "reddit" else "public_media") and not s["fields"] for s in catalog["items"])
    opts = {"platform": platform} if platform.endswith("_images") else {}
    r = submit(c, page, model_id=1, **opts)
    assert r.status_code == 202 and not calls, r.json
    queued = r.json["jobs"][0]
    assert (queued["mode"], queued["platform"], queued["model_id"]) == ("public_media", platform, 1)
    assert jobs.run_once(app)
    job = latest(c)
    assert job["status"] == "succeeded" and job["result"]["created"] == 1, job
    media, = rows(c)
    assert media["source_platform"] == platform and media["source_url"] == page
    assert media["kind"] == "image" and media["visibility"] == "private" and media["model_id"] == 1
    assert not media["biometric_consent"] and media["name_hints"][0]["status"] == "unverified"
    assert c.get(media["file_url"]).status_code == 200
    assert app.test_client().get(media["file_url"]).status_code == 404
    assert calls == [f"https://{host}/robots.txt", page, "https://media.example.org/robots.txt", signed]
    with app.extensions["mm_session"]() as db:
        assert db.get(Model, 1).name == "Studio 1"
        assert db.scalar(select(Evidence.value).where(Evidence.status == "pending")) == "Studio Example"
        assert "short-lived-secret" not in str((media, job, db.get(Job, queued["id"]).payload,
                  db.get(Media, media["id"]).legacy_key, list(db.scalars(select(Audit.detail)))))


def test_bookmark_does_not_block_file_and_repeated_content_is_scoped(studio, monkeypatch):
    app, c = studio
    links = [FILE, FILE.replace("photo", "other")]
    calls = respond(monkeypatch, {u:(200, "image/png", picture()) for u in links})
    assert submit(c, FILE, mode="bookmark", platform="instagram").status_code == 202
    assert jobs.run_once(app) and not calls and rows(c)[0]["kind"] == "link"
    for i, (uid, dest, origin) in enumerate([(1, None, "instagram"), (1, None, "instagram"),
                                               (1, 1, "instagram"), (1, 1, "tumblr"), (2, 2, "instagram")]):
        client = login(app,uid)
        assert submit(client, links[i % 2], platform=origin, model_id=dest).status_code == 202
        assert jobs.run_once(app)
        result = latest(client)["result"]
        assert result["created"] == int(i != 1) and result["skipped"] == int(i == 1)
    assert len(rows(login(app, 4))) == 5


def test_saved_keys_do_not_turn_on_any_adapter_or_queued_sync(studio, monkeypatch):
    app, c = studio
    admin = login(app,4)
    for source, _, _, keys, *_ in connectors.SOURCES:
        for key in keys:
            monkeypatch.setenv(key, "old-private-value")
        if keys:
            assert post(admin, f"/integrations/{source}/collect", account="me", rights_confirmed=True).status_code == 409
    cat = admin.get(BASE+"/integrations").json
    assert not cat["api_enabled"] and all(s["api_status"]=="disabled" and not s["fields"] for s in cat["items"])
    assert not admin.get(BASE+"/integrations/tiktok/accounts").json["configured"]
    for kind, p in [("connector", {"platform":"instagram"}), ("connector", {"platform":"tiktok"}),
                    ("tiktok_album", {"model_id":1, "mode":"live", "rights_confirmed":True,
                                      "limit":5, "download":False, "album_name":"Example", "model_owner":1})]:
        with app.extensions["mm_session"].begin() as db:
            db.add(Job(owner_id=4,kind=kind,payload=json.dumps(p)))
        assert jobs.run_once(app)
        job = latest(admin)
        assert job["status"] == "failed" and "sync is off" in job["error"],job
        if kind == "connector":
            assert post(admin, f"/jobs/{job['id']}/retry").status_code == 409
    assert not rows(admin)


@pytest.mark.parametrize("mode", ["metadata", "crawl", "url", "urls", "account", "public_media"])
def test_legacy_explicit_download_and_source_endpoint(studio, monkeypatch, mode):
    app, _ = studio
    admin = login(app, 4)
    calls = respond(monkeypatch, {PAGE:(200,"text/html",f'<img src="{FILE}">'.encode()),
                                   FILE:(200,"image/png",picture())})
    monkeypatch.setenv("MM_INSTAGRAM_ACCESS_TOKEN", "must-not-be-used")
    if mode in {"url", "account", "urls"}:
        monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
        res = admin.post(BASE+"/integrations/instagram/collect", headers=HEADERS,
                         json={"rights_confirmed":True, mode:[PAGE] if mode=="urls" else PAGE})
    else:
        res = submit(admin, mode=mode, download=True)
    assert res.status_code == 202 and jobs.run_once(app), res.json
    assert rows(admin)[0]["kind"]=="image" and len(calls)==4


@pytest.mark.parametrize("options", [
    {"limit":0},{"limit":51},{"limit":True},{"kind":"link"},{"platform":"fake"},
    {"rights_confirmed":False},{"rights_confirmed":1},{"urls":[FILE]*21},
    {"urls":[FILE,"https://127.0.0.1/private"]},{"urls":[PAGE+"?access_token=secret"]},
    {"urls":[FILE+"?X-Amz-Signature=secret"]},{"urls":["https://api.telegram.org/bot123:abc/getUpdates"]},
    {"urls":["https://graph.facebook.com/page"]},{"urls":["telegram://message"]},
])
def test_invalid_or_mixed_input_rejected_before_queue(studio,options):
    app,c=studio
    r=submit(c,**options)
    assert r.status_code == 400 and not jobs.run_once(app)
    assert "secret" not in r.text


def test_permissions_and_cancel_before_and_during_download(studio, monkeypatch):
    app,c=studio
    assert submit(c, model_id=2).status_code==403
    assert submit(login(app,3), model_id=1).status_code==403
    assert c.post(BASE+"/imports",json={"urls":[FILE],"mode":"public_media","rights_confirmed":True}).status_code==403
    assert submit(c,FILE,model_id=1).status_code==202
    def withdraw(url, *args, **kwargs):
        if url.endswith("/robots.txt"):
            return safe_http.Response(404,{},b"",url)
        with app.extensions["mm_session"].begin() as db:
            db.get(Model,1).consent_status="revoked"
        return safe_http.Response(200,{"content-type":"image/png"},picture(),url)
    monkeypatch.setattr(safe_http,"_one_request",withdraw)
    assert jobs.run_once(app) and latest(c)["status"]=="cancelled" and not rows(c)
    assert submit(c,FILE,model_id=1).status_code==409
    admin=login(app,4)
    assert submit(admin,FILE,model_id=3).status_code==202
    with app.extensions["mm_session"].begin() as db:
        db.get(Model,3).owner_id=2
    assert jobs.run_once(app) and latest(admin)["status"]=="cancelled" and not rows(admin)


@pytest.mark.parametrize("response", [(403,"text/html",b"denied"), (200,"text/html",b"<h1>Empty</h1>"),
                                   (200,"text/html",b'<img src="/not-an-image.png">')])
def test_blocked_or_invalid_never_creates_a_bookmark(studio, monkeypatch, response):
    app,c=studio
    respond(monkeypatch, {PAGE:response,"https://www.instagram.com/not-an-image.png":(200,"image/png",b"broken")})
    assert submit(c).status_code==202 and jobs.run_once(app)
    job=latest(c)
    assert job["status"]=="failed" and job["error"] and not rows(c),job
    assert "denied" not in job["error"]


def test_media_filter_and_real_video_normalization(studio,monkeypatch,tmp_path):
    app,c=studio
    out=tmp_path/"clip.mp4"
    subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","color=c=green:s=80x60:d=0.12",
                    "-c:v","mpeg4",str(out)],check=True)
    media="https://media.example.org/clip"
    markup=f'<img src="{FILE}"><video src="{media}"></video>'
    seen=respond(monkeypatch, {PAGE:(200,"text/html",markup.encode()),media:(200,"video/mp4",out.read_bytes())})
    assert submit(c,kind="video",limit=1).status_code==202 and jobs.run_once(app)
    assert FILE not in seen and latest(c)["result"]["created"]==1,latest(c)
    item,=rows(c)
    assert item["kind"]=="video" and item["width"]==80 and item["height"]==60


def test_partial_result_and_duplicate_retry(studio,monkeypatch):
    app,c=studio
    other="https://media.example.org/broken.png"
    html=f'<img src="{other}"><img src="{FILE}">'.encode()
    respond(monkeypatch,{PAGE:(200,"text/html",html), FILE:(200,"image/png",picture()),
                         other:(200,"image/png",b"garbage")})
    assert submit(c,limit=2).status_code==202 and jobs.run_once(app)
    job=latest(c)
    assert job["status"]=="succeeded" and job["result"]["failed"]==job["result"]["created"]==1,job
    assert job["result"]["warnings"] and len(rows(c))==1
