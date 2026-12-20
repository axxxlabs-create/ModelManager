from io import BytesIO
import json
from pathlib import Path
import subprocess

from PIL import Image
import pytest
from sqlalchemy import func, select

from modelmanager import create_app
from modelmanager.jobs import run_once
from modelmanager.models import Evidence, Job, Media


PASSWORD = "test-only password sufficiently long"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    for var in ("MM_DATA_DIR", "MM_DATABASE_URL", "MM_SECRET_KEY", "MM_TRUST_PROXY", "MM_COOKIE_SECURE"):
        monkeypatch.delenv(var, raising=False)
    app = create_app({"TESTING": True, "DATA_DIR": str(tmp_path), "INCLUDE_LEGACY": False, "DISABLE_RATE_LIMIT": True})
    client = app.test_client()
    token = (tmp_path/"setup-token.txt").read_text().strip()
    csrf = client.get("/api/v1/session").json["csrf"]
    r = client.post("/api/v1/setup", json={"token":token,"username":"testingadmin","password":PASSWORD},headers={"X-CSRF-Token":csrf})
    assert r.status_code == 201, r.json
    return app, client


def change(client, method, path, payload=None, **kwargs):
    headers={"X-CSRF-Token":client.get("/api/v1/session").json["csrf"]}
    if payload is not None:
        kwargs["json"]=payload
    return client.open("/api/v1"+path,method=method,headers=headers,**kwargs)


def image_bytes():
    stream=BytesIO();Image.new("RGB",(80,60),(22,44,66)).save(stream,"PNG");return stream.getvalue()


def upload(client):
    r=change(client,"POST","/media/upload",data={"file":(BytesIO(image_bytes()),"example.png"),"rights_confirmed":"1"},content_type="multipart/form-data")
    assert r.status_code==201,r.json
    return r.json


def test_bookmark_worker_persists_and_deduplicates_repeated_import(workspace):
    app,client=workspace
    for _ in range(2):
        r=change(client,"POST","/imports",{"urls":["https://www.tumblr.com/example"],"mode":"bookmark","rights_confirmed":True})
        assert r.status_code==202,r.json
        assert run_once(app) is True
    assert run_once(app) is False
    items=client.get("/api/v1/media").json["items"]
    assert len(items)==1 and items[0]["kind"]=="link" and items[0]["visibility"]=="private"
    statuses=client.get("/api/v1/jobs").json["items"]
    assert all(x["status"]=="succeeded" for x in statuses)
    assert statuses[0]["result"]["skipped"]==1


def test_download_worker_normalizes_media_and_preserves_pending_evidence(workspace,monkeypatch):
    app,client=workspace
    model=change(client,"POST","/models",{"name":"Known studio profile"}).json
    discovery={"platform":"web","title":"Source page","description":"A documented source", "name_hints":[{"name":"Source Name","source_url":"https://example.com/profile","method":"schema.org/Person.name"}],
               "evidence_hints":[{"field":"height_cm","value":"170","source_url":"https://example.com/profile"}],
               "media":[{"url":"https://example.com/authorized.png","kind":"image","title":"Image title","source_url":"https://example.com/profile"}]}
    monkeypatch.setattr("modelmanager.connectors.discover_url",lambda *a,**k:discovery)
    monkeypatch.setattr("modelmanager.connectors.download_media",lambda *a,**k:(image_bytes(),"image/png"))
    r=change(client,"POST","/imports",{"urls":["https://example.com/profile"],"model_id":model["id"],"rights_confirmed":True,"download":True})
    assert r.status_code==202,r.json
    assert run_once(app)
    job=client.get("/api/v1/jobs").json["items"][0]
    assert job["status"]=="succeeded",job
    media=client.get("/api/v1/media").json["items"][0]
    assert media["model_id"]==model["id"] and media["kind"]=="image"
    assert client.get(media["file_url"]).status_code==200
    assert app.test_client().get(media["file_url"]).status_code==404
    evidence=client.get(f"/api/v1/models/{model['id']}/evidence").json["items"]
    assert {x["field"] for x in evidence}=={"name","height_cm"}
    assert all(x["status"]=="pending" for x in evidence)
    assert client.get(f"/api/v1/models/{model['id']}").json["name"]=="Known studio profile"


def test_enhancement_worker_produces_real_double_sized_image(workspace):
    app,client=workspace
    original=upload(client)
    r=change(client,"POST",f"/media/{original['id']}/enhance",{"scale":2})
    assert r.status_code==202,r.json
    assert run_once(app)
    job=client.get("/api/v1/jobs").json["items"][0]
    assert job["status"]=="succeeded",job
    assert job["result"]["ai"] is False
    output=client.get(f"/api/v1/media/{job['result']['media_id']}").json
    assert (output["width"],output["height"])==(160,120)
    raw=client.get(output["file_url"])
    with Image.open(BytesIO(raw.data)) as image:
        assert image.size==(160,120)


def test_failure_is_recorded_and_successful_retry_reuses_job(workspace,monkeypatch):
    app,client=workspace
    def failed(*args,**kwargs):
        raise ValueError("Source temporarily unavailable")
    monkeypatch.setattr("modelmanager.connectors.discover_url",failed)
    job=change(client,"POST","/imports",{"urls":["https://example.com/gallery"],"rights_confirmed":True}).json["jobs"][0]
    run_once(app)
    row=client.get("/api/v1/jobs").json["items"][0]
    assert row["status"]=="failed" and row["error"]=="Source temporarily unavailable"
    monkeypatch.setattr("modelmanager.connectors.discover_url",lambda *a,**k:{"platform":"web","links":["https://example.com/gallery"]})
    assert change(client,"POST",f"/jobs/{job['id']}/retry",{}).status_code==200
    run_once(app)
    row=client.get("/api/v1/jobs").json["items"][0]
    assert row["status"]=="succeeded" and row["attempts"]==2


def test_cancelled_queued_job_performs_no_network(workspace,monkeypatch):
    app,client=workspace
    def unexpected(*a,**k):
        pytest.fail("Cancelled jobs must not call the provider")
    monkeypatch.setattr("modelmanager.connectors.discover_url",unexpected)
    job=change(client,"POST","/imports",{"urls":["https://example.com/gallery"],"rights_confirmed":True}).json["jobs"][0]
    assert change(client,"POST",f"/jobs/{job['id']}/cancel",{}).status_code==200
    assert run_once(app) is False
    assert client.get("/api/v1/jobs").json["items"][0]["status"]=="cancelled"


def test_reactions_updates_are_one_vote_per_user(workspace):
    app,client=workspace
    media=upload(client)
    payload={"target_type":"media","target_id":media["id"],"like":1,"rating":5,"favorite":True}
    for _ in range(2):
        r=change(client,"POST","/reactions",payload)
        assert r.status_code==200
    assert r.json["stats"]["likes"]==1 and r.json["stats"]["rating_count"]==1
    r=change(client,"POST","/reactions",{**payload,"like":-1,"rating":2,"favorite":False})
    assert r.json["stats"]["likes"]==0 and r.json["stats"]["dislikes"]==1 and r.json["stats"]["rating_avg"]==2
    assert client.get("/api/v1/favorites").json["items"]==[]


def test_comment_moderation_and_report_resolution(workspace):
    app,client=workspace
    model=change(client,"POST","/models",{"name":"Comment target"}).json
    r=change(client,"POST","/comments",{"target_type":"model","target_id":model["id"],"body":"Literal <script>alert(1)</script> text"})
    assert r.status_code==201,r.json
    cid=r.json["id"]
    assert change(client,"DELETE",f"/comments/{cid}").status_code==200
    assert client.get(f"/api/v1/comments?target_type=model&target_id={model['id']}").json["total"]==0
    report=change(client,"POST","/reports",{"target_type":"model","target_id":model["id"],"reason":"Review publication"})
    assert report.status_code==201
    r=change(client,"PATCH",f"/admin/reports/{report.json['id']}",{"status":"resolved","note":"Reviewed by administrator"})
    assert r.status_code==200 and r.json["status"]=="resolved"


def test_account_export_omits_internal_paths_passwords_and_tokens(workspace):
    app,client=workspace
    upload(client)
    response=client.get("/api/v1/account/export")
    assert response.status_code==200
    raw=response.get_data(as_text=True)
    assert "password_hash" not in raw and "mm_session_secret" not in raw and app.config["DATA_DIR"] not in raw
    assert response.headers["Content-Disposition"].startswith("attachment")


def test_face_workflow_denies_unenrolled_or_unknown_media_before_engine(workspace):
    app,client=workspace
    model=change(client,"POST","/models",{"name":"Known model"}).json
    media=upload(client)
    response=change(client,"POST",f"/models/{model['id']}/face-enroll",{"media_id":media["id"],"consent_note":"No biometric permission provided"})
    assert response.status_code==403
    response=change(client,"PATCH",f"/media/{media['id']}",{"biometric_consent":True})
    assert response.status_code==400


def test_actual_ffmpeg_video_round_trip(workspace,tmp_path):
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg unavailable")
    app,client=workspace
    source=tmp_path/"synthetic.mp4"
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=blue:s=96x64:d=0.4","-c:v","libx264","-pix_fmt","yuv420p","-metadata","title=private metadata",str(source)],check=True,timeout=30,capture_output=True)
    r=change(client,"POST","/media/upload",data={"file":(BytesIO(source.read_bytes()),"clip.mp4"),"rights_confirmed":"1"},content_type="multipart/form-data")
    assert r.status_code==201,r.json
    assert r.json["kind"]=="video" and r.json["width"]==96
    response=client.get(r.json["file_url"],headers={"Range":"bytes=0-31"})
    assert response.status_code==206 and len(response.data)==32
    assert b"private metadata" not in client.get(r.json["file_url"]).data
