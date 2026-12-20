from pathlib import Path
import uuid

from app import main


def test_database_uses_wal_and_heartbeat_table():
    with main.conn() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='service_heartbeats'"
        ).fetchone() is not None


def test_image_insert_trigger_updates_full_text_index():
    marker = "spider-regression-" + uuid.uuid4().hex
    main.save("https://example.invalid/" + marker + ".jpg", "https://example.invalid/", marker)
    with main.conn() as db:
        found = db.execute(
            "SELECT i.id FROM image_fts JOIN images i ON i.id=image_fts.rowid WHERE image_fts MATCH ?",
            (main.fts_query(marker),),
        ).fetchone()
    assert found is not None


def test_queue_worker_is_not_started_during_module_import():
    assert main.job_worker_started is False


def test_existing_database_rows_survive_additive_startup_migration(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys

    data_dir = tmp_path / ".imagespider"
    data_dir.mkdir()
    db_path = data_dir / "imagespider.sqlite3"
    with sqlite3.connect(db_path) as db:
        db.execute("""CREATE TABLE images(
            id INTEGER PRIMARY KEY,url TEXT UNIQUE,source_page TEXT,title TEXT DEFAULT '',
            alt TEXT DEFAULT '',filename TEXT DEFAULT '',source TEXT DEFAULT 'web',
            local_path TEXT,added_at INTEGER)""")
        db.execute(
            "INSERT INTO images(url,source_page,title,filename,source,added_at) VALUES(?,?,?,?,?,?)",
            ("https://example.test/keep.jpg", "https://example.test/", "Keep this row", "keep.jpg", "web", 123),
        )
    env = os.environ.copy()
    env["IMAGESPIDER_DATA_DIR"] = str(data_dir)
    subprocess.run(
        [sys.executable, "-c", "from app import main; print(main.DB)"],
        check=True,
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    with sqlite3.connect(db_path) as db:
        row = db.execute("SELECT title,added_at FROM images WHERE url=?", ("https://example.test/keep.jpg",)).fetchone()
        columns = {r[1] for r in db.execute("PRAGMA table_info(images)")}
    assert row == ("Keep this row", 123)
    assert "discovery_method" in columns
