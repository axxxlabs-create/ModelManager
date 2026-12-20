"""Pasted URLs and public page discovery, using synthetic transport fixtures."""
import json

import pytest

from modelmanager import connectors, tiktok_profile as tt
from modelmanager.safe_http import NetworkError, Response


BASE = "https://www.tiktok.com"
PROFILE = BASE + "/@demo.name"
RULES = BASE + "/robots.txt"
POST = PROFILE + "/video/7900000000123456789"
PHOTO = PROFILE + "/photo/7000000000123456789"


def test_paste_normalizes_and_deduplicates_without_network(monkeypatch):
    monkeypatch.setattr(tt.safe_http, "fetch", lambda *_args, **_kwargs: pytest.fail("network call"))
    links = [POST.replace("www.", "m.").replace("demo", "Demo") + "/?tracking=secret#fragment",
             PHOTO.replace("www.", ""), POST]
    assert tt.parse_links(links) == [{"id": "7900000000123456789", "share_url": POST},
                                    {"id": "7000000000123456789", "share_url": PHOTO}]
    assert len(tt.parse_links([PROFILE + f"/video/{n}" for n in range(100)])) == 100


@pytest.mark.parametrize("bad", [
    None, POST, [], [POST] * 101, [POST, None], [POST, 0], [POST, "/@demo.name/video/123"],
    [POST.replace("https:", "http:")], ["https://vm.tiktok.com/abc"],
    ["https://tiktok.com.evil.example/@demo.name/photo/1"],
    ["https://secret@www.tiktok.com/@demo.name/photo/1"],
    ["https://www.tiktok.com:443/@demo.name/video/1"], [POST + "/extra"],
    [POST + "x"], [PROFILE + "/video/" + "9" * 65], [PROFILE], [POST + "/../123"],
    [POST, PHOTO.replace("demo.name", "someone.else") + "?tracking=secret"],
    [POST.replace("demo.name", "demo..name")], [POST.replace("@", "%40")],
    [POST + "?q=private\nsecret"], [PROFILE + "/photo/١٢٣"],
])
def test_rejects_entire_invalid_batch_without_reflection(bad):
    with pytest.raises(ValueError) as error:
        tt.parse_links(bad)
    assert "secret" not in str(error.value)


@pytest.fixture
def network(monkeypatch):
    routes, seen = {}, []

    def request(url, method, headers, body, max_bytes, timeout):
        assert method == "GET" and body is None and 0 < timeout <= 15
        assert not {"authorization", "cookie"}.intersection(key.lower() for key in headers)
        assert max_bytes == (256 * 1024 if url == RULES else 3 * 1024 * 1024)
        seen.append(url)
        if url == RULES and url not in routes:
            return Response(404, {}, b"", url)
        response = routes[url]
        if isinstance(response, str):
            return Response(200, {"content-type": "text/html; charset=utf-8"}, response.encode(), url)
        status, headers, data = response
        return Response(status, headers, data, url)

    monkeypatch.setattr(tt.safe_http, "_one_request", request)
    monkeypatch.setattr(connectors.time, "sleep", lambda _: None)
    return routes, seen


def test_profile_anchors_only_the_requested_handle(network):
    routes, seen = network
    routes[PROFILE] = f"""
        <link rel="canonical" href="/@Demo.Name/">
        <a href="https://outside.example/@demo.name/video/1">Wrong host</a>
        <a href="/@other/video/12">Other user</a>
        <a href="{POST}?tracking=secret">One</a><a href="{POST}">Duplicate</a>
        <a href="/@Demo.Name/photo/7000000000123456789">Two</a>
        <a href="/@demo.name/video/3/extra">Invalid</a>
        <script>var suggested = "{PROFILE}/video/4"</script>
        <img src="https://cdn.example/ignored.jpg">
    """
    assert tt.discover(PROFILE + "?x=secret") == tt.parse_links([POST, PHOTO])
    assert seen == [RULES, PROFILE]
    assert tt.discover("@Demo.Name", limit=1) == tt.parse_links([POST])


def test_profile_script_scopes_and_escaped_content(network):
    routes, seen = network
    props = {"__DEFAULT_SCOPE__": {"webapp.user-post": {"itemList": [
        {"author": {"uniqueId": "Demo.Name"}, "id": "7900000000123456789",
         "video": {"playAddr": "https://cdn.example/v?token=secret"}, "desc": "A\nsmall story"},
        {"author": "unrelated", "id": "4", "video": {}},
        {"author": "demo.name", "id": "5"}, {"id": "6", "video": {}},
        {"author": "other", "shareUrl": PROFILE + "/video/7"},
        {"author": "demo.name", "id": "8", "shareUrl": PROFILE + "/video/18"},
        {"author": "demo.name", "id": "11", "privateItem": True, "video": {}},
        {"author": {"uniqueId": "demo.name", "privateAccount": True}, "id": "12", "video": {}},
        {"author": "demo.name", "id": "9", "imagePost": {"images": []}},
    ]}}}
    legacy = {"ItemModule": {"10": {"id": 10, "author": "demo.name", "video": {}}}}
    schema = {"@type": "ItemList", "itemListElement": [{"item": {"url": PHOTO + "?secret=1"}}]}
    routes[PROFILE] = f"""
        <a href="{POST}">Already listed</a>
        <script type="application/json">invalid JSON</script>
        <script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{json.dumps(props)}</script>
        <script id="SIGI_STATE">{json.dumps(legacy)}</script>
        <script type="application/ld+json">{json.dumps(schema)}</script>
    """
    rows = tt.discover("demo.name")
    assert [row["share_url"] for row in rows] == [POST, PROFILE + "/photo/9", PROFILE + "/video/10", PHOTO]
    assert rows[0]["title"] == "A small story" and rows[0]["video_description"] == "A\nsmall story"
    assert "secret" not in json.dumps(rows)
    assert seen == [RULES, PROFILE]
    assert tt.discover("demo.name", limit=2) == rows[:2]


def test_robots_policy_and_redirects(network):
    routes, seen = network
    for rules in ((200, {}, b"User-agent: *\nDisallow: /"), (403, {}, b""),
                  (302, {"location": PROFILE}, b""), (200, {}, b"<html>login</html>")):
        routes[RULES] = rules
        with pytest.raises(NetworkError, match="Paste post links"):
            tt.discover("@demo.name")
        assert seen == [RULES]
        seen.clear()
    del routes[RULES]
    for dest in ("/@other", POST, PROFILE + "?secret=abc",
                 "https://example.org/@demo.name", "http://www.tiktok.com/@demo.name"):
        routes[PROFILE] = 302, {"location": dest}, b""
        with pytest.raises(NetworkError, match="redirect") as error:
            tt.discover("@demo.name")
        assert "secret" not in str(error.value)
        assert seen == [RULES, PROFILE]
        seen.clear()
    routes[PROFILE] = 301, {"location": PROFILE + "/"}, b""
    routes[PROFILE + "/"] = f'<a href="{PHOTO}">Photo</a>'
    routes[RULES] = 200, {}, b"User-agent: *\nDisallow: /@demo.name/"
    with pytest.raises(NetworkError, match="robots"):
        tt.discover("@demo.name")
    assert seen == [RULES, PROFILE]
    seen.clear()
    del routes[RULES]
    assert tt.discover("@demo.name") == tt.parse_links([PHOTO])
    assert seen == [RULES, PROFILE, PROFILE + "/"]


@pytest.mark.parametrize("response", [
    (403, {}, b"secret"), (429, {}, b"secret"), (200, {"content-type": "application/json"}, b"{}"),
    "<html><title>Empty profile</title></html>", "<" * 50001, '<a href="/@other/video/123">Other</a>',
    f'<title>Log in to TikTok</title><a href="{POST}">Post</a>',
    f'<link rel="canonical" href="{BASE}/@other"><a href="{POST}">Post</a>',
])
def test_unavailable_profiles_report_fallbacks(network, response):
    routes, seen = network
    routes[PROFILE] = response
    with pytest.raises(NetworkError, match="Paste post links") as error:
        tt.discover("@demo.name")
    assert "secret" not in str(error.value)
    assert seen == [RULES, PROFILE]


def test_bad_profile_or_limit_never_sends_a_request(network):
    _, seen = network
    for name, limit in (("https://evil.example/@x", 1), (POST, 1), (PROFILE, True), (PROFILE, 101)):
        with pytest.raises(ValueError):
            tt.discover(name, limit=limit)
    assert not seen


def test_canonical_post_pages_share_robots_and_pacing(network):
    routes, seen = network
    routes[PROFILE] = f'<a href="{POST}">Post</a>'
    routes[POST] = "<title>Example</title>"
    routes[PHOTO] = 301, {"location": POST}, b""
    rules = tt.public_rules()
    assert tt.discover("@demo.name", rules=rules) == tt.parse_links([POST])
    assert tt.read_public_page(POST, rules=rules) == routes[POST]
    with pytest.raises(NetworkError, match="redirect"):
        tt.read_public_page(PHOTO, rules=rules)
    for link in ("https://outside.example/user", POST + "?private=x", POST + "#fragment", POST + "/etc",
                 "http://www.tiktok.com/@demo.name/video/1", PROFILE + "/login", "/@demo.name", POST + "\n",
                 PROFILE + " "):
        with pytest.raises(NetworkError):
            tt.read_public_page(link, rules=rules)
    assert seen == [RULES, PROFILE, POST, PHOTO]


@pytest.mark.parametrize("status", [401, 403, 429, 451])
def test_profile_and_posts_stop_on_access_errors(network, status):
    routes, seen = network
    routes[POST] = status, {}, b""
    with pytest.raises(tt.Blocked):
        tt.read_public_page(POST)
    routes[POST] = 302, {"location": "/login"}, b""
    with pytest.raises(tt.Blocked):
        tt.read_public_page(POST)
    routes[RULES] = status, {}, b""
    with pytest.raises(tt.Blocked, match="Paste post links"):
        tt.discover("demo.name")
    assert seen == [RULES, POST, RULES, POST, RULES]
