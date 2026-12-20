"""Display API contract tests with no remote requests."""
import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from modelmanager import connectors as c, tiktok_credentials
from modelmanager.safe_http import NetworkError, Response


TOKEN = "opaque-test-only-credential"
BASIC = "user.info.basic"
FULL = [BASIC, "user.info.profile", "user.info.stats", "video.list"]


@pytest.fixture(autouse=True)
def explicit_api_mode(monkeypatch):
    monkeypatch.setenv("MM_ENABLE_PROVIDER_APIS", "1")


def mock_api(monkeypatch, *responses):
    replies = iter(responses)

    def send(url, **kwargs):
        return Response(200, {}, json.dumps(next(replies)).encode(), url)

    endpoint = Mock(side_effect=send)
    monkeypatch.setattr(c, "fetch", endpoint)
    return endpoint


def collect(scopes=FULL, limit=20):
    return c.collect("tiktok", "me", limit, tiktok_config={"access_token": TOKEN, "scopes": scopes})


def test_pinned_credentials_and_allowlisted_user_video_fields(monkeypatch):
    monkeypatch.setattr(tiktok_credentials, "get_credentials", Mock(side_effect=AssertionError("second read")))
    profile = "https://www.tiktok.com/@sample"
    video_id = "12345123451234512345"
    link = f"{profile}/video/{video_id}"
    avatar = "https://p19-sign.tiktokcdn-us.com/a.jpg"
    cover = "https://p16-sign.tiktokcdn-us.com/c.jpg?x-signature=temporary"
    user = {"open_id": "account-R1", "display_name": "Example", "username": "sample",
            "profile_deep_link": profile, "avatar_url": avatar, "bio_description": "Creator\nBio",
            "is_verified": False, "follower_count": 2**40, "following_count": 0, "likes_count": 3,
            "video_count": 2}
    video = {"id": video_id, "title": "Friday", "video_description": "Model: Iris Star",
             "create_time": 1752102000, "duration": 23, "height": 1280, "width": 720,
             "share_url": link, "is_aigc": False, "view_count": 2**39, "like_count": 2,
             "comment_count": 0, "share_count": 1}
    endpoint = mock_api(monkeypatch,
                        {"data": {"user": {**user, "profile_deep_link": profile + "?share=1",
                                           "avatar_url": avatar + "?x-signature=temporary",
                                           "union_id": "not-requested", "access_token": TOKEN}}},
                        {"data": {"videos": [{**video, "cover_image_url": cover, "embed_html": "<script>",
                                             "share_url": link + "?token=" + TOKEN + "#fragment"}],
                                  "has_more": True, "cursor": 1752102000000}},
                        {"data": {"videos": [{"id": "2"}], "has_more": False}})
    result = collect(limit=2)
    assert result["tiktok"] == {"user": user, "videos": [video, {"id": "2"}], "scopes": FULL, "has_more": False}
    assert [(m["kind"], m["url"]) for m in result["media"]] == [("link", link), ("image", cover)]
    assert all(m["tiktok_id"] == video_id and m["source_url"] == link for m in result["media"])
    assert "Iris Star" in {h["name"] for h in result["media"][0]["name_hints"]}
    assert TOKEN not in json.dumps(result)
    assert "temporary" not in json.dumps(result["tiktok"])
    get, first, second = endpoint.call_args_list
    assert get.kwargs["method"] == "GET"
    assert urlsplit(get.args[0]).path == "/v2/user/info/"
    assert set(parse_qs(urlsplit(get.args[0]).query)["fields"][0].split(",")) == set(user)
    assert first.kwargs["method"] == "POST"
    assert urlsplit(first.args[0]).path == "/v2/video/list/"
    assert set(parse_qs(urlsplit(first.args[0]).query)["fields"][0].split(",")) == set(video) | {"cover_image_url"}
    assert json.loads(first.kwargs["body"]) == {"max_count": 2}
    assert json.loads(second.kwargs["body"]) == {"max_count": 1, "cursor": 1752102000000}
    for call in endpoint.call_args_list:
        assert call.args[0].startswith("https://open.tiktokapis.com/") and TOKEN not in call.args[0]
        assert call.kwargs["headers"]["Authorization"] == "Bearer " + TOKEN
        assert call.kwargs["allowed_hosts"] == {"open.tiktokapis.com"} and call.kwargs["max_redirects"] == 0


def test_profile_only_ignores_other_scopes_even_if_returned(monkeypatch):
    endpoint = mock_api(monkeypatch, {"data": {"user": {"open_id": "ABC", "display_name": "Name",
                                                        "follower_count": 12, "username": "extra"}}})
    result = collect([BASIC])
    assert endpoint.call_count == 1 and "username" not in endpoint.call_args.args[0]
    assert "follower_count" not in endpoint.call_args.args[0]
    assert result["tiktok"] == {"user": {"open_id": "ABC", "display_name": "Name"},
                                 "videos": [], "scopes": [BASIC], "has_more": False}
    assert result["media"] == []


def test_cap_and_deduplication_across_pages(monkeypatch):
    pages = [{"data": {"videos": [{"id": "1"}, {"id": str(n)}],
                       "cursor": 5000 - n, "has_more": True}} for n in range(1, 6)]
    endpoint = mock_api(monkeypatch, {"data": {"user": {"open_id": "ABC"}}}, *pages)
    result = collect(limit=1000)
    assert endpoint.call_count == 6 and result["tiktok"]["has_more"]
    assert [v["id"] for v in result["tiktok"]["videos"]] == ["1", "2", "3", "4", "5"]
    assert max(json.loads(k.kwargs["body"])["max_count"] for k in endpoint.call_args_list[1:]) == 20


def test_malformed_or_unsuitable_links_do_not_become_sources(monkeypatch):
    mock_api(monkeypatch, {"data": {"user": {"open_id": "ABC", "display_name": "X" * 500,
                                              "profile_deep_link": "https://www.tiktok.com.evil.com/@user",
                                              "avatar_url": "https://tiktokcdn.com@evil.com/x"}}},
             {"data": {"videos": [{"id": "1", "share_url": "https://www.tiktok.com/@sample/video/2"},
                                  {"id": "2", "share_url": "http://www.tiktok.com/@sample/video/2"},
                                  {"id": "3", "share_url": "https://evil.com/@sample/video/3"}], "has_more": False}})
    result = collect()
    assert result["media"] == []
    assert result["tiktok"]["videos"] == [{"id": "1"}, {"id": "2"}, {"id": "3"}]
    assert result["tiktok"]["user"] == {"open_id": "ABC", "display_name": "X" * 255}


@pytest.mark.parametrize("user", [None, [], {}, {"open_id": " "}, {"is_verified": "false"},
                                  {"follower_count": -1}, {"video_count": True}, {"likes_count": 2**63},
                                  {"display_name": TOKEN}, {"bio_description": "\ud800"},
                                  {"display_name": "a" * 250 + TOKEN},
                                  {"display_name": TOKEN.replace("-", "&#45;")},
                                  {"avatar_url": "https://p1.tiktokcdn.com/" + TOKEN}])
def test_bad_profile_never_echoes_provider_data(monkeypatch, user):
    mock_api(monkeypatch, {"data": {"user": user}})
    with pytest.raises(NetworkError) as exc:
        collect()
    assert TOKEN not in str(exc.value)


@pytest.mark.parametrize("data", [None, {"videos": "bad"}, {"videos": [], "has_more": 1},
                                  {"videos": [], "has_more": True, "cursor": "abc"},
                                  {"videos": [{}]}, {"videos": [{"id": 123}]},
                                  {"videos": [{"id": "1", "duration": 2**31}]},
                                  {"videos": [{"id": "1", "view_count": 2.5}]}])
def test_malformed_video_data_fails_closed(monkeypatch, data):
    page = {"has_more": False, **data} if data is not None else None
    mock_api(monkeypatch, {"data": {"user": {"open_id": "ABC"}}}, {"data": page})
    with pytest.raises(NetworkError):
        collect()


def test_provider_error_does_not_leak_text(monkeypatch):
    mock_api(monkeypatch, {"error": {"code": "scope_not_authorized", "message": TOKEN}})
    with pytest.raises(NetworkError) as exc:
        collect()
    assert TOKEN not in str(exc.value)


def test_repeated_cursor_fails_before_replacing_snapshot(monkeypatch):
    repeated = {"data": {"videos": [{"id": "1"}], "has_more": True, "cursor": 12345}}
    mock_api(monkeypatch, {"data": {"user": {"open_id": "ABC"}}}, repeated, repeated)
    with pytest.raises(NetworkError):
        collect()


def test_invalid_local_config_cannot_block_other_integrations(monkeypatch):
    monkeypatch.setattr(tiktok_credentials, "get_credentials", Mock(side_effect=ValueError(TOKEN)))
    registry = c.registry()
    assert TOKEN not in json.dumps(registry)
    assert not next(source for source in registry if source["id"] == "tiktok")["configured"]
    assert next(source for source in registry if source["id"] == "web")["configured"]
