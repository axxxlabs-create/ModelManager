"""Public shares can be classified offline, before a network job is chosen."""
import socket

import pytest

from modelmanager import connectors
from modelmanager.shared_routes import clean_share, route_url, validate_rules


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Routing must not use DNS, live sites or provider connections.")
    monkeypatch.setattr(socket, "getaddrinfo", fail)
    monkeypatch.setattr(connectors, "collect", fail)
    monkeypatch.setattr(connectors, "_api_json", fail)


@pytest.mark.parametrize("prefix", ["U", "user", "model", "actress", "star", "pornstar", "bio"])
def test_requested_profile_urls(prefix):
    url = f"Domain.site/{prefix}/model_name/"
    cleaned = clean_share(url)
    assert cleaned == f"https://domain.site/{prefix}/model_name/"
    result = route_url(cleaned)
    assert result["action"] == "profile"
    assert result["hint"] == "model name"
    assert prefix.lower() in result["rule"]


@pytest.mark.parametrize("url,hint", [
    ("EXAMPLE.ORG/EN/UsERs/Jane_Doe", "Jane Doe"),
    ("https://example.org/models/001/Jane-Doe.HTML?lang=en#bio", "Jane Doe"),
    ("http://example.org/porn-stars/Jane+Doe/bio/", "Jane Doe"),
    ("https://example.org/actresses/Jane%20Doe/about", "Jane Doe"),
    ("example.org/%75/Jane%5fDoe", "Jane Doe"),
    ("example.org/en/performer/13-Jane-Doe", "Jane Doe"),
    ("example.org/performer/Jane-Doe/13", "Jane Doe"),
    ("example.org/author/jane-doe/", "jane doe"),
    ("example.org/EN/porn-actress/Jane.Doe/", "Jane.Doe"),
    ("example.org/actor/Jane-Doe.aspx", "Jane Doe"),
    ("example.org/actors/Jane-Doe/overview/", "Jane Doe"),
    ("example.org/actriz/Mar%C3%ADa_Luz", "María Luz"),
    ("example.org/fr/modèles/Josée", "Josée"),
    ("example.org/ru/пользователи/Анна", "Анна"),
    ("example.org/モデル/杏", "杏"),
    ("example.org/@Jane.Doe", "Jane.Doe"),
    ("example.org/artist/Anne_O%27Neil", "Anne O'Neil"),
    ("example.org/Jane_Doe/Profile.html", "Jane Doe"),
    ("example.org/profiles.php?NAME=Jane+Doe", "Jane Doe"),
    ("example.org/view?model_name=Jane%20Doe", "Jane Doe"),
    ("example.org/view?profileSlug=Jane%20Doe", "Jane Doe"),
    ("example.org/index.php?Username=JaneDoe", "JaneDoe"),
    ("example.org/viewprofile.aspx?profile_id=82722", ""),
    ("example.org/profile?id=123&name=Jane", "Jane"),
    ("example.org/users/0001/", ""),
    ("example.org/model-Jane_Doe.html", "Jane Doe"),
    ("example.org/Jane_Doe-bio.php", "Jane Doe"),
    ("https://www.freeones.com/jane-doe/bio/", "jane doe"),
    ("https://www.babespedia.com/babe/Jane_Doe", "Jane Doe"),
    ("https://www.tiktok.com/@Jane.Doe?lang=en", "Jane.Doe"),
    ("www.tiktok.com/Jane.Doe", "Jane.Doe"),
    ("https://m.facebook.com/profile.php?id=1234", ""),
    ("www.instagram.com/jane.doe/", "jane.doe"),
    ("onlyfans.com/jane_1", "jane 1"),
    ("jane-doe.tumblr.com/", "jane doe"),
    ("t.me/JaneDoe", "JaneDoe"),
])
def test_profile_variants(url, hint):
    assert route_url(url)["action"] == "profile"
    assert route_url(url)["hint"] == hint


@pytest.mark.parametrize("text,url", [
    ("\nView this model\nhttps://Example.org/U/Jane_Doe/#photos\n", "https://example.org/U/Jane_Doe/"),
    ("Jane.Doe on social media (https://example.org/@jane.doe).", "https://example.org/@jane.doe"),
    ("Example.org profile\nhttps://www.example.org/u/Jane", "https://www.example.org/u/Jane"),
    ("Profile <http://Example.org/user/Jane_(actor)>", "http://example.org/user/Jane_(actor)"),
    ("Share “example.org/profiles/Jane_Doe”", "https://example.org/profiles/Jane_Doe"),
    ("https://münchen.example/u/Amélie", "https://xn--mnchen-3ya.example/u/Am%C3%A9lie"),
    ("https://example.org/profile.php?id=8&lang=en#bio", "https://example.org/profile.php?id=8&lang=en"),
])
def test_extracts_one_public_link_and_drops_prose_and_fragments(text, url):
    assert clean_share(text) == clean_share(url) == url


@pytest.mark.parametrize("url", [
    None, 123, "", "   ", "No URL in this message", "/user/Jane", "//example.org/user/a",
    "https://example.org/u/Jane https://example.org/u/Anne",
    "example.com https://example.org/u/Anne", "https://example.org/u/Jane#access_token=value",
    "example.org/U/Anne\nexample.org/U/Jane", "https://a.org/a,https://b.org/b",
    "https://a.org/a,b.org/b", "https://a.org/u/A\nhttps://a.org/u/A",
    "javascript:alert(1)", "javascript:https://example.org/u/Jane", "file:///etc/passwd",
    "ftp://example.org/file", "http://localhost/U/Anne", "http://example.local/U/Anne",
    "https://example.internal", "https://example.localdomain", "http://127.1/test",
    "https://0x7f.0.0.1/a", "https://127.0.0.1", "https://169.254.169.254",
    "http://[::1]/user/foo", "https://10.0.0.1/a", "https://example.org:8080/profile",
    "https://admin:secret@example.org/profile", "https://admin@example.org/profile",
    "https://example.org/user/a%0D%0A", "https://example.org/user/%5cadmin",
    "https://example.org/%2e%2e/u/a", "https://example.org/u/%ZZ", "https://example.org/u/%FF",
    "https://example.org/user/x%00y", "https://example.org/u/\u202ey",
    "https://example.org/login", "https://api.example.org/u/abc",
    "https://example.org/bot1234:SECRET/profile", "https://example.org/token/SECRET",
    "https://example.org/u/" + "a" * 2048, "x" * 16384 + " https://example.org",
])
def test_invalid_or_ambiguous_input(url):
    with pytest.raises(ValueError):
        clean_share(url)


@pytest.mark.parametrize("query", [
    "access_token", "API-KEY", "token", "%61ccess%5FToken", "SessionId", "Password",
    "clientSecret", "x-Amz-Signature", "auth_key", "signature", "Authorization",
    "secret", "PHPSESSID", "refreshToken", "jwt", "code", "auth[Token]", "user_password",
])
def test_secret_values_are_neither_accepted_nor_echoed(query):
    with pytest.raises(ValueError) as exc:
        route_url("https://example.org/u/Jane?lang=en&" + query + "=SECRET_VALUE")
    assert "SECRET_VALUE" not in str(exc.value)


@pytest.mark.parametrize("url", [
    "example.org", "example.org/general/some-post", "example.org/model/", "example.org/users/list",
    "example.org/people/browse", "example.org/artist/example.jpg", "example.org/user/a%2Fb",
    "example.org/models/Jane/videos", "example.org/tag/?q=Jane", "example.org/en/profile",
    "instagram.com/p/123", "instagram.com/explore", "instagram.com.example.org/jane",
    "www.tiktok.com/@Jane/video/12345", "t.me/Jane/123", "onlyfans.com/settings",
])
def test_non_profile_pages_go_to_inbox(url):
    decision = route_url(url)
    assert decision["action"] == "inbox" and not decision["hint"]


def rule(path, domain="*", action="profile"):
    return {"path": path, "domain": domain, "action": action}


def test_rules_are_normalized_and_first_match_overrides_default():
    rules = [rule(" /User/{name}/ ", " EXAMPLE.ORG. ", " Bookmark "), rule("/**", action="media")]
    clean = validate_rules(rules)
    assert clean[0] == rule("/User/{name}", "example.org", "bookmark")
    assert validate_rules(clean) == clean and rules != clean
    original = "example.org/user/Jane_Doe?extra=1"
    custom = route_url(original, rules)
    assert custom["action"] == "bookmark" and custom["hint"] == "Jane Doe"
    assert custom["rule"].startswith("Rule 1 ")
    assert route_url(original, rules[::-1])["action"] == "media"
    assert route_url(original, [])["action"] == "profile"
    assert route_url("www.example.org/user/Jane_Doe", rules)["action"] == "media"


def test_custom_domain_and_segment_wildcards():
    rules = [rule("/*/cast-list/{name}/**", "*.example.org")]
    for tail in ("", "/", "/bio", "/page/1", "?p=2#extra"):
        result = route_url("a.b.example.org/de/Cast-List/Mia%20Lynn" + tail, rules)
        assert result["action"] == "profile" and result["hint"] == "Mia Lynn"
        assert result["rule"].startswith("Rule 1 ")
    for host in ("example.org", "xexample.org", "example.org.evil.org"):
        assert route_url(host + "/de/Cast-List/Mia", rules)["action"] == "inbox"
    for path in ("/cast-list/Mia", "/de/fr/cast-list/Mia", "/de/cast-list/"):
        assert route_url("a.example.org" + path, rules)["action"] == "inbox"


def test_exact_path_lengths_root_and_internationalized_host():
    rules = [rule("/", action="bookmark"), rule("/Tätige/{name}", "münchen.example")]
    assert route_url("example.org", rules)["action"] == "bookmark"
    assert route_url("münchen.example/T%C3%A4tige/Jane", rules)["hint"] == "Jane"
    assert route_url("münchen.example/T%C3%A4tige/Jane/doc", rules)["action"] == "inbox"
    assert route_url("example.org/profile/Jane", [rule("/**", action="inbox")])["action"] == "inbox"


@pytest.mark.parametrize("rules", [
    {}, 1, None, [None], [{}], [{"path": "/", "action": "media"}],
    [dict(rule("/"), url="https://elsewhere.org")], [rule("/")]*51,
    [rule("**")], [rule("/" + "a"*256)],
    [rule(None)], [rule("/", domain=1)], [rule("/", action="https://example.org")],
    [rule("/", domain="http://example.org")], [rule("/", domain="127.0.0.1")],
    [rule("/", domain="localhost")], [rule("/", domain="*example.org")], [rule("/", domain="*.")],
    [rule("/foo//bar")], [rule("/foo/**/bar")], [rule("/{name}/{name}")], [rule("/test/{other}")],
    [rule("/test/{name}.html")], [rule("/[abc]+")], [rule("/a?b")], [rule("/a/../b")],
])
def test_rejects_bad_configuration(rules):
    with pytest.raises(ValueError):
        validate_rules(rules)
