"""Offline setup regression tests. All credentials used here are fictional."""

import io
import sqlite3

import pytest

import mm_setup as setup


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    for item in (
        "MM_PORT",
        "MM_DATA_DIR",
        "MM_DATABASE_URL",
        "IMAGESPIDER_DATA_DIR",
        "MM_ENABLE_LEGACY",
        "MM_TUMBLR_API_KEY",
        "MM_FACEBOOK_PAGE_ID",
        "MM_META_GRAPH_VERSION",
    ):
        monkeypatch.delenv(item, raising=False)
    monkeypatch.setattr(setup, "BASE", tmp_path)
    monkeypatch.setattr(setup, "DOT", tmp_path / ".env")
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


def test_config_copy_and_protection(workspace):
    old = workspace / "old"
    (old / "modelmanager").mkdir(parents=True)
    (old / "modelmanager/__init__.py").touch()
    (old / ".env").write_text("# original\nMM_PORT=8902\n")
    setup.copy_config(old)
    assert setup.port() == 8902
    setup.write_settings({"MM_PORT": "8999"})
    assert setup.port() == 8999
    assert (old / ".env").read_text() == "# original\nMM_PORT=8902\n"
    with pytest.raises(ValueError):
        setup.copy_config(old)


def test_secret_roundtrip(workspace, monkeypatch, capsys):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.setattr(setup, "secret", lambda _: "fake-test-key$41#'")
    setup.configure_provider("tumblr")
    assert "fake-test-key" not in capsys.readouterr().out
    assert setup.read_settings()["MM_TUMBLR_API_KEY"] == "fake-test-key$41#'"
    assert setup.DOT.stat().st_mode & 0o777 == 0o600
    setup.write_settings({"MM_TUMBLR_API_KEY": ""})
    assert not setup.read_settings()["MM_TUMBLR_API_KEY"]


def test_secret_environment_override(workspace, monkeypatch):
    monkeypatch.setenv("MM_TUMBLR_API_KEY", "in-shell")
    with pytest.raises(ValueError):
        setup.write_settings({"MM_TUMBLR_API_KEY": "other"})
    assert not setup.DOT.exists()


def test_bad_entry_does_not_save_partial_config(workspace, monkeypatch):
    monkeypatch.setattr(setup, "secret", lambda _: "test-only")
    monkeypatch.setattr(setup, "ask", lambda _: "bad-id")
    with pytest.raises(ValueError):
        setup.configure_provider("facebook")
    assert not setup.DOT.exists()


def test_bad_database_path(workspace):
    setup.write_settings({"MM_DATA_DIR": "relative"})
    with pytest.raises(ValueError):
        setup.paths()


def test_linked_config(workspace):
    target = workspace / "other"
    target.write_text("untouched")
    setup.DOT.symlink_to(target)
    with pytest.raises(ValueError):
        setup.write_settings({"MM_PORT": "8766"})
    assert target.read_text() == "untouched"


def test_db_snapshot_and_launch_lock(workspace):
    data, db = setup.paths()
    with setup.stopped(data):
        with pytest.raises(ValueError), setup.stopped(data):
            pass
        con = sqlite3.connect(db)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("create table example(value integer)")
        con.execute("insert into example values(11)")
        con.commit()
        setup.snapshot(data, db)
        con.close()
    (snapshot,) = (data / "backups").glob("*.sqlite3")
    check = sqlite3.connect(snapshot)
    assert check.execute("SELECT value FROM example").fetchone() == (11,)
    check.close()
    assert snapshot.stat().st_mode & 0o777 == 0o600


def test_weight_transfer(workspace, monkeypatch):
    class Reply(io.BytesIO):
        url = "https://example.org"

    monkeypatch.setattr(setup.urllib.request, "urlopen", lambda *a, **k: Reply(b"synthetic bytes"))
    dest = workspace / "models" / "example.onnx"
    with pytest.raises(ValueError):
        setup.get_weight(dest, "test", "f" * 64)
    assert not dest.exists()
    setup.get_weight(dest, "test", setup.hashlib.sha256(b"synthetic bytes").hexdigest())
    assert dest.read_bytes() == b"synthetic bytes"
    with pytest.raises(ValueError):
        setup.get_weight(dest, "test", "a" * 64)
    assert dest.read_bytes() == b"synthetic bytes"


def test_new_database_refuses_bad_connection(workspace, monkeypatch):
    import pymysql

    inputs = iter(["dbaccount", "gallery", "3306"])
    monkeypatch.setattr(setup, "ask", lambda _: next(inputs))
    monkeypatch.setattr(setup, "secret", lambda _: "fake")

    def fail(**kw):
        raise ValueError("never print fake credentials")

    monkeypatch.setattr(pymysql, "connect", fail)
    with pytest.raises(ValueError, match="connection failed"):
        setup.new_database()
    assert not setup.DOT.exists()


def test_new_database_url_encoding(workspace, monkeypatch):
    import pymysql

    inputs = iter(["dbaccount", "gallery", "3306"])
    monkeypatch.setattr(setup, "ask", lambda _: next(inputs))
    monkeypatch.setattr(setup, "secret", lambda _: "fake@pa$#%/:?&")

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def cursor(self):
            return self

        def execute(self, query):
            assert query == "SELECT 1"

    monkeypatch.setattr(pymysql, "connect", lambda **kw: Connection())
    setup.new_database()
    assert setup.make_url(setup.read_settings()["MM_DATABASE_URL"]).password == "fake@pa$#%/:?&"
    assert setup.paths() == (workspace / ".modelmanager-db-gallery", None)


def test_doctor_offline(workspace, monkeypatch, capsys):
    monkeypatch.setattr(setup, "providers", lambda: None)
    monkeypatch.setattr(
        setup.http.client.HTTPConnection,
        "request",
        lambda *a: (_ for _ in ()).throw(ConnectionRefusedError()),
    )
    setup.check()
    assert "No usable reply" in capsys.readouterr().out
