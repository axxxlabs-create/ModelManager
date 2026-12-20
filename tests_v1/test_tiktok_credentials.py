"""Offline checks for the installation-local TikTok Display API credential."""
import getpass
import os
import stat
import warnings

import pytest
from flask import Flask

import modelmanager
from modelmanager import cli, tiktok_credentials as credentials
from modelmanager.connectors import registry


TOKEN = "act.fake-local-token"
ENV_TOKEN = "act.fake-environment-token"


@pytest.fixture
def store(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setattr(modelmanager, "BASE", tmp_path)
    monkeypatch.setenv("MM_DATA_DIR", str(data))
    monkeypatch.delenv("MM_TIKTOK_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("MM_TIKTOK_SCOPES", raising=False)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: TOKEN)
    return data / "tiktok-credentials.json"


def run(*args):
    return cli.main(["tiktok", *args])


def test_configure_status_rotate_clear_without_database(store, capsys, monkeypatch):
    assert run("status") == run("clear") == 0
    assert not store.parent.exists()
    assert run("configure") == 0
    assert list(store.parent.iterdir()) == [store]
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    assert credentials.get_credentials() == {
        "source": "file", "access_token": TOKEN, "scopes": ["user.info.basic", "video.list"]}
    assert run("status") == 0
    original = store.stat().st_ino
    monkeypatch.setattr(getpass, "getpass", lambda _: "act.rotated-token")
    assert run("configure", "--scopes", "user.info.basic, user.info.stats,user.info.stats") == 0
    assert store.stat().st_ino != original
    assert credentials.get_credentials() == {
        "source": "file", "access_token": "act.rotated-token", "scopes": ["user.info.basic", "user.info.stats"]}
    assert run("clear") == 0
    assert not store.exists()
    assert credentials.get_credentials() == {"source": "none", "access_token": "", "scopes": []}
    out, err = capsys.readouterr()
    assert "source: file" in out and "user.info.stats" in out
    assert TOKEN not in out + err and "act.rotated-token" not in out + err


def test_env_override_pair_honors_dotenv_and_clear_message(store, tmp_path, monkeypatch, capsys):
    assert run("configure", "--scopes", "user.info.basic,user.info.stats") == 0
    # Record both variables for pytest cleanup even though dotenv sets them.
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", "")
    monkeypatch.delenv("MM_TIKTOK_ACCESS_TOKEN")
    monkeypatch.setenv("MM_TIKTOK_SCOPES", "")
    monkeypatch.delenv("MM_TIKTOK_SCOPES")
    (tmp_path / ".env").write_text("MM_TIKTOK_ACCESS_TOKEN=" + ENV_TOKEN)
    assert run("status") == 0
    assert credentials.get_credentials() == {
        "source": "environment", "access_token": ENV_TOKEN, "scopes": ["user.info.basic", "video.list"]}
    assert run("configure") == 1
    monkeypatch.setenv("MM_TIKTOK_SCOPES", "user.info.basic,user.info.profile")
    assert credentials.get_credentials()["scopes"] == ["user.info.basic", "user.info.profile"]
    assert run("clear") == 0
    assert not store.exists()
    assert credentials.get_credentials()["access_token"] == ENV_TOKEN
    out, err = capsys.readouterr()
    assert "still set" in out and "environment" in out
    assert TOKEN not in out + err and ENV_TOKEN not in out + err


def test_app_specific_data_directory_and_legacy_environment(store, tmp_path, monkeypatch):
    monkeypatch.delenv("MM_DATA_DIR")
    monkeypatch.setenv("IMAGESPIDER_DATA_DIR", str(store.parent))
    assert run("configure") == 0
    assert store.exists()
    app = Flask(__name__)
    app.config["DATA_DIR"] = str(tmp_path / "other")
    with app.app_context():
        assert credentials.get_credentials()["source"] == "none"
    assert credentials.get_credentials()["source"] == "file"


@pytest.mark.parametrize("value", ["", "video.list", "user.info.basic,unknown", "user.info.basic,"])
def test_invalid_scopes_before_prompt(store, value, monkeypatch):
    monkeypatch.setattr(getpass, "getpass", lambda _: pytest.fail("unexpected prompt"))
    assert run("configure", "--scopes", value) == 1
    assert not store.exists()


@pytest.mark.parametrize("bad", ["", "Bearer " + TOKEN, TOKEN + "\r\nX-Injected: bad", "x" * 9000])
def test_invalid_token_preserves_old_store(store, capsys, monkeypatch, bad):
    assert run("configure") == 0
    monkeypatch.setattr(getpass, "getpass", lambda _: bad)
    assert run("configure") == 1
    assert credentials.get_credentials()["access_token"] == TOKEN
    out, err = capsys.readouterr()
    assert TOKEN not in out + err


def test_refuse_terminal_echo_and_failed_replacement(store, monkeypatch, capsys):
    def echo_fallback(_):
        warnings.warn("Echo enabled", getpass.GetPassWarning)
        return TOKEN

    assert run("configure") == 0
    original = store.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(getpass, "getpass", echo_fallback)
        assert run("configure") == 1

    def failed(*args, **kwargs):
        raise OSError(TOKEN)

    monkeypatch.setattr(os, "replace", failed)
    assert run("configure") == 1
    assert store.read_bytes() == original and list(store.parent.iterdir()) == [store]
    assert TOKEN not in "".join(capsys.readouterr())


def test_symlinks_hardlinks_and_insecure_permissions(store, tmp_path):
    store.parent.mkdir()
    target = tmp_path / "unrelated"
    target.write_text("sensitive")
    target.chmod(0o600)
    store.symlink_to(target)
    assert run("status") == run("configure") == run("clear") == 1
    assert target.read_text() == "sensitive" and store.is_symlink()
    store.unlink()
    store.hardlink_to(target)
    assert run("configure") == 1
    store.unlink()
    store.parent.rmdir()
    store.parent.symlink_to(tmp_path, target_is_directory=True)
    assert run("configure") == 1
    assert not store.exists()
    store.parent.unlink()
    assert run("configure") == 0
    store.chmod(0o644)
    assert run("status") == 1


def test_corrupt_file_errors_are_sanitized(store, capsys, monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    assert run("configure") == 0
    for bad in [TOKEN, '{"access_token":"' + TOKEN + '"}', "q" * 40000, "[" * 2000]:
        store.write_text(bad)
        assert run("status") == 1
        assert TOKEN not in "".join(capsys.readouterr())
        assert next(row for row in registry() if row["id"] == "tiktok")["configured"] is False
    assert run("clear") == 0
