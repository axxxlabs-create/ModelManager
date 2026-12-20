"""API-free media discovery using synthetic, public-looking HTTP responses."""
import json

import pytest

from modelmanager import connectors, public_import as public, safe_http
from modelmanager.safe_http import NetworkError, Response

ORIGIN = "https://www.instagram.com"
PAGE = ORIGIN + "/p/sample/"
CDN = "https://cdn.example.org"
IMAGE = CDN + "/media.jpg"


@pytest.fixture
def network(monkeypatch):
    routes, calls = {}, []

    def request(url, method, headers, body, max_bytes, timeout):
        assert method in ("HEAD", "GET") and body is None
        assert not {"authorization", "cookie"} & {k.lower() for k in headers}
        assert 0 < max_bytes <= 20 * 1024 * 1024 and 0 < timeout <= 30
        calls.append(url)
        if url.endswith("/robots.txt") and url not in routes:
            return Response(404, {}, b"", url)
        route = routes[url]
        if isinstance(route, str):
            return Response(200, {"content-type": "text/html; charset=utf-8"}, route.encode(), url)
        status, hdr, data = route
        if method == "HEAD":
            return Response(status, hdr, b"", url)
        if len(data) > max_bytes:
            raise safe_http.ResponseTooLarge("too big")
        return Response(status, hdr, data, url)

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected provider API or live network call.")

    for _, _, _, fields, *_ in connectors.SOURCES:
        for field in fields:
            monkeypatch.setenv(field, "do-not-use")
    monkeypatch.setattr(connectors, "collect", forbidden)
    monkeypatch.setattr(connectors, "_api_json", forbidden)
    monkeypatch.setattr(safe_http, "resolve_public", forbidden)
    monkeypatch.setattr(safe_http, "_one_request", request)
    monkeypatch.setattr(connectors.time, "sleep", lambda _: None)
    return routes, calls


@pytest.mark.parametrize("platform", [source for source in connectors.SOURCE_NAMES if source != "reddit"])
def test_all_sources_can_read_public_html_and_direct_files(network, platform):
    routes, calls = network
    domains = next(row[-1] for row in connectors.SOURCES if row[0] == platform)
    domain = "publisher.example.org" if not domains or platform.endswith("_images") else domains[0]
    page = f"https://{domain}/post/44"
    routes[page] = f'<meta property="og:image" content="{IMAGE}?sig=temporary">'
    routes[IMAGE + "?sig=temporary"] = 200, {"content-type": "image/jpeg"}, b"photo"
    routes[IMAGE] = 200, {"content-type": "image/jpeg"}, b"photo2"
    with public.batch():
        result = public.load_public(platform, page)
        assert result["platform"] == platform and not result["links"]
        assert len(result["media"]) == 1
        item = result["media"][0]
        assert item["kind"] == "image" and item["source_url"] == page
        assert public.download_media(item.pop("url")) == (b"photo", "image/jpeg")
        assert "temporary" not in json.dumps(result)
        direct = public.load_public(platform, IMAGE)["media"][0]
        assert public.download_media(direct["url"]) == (b"photo2", "image/jpeg")
    assert calls == [f"https://{domain}/robots.txt", page, CDN + "/robots.txt", IMAGE + "?sig=temporary", IMAGE]


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/a.jpg", "telegram://chat/file", "http://user:pass@example.org/image",
    "https://api.telegram.org/bot12345:secret/getUpdates", "https://graph.facebook.com/page",
    "https://open.tiktokapis.com/v2/user/info", "https://www.googleapis.com/customsearch/v1",
    ORIGIN + "/accounts/login/", ORIGIN + "/%61pi/v1/feed", PAGE + "?%61ccess_token=secret",
    PAGE + "?API_KEY=secret", PAGE + "?sessionid=secret", PAGE + "?X-Amz-Signature=secret",
    IMAGE + "?signature=secret", IMAGE + "?sig=secret", IMAGE + "?token=secret",
    IMAGE + "?oh=secret", IMAGE + "?Expires=1", IMAGE + "?X-Goog-Credential=secret",
    "https://www.facebook.com/story", "https://images.google.com/search?q=sample",
])
def test_reject_unsafe_or_wrong_source_before_network(network, url):
    with pytest.raises(NetworkError) as error:
        public.load_public("instagram", url)
    assert not network[1]
    assert "secret" not in str(error.value)


def test_public_markup_preserves_local_hints_and_orders_after_kind_filter(network):
    routes, calls = network
    routes[PAGE] = """
      <title>Public art collection</title>
      <nav><img src="navigation.jpg"></nav>
      <img src="/logo.png"><img src="/tracker.jpg" width="1">
      <img data-src="/large.jpg" src="/preview.jpg" alt="Model: Sample Name">
      <picture><source srcset="/other.png 520w, /full.png 800w"><img src="/tiny.png"></picture>
      <img src="/large.jpg">
      <video><source data-src="/clip.mp4"></video>
      <video src="/deny.mp4" controlslist="nodownload"></video>
      <script type="application/ld+json">
      {"@type":"Person","name":"Another Person","image":"/portrait.jpg"}
      </script>
      <a href="/file.webm">Public clip</a><a href="/other">Next</a>
      <script>fetch("/script.jpg")</script>
      <img src="http://127.0.0.1/private.jpg"><img src="/a.jpg?session=secret">
      <img src="https://api.telegram.org/bot6666:secret/a.jpg">"""
    result = public.load_public("instagram", PAGE)
    media = result["media"]
    assert [item["url"] for item in media] == [ORIGIN + suffix for suffix in (
        "/large.jpg", "/full.png", "/clip.mp4", "/portrait.jpg", "/file.webm")]
    assert media[0]["name_hints"][0]["name"] == "Sample Name"
    assert media[0]["name_hints"][0]["status"] == "unverified"
    assert media[3]["name_hints"][0]["name"] == "Another Person"
    assert not result["links"] and calls == [ORIGIN + "/robots.txt", PAGE]
    video = public.load_public("instagram", PAGE, 1, kind="video")
    assert [item["url"] for item in video["media"]] == [ORIGIN + "/clip.mp4"]
    assert video["warnings"]


@pytest.mark.parametrize("content", [
    '<meta property="profile:first_name" content="Sample"><a href="/next">More</a>',
    '<script>location.href="sample.jpg";</script>', '<title>Log In</title><img src="/sample.jpg">',
    '<form><input type="password"></form><img src="/sample.jpg">',
    '<img src="/logo.gif"><img src="/pixel.png"><img src="/sample.svg">',
    '<meta name="robots" content="noimageindex"><img src="/sample.jpg">',
    '<video controlslist="nodownload" src="/sample.mp4"></video>',
    (403, {}, b""), (429, {}, b""), (200, {"content-type": "application/json"}, b"{}")
])
def test_no_silent_bookmark_or_login_art(network, content):
    network[0][PAGE] = content
    with pytest.raises(NetworkError, match="ZIP"):
        public.load_public("instagram", PAGE)


def test_signed_redirect_and_extensionless_media_are_ephemeral(network):
    routes, calls = network
    direct = CDN + "/attachment?id=44"
    routes[direct] = 302, {"location": "/temporary?sig=secret"}, b""
    routes[CDN + "/temporary?sig=secret"] = 200, {"content-type": "video/mp4"}, b"clip"
    with public.batch():
        result = public.load_public("instagram", direct)
        assert "secret" not in json.dumps(result)
        assert result["media"][0]["kind"] == "video"
        assert public.download_media(direct) == (b"clip", "video/mp4")
    assert calls == [CDN + "/robots.txt", direct, CDN + "/temporary?sig=secret"]
    routes[direct] = '<img src="photo.jpg">'
    with pytest.raises(NetworkError, match="match"):
        public.load_public("instagram", direct)


def test_extensionless_large_media_and_html_cap(network):
    routes, calls = network
    direct = CDN + "/attachment?id=22"
    data = b"x" * (4 * 1024 * 1024)
    routes[direct] = 200, {"content-type": "video/mp4"}, data
    with public.batch():
        item = public.load_public("instagram", direct)["media"][0]
        assert item["kind"] == "video"
        assert public.download_media(item["url"])[0] == data
    assert calls == [CDN + "/robots.txt", direct, direct, direct]
    routes[PAGE] = 200, {"content-type": "text/html"}, data
    with pytest.raises(safe_http.ResponseTooLarge):
        public.load_public("instagram", PAGE)


def test_page_policy_and_media_redirect_policy(network):
    routes, calls = network
    rules = ORIGIN + "/robots.txt"
    routes[rules] = 200, {}, b"User-agent: *\nDisallow: /p/"
    with pytest.raises(NetworkError, match="robots"):
        public.load_public("instagram", PAGE)
    assert calls == [rules]
    routes[rules] = "<html>Sign in</html>"
    with pytest.raises(NetworkError, match="robots"):
        public.load_public("instagram", PAGE)
    routes[IMAGE] = 302, {"location": "https://elsewhere.example.org/image.jpg"}, b""
    routes["https://elsewhere.example.org/robots.txt"] = 403, {}, b""
    with pytest.raises(NetworkError, match="robots"):
        public.download_media(IMAGE)
    assert calls[-1] == "https://elsewhere.example.org/robots.txt"
    for location in ("http://127.0.0.1/file.jpg", "https://api.example.org/file", ORIGIN + "/accounts/login/"):
        routes[IMAGE] = 302, {"location": location}, b""
        with pytest.raises(NetworkError):
            public.download_media(IMAGE)
        assert calls[-1] == IMAGE


def test_rate_limit_stops_followup_and_direct_html_is_rejected(network):
    routes, calls = network
    routes[IMAGE] = 429, {}, b""
    with public.batch():
        with pytest.raises(NetworkError, match="429"):
            public.download_media(IMAGE)
        with pytest.raises(NetworkError, match="restricted"):
            public.download_media(IMAGE)
        assert calls.count(IMAGE) == 1
    routes[IMAGE] = "<h1>Something else</h1>"
    with pytest.raises(NetworkError, match="supported media"):
        public.download_media(IMAGE)


def test_tiktok_structured_post_respects_download_denial(network):
    page = "https://www.tiktok.com/@sample/video/123"
    item = {"id": "123", "author": "sample", "downloadOff": True,
            "video": {"downloadAddr": "https://cdn.tiktokcdn.com/offered.mp4"}}

    def content():
        data = json.dumps({"ItemModule": {"123": item}})
        return f'<video src="/play.mp4"></video><script id="SIGI_STATE">{data}</script>'
    network[0][page] = content()
    with pytest.raises(NetworkError, match="No matching"):
        public.load_public("tiktok", page)
    item["downloadOff"] = False
    network[0][page] = content()
    result = public.load_public("tiktok", page)
    assert [i["url"] for i in result["media"]] == ["https://cdn.tiktokcdn.com/offered.mp4"]


def test_ephemeral_fields_and_extensionless_explicit_video(network):
    signed = "https://i.pinimg.com/sample?sig=temporary"
    network[0][PAGE] = f"""
      <meta property="og:title" content="{signed}">
      <meta property="og:description" content="{signed}">
      <meta property="og:video" content="{signed}">
      <meta property="og:video:type" content="video/mp4">
      <video src="{signed}" title="{signed}"></video>"""
    result = public.load_public("instagram", PAGE, kind="video")
    assert result["media"][0].pop("url") == signed
    assert "temporary" not in json.dumps(result)


def test_robots_redirects_and_mixed_platform_pages(network):
    routes, calls = network
    rules = ORIGIN + "/robots.txt"
    routes[rules] = 301, {"location": "https://instagram.com/robots.txt"}, b""
    routes[PAGE] = '<img src="/sample.jpg">'
    assert public.load_public("instagram", PAGE)["media"]
    assert calls == [rules, "https://instagram.com/robots.txt", PAGE]
    routes[rules] = 301, {"location": CDN + "/robots.txt"}, b""
    with pytest.raises(NetworkError, match="redirect"):
        public.load_public("instagram", PAGE)
    assert calls[-1] == rules


def test_declared_schema_media_types_and_empty_references(network):
    network[0][PAGE] = """
      <img src=""><meta property="og:image" content="#">
      <video controlsList="nodownload"><video src="/ignore.mp4"></video></video>
      <script type="application/ld+json">
      {"@graph":[{"@type":"VideoObject","contentUrl":"/download/12"},
                 {"@type":"ImageObject","url":"/photo.jpg"}]}
      </script>"""
    result = public.load_public("instagram", PAGE)
    assert [(i["kind"], i["url"]) for i in result["media"]] == [
        ("video", ORIGIN + "/download/12"), ("image", ORIGIN + "/photo.jpg")]


def test_telegram_public_photo_wrap_excludes_unrelated_css(network):
    routes, calls = network
    url = "https://t.me/s/public_sample/42"
    routes[url] = """
    <div style="background-image:url('https://example.org/art.png')"></div>
    <a class="tgme_widget_message_photo_wrap" style="width:100px;background-image:url('https://cdn.example.org/media.jpg')"></a>
    <a class="tgme_widget_message_photo_wrap" style="background-image:url('http://127.0.0.1/file.jpg')"></a>"""
    found = public.load_public("telegram", url)
    assert [item["url"] for item in found["media"]] == [IMAGE]
    assert calls == ["https://t.me/robots.txt",url]
