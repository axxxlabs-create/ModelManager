"""Source attribution only: exact catalog files and bounded saved-page metadata."""
import json

import pytest
from sqlalchemy import select

from modelmanager import photo_sources as source, safe_http
from modelmanager.models import Audit, Media, Model, Setting, User
from tests_v1.test_facebook_jobs import HEADERS, login, studio

API = "/api/v1/media/1/source-lookup"
ORIGINAL = "https://publisher.example.org/photo/one"
DIGEST = "a" * 64


@pytest.fixture
def catalog(studio):
    app, client = studio
    with app.extensions["mm_session"].begin() as db:
        for ident, owner, model, status, visibility, digest, kind in [
            (1, 1, 1, "active", "private", DIGEST, "image"),
            (2, 1, 1, "active", "private", DIGEST, "image"),
            (3, 2, 2, "active", "private", DIGEST, "image"),
            (4, 2, None, "active", "public", DIGEST, "image"),
            (5, 1, 1, "deleted", "private", DIGEST, "image"),
            (6, 1, 1, "active", "private", "b" * 64, "image"),
            (7, 1, 1, "active", "private", DIGEST, "video"),
        ]:
            db.add(Media(id=ident, owner_id=owner, model_id=model, title=f"Synthetic image {ident}",
                kind=kind, status=status, visibility=visibility, rights_confirmed=True,
                sha256=digest, dhash="abcdef1234567890", width=120, height=90, size_bytes=500,
                mime="image/png" if kind == "image" else "video/mp4", path=f"/not-read/{ident}.png",
                source_url=ORIGINAL if ident == 1 else f"https://publisher.example.org/photo/{ident}",
                source_platform="web"))
    return app, client


def refresh(client, **fields):
    return client.post(API + "/refresh", headers=HEADERS, json=fields)


def response(monkeypatch, content=b"<title>Studio image page</title>", mime="text/html", status=200,
             on_source=None, robots=None, headers=None):
    calls = []
    def fake(url, method, request_headers, body, max_bytes, timeout):
        calls.append((url, method, body, max_bytes))
        assert method == "GET" and body is None
        assert not {"cookie", "authorization"} & {key.lower() for key in request_headers}
        if url.endswith("/robots.txt"):
            return safe_http.Response(200, {"content-type": "text/plain"},
                robots or b"User-agent: *\nAllow: /", url)
        assert url == ORIGINAL
        if on_source:
            on_source()
        return safe_http.Response(status, {"content-type": mime, **(headers or {})}, content, url)
    monkeypatch.setattr(safe_http, "_one_request", fake)
    return calls


def test_exact_copies_respect_visibility_and_private_source_fields_without_network(catalog):
    app, client = catalog
    reply = client.get(API)
    assert reply.status_code == 200, reply.json
    data = reply.json
    assert [row["id"] for row in data["items"]] == [4, 2]
    assert data["items"][0]["source_url"] == ""
    assert data["items"][1]["source_url"].endswith("/2")
    assert data["query"]["source_url"] == ORIGINAL and not data["query"]["exact_copy"]
    assert data["source_info"] is None and data["can_refresh"]
    for row in data["items"]:
        assert row["source"] == "local_exact" and row["exact_copy"]
        assert row["thumbnail_url"] == f"/api/v1/media/{row['id']}/thumbnail"
        assert not {"model_name", "model_id", "name_hints", "face_score", "path", "sha256", "dhash"} & row.keys()
    assert [row["id"] for row in login(app, 4).get(API).json["items"]] == [4, 3, 2]


def test_access_is_management_only_and_mutations_require_csrf(catalog):
    app, client = catalog
    assert app.test_client().get(API).status_code == 401
    assert login(app, 2).get(API).status_code == 403
    assert login(app, 3).get(API).status_code == 403
    assert login(app, 2).post(API + "/refresh", headers=HEADERS, json={}).status_code == 403
    assert client.post(API + "/refresh", json={}).status_code == 403
    assert client.get("/api/v1/media/7/source-lookup").status_code == 400
    assert client.get("/api/v1/media/5/source-lookup").status_code == 404
    assert client.get("/api/v1/media/0/source-lookup").status_code == 400
    assert refresh(client, url="https://attacker.example/").status_code == 400


def test_model_manager_can_read_media_uploaded_by_someone_else(catalog):
    app, client = catalog
    with app.extensions["mm_session"].begin() as db:
        db.get(Media, 1).owner_id = 4
    assert client.get(API).status_code == 200


def test_missing_digest_does_not_fall_back_to_appearance_matching(catalog):
    app, client = catalog
    with app.extensions["mm_session"].begin() as db:
        db.get(Media, 1).sha256 = None
    data = client.get(API).json
    assert not data["items"] and "no indexed SHA-256" in data["notice"]
    assert data["can_refresh"]


def test_result_count_is_bounded(catalog):
    app, client = catalog
    with app.extensions["mm_session"].begin() as db:
        for number in range(100, 155):
            db.add(Media(id=number, owner_id=1, title="Copy", kind="image", sha256=DIGEST))
    data = client.get(API).json
    assert len(data["items"]) == 50 and data["truncated"]


def test_refresh_reads_saved_source_only_caches_page_fields_and_never_sends_image(catalog, monkeypatch):
    app, client = catalog
    html = b'''<html><head><title>Fallback</title><meta property="og:title" content="Autumn &amp; light">
    <meta property="og:description" content="Source page description">
    <meta property="og:site_name" content="Fictional Studio"><meta property="article:published_time" content="2026-12-13">
    <link rel="canonical" href="/canonical"><link rel="license" href="https://license.example.org/terms">
    <script type="application/ld+json">{"@type":"Person","name":"Do not extract identity"}</script>
    </head></html>'''
    calls = response(monkeypatch, html)
    result = refresh(client)
    assert result.status_code == 200, result.json
    info = result.json["source_info"]
    assert info["title"] == "Autumn & light" and info["publisher"] == "Fictional Studio"
    assert info["description"] == "Source page description" and info["publication_date"] == "2026-12-13"
    assert info["canonical_url"] == "https://publisher.example.org/canonical"
    assert info["license_url"] == "https://license.example.org/terms"
    assert info["kind"] == "page" and not info["direct_image"] and info["fetched_at"]
    assert "Published page metadata" in info["note"]
    assert "Do not extract identity" not in str(info)
    assert [row[0] for row in calls] == ["https://publisher.example.org/robots.txt", ORIGINAL]
    assert calls[-1][3] == source.MAX_PAGE
    calls.clear()
    assert client.get(API).json["source_info"] == info and not calls
    with app.extensions["mm_session"]() as db:
        assert db.get(Setting, "photo_source_1") is not None
        assert db.scalars(select(Audit).where(Audit.action == "media.source_lookup")).one().target_id == 1
        assert db.get(Media, 1).title == "Synthetic image 1"
        assert db.get(Model, 1).name == "Studio 1"


def test_cache_is_bound_to_exact_media_source_and_hash(catalog, monkeypatch):
    app, client = catalog
    response(monkeypatch)
    assert refresh(client).status_code == 200
    assert client.get("/api/v1/media/2/source-lookup").json["source_info"] is None
    with app.extensions["mm_session"].begin() as db:
        db.get(Media, 1).source_url = "https://publisher.example.org/new"
    assert client.get(API).json["source_info"] is None
    with app.extensions["mm_session"].begin() as db:
        db.get(Media, 1).source_url = ORIGINAL
        db.get(Media, 1).sha256 = "c" * 64
    assert client.get(API).json["source_info"] is None


@pytest.mark.parametrize("url", ["", "http://127.0.0.1/private", "file:///etc/passwd",
    "https://publisher.example.org/?access_token=secret", "https://api.example.org/profile",
    "https://duckduckgo.com/?q=photo", "https://user:password@publisher.example.org/page"])
def test_invalid_or_sensitive_saved_source_never_requested(catalog, url):
    app, client = catalog
    with app.extensions["mm_session"].begin() as db:
        db.get(Media, 1).source_url = url
    data = client.get(API).json
    assert not data["can_refresh"] and data["source_info"] is None
    assert refresh(client).status_code == 409
    assert "secret" not in str(data)


@pytest.mark.parametrize("status", [202, 401, 403, 429, 500])
def test_provider_errors_do_not_become_successful_metadata(catalog, monkeypatch, status):
    app, client = catalog
    response(monkeypatch, status=status)
    result = refresh(client)
    assert result.status_code == 400 and f"HTTP {status}" in result.json["error"]
    assert client.get(API).json["source_info"] is None


def test_robots_denial_prevents_source_request(catalog, monkeypatch):
    _, client = catalog
    calls = response(monkeypatch, robots=b"User-agent: *\nDisallow: /")
    result = refresh(client)
    assert result.status_code == 400 and "robots" in result.json["error"]
    assert len(calls) == 1 and calls[0][0].endswith("/robots.txt")


@pytest.mark.parametrize("html", [b"<title>Just a moment</title>", b'<div id="challenge-form"></div>',
                                  b'<input type="password">'])
def test_challenges_do_not_get_cached(catalog, monkeypatch, html):
    _, client = catalog
    response(monkeypatch, content=html)
    assert refresh(client).status_code == 400
    assert client.get(API).json["source_info"] is None


def test_direct_image_and_empty_html_are_explicit(catalog, monkeypatch):
    _, client = catalog
    response(monkeypatch, content=b"not decoded or persisted", mime="image/png")
    info = refresh(client).json["source_info"]
    assert info["direct_image"] and info["kind"] == "image" and info["title"] == ""
    assert "directly to an image" in info["note"]
    response(monkeypatch, content=b"<html><body>Nothing to parse</body></html>")
    info = refresh(client).json["source_info"]
    assert info["kind"] == "page" and not info["title"] and "did not publish" in info["note"]


def test_unsupported_document_type_is_not_parsed(catalog, monkeypatch):
    _, client = catalog
    response(monkeypatch, content=b'{"name":"do not extract"}', mime="application/json")
    assert refresh(client).status_code == 400


@pytest.mark.parametrize("change", ["source", "image", "owner", "deleted", "suspended", "session", "model_owner"])
def test_changed_permissions_or_media_after_network_prevent_cache_commit(catalog, monkeypatch, change):
    app, client = catalog
    if change == "model_owner":
        with app.extensions["mm_session"].begin() as db:
            db.get(Media, 1).owner_id = 4
    def mutate():
        with app.extensions["mm_session"].begin() as db:
            if change == "source": db.get(Media, 1).source_url = "https://publisher.example.org/changed"
            elif change == "image": db.get(Media, 1).sha256 = "b" * 64
            elif change == "owner": db.get(Media, 1).owner_id = 4
            elif change == "deleted": db.get(Media, 1).status = "deleted"
            elif change == "suspended": db.get(User, 1).status = "suspended"
            elif change == "session": db.get(User, 1).session_version += 1
            elif change == "model_owner": db.get(Model, 1).owner_id = 2
    response(monkeypatch, on_source=mutate)
    assert refresh(client).status_code in (403, 409)
    with app.extensions["mm_session"]() as db:
        assert db.get(Setting, "photo_source_1") is None


def test_untrusted_page_fields_are_bounded_and_links_validated(catalog, monkeypatch):
    _, client = catalog
    html = ('<title>' + '界' * 900 + '</title><meta name="description" content="' + '界' * 5000 + '">'
            '<link rel="canonical" href="javascript:alert(1)"><link rel="license" href="http://127.0.0.1/">').encode()
    response(monkeypatch, content=html)
    result = refresh(client)
    assert result.status_code == 200, result.json
    info = result.json["source_info"]
    assert len(info["title"]) == 300 and len(info["description"]) == 2000
    assert not info["canonical_url"] and not info["license_url"]
    assert client.get(API).json["source_info"] == info


def test_unicode_metadata_round_trips_with_bounded_cache(catalog, monkeypatch):
    app, client = catalog
    face = "\U0001f33b"
    long_url = "https://publisher.example.org/" + "x" * 1700
    html = (f'<title>{face * 300}</title><meta name="description" content="{face * 2000}">'
            f'<meta property="og:site_name" content="{face * 200}">'
            f'<meta property="article:published_time" content="{face * 120}">'
            f'<link rel="canonical" href="{long_url}"><link rel="license" href="{long_url}">').encode()
    response(monkeypatch, content=html)
    result = refresh(client)
    assert result.status_code == 200, result.json
    info = result.json["source_info"]
    assert info is not None and info["description"] == face * 2000
    assert client.get(API).json["source_info"] == info
    with app.extensions["mm_session"]() as db:
        assert 32768 < len(db.get(Setting, "photo_source_1").value) <= source.MAX_CACHE


@pytest.mark.parametrize("cache", ["bad json", "[]", '{"version":1,"info":[]}', "x" * 65537])
def test_malformed_cached_metadata_is_ignored(catalog, cache):
    app, client = catalog
    with app.extensions["mm_session"].begin() as db:
        db.add(Setting(key="photo_source_1", value=cache))
    assert client.get(API).json["source_info"] is None
