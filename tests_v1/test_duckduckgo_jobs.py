"""Real Flask/SQLite/worker/image path with fictional models and stubbed HTTP."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from modelmanager import duckduckgo_images as ddg, duckduckgo_jobs as module, jobs, safe_http
from modelmanager.models import Job, Media, Model, Setting, User
from tests_v1.test_facebook_jobs import HEADERS, login, picture, studio

API = "/api/v1/models/1/duckduckgo"


def queue(client, **values):
    return client.post(API + "/scrape", headers=HEADERS,
        json={"keywords": [], "limit": 3, "safesearch": "moderate", "rights_confirmed": True, **values})


def getjob(client, job_id):
    return next(row for row in client.get("/api/v1/jobs").json["items"] if row["id"] == job_id)


def respond(monkeypatch, *, blocked=False, on_image=None, second_block=False):
    calls = []
    def request(url, method, headers, body, max_bytes, timeout):
        calls.append(url)
        parts = urlsplit(url)
        q = parse_qs(parts.query)
        if parts.path == "/robots.txt":
            content, mime, status = b"User-agent: *\nAllow: /", "text/plain", 200
        elif parts.hostname == "duckduckgo.com":
            if blocked or (second_block and q.get("q", [""])[0].endswith("second")):
                content, mime, status = b"challenge", "text/html", 202
            elif parts.path == "/":
                content, mime, status = b"<script>vqd='4-secret-token';</script>", "text/html", 200
            else:
                payload = {"results": [{"image": f"https://images.example.com/{i}.png?sig=private-input",
                    "url": "https://publisher.example.com/profile", "title": f"Fictional image {i}"} for i in range(3)]}
                content, mime, status = json.dumps(payload).encode(), "application/json", 200
        else:
            if on_image:
                on_image(url)
            content, mime, status = (b"corrupt" if parts.path == "/2.png" else picture()), "image/png", 200
        return safe_http.Response(status, {"content-type": mime}, content, url)
    monkeypatch.setattr(safe_http, "_one_request", request)
    monkeypatch.setattr(ddg.time, "sleep", lambda seconds: None)
    return calls


def test_settings_persist_per_model_with_no_network_and_current_name(studio):
    app, client = studio
    assert client.get(API).json["settings"] == ddg.DEFAULTS
    saved = client.put(API, headers=HEADERS, json={"keywords": ["portrait", "studio photo"], "limit": 9, "safesearch": "off"})
    assert saved.status_code == 200 and saved.json["queries"] == ['"Studio 1" portrait', '"Studio 1" studio photo']
    assert client.get(API).json["settings"] == saved.json["settings"]
    assert client.get("/api/v1/models/3/duckduckgo").json["settings"] == ddg.DEFAULTS
    with app.extensions["mm_session"].begin() as db:
        db.get(Model, 1).name = "River North"
    result = queue(client, keywords=["studio photo"], model_name="attacker", queries=["changed"])
    assert result.status_code == 202 and result.json["job"]["queries"] == ['"River North" studio photo']
    with app.extensions["mm_session"]() as db:
        job = db.get(Job, result.json["job"]["id"])
        payload = json.loads(job.payload)
        assert payload["model_name"] == "River North" and payload["model_owner"] == 1


def test_login_role_ownership_csrf_permission_and_closed_destination(studio):
    app, client = studio
    assert app.test_client().get(API).status_code == 401
    for uid in (2, 3):
        actor = login(app, uid)
        assert actor.get(API).status_code == 403
        assert queue(actor).status_code == 403
    assert client.post(API + "/scrape", json={"rights_confirmed": True}).status_code == 403
    assert client.put(API, json={"keywords": []}).status_code == 403
    assert queue(client, rights_confirmed=False).status_code == 400
    assert queue(client, limit=True).status_code == 400
    with app.extensions["mm_session"].begin() as db:
        db.get(Model, 1).consent_status = "revoked"
    assert queue(client).status_code == 409
    with app.extensions["mm_session"]() as db:
        assert db.scalar(select(Job)) is None


def test_real_worker_download_dedup_private_provenance_and_bad_image(studio, monkeypatch):
    app, client = studio
    calls = respond(monkeypatch)
    result = queue(client)
    assert result.status_code == 202 and not calls
    job_id = result.json["job"]["id"]
    assert jobs.run_once(app)
    job = getjob(client, job_id)
    assert job["status"] == "succeeded", job
    assert {k: job["result"][k] for k in ("created", "saved", "skipped", "failed")} == {
        "created": 1, "saved": 1, "skipped": 1, "failed": 1}
    assert "private-input" not in str(job) and "secret-token" not in str(job)
    with app.extensions["mm_session"]() as db:
        media = db.scalars(select(Media)).one()
        assert (media.model_id, media.visibility, media.review_state, media.biometric_consent) == (1, "private", "unreviewed", False)
        assert media.source_url == "https://publisher.example.com/profile" and media.source_platform == module.KIND
        assert '"Studio 1"' in media.description and "private-input" not in media.description
    listed = client.get("/api/v1/media").json["items"]
    assert len(listed) == 1 and client.get(listed[0]["file_url"]).status_code == 200
    assert app.test_client().get(listed[0]["file_url"]).status_code == 404
    calls.clear()
    repeat = queue(client, limit=1).json["job"]["id"]
    assert jobs.run_once(app)
    assert getjob(client, repeat)["result"]["skipped"] == 1
    assert not any("images.example.com" in url for url in calls)


def test_active_job_blocks_repeated_clicks_and_is_reported(studio):
    _, client = studio
    first = queue(client)
    assert first.status_code == 202 and queue(client).status_code == 409
    assert client.get(API).json["active_job"]["id"] == first.json["job"]["id"]


def test_concurrent_queue_has_single_winner(studio):
    app, _ = studio
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: queue(login(app, 1)).status_code, range(2)))
    assert sorted(outcomes) == [202, 409]
    with app.extensions["mm_session"]() as db:
        assert len(db.scalars(select(Job)).all()) == 1


@pytest.mark.parametrize("change", ["revoke", "owner", "role", "suspend", "name"])
def test_permission_rechecked_before_network(studio, monkeypatch, change):
    app, client = studio
    job_id = queue(client).json["job"]["id"]
    with app.extensions["mm_session"].begin() as db:
        if change == "revoke":
            db.get(Model, 1).consent_status = "revoked"
        elif change == "owner":
            db.get(Model, 1).owner_id = 2
        elif change == "role":
            db.get(User, 1).role = "user"
        elif change == "name":
            db.get(Model, 1).name = "Changed Name"
        else:
            db.get(User, 1).status = "suspended"
    calls = respond(monkeypatch)
    assert jobs.run_once(app) and not calls
    with app.extensions["mm_session"]() as db:
        assert db.get(Job, job_id).status == "cancelled" and db.scalar(select(Media)) is None


def test_revocation_during_download_prevents_commit(studio, monkeypatch):
    app, client = studio
    job_id = queue(client, limit=1).json["job"]["id"]
    def revoke(_):
        with app.extensions["mm_session"].begin() as db:
            db.get(Model, 1).consent_status = "revoked"
    respond(monkeypatch, on_image=revoke)
    assert jobs.run_once(app)
    with app.extensions["mm_session"]() as db:
        assert db.get(Job, job_id).status == "cancelled" and db.scalar(select(Media)) is None


def test_blocked_search_stops_and_cooldown_prevents_retry(studio, monkeypatch):
    app, client = studio
    job_id = queue(client).json["job"]["id"]
    calls = respond(monkeypatch, blocked=True)
    assert jobs.run_once(app) and len(calls) == 1
    job = getjob(client, job_id)
    assert job["status"] == "failed" and "restricted" in job["error"]
    assert queue(client).status_code == 429
    assert client.post(f"/api/v1/jobs/{job_id}/retry", headers=HEADERS, json={}).status_code == 429


def test_partial_results_preserved_when_second_query_blocked(studio, monkeypatch):
    app, client = studio
    job_id = queue(client, keywords=["first", "second"], limit=2).json["job"]["id"]
    respond(monkeypatch, second_block=True)
    assert jobs.run_once(app)
    job = getjob(client, job_id)
    assert job["status"] == "failed" and job["result"]["saved"] == 1
    assert len(client.get("/api/v1/media").json["items"]) == 1


def test_retry_unchanged_snapshot_and_reject_renamed_model(studio):
    app, client = studio
    jid = queue(client).json["job"]["id"]
    assert client.post(f"/api/v1/jobs/{jid}/cancel", headers=HEADERS, json={}).status_code == 200
    assert client.post(f"/api/v1/jobs/{jid}/retry", headers=HEADERS, json={}).status_code == 200
    client.post(f"/api/v1/jobs/{jid}/cancel", headers=HEADERS, json={})
    with app.extensions["mm_session"].begin() as db:
        db.get(Model, 1).name = "Changed Name"
    result = client.post(f"/api/v1/jobs/{jid}/retry", headers=HEADERS, json={})
    assert result.status_code == 409 and "name or owner changed" in result.json["error"]


def test_two_concurrent_retries_cannot_reset_queued_job(studio, monkeypatch):
    app, client = studio
    jid = queue(client).json["job"]["id"]
    client.post(f"/api/v1/jobs/{jid}/cancel", headers=HEADERS, json={})
    barrier = Barrier(2)
    original = module.check_retry
    def together(job):
        barrier.wait(timeout=5)
        return original(job)
    monkeypatch.setattr(module, "check_retry", together)
    def retry(_):
        return login(app, 1).post(f"/api/v1/jobs/{jid}/retry", headers=HEADERS, json={}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(retry, range(2)))
    assert sorted(outcomes) == [200, 409]


def test_retry_preserves_deleted_partial_image_as_tombstone(studio, monkeypatch):
    app, client = studio
    jid = queue(client, keywords=["first", "second"], limit=2).json["job"]["id"]
    respond(monkeypatch, second_block=True)
    assert jobs.run_once(app)
    with app.extensions["mm_session"].begin() as db:
        row = db.scalars(select(Media)).one()
        row.status = "deleted"
        db.get(Setting, module.COOLDOWN).value = "0"
    assert client.post(f"/api/v1/jobs/{jid}/retry", headers=HEADERS, json={}).status_code == 200
    calls = respond(monkeypatch)
    assert jobs.run_once(app)
    job = getjob(client, jid)
    assert job["status"] == "succeeded" and job["result"]["skipped"] >= 1, job
    # The same job does not resurrect an image the user removed after a partial run.
    assert not any("/0.png" in url for url in calls)


def test_partial_counts_commit_atomically_with_saved_image(studio, monkeypatch):
    app, client = studio
    jid = queue(client, limit=1).json["job"]["id"]
    respond(monkeypatch)
    original = jobs.Context.check
    def cancel_after_saved(self, progress=None, partial=None, **kwargs):
        # The next nontransactional check simulates cancellation immediately
        # after a media commit. Saved counts must already exist in the job row.
        if kwargs.get("transaction") is None:
            with app.extensions["mm_session"]() as db:
                saved = db.scalar(select(Media.id))
            if saved:
                raise jobs.Cancelled("Cancelled after one committed image")
        return original(self, progress, partial, **kwargs)
    monkeypatch.setattr(jobs.Context, "check", cancel_after_saved)
    assert jobs.run_once(app)
    job = getjob(client, jid)
    assert job["status"] == "cancelled" and job["result"]["saved"] == 1
    with app.extensions["mm_session"]() as db:
        assert db.scalar(select(Media.id)) in job["result"]["media_ids"]
