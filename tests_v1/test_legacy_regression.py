"""Exercise the upgrade against a database initialized by the retained app.

The baseline is created in a subprocess so module-level legacy state never
points at another test's database or at the operator's data directory.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest


PROJECT = Path(__file__).resolve().parents[1]
LEGACY_PASSWORD = "legacy migration test password"
LEGACY_TABLES = (
    "images", "videos", "pages", "jobs", "cms_users", "cms_profiles",
    "cms_galleries", "cms_gallery_items",
)
SEED_PROGRAM = r'''
from app.main import conn, DATA
from app.cms import _password_hash
from PIL import Image
original = DATA / "legacy-original.jpg"
Image.new("RGB", (96, 64), (36, 64, 80)).save(original, "JPEG")
with conn() as db:
    db.execute("INSERT INTO images(id,url,source_page,title,filename,source,local_path,added_at,discovery_method) VALUES(7,?,?,?,?,?,?,?,?)",
               ("local://" + str(original), "Original archive", "Legacy image", original.name, "local", str(original), 1700000000, "local:index"))
    db.execute("INSERT INTO videos(id,url,source_page,title,filename,source,added_at) VALUES(8,?,?,?,?,?,?)",
               ("https://example.com/legacy-video.mp4", "https://example.com/archive", "Legacy video", "legacy-video.mp4", "web", 1700000001))
    db.execute("INSERT INTO pages(url,title,crawled_at,status) VALUES(?,?,?,?)",
               ("https://example.com/archive", "Legacy page", 1700000000, 200))
    db.execute("INSERT INTO jobs(id,kind,payload,status,progress,message,created_at,updated_at) VALUES(9,'crawl','{}','completed','','Archived complete',1700000000,1700000001)")
    db.execute("INSERT INTO cms_users(id,username,email,password_hash,role,status,created_at,updated_at) VALUES(12,'legacy_admin','legacy@example.test',?,'administrator','active',1700000000,1700000000)",
               (_password_hash("legacy migration test password"),))
    db.execute("INSERT INTO cms_profiles(user_id,display_name,bio,visibility,created_at,updated_at) VALUES(12,'Legacy administrator','Retained biography','private',1700000000,1700000000)")
    db.execute("INSERT INTO cms_galleries(id,owner_id,slug,title,visibility,created_at,updated_at) VALUES(13,12,'old-gallery','Retained album','private',1700000000,1700000000)")
    db.execute("INSERT INTO cms_gallery_items(gallery_id,media_type,media_id,created_at) VALUES(13,'image',7,1700000000)")
'''


def environment(data_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    for key in ("MM_DATABASE_URL", "MM_SECRET_KEY", "DATABASE_URL"):
        env.pop(key, None)
    env.update(MM_DATA_DIR=str(data_dir), IMAGESPIDER_DATA_DIR=str(data_dir),
               MM_COOKIE_SECURE="0", MM_TRUST_PROXY="0")
    return env


def rows(db_path: Path) -> dict[str, list[tuple]]:
    with sqlite3.connect(db_path) as db:
        return {table: db.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
                for table in LEGACY_TABLES}


@pytest.fixture
def legacy_install(tmp_path):
    result = subprocess.run([sys.executable, "-c", SEED_PROGRAM], cwd=PROJECT,
                            env=environment(tmp_path), text=True, capture_output=True,
                            timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    return tmp_path


def upgraded_app(data_dir: Path):
    from modelmanager import create_app
    return create_app({
        "TESTING": True,
        "DATA_DIR": str(data_dir),
        "DATABASE_URL": "sqlite:///" + str(data_dir / "imagespider.sqlite3"),
        "INCLUDE_LEGACY": False,
        "SESSION_COOKIE_SECURE": False,
    })


def test_additive_upgrade_preserves_legacy_rows_and_original_media(legacy_install):
    data_dir = legacy_install
    db_path = data_dir / "imagespider.sqlite3"
    original_rows = rows(db_path)
    original_hash = hashlib.sha256((data_dir / "legacy-original.jpg").read_bytes()).hexdigest()
    original_secret = (data_dir / "cms_session_secret").read_bytes()

    app = upgraded_app(data_dir)
    assert app.test_client().get("/api/v1/health").status_code == 200
    assert rows(db_path) == original_rows
    assert hashlib.sha256((data_dir / "legacy-original.jpg").read_bytes()).hexdigest() == original_hash
    assert (data_dir / "cms_session_secret").read_bytes() == original_secret
    with sqlite3.connect(db_path) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"mm_users", "mm_models", "mm_media"}.issubset(names)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []

    # Starting a second time must not duplicate accounts or rewrite old data.
    upgraded_app(data_dir)
    assert rows(db_path) == original_rows
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM mm_users WHERE username='legacy_admin'").fetchone()[0] == 1


def test_legacy_admin_can_login_with_existing_password(legacy_install):
    app = upgraded_app(legacy_install)
    client = app.test_client()
    session = client.get("/api/v1/session").get_json()
    assert session["setup_required"] is False
    response = client.post("/api/v1/login", json={
        "username": "legacy_admin", "password": LEGACY_PASSWORD,
    }, headers={"X-CSRF-Token": session["csrf"]})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["user"]["role"] == "administrator"
    assert client.get("/api/v1/admin/users").status_code == 200


def test_legacy_import_cli_is_repeatable_without_modifying_source(legacy_install):
    data_dir = legacy_install
    db_path = data_dir / "imagespider.sqlite3"
    baseline = rows(db_path)
    upgraded_app(data_dir)

    for _ in range(2):
        result = subprocess.run([sys.executable, "-m", "modelmanager", "import-legacy"],
                                cwd=PROJECT, env=environment(data_dir), capture_output=True,
                                text=True, timeout=30, check=False)
        assert result.returncode == 0, result.stderr
    assert rows(db_path) == baseline
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM mm_media").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM mm_users WHERE username='legacy_admin'").fetchone()[0] == 1
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
