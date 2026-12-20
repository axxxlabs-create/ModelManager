"""Offline CMS crawl tests use the real worker and temporary catalogs."""
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from sqlalchemy import func, select

from modelmanager import connectors, jobs, safe_http
from modelmanager.crawl_queue import CrawlQueue
from modelmanager.models import Job, Media, Model
from tests_v1.test_api_security import admin, app, register
from tests_v1.test_jobs_workflows import change, image_bytes, workspace


SEED = "https://example.org/start"
PAYLOAD = dict(urls=[SEED], mode="crawl", rights_confirmed=True, unlimited=True)


def queue(client, **options):
    response = change(client, "POST", "/imports", {**PAYLOAD, **options})
    assert response.status_code == 202, response.json
    return response.json["jobs"][0]


def latest(client):
    return client.get("/api/v1/jobs").json["items"][0]


def count(app):
    with app.extensions["mm_session"]() as db:
        return db.scalar(select(func.count()).select_from(Media))


def site(monkeypatch, serve, *, robots=None):
    requests = []
    def request(url, *args):
        requests.append(url)
        if url.endswith("/robots.txt"):
            return safe_http.Response(404 if robots is None else 200,
                                      {"content-type": "text/plain"}, robots or b"", url)
        page = serve(url)
        if isinstance(page, safe_http.Response):
            return page
        return safe_http.Response(200, {"content-type": "text/html"}, page.encode(), url)
    monkeypatch.setattr(safe_http, "_one_request", request)
    monkeypatch.setattr(connectors.RobotsPolicy, "wait", lambda *args: None)
    return requests


def test_only_authorized_admin_can_opt_in_to_regular_crawl(app, admin):
    member = register(app, admin, "reader_one")
    assert member.change("POST", "/imports", PAYLOAD).status_code == 403
    assert admin.change("POST", "/imports", PAYLOAD, csrf=False).status_code == 403
    for bad in (dict(unlimited="true"), dict(unlimited=1), dict(rights_confirmed=False),
                dict(mode="metadata"), dict(mode="bookmark"), dict(mode="public_media"),
                dict(urls=["https://www.facebook.com/gallery"]),
                dict(urls=[SEED, SEED + "?access_token=bad"]), dict(urls=["http://localhost/"])):
        assert admin.change("POST", "/imports", {**PAYLOAD, **bad}).status_code == 400
    assert admin.get("/jobs").json["items"] == []
    without = {key: value for key, value in PAYLOAD.items() if key != "unlimited"}
    job = admin.change("POST", "/imports", without).json["jobs"][0]
    assert job["unlimited"] is False
    with app.extensions["mm_session"]() as db:
        assert json.loads(db.get(Job, job["id"]).payload)["max_pages"] == 10


def test_spooling_keeps_order_and_unique_keys_on_disk(tmp_path, monkeypatch):
    with CrawlQueue(tmp_path) as q:
        for i in range(25000):
            url = f"{SEED}/{i}"
            assert q.add(url, i)
            assert not q.add(url)
            assert q.mark(url) and not q.mark(url) and q.mark(url, "visited")
        assert q.pending == q.seen == 25000
        assert not list(tmp_path.iterdir())
        for i in range(25000):
            assert q.pop() == (f"{SEED}/{i}", i)
        assert q.pending == 0 and q.pop() is None
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr("modelmanager.crawl_queue.shutil.disk_usage", lambda p: SimpleNamespace(free=100))
    with pytest.raises(OSError, match="storage is low"), CrawlQueue(tmp_path):
        pytest.fail("Should not start a crawl with no space")


def test_crawl_beyond_page_frontier_time_depth_and_media_limits(workspace, monkeypatch):
    app, client = workspace
    elapsed = [0]
    # Give the module its own clock so job leases and test timing are unchanged.
    monkeypatch.setattr(connectors, "time", SimpleNamespace(monotonic=lambda: elapsed[0]))
    def serve(url):
        elapsed[0] += 2
        path = urlsplit(url).path
        if path == "/start":
            return ('<a href="https://elsewhere.org/out">external</a>' +
                    ''.join(f'<a href="/{i}">{i}</a>' for i in range(510)))
        if path == "/522":
            return ''.join(f'<img src="/media/{i}.jpg" alt="Photo {i}">' for i in range(221))
        if int(path[1:]) >= 509:
            return f'<a href="/{int(path[1:]) + 1}">next</a>'
        return '<a href="/start#loop">back</a>'
    seen = site(monkeypatch, serve)
    job = queue(client, max_pages=1)
    assert job["unlimited"] is True and job["crawl_host"] == "example.org"
    assert jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "succeeded", job
    result = job["result"]
    assert result["pages_visited"] == 524 and result["pages_pending"] == 0
    assert result["created"] == count(app) == 221
    assert len(result["media_ids"]) == 50 and result["media_ids_truncated"]
    assert len(seen) == len(set(seen)) == 525 and elapsed[0] > 180
    assert all(urlsplit(link).hostname == "example.org" for link in seen)


def test_cancel_keeps_earlier_page_retry_deduplicates(workspace, monkeypatch):
    app, client = workspace
    job = queue(client)
    path = f"/jobs/{job['id']}"
    assert change(client, "POST", path + "/cancel", {}).json["job"]["status"] == "cancelled"
    assert not jobs.run_once(app)
    assert change(client, "POST", path + "/retry", {}).status_code == 200
    def serve(url):
        if url == SEED:
            return '<img src="/first.jpg"><a href="/next">more</a>'
        if latest(client)["attempts"] == 1:
            assert count(app) == 1 and latest(client)["result"]["created"] == 1
            assert change(client, "POST", path + "/cancel", {}).status_code == 200
        return '<img src="/first.jpg"><img src="/last.jpg">'
    site(monkeypatch, serve)
    assert jobs.run_once(app)
    stopped = latest(client)
    assert stopped["status"] == "cancelled" and stopped["result"]["created"] == count(app) == 1
    retry = change(client, "POST", path + "/retry", {}).json["job"]
    assert retry["result"] == {} and retry["unlimited"]
    assert jobs.run_once(app)
    done = latest(client)
    assert done["status"] == "succeeded" and done["result"]["skipped"] == 2
    assert done["result"]["created"] == 1 and count(app) == 2


def test_same_origin_redirects_and_allowed_file_host(workspace, monkeypatch):
    app, client = workspace
    def serve(url):
        if url == SEED:
            return ('<img src="https://cdn.example.net/a.png"><a href="/move">new</a>'
                    '<a href="/final">same</a><a href="/exit">outside</a>')
        if url.endswith("/a.png"):
            return safe_http.Response(200, {"content-type": "image/png"}, image_bytes(), url)
        if url.endswith("/final"):
            return '<img src="https://cdn.example.net/a.png">'
        if url.endswith(("/exit", "/move")):
            location = "https://external.org/" if url.endswith("/exit") else "/final"
            return safe_http.Response(302, {"location": location}, b"", url)
        pytest.fail("Unexpected request " + url)
    seen = site(monkeypatch, serve)
    model = change(client, "POST", "/models", {"name": "Test studio"}).json
    queue(client, download=True, model_id=model["id"])
    assert jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "succeeded" and job["result"]["errors"] == 1, job
    assert job["result"]["pages_visited"] == 3
    assert seen.count("https://example.org/final") == seen.count("https://cdn.example.net/a.png") == 1
    assert "https://cdn.example.net/robots.txt" in seen
    item, = client.get("/api/v1/media").json["items"]
    assert item["model_id"] == model["id"] and item["kind"] == "image" and item["visibility"] == "private"


def test_permission_withdrawn_between_pages(workspace, monkeypatch):
    app, client = workspace
    model = change(client, "POST", "/models", {"name": "Test studio"}).json
    job = queue(client, model_id=model["id"])
    def serve(url):
        if url == SEED:
            return '<img src="/first.jpg"><a href="/next">more</a>'
        with app.extensions["mm_session"].begin() as db:
            db.get(Model, model["id"]).consent_status = "revoked"
        return '<img src="/last.jpg">'
    site(monkeypatch, serve)
    assert jobs.run_once(app)
    assert latest(client)["status"] == "cancelled" and count(app) == 1
    assert change(client, "POST", f"/jobs/{job['id']}/retry", {}).status_code == 409


def test_workspace_robots_still_applies_and_429_stops_downloads(workspace, monkeypatch):
    app, client = workspace
    def serve(url):
        if url == SEED:
            return ('<meta name="robots" content="noimageindex"><img src="/blocked.png">'
                    '<img src="/another.png"><a href="/more">more</a>')
        assert url.endswith("blocked.png")
        return safe_http.Response(429, {}, b"", url)
    seen = site(monkeypatch, serve, robots=b"User-agent: *\nDisallow: /")
    queue(client, download=True, ignore_robots=True)
    assert jobs.run_once(app)
    assert latest(client)["status"] == "failed" and seen == ["https://example.org/robots.txt"]
    assert change(client, "PATCH", "/admin/settings", {"ignore_robots": True}).status_code == 200
    queue(client, download=True)
    assert jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "failed" and "429" in job["error"], job
    assert seen[1:] == [SEED, "https://example.org/blocked.png"] and count(app) == 0


def test_repeated_bad_file_is_still_a_failure(workspace, monkeypatch):
    app, client = workspace
    def serve(url):
        if url.endswith("/missing.jpg"):
            return safe_http.Response(404, {}, b"", url)
        return '<img src="/missing.jpg"><a href="/next">next</a>'
    requests = site(monkeypatch, serve)
    queue(client, download=True)
    jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "failed" and job["result"]["failed"] == 1
    assert requests.count("https://example.org/missing.jpg") == 1
    assert count(app) == 0


def test_cdn_rules_429_stops_remaining_downloads(workspace, monkeypatch):
    app, client = workspace
    visited = []
    def respond(url, *args):
        visited.append(url)
        if url == SEED:
            return safe_http.Response(200, {"content-type": "text/html"},
                b'<img src="https://cdn.example.net/a.png"><img src="/b.png">', url)
        assert url.endswith("/robots.txt")
        return safe_http.Response(429 if "cdn." in url else 404, {}, b"", url)
    monkeypatch.setattr(safe_http, "_one_request", respond)
    queue(client, download=True)
    jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "failed" and "429" in job["error"]
    assert visited == ["https://example.org/robots.txt", SEED, "https://cdn.example.net/robots.txt"]


def test_distinct_model_links_and_capped_evidence(workspace, monkeypatch):
    from modelmanager.models import Evidence
    app, client = workspace
    def serve(url):
        n = 0 if url == SEED else int(url.rsplit("/", 1)[1])
        linked = f'<a href="/{n + 1}">next</a>' if n < 31 else ''
        return ('<script type="application/ld+json">{"@type":"Person","height":180,'
                '"weight":' + "9" * 500 + '}</script><img src="/one.jpg">' + linked)
    site(monkeypatch, serve)
    for name in ["Test Studio A", "Test Studio B"]:
        mid = change(client, "POST", "/models", {"name": name}).json["id"]
        queue(client, model_id=mid)
        jobs.run_once(app)
        assert latest(client)["status"] == "succeeded"
        with app.extensions["mm_session"]() as db:
            assert db.scalar(select(func.count()).select_from(Media).where(Media.model_id == mid)) == 1
            assert db.scalar(select(func.count()).select_from(Evidence).where(Evidence.model_id == mid)) == 30


def test_pathological_child_and_robots_meta_do_not_end_crawl(workspace, monkeypatch):
    app, client = workspace
    monkeypatch.setattr(connectors, "MAX_EXPANDED_URL_BYTES", 150)
    def serve(url):
        if url == SEED:
            return '<a href="/big">big</a><a href="/denied">private</a><a href="/good">ok</a>'
        if url.endswith("/big"):
            return '<img srcset="' + ",".join(f"{n}.jpg" for n in range(50)) + '">'
        if url.endswith("/denied"):
            return '<meta name="Robots" content="NOIMAGEINDEX"><img src="/x.jpg">'
        return '<img src="/good.jpg">'
    site(monkeypatch, serve)
    queue(client)
    jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "succeeded" and job["result"]["pages_visited"] == 4
    assert job["result"]["errors"] == 2 and count(app) == 1
