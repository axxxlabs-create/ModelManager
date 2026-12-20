"""Synthetic offline snapshots and ZIP files. The CMS validates each candidate separately."""
import base64
from io import BytesIO
import stat
import struct
import zipfile

from PIL import Image
import pytest

from modelmanager import facebook_archive as archive


def picture():
    buf = BytesIO()
    Image.new("RGB", (180, 120), "navy").save(buf, "PNG")
    return buf.getvalue()


def make_zip(tmp_path, entries, method=zipfile.ZIP_DEFLATED):
    path = tmp_path / "media.ZIP"
    with zipfile.ZipFile(path, "w", method) as f:
        f.comment = b"Export"
        for name, payload in entries:
            f.writestr(name, payload)
    return path


def test_zip_members_are_streamed_filtered_and_never_extracted(tmp_path, monkeypatch):
    expected = picture()
    path = make_zip(tmp_path, [
        ("your_activity/media/", b""), ("index.html", b"<script/>"),
        ("__MACOSX/._photo.png", b"meta"), ("photos/.hidden/a.jpg", b"ignored"),
        ("photos/empty.jpg", b""), ("photos/a.PNG", expected),
        ("films/clip.webm", b"video"), ("photos/b.png", expected)
    ])
    warnings, checks = [], []
    with monkeypatch.context() as m:
        m.setattr(zipfile.ZipFile, "extract", lambda *a: pytest.fail("unexpected extraction"))
        items = archive.iter_media(path, limit=2, warnings=warnings, checkpoint=lambda: checks.append(True))
        first = next(items)
        assert first == {"title": "Facebook photo 1", "filename": "media.png", "raw": expected,
                         "kind": "image", "source": ""}
        assert list(items)[0]["kind"] == "video"
    assert len(checks) >= 3
    assert "empty" in warnings[0] and "limit" in warnings[1]
    assert list(tmp_path.iterdir()) == [path]
    assert [x["raw"] for x in archive.iter_media(path, kind="video", warnings=[])] == [b"video"]
    assert [x["raw"] for x in archive.iter_media(path, kind="image", warnings=[])] == [expected] * 2


@pytest.mark.parametrize("bad", ["../x.png", "/x.png", "a/../x.png", "C:/a.jpg", "docs\\x.png", "a\nx.png"])
def test_unsafe_zip_fails_before_first_yield(tmp_path, bad):
    path = make_zip(tmp_path, [("a.png", picture()), (bad, b"unsafe")])
    with pytest.raises(ValueError, match="unsafe"):
        next(archive.iter_media(path, warnings=[]))


def test_zip_rejects_link_members_and_staging_links(tmp_path):
    member = zipfile.ZipInfo("photo.jpg")
    member.create_system = 3
    member.external_attr = (stat.S_IFLNK | 0o777) << 16
    path = make_zip(tmp_path, [(member, b"target")])
    with pytest.raises(ValueError, match="link"):
        list(archive.iter_media(path, warnings=[]))
    other = tmp_path / "staged.zip"
    other.symlink_to(path)
    with pytest.raises(ValueError, match="Cannot read"):
        list(archive.iter_media(other, warnings=[]))


@pytest.mark.parametrize("bad", ["count", "size", "zip64"])
def test_reject_invalid_footer_before_zipfile_allocations(tmp_path, monkeypatch, bad):
    path = make_zip(tmp_path, [("photo.jpg", picture())])
    raw = bytearray(path.read_bytes())
    pos = raw.rindex(b"PK\x05\x06")
    if bad == "count":
        struct.pack_into("<HH", raw, pos+8, 65535, 65535)
    elif bad == "size":
        struct.pack_into("<I", raw, pos+12, 2**31)
    else:
        raw[pos - 20:pos - 16] = b"PK\x06\x07"
    path.write_bytes(raw)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a: pytest.fail("oversized metadata parsed"))
    with pytest.raises(ValueError):
        list(archive.iter_media(path, warnings=[]))


def test_zip_limits_encryption_compression_and_payload_integrity(tmp_path, monkeypatch):
    path = make_zip(tmp_path, [("a.png", picture()), ("b.png", picture())])
    raw = bytearray(path.read_bytes())
    struct.pack_into("<I", raw, raw.rindex(b"PK\x01\x02") + 42, 0)
    path.write_bytes(raw)
    with pytest.raises(ValueError, match="overlapping"):
        next(archive.iter_media(path, warnings=[]))
    with pytest.raises(ValueError, match="compression ratio"):
        path = make_zip(tmp_path, [("huge.png", b"0" * 2**21)])
        list(archive.iter_media(path, warnings=[]))
    with pytest.raises(ValueError, match="deflated"):
        path = make_zip(tmp_path, [("photo.png", picture())], zipfile.ZIP_BZIP2)
        list(archive.iter_media(path, warnings=[]))
    path = make_zip(tmp_path, [("photo.png", picture())], zipfile.ZIP_STORED)
    raw = bytearray(path.read_bytes())
    pos = raw.index(b"PK\x01\x02")
    raw[pos + 8] |= 1
    path.write_bytes(raw)
    with pytest.raises(ValueError, match="encryption"):
        list(archive.iter_media(path, warnings=[]))
    raw[pos + 8] &= ~1
    raw[raw.index(picture())] ^= 1
    path.write_bytes(raw)
    with pytest.raises(ValueError, match="Cannot read"):
        list(archive.iter_media(path, warnings=[]))
    monkeypatch.setattr(archive, "_MAX_CONTENTS", 4)
    with pytest.raises(ValueError, match="limits"):
        list(archive.iter_media(path, warnings=[]))


PAGE = "https://www.facebook.com/Example.Name/photos/?fbclid=hidden"
CDN = "https://scontent-iad.xx.fbcdn.net/"


def snapshot(tmp_path, parts, *, page=PAGE, root=PAGE, newline="\r\n", close=True):
    body = "From: <Saved by Blink>\n"
    if page:
        body += f"Snapshot-Content-Location: {page}\n"
    body += ('MIME-Version: 1.0\nContent-Type: multipart/related;\n'
             '\ttype="text/html";\n\tboundary="----Boundary-123"\n\n'
             '------Boundary-123\nContent-Type: text/html; charset=utf-8\n')
    if root:
        body += f"Content-Location: {root}\n"
    body += ('Content-Transfer-Encoding: quoted-printable\n\n'
             '<script src="https://bad.example/x"></script>\n')
    for link, mime, data in parts:
        encoded = base64.encodebytes(data).decode() if isinstance(data, bytes) else data
        body += (f'------Boundary-123\nContent-Location: {link}\nContent-Type: {mime}\n'
                 f'Content-Transfer-Encoding: base64\n\n{encoded}\n')
    if close:
        body += "------Boundary-123--\n"
    path = tmp_path / "page.mhtml"
    path.write_bytes(body.replace("\n", newline).encode())
    return path


@pytest.mark.parametrize("newline", ["\r\n", "\n"])
def test_chrome_snapshot_uses_only_embedded_cdn_media_and_scrubs_provenance(tmp_path, monkeypatch, newline):
    def no_network(*args, **kwargs):
        pytest.fail("offline archive parser attempted a request")

    monkeypatch.setattr("modelmanager.safe_http.fetch", no_network)
    monkeypatch.setattr(archive, "_CHUNK", 67)  # force multiple base64 quartets across chunk boundaries
    photo = picture()
    path = snapshot(tmp_path, [
        ("https://static.xx.fbcdn.net/rsrc.php/x", "image/png", b"static"),
        (CDN + "emoji/like.png", "image/png", b"emoji"),
        (CDN + "user.jpg?stp=dst-jpg_s48x48", "image/jpeg", b"small avatar"),
        ("https://scontent.fbcdn.net.bad.example/img.jpg", "image/jpeg", b"other domain"),
        ("http://127.0.0.1/test", "image/png", b"local"),
        (CDN + "x.svg", "image/svg+xml", b"<svg>"),
        (CDN + "broken.jpg", "image/jpeg", "ab!!"),
        (CDN + "image.png?oh=secret", "image/png", photo),
        (CDN + "video.mp4", "video/mp4", b"movie"),
    ], newline=newline)
    warnings = []
    items = list(archive.iter_media(path, warnings=warnings))
    assert [x["raw"] for x in items] == [photo, b"movie"]
    assert [x["filename"] for x in items] == ["media.png", "media.mp4"]
    assert all(x["source"] == "https://www.facebook.com/example.name/photos" for x in items)
    assert "secret" not in repr(items) and "hidden" not in repr(items)
    assert len(warnings) == 1 and "incomplete" in warnings[0]
    videos = list(archive.iter_media(path, kind="video", warnings=[]))
    assert len(videos) == 1 and videos[0]["kind"] == "video"
    messages = []
    assert len(list(archive.iter_media(path, limit=1, warnings=messages))) == 1
    assert "limit" in messages[-1]


@pytest.mark.parametrize("options", [
    {"page": "https://other.example/a"}, {"root": "https://www.facebook.com/another.name"},
    {"root": None, "page": None}, {"page": "example.name"}, {"close": False},
])
def test_requires_complete_snapshot_and_consistent_facebook_origin(tmp_path, options):
    path = snapshot(tmp_path, [(CDN + "photo.png", "image/png", picture())], **options)
    with pytest.raises(ValueError):
        next(archive.iter_media(path, warnings=[]))


@pytest.mark.parametrize("options", [{"page": None}, {"root": None}])
def test_accepts_one_origin_and_honors_cancellation(tmp_path, options):
    path = snapshot(tmp_path, [(CDN + "x.png", "image/png", picture())] * 2, **options)
    events = []

    def checkpoint():
        if events:
            raise InterruptedErrorForTest

    class InterruptedErrorForTest(Exception):
        pass

    it = archive.iter_media(path, checkpoint=checkpoint, warnings=[])
    events.append(next(it))
    assert events[0]["raw"] == picture()
    with pytest.raises(InterruptedErrorForTest):
        next(it)


@pytest.mark.parametrize("bad", [{"limit": 0}, {"limit": True}, {"limit": 101}, {"kind": "media"}])
def test_rejects_unbounded_or_invalid_settings(tmp_path, bad):
    with pytest.raises(ValueError, match="Choose photos"):
        next(archive.iter_media(tmp_path / "not-opened.zip", warnings=[], **bad))
