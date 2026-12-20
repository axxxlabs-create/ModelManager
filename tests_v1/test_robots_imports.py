"""Exercise the global robots option with real CMS jobs and simulated publishers."""
import json

import pytest

from modelmanager import connectors, create_app, jobs, safe_http
from modelmanager.models import Model
from tests_v1 import test_duckduckgo_jobs as duck, test_eporner_api as directory
from tests_v1 import test_tiktok_albums as tiktok
from tests_v1.test_facebook_jobs import (
    BASE, HEADERS, ROOT, SIGNED, latest, login, picture, post, public, respond, rows, studio,
)
from tests_v1.test_profile_lookup import DATA, FO, PATH
from tests_v1.test_public_jobs import FILE, PAGE, submit


ROBOTS = "https://www.instagram.com/robots.txt"
DENY = (200, "text/plain", b"User-agent: *\nDisallow: /\n")
NO_INDEX = b'<meta name="robots" content="noimageindex">'
HTML = NO_INDEX + f'<img src="{FILE}">'.encode()
# The shared studio fixture replaces wait(). Exercise the real policy's delay path too.
REAL_WAIT = connectors.RobotsPolicy.wait


def configure(app, ignore=True):
    response = login(app, 4).patch(BASE + "/admin/settings", headers=HEADERS,
                                   json={"ignore_robots": ignore})
    assert response.status_code == 200 and response.json["ignore_robots"] is ignore


def test_already_running_worker_uses_saved_policy_when_queued_work_starts(studio, monkeypatch):
    app, client = studio
    worker = create_app({key: app.config[key] for key in
                         ("DATA_DIR", "DATABASE_URL", "TESTING", "INCLUDE_LEGACY")})
    monkeypatch.setattr(connectors.RobotsPolicy, "wait", REAL_WAIT)
    routes = {ROBOTS: DENY, PAGE: (200, "text/html", HTML), FILE: (200, "image/png", picture())}
    calls = respond(monkeypatch, routes)
    try:
        # A client-supplied job field cannot change the administrator's default.
        assert submit(client, ignore_robots=True).status_code == 202
        assert jobs.run_once(worker)
        assert calls == [ROBOTS] and "robots" in latest(client)["error"].lower()

        calls.clear()
        assert submit(client).status_code == 202
        configure(app)
        assert jobs.run_once(worker)
        assert calls == [PAGE, FILE] and latest(client)["status"] == "succeeded"
        image, = rows(client)
        assert image["visibility"] == "private" and image["source_url"] == PAGE

        # Reloading the source in the photo editor uses the same policy.
        calls.clear()
        refresh = post(client, f"/media/{image['id']}/source-lookup/refresh")
        assert refresh.status_code == 200 and calls == [PAGE]

        calls.clear()
        configure(app, False)
        routes[ROBOTS] = (404, "text/plain", b"")
        assert submit(client).status_code == 202 and jobs.run_once(worker)
        assert calls == [ROBOTS, PAGE] and latest(client)["status"] == "failed"
        assert "indexing" in latest(client)["error"].lower()
    finally:
        worker.extensions["mm_engine"].dispose()


@pytest.mark.parametrize("status,headers,body", [
    (403, {}, b"denied"),
    (429, {}, b"slow down"),
    (302, {"location": "https://127.0.0.1/private"}, b""),
    (302, {"location": "http://www.instagram.com/p/Sample/"}, b""),
    (200, {}, b"<title>Security check</title>" + HTML),
    (200, {}, b'<input type="password">' + HTML),
])
def test_enabled_still_blocks_restricted_requests(studio, monkeypatch, status, headers, body):
    app, client = studio
    configure(app)
    calls = []

    def response(url, *_):
        calls.append(url)
        return safe_http.Response(status, {"content-type": "text/html", **headers}, body, url)

    monkeypatch.setattr(safe_http, "_one_request", response)
    assert submit(client).status_code == 202 and jobs.run_once(app)
    assert calls == [PAGE] and latest(client)["status"] == "failed" and not rows(client)


def test_cached_directory_denial_and_profile_preview_follow_toggle(studio, monkeypatch):
    app, client = studio
    admin = login(app, 4)
    calls = respond(monkeypatch, {
        directory.ROBOTS: DENY, directory.PAGES[0]: (200, "text/html", directory.CARD),
        FO: (200, "text/html", b"<h1>Studio Example</h1><p>Height: 175 cm</p>"),
    })
    assert "robots" in directory.scan(admin, 1).json["error"].lower()
    assert calls == [directory.ROBOTS]
    calls.clear()
    configure(app)
    assert directory.scan(admin, 1).json["rows"]
    assert post(client, PATH, **DATA).json["fields"]["height_cm"] == "175"
    assert calls == [directory.PAGES[0], FO]
    calls.clear()
    configure(app, False)
    assert "robots" in directory.scan(admin, 1).json["error"].lower()
    assert directory.PAGES[0] not in calls


def test_generic_crawler_follows_safe_redirects_and_retains_page_scope(studio, monkeypatch):
    app, client = studio
    configure(app)
    origin = "https://studio.example.org"
    source = origin + "/"
    routes = {
        source: (302, {"location": "/gallery"}, b""),
        origin + "/gallery": (200, {"content-type": "text/html"},
                             b'<a href="https://another.example.org/">Other</a><a href="/more">Next</a>'),
        origin + "/more": (200, {"content-type": "text/html"}, f'<img src="{FILE}">'.encode()),
        FILE: (200, {"content-type": "image/png"}, picture()),
    }
    calls = []

    def request(url, *_):
        calls.append(url)
        return safe_http.Response(*routes[url], url)

    monkeypatch.setattr(safe_http, "_one_request", request)
    options = dict(mode="crawl", max_pages=3, download=True)
    assert submit(client, source, **options).status_code == 403
    admin = login(app, 4)
    assert submit(admin, source, **options).status_code == 202 and jobs.run_once(app)
    assert calls == [source, origin + "/gallery", origin + "/more", FILE]
    assert rows(admin)[0]["kind"] == "image"


@pytest.mark.parametrize("revoked", [False, True])
def test_denied_facebook_job_only_offers_retry_while_authorized(studio, monkeypatch, revoked):
    app, client = studio
    rules = ROOT + "/robots.txt"
    calls = respond(monkeypatch, {
        rules: DENY, ROOT + "/sample": (200, "text/html", f'<img src="{SIGNED}">'.encode()),
        SIGNED: (200, "image/png", picture()),
    })
    assert public(client, limit=1).status_code == 202 and jobs.run_once(app)
    job = latest(client)
    assert job["policy_blocked"] and not job["can_retry_online"] and calls == [rules]
    configure(app)
    assert latest(client)["can_retry_online"] and not jobs.run_once(app)
    endpoint = f"/jobs/{job['id']}/retry"
    if revoked:
        with app.extensions["mm_session"].begin() as db:
            db.get(Model, 1).consent_status = "revoked"
        assert not latest(client)["can_retry_online"]
        assert post(client, endpoint).status_code == 409 and calls == [rules]
    else:
        assert post(client, endpoint).status_code == 200 and jobs.run_once(app)
        assert latest(client)["result"]["created"] == 1
        assert calls == [rules, ROOT + "/sample", SIGNED]


def test_tiktok_download_skips_page_and_cdn_rules(studio, monkeypatch):
    app, _ = studio
    configure(app)
    item = {"id": tiktok.SECOND, "author": {"uniqueId": "studio"},
            "imagePost": {"images": [{"imageURL": {"urlList": [tiktok.PHOTO]}}]}}
    payload = {"__DEFAULT_SCOPE__": {"webapp.video-detail": {"itemInfo": {"itemStruct": item}}}}
    page = '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">' + json.dumps(payload) + "</script>"
    calls = respond(monkeypatch, {
        tiktok.TWO: (200, "text/html", page.encode()),
        tiktok.PHOTO: (200, "image/png", picture("blue")),
    })
    task = tiktok.send(tiktok.client(app), links=[tiktok.TWO], download=True)
    assert tiktok.completed(app, task)["added"] == 2
    assert calls == [tiktok.TWO, tiktok.PHOTO]


def test_duckduckgo_publisher_download_skips_robots(studio, monkeypatch):
    app, client = studio
    configure(app)
    calls = duck.respond(monkeypatch)
    assert duck.queue(client, limit=1).status_code == 202 and jobs.run_once(app)
    assert latest(client)["result"]["saved"] == 1
    assert any(url.startswith("https://images.example.com/") for url in calls)
    assert all("/robots.txt" not in url for url in calls)
