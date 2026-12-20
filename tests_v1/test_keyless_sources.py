"""All 24 local paths work with provider and outbound network access blocked."""
import base64
import io
from pathlib import Path
import zipfile

import pytest
from sqlalchemy import select
from modelmanager import connectors, jobs, safe_http
from modelmanager.models import Media, Model, User
from tests_v1.test_facebook_jobs import studio, login, latest, picture, zipped, rows, HEADERS, BASE


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("MM_ENABLE_PROVIDER_APIS", raising=False)
    for source in connectors.SOURCES:
        for credential in source[3]:
            monkeypatch.delenv(credential, raising=False)
    def blocked(*args, **kwargs):
        pytest.fail("Unexpected provider request")
    for mod, name in [(connectors, "fetch"), (connectors, "_api_json"),
                      (connectors, "collect"), (safe_http, "resolve_public")]:
        monkeypatch.setattr(mod, name, blocked)


def send(c, content=None, filename="export.zip", **fields):
    data = {"platform": "instagram", "rights_confirmed": "1",
            "file": (content or zipped([("png", picture())]), filename), **fields}
    return c.post(BASE+"/imports/archive", data=data, headers=HEADERS)


def inbox(app):
    return list((Path(app.config["DATA_DIR"])/"source-inbox").glob("*"))


def test_24_sources_have_real_keyless_upload_archive_and_bookmark_flows(studio):
    app, c = studio
    catalog = c.get(BASE+"/integrations").json
    assert catalog["default_mode"] == "keyless" and not catalog["requires_credentials"]
    assert len(catalog["items"]) == 24
    assert not catalog["api_enabled"]
    assert all(not row["api_requires_credentials"] and not row["credential_fields"] for row in catalog["items"])
    for row in catalog["items"]:
        source = row["id"]
        assert not row["api_configured"] and row["status"] == "ready"
        assert row["requires_credentials"] is False and row["default_mode"] == "keyless"
        assert {"archive","upload","bookmark"} <= set(row["keyless_actions"])
        res = send(c, platform=source)
        assert res.status_code == 202 and res.json["jobs"][0]["platform"] == source
        assert jobs.run_once(app)
        status = latest(c)
        assert status["status"] == "succeeded" and status["result"]["created"] == 1, status
        record = c.get(BASE+"/media/"+str(status["result"]["media_ids"][0])).json
        assert record["kind"] == "image" and record["source_platform"] == source
        assert record["visibility"] == "private" and not record["model_id"]
        assert not record["biometric_consent"]
        assert c.get(record["file_url"]).status_code == 200
        assert app.test_client().get(record["file_url"]).status_code == 404
        assert not inbox(app)
        upload = c.post(BASE+"/media/upload",data={"source_platform":source, "rights_confirmed":"1",
                        "file":(io.BytesIO(picture()),"original.png")}, headers=HEADERS)
        assert upload.status_code == 201 and upload.json["source_platform"] == source
        res = c.post(BASE+"/imports", json={"platform":source, "mode":"bookmark", "rights_confirmed":True,
                                            "urls":["https://example.org/"+source]}, headers=HEADERS)
        assert res.status_code == 202 and jobs.run_once(app)
        assert latest(c)["result"]["platform"] == source
        assert rows(c)[0]["source_platform"] == source and rows(c)[0]["kind"] == "link"


def test_existing_api_does_not_change_defaults(studio, monkeypatch):
    app, c = studio
    monkeypatch.setenv("MM_TUMBLR_API_KEY", "fake-secret")
    cat = c.get(BASE+"/integrations").json
    row = next(item for item in cat["items"] if item["id"]=="tumblr")
    assert not row["api_configured"] and row["default_mode"] == "keyless"
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    enabled = c.get(BASE+"/integrations").json
    assert enabled["api_enabled"]
    assert sum(row["api_requires_credentials"] for row in enabled["items"]) == 7
    assert next(s for s in enabled["items"] if s["id"]=="tumblr")["api_configured"]
    assert "fake-secret" not in str(cat)
    assert send(c, platform="tumblr").status_code == 202 and jobs.run_once(app)
    assert latest(c)["status"]=="succeeded"
    admin = login(app, 4)
    assert admin.post(BASE+"/integrations/web/collect", json={"rights_confirmed":True}, headers=HEADERS).status_code == 409


def test_assigned_archive_permissions_ownership_rights_and_cleanup(studio):
    app,c = studio
    assert send(c, model_id=2).status_code == 403
    assert send(c, platform="bad-origin").status_code == 400
    assert send(c, rights_confirmed="0").status_code == 400
    assert send(c, limit=101).status_code == 400
    assert send(c, filename="test.pdf").status_code == 400
    assert not inbox(app)
    reg=login(app,3)
    assert send(reg,model_id=1).status_code == 403
    assert send(reg).status_code == 202 and jobs.run_once(app)
    assert latest(reg)["status"] == "succeeded" and not rows(c)
    for i in range(2):
        assert send(c, model_id=1).status_code == 202 and len(inbox(app)) == 1
        assert jobs.run_once(app) and not inbox(app)
        row=latest(c)
        assert row["status"]=="succeeded",row
        assert row["result"]["skipped"] == i and row["result"]["created"] == 1-i
    assert len(rows(c)) == 1 and rows(c)[0]["model_id"] == 1
    assert send(c,model_id=1).status_code == 202
    with app.extensions["mm_session"].begin() as db:
        db.get(Model,1).consent_status = "revoked"
    assert jobs.run_once(app) and latest(c)["status"]=="cancelled"
    assert not inbox(app)
    assert send(c,model_id=1).status_code==409


def test_archive_cancel_reselect_and_no_leaked_paths(studio):
    app,c=studio
    r=send(c,filename="some-private-name.zip")
    assert "some-private-name" not in r.text and "staged" not in r.text
    jid=r.json["jobs"][0]["id"]
    assert inbox(app)
    assert c.post(f"{BASE}/jobs/{jid}/cancel",headers=HEADERS).status_code == 200
    assert not inbox(app) and not jobs.run_once(app)
    assert c.post(f"{BASE}/jobs/{jid}/retry",headers=HEADERS).status_code == 409
    assert not rows(c)


def test_rejects_unsafe_archive_and_wrong_upload_retry(studio):
    app,c=studio
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("../unsafe.jpg",picture())
    buf.seek(0)
    assert send(c,buf).status_code == 202 and jobs.run_once(app)
    assert latest(c)["status"]=="failed" and not inbox(app) and not rows(c)
    for source, status in [("unknown-service",400),("pinterest",201),("pinterest",200),("instagram",409)]:
        r=c.post(BASE+"/media/upload", data={"source_platform":source, "rights_confirmed":"1",
                 "file":(io.BytesIO(picture()),"image.png")},headers={**HEADERS,"X-Upload-ID":"9"*32})
        assert r.status_code==status,r.json


def saved_page(content=True,origin="https://www.instagram.com/subpage/?token=example-secret"):
    media = (b"--page\r\nContent-Type: image/png\r\nContent-Location: https://cdn.example.org/file.png?sig=example-secret\r\n"
             b"Content-Transfer-Encoding: base64\r\n\r\n"+base64.b64encode(picture())+b"\r\n") if content else b""
    return io.BytesIO(b'Content-Type: multipart/related; boundary="page"\r\n\r\n--page\r\n'
                      b"Content-Type: text/html\r\nContent-Location: "+origin.encode()+
                      b"\r\n\r\n<script>throw 1</script><img src='https://example.org/image.png'>\r\n"+media+b"--page--\r\n")


@pytest.mark.parametrize("ext",["mhtml","mht"])
def test_saved_page_is_offline_and_never_saves_signed_resource_urls(studio,ext):
    app,c=studio
    assert send(c,saved_page(),"page."+ext).status_code==202
    assert jobs.run_once(app)
    j=latest(c)
    assert j["status"]=="succeeded" and j["result"]["archive_stats"]["candidates"]==1,j
    assert "example-secret" not in str(rows(c))+str(j)
    assert rows(c)[0]["source_url"]=="https://www.instagram.com/"
    assert not inbox(app)
    assert send(c,saved_page(False),"empty."+ext).status_code==202 and jobs.run_once(app)
    assert "no embedded" in latest(c)["error"]
    assert send(c,saved_page(origin="file:///private"),"bad."+ext).status_code==202 and jobs.run_once(app)
    assert latest(c)["status"]=="failed" and not inbox(app)


def test_limit_filter_and_partial_count(studio):
    app,c=studio
    items = [("png",b"invalid"), ("png",picture()), ("png",picture("blue"))]
    assert send(c,zipped(items),limit=2,kind="image").status_code==202 and jobs.run_once(app)
    r=latest(c)
    assert r["status"]=="succeeded" and r["result"]["created"]==r["result"]["failed"]==1
    assert any("limit" in w for w in r["result"]["warnings"])
    assert send(c,zipped(items),kind="video").status_code==202 and jobs.run_once(app)
    assert latest(c)["status"]=="failed" and not inbox(app)
