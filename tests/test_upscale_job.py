import json
import uuid
from pathlib import Path

from PIL import Image

from app import main, upscale_worker


def test_upscale_job_registers_output_in_shared_index(tmp_path, monkeypatch):
    source = tmp_path / "phone-image.png"
    Image.new("RGB", (24, 16), (80, 100, 120)).save(source)
    output_dir = tmp_path / "enhanced"
    monkeypatch.setattr(upscale_worker, "DB", main.DB)
    monkeypatch.setattr(upscale_worker, "DATA", tmp_path)
    monkeypatch.setattr(upscale_worker, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(upscale_worker, "allowed_source", lambda value: Path(value).resolve())

    source_url = "local://test-" + uuid.uuid4().hex
    with main.conn() as db:
        cur = db.execute(
            "INSERT INTO images(url,source_page,title,filename,source,local_path,added_at,discovery_method) VALUES(?,?,?,?,?,?,?,?)",
            (source_url, "test fixture", "Test image", source.name, "local", str(source), 1, "test"),
        )
        image_id = cur.lastrowid

    job_id = main.enqueue_job("upscale", {"image_id": image_id, "scale": 2, "engine": "pillow"})
    with main.conn() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    upscale_worker.process_job(job)

    with main.conn() as db:
        finished = db.execute("SELECT status,message FROM jobs WHERE id=?", (job_id,)).fetchone()
        enhanced = db.execute(
            "SELECT * FROM images WHERE source_page=? AND discovery_method LIKE 'upscale:%'",
            (f"Enhanced from ImageSpider image #{image_id}",),
        ).fetchone()
    assert finished["status"] == "completed"
    assert "Upscaled to 48×32" in finished["message"]
    assert enhanced is not None
    assert Path(enhanced["local_path"]).is_file()
    assert enhanced["source"] == "local"
