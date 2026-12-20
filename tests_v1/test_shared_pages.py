"""Exercise shared URLs through the real CMS API, SQLite, media store and worker."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
from threading import Barrier, BrokenBarrierError, Event

import pytest
from sqlalchemy import event, select

from modelmanager import api, connectors, jobs, safe_http, shared_extract
from modelmanager.models import Audit, Evidence, Job, Media, Model, SharedPage, User
from tests_v1.test_facebook_jobs import BASE, HEADERS, login, picture, respond, studio

SHARES = BASE + "/admin/shares"
ROOT = "https://example.org"
PAGE = ROOT + "/model/pati/"
UNKNOWN = ROOT + "/collection/entry/453"
HTML = ('<title>Pati García</title><script>alert(1)</script><h1>Pati García</h1>'
        '<img src="/a.jpg" onerror="b()"><dl><dt>Height</dt><dd>177 cm</dd></dl>'
        '<div id="bio">Fictional bio.</div>')


@pytest.fixture
def workspace(studio, monkeypatch):
    app, _ = studio

    def blocked(*args, **kwargs):
        pytest.fail("A share attempted a provider API call")

    monkeypatch.setattr(connectors, "collect", blocked)
    monkeypatch.setattr(connectors, "_api_json", blocked)
    return app, login(app, 4), app.extensions["mm_session"]


def submit(client, url=PAGE, **options):
    response = client.post(SHARES, json={"url": url, "rights_confirmed": True, **options}, headers=HEADERS)
    assert response.status_code == 202, response.json
    return response.json


def upload(client, raw=HTML.encode(), url=PAGE, **options):
    return client.post(SHARES, headers=HEADERS, data={
        "url": url, "rights_confirmed": "1", "file": (io.BytesIO(raw), "page.html"), **options})


def test_redirect_capture_keeps_source_and_creates_reviewed_private_draft(workspace, monkeypatch):
    app, admin, factory = workspace
    raw = HTML.encode("cp1252")
    calls = []

    def request(url, method, headers, body, max_bytes, timeout):
        calls.append(url)
        assert method == "GET" and not {"cookie", "authorization"} & {k.lower() for k in headers}
        if url.endswith("/robots.txt"):
            return safe_http.Response(404, {}, b"", url)
        if url == UNKNOWN:
            return safe_http.Response(302, {"location": PAGE}, b"", url)
        assert url == PAGE and max_bytes == 3 * 1024**2
        return safe_http.Response(200, {"content-type": "text/html; charset=windows-1252"}, raw, url)

    monkeypatch.setattr(safe_http, "_one_request", request)
    item = submit(admin, UNKNOWN)
    assert item["action"] == "inbox" and not calls
    assert jobs.run_once(app)
    assert calls == [ROOT + "/robots.txt", UNKNOWN, PAGE]
    page = SHARES + "/" + str(item["id"])
    detail = admin.get(page).json
    assert detail["status"] == "succeeded" and detail["action"] == "profile"
    assert detail["url"] == UNKNOWN and detail["final_url"] == PAGE
    assert detail["sha256"] == hashlib.sha256(raw).hexdigest() and detail["size_bytes"] == len(raw)
    assert detail["candidate"] == "Pati García" and detail["extracted"]["images"] == [ROOT + "/a.jpg"]
    source = admin.get(page + "/source")
    assert source.is_json and source.json["content"] == HTML
    assert source.headers["Cache-Control"] == "no-store"
    markup = admin.get(page + "/markup").json["content"]
    assert "<h1>Pati García</h1>" in markup
    assert all(word not in markup for word in ("<script", "onerror", "/a.jpg"))
    with factory() as db:
        assert db.get(SharedPage, item["id"]).source == raw
        assert db.scalar(select(Model).where(Model.name == "Pati García")) is None
    req = {"name": "Pati García", "fields": ["bio", "height_cm"]}
    assert admin.post(page + "/apply", headers=HEADERS, json=req).status_code == 400
    req["confirmed"] = True
    result = admin.post(page + "/apply", headers=HEADERS, json=req)
    assert result.status_code == 200 and result.json["evidence"] == 3
    assert admin.post(page + "/apply", headers=HEADERS, json=req).status_code == 409
    with factory() as db:
        model = db.get(Model, result.json["model_id"])
        assert (model.name, model.height_cm, model.bio) == ("Pati García", 177.0, "Fictional bio.")
        assert (model.visibility, model.status) == ("private", "draft")
        assert all(e.source_url == PAGE and e.status == "pending" for e in db.scalars(select(Evidence)))
    assert app.test_client().get(BASE + f"/models/{model.id}").status_code == 404


def test_html_endpoints_require_admin_and_mutations_require_csrf_and_permission(workspace):
    app, admin, _ = workspace
    assert upload(admin).status_code == 202 and jobs.run_once(app)
    for client, status in [(app.test_client(), 401), (login(app, 3), 403), (login(app, 1), 403)]:
        for path in ("", "/routes", "/1", "/1/source", "/1/markup"):
            r = client.get(SHARES + path)
            assert r.status_code == status and "Fictional bio" not in r.text
        if status == 403:
            assert upload(client).status_code == 403
            assert client.put(SHARES + "/routes", headers=HEADERS, json={"rules": []}).status_code == 403
            assert client.delete(SHARES + "/1", headers=HEADERS).status_code == 403
    for method, path in (("POST", ""), ("POST", "/match"), ("PUT", "/routes"),
                         ("POST", "/1/apply"), ("DELETE", "/1")):
        assert admin.open(SHARES + path, method=method, json={}).status_code == 403
    assert admin.post(SHARES, headers=HEADERS, json={"url": PAGE}).status_code == 400
    assert upload(admin, rights_confirmed="0").status_code == 400
    assert upload(admin, raw=b"invalid").status_code == 400
    assert upload(admin, raw=b"<table>" + b"x" * (3 * 1024**2)).status_code in (400, 413)
    assert upload(admin, action="media").status_code == 400
    assert admin.get(SHARES).json["total"] == 1


def test_custom_route_preview_save_and_reset(workspace):
    app, admin, factory = workspace
    rules = [{"domain": "example.org", "path": "/collection/entry/{name}", "action": "profile"}]
    test = {"url": UNKNOWN, "rules": rules}
    assert admin.post(SHARES + "/match", headers=HEADERS, json=test).json["action"] == "profile"
    assert admin.get(SHARES + "/routes").json["rules"] == []
    with factory() as db:
        assert db.scalar(select(Job)) is None
    assert admin.put(SHARES + "/routes", headers=HEADERS, json={"rules": rules}).status_code == 200
    assert admin.put(SHARES + "/routes", headers=HEADERS, json={"rules": [{}]}).status_code == 400
    assert login(app, 4).get(SHARES + "/routes").json["rules"] == rules
    item = submit(admin, UNKNOWN)
    assert item["action"] == "profile" and item["rule"].startswith("Rule 1")
    assert admin.put(SHARES + "/routes", headers=HEADERS, json={"rules": []}).status_code == 200
    assert admin.post(SHARES + "/match", headers=HEADERS, json={"url": UNKNOWN}).json["action"] == "inbox"
    assert admin.get(SHARES + "/1").json["action"] == "profile"


def test_offline_unknown_page_review_and_delete_preserves_model(workspace):
    app, admin, factory = workspace
    with factory.begin() as db:
        db.get(Model, 1).bio = "Reviewed biography."
    upload_result = upload(admin, url=UNKNOWN)
    assert upload_result.status_code == 202 and upload_result.json["action"] == "inbox"
    path = SHARES + "/1"
    assert admin.delete(path, headers=HEADERS).status_code == 409
    assert jobs.run_once(app)
    item = admin.get(path).json
    assert item["action"] == "inbox" and item["origin"] == "file" and item["status"] == "succeeded"
    assert admin.get(path + "/source").json["content"] == HTML
    req = {"model_id": 1, "fields": ["bio", "height_cm"], "confirmed": True}
    result = admin.post(path + "/apply", headers=HEADERS, json=req)
    assert result.status_code == 200 and result.json["applied"] == ["height_cm"]
    assert admin.get(SHARES + "?model_id=1&q=Pati").json["total"] == 1
    assert admin.delete(path, headers=HEADERS).status_code == 200
    assert admin.get(path + "/source").status_code == 404 and admin.get(SHARES).json["total"] == 0
    assert admin.post(BASE + "/jobs/1/retry", headers=HEADERS).status_code == 409
    with factory() as db:
        model = db.get(Model, 1)
        assert model.bio == "Reviewed biography." and model.name == "Studio 1" and model.height_cm == 177
        evidence = db.scalar(select(Evidence).where(Evidence.field == "bio"))
        assert evidence.value == "Fictional bio." and evidence.status == "pending"
        assert db.get(SharedPage, 1) is None and db.get(Job, 1).payload == "{}"


def test_bookmark_and_media_routes_use_standard_private_imports(workspace, monkeypatch):
    app, admin, factory = workspace
    image = ROOT + "/files/sample.png"
    calls = respond(monkeypatch, {image: (200, "image/png", picture())})
    rules = [{"domain": "example.org", "path": "/files/**", "action": "media"},
             {"domain": "*", "path": "/**", "action": "bookmark"}]
    assert admin.put(SHARES + "/routes", headers=HEADERS, json={"rules": rules}).status_code == 200
    for url, action in ((PAGE, "bookmark"), (image, "media")):
        item = submit(admin, url)
        assert item["action"] == action and not calls
        assert jobs.run_once(app)
        path = SHARES + "/" + str(item["id"])
        result = admin.get(path).json
        assert result["status"] == "succeeded" and result["import_result"]["created"] == 1
        assert admin.get(path + "/source").status_code == 404
    assert calls == [ROOT + "/robots.txt", image]
    with factory() as db:
        link, photo = db.scalars(select(Media).order_by(Media.id)).all()
        assert link.kind == "link" and link.source_url == PAGE
        assert photo.kind == "image" and photo.source_url == image and photo.path
        assert link.visibility == photo.visibility == "private"


def test_worker_rechecks_admin_after_extraction_before_saving(workspace, monkeypatch):
    app, admin, factory = workspace
    respond(monkeypatch, {PAGE: (200, "text/html", HTML.encode())})
    extract = shared_extract.extract_profile

    def revoke(*args, **kwargs):
        with factory.begin() as db:
            db.get(User, 4).role = "model"
        return extract(*args, **kwargs)

    monkeypatch.setattr(shared_extract, "extract_profile", revoke)
    submit(admin)
    assert jobs.run_once(app)
    with factory() as db:
        assert db.get(Job, 1).status == "cancelled" and db.get(SharedPage, 1).source is None
    assert admin.get(SHARES + "/1/source").status_code == 403


def test_repeated_concurrent_requests_share_one_job(workspace):
    app, _, factory = workspace
    start = Barrier(2, timeout=5)
    # Give overlapping, unprotected lookup-then-insert transactions a chance
    # to race. Correct serialization holds the writer lock until commit.
    reads = Barrier(2, timeout=0.4)

    def after_read(conn, cursor, statement, params, context, many):
        if "SELECT count(*)" in statement and "FROM mm_shared_pages" in statement:
            try:
                reads.wait()
            except BrokenBarrierError:
                pass

    def send(_):
        client = login(app, 4)
        start.wait()
        return submit(client)

    engine = app.extensions["mm_engine"]
    event.listen(engine, "after_cursor_execute", after_read)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(send, range(2)))
    finally:
        event.remove(engine, "after_cursor_execute", after_read)
    assert results[0]["job_id"] == results[1]["job_id"]
    with factory() as db:
        assert db.scalars(select(Job.id)).all() == [1]
        assert db.scalars(select(SharedPage.id)).all() == [1]
        assert len(db.scalars(select(Audit).where(Audit.action == "share.receive")).all()) == 1


def test_deleted_share_cannot_be_requeued_by_in_flight_retry(workspace, monkeypatch):
    app, admin, factory = workspace
    submit(admin)
    respond(monkeypatch, {PAGE: (403, "text/html", b"Access denied")})
    assert jobs.run_once(app)
    assert admin.get(SHARES + "/1").json["status"] == "failed"
    original, loaded, removed = api.own_job, Event(), Event()

    def pause(job_id):
        job = original(job_id)
        loaded.set()
        assert removed.wait(8)
        return job

    monkeypatch.setattr(api, "own_job", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(login(app, 4).post, BASE + "/jobs/1/retry", headers=HEADERS)
        try:
            assert loaded.wait(5)
            assert admin.delete(SHARES + "/1", headers=HEADERS).status_code == 200
        finally:
            removed.set()
        assert pending.result().status_code == 409
    with factory() as db:
        assert db.get(SharedPage, 1) is None and db.get(Job, 1).status != "queued"
    assert not jobs.run_once(app)
