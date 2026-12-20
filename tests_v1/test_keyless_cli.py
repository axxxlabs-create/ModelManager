"""Exercise the Termux integration menus without external accounts or network calls."""

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

import mm_setup as setup
from modelmanager.connectors import SOURCES


def test_standard_setup_needs_no_provider_prompts(tmp_path, monkeypatch, capsys):
    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / ".env.example", tmp_path / ".env.example")
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith(("MM_", "IMAGESPIDER_")):
            monkeypatch.delenv(name)
    monkeypatch.setattr(setup, "BASE", tmp_path)
    monkeypatch.setattr(setup, "DOT", tmp_path / ".env")
    monkeypatch.setattr(setup.shutil, "which", lambda name: "/fake/" + name)
    monkeypatch.setattr(setup, "ask", lambda _: pytest.fail("unexpected prompt"))
    monkeypatch.setattr(setup, "secret", lambda _: pytest.fail("unexpected credential request"))
    actions = []
    monkeypatch.setattr(setup, "cli", actions.append)
    setup.prepare(SimpleNamespace(defaults=True, old=None))
    assert actions == ["init"]
    assert "without API keys" in capsys.readouterr().out
    settings = setup.read_settings()
    assert not any(settings.get(key) for source in SOURCES for key in source[3])


@pytest.fixture
def program(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = tmp_path / "Model Manager test"
    app.mkdir()
    for name in ("mm.sh", "mm_setup.py"):
        shutil.copy(root / name, app)
    shutil.copytree(root / "modelmanager", app / "modelmanager",
                    ignore=shutil.ignore_patterns("__pycache__", "static"))
    py = app / ".venv/bin/python"
    py.parent.mkdir(parents=True)
    py.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
    py.chmod(0o700)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MM_", "IMAGESPIDER_"))}
    env.update(HOME=str(tmp_path), COLUMNS="38", PYTHONDONTWRITEBYTECODE="1")

    def run(action, answers=""):
        result = subprocess.run(
            ["bash", str(app / "mm.sh"), action], input=answers, env=env,
            cwd=tmp_path, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, check=True, timeout=30,
        )
        return result.stdout

    return app, run


def test_keyless_status_works_with_empty_home(program):
    app, run = program
    out = run("providers")
    assert run("integrations") == out
    assert "Optional API connections" not in out
    primary, optional = out.split("Account sync is off.")
    primary = " ".join(primary.split())
    assert "24 sources" in primary and "No API keys required" in primary
    for _, name, *_ in SOURCES:
        assert name in primary
    for label in ("Import TikTok posts", "Facebook bulk download", "Upload media", "Media ZIP",
                  "saved MHTML", "Save a link", "Import URLs", "Profile lookup", "Browser search"):
        assert label in primary
    assert "needs credentials" not in out.lower()
    assert "Download media from public URLs" in primary
    assert "No provider requests were sent" in " ".join(optional.split())
    assert not (app / ".env").exists()
    assert not (app.parent / ".imagespider").exists()


def test_keyless_menu_keeps_saved_connections_private(program):
    app, run = program
    env = app / ".env"
    credentials = "MM_TUMBLR_API_KEY=fictional-key\nMM_TIKTOK_ACCESS_TOKEN=fictional-token\n"
    env.write_text(credentials)
    out = run("menu", "2\nq\n")
    assert "Account sync is off" in out and "Optional API" not in out
    assert "fictional-" not in out and env.read_text() == credentials
    credentials += "MM_ENABLE_PROVIDER_APIS=1\n"
    env.write_text(credentials)
    out = run("menu", "2\n8\n\nq\n")
    assert out.count("No API keys required") == 2
    assert all(re.search(name + r"\s+configured", out) for name in ("Tumblr", "TikTok"))
    assert "fictional-" not in out and "MM_TUMBLR_API_KEY" not in out
    assert "Select provider:" not in out and "Granted scopes" not in out
    assert env.read_text() == credentials


def test_invalid_local_token_file_does_not_disable_keyless_routes(program):
    app, run = program
    data = app.parent / ".imagespider"
    data.mkdir()
    token = data / "tiktok-credentials.json"
    token.write_text("broken-private-token")
    token.chmod(0o600)
    out = run("providers")
    assert "Import TikTok posts" in " ".join(out.split())
    assert "Account sync is off" in out and "not configured" not in out
    assert "broken-private-token" not in out
    assert token.read_text() == "broken-private-token"


def test_optional_menu_requires_explicit_choice_and_preserves_numbers(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    calls = []
    prompts = iter(["1", "a", "1", "2", "3", "4", "5", "6", "7", "", ""])
    monkeypatch.setattr(setup, "ask", lambda prompt: next(prompts))
    monkeypatch.setattr(setup, "local", lambda command: calls.append(command))
    monkeypatch.setattr(setup, "configure_provider", calls.append)
    setup.provider_menu()
    assert calls == [
        "providers", "telegram", "tiktok", "facebook", "instagram", "pinterest",
        "tumblr", "google", "providers",
    ]


def test_remote_upscaling_is_explicit_and_independent_of_job_default(program):
    app, run = program
    env = app / ".env"
    before = "IMAGESPIDER_REMOTE_UPSCALER_TOKEN=fictional-service-token\n"
    env.write_text(before)
    out = run("menu", "4\n7\nn\nq\n")
    assert "default to offline" in out and "send the original image" in out
    assert "fictional-service-token" not in out and "HTTPS endpoint" not in out
    assert env.read_text() == before
