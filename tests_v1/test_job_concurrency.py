"""Concurrency tests use real database transactions and controlled worker seams."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import threading

import pytest

from modelmanager import create_app
from modelmanager import jobs
from modelmanager.models import Job, User


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ("MM_DATABASE_URL", "MM_DATA_DIR", "MM_SECRET_KEY", "MM_TRUST_PROXY"):
        monkeypatch.delenv(name, raising=False)
    app = create_app({"TESTING": True, "DATA_DIR": str(tmp_path), "INCLUDE_LEGACY": False})
    with app.extensions["mm_session"].begin() as db:
        user = User(username="worker-owner", display_name="Worker owner",
                    password_hash="unused-test-fixture", role="administrator")
        db.add(user)
        db.flush()
        app.config["TEST_OWNER_ID"] = user.id
    return app


def add_job(app, *, kind="import", payload=None, **values):
    with app.extensions["mm_session"].begin() as db:
        row = Job(owner_id=app.config["TEST_OWNER_ID"], kind=kind,
                  payload=json.dumps(payload or {"url": "https://example.com/item", "mode": "bookmark"}), **values)
        db.add(row)
        db.flush()
        return row.id


def job_state(app, jid):
    with app.extensions["mm_session"]() as db:
        obj = db.get(Job, jid)
        return {name: getattr(obj, name) for name in
                ("id", "status", "lease_token", "lease_until", "attempts", "error", "progress")}


def test_multiple_workers_claim_a_job_exactly_once(app):
    jid = add_job(app)
    start = threading.Barrier(4)

    def claim():
        start.wait(timeout=5)
        return jobs.claim_job(app)

    with ThreadPoolExecutor(max_workers=4) as pool:
        claims = list(pool.map(lambda _: claim(), range(4)))
    successful = [value for value in claims if value is not None]
    assert len(successful) == 1
    assert successful[0][0] == jid
    state = job_state(app, jid)
    assert state["attempts"] == 1
    assert state["lease_token"] == successful[0][1]
    assert state["status"] == "running"


def test_stale_worker_cannot_renew_new_owners_lease(app):
    jid = add_job(app, status="running", attempts=1, lease_token="old-token", lease_until=jobs.now()-1)
    old = jobs.Context(app, jid, "old-token")
    claimed = jobs.claim_job(app)
    assert claimed[0] == jid
    assert claimed[1] != "old-token"
    before = job_state(app, jid)
    with pytest.raises(jobs.Cancelled):
        old.check(progress=99, partial={"stale": True})
    assert job_state(app, jid) == before
    assert before["attempts"] == 2


def test_expiry_recovery_does_not_requeue_a_renewed_lease(app):
    jid = add_job(app, status="running", attempts=1, lease_token="live-token", lease_until=jobs.now()-1)
    owner = jobs.Context(app, jid, "live-token")
    # The original worker renews before any recovery process claims the row.
    owner.check(progress=20)
    assert jobs.claim_job(app) is None
    state = job_state(app, jid)
    assert state["status"] == "running"
    assert state["lease_token"] == "live-token"
    assert state["attempts"] == 1


@pytest.mark.parametrize("kind,payload", [
    ("connector", {"platform": "telegram"}),
    ("import", {"url": "https://example.com", "mode": "crawl"}),
])
def test_admin_only_jobs_stop_when_administrator_role_is_revoked(app, kind, payload):
    jid = add_job(app, kind=kind, payload=payload)
    _, token = jobs.claim_job(app)
    ctx = jobs.Context(app, jid, token)
    with app.extensions["mm_session"].begin() as db:
        db.get(User, app.config["TEST_OWNER_ID"]).role = "user"
    with pytest.raises(jobs.Cancelled):
        ctx.check()


def test_slow_job_keeps_lease_alive_without_handler_progress_calls(app, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(jobs, "now", lambda: clock[0])
    monkeypatch.setattr(jobs, "LEASE_SECONDS", 1)
    jid = add_job(app)
    started, release, renewed = threading.Event(), threading.Event(), threading.Event()
    actual_check = jobs.Context.check

    def observe_check(self, *args, **kwargs):
        actual_check(self, *args, **kwargs)
        if threading.current_thread().name.startswith("mm-lease-"):
            renewed.set()

    def slow_import(_ctx):
        started.set()
        assert release.wait(timeout=5), "Test did not release simulated slow operation"
        return {"created": 0}

    monkeypatch.setattr(jobs.Context, "check", observe_check)
    monkeypatch.setattr(jobs, "run_import", slow_import)
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(jobs.run_once, app)
        try:
            assert started.wait(timeout=3)
            # Simulate an operation that outlives the originally issued lease.
            clock[0] = 1010
            assert renewed.wait(timeout=3)
            assert jobs.claim_job(app) is None
            assert job_state(app, jid)["lease_until"] == 1011
        finally:
            release.set()
        assert running.result(timeout=5) is True
    state = job_state(app, jid)
    assert state["status"] == "succeeded"
    assert state["attempts"] == 1
    assert state["lease_token"] is None


def test_cancellation_during_handler_cannot_be_recorded_as_success(app, monkeypatch):
    jid = add_job(app)

    def cancelled_handler(_ctx):
        with app.extensions["mm_session"].begin() as db:
            db.get(Job, jid).cancel_requested = True
        return {"created": 0}

    monkeypatch.setattr(jobs, "run_import", cancelled_handler)
    assert jobs.run_once(app) is True
    state = job_state(app, jid)
    assert state["status"] == "cancelled"
    assert state["lease_token"] is None
    assert state["progress"] != 100


def test_expired_jobs_exhaust_retries_and_cancelled_jobs_are_not_claimed(app):
    exhausted = add_job(app, status="running", attempts=3, lease_token="lost", lease_until=jobs.now()-1)
    cancelled = add_job(app, status="running", attempts=1, lease_token="stopped", lease_until=jobs.now()-1, cancel_requested=True)
    assert jobs.claim_job(app) is None
    assert job_state(app, exhausted)["status"] == "failed"
    assert job_state(app, cancelled)["status"] == "cancelled"
