"""Termux receiver tests on Linux with a private HOME and a stopped CMS."""
from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import site
import subprocess
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from modelmanager import create_app
from modelmanager.models import Audit, Job, SharedPage, User


@pytest.fixture
def installation(tmp_path, monkeypatch):
    src = Path(__file__).resolve().parents[1]
    project = tmp_path / "Fiona's Model Manager"
    project.mkdir()
    for name in ("mm.sh", "mm_share.py"):
        shutil.copy(src / name, project)
    shutil.copytree(src / "modelmanager", project / "modelmanager",
                    ignore=shutil.ignore_patterns("__pycache__", "static"))
    py = project / ".venv/bin/python"
    py.parent.mkdir(parents=True)
    py.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
    py.chmod(0o700)
    for key in list(os.environ):
        if key.startswith(("MM_", "IMAGESPIDER_")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("PYTHONUSERBASE", site.getuserbase())
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("MM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MM_SECRET_KEY", "secret-sentinel-for-this-test-only-123")
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", "token-sentinel")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    # Any network lookup in the receiver is an error, including attempted provider requests.
    (tmp_path / "sitecustomize.py").write_text(
        'import socket\ndef deny(*a, **kw):\n'
        '    raise SystemExit("Unexpected network access")\n'
        'socket.getaddrinfo = socket.socket.connect = deny\n'
    )
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    app = create_app({"TESTING": True, "INCLUDE_LEGACY": False})
    factory = app.extensions["mm_session"]
    with factory.begin() as db:
        db.add_all([User(id=1, username="viewer", role="user", password_hash="test"),
                    User(id=2, username="owner", role="administrator", password_hash="test")])
    opener = tmp_path / "bin/termux-url-opener"

    def run(*args, via_opener=False, ok=True, reply=""):
        command = [str(opener)] if via_opener else [str(project / "mm.sh"), "share"]
        result = subprocess.run(["bash", *command, *args], input=reply, text=True, cwd=tmp_path,
                                capture_output=True, timeout=25)
        output = result.stdout + result.stderr
        assert (result.returncode == 0) is ok, output
        assert "Traceback" not in output
        assert "sentinel" not in output
        return output

    yield SimpleNamespace(opener=opener, project=project, run=run, factory=factory, home=tmp_path)
    app.extensions["mm_engine"].dispose()


def test_share_from_termux_with_server_stopped(installation):
    local = installation
    assert "permission" in local.run("install", reply="y\n")
    assert local.opener.stat().st_mode & 0o777 == 0o700
    assert "sentinel" not in local.opener.read_text()
    url = "https://example.org/U/Demo_User/"
    output = local.run("A shared link\n" + url, via_opener=True)
    assert "profile" in output and "queued" in output
    assert "Demo_User" not in output
    local.run("send", url)
    with local.factory() as db:
        item = db.scalars(select(SharedPage)).one()
        job = db.scalars(select(Job)).one()
        audit = db.scalars(select(Audit).where(Audit.action == "share.receive")).one()
        assert item.url == url and item.origin == "termux" and item.action == "profile"
        assert item.job_id == job.id and job.status == "queued" and job.kind == "shared_page"
        assert job.owner_id == item.owner_id == audit.actor_id == 2
    local.run("uninstall")
    assert not local.opener.exists()
    assert "share install" in local.run("send", url, ok=False)
    with local.factory() as db:
        assert db.scalars(select(Job)).one().status == "queued"


def test_approval_and_account_selection(installation):
    local = installation
    assert "No changes" in local.run("install", reply="n\n", ok=False)
    assert not local.opener.exists()
    with local.factory.begin() as db:
        db.add(User(id=3, username="second", role="administrator", password_hash="test"))
    assert "--admin" in local.run("install", "--allow-public", ok=False)
    assert "No matching" in local.run("install", "--admin", "viewer", "--allow-public", ok=False)
    assert not local.opener.exists()
    local.run("install", "--admin", "second", "--allow-public")
    local.run("send", "https://example.org/model/Fictional/")
    with local.factory.begin() as db:
        assert db.scalars(select(SharedPage)).one().owner_id == 3
        db.get(User, 3).session_version += 1
    assert "expired" in local.run("https://example.org/model/New", via_opener=True, ok=False)
    local.run("install", "--admin", "second", "--allow-public")
    with local.factory.begin() as db:
        db.get(User, 3).role = "model"
    assert "expired" in local.run("send", "https://example.org/model/New", ok=False)
    with local.factory() as db:
        assert len(db.scalars(select(Job)).all()) == 1


def test_termux_rejects_shell_tokens_secret_links_and_multiple_arguments(installation):
    local = installation
    local.run("install", "--allow-public")
    for text in ("$(touch ATTACK)", '--admin owner; touch ATTACK', "http://127.0.0.1/private",
                 "https://example.org/model/alex?access_token=sentinel"):
        local.run(text, via_opener=True, ok=False)
    local.run("https://example.org/u/a", "https://example.org/u/b", via_opener=True, ok=False)
    assert not (local.project / "ATTACK").exists()
    with local.factory() as db:
        assert db.scalar(select(Job)) is None


def test_existing_opener_and_edited_handler_preserved(installation):
    local = installation
    local.opener.parent.mkdir()
    foreign = b"#!/bin/sh\necho existing\n"
    local.opener.write_bytes(foreign)
    local.opener.chmod(0o700)
    for action in ("install", "uninstall"):
        assert "left untouched" in local.run(action, ok=False)
    assert local.opener.read_bytes() == foreign
    local.opener.unlink()
    local.run("install", "--allow-public")
    modified = local.opener.read_bytes() + b"# custom\n"
    local.opener.write_bytes(modified)
    for action in ("install", "uninstall"):
        local.run(action, ok=False)
    assert local.opener.read_bytes() == modified


def test_refuse_linked_bin_or_opener(installation):
    local = installation
    elsewhere = local.home / "elsewhere"
    elsewhere.mkdir()
    local.opener.parent.symlink_to(elsewhere)
    local.run("install", "--allow-public", ok=False)
    assert not list(elsewhere.iterdir())
    local.opener.parent.unlink()
    local.opener.parent.mkdir()
    target = elsewhere / "untouched"
    local.opener.symlink_to(target)
    local.run("install", "--allow-public", ok=False)
    local.run("uninstall", ok=False)
    assert local.opener.is_symlink() and not target.exists()


def test_reinstall_after_project_move_and_refuse_changed_session_key(installation, monkeypatch):
    local = installation
    local.run("install", "--allow-public")
    prior = local.opener.read_bytes()
    moved = local.project.rename(local.home / "new edition")
    result = subprocess.run(["bash", str(moved / "mm.sh"), "share", "install", "--allow-public"],
                            check=True, text=True, capture_output=True, timeout=20)
    assert "Enabled" in result.stdout and prior != local.opener.read_bytes()
    monkeypatch.setenv("MM_SECRET_KEY", "different-application-secret-for-tests-123")
    assert "expired" in local.run("https://example.org/U/Test", via_opener=True, ok=False)
    with local.factory() as db:
        assert db.scalar(select(Job)) is None


def test_receiver_install_and_update_when_android_has_no_hardlinks(tmp_path, monkeypatch):
    import mm_share

    opener = tmp_path / "termux-url-opener"
    monkeypatch.setattr(mm_share, "OPENER", opener)
    monkeypatch.delattr(os, "link", raising=False)
    meta = {"root": str(tmp_path), "user": 1, "session": 1, "tag": "fixture"}
    mm_share.publish(meta)
    assert mm_share.read_opener() == meta
    assert opener.stat().st_mode & 0o777 == 0o700
    updated = dict(meta, session=2)
    mm_share.publish(updated)
    assert mm_share.read_opener() == updated
    assert list(tmp_path.iterdir()) == [opener]
