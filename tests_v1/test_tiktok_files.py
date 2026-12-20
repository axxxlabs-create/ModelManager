"""Offline checks for optional public TikTok attachments. No external requests."""
import json

import pytest

from modelmanager import connectors, tiktok_files as files
from modelmanager.safe_http import NetworkError, Response
from modelmanager.tiktok_profile import Blocked


SITE = "https://www.tiktok.com"
VID = "7900000000000000123"
POST = f"{SITE}/@demo.name/video/{VID}"
SLIDES = POST.replace("/video/", "/photo/")
CDN = "https://p16-sign.tiktokcdn-us.com"
RULES = CDN + "/robots.txt"
MOVIE = CDN + "/download.mp4?signature=transient"
PIC = CDN + "/photo.webp"


def _item(**changes):
    base = {"id": VID, "author": {"uniqueId": "Demo.Name"},
            "video": {"downloadAddr": MOVIE, "playAddr": CDN + "/stream"}}
    return {**base, **changes}


def _html(item, *, status=0, sigi=False):
    if sigi:
        return '<script id="SIGI_STATE">' + json.dumps({"ItemModule": {VID: item}}) + "</script>"
    detail = {"statusCode": status, "itemInfo": {"itemStruct": item}}
    body = {"__DEFAULT_SCOPE__": {"webapp.video-detail": detail}}
    return '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">' + json.dumps(body) + "</script>"


@pytest.mark.parametrize("sigi", [False, True])
def test_explicit_download_offer_only(sigi):
    page = (f'<link rel="canonical" href="/@Demo.Name/video/{VID}?x=temporary">'
            '<script id="SIGI_STATE">{broken}</script>' + _html(_item(), sigi=sigi))
    assert files.post_files(page, POST) == [("video", 1, MOVIE)]
    assert files.post_files(page.replace(VID, "123", 1), POST.replace(VID, "123")) == []
    page = _html(_item(author="demo.name", id=int(VID), video={"playAddr": MOVIE}), sigi=sigi)
    assert files.post_files(page, POST) == []
    assert files.post_files(_html(_item(), sigi=sigi), SLIDES) == []


@pytest.mark.parametrize("changes", [
    {"id": "123"}, {"author": {"uniqueId": "someone.else"}}, {"author": None},
    {"privateItem": True}, {"secret": True}, {"friendsOnly": True}, {"isForStory": True},
    {"isContentClassified": True}, {"downloadOff": True}, {"isPrivate": True},
    {"allowDownload": False}, {"allowDownload": 0}, {"downloadDisabled": True},
    {"author": {"uniqueId": "demo.name", "privateAccount": True}},
    {"video": {"downloadAddr": MOVIE, "allowDownload": False}},
    {"video": {"downloadAddr": MOVIE, "allowDownload": 0}},
    {"video": {"downloadAddr": MOVIE, "downloadOff": True}},
    {"video": {"downloadAddr": [MOVIE]}}, {"video": {"playAddr": MOVIE}},
])
def test_ineligible_or_mismatched_items(changes):
    assert files.post_files(_html(_item(**changes)), POST) == []


def test_photo_slides_preserve_numbering_when_a_url_is_missing():
    slide = {"imageURL": {"urlList": [PIC, CDN + "/mirror.jpg"]}}
    last = {"imageURL": {"urlList": [PIC + "?variant=3"]}}
    item = _item(author="demo.name", imagePost={"images": [slide, {}, last]})
    assert files.post_files(_html(item), SLIDES) == [
        ("image", 1, PIC), ("image", 2, None), ("image", 3, PIC + "?variant=3")]
    assert files.post_files(_html(_item(imagePost={"images": [slide] * 51})), SLIDES) == []
    assert files.post_files(_html(_item(imagePost={"images": "wrong"})), SLIDES) == []


def test_untrusted_page_and_status_handling():
    valid = _html(_item())
    assert files.post_files(valid.replace("__UNIVERSAL_DATA_FOR_REHYDRATION__", "not-a-post"), POST) == []
    assert files.post_files(_html(_item(), status=123), POST) == []
    assert files.post_files('<script id="SIGI_STATE">' + "[" * 30001 + "</script>", POST) == []
    with pytest.raises(NetworkError):
        files.post_files("<" * 50001, POST)
    with pytest.raises(ValueError):
        files.post_files(f'<link rel="canonical" href="{SLIDES}">' + valid, POST)
    for gate in ("<title>Sign in to TikTok</title>", "<title>Verification</title>", '<input type="password">'):
        with pytest.raises(Blocked):
            files.post_files(gate + valid, POST)


def test_large_flat_array_rejected_before_json_decode(monkeypatch):
    html = '<script id="SIGI_STATE">[' + "0," * 250000 + "0]</script>"
    monkeypatch.setattr(files.json, "loads", lambda _: pytest.fail("large array was decoded"))
    assert files.post_files(html, POST) == []


@pytest.fixture
def network(monkeypatch):
    routes, seen, checkpoints = {}, [], []

    def request(url, method, headers, body, max_bytes, timeout):
        assert method == "GET" and body is None and 0 < timeout <= 30
        assert not {"cookie", "authorization"}.intersection(key.lower() for key in headers)
        seen.append((url, max_bytes))
        if url.endswith("/robots.txt") and url not in routes:
            return Response(404, {}, b"", url)
        response = routes[url]
        if isinstance(response, BaseException):
            raise response
        status, headers, payload = response
        return Response(status, headers, payload, url)

    monkeypatch.setattr(files.safe_http, "_one_request", request)
    monkeypatch.setattr(connectors.time, "sleep", lambda _: None)
    return files.PublicFiles(lambda: checkpoints.append(True)), routes, seen, checkpoints


def test_one_page_one_file_and_per_host_robots_cache(network):
    batch, routes, seen, checkpoints = network
    routes[POST] = 200, {"content-type": "text/html"}, _html(_item()).encode()
    routes[MOVIE] = 200, {"content-type": "Video/MP4; codecs=h264"}, b"movie"
    routes[PIC] = 200, {"content-type": "image/webp"}, b"image"
    assert batch.post(POST) == [("video", 1, MOVIE)]
    assert batch.fetch(MOVIE, "video") == (b"movie", "post.mp4")
    assert batch.fetch(PIC, "image") == (b"image", "image.jpg")
    assert batch.fetch(PIC, "cover") == (b"image", "image.jpg")
    assert seen == [(SITE + "/robots.txt", 256 * 1024), (POST, 3 * files.MIB),
                    (RULES, 256 * 1024), (MOVIE, 32 * files.MIB), (PIC, 12 * files.MIB),
                    (PIC, 12 * files.MIB)]
    assert batch.left == 256 * files.MIB - 15 and len(checkpoints) >= 4
    assert not batch.notice


@pytest.mark.parametrize("url", [
    None, "http://p16.tiktokcdn.com/track", "https://user@tiktokcdn.com/x",
    "https://cdn.tiktok.com.evil.example/video", "https://eviltiktokcdn.com/file",
    "https://cdn.tiktok.com:80/file", "https://127.0.0.1/abc", PIC + "?access_token=transient",
])
def test_invalid_hosts_or_credentials_never_contacted(network, url):
    batch, _, seen, _ = network
    with pytest.raises(NetworkError) as exc:
        batch.fetch(url, "image")
    assert not seen and "transient" not in str(exc.value)


@pytest.mark.parametrize(("kind", "mime", "status"), [
    ("video", "image/png", 200), ("image", "video/webm", 200), ("cover", "text/html", 200),
    ("image", "image/svg+xml", 200), ("video", "application/vnd.apple.mpegurl", 200),
    ("video", "video/mp4", 404), ("video", "video/mp4", 206),
])
def test_declared_type_and_http_status_must_match(network, kind, mime, status):
    batch, routes, _, _ = network
    routes[MOVIE] = status, {"content-type": mime}, b"untrusted bytes"
    with pytest.raises(NetworkError) as exc:
        batch.fetch(MOVIE, kind)
    assert "transient" not in str(exc.value)


@pytest.mark.parametrize(("target", "status"), [
    (POST, 429), (POST, 403), (RULES, 403), (MOVIE, 401), (MOVIE, 429), (MOVIE, 451),
])
def test_blocked_batch_stops_next_post_and_download(network, target, status):
    batch, routes, seen, _ = network
    routes[target] = status, {}, b""
    with pytest.raises(Blocked):
        if target == POST:
            batch.post(POST)
        else:
            batch.fetch(MOVIE, "video")
    prior = list(seen)
    assert batch.notice and "transient" not in batch.notice
    with pytest.raises(NetworkError):
        batch.fetch(PIC, "image")
    with pytest.raises(NetworkError):
        batch.post(SLIDES)
    assert seen == prior


def test_cdn_policy_denial_and_unsafe_redirect(network):
    batch, routes, seen, _ = network
    routes[MOVIE] = 302, {"location": "https://outside.example/transient"}, b""
    with pytest.raises(NetworkError):
        batch.fetch(MOVIE, "video")
    assert [url for url, _ in seen] == [RULES, MOVIE]
    routes[RULES] = 200, {"content-type": "text/plain"}, b"User-agent: *\nDisallow: /"
    batch = files.PublicFiles(lambda: None)
    with pytest.raises(Blocked):
        batch.fetch(MOVIE, "video")
    assert [url for url, _ in seen] == [RULES, MOVIE, RULES]


def test_redirect_rechecks_each_cdn_policy(network):
    batch, routes, seen, _ = network
    origin = "https://v2.tiktokv.com"
    routes[MOVIE] = 302, {"location": origin + "/other.mp4"}, b""
    routes[origin + "/robots.txt"] = 200, {}, b"User-agent: *\nDisallow: /other"
    with pytest.raises(Blocked):
        batch.fetch(MOVIE, "video")
    assert [url for url, _ in seen] == [RULES, MOVIE, origin + "/robots.txt"]
    assert batch.notice


def test_robots_connection_failures_count_toward_file_request_cap(network):
    batch, routes, seen, _ = network
    batch.requests = 199
    routes[RULES] = NetworkError("Robots unavailable")
    with pytest.raises(NetworkError):
        batch.fetch(MOVIE, "video")
    with pytest.raises(NetworkError):
        batch.fetch(PIC, "image")
    assert batch.requests == 200 and batch.notice and seen == [(RULES, 256 * 1024)]


def test_failed_request_charges_full_remaining_budget(network):
    batch, routes, seen, _ = network
    batch.left = 37
    routes[MOVIE] = NetworkError("Source unavailable")
    with pytest.raises(NetworkError):
        batch.fetch(MOVIE, "video")
    assert batch.left == 0
    with pytest.raises(NetworkError):
        batch.fetch(PIC, "image")
    assert batch.notice and seen[-1] == (MOVIE, 37)


def test_request_cap_and_cancellation_before_network(network):
    batch, _, seen, _ = network
    batch.requests = 200
    with pytest.raises(NetworkError):
        batch.fetch(PIC, "image")
    assert batch.notice and not seen

    class Stop(Exception):
        pass

    def cancel():
        raise Stop

    cancelled = files.PublicFiles(cancel)
    with pytest.raises(Stop):
        cancelled.post(POST)
    with pytest.raises(Stop):
        cancelled.fetch(PIC, "image")
    assert not seen


@pytest.mark.parametrize("flag", [{"downloadOff":True}, {"allowDownload":False}, {"allowDownload":0}])
def test_photo_download_flags(flag):
    item = _item(imagePost={"images":[{"imageURL":{"urlList":[PIC]}}], **flag})
    assert files.post_files(_html(item),SLIDES) == []
