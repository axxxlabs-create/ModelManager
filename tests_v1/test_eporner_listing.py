"""Fictional source cards and Chrome saves. Nothing contacts a live provider."""
import base64
import quopri
from urllib.parse import urlsplit

import pytest

from modelmanager.eporner_listing import (
    URL_TEMPLATE, canonical_profile, listing_matches, page_url, parse_listing,
)

ROOT = "https://www.eporner.com"
CARD = b'<a href="/pornstar/river-stone/">River Stone</a>'
FILTERS = (
    "age_max=32&height_max=79.57885866&bust_max=47&waist_max=28&hips_max=36&"
    "cup%5B0%5D=BB&cup%5B1%5D=C&cup%5B2%5D=D&cup%5B3%5D=DD&ethnicity=Caucasian&"
    "eye%5B0%5D=Black&eye%5B1%5D=Blue&eye%5B2%5D=Green&eye%5B3%5D=Grey&unit=in"
)


def test_literal_filter_values_and_pages():
    assert URL_TEMPLATE == ROOT + "/pornstar-list/female/{1,2,3}/?" + FILTERS
    for n in (1, 2, 3):
        url = page_url(n)
        assert url == f"{ROOT}/pornstar-list/female/{n}/?{FILTERS}"
        assert listing_matches(url, n)
        reverse = "&".join(reversed(urlsplit(url).query.split("&")))
        assert listing_matches(url.replace(FILTERS, reverse), n)
        for other in (url.replace("32", "35"), url.replace("www.", "bad."),
                      url.replace("https:", "http:"), url.split("?")[0], url + "&unit=cm"):
            assert not listing_matches(other, n)
    assert listing_matches(page_url(1).replace("/1/", "/"), 1)
    assert not listing_matches(page_url(1), 2)
    for invalid in (0, -1, 4, True, "2", 1.0):
        with pytest.raises(ValueError):
            page_url(invalid)
        with pytest.raises(ValueError):
            parse_listing(CARD, invalid)


@pytest.mark.parametrize("path", [
    "javascript:alert(1)", "/pornstar/", "/pornstar-list/female/1/", "/channel/x/",
    "/pornstar/../x/", "/pornstar/%2Fescape/", "/pornstar/%252Fescape/",
    "/pornstar/a%5cb/", "/pornstar/name.js", "/pornstar/unsafe%00name/",
    "/pornstar/%E2%80%AEx/", "https://bad.test/pornstar/river/", "/pornstar/12/",
    "https://eporner.com@bad.test/pornstar/river/", "//user@eporner.com/pornstar/river/",
    "ftp://www.eporner.com/pornstar/river/", "http://eporner.com:9090/pornstar/river/",
    "https://www.eporner.com.evil.test/pornstar/river/", "///pornstar/river/",
    "https:///pornstar/river/", "https://[eporner.com/pornstar/river/",
    "/pornstar/x/other/", "/pornstar/search/", "/pornstar/y%zz/", None,
])
def test_only_direct_trusted_profile_paths(path):
    assert canonical_profile(path) is None


def test_normalization_and_case_sensitive_id():
    assert canonical_profile("http://eporner.com/pornstar/123/Star-Key/?ref=1#tab") == (
        ROOT + "/pornstar/123/Star-Key/")
    assert canonical_profile("//www.eporner.com/de/pornstar/Zoë/photos/") == (
        ROOT + "/pornstar/Zo%C3%AB/")
    assert parse_listing(b'<a href="/pornstar/river-stone-k5LhR/photos/#tab"></a>', 1) == [
        {"url": ROOT + "/pornstar/river-stone-k5LhR/", "name": "River Stone"}]
    assert parse_listing(b'<a href="/pornstar/sky-night/"></a>', 1)[0]["name"] == "Sky Night"


def test_cards_ignore_navigation_embeds_other_hosts_and_duplicate_anchors():
    html = """
        <nav><a href="/pornstar/nav/">Nav</a></nav>
        <script>let example = '<a href="/pornstar/script/">Script</a>'</script>
        <a href="/pornstar/river-stone/?utm=1"><img alt="River Stone videos"></a>
        <a href="/pornstar/123/sky"><img alt="Skye O&#39;Neill"></a>
        <a href="//eporner.com/pornstar/river-stone"><b>River Stöne</b> <em>22 videos</em></a>
        <a href="/pornstar/maya-lake/" title="Maya Lake – 28 videos"></a>
        <a href="/pornstar/river-stone/"><img alt="Watch"></a>
        <a href="/pornstar/no-label/">View profile</a>
        <a href="https://fake.test/pornstar/bad/">Bad</a>
        <aside><a href="/pornstar/other/">Ignore</a></aside>
        <a href="/pornstar/jun-rose/"><b>Jun</b> <strong>Rose</strong></a>
    """
    rows = parse_listing(html.encode(), 2)
    assert [r["name"] for r in rows] == ["River Stöne", "Skye O'Neill", "Maya Lake", "No Label", "Jun Rose"]
    assert [r["url"] for r in rows] == [ROOT + "/pornstar/" + slug + "/" for slug in (
        "river-stone", "123/sky", "maya-lake", "no-label", "jun-rose")]


def capture(url, body, transfer, root=None):
    if transfer == "quoted-printable":
        body = quopri.encodestring(body)
    elif transfer == "base64":
        body = base64.encodebytes(body)
    return (
        f"From: <Saved by Blink>\r\nSnapshot-Content-Location: {url}\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/related;\r\n\tboundary="offline"\r\n\r\n--offline\r\n'
        f"Content-Type: text/html; charset=UTF-8\r\nContent-Location: {root or url}\r\n"
        f"Content-Transfer-Encoding: {transfer}\r\n\r\n"
    ).encode() + body + (
        b'\r\n--offline\r\nContent-Type: text/html\r\n\r\n'
        b'<a href="/pornstar/frame/">Frame</a>\r\n--offline--\r\n'
    )


@pytest.mark.parametrize("transfer", ["quoted-printable", "base64", "binary", "8bit"])
def test_chrome_capture_reads_only_root_html_offline(transfer, monkeypatch):
    def fail(*a, **k):
        pytest.fail("Offline saves cannot request remote resources")
    monkeypatch.setattr("modelmanager.safe_http.fetch", fail)
    data = capture(page_url(2), CARD, transfer)
    assert parse_listing(data, 2) == [{"name": "River Stone", "url": ROOT + "/pornstar/river-stone/"}]
    with pytest.raises(ValueError, match="filters"):
        parse_listing(data, 1)


def test_wrong_saved_origin_or_malformed_archive():
    for raw in (
        capture(page_url(1), CARD, "binary", "https://fake.test/"),
        capture(page_url(1), CARD, "binary")[:-20],
        capture(page_url(1).split("?")[0], CARD, "base64"),
        capture(page_url(1), CARD, "made-up"),
        f"<!-- saved from url=(0270){page_url(3)} -->".encode() + CARD,
    ):
        with pytest.raises(ValueError):
            parse_listing(raw, 1)


def test_block_empty_and_excess_pages_fail_clearly():
    for html in [b"<title>Just a moment...</title>" + CARD, b"Access denied", b"Verify you are human"]:
        with pytest.raises(ValueError, match="blocked"):
            parse_listing(html, 3)
    with pytest.raises(ValueError, match="No profile"):
        parse_listing(b"<h1>Empty directory</h1>", 1)
    with pytest.raises(ValueError, match="4 MiB"):
        parse_listing(CARD + b" " * 4194304, 1)
    with pytest.raises(ValueError, match="500"):
        parse_listing(b"".join(f'<a href="/pornstar/demo-{i}/"></a>'.encode() for i in range(501)), 1)


def test_background_script_is_not_a_challenge_page():
    script = b'<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>'
    assert parse_listing(CARD + script, 1)[0]["name"] == "River Stone"
    with pytest.raises(ValueError, match="blocked"):
        parse_listing(script, 1)
    with pytest.raises(ValueError, match="blocked"):
        parse_listing(b'<form id="challenge-form"></form>' + CARD, 1)
