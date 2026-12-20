"""Isolated ImageSpider crawl jobs. No external HTTP, DNS or background worker."""
import asyncio
import json
import threading
from urllib.parse import urlparse

import httpx
import pytest

BASE = "https://8.8.8.8/"


@pytest.fixture
def spider(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGESPIDER_DATA_DIR", str(tmp_path))
    from app import main as spider
    monkeypatch.setattr(spider, "DATA", tmp_path)
    monkeypatch.setattr(spider, "DB", tmp_path / "imagespider.sqlite3")
    monkeypatch.setattr(spider, "state", {})
    monkeypatch.setattr(spider, "start_queue_worker", lambda: None)
    monkeypatch.setattr(spider, "job_wakeup", threading.Event())
    async def sleep(seconds):
        pass
    monkeypatch.setattr(spider.asyncio, "sleep", sleep)
    spider.init()
    return spider


def row(spider, jid):
    with spider.conn() as db:
        return dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())


def page(url, body="", content_type="text/html", status=200):
    return httpx.Response(status, request=httpx.Request("GET", url),
                          headers={"content-type": content_type}, text=body)


@pytest.mark.parametrize("route", ["/api/crawl", "/api/jobs/crawl"])
def test_explicit_opt_in_only(spider, route):
    client = spider.app.test_client()
    for fields, expected in [
        ({}, (False, 200, 2, 40)),
        ({"max_pages": 5000, "max_depth": 100, "max_images": 200}, (False, 1000, 5, 100)),
        ({"unlimited": "1", "max_pages": 1, "max_depth": 0}, (True, None, None, None)),
    ]:
        result = client.post(route, data={"url": BASE, "delay": "0", **fields})
        assert result.status_code == 200
        job = json.loads(row(spider, result.json["job_id"])["payload"])
        assert (job["unlimited"], job["max_pages"], job["max_depth"], job["max_images"]) == expected
        assert job["delay"] == 1
    for bad in ("-1", "yes", ["0", "1"]):
        assert client.post(route, data={"url": BASE, "unlimited": bad}).status_code == 400
    assert client.post(route, data={"url": "http://localhost/", "unlimited": "1"}).status_code == 400


def test_unlimited_media_and_old_queued_job(spider, monkeypatch):
    client = spider.app.test_client()
    feed_links = "".join(f'<link rel="alternate" type="application/json" href="/{i}.json">' for i in range(10))
    body = ("".join(f'<img src="/{i}.jpg">' for i in range(115))
            + "".join(f'<video src="/{i}.mp4" poster="/poster{i}.jpg"></video>' for i in range(22))
            + feed_links + '<a href="/next">Next</a><a href="https://1.1.1.1/">Off-site</a>')
    requests = []
    async def fetch(url, **kwargs):
        requests.append(url)
        if url == BASE + "robots.txt":
            return page(url, status=404)
        if url.endswith(".json"):
            return page(url, json.dumps({"image": url + ".jpg"}), "application/json")
        if url == BASE + "next":
            return page(url, feed_links + '<img src="/1.jpg"><a href="/#start">Start</a>')
        return page(url, body)
    monkeypatch.setattr(spider, "bounded_public_response_async", fetch)
    old = spider.enqueue_job("crawl", dict(url=BASE, max_pages=1, max_depth=0, delay=1, max_images=2))
    spider.run_job(row(spider, old))
    assert row(spider, old)["status"] == "completed"
    assert (spider.state["visited"], spider.state["images"], spider.state["videos"]) == (1, 2, 20)
    requests.clear()
    jid = client.post("/api/crawl", data={"url": BASE, "unlimited": "1"}).json["job_id"]
    spider.run_job(row(spider, jid))
    job = row(spider, jid)
    assert job["status"] == "completed"
    assert "2 pages · 0 pending · 147 images · 22 videos · 0 errors" in job["progress"]
    assert requests == [BASE + "robots.txt", BASE] + [BASE + f"{i}.json" for i in range(10)] + [BASE + "next"]
    assert client.get("/api/stats").json["images"] == 147
    assert not list(spider.DATA.glob(".mm-crawl-*"))


def test_beyond_one_thousand_pages_and_depth_five(spider, monkeypatch):
    requests = []
    async def fetch(url, **kwargs):
        if url == BASE + "robots.txt":
            return page(url, status=404)
        requests.append(url)
        n = int(urlparse(url).path[1:] or "0")
        return page(url, f'<a href="/{n+1}">next</a>' if n < 1000 else '<a href="/">back</a>')
    monkeypatch.setattr(spider, "bounded_public_response_async", fetch)
    asyncio.run(spider.crawl(BASE, 1, 0, 1, 1, unlimited=True))
    assert len(requests) == len(set(requests)) == spider.state["visited"] == 1001
    assert spider.state["pending"] == spider.state["errors"] == 0


def test_probes_and_robots_cache(spider, monkeypatch):
    probes = []
    async def fetch(url, **kwargs):
        if url.endswith("/robots.txt"):
            return page(url, status=404)
        if kwargs.get("method") == "HEAD":
            probes.append(url)
            return page(url, content_type="image/png")
        if url != BASE:
            return page(url, content_type="image/png")
        return page(url, "".join(f'<a href="/photo/{i}">Picture</a>' for i in range(12)))
    monkeypatch.setattr(spider, "bounded_public_response_async", fetch)
    asyncio.run(spider.crawl(BASE, 1, 0, 1, 40))
    assert spider.state["images"] == len(probes) == 8
    probes.clear()
    asyncio.run(spider.crawl(BASE, 1, 0, 1, 40, unlimited=True))
    assert spider.state["images"] == len(probes) == 12
    cache = {}
    async def visit_origins():
        for i in range(1, 72):
            assert await spider.allowed(None, f"https://8.8.8.{i}/", cache)
    asyncio.run(visit_origins())
    assert len(cache) == 65 and cache["ignore_robots"] is False


def test_cancel_during_claim_and_during_request(spider, monkeypatch):
    client = spider.app.test_client()
    jid = client.post("/api/jobs/crawl", data={"url": BASE, "unlimited": "on"}).json["job_id"]
    api = f"/api/jobs/{jid}/"
    stale = row(spider, jid)
    assert client.post(api + "cancel").json["status"] == "cancelled"
    spider.run_job(stale)
    assert row(spider, jid)["status"] == "cancelled"
    assert client.post(api + "retry").status_code == 200
    observations = []
    async def fetch(url, **kwargs):
        if url == BASE + "robots.txt":
            return page(url, status=404)
        for i in range(61):
            spider.enqueue_job("index", {})
        observations.append(client.get("/api/jobs").json["jobs"][0]["id"])
        observations.append(client.post(api + "retry").status_code)
        observations.append(client.post(api + "cancel").json["status"])
        observations.append(client.post(api + "remove").status_code)
        observations.append(client.post(api + "retry").status_code)
        return page(url, '<a href="/other">Next</a>')
    monkeypatch.setattr(spider, "bounded_public_response_async", fetch)
    spider.run_job(row(spider, jid))
    assert observations == [jid, 409, "cancelling", 409, 409]
    assert row(spider, jid)["status"] == "cancelled"
    assert not spider.state["running"]
    assert spider.state["visited"] == 1
    assert client.post(api + "remove").status_code == 200
    assert not list(spider.DATA.glob(".mm-crawl-*"))


def test_storage_failure_stops_crawl(spider, monkeypatch):
    async def fetch(url, **kwargs):
        return page(url, '<img src="/one.jpg">')
    def disk_full(*args, **kwargs):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(spider, "bounded_public_response_async", fetch)
    monkeypatch.setattr(spider.CrawlQueue, "mark", disk_full)
    client = spider.app.test_client()
    jid = client.post("/api/jobs/crawl", data={"url": BASE, "unlimited": "1"}).json["job_id"]
    spider.run_job(row(spider, jid))
    job = row(spider, jid)
    assert job["status"] == "failed"
    assert "No space left" in job["message"]
    assert not spider.state["running"]
    assert not list(spider.DATA.glob(".mm-crawl-*"))


def test_rate_limit_interrupts_queue_and_keeps_discoveries(spider, monkeypatch):
    requests = []
    checks = []
    def check_space(queue):
        checks.append(queue.pending)
    async def fetch(url, **kwargs):
        requests.append(url)
        if url == BASE + "robots.txt":
            return page(url, status=404)
        if url == BASE:
            videos = '<video>' * 1000 + '<source type="video/mp4" src="/movie.mp4">' + '</video>' * 1000
            return page(url, videos + '<a href="/stop">Stop</a><a href="/other">Other</a>')
        return page(url, status=429)
    monkeypatch.setattr(spider, "bounded_public_response_async", fetch)
    monkeypatch.setattr(spider.CrawlQueue, "check_space", check_space)
    client = spider.app.test_client()
    jid = client.post("/api/jobs/crawl", data={"url": BASE, "unlimited": "1"}).json["job_id"]
    spider.run_job(row(spider, jid))
    job = row(spider, jid)
    assert job["status"] == "failed" and "HTTP 429" in job["message"]
    assert checks == [0, 1, 2]
    assert requests == [BASE + "robots.txt", BASE, BASE + "stop"]
    assert spider.state["videos"] == 1 and spider.state["images"] == 0
