"""Synthetic Facebook HTML, redirects and CDN responses. No live connections."""
import json

import pytest

from modelmanager import connectors, facebook_public as fb
from modelmanager.safe_http import NetworkError, Response

ROOT = "https://www.facebook.com"
PROFILE = ROOT + "/example.profile"
CDN = "https://scontent.region.fbcdn.net"
VIDEO = "https://video.region.fbsbx.com"


@pytest.mark.parametrize(("raw", "path"), [
    ("@Example.Profile", "/example.profile"),
    ("  Example.Profile ", "/example.profile"),
    ("facebook.com/Example.Profile", "/example.profile"),
    ("https://m.facebook.com/Example.Profile/?mibextid=tracker#marker", "/example.profile"),
    ("1234567890", "/profile.php?id=1234567890"),
    (ROOT + "/12345/photos", "/profile.php?id=12345&sk=photos"),
    (ROOT + "/people/Test-User/12345/", "/profile.php?id=12345"),
    (ROOT + "/profile.php?ref=other&id=12345&sk=videos", "/profile.php?id=12345&sk=videos"),
    (ROOT + "/photo/?fbid=12&set=a.34", "/photo?fbid=12"),
    (ROOT + "/media/set/?set=a.123", "/media/set?set=a.123"),
    (ROOT + "/example/photos/a.123/456/", "/example/photos/a.123/456"),
    (ROOT + "/123/videos/456/", "/123/videos/456"),
    (ROOT + "/watch/?v=11123", "/watch?v=11123"),
    (ROOT + "/story.php?story_fbid=123&id=456", "/story.php?story_fbid=123&id=456"),
    (ROOT + "/example/posts/pfbidAbcde123/", "/example/posts/pfbidAbcde123"),
    (ROOT + "/reel/12345/", "/reel/12345"),
    (ROOT + "/share/r/AbCD1234/?mibextid=abc", "/share/r/AbCD1234"),
])
def test_normalize_public_page(raw, path):
    url = fb.normalize_source(raw)
    assert url == ROOT + path
    assert fb.normalize_source(url) == url


@pytest.mark.parametrize("value", [
    None, "", "a b", "@@", "http://facebook.com/user", "https://www.facebook.com.evil.example/sample",
    "https://graph.facebook.com/user", "https://facebook.com:80/profile", "https://u@facebook.com/test",
    "https://127.0.0.1/private", "https://evil.example/user", ROOT + "/login", ROOT + "/logout.php",
    ROOT + "/profile.php?id=123&id=456", ROOT + "/profile.php?id=abc", ROOT + "/groups/name",
    ROOT + "/me/photos/../private", ROOT + "/example/%2e%2e", ROOT + "/profile.php?id=123%2Ftest",
    ROOT + "/example?%61ccess_token=secret", ROOT + "/example?API_KEY=secret",
    ROOT + "/l.php?u=https://other.example", ROOT + "/settings", CDN + "/pic.jpg?sig=abc",
])
def test_not_a_source(value):
    with pytest.raises(ValueError) as error:
        fb.normalize_source(value)
    assert "secret" not in str(error.value)


@pytest.fixture
def network(monkeypatch):
    routes, seen, limits = {}, [], []
    def request(url, method, headers, body, max_bytes, timeout):
        assert method == "GET" and body is None and 0 < timeout <= 30
        assert not set(map(str.lower, headers)).intersection({"authorization", "cookie"})
        seen.append(url)
        limits.append(max_bytes)
        if url.endswith("/robots.txt") and url not in routes:
            return Response(404, {}, b"", url)
        response = routes[url]
        if isinstance(response, str):
            return Response(200, {"content-type": "text/html; charset=utf-8"}, response.encode(), url)
        status, hdrs, data = response
        return Response(status, hdrs, data, url)
    monkeypatch.setattr(fb.safe_http, "_one_request", request)
    monkeypatch.setattr(connectors.time, "sleep", lambda seconds: None)
    return routes, seen, limits


def test_extract_scoped_media_and_follow_pages(network):
    routes, seen, limits = network
    routes[PROFILE] = f"""
      <meta property="og:image" content="{CDN}/a.jpg?sig=temporary">
      <img src="{CDN}/a.jpg?sig=temporary">
      <a href="/other/photos">Someone else</a>
      <a href="https://outside.example/news">News</a>
      <a href="/example.profile/photos?ref=track">Photos</a>
      <nav><img src="{CDN}/menu.jpg"></nav>
      <div class="suggested"><img src="{CDN}/friend.jpg"></div>
      <img src="{CDN}/avatar.jpg" alt="A profile picture">
      <img src="{CDN}/small.jpg" width="32">
      <img src="https://static.xx.fbcdn.net/rsrc.php/icon.png">
      <img src="http://scontent.fbcdn.net/wrong.jpg">
      <img src="https://scontent.fbcdn.net.evil.example/wrong.jpg">
      <img src="https://outside.example/wrong.jpg">
      <img src="{CDN}/wrong.jpg?access_token=hidden">
      <script>fetch("{CDN}/never.jpg")</script>
    """
    routes[PROFILE + "/photos"] = f"""
      <img srcset="{CDN}/small.jpg 200w, {CDN}/large.jpg 1080w" src="{CDN}/thumb.jpg">
      <a rel="next" href="?after=temporary_cursor">Next</a>
      <a href="/other/posts/123">Other post</a>
      <a href="/example.profile/photos">Self</a>"""
    routes[PROFILE + "/photos?after=temporary_cursor"] = f"""
      <video><source src="{VIDEO}/media.mp4?sig=temporary"></video>
      <script type="application/ld+json">{{"@type":"ImageObject","contentUrl":"{CDN}/art.png",
       "author":{{"image":"{CDN}/skip.jpg"}}}}</script>
      <a rel="next" href="?after=temporary_cursor">Repeated</a>"""
    result = fb.discover("@Example.Profile")
    assert result["pages"] == 3 and not result["warnings"]
    assert seen == [ROOT + "/robots.txt", PROFILE, PROFILE + "/photos", PROFILE + "/photos?after=temporary_cursor"]
    assert limits == [256*1024] + [3*1024*1024]*3
    assert [m["url"] for m in result["media"]] == [
        CDN + "/a.jpg?sig=temporary", CDN + "/large.jpg", VIDEO + "/media.mp4?sig=temporary", CDN + "/art.png"]
    assert result["media"][2]["kind"] == "video"
    assert "temporary" not in json.dumps([{k:v for k,v in m.items() if k != "url"} for m in result["media"]])


def test_media_and_page_cap_and_kind(network):
    routes, seen, _ = network
    routes[PROFILE] = f'<img src="{CDN}/a.jpg"><video src="{VIDEO}/x.mp4"></video><a href="/example.profile/videos">More</a>'
    limited = fb.discover(PROFILE, max_pages=1, kind="video")
    assert limited["pages"] == 1 and limited["warnings"]
    assert [m["kind"] for m in limited["media"]] == ["video"]
    assert len(fb.discover(PROFILE, limit=1)["media"]) == 1
    assert len(seen) == 4


def test_policy_and_redirect_denials(network):
    routes, seen, _ = network
    routes[ROOT + "/robots.txt"] = 200, {}, b"User-agent: *\nDisallow: /"
    with pytest.raises(NetworkError, match="robots"):
        fb.discover(PROFILE)
    assert seen == [ROOT + "/robots.txt"]
    routes[ROOT + "/robots.txt"] = 302, {"location": "https://elsewhere.example/robots.txt"}, b""
    with pytest.raises(NetworkError):
        fb.discover(PROFILE)
    del routes[ROOT + "/robots.txt"]
    for redirect in ("https://elsewhere.example/x", "/other/photos", "http://www.facebook.com/sample", "/login"):
        routes[PROFILE] = 302, {"location": redirect}, b""
        with pytest.raises(NetworkError):
            fb.discover(PROFILE)
        assert seen[-1] == PROFILE


def test_share_link_and_robots_recheck(network):
    routes, seen, _ = network
    share = ROOT + "/share/abcd1234"
    routes[ROOT + "/robots.txt"] = 200, {}, b"User-agent: *\nDisallow: /example.profile"
    routes[share] = 302, {"location": PROFILE}, b""
    with pytest.raises(NetworkError, match="robots"):
        fb.discover(share)
    assert seen[-1] == share
    del routes[ROOT + "/robots.txt"]
    routes[PROFILE] = f'<img src="{CDN}/a.jpg">'
    assert fb.discover(share)["media"][0]["source"] == PROFILE


def test_login_empty_and_controlled_partial(network):
    routes, seen, _ = network
    routes[PROFILE] = f'<title>Log in to Facebook</title><meta property="og:image" content="{CDN}/logo.jpg">'
    with pytest.raises(NetworkError, match="sign-in"):
        fb.discover(PROFILE)
    routes[PROFILE] = "<title>Artist</title>"
    empty = fb.discover(PROFILE)
    assert not empty["media"] and empty["warnings"]
    routes[PROFILE] = f'<img src="{CDN}/a.jpg"><a href="/example.profile/photos">More</a>'
    routes[PROFILE + "/photos"] = 403, {}, b"PRIVATE"
    partial = fb.discover(PROFILE)
    assert len(partial["media"]) == 1 and partial["warnings"] and "PRIVATE" not in str(partial)
    routes[PROFILE + "/photos"] = 429, {}, b"slow down"
    with pytest.raises(fb.RateLimited):
        fb.discover(PROFILE)


def test_checkpoint_interrupts_before_network(network):
    _, seen, _ = network
    def interrupt():
        raise RuntimeError("stopped")
    with pytest.raises(RuntimeError, match="stopped"):
        fb.discover(PROFILE, checkpoint=interrupt)
    assert not seen


def test_cdn_scope_crawl_pacing_size_mime_and_rate(network, monkeypatch):
    routes, seen, limits = network
    url = CDN + "/photo.jpg?sig=temp"
    for unsafe in ("http://scontent.fbcdn.net/a.jpg", "https://fbcdn.net.evil.example/a.jpg",
                   "https://evil.example/not-a-cdn", PROFILE, CDN + "/bad.svg", CDN + "/bad.jpg?token=secret"):
        assert not fb.is_media_url(unsafe)
        with pytest.raises(NetworkError):
            fb.download(unsafe)
    assert not seen
    pauses = []
    monkeypatch.setattr(connectors.time, "sleep", pauses.append)
    routes[url] = 200, {"content-type":"image/jpeg; charset=binary"}, b"jpeg"
    with fb.batch():
        assert fb.download(url, max_bytes=10) == (b"jpeg", "image/jpeg")
        assert fb.download(url, max_bytes=20) == (b"jpeg", "image/jpeg")
    assert seen == [CDN + "/robots.txt", url, url] and pauses
    assert limits == [256*1024, 10, 20]
    with pytest.raises(NetworkError):
        fb.download(url, max_bytes=1)
    for typ in ("image/svg+xml", "text/html", "video/unknown"):
        routes[url] = 200, {"content-type": typ}, b"thumbnail"
        with pytest.raises(NetworkError):
            fb.download(url)
    routes[url] = 302, {"location": "https://other.example/redirect"}, b""
    with pytest.raises(NetworkError):
        fb.download(url)
    assert seen[-1] == url
    routes[url] = 302, {"location": VIDEO + "/asset"}, b""
    routes[VIDEO + "/robots.txt"] = 200, {}, b"User-agent: *\nDisallow: /asset"
    with pytest.raises(NetworkError, match="robots"):
        fb.download(url)
    assert seen[-1] == VIDEO + "/robots.txt"
    for route in (url, CDN + "/robots.txt"):
        routes[route] = 429, {}, b""
        with pytest.raises(fb.RateLimited):
            fb.download(url)


def test_skip_unrelated_linked_profiles_and_prefer_scoped_schema(network):
    routes, seen, _ = network
    routes[PROFILE] = f"""
      <a href="/other/photos/111"><img src="{CDN}/other.jpg"></a>
      <a href="/example.profile/photos/111"><img src="{CDN}/mine.jpg"></a>
      <a href="https://elsewhere.example/"><img src="{CDN}/ad.jpg"></a>
      <script type="application/ld+json">{{"@type":"Article",
      "image":["{CDN}/first.jpg",{{"url":"{CDN}/second.jpg"}}]}}</script>"""
    result = fb.discover(PROFILE, max_pages=1)
    assert [item["url"] for item in result["media"]] == [
        CDN + "/mine.jpg", CDN + "/first.jpg", CDN + "/second.jpg"]


@pytest.mark.parametrize(("retry", "seconds"), [("60", 900), ("7200", 7200), ("invalid", 900),
                                                ("Thu, 01 Jan 1970 02:00:00 GMT", 7201)])
def test_rate_limit_never_shortens_cooldown(network, monkeypatch, retry, seconds):
    routes, _, _ = network
    monkeypatch.setattr(fb.time, "time", lambda: 0)
    routes[PROFILE] = 429, {"retry-after": retry}, b""
    with pytest.raises(fb.RateLimited) as error:
        fb.discover(PROFILE)
    assert error.value.retry_after == seconds
