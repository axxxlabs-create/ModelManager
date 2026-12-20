"""Dedicated image-processing worker; run with the .venv2 interpreter."""
from __future__ import annotations

import json
import os
import signal
import sqlite3
import threading
import time
from pathlib import Path

from app.upscaler import upscale_image

DATA = Path(os.environ.get("IMAGESPIDER_DATA_DIR", str(Path.home() / ".imagespider"))).expanduser()
DB = DATA / "imagespider.sqlite3"
OUTPUT_DIR = DATA / "enhanced"
STOP = threading.Event()
POLL_SECONDS = 1.0


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def allowed_source(value: str) -> Path | None:
    try:
        path = Path(value).expanduser().resolve(strict=True)
        roots = [Path("/storage/emulated/0").resolve(), Path.home().resolve(), DATA.resolve()]
        if path.is_file() and any(path == root or root in path.parents for root in roots):
            return path
    except (OSError, RuntimeError, TypeError):
        pass
    return None


def heartbeat():
    with connect() as db:
        db.execute(
            "INSERT INTO service_heartbeats(service,updated_at,pid) VALUES('upscale',?,?) "
            "ON CONFLICT(service) DO UPDATE SET updated_at=excluded.updated_at,pid=excluded.pid",
            (int(time.time()), os.getpid()),
        )


def process_job(job: dict) -> None:
    job_id = int(job["id"])
    output = None
    payload = json.loads(job["payload"])
    with connect() as db:
        changed = db.execute(
            "UPDATE jobs SET status='running',message='Preparing image',updated_at=? "
            "WHERE id=? AND status='queued'",
            (int(time.time()), job_id),
        ).rowcount
    if not changed:
        return
    try:
        with connect() as db:
            row = db.execute("SELECT * FROM images WHERE id=?", (int(payload["image_id"]),)).fetchone()
        if not row:
            raise RuntimeError("Image not found")
        if row["source"] not in ("local", "enhanced") or not row["local_path"]:
            raise RuntimeError("Upscaling requires a locally indexed image")
        source = allowed_source(row["local_path"])
        if not source:
            raise RuntimeError("Source image is missing or outside permitted storage")
        with connect() as db:
            db.execute("UPDATE jobs SET message='Upscaling image',progress=?,updated_at=? WHERE id=?",
                       (str(source), int(time.time()), job_id))
        output, meta = upscale_image(source, OUTPUT_DIR, int(payload.get("scale", 4)), str(payload.get("engine", "offline")))
        with connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO images(url,source_page,title,alt,filename,source,local_path,added_at,discovery_method) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    "local://" + str(output),
                    f"Enhanced from ImageSpider image #{row['id']}",
                    (row["title"] or row["filename"] or "Image") + " (upscaled)",
                    row["alt"] or "",
                    output.name,
                    "local",
                    str(output),
                    int(time.time()),
                    "upscale:" + meta["engine"],
                ),
            )
            db.execute(
                "UPDATE jobs SET status='completed',progress=?,message=?,updated_at=? WHERE id=?",
                (json.dumps(meta), f"Upscaled to {meta['width']}×{meta['height']} using {meta['engine']}", int(time.time()), job_id),
            )
    except Exception as exc:
        if output is not None:
            output.unlink(missing_ok=True)
        with connect() as db:
            db.execute(
                "UPDATE jobs SET status='failed',message=?,updated_at=? WHERE id=?",
                (f"{type(exc).__name__}: {exc}"[:1000], int(time.time()), job_id),
            )


def recover_interrupted_jobs():
    with connect() as db:
        db.execute(
            "UPDATE jobs SET status='queued',message='Requeued after processing worker restart',updated_at=? "
            "WHERE kind='upscale' AND status='running'",
            (int(time.time()),),
        )


def wait_for_database():
    while not STOP.is_set():
        try:
            with connect() as db:
                db.execute("SELECT 1 FROM jobs LIMIT 1")
                db.execute("SELECT 1 FROM images LIMIT 1")
                db.execute("CREATE TABLE IF NOT EXISTS service_heartbeats(service TEXT PRIMARY KEY,updated_at INTEGER NOT NULL,pid INTEGER)")
            return True
        except sqlite3.Error:
            STOP.wait(1)
    return False


def heartbeat_loop():
    while not STOP.is_set():
        try:
            heartbeat()
        except sqlite3.Error:
            pass
        STOP.wait(3)


def run_loop():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if not wait_for_database():return
    recover_interrupted_jobs()
    threading.Thread(target=heartbeat_loop, daemon=True, name='imagespider-upscale-heartbeat').start()
    while not STOP.is_set():
        try:
            with connect() as db:
                row = db.execute(
                    "SELECT * FROM jobs WHERE kind='upscale' AND status='queued' ORDER BY id LIMIT 1"
                ).fetchone()
                job = dict(row) if row else None
            if job:
                process_job(job)
                continue
        except sqlite3.Error:
            STOP.wait(2)
            continue
        STOP.wait(POLL_SECONDS)


def _stop(_signum, _frame):
    STOP.set()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    run_loop()
