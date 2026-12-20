"""Network boundaries and adapter contracts; no live credentials or websites."""
import json
import socket
from unittest.mock import Mock

import pytest

from modelmanager import connectors as c
from modelmanager import safe_http as n


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com/file", "http://localhost/", "http://127.0.0.1/",
    "http://169.254.169.254/latest/meta-data/", "http://10.1.2.3/", "http://192.168.1.1/",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://[fe80::1]/", "http://[fe80::1%25eth0]/",
    "http://user:password@example.com/", "http://example.com:8000/", "http://example.com\\@127.0.0.1/",
    "https://host.internal/", "http://2130706433/", "http://0x7f000001/", "https://example.com/\nHost:localhost",
    "https://example.com./path\x00", "https://[::ffff:192.168.0.1]/", "http://224.0.0.1/",
])
def test_rejects_unsafe_urls(url):
    with pytest.raises(ValueError):
        n.validate_public_url(url)


def test_normalizes_safe_url_without_resolving(monkeypatch):
    dns = Mock(side_effect=AssertionError("syntax validation should not perform network I/O"))
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    assert n.validate_public_url("https://Example.com./photos/café?q=hello#section") == "https://example.com/photos/caf%C3%A9?q=hello"
    assert n.validate_public_url("https://[2606:4700:4700::1111]/") == "https://[2606:4700:4700::1111]/"
    dns.assert_not_called()


def test_dns_rejects_mixed_public_and_private_results(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
    ])
    with pytest.raises(n.NetworkError, match="private"):
        n.resolve_public("example.com", 443)


def test_dns_deduplicates_only_public_addresses(monkeypatch):
    record = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [record, record])
    assert n.resolve_public("example.com", 443) == [(socket.AF_INET, "93.184.216.34")]


def test_connect_pins_numeric_ip_and_preserves_tls_hostname(monkeypatch):
    raw_socket = Mock()
    monkeypatch.setattr(socket, "socket", Mock(return_value=raw_socket))
    dns = Mock(side_effect=AssertionError("No DNS permitted after validation"))
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    context = Mock()
    wrapped = Mock()
    context.wrap_socket.return_value = wrapped
    monkeypatch.setattr(n.ssl, "create_default_context", lambda: context)
    result = n._connect("example.com", 443, [(socket.AF_INET, "93.184.216.34")], 5, True)
    raw_socket.connect.assert_called_once_with(("93.184.216.34", 443))
    context.wrap_socket.assert_called_once_with(raw_socket, server_hostname="example.com")
    assert result is wrapped
    dns.assert_not_called()


def test_redirect_to_private_address_is_rejected_before_second_request(monkeypatch):
    request = Mock(return_value=n.Response(302, {"location": "http://127.0.0.1/"}, b"", "https://example.com/"))
    monkeypatch.setattr(n, "_one_request", request)
    with pytest.raises(n.NetworkError, match="Private"):
        n.fetch("https://example.com/")
    assert request.call_count == 1


def test_redirect_policy_blocks_cross_origin_and_auth_is_not_forwarded(monkeypatch):
    seen = []
    def request(url, method, headers, body, *args):
        seen.append((url, method, headers, body))
        if len(seen) == 1:
            return n.Response(302, {"location": "/next"}, b"", url)
        return n.Response(200, {}, b"OK", url)
    monkeypatch.setattr(n, "_one_request", request)
    response = n.fetch("https://example.com/", method="POST", headers={"Authorization": "Bearer SECRET"}, body=b"{}", allowed_hosts={"example.com"})
    assert response.body == b"OK"
    assert "Authorization" not in seen[1][2]
    assert seen[1][1] == "GET" and seen[1][3] is None
    with pytest.raises(n.NetworkError, match="allowlist"):
        n.fetch("https://example.com/", headers={"Authorization": "Bearer SECRET"})
    with pytest.raises(n.NetworkError, match="outside"):
        n.fetch("https://example.org/", allowed_hosts={"example.com"})


@pytest.mark.parametrize("header", ["Host", "Cookie", "Proxy-Authorization", "Transfer-Encoding", "Content-Length"])
def test_sensitive_request_headers_rejected(header):
    with pytest.raises(n.NetworkError, match="Unsafe"):
        n.fetch("https://example.com/", headers={header: "untrusted"})


def test_response_size_limit_before_body_read(monkeypatch):
    conn = Mock()
    response = Mock()
    response.status = 200
    response.getheaders.return_value = [("Content-Length", "9999")]
    conn.getresponse.return_value = response
    monkeypatch.setattr(n, "resolve_public", lambda *args: [(socket.AF_INET, "93.184.216.34")])
    monkeypatch.setattr(n, "_connect", lambda *args: Mock())
    monkeypatch.setattr(n.http.client, "HTTPConnection", lambda *args, **kwargs: conn)
    with pytest.raises(n.NetworkError, match="size limit"):
        n._one_request("https://example.com/", "GET", {}, None, 20, 2)
    response.read1.assert_not_called()
    conn.close.assert_called_once()


def test_unannounced_oversize_response_stops_read(monkeypatch):
    conn = Mock()
    response = Mock()
    response.status = 200
    response.getheaders.return_value = []
    response.read1.side_effect = [b"0123456789", b"01234567890", b"should-not-read"]
    conn.getresponse.return_value = response
    monkeypatch.setattr(n, "resolve_public", lambda *args: [(socket.AF_INET, "93.184.216.34")])
    monkeypatch.setattr(n, "_connect", lambda *args: Mock())
    monkeypatch.setattr(n.http.client, "HTTPConnection", lambda *args, **kwargs: conn)
    with pytest.raises(n.NetworkError, match="size limit"):
        n._one_request("https://example.com/", "GET", {}, None, 20, 2)
    assert response.read1.call_count == 2


def test_registry_covers_requested_sources_without_exposing_tokens(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", "TEST_SECRET_TOKEN")
    entries = c.registry()
    identifiers = {item["id"] for item in entries}
    assert len(identifiers) == 24
    assert {"telegram", "tiktok", "facebook", "instagram", "bigo", "scoopz", "tinder", "pof", "onlyfans", "freeones", "babes", "sexcom", "babepedia", "babology", "pinterest", "tumblr", "pornhub", "eporner", "xhamster", "google_images", "duckduckgo_images", "yandex_images", "reddit", "web"} == identifiers
    assert "TEST_SECRET_TOKEN" not in json.dumps(entries)
    assert next(item for item in entries if item["id"] == "tiktok")["configured"]
    assert next(item for item in entries if item["id"] == "tinder")["mode"] == "manual"


def test_restricted_platform_import_saves_link_without_http(monkeypatch):
    fetch = Mock(side_effect=AssertionError("no site scrape"))
    monkeypatch.setattr(c, "fetch", fetch)
    data = c.discover_url("https://onlyfans.com/example", mode="crawl")
    assert data["media"][0]["kind"] == "link"
    assert data["platform"] == "onlyfans"
    assert not data["name_hints"]
    fetch.assert_not_called()


def test_names_are_sourced_unverified_hints():
    html = '''<html><head><title>Alex Sample | Portfolio</title>
    <script type="application/ld+json">{"@type":"Person","name":"Alex Sample","image":"/portrait.jpg"}</script>
    <meta property="og:image" content="/portrait.jpg"></head>
    <body><img src="http://127.0.0.1/private.jpg"><img src="/portrait.jpg" alt="Portrait"></body></html>'''
    data = c._extract_page(html, "https://example.com/profile")
    assert len(data["media"]) == 1
    assert data["media"][0]["url"] == "https://example.com/portrait.jpg"
    assert data["name_hints"][0]["name"] == "Alex Sample"
    assert all(hint["status"] == "unverified" for hint in data["name_hints"])
    assert all(hint["source_url"] == "https://example.com/profile" for hint in data["name_hints"])
    assert "model_id" not in data


def test_robots_denial_prevents_page_request(monkeypatch):
    fetch = Mock(return_value=n.Response(200, {"content-type": "text/plain"}, b"User-agent: *\nDisallow: /\n", "https://example.com/robots.txt"))
    monkeypatch.setattr(c, "fetch", fetch)
    with pytest.raises(n.NetworkError, match="robots"):
        c.discover_url("https://example.com/private")
    assert fetch.call_count == 1
    assert fetch.call_args[0][0] == "https://example.com/robots.txt"


def test_crawl_remains_same_origin_and_obeys_bound(monkeypatch):
    requested = []
    monkeypatch.setattr(c.time, "sleep", lambda *args: None)
    def fetch(url, **kwargs):
        requested.append(url)
        if url.endswith("robots.txt"):
            return n.Response(404, {}, b"", url)
        return n.Response(200, {"content-type": "text/html"}, b'<title>A Portfolio</title><a href="/next">Next</a><a href="https://other.example.com/">Out</a><img src="/image.jpg">', url)
    monkeypatch.setattr(c, "fetch", fetch)
    data = c.discover_url("https://example.com/", mode="crawl", max_pages=2)
    assert data["pages_visited"] == 2
    assert requested == ["https://example.com/robots.txt", "https://example.com/", "https://example.com/next"]


def test_missing_credentials_and_manual_sources_are_explicit(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.delenv("MM_PINTEREST_ACCESS_TOKEN", raising=False)
    with pytest.raises(ValueError, match="MM_PINTEREST_ACCESS_TOKEN"):
        c.collect("pinterest", "me")
    with pytest.raises(ValueError, match="not automated"):
        c.collect("tinder", "example")
    with pytest.raises(ValueError, match="Unknown"):
        c.collect("made_up", "example")


def test_tiktok_collects_source_links_and_covers_not_fake_video_files(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.setenv("MM_TIKTOK_ACCESS_TOKEN", "test-token")
    responses = iter([
        {"data": {"user": {"display_name": "Example Creator"}}},
        {"data": {"videos": [{"id": "123", "title": "Example", "share_url": "https://www.tiktok.com/@example/video/123", "cover_image_url": "https://example.com/cover.jpg"}], "has_more": False}},
    ])
    monkeypatch.setattr(c, "_api_json", lambda *args, **kwargs: next(responses))
    result = c.collect("tiktok", "me", 1)
    assert {item["kind"] for item in result["media"]} == {"link", "image"}
    assert len(result["name_hints"]) == 1
    with pytest.raises(ValueError, match="configured authorized"):
        c.collect("tiktok", "someone_else")


def test_provider_error_does_not_leak_body_or_token(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    secret = "highly-secret-token"
    monkeypatch.setattr(c, "fetch", lambda *args, **kwargs: n.Response(401, {}, secret.encode(), args[0]))
    with pytest.raises(n.NetworkError) as exc:
        c._api_json("https://api.example.com/?token=" + secret, "api.example.com", token=secret)
    assert secret not in str(exc.value)


def test_instagram_missing_media_url_falls_back_to_source_link(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.setenv("MM_INSTAGRAM_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("MM_INSTAGRAM_USER_ID", "123456")
    monkeypatch.setenv("MM_META_GRAPH_VERSION", "v27.0")
    monkeypatch.setattr(c, "_api_json", lambda *args, **kwargs: {"data": [{"id": "111", "media_type": "VIDEO", "permalink": "https://www.instagram.com/p/example/"}]})
    result = c.collect("instagram", "me", 2)
    assert result["media"][0]["kind"] == "link"


def test_telegram_filters_chat_scope_and_never_returns_bot_token(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    token = "123456:" + "a" * 30
    monkeypatch.setenv("MM_TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("MM_TELEGRAM_CHAT_IDS", "-12345")
    updates = [{"message": {"chat": {"id": ident}, "message_id": 5, "photo": [{"file_id": "SAFE_FILE_ID", "file_size": 100}]}} for ident in [-12345, 99999]]
    monkeypatch.setattr(c, "_api_json", lambda *args, **kwargs: {"ok": True, "result": updates})
    result = c.collect("telegram", "-12345", 10)
    assert len(result["media"]) == 1
    assert result["media"][0]["url"].startswith("telegram://-12345/SAFE_FILE_ID?sig=")
    assert token not in json.dumps(result)
    assert "99999" not in json.dumps(result)
    with pytest.raises(ValueError, match="not explicitly allowed"):
        c.collect("telegram", "99999")


def test_telegram_download_requires_signed_reference(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    token = "123456:" + "a" * 30
    monkeypatch.setenv("MM_TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("MM_TELEGRAM_CHAT_IDS", "-12345")
    request = Mock(side_effect=AssertionError("invalid reference must not reach API"))
    monkeypatch.setattr(c, "_api_json", request)
    with pytest.raises(n.NetworkError, match="signature"):
        c.download_media("telegram://-12345/FILE_ID?sig=bad")
    with pytest.raises(n.NetworkError, match="no longer allowed"):
        c.download_media("telegram://99999/FILE_ID?sig=bad")
    request.assert_not_called()


def test_search_links_are_url_encoded():
    result = c.collect("duckduckgo", "portrait & landscape")
    assert "q=portrait+%26+landscape" in result["links"][0]
    assert result["media"][0]["kind"] == "link"


def test_head_checks_headers_without_rejecting_unread_media_body(monkeypatch):
    conn = Mock()
    response = Mock()
    response.status = 200
    response.getheaders.return_value = [("Content-Length", "5000000"), ("Content-Type", "image/jpeg")]
    conn.getresponse.return_value = response
    monkeypatch.setattr(n, "resolve_public", lambda *args: [(socket.AF_INET, "93.184.216.34")])
    monkeypatch.setattr(n, "_connect", lambda *args: Mock())
    monkeypatch.setattr(n.http.client, "HTTPConnection", lambda *args, **kwargs: conn)
    result = n._one_request("https://example.com/image.jpg", "HEAD", {}, None, 1024, 2)
    assert result.status == 200 and result.body == b""
    response.read1.assert_not_called()
