"""The same persisted choice must reach the web UI, CLI, jobs and legacy thread."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

import httpx
import pytest
from sqlalchemy import select

from modelmanager import robots
from modelmanager.connectors import RobotsPolicy
from modelmanager.db import set_setting
from modelmanager.models import Audit, Setting
from modelmanager.safe_http import Response
from tests_v1.test_api_security import Actor, admin, app, register, succeeded
from tests_v1.test_legacy_regression import environment

ADMIN = "/admin/settings"
ROOT = Path(__file__).resolve().parents[1]


def switch(actor, value):
    return succeeded(actor.change("PATCH", ADMIN, {"ignore_robots": value}))["ignore_robots"]


def test_workspace_toggle_permissions_both_directions_and_activity(app, admin):
    assert succeeded(admin.get(ADMIN))["ignore_robots"] is False
    assert "ignore_robots" not in succeeded(Actor(app).get("/settings"))
    member = register(app, admin, "member_one")
    assert member.get(ADMIN).status_code == 403
    assert member.change("PATCH", ADMIN, {"ignore_robots": True}).status_code == 403
    assert admin.change("PATCH", ADMIN, {"ignore_robots": True}, csrf=False).status_code == 403
    assert switch(admin, True) is True
    assert "ignore_robots" not in succeeded(member.get("/settings"))
    assert succeeded(admin.change("PATCH", ADMIN, {"theme": "ocean"}))["ignore_robots"] is True
    assert switch(admin, False) is False
    with app.extensions["mm_session"]() as db:
        records = db.scalars(select(Audit).where(Audit.action == "settings.ignore_robots")
                             .order_by(Audit.id)).all()
        assert [(r.actor_id, r.detail) for r in records] == [
            (admin.user["id"], "ignore_robots=true via admin settings"),
            (admin.user["id"], "ignore_robots=false via admin settings")]


@pytest.mark.parametrize("bad", ["false", "true", 1, 0, None, ["true"], {}])
def test_non_boolean_rejected_atomically(app, admin, bad):
    initial = succeeded(admin.get(ADMIN))
    response = admin.change("PATCH", ADMIN, {"theme": "rose", "ignore_robots": bad})
    assert response.status_code == 400
    assert succeeded(admin.get(ADMIN)) == initial


def test_old_catalog_invalid_setting_and_standalone_default(app):
    assert not robots.ignore_robots()
    with app.extensions["mm_session"].begin() as db:
        db.delete(db.get(Setting, "ignore_robots"))
    with app.app_context():
        assert not robots.ignore_robots()
    with app.extensions["mm_session"].begin() as db:
        set_setting(db, "ignore_robots", "no")
    with app.app_context():
        assert not robots.ignore_robots()


def test_cli_change_survives_new_process_and_reflects_admin_switch(app, admin):
    def run(*args, expected=0):
        cmd = [sys.executable, "-m", "modelmanager", "robots", *args]
        result = subprocess.run(cmd, env=environment(app.config["DATA_DIR"]), cwd=ROOT,
                                capture_output=True, text=True, timeout=20)
        assert result.returncode == expected, result.stderr
        return result.stdout
    assert "OFF" in run()
    assert "ON" in run("ignore")
    assert succeeded(admin.get(ADMIN))["ignore_robots"] is True
    assert switch(admin, False) is False
    assert "OFF" in run("status")
    assert switch(admin, True) is True
    run("unexpected", expected=2)
    assert "OFF" in run("respect")
    assert succeeded(admin.get(ADMIN))["ignore_robots"] is False
    with app.extensions["mm_session"]() as db:
        rows = db.scalars(select(Audit).where(Audit.action == "settings.ignore_robots",
                      Audit.actor_id.is_(None)).order_by(Audit.id)).all()
        assert [row.detail for row in rows] == ["ignore_robots=true via local CLI",
                                               "ignore_robots=false via local CLI"]


def test_mode_pinned_per_job_preserves_pacing_and_does_not_poison_site_cache(app, admin, monkeypatch):
    url = "https://example.org/image"
    waits, requests = [], []
    def deny(target, **kw):
        requests.append(target)
        return Response(200, {}, b"User-agent: *\nDisallow: /\n", target)
    monkeypatch.setattr("modelmanager.connectors.time.sleep", waits.append)
    policy = RobotsPolicy(robots_fetch=deny)
    switch(admin, True)
    with app.app_context():
        assert policy.allowed(url)
        policy.wait(url)
        with app.extensions["mm_session"].begin() as other:
            robots.configure(other, False)
        assert policy.allowed(url)
        policy.wait(url)
        assert not requests and len(waits) == 1 and 0 < waits[0] <= 1
    with app.app_context():
        assert not policy.allowed(url)
        assert requests == ["https://example.org/robots.txt"]


@pytest.mark.parametrize("combined", [True, False])
def test_legacy_thread_uses_one_catalog_snapshot_per_crawl(app, admin, monkeypatch, combined):
    from app import main as legacy
    from flask import Flask
    monkeypatch.setattr(legacy, "DB", Path(app.config["DATA_DIR"]) / "imagespider.sqlite3")
    monkeypatch.setattr(legacy, "app", app if combined else Flask("standalone"))
    calls = []
    async def deny(url, **kwargs):
        calls.append(url)
        return httpx.Response(200, text="User-agent: *\nDisallow: /")
    monkeypatch.setattr(legacy, "bounded_public_response_async", deny)
    def allowed(cache, host="8.8.8.8"):
        return asyncio.run(legacy.allowed(None, "https://" + host + "/a", cache))
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert not pool.submit(allowed, {}).result()
        switch(admin, True)
        current = {}
        assert pool.submit(allowed, current).result()
        assert not pool.submit(allowed, current, "127.0.0.1").result()
        switch(admin, False)
        assert pool.submit(allowed, current).result()
        assert calls == ["https://8.8.8.8/robots.txt"]
        assert not pool.submit(allowed, {}).result()
        assert len(calls) == 2
