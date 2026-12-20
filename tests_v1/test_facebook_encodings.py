"""Offline Facebook snapshots with binary, quoted-printable and base64 resources."""
import base64
import binascii
from io import BytesIO
import subprocess

from PIL import Image
import pytest

from modelmanager import facebook_archive, jobs
from tests_v1.test_facebook_jobs import archive, inbox, latest, picture, rows, studio


PAGE = "https://www.facebook.com/profile.php?id=123456"
MEDIA = "https://scontent.demo.fbcdn.net/photos/one.png?oh=private-signature"


def snapshot(*parts, eol=b"\r\n"):
    """Frame each payload separately so MIME newlines never change binary data."""
    boundary = b"------MultipartBoundary--Offline"
    header = eol.join([
        b"From: <Saved by Blink>",
        b"Snapshot-Content-Location: " + PAGE.encode() + b"&ref=tracking",
        b"MIME-Version: 1.0",
        b'Content-Type: multipart/related; type="text/html";',
        b'\tboundary="' + boundary[2:] + b'"',
        b"", boundary,
        b"Content-Type: text/html; charset=UTF-8",
        b"Content-Location: " + PAGE.encode(),
        b"Content-Transfer-Encoding: quoted-printable",
        b"", b'<img src=3D"https://scontent.demo.fbcdn.net/remote-only.jpg">',
    ])
    return eol.join([header, *(boundary + eol + p for p in parts), boundary + b"--", b""])


def part(encoding, data, *, url=MEDIA, mime="image/png", eol=b"\r\n"):
    headers = [f"Content-Type: {mime}", f"Content-Location: {url}"]
    if encoding is not None:
        headers.append(f"Content-Transfer-Encoding: {encoding}")
    return eol.join(line.encode() for line in [*headers, "", ""]) + data


@pytest.mark.parametrize("encoding", ["BiNaRy", "8bit", None, "quoted-printable", "base64"])
@pytest.mark.parametrize("eol", [b"\r\n", b"\n"])
def test_extract_one_embedded_photo_byte_for_byte(tmp_path, monkeypatch, encoding, eol):
    def offline(*args, **kwargs):
        pytest.fail("Saved pages must not cause external requests.")

    monkeypatch.setattr("modelmanager.safe_http.fetch", offline)
    monkeypatch.setattr(facebook_archive, "_CHUNK", 17)
    original = picture()
    data = original
    if encoding == "quoted-printable":
        data = binascii.b2a_qp(original, istext=False, quotetabs=True)
        data = data.replace(b"\r\n", b"\n").replace(b"\n", eol)
    elif encoding == "base64":
        data = base64.encodebytes(original).replace(b"\n", eol)
    path = tmp_path / "page.mht"
    path.write_bytes(snapshot(part(encoding, data, eol=eol), eol=eol))
    warnings = []
    items = list(facebook_archive.iter_media(path, warnings=warnings))
    assert len(items) == 1, warnings
    assert items[0]["raw"] == original
    assert items[0]["source"] == PAGE and items[0]["kind"] == "image"
    assert "private-signature" not in repr((items, warnings))


def test_binary_strips_only_the_framing_newline_and_honors_filters(tmp_path):
    # Whitespace and boundary prefixes inside a payload are part of that payload.
    raw = picture() + b"\r\n------MultipartBoundary--OfflineX\r\n\x00\t \r\n"
    ignored = picture("orange")
    path = tmp_path / "snapshot.mhtml"
    path.write_bytes(snapshot(
        part("binary", ignored, url="https://scontent.fbcdn.net.invalid/photo.png"),
        part("binary", ignored, url="https://scontent.demo.fbcdn.net/emoji/icon.png"),
        part("binary", ignored, mime="text/css"),
        part("binary", raw),
        part("binary", picture("green")),
    ))
    warnings = []
    items = list(facebook_archive.iter_media(path, warnings=warnings, limit=1))
    assert [item["raw"] for item in items] == [raw]
    assert any("limit" in warning.lower() for warning in warnings)
    assert list(facebook_archive.iter_media(path, warnings=[], kind="video")) == []


def test_lf_only_archive_preserves_a_payload_ending_in_cr(tmp_path):
    # The final carriage return belongs to the payload on pages delimited by LF alone.
    raw = picture() + b"\r"
    path = tmp_path / "lf-only.mhtml"
    path.write_bytes(snapshot(part("7bit", raw, eol=b"\n"), eol=b"\n"))
    assert [item["raw"] for item in facebook_archive.iter_media(path, warnings=[])] == [raw]


@pytest.mark.parametrize("encoding, data", [
    ("binary", b""),
    ("8bit", b""),
    (None, b""),
    ("quoted-printable", b""),
    ("quoted-printable", b"=89PNG=ZZ"),
    ("quoted-printable", b"=89PNG=0"),
    ("base64", b"  \r\n"),
    ("base64", b"broken!"),
    pytest.param("x-unknown", picture(), id="unsupported-encoding"),
])
def test_bad_part_reports_a_warning_and_does_not_consume_limit(tmp_path, encoding, data):
    path = tmp_path / "page.mhtml"
    good = picture("green")
    path.write_bytes(snapshot(part(encoding, data), part("base64", base64.b64encode(good))))
    warnings = []
    items = list(facebook_archive.iter_media(path, warnings=warnings, limit=1))
    assert [item["raw"] for item in items] == [good]
    assert warnings and "private-signature" not in repr(warnings)


def test_binary_snapshot_worker_persists_private_media_and_skips_replay(studio):
    # The shared studio fixture fails immediately if the worker attempts a network request.
    app, client = studio
    payload = snapshot(part("binary", picture()))
    for expected_created in (1, 0):
        response = archive(client, BytesIO(payload), "saved.MHTML", model_id="3")
        assert response.status_code == 202
        assert jobs.run_once(app)
        job = latest(client)
        assert job["status"] == "succeeded", job
        result = job["result"]
        assert result["created"] == expected_created and result["skipped"] == 1 - expected_created
        assert not result["failed"] and not inbox(app)
        assert "private-signature" not in repr(job)
    media, = rows(client)
    assert media["visibility"] == "private" and media["model_id"] == 3
    assert media["source_platform"] == "facebook" and media["source_url"] == PAGE
    assert app.test_client().get(media["file_url"]).status_code == 404
    with Image.open(BytesIO(client.get(media["file_url"]).data)) as normalized:
        assert normalized.format == "JPEG" and normalized.size == (144, 110)


def test_worker_imports_only_the_selected_binary_video(studio, tmp_path):
    app, client = studio
    video = tmp_path / "color.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=blue:s=160x120:d=0.4", "-c:v", "mpeg4", str(video)], check=True)
    payload = snapshot(
        part("binary", picture()),
        part("binary", video.read_bytes(), mime="video/mp4", url="https://video.demo.fbcdn.net/color.mp4"),
    )
    response = archive(client, BytesIO(payload), "saved.mht", kind="video", limit="1")
    assert response.status_code == 202 and jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "succeeded" and job["result"]["created"] == 1, job
    media, = rows(client)
    assert media["kind"] == "video" and media["visibility"] == "private"
    assert client.get(media["file_url"]).data[4:8] == b"ftyp"
    assert not inbox(app)


@pytest.mark.parametrize("parts", [(), (part("binary", b'<img src="https://example.org/unrelated">'),)],
                         ids=["external-references-only", "html-disguised-as-png"])
def test_worker_does_not_create_media_from_html(studio, parts):
    app, client = studio
    assert archive(client, BytesIO(snapshot(*parts)), "saved.mht").status_code == 202
    assert jobs.run_once(app)
    assert latest(client)["status"] == "failed"
    assert not rows(client) and not inbox(app)


@pytest.mark.parametrize("parts,kind,reason", [
    ([], "both", "Links alone"),
    ([part("binary", picture())], "video", "Photos and videos"),
    ([part("binary", picture(), url="https://scontent.demo.fbcdn.net/icons/a.png")],
     "image", "filtered out"),
    ([part("base64", b"%%%")], "image", "decoded"),
    ([part("unsupported-private-label", b"x")], "both", "decoded"),
])
def test_empty_import_explains_the_specific_reason(studio, parts, kind, reason):
    app, client = studio
    assert archive(client, BytesIO(snapshot(*parts)), "page.mht", kind=kind).status_code == 202
    assert jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "failed" and reason in job["error"], job
    assert job["can_import"] and not job["policy_blocked"]
    stats = job["result"]["archive_stats"]
    assert stats["embedded"] == len(parts) and not stats["candidates"]
    assert "private-label" not in repr(job) and "private-signature" not in repr(job)
    assert not rows(client) and not inbox(app)


def test_mixed_encodings_and_partial_diagnostics_do_not_leak_input(studio):
    app, client = studio
    payload = snapshot(
        part("base64", b"broken!"),
        part("secret-unknown", b"not supported"),
        part("binary", picture(), url="https://example.org/private"),
        part("8bit", picture(), mime="video/mp4"),
        part("quoted-printable", binascii.b2a_qp(picture(), istext=False)),
        part(None, picture("gold")),
    )
    assert archive(client, BytesIO(payload), "saved.mht", kind="image", limit="2").status_code == 202
    assert jobs.run_once(app)
    job = latest(client)
    assert job["status"] == "succeeded" and job["result"]["created"] == 2
    assert job["result"]["archive_stats"] == dict(
        embedded=6, filtered=2, type_mismatch=1, invalid=1, unsupported=1, candidates=2,
        encodings={"base64": 1, "quoted-printable": 1, "missing": 1})
    assert all(s not in repr(job) for s in ("secret-unknown", "private-signature", "example.org"))
    assert len(rows(client)) == 2 and not inbox(app)
