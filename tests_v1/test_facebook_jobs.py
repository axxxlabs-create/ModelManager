"""No external requests. Use the real API, jobs, database and media pipeline."""
import base64
import io
import os
from pathlib import Path
import subprocess
import time
import zipfile

import pytest
from PIL import Image
from sqlalchemy import select

from modelmanager import create_app, facebook_jobs as fb, facebook_public, jobs, safe_http
from modelmanager.models import Job, Media, Model, User

BASE = "/api/v1"
FB = "/imports/facebook"
HEADERS = {"X-CSRF-Token": "fb-test"}
ROOT = "https://www.facebook.com"
CDN = "https://scontent.demo.fbcdn.net"
SIGNED = CDN + "/sample.jpg?sig=temporary-private-link"


def picture(color="salmon"):
    out = io.BytesIO()
    Image.new("RGB", (144, 110), color).save(out, "PNG")
    return out.getvalue()


def zipped(items):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for i, (suffix, data) in enumerate(items):
            z.writestr(f"photos/{i}.{suffix}", data)
    out.seek(0)
    return out


def login(app, uid):
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(mm_uid=uid, mm_sv=1, mm_csrf="fb-test")
    return client


def post(c, url, **fields):
    return c.post(BASE+url, headers=HEADERS, json=fields)


def public(c, **fields):
    return post(c, FB, **dict({"sources": ["@Sample"], "model_id": 1, "rights_confirmed": True}, **fields))


def archive(c, file, name="export.zip", **fields):
    data = dict({"model_id":"1", "rights_confirmed":"1", "file":(file, name)}, **fields)
    return c.post(BASE+FB+"/archive", headers=HEADERS, data=data)


def latest(c):
    return c.get(BASE+"/jobs").json["items"][0]


def rows(c):
    return c.get(BASE+"/media").json["items"]


@pytest.fixture()
def studio(tmp_path, monkeypatch):
    app = create_app({"DATA_DIR": str(tmp_path), "DATABASE_URL": "sqlite:///"+str(tmp_path/"catalog.sqlite"),
                      "TESTING": True, "INCLUDE_LEGACY": False, "DISABLE_RATE_LIMIT": True})
    with app.extensions["mm_session"].begin() as db:
        for uid, role in enumerate(["model", "model", "user", "administrator"], 1):
            db.add(User(id=uid, username="test"+str(uid), password_hash="unused", role=role))
        db.flush()
        for mid, uid in [(1, 1), (2, 2), (3, 1)]:
            db.add(Model(id=mid, slug="studio-"+str(mid), name="Studio "+str(mid), owner_id=uid))
    monkeypatch.setattr(safe_http, "_one_request", lambda *a, **k: pytest.fail("Unexpected network access"))
    monkeypatch.setattr("modelmanager.connectors.RobotsPolicy.wait", lambda *a: None)
    yield app, login(app, 1)
    app.extensions["mm_engine"].dispose()


def inbox(app):
    return list((Path(app.config["DATA_DIR"])/"facebook-inbox").glob("*"))


def respond(monkeypatch, routes):
    seen = []
    def request(url, method, headers, body, max_bytes, timeout):
        assert method == "GET" and not {"cookie","authorization"}.intersection(k.lower() for k in headers)
        seen.append(url)
        if url.endswith("/robots.txt") and url not in routes:
            return safe_http.Response(200, {"content-type":"text/plain"}, b"User-agent: *\nAllow: /", url)
        status, mime, data = routes[url]
        return safe_http.Response(status, {"content-type":mime}, data, url)
    monkeypatch.setattr(safe_http, "_one_request", request)
    return seen


def test_real_public_queue_discovery_bytes_private_dedup_and_different_models(studio, monkeypatch):
    app, c = studio
    seen = respond(monkeypatch, {
        ROOT+"/sample": (200, "text/html", f'<a href="/sample/photos">Gallery</a><img src="{SIGNED}">'.encode()),
        ROOT+"/sample/photos": (200, "text/html", f'<img src="{CDN}/blue.png"><img src="{CDN}/bad.jpg">'.encode()),
        SIGNED: (200, "image/png", picture()), CDN+"/blue.png": (200, "image/png", picture("blue")),
        CDN+"/bad.jpg": (200, "image/jpeg", b"not an image")})
    result = public(c, sources=["@Sample", "https://m.facebook.com/sample?ref=test"])
    assert result.status_code == 202 and len(result.json["jobs"]) == 1
    assert result.json["jobs"][0]["facebook"] == {"model_id":1, "model_name":"Studio 1", "source":ROOT+"/sample"}
    assert not seen and jobs.run_once(app)
    first = latest(c)
    assert first["status"] == "succeeded" and first["progress"] == 100, first
    assert [first["result"][k] for k in ["pages","created","failed","skipped"]] == [2, 2, 1, 0]
    assert "temporary-private-link" not in str(first)
    assert len(rows(c)) == 2 and not rows(login(app, 2))
    for image in rows(c):
        assert image["model_id"] == 1 and image["visibility"] == "private" and image["kind"] == "image"
        assert image["source_platform"] == "facebook" and image["source_url"] in {ROOT+"/sample",ROOT+"/sample/photos"}
        assert app.test_client().get(image["file_url"]).status_code == 404
        assert c.get(image["file_url"]).status_code == 200
    for mid in [1, 3]:
        assert public(c, model_id=mid, limit=1).status_code == 202
        assert jobs.run_once(app)
        assert latest(c)["result"]["skipped"] == int(mid == 1)
    assert len(rows(c)) == 3


def test_direct_links_kept_out_of_database_and_cleaned(studio, monkeypatch):
    app, c = studio
    seen = respond(monkeypatch, {SIGNED:(200, "image/png", picture()), CDN+"/other.png":(403,"text/html",b"")})
    args = dict(model_id=1, links=[SIGNED, SIGNED, CDN+"/other.png"], rights_confirmed=True)
    result = post(c, FB+"/direct", **args)
    assert result.status_code == 202
    assert len(inbox(app)) == 1 and (inbox(app)[0].stat().st_mode & 0o777) == 0o600
    assert jobs.run_once(app) and seen.count(SIGNED) == 1 and not inbox(app)
    job = latest(c)
    assert job["result"]["created"] == job["result"]["failed"] == 1, job
    assert "temporary-private-link" not in str(job)
    with app.extensions["mm_session"]() as db:
        assert "temporary-private-link" not in db.get(Job, job["id"]).payload
        assert db.scalar(select(Media)).source_url == ""
    for link in ("https://127.0.0.1/img","http://scontent.xx.fbcdn.net/123.png",CDN+"/x?access_token=key",
                 "https://example.org/abc", "https://fbcdn.net.bad.example/image.jpg"):
        assert post(c, FB+"/direct", **dict(args,links=[SIGNED,link])).status_code == 400
    assert not inbox(app)


def test_robots_block_and_retry_empty_is_failure(studio, monkeypatch):
    app, c = studio
    routes = {ROOT+"/robots.txt": (200, "text/plain", b"User-agent: *\nDisallow: /")}
    seen = respond(monkeypatch, routes)
    assert public(c).status_code == 202 and jobs.run_once(app)
    first = latest(c)
    assert first["status"] == "failed" and "robots" in first["error"].lower()
    assert seen == [ROOT+"/robots.txt"] and rows(c) == []
    routes.clear()
    routes[ROOT+"/sample"] = (200, "text/html", b"<title>Sample</title>")
    assert post(c,f'/jobs/{first["id"]}/retry').status_code == 200 and jobs.run_once(app)
    assert latest(c)["status"] == "failed" and latest(c)["attempts"] == 2 and not rows(c)


def test_limit_response_pauses_remaining_sources(studio, monkeypatch):
    app,c = studio
    seen = respond(monkeypatch, {ROOT+"/sample": (429, "text/html", b"")})
    result = public(c, sources=["sample","second"])
    assert len(result.json["jobs"]) == 2
    assert jobs.run_once(app) and jobs.run_once(app)
    assert seen == [ROOT+"/robots.txt",ROOT+"/sample"]
    assert all(x["status"] == "failed" for x in c.get(BASE+"/jobs").json["items"])
    assert public(c).status_code in {400, 429}
    assert archive(c, zipped([("png",picture())])).status_code == 202 and jobs.run_once(app)
    assert latest(c)["status"] == "succeeded"


def test_offline_zip_limits_filter_validation_duplicates_cancel_and_cleanup(studio, tmp_path):
    app,c = studio
    raw = zipped([("jpg",picture()), ("txt",b"private"), ("mp4",b"bad video"), ("png",picture()), ("jpeg",picture("blue"))])
    assert archive(c,raw,kind="image",limit="2").status_code == 202
    assert len(inbox(app)) == 1
    assert jobs.run_once(app)
    job = latest(c)
    assert job["status"] == "succeeded" and job["result"]["created"] == job["result"]["skipped"] == 1, job
    assert job["result"]["failed"] == 0 and job["result"]["warnings"] and not inbox(app)
    assert archive(c, io.BytesIO(b"broken")).status_code == 202
    assert jobs.run_once(app) and latest(c)["status"] == "failed" and not inbox(app)
    assert post(c, f'/jobs/{latest(c)["id"]}/retry').status_code == 409
    assert archive(c, zipped([("png", picture())])).status_code == 202
    path = inbox(app)[0]
    other = path.parent / ("0"*40+".zip")
    other.touch()
    for file in [path, other]:
        os.utime(file,(time.time()-4000,)*2)
    fb.clean_inbox(app)
    assert not other.exists() and path.exists()
    assert post(c,f'/jobs/{latest(c)["id"]}/cancel').status_code == 200 and not inbox(app)
    assert not jobs.run_once(app)


def test_archive_mhtml_does_not_go_online(studio):
    app,c = studio
    raw = (b'Snapshot-Content-Location: https://www.facebook.com/sample?ref=hidden\r\n'
           b'Content-Type: multipart/related; boundary="fb"\r\n\r\n--fb\r\nContent-Type: text/html\r\n\r\n'
           b'<img src="https://elsewhere.example/private">\r\n--fb\r\nContent-Type: image/png\r\n'
           b'Content-Location: '+SIGNED.encode()+b'\r\nContent-Transfer-Encoding: base64\r\n\r\n'
           +base64.b64encode(picture())+b'\r\n--fb--\r\n')
    assert archive(c, io.BytesIO(raw), "snap.MHTML").status_code == 202 and jobs.run_once(app)
    assert latest(c)["status"] == "succeeded", latest(c)
    assert rows(c)[0]["source_url"] == ROOT+"/sample" and not inbox(app)


def test_real_video_pipeline_and_direct_filter(studio, monkeypatch, tmp_path):
    app,c = studio
    video = tmp_path/"sample.mp4"
    subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","color=blue:s=160x120:d=0.4",
                    "-c:v","mpeg4",str(video)], check=True)
    url = CDN+"/media?sig=private"
    respond(monkeypatch, {SIGNED:(200,"image/png",picture()),url:(200,"video/mp4",video.read_bytes())})
    r = post(c, FB+"/direct",links=[SIGNED,url],kind="video",model_id=1,rights_confirmed=True)
    assert r.status_code == 202 and jobs.run_once(app)
    assert latest(c)["result"]["skipped"] == 1 and latest(c)["result"]["created"] == 1, latest(c)
    assert rows(c)[0]["kind"] == "video" and len(rows(c)) == 1


def test_model_ownership_permissions_csrf_and_private_queue(studio):
    app,c = studio
    assert c.post(BASE+FB,json={}).status_code == 403
    assert public(app.test_client()).status_code == 403
    assert public(login(app,3)).status_code == 403
    assert public(c, model_id=2).status_code == 403
    assert archive(c, io.BytesIO(b"1"), model_id="2").status_code == 403
    assert archive(c, io.BytesIO(b"1"), rights_confirmed="0").status_code == 400
    assert archive(c, io.BytesIO(b""), "foo.html").status_code == 400
    assert not inbox(app)
    assert public(login(app,4), model_id=2).status_code == 202
    assert not c.get(BASE+"/jobs").json["items"]
    with app.extensions["mm_session"].begin() as db:
        db.get(Model,1).consent_status="revoked"
    assert public(c).status_code == 409


def test_invalid_batch_atomic(studio):
    app,c = studio
    for bad in (dict(sources=[]),dict(sources=["valid","https://other.example/"]),dict(sources=["sample"]*21),
                dict(rights_confirmed="yes"),dict(model_id=None),dict(limit=101),dict(max_pages=16),dict(kind="link")):
        assert public(c,**bad).status_code == 400
    assert not jobs.run_once(app)


@pytest.mark.parametrize("change", ["transfer","suspend","archive","revoke","demote"])
def test_permissions_checked_again_in_worker(studio,change):
    app,c = studio
    assert archive(c,zipped([("png",picture())])).status_code == 202
    with app.extensions["mm_session"].begin() as db:
        m, user = db.get(Model,1), db.get(User,1)
        if change == "suspend":
            user.status = "suspended"
        elif change == "transfer":
            m.owner_id = 2
        elif change == "revoke":
            m.consent_status = "revoked"
        elif change == "archive":
            m.status = "archived"
        else:
            user.role = "user"
    assert jobs.run_once(app)
    admin = login(app,4)
    assert latest(admin)["status"] == "cancelled" and not rows(admin) and not inbox(app)


def test_cancel_during_download_never_assigns(studio,monkeypatch):
    app,c = studio
    r = post(c,FB+"/direct",model_id=1,links=[SIGNED],rights_confirmed=True)
    job = r.json["jobs"][0]
    def cancel(*a,**k):
        with app.extensions["mm_session"].begin() as db:
            db.get(Job,job["id"]).cancel_requested=True
        return picture(),"image/png"
    monkeypatch.setattr(facebook_public, "download",cancel)
    assert jobs.run_once(app)
    assert not rows(c) and latest(c)["status"] == "cancelled" and not inbox(app)


def test_zip_download_streams_only_fresh_files_and_rechecks_permissions(studio):
    app, c = studio
    noise = io.BytesIO()
    Image.frombytes("RGB", (420,420), os.urandom(420*420*3)).save(noise, "PNG")
    batch = zipped([("png", picture()), ("png", noise.getvalue()), ("jpg", picture())])
    job = archive(c,batch).json["jobs"][0]
    url = BASE + f'/jobs/{job["id"]}/facebook.zip'
    assert c.get(url).status_code == 409
    assert jobs.run_once(app)
    assert app.test_client().get(url).status_code == 401
    assert login(app,2).get(url).status_code == 403
    result = c.get(url)
    assert result.status_code == 200 and result.mimetype == "application/zip"
    assert "attachment" in result.headers["Content-Disposition"]
    assert len(result.data) > 128*1024
    with zipfile.ZipFile(io.BytesIO(result.data)) as bundle:
        assert bundle.testzip() is None and len(bundle.namelist()) == 2
        for name in bundle.namelist():
            assert name.startswith("facebook-1-") and name.endswith(".jpg")
            with Image.open(io.BytesIO(bundle.read(name))) as img:
                assert img.format == "JPEG"
    with app.extensions["mm_session"].begin() as db:
        db.scalar(select(Media)).model_id = 3
    assert c.get(url).status_code == 409
    with app.extensions["mm_session"].begin() as db:
        db.get(Model,1).owner_id = 2
    assert c.get(url).status_code == 403


def test_direct_links_large_request_and_cleanup(studio):
    app,c = studio
    links = [f"{CDN}/{n}.jpg?exp="+"x"*3100 for n in range(100)]
    result = post(c,FB+"/direct",model_id=1,links=links,rights_confirmed=True,limit=100)
    assert result.status_code == 202, result.json
    assert inbox(app)[0].stat().st_size > 256*1024
    assert post(c, "/imports", links=links).status_code == 413
    assert post(c,f'/jobs/{latest(c)["id"]}/cancel').status_code == 200 and not inbox(app)


def test_long_retry_after_respected(studio,monkeypatch):
    app,c = studio
    def limited(*args, **kwargs):
        exc = facebook_public.RateLimited()
        exc.retry_after = 3600
        raise exc
    monkeypatch.setattr(facebook_public, "discover",limited)
    assert public(c).status_code == 202 and jobs.run_once(app)
    r=public(c)
    assert r.status_code == 429 and "60 min" in r.json["error"]


@pytest.mark.parametrize("status,policy_blocked", [(200, True), (403, True), (503, False), (302, False)])
def test_queue_distinguishes_denial_from_unavailable_rules(studio, monkeypatch, status, policy_blocked):
    app, client = studio
    rules = ROOT + "/robots.txt"
    seen = respond(monkeypatch, {rules: (status, "text/plain", b"User-agent: *\nDisallow: /")})
    assert public(client).status_code == 202 and jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "failed" and job["policy_blocked"] is policy_blocked
    assert job["can_import"] and seen == [rules] and not rows(client)
    if status == 200:
        # 1.4.0 stored only the denial message, with a different ending.
        with app.extensions["mm_session"].begin() as db:
            db.get(Job, job["id"]).error = "Facebook's robots policy does not permit this request. Use an authorized export."
        assert latest(client)["policy_blocked"]
    with app.extensions["mm_session"].begin() as db:
        db.get(Model, 1).consent_status = "revoked"
    assert not latest(client)["can_import"]
    assert archive(client, zipped([("png", picture())])).status_code == 409
