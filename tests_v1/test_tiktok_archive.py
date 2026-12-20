"""Tests for offline TikTok media selection. Decoding happens later in store_upload."""
import stat
import struct
import zipfile

import pytest

from modelmanager import tiktok_archive as archive


POST = "7123456789012345678"
OTHER = "7123456789012345679"


def make_zip(tmp_path, entries, compression=zipfile.ZIP_DEFLATED):
    path = tmp_path / "profile.ZIP"
    with zipfile.ZipFile(path, "w", compression) as target:
        for name, data in entries:
            target.writestr(name, data)
    return path


@pytest.mark.parametrize("profile", [
    " @CREATOR.Name_1 ", "creator.name_1", "https://www.tiktok.com/@Creator.Name_1",
    "https://m.tiktok.com/@Creator.Name_1/?foo=bar#x", "https://tiktok.com/@creator.name_1/",
])
def test_normalizes_chosen_profile(profile):
    assert archive.normalize_handle(profile) == "creator.name_1"


@pytest.mark.parametrize("value", [
    [], None, 12, "", "x" * 31, ".", "a..b", "x.", "@@name", "user\n", "İ", "two words",
    "https://tiktok.com.evil.test/@creator", "https://me@www.tiktok.com/@creator",
    "https://www.tiktok.com/@name/video/123", "https://tiktok.com/@name?x=\x00",
    "http://www.tiktok.com/@creator", "https://www.tiktok.com/@wrong%2Fname",
])
def test_rejects_non_profiles(value):
    with pytest.raises(ValueError, match="handle"):
        archive.normalize_handle(value)


def test_reads_one_file_at_a_time_without_paths_network_or_other_data(tmp_path, monkeypatch):
    path = make_zip(tmp_path, [
        ("data/records.json", b"secret"),
        ("avatar.jpg", b"avatar"),
        ("20260101.jpg", b"phone"),
        ("__MACOSX/" + POST + ".jpg", b"other"),
        (".hidden/" + POST + ".mp4", b"other"),
        ("@Creator/album/" + POST + "_10.JPG", b"ten"),
        ("@Creator/" + OTHER + ".MP4", b"movie"),
        ("album/" + POST + "/02.png", b"two"),
        ("album/tiktok_" + POST + "_1.WebP", b"one"),
        ("album/" + POST + "_11.jpg", b""),
    ])

    def unexpected(*a, **kw):
        pytest.fail("offline ZIP reader extracted paths or accessed the network")

    monkeypatch.setattr(zipfile.ZipFile, "extract", unexpected)
    monkeypatch.setattr(zipfile.ZipFile, "extractall", unexpected)
    monkeypatch.setattr("modelmanager.safe_http.fetch", unexpected)
    seen = []
    read = archive._read_member

    def track(z, member):
        seen.append(member.filename)
        return read(z, member)

    monkeypatch.setattr(archive, "_read_member", track)
    warnings = []
    stream = archive.iter_media(path, handle="https://www.tiktok.com/@Creator/?token=secret", warnings=warnings)
    one = next(stream)
    assert len(seen) == 1
    all_items = [one, *stream]
    assert len(seen) == 4 and all(item["posts"] == 2 and item["total"] == 4 for item in all_items)
    assert [item["raw"] for item in all_items] == [b"one", b"two", b"ten", b"movie"]
    assert [item["slide"] for item in all_items] == [1, 2, 10, 1]
    assert [item["filename"] for item in all_items] == ["media.webp", "media.png", "media.jpg", "media.mp4"]
    assert all(item["tiktok_id"] == POST and item["kind"] == "image"
               and item["source"] == "https://www.tiktok.com/@creator/photo/" + POST
               for item in all_items[:3])
    assert all_items[-1]["kind"] == "video"
    assert all_items[-1]["source"] == "https://www.tiktok.com/@creator/video/" + OTHER
    assert len(warnings) == 2 and "secret" not in repr([all_items, warnings])
    assert list(tmp_path.iterdir()) == [path]


def test_limit_keeps_whole_posts_and_honors_cancellation(tmp_path):
    path = make_zip(tmp_path, [
        (POST + "_1.jpg", b"a"), (OTHER + ".mov", b"b"), (POST + "_2.jpg", b"c"),
    ])
    warnings = []
    items = list(archive.iter_media(path, handle="@me", limit=1, warnings=warnings))
    assert [row["raw"] for row in items] == [b"a", b"c"]
    assert all(row["posts"] == 1 and row["total"] == 2 for row in items)
    assert len(warnings) == 1 and "requested" in warnings[0]

    class Cancelled(Exception):
        pass

    def checkpoint():
        if cancelled:
            raise Cancelled

    cancelled = False
    stream = archive.iter_media(path, handle="me", checkpoint=checkpoint)
    assert next(stream)["raw"] == b"a"
    cancelled = True
    with pytest.raises(Cancelled):
        next(stream)


@pytest.mark.parametrize("limit", [0, True, 101, "12"])
def test_limits_validated_before_open(tmp_path, limit):
    with pytest.raises(ValueError, match="limit"):
        next(archive.iter_media(tmp_path / "missing.zip", handle="me", limit=limit))


@pytest.mark.parametrize("bad, reason", [
    ("../file.txt", "unsafe"), ("bad\\path.jpg", "unsafe"),
    ("@other/" + OTHER + ".mov", "another account"), (OTHER + "/" + POST + ".jpg", "different"),
    (POST + "_01.jpg", "uniquely numbered"), (POST + "_2.mp4", "one video"),
])
def test_unsafe_or_ambiguous_zip_fails_before_first_file(tmp_path, bad, reason):
    path = make_zip(tmp_path, [(POST + ".png", b"one"), (bad, b"two")])
    with pytest.raises(ValueError, match=reason):
        next(archive.iter_media(path, handle="creator"))


def test_reject_links_and_unsupported_compression(tmp_path):
    member = zipfile.ZipInfo(POST + ".jpg")
    member.create_system = 3
    member.external_attr = (stat.S_IFLNK | 0o777) << 16
    path = make_zip(tmp_path, [(member, b"target")])
    with pytest.raises(ValueError, match="link"):
        next(archive.iter_media(path, handle="creator"))
    link = tmp_path / "link.zip"
    link.symlink_to(path)
    with pytest.raises(ValueError, match="regular"):
        next(archive.iter_media(link, handle="creator"))
    path = make_zip(tmp_path, [(POST + ".jpg", b"data")], zipfile.ZIP_BZIP2)
    with pytest.raises(ValueError, match="deflated"):
        next(archive.iter_media(path, handle="creator"))


def test_reject_empty_oversized_corrupted_and_unmatched_archives(tmp_path, monkeypatch):
    path = make_zip(tmp_path, [("profile.json", b"secret"), ("123.jpg", b"other")])
    with pytest.raises(ValueError, match="No matching media"):
        next(archive.iter_media(path, handle="creator"))
    with monkeypatch.context() as m:
        m.setattr(archive, "MAX_FILE", 10)
        with pytest.raises(ValueError, match="64 MiB"):
            next(archive.iter_media(path, handle="creator"))
    path = make_zip(tmp_path, [(POST + ".jpg", b"0" * (2 * 1024**2))])
    with pytest.raises(ValueError, match="compression ratio"):
        next(archive.iter_media(path, handle="creator"))
    path = make_zip(tmp_path, [(POST + ".jpg", b"somedata")], zipfile.ZIP_STORED)
    path.write_bytes(path.read_bytes().replace(b"somedata", b"tampered"))
    with pytest.raises(ValueError, match="Cannot read"):
        next(archive.iter_media(path, handle="creator"))
    path.write_bytes(b"")
    with pytest.raises(ValueError, match="nonempty"):
        next(archive.iter_media(path, handle="creator"))


def test_preflight_entry_and_post_limits(tmp_path, monkeypatch):
    entries = [(f"{int(POST) + n}.mp4", b"x") for n in range(101)]
    path = make_zip(tmp_path, entries)
    with pytest.raises(ValueError, match="100 TikTok"):
        next(archive.iter_media(path, handle="creator", limit=1))
    path = make_zip(tmp_path, entries[:100])
    assert len(list(archive.iter_media(path, handle="me"))) == 100
    path = make_zip(tmp_path, [(f"{POST}_{n}.jpg", b"slide") for n in range(1, 501)])
    assert len(list(archive.iter_media(path, handle="me"))) == 500
    raw = bytearray(path.read_bytes())
    struct.pack_into("<HH", raw, raw.rindex(b"PK\x05\x06") + 8, 501, 501)
    path.write_bytes(raw)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a: pytest.fail("oversized directory parsed"))
    with pytest.raises(ValueError, match="500 ZIP"):
        next(archive.iter_media(path, handle="creator"))
