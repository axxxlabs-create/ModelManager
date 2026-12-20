"""Private inbox through actual worker, HTTP endpoints and SQLite.

All content is synthetic. The comparison engine is stubbed for workflow tests.
"""
import json
import pytest
from sqlalchemy import select

from modelmanager.jobs import run_once
from modelmanager.models import Evidence, FaceEnrollment, Job, Media
from tests_v1.test_jobs_workflows import change, upload, workspace
from tests_v1.test_source_hints import pages, SITE


def inbox(client, section="media"):
    result = client.get("/api/v1/review/inbox", query_string={"section": section})
    assert result.status_code == 200, result.json
    return result.json["items"]


def test_import_to_private_album_then_verified_name(workspace, monkeypatch):
    app, client = workspace
    source = SITE + "/profile"
    pages(monkeypatch, {source: """
        <meta name="author" content="Editor">
        <img src="one.jpg" alt="Model: Example Studio">
        <img src="two.jpg" data-model-name="Example Studio">
        <img src="other.jpg" alt="Street">"""})
    assert change(client, "POST", "/imports", {"urls": [source], "rights_confirmed": True}).status_code == 202
    assert run_once(app)
    items = inbox(client)
    ids = [item["id"] for item in items if item["name_hints"]]
    assert len(ids) == 2 and len(items) == 3
    assigned = change(client, "POST", "/review/assign", {
        "media_ids": ids, "temporary": True, "album_title": "Set A", "confirmed": True})
    assert assigned.status_code == 200 and assigned.json["evidence_added"] == 1
    assert inbox(client)[0]["title"] == "Street"
    entry, = inbox(client, "evidence")
    assert entry["status"] == "pending" and entry["can_adopt"]
    assert entry["value"] == "Example Studio" and entry["source_url"] == source
    approved = change(client, "POST", "/review/adopt-name", {"evidence_id": entry["id"], "confirmed": True})
    assert approved.status_code == 200 and approved.json["status"] == "draft"
    assert not inbox(client, "temporary")
    assert not inbox(client, "evidence")
    # A stale review page cannot replace an earlier decision.
    assert change(client, "PATCH", f"/evidence/{entry['id']}", {"status": "rejected"}).status_code == 409
    guest = app.test_client()
    assert guest.get(f"/api/v1/albums/{assigned.json['album_id']}").status_code == 404
    assert guest.get(f"/api/v1/models/{approved.json['model_id']}").status_code == 404


def test_older_summary_cannot_rename_a_temporary_profile(workspace):
    app, client = workspace
    mid = change(client, "POST", "/models", {"name": "Unknown", "status": "unassigned"}).json["id"]
    with app.extensions["mm_session"].begin() as db:
        db.add(Evidence(model_id=mid, field="name", value="Publisher", actor_id=1,
                        source_url=SITE, note="Unverified import suggestion; method=authorized_api.username"))
    entry, = inbox(client, "evidence")
    assert not entry["can_adopt"]
    result = change(client, "POST", "/review/adopt-name", {"evidence_id": entry["id"], "confirmed": True})
    assert result.status_code == 400
    assert inbox(client, "temporary")[0]["name"] == "Unknown"


def test_temporary_profile_is_not_eligible_for_face_processing(workspace):
    _, client = workspace
    result = change(client, "POST", "/models", {"name": "Temporary", "status": "unassigned",
                    "biometric_consent": True, "consent_status": "granted",
                    "adult_confirmed": True, "consent_note": "Synthetic record"})
    assert result.status_code == 400


def test_creating_revoked_profile_does_not_change_unrelated_media(workspace):
    _, client = workspace
    item = upload(client)
    path = f"/media/{item['id']}"
    assert change(client, "PATCH", path, {"visibility": "public"}).json["visibility"] == "public"
    assert change(client, "POST", "/models", {"name": "Other", "consent_status": "revoked"}).status_code == 201
    assert client.get("/api/v1" + path).json["visibility"] == "public"


@pytest.mark.parametrize("remove", ["model", "reference", "delete", "rights", "input", "revoke"])
def test_comparison_results_and_withdrawal(workspace, monkeypatch, remove):
    app, client = workspace
    monkeypatch.setattr("modelmanager.faces.engine_status", lambda: {"available": True})
    monkeypatch.setattr("modelmanager.faces.face_vector", lambda media: (0, 1))
    monkeypatch.setattr("modelmanager.faces.cosine", lambda *args: 0.76)
    mid = change(client, "POST", "/models", {"name": "Test", "biometric_consent": True,
                 "consent_status": "granted", "adult_confirmed": True, "consent_note": "Synthetic record"}).json["id"]
    ref, candidate = (upload(client)["id"] for _ in range(2))
    for item in (ref, candidate):
        assert change(client, "PATCH", f"/media/{item}", {"model_id": mid, "biometric_consent": True}).status_code == 200
    profile = f"/models/{mid}"
    assert change(client, "POST", profile + "/face-enroll", {"media_id": ref, "consent_note": "Synthetic"}).status_code == 201
    assert change(client, "POST", profile + "/face-check", {"media_ids": [candidate]}).status_code == 202
    assert run_once(app)
    row, = inbox(client, "comparisons")
    assert row["score"] == pytest.approx(.76)
    # Re-saving the same assignment must not hide a valid comparison.
    assert change(client, "PATCH", f"/media/{candidate}", {"model_id": mid}).json["review_state"] == "similar_reference"
    with app.extensions["mm_session"].begin() as db:
        job = db.scalar(select(Job).where(Job.kind == "face_check"))
        assert json.loads(job.result) == {"checked": 1}
        job.result = json.dumps({"items": [{"score": .76, "media_id": candidate}]})  # older format
    operations = {
        "model": ("PATCH", profile, {"biometric_consent": False}),
        "reference": ("PATCH", f"/media/{ref}", {"biometric_consent": False}),
        "delete": ("DELETE", f"/media/{ref}", {}),
        "rights": ("PATCH", f"/media/{ref}", {"rights_confirmed": False}),
        "input": ("PATCH", f"/media/{candidate}", {"biometric_consent": False}),
        "revoke": ("DELETE", profile + "/face-enroll", {}),
    }
    assert change(client, *operations[remove]).status_code == 200
    assert inbox(client, "comparisons") == []
    assert client.get("/api/v1/jobs").json["items"][0]["result"] == {"checked": 1}
    with app.extensions["mm_session"]() as db:
        current = db.get(Media, candidate)
        assert current.face_score is None and current.review_state == "assigned"
        if remove != "input":
            assert not db.scalar(select(FaceEnrollment))
