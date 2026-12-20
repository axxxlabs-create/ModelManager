"""Profile editor requests and private source review. No live third-party calls."""
import pytest

from modelmanager import safe_http
from modelmanager.profile_lookup import preview, profile_url
from modelmanager.safe_http import Response
from tests_v1.test_api_security import Actor, admin, app, register, succeeded
from tests_v1.test_profile_fields import FREEONES, BABEPEDIA

PATH = "/models/profile-lookup"
FO = "https://www.freeones.com/studio-example/bio/"
BP = "https://www.babepedia.com/babe/Studio_Example"
OF = "https://onlyfans.com/studioexample"
DATA = {"provider": "freeones", "name": "Studio Example"}


def entry(result, field):
    return dict(provider=result["provider"], url=result["url"], method=result["method"],
                field=field, value=result["fields"][field], signature=result["signatures"][field])


@pytest.mark.parametrize("provider,name,target,expected", [
    ("freeones", "  Studio  Example ", "", FO), ("freeones", "Ignored", FO[:-1], FO),
    ("freeones", "Ignored", "https://freeones.com/studio-example", FO),
    ("babepedia", "studio example", "", BP), ("babepedia", "Ignored", BP, BP),
    ("babepedia", "Renée Test", "", "https://www.babepedia.com/babe/Ren%C3%A9e_Test"),
    ("onlyfans", "Studio Example", "", OF), ("onlyfans", "@StudioExample", "", OF),
    ("onlyfans", "Different", "@studio.example", "https://onlyfans.com/studio.example"),
    ("onlyfans", "Different", "https://www.onlyfans.com/studioexample/", OF),
])
def test_profile_address(provider, name, target, expected):
    assert profile_url(provider, name, target) == expected


@pytest.mark.parametrize("provider,target", [
    ("unknown", ""), ("freeones", "http://www.freeones.com/studio-example"),
    ("onlyfans", "https://onlyfans.com.evil.org/creator"), ("freeones", "https://127.0.0.1/profile"),
    ("freeones", FO+"?access_token=secret"), ("onlyfans", OF+"/posts"),
    ("onlyfans", "https://user@onlyfans.com/creator"), ("onlyfans", "https://onlyfans.com:443/name"),
    ("babepedia", BP+"%2fother"), ("babepedia", BP+"%252fother"), ("babepedia", BP+"/../../"),
    ("onlyfans", "login"), ("freeones", "something#fragment"), ("freeones", BP),
])
def test_cannot_set_arbitrary_network_destination(provider, target):
    with pytest.raises(ValueError):
        profile_url(provider, "Studio Example", target)


def test_role_csrf_size_validation_and_no_side_effects(app, admin, monkeypatch):
    monkeypatch.setattr(safe_http, "fetch", lambda *a, **kw: pytest.fail("network reached"))
    assert Actor(app).change("POST", PATH, DATA).status_code == 401
    assert admin.change("POST", PATH, DATA, csrf=False).status_code == 403
    assert admin.change("POST", PATH, DATA, headers={"Origin": "https://elsewhere.org"}).status_code == 403
    member = register(app, admin, "normaluser", "user")
    assert member.change("POST", PATH, DATA).status_code == 403
    editor = register(app, admin, "modeleditor")
    for invalid in ({"name": " "}, {"name": "\ud800"}, {"provider": ["onlyfans"]},
                    {"provider": "foo"}, {"name": "x"*121}, {"target": 3},
                    {"profile_text": "abc"}, {"target": FO, "profile_text": "x"*50001}):
        assert editor.change("POST", PATH, {**DATA, **invalid}).status_code == 400
    result = succeeded(editor.change("POST", PATH, dict(DATA, profile_text=FREEONES, target=FO)))
    assert result["name_matches"] and result["fields"]["weight_kg"] == "56.7"
    assert result["fields"]["aliases"] == "Studio Demo, Studio Sample"
    assert result["fields"]["birth_date"] == "04/18/1993"
    assert admin.get("/models").json["total"] == 0
    assert admin.get("/review/inbox?section=evidence").json["total"] == 0


def test_save_multiple_sources_preserve_conflicts_signatures_and_rollback(app, admin):
    first = succeeded(admin.change("POST", PATH, dict(DATA, target=FO, profile_text=FREEONES)))
    second = succeeded(admin.change("POST", PATH, dict(DATA, target=BP, provider="babepedia", profile_text=BABEPEDIA)))
    assert second["fields"]["birthplace"] == "Philadelphia, Pennsylvania, United States"
    assert second["fields"]["aliases"] == "Example Studio - Studio One"
    selection = [entry(first, "weight_kg"), entry(second, "weight_kg"), entry(first, "birth_date")]
    payload = dict(name=DATA["name"], weight_kg=55, profile_sources=selection)
    for bad in ({"value": "65"}, {"url": BP}, {"field": "adult_confirmed"}, {"method": "public"},
                {"signature": "0"*64}):
        attempt = dict(payload, profile_sources=[selection[1], dict(selection[0], **bad)])
        assert admin.change("POST", "/models", attempt).status_code == 400
    assert admin.change("POST", "/models", dict(payload, name="Different")).status_code == 400
    editor = register(app, admin, "anothereditor")
    assert editor.change("POST", "/models", payload).status_code == 400
    assert admin.get("/models").json["total"] == 0
    obj = succeeded(admin.change("POST", "/models", payload), 201)
    path = "/models/" + str(obj["id"])
    assert obj["weight_kg"] == 55 and obj["visibility"] == "private"
    assert not obj["adult_confirmed"] and obj["consent_status"] == "unconfirmed"
    assert editor.get(path + "/evidence").status_code in (403, 404)
    saved = succeeded(admin.get(path+"/evidence"))["items"]
    assert len(saved) == 3 and all(i["status"] == "pending" for i in saved)
    assert {(i["value"], i["source_url"]) for i in saved} == {("56.7", FO), ("55", BP), ("04/18/1993", FO)}
    assert all("Pasted profile text" in i["note"] for i in saved)
    succeeded(admin.change("PATCH", "/evidence/" + str(saved[0]["id"]), {"status": "rejected"}))
    succeeded(admin.change("PATCH", path, dict(payload, profile_sources=selection*2)))
    after = admin.get(path+"/evidence").json["items"]
    assert len(after) == 3 and after[0]["status"] == "rejected"
    assert admin.change("PATCH", path, {"weight_kg": 100, "profile_sources": [None]}).status_code == 400
    assert admin.get(path).json["weight_kg"] == 55


@pytest.mark.parametrize("status,content", [
    (403, b""), (503, b""), (200, b"User-agent: *\nDisallow: /studio-example/\n"),
    (200, b"<html>Please verify access</html>"), (302, b"")])
def test_check_robots_before_fetch(monkeypatch, status, content):
    calls = []
    def respond(url, *_):
        calls.append(url)
        return Response(status, {"location": "https://example.org/"}, content, url)
    monkeypatch.setattr(safe_http, "_one_request", respond)
    result = preview(**DATA)
    assert result["message"] and not result["fields"]
    assert calls == ["https://www.freeones.com/robots.txt"]


@pytest.mark.parametrize("destination", ["https://example.org/", OF, "http://www.freeones.com/studio-example/bio/",
                                         "https://www.freeones.com/other/bio/", FO+"?secret=test", "https://127.0.0.1/"])
def test_redirects_stay_on_public_profile(monkeypatch, destination):
    calls = []
    def respond(url, *_):
        calls.append(url)
        if url.endswith("robots.txt"):
            return Response(404, {}, b"", url)
        return Response(302, {"location": destination}, b"", url)
    monkeypatch.setattr(safe_http, "_one_request", respond)
    result = preview(**DATA)
    assert result["message"] and not result["fields"]
    assert calls == ["https://www.freeones.com/robots.txt", FO]


def test_public_fetch_name_mismatch_and_rate_limit(app, admin, monkeypatch):
    calls = []
    def respond(url, method, headers, body, max_bytes, timeout):
        assert method == "GET" and not body and not {"Cookie", "Authorization"} & set(headers)
        calls.append(url)
        if url.endswith("robots.txt"):
            return Response(200, {}, b"User-agent: *\nAllow: /", url)
        assert max_bytes <= 2*1024*1024 and timeout <= 8
        if url == FO:
            return Response(301, {"location": FO[:-1]}, b"", url)
        assert url == FO[:-1]
        return Response(200, {"content-type": "text/html"}, b"<h1>Someone Else</h1><p>Height: 175 cm</p>", url)
    monkeypatch.setattr(safe_http, "_one_request", respond)
    app.config["DISABLE_RATE_LIMIT"] = False
    for _ in range(24):
        result = succeeded(admin.change("POST", PATH, DATA))
    assert not result["name_matches"]
    assert result["fields"] == {"height_cm": "175", "name": "Someone Else"}
    assert result["method"] == "public" and result["url"] == FO
    assert admin.change("POST", PATH, DATA).status_code == 429
    assert len(calls) == 72


def test_blank_cells_and_long_appearance_notes():
    note = "Small waves on the left shoulder and a mountain on the right, with a red flower above each one."
    record = preview(**DATA, target=FO, profile_text=(
        "Name: Studio Example\nBio:\nDate of birth: 02/03/1995\nAliases:\nNationality: French\n"
        "Hair color: Brown\nTattoo locations\n"+note+"\nComments\nHeight: 190 cm"))
    assert record["fields"] == {"name": "Studio Example", "appearance": "Hair: Brown · Tattoos: "+note,
                                "birth_date": "02/03/1995", "nationality": "French"}

