"""Scoped name suggestions. All page/provider fixtures are synthetic and offline."""
import json

import pytest

from modelmanager import connectors as sources
from modelmanager.jobs import run_once
from modelmanager.safe_http import Response
from tests_v1.test_jobs_workflows import change, workspace

SITE = "https://example.com"


def names(item):
    return [hint["name"] for hint in item["name_hints"]]


def pages(monkeypatch, fixtures):
    def fetch(url, **kwargs):
        if url == SITE + "/robots.txt":
            return Response(404, {}, b"", url)
        return Response(200, {"content-type": "text/html"}, fixtures[url].encode(), url)

    monkeypatch.setattr(sources, "fetch", fetch)
    monkeypatch.setattr(sources.RobotsPolicy, "wait", lambda *args: None)


def test_worker_isolates_pages_items_and_shared_references(workspace, monkeypatch):
    app, client = workspace
    first, second = SITE + "/one", SITE + "/two"
    pages(monkeypatch, {
        first: """
            <title>Feature Gallery</title>
            <meta name="author" content="Editorial Staff">
            <meta name="description" content="First page">
            <img src="/one.jpg" alt="Portrait one">
            <img src="/street.jpg" alt="Street scene">
            <script type="application/ld+json">
            {"@graph":[{"@type":"Person","name":"Alex Example","image":"/one.jpg"},
                       {"@type":"Person","name":"Sam Sample","image":{"contentUrl":"/two.jpg"}}]}
            </script><a href="/two">Next</a>""",
        second: """
            <meta name="description" content="Second page">
            <img src="/three.jpg" alt="Model: Renée Example">
            <img src="/one.jpg" alt="Model: Other Name">""",
    })
    payload = {"urls": [first], "max_pages": 2, "mode": "crawl", "rights_confirmed": True}
    for _ in range(2):
        assert change(client, "POST", "/imports", payload).status_code == 202
        assert run_once(app)
        job = client.get("/api/v1/jobs").json["items"][0]
        assert job["status"] == "succeeded", job
    assert job["result"]["skipped"] == 4
    items = client.get("/api/v1/media").json["items"]
    assert len(items) == 4
    assert {item["title"]: names(item) for item in items} == {
        "Portrait one": ["Alex Example"],
        "Feature Gallery": ["Sam Sample"],
        "Street scene": [],
        "Model: Renée Example": ["Renée Example"],
    }
    for item in items:
        assert item["model_id"] is None and item["visibility"] == "private"
        assert item["description"] == ("Second page" if item["source_url"] == second else "First page")
        for hint in item["name_hints"]:
            assert hint["scope"] == "item" and hint["status"] == "unverified"
            assert hint["source_url"] == item["source_url"]
            assert hint["source_url"] == (second if hint["name"] == "Renée Example" else first)


def test_target_profile_gets_pending_sourced_names_without_bylines(workspace, monkeypatch):
    app, client = workspace
    profile = change(client, "POST", "/models", {"name": "Studio Example"}).json
    link = SITE + "/profile"
    pages(monkeypatch, {link: """
        <title>Studio Portraits</title><meta name="author" content="Reporter Example">
        <script type="application/ld+json">{"@type":"Person","name":"Avery Sample",
            "image":"/portrait.jpg","height":{"value":168,"unitText":"cm"}}</script>"""})
    payload = {"urls": [link], "model_id": profile["id"], "rights_confirmed": True}
    assert change(client, "POST", "/imports", payload).status_code == 202
    assert run_once(app)
    endpoint = f"/api/v1/models/{profile['id']}"
    evidence = client.get(endpoint + "/evidence").json["items"]
    assert {(e["field"], e["value"]) for e in evidence} == {("name", "Avery Sample"), ("height_cm", "168")}
    assert all(e["source_url"] == link and e["status"] == "pending" for e in evidence)
    assert "Avery Sample" in next(e["note"] for e in evidence if e["field"] == "height_cm")
    assert client.get(endpoint).json["name"] == "Studio Example"


def test_profile_metadata_and_explicit_labels_have_limited_scope():
    html = """
    <meta property="profile:first_name" content="Jordan">
    <meta property="profile:last_name" content="Example">
    <meta property="og:image" content="/portrait.jpg">
    <img src="/other.jpg" alt="Someone Else">
    <img src="/next.jpg" data-model-name="Tyler Sample" alt="Model: tyler sample">
    <video title="Model name = Casey Test"><source src="/clip.mp4"></video>"""
    result = sources._extract_page(html, SITE + "/model")
    assert [names(item) for item in result["media"]] == [
        ["Jordan Example"], [], ["Tyler Sample"], ["Casey Test"]]
    assert [item["name_hints"][0]["method"] for item in result["media"] if item["name_hints"]] == [
        "profile_metadata", "media.model_label", "media.model_label"]


def test_named_profile_without_image_uses_its_own_url():
    url = SITE + "/bio"
    html = """<script type="application/ld+json">{"@type":"ProfilePage",
        "mainEntity":{"@type":"Person","name":"Taylor Sample"}}</script>
        <a href="/contact">Contact</a>"""
    item, = sources._extract_page(html, url)["media"]
    assert item["kind"] == "link" and item["url"] == url
    assert names(item) == ["Taylor Sample"]


def test_publisher_portrait_does_not_gain_subject_hints():
    html = """
        <meta property="profile:first_name" content="Example">
        <script type="application/ld+json">{"@type":"Article","publisher":{
        "@type":"Person","name":"Reporter Sample","image":"/avatar.jpg","height":176}}</script>"""
    result = sources._extract_page(html, SITE + "/bio")
    assert "Reporter Sample" in names(result)
    assert not names(result["media"][0]) and not result["evidence_hints"]


@pytest.mark.parametrize("markup", [
    '<meta name="author" content="Pat Sample"><title>Casey Example</title>',
    '<script type="application/ld+json">{"@type":"Article","author":{"@type":"Person","name":"Reporter Example"}}</script>',
    '<script type="application/ld+json">[{"@type":"Person","name":"A Sample"},{"@type":"Person","name":"B Sample"}]</script>',
])
def test_weak_ambiguous_and_byline_hints_stay_in_summary(markup):
    result = sources._extract_page(markup + '<img src="/one.jpg">', SITE + "/article")
    assert result["name_hints"]
    assert not names(result["media"][0])


def test_conflicts_deduplicate_and_bound_hint_size():
    url = SITE + "/" + "z" * 2028
    html = "".join(f'<img src="/a.jpg" data-model-name="{i}{"𐐀"*119}">' for i in range(10))
    result = sources._extract_page(html, url)
    item, = result["media"]
    assert len(names(item)) == 6 and len(set(names(item))) == 6
    assert len(json.dumps(item["name_hints"]).encode()) < 65536
    secret = sources._extract_page(html, SITE + "/?api_key=confidential")
    assert not secret["name_hints"] and not names(secret["media"][0])


def test_telegram_captions_do_not_mix_even_with_identical_fallback_urls(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    token = "123456:" + "x" * 30
    monkeypatch.setenv("MM_TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("MM_TELEGRAM_CHAT_IDS", "-10")
    captions = ["Portrait\nModel: Taylor Sample", "Model: Alex Example", "Just a caption"]
    updates = [{"message": {"chat": {"id": -10}, "message_id": i, "caption": caption,
                            "photo": [{"file_id": f"abc_{i}"}]}} for i, caption in enumerate(captions)]
    monkeypatch.setattr(sources, "_api_json", lambda *a, **k: {"ok": True, "result": updates})
    result = sources.collect("telegram", "-10", 3)
    assert [names(item) for item in result["media"]] == [["Taylor Sample"], ["Alex Example"], []]
    assert all(item["source_url"] == "https://t.me/" for item in result["media"])
    assert token not in json.dumps(result)


def test_instagram_children_and_thumbnails_follow_only_their_parent(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    monkeypatch.setenv("MM_INSTAGRAM_ACCESS_TOKEN", "synthetic")
    monkeypatch.setenv("MM_INSTAGRAM_USER_ID", "123")
    monkeypatch.setenv("MM_META_GRAPH_VERSION", "v27.0")
    responses = iter([
        {"data": [{"id": "100", "media_type": "CAROUSEL_ALBUM", "username": "studio_one",
                   "permalink": "https://www.instagram.com/p/one/", "thumbnail_url": SITE + "/one.jpg"},
                  {"id": "101", "media_type": "IMAGE", "username": "studio_two",
                   "permalink": "https://www.instagram.com/p/two/", "media_url": SITE + "/two.jpg"}]},
        {"data": [{"media_type": "IMAGE", "media_url": SITE + "/child.jpg"}]},
    ])
    monkeypatch.setattr(sources, "_api_json", lambda *a, **k: next(responses))
    items = sources.collect("instagram", "me", 2)["media"]
    assert [names(item) for item in items] == [["studio_one"]] * 3 + [["studio_two"]]
    assert all(item["name_hints"][0]["source_url"] == item["source_url"] for item in items)


def test_direct_connector_keeps_page_name_out_of_model_evidence(workspace, monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")
    app, client = workspace
    monkeypatch.setenv("MM_FACEBOOK_PAGE_TOKEN", "synthetic")
    monkeypatch.setenv("MM_FACEBOOK_PAGE_ID", "123")
    monkeypatch.setenv("MM_META_GRAPH_VERSION", "v27.0")
    page = "https://www.facebook.com/123"
    responses = iter([
        {"name": "Publisher Example", "link": page},
        {"data": [{"name": "Model: Finley Example", "link": page + "/post1"},
                  {"name": "Another portrait", "link": page + "/post2"}]},
    ])
    monkeypatch.setattr(sources, "_api_json", lambda *a, **k: next(responses))
    model_id = change(client, "POST", "/models", {"name": "Studio Example"}).json["id"]
    result = change(client, "POST", "/integrations/facebook/collect", {
        "model_id": model_id, "rights_confirmed": True, "account": "me"})
    assert result.status_code == 202
    assert run_once(app)
    items = client.get("/api/v1/media").json["items"]
    by_source = {item["source_url"]: item for item in items}
    assert names(by_source[page + "/post1"]) == ["Finley Example", "Publisher Example"]
    assert names(by_source[page + "/post2"]) == ["Publisher Example"]
    entry, = client.get(f"/api/v1/models/{model_id}/evidence").json["items"]
    assert entry["status"] == "pending" and entry["value"] == "Finley Example"
    assert entry["source_url"] == page + "/post1"
    assert str(by_source[page + "/post1"]["id"]) in entry["note"]


def test_legacy_summaries_remain_unscoped_and_filter_publisher(workspace, monkeypatch):
    app, client = workspace
    source = SITE + "/page"
    old_result = {
        "platform": "web",
        "evidence_hints": [{"field": "name", "value": "Editor Sample", "source_url": source}],
        "name_hints": [
            {"name": "Pat Sample", "source_url": source, "method": "schema.org/Person.name"},
            {"name": "Editor Sample", "source_url": source, "method": "author_metadata"},
        ],
        "media": [{"url": SITE + "/001.jpg", "kind": "image", "source_url": source}],
    }
    monkeypatch.setattr(sources, "discover_url", lambda *a, **k: old_result)
    model_id = change(client, "POST", "/models", {"name": "Studio Example"}).json["id"]
    result = change(client, "POST", "/imports", {"model_id": model_id, "urls": [source], "rights_confirmed": True})
    assert result.status_code == 202
    assert run_once(app)
    item, = client.get("/api/v1/media").json["items"]
    assert not item["name_hints"]
    entry, = client.get(f"/api/v1/models/{model_id}/evidence").json["items"]
    assert entry["value"] == "Pat Sample"
    assert entry["note"].startswith("Unverified import suggestion; method=")
