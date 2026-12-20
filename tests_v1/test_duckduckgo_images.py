"""DuckDuckGo public-search contracts using synthetic, credential-free responses."""
import json
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from modelmanager import duckduckgo_images as ddg, safe_http


def row(suffix="one"):
    return {"title": "A fictional portrait", "image": f"https://images.example.com/{suffix}.png",
            "url": "https://publisher.example.com/profile"}


@pytest.mark.parametrize("fragment", ["vqd='4-example-01';", 'vqd="4-example-01";',
                                       '"vqd":"4-example-01"', '/i.js?vqd=4-example-01&amp;o=json'])
def test_token_forms(fragment):
    assert ddg.extract_token(fragment) == "4-example-01"


@pytest.mark.parametrize("fragment", ["<html>No token</html>", "vqd='https://evil.example'", "vqd=''", "vqd='a b'"])
def test_missing_or_invalid_token_fails(fragment):
    with pytest.raises(safe_http.NetworkError, match="token"):
        ddg.extract_token(fragment)


def test_options_queries_and_unicode_are_deterministic():
    opts = ddg.options({"keywords": [" Portrait ", "portrait", "studio   photo", ""], "limit": 2, "safesearch": "off"})
    assert opts == {"keywords": ["Portrait", "studio photo"], "limit": 2, "safesearch": "off"}
    assert ddg.queries_for('Renée "North"', opts["keywords"]) == ['"Renée North" Portrait', '"Renée North" studio photo']
    assert ddg.queries_for("River North", []) == ['"River North"']
    assert parse_qs(urlsplit(ddg.search_page('"River North" photo', "off")).query)["kp"] == ["-2"]


@pytest.mark.parametrize("data", [None, {"keywords": "photos"}, {"keywords": ["x"] * 9},
    {"keywords": ["a" * 101]}, {"keywords": ["a\nb"]}, {"keywords": ["\ud800"]}, {"keywords": [None]},
    {"limit": True}, {"limit": "25"}, {"limit": 0}, {"limit": 101}, {"safesearch": "no"}])
def test_invalid_settings_rejected(data):
    with pytest.raises(ValueError):
        ddg.options(data)


def test_next_page_reinjects_token_and_preserves_filter():
    query = '"River North" portrait'
    raw = "i.js?" + urlencode({"q": query, "o": "json", "p": "1", "s": "100", "u": "bing", "l": "wt-wt"})
    url = ddg.next_page(raw, query, "4-test", "off")
    values = parse_qs(urlsplit(url).query)
    assert values["vqd"] == ["4-test"] and values["p"] == ["-1"] and values["q"] == [query]


@pytest.mark.parametrize("value", ["https://evil.example/i.js?s=100", "//127.0.0.1/i.js?s=100",
    "/other?s=100", "/i.js?s=x", "/i.js?s=100&s=200", "/i.js?s=100&vqd=changed",
    "/i.js?s=100&q=changed", "/i.js?s=100&callback=run", "http://duckduckgo.com/i.js?s=100"])
def test_untrusted_cursor_never_leaves_search(value):
    with pytest.raises(safe_http.NetworkError):
        ddg.next_page(value, "query", "4-test", "moderate")


def test_candidate_validation_skips_private_credentials_and_unsafe_provenance():
    payload = {"results": [row(), {**row(), "image": "http://127.0.0.1/image.png"},
        {**row(), "image": "file:///etc/passwd"}, {**row(), "url": "https://example.com/?token=secret"},
        {**row(), "title": "https://secret.example/?token=hidden"}, "bad", {}]}
    results = ddg.parse_results(payload, "query")
    assert len(results) == 2 and results[1]["title"] == "DuckDuckGo image"


def fake_search(monkeypatch, replies):
    calls = []
    def request(url, method, headers, body, max_bytes, timeout):
        assert method == "GET" and body is None and max_bytes == ddg.MAX_RESPONSE
        assert not any(k.lower() in {"authorization", "cookie"} for k in headers)
        assert headers["User-Agent"].startswith("ModelManager/")
        calls.append(url)
        status, payload, extra = replies[len(calls) - 1]
        content = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
        return safe_http.Response(status, {"content-type": "application/json", **extra}, content, url)
    monkeypatch.setattr(safe_http, "_one_request", request)
    monkeypatch.setattr(ddg.time, "sleep", lambda seconds: None)
    return calls


def test_paginated_query_deduplicates_and_caps_total(monkeypatch):
    query = '"River North" photo'
    calls = fake_search(monkeypatch, [(200, "vqd='4-test';", {}),
        (200, {"results": [row()], "next": "i.js?" + urlencode({"q": query, "s": 100})}, {}),
        (200, {"results": [row(), row("two"), row("three")]}, {})])
    client = ddg.Search()
    result = list(client.results([query], 2))
    assert len(result) == 2 and client.pages == 2 and len(calls) == 3
    assert parse_qs(urlsplit(calls[-1]).query)["vqd"] == ["4-test"]


def test_keyword_budget_searches_each_phrase(monkeypatch):
    calls = fake_search(monkeypatch, [(200, "vqd='4-test';", {}),
        (200, {"results": [row(), row("unused")]}, {}),
        (200, "vqd='4-test';", {}), (200, {"results": [row("second")]}, {})])
    result = list(ddg.Search().results(["portrait", "photo"], 2))
    assert [r["query"] for r in result] == ["portrait", "photo"] and len(calls) == 4


@pytest.mark.parametrize("status,payload", [(202, "challenge"), (403, "denied"), (429, "slow"),
    (200, '<form id="challenge-form">'), (200, "Unfortunately, bots use DuckDuckGo too")])
def test_challenges_stop_without_retry(monkeypatch, status, payload):
    calls = fake_search(monkeypatch, [(status, payload, {"retry-after": "1200"})])
    with pytest.raises(ddg.SearchBlocked) as error:
        list(ddg.Search().results(["query"]))
    assert len(calls) == 1 and error.value.retry_after == 1200


def test_repeated_cursor_stops(monkeypatch):
    query = "query"
    next_url = "i.js?q=query&s=100"
    fake_search(monkeypatch, [(200, "vqd='4-test';", {}),
        (200, {"results": [row()], "next": next_url}, {}),
        (200, {"results": [row()], "next": next_url}, {})])
    with pytest.raises(safe_http.NetworkError, match="repeated"):
        list(ddg.Search().results([query], 5))


@pytest.mark.parametrize("payload", ["<html>Challenge</html>", {"error": "changed"}, {"results": "changed"}])
def test_malformed_results_fail_actionably(monkeypatch, payload):
    fake_search(monkeypatch, [(200, "vqd='4-test';", {}), (200, payload, {})])
    with pytest.raises(safe_http.NetworkError, match="DuckDuckGo"):
        list(ddg.Search().results(["query"]))
