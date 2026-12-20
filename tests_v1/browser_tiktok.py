"""Offline Chromium checks for administrator TikTok storage, import and deletion.

Run python tests_v1/browser_tiktok.py --browser-executable /path/to/chromium
Only TikTok's API responses and cover bytes are simulated.
"""
import argparse
import io
import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app, jobs

FULL_SCOPES = "user.info.basic,user.info.profile,user.info.stats,video.list"
TOKEN = "synthetic-TikTok-token-for-Chromium"
VIDEO_ID = 18446744073709551700
BIO = 'A studio for landscape studies. <img src=x onerror="window.injected=true">'


def provider(url, host, *, token, payload=None):
    assert host == "open.tiktokapis.com" and token == TOKEN
    if "/user/info/" in url:
        return {"data": {"user": {
            "open_id": "test-creator", "display_name": "Autumn Studio", "username": "autumn_studio",
            "profile_deep_link": "https://www.tiktok.com/@autumn_studio", "is_verified": True,
            "bio_description": BIO, "video_count": 40, "follower_count": 12500,
            "following_count": 101, "likes_count": 23456,
        }}}
    assert "/video/list/" in url and 1 <= payload["max_count"] <= 20
    start = payload.get("cursor", 0)
    end = min(start + payload["max_count"], 40)
    videos = [{
        "id": str(VIDEO_ID + i), "title": f"Study {i + 1}",
        "video_description": "Landscape series" if i != 1 else ("x" * 325),
        "share_url": f"https://www.tiktok.com/@autumn_studio/video/{VIDEO_ID + i}?signed=private",
        "cover_image_url": f"https://example.com/cover/{i}.jpg?signature=private",
        "create_time": 1788392700 - i * 60, "height": 1920, "width": 1080,
        "duration": 45, "like_count": 200, "view_count": 9007199254740993 if not i else 20000 + i,
        "comment_count": 10, "share_count": 0, "is_aigc": i == 0,
    } for i in range(start, end)]
    return {"data": {"videos": videos, "has_more": end < 40, "cursor": end}}


def cover(*args, **kwargs):
    temp = io.BytesIO()
    Image.new("RGB", (100, 100), "purple").save(temp, "JPEG")
    return temp.getvalue(), "image/jpeg"


def exercise(app, base, page, screenshots):
    api = base + "/api/v1"
    request = page.request
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    result = request.post(api + "/setup", data={"username": "studio_admin", "password": secrets.token_hex(16),
                                                "token": token},
                          headers={"X-CSRF-Token": request.get(api + "/session").json()["csrf"]})
    assert result.ok, result.text()
    result = request.post(api + "/models", data={"name": "Example model"},
                          headers={"X-CSRF-Token": result.json()["csrf"]})
    assert result.ok, result.text()
    model_id = result.json()["id"]

    def layout(name):
        for width in (320, 390, 1280):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
            assert page.locator(".tt-page .panel").evaluate_all(
                "nodes => nodes.every(el => el.scrollWidth <= el.clientWidth)"), (name, width)
            if screenshots:
                page.screenshot(path=str(screenshots / f"{name}-{width}.png"), animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})

    def queued():
        with page.expect_request("**/integrations/tiktok/collect") as message:
            dialog.locator("button[type=submit]").click()
        expect(page.locator(".job-card").first).to_be_visible()
        assert jobs.run_once(app)
        job = request.get(api + "/jobs").json()["items"][0]
        assert job["status"] == "succeeded", job
        page.locator("[data-action=refresh-jobs]").click()
        page.locator(".job-card").first.get_by_role("link", name="TikTok data").click()
        expect(page.locator(".tt-account h2")).to_have_text("Autumn Studio")
        return message.value.post_data_json

    page.goto(base + "/#/integrations")
    page.get_by_role("link", name="TikTok data").click()
    expect(page.locator(".tt-page pre")).to_contain_text("tiktok configure")
    layout("setup")
    os.environ.update(MM_TIKTOK_ACCESS_TOKEN=TOKEN, MM_TIKTOK_SCOPES=FULL_SCOPES)
    page.get_by_role("button", name="Reload", exact=True).click()
    expect(page.locator(".tt-scopes")).to_contain_text("user.info.stats")
    page.get_by_role("button", name="Import from TikTok").click()
    dialog = page.locator("#dialog")
    expect(dialog.locator("[name=library]")).to_have_value("none")
    expect(dialog.locator("[name=model_id]")).to_be_hidden()
    expect(dialog.locator("[name=account]")).to_have_count(0)
    expect(dialog.locator("[name=rights_confirmed]")).not_to_be_checked()
    assert not dialog.locator("form").evaluate("el => el.checkValidity()")
    dialog.locator("[name=limit]").fill("21")
    dialog.locator("[name=rights_confirmed]").check()
    assert queued() == {"account": "me", "rights_confirmed": True, "model_id": None, "limit": 21,
                        "metadata_only": True, "download": False}
    assert request.get(api + "/media").json()["total"] == 0
    print("PASS Credential setup guidance, administrator import, permission and metadata-only defaults")
    expect(page.locator(".tt-bio")).to_have_text(BIO)
    expect(page.locator(".tt-account")).to_contain_text("21 saved videos")
    expect(page.locator(".tt-account")).to_contain_text("More on TikTok")
    assert not page.evaluate("!!window.injected")
    assert TOKEN not in page.content()
    layout("accounts")
    page.get_by_role("link", name="View details").click()
    videos = page.locator(".tt-video")
    expect(videos).to_have_count(20)
    expect(videos.first).to_contain_text(str(VIDEO_ID))
    expect(videos.first.locator("dd").last).to_have_text("0")
    assert videos.first.locator("dd").first.evaluate(
        "el => el.textContent === BigInt('9007199254740993').toLocaleString()")
    expect(videos.first.locator("a")).to_have_attribute(
        "href", f"https://www.tiktok.com/@autumn_studio/video/{VIDEO_ID}")
    layout("videos")
    page.get_by_role("button", name="Next", exact=True).click()
    expect(videos).to_have_count(1)
    expect(videos.first).to_contain_text("Study 21")
    print("PASS Escaping, profile statistics, video precision, clean links, pagination and three viewport widths")

    page.goto(base + "/#/integrations")
    page.locator("#advanced-connections > summary").click()
    page.locator("[data-provider=tiktok]").click()
    dialog.locator("[name=library]").select_option("covers")
    dialog.locator("[name=model_id]").select_option(str(model_id))
    dialog.locator("[name=limit]").fill("1")
    assert dialog.evaluate("el => el.clientWidth >= el.scrollWidth")
    dialog.locator("[name=rights_confirmed]").check()
    message = queued()
    assert message["model_id"] == model_id and message["download"] and not message["metadata_only"]
    expect(page.locator(".tt-account")).to_contain_text("1 saved video")
    assert request.get(api + f"/media?model_id={model_id}").json()["total"] == 2
    print("PASS Link and cover import with optional model assignment")

    os.environ["MM_TIKTOK_SCOPES"] = "user.info.basic"
    page.get_by_role("button", name="Import from TikTok").click()
    expect(dialog.locator("[name=library]")).to_have_count(0)
    expect(dialog).to_contain_text("Profile only")
    dialog.locator("[name=rights_confirmed]").check()
    assert queued()["metadata_only"]
    expect(page.locator(".tt-account")).to_contain_text("Profile only")
    expect(page.locator(".tt-account .tt-metrics")).to_have_count(0)
    page.get_by_role("link", name="View details").click()
    expect(page.locator(".tt-page")).to_contain_text("No saved videos")
    page.locator("[data-action=clear-tiktok]").click()
    expect(dialog).to_contain_text("access token")
    expect(dialog).to_contain_text("all accounts")
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.locator(".tt-account")).to_be_visible()
    page.locator("[data-action=clear-tiktok]").click()
    dialog.get_by_role("button", name="Clear data").click()
    expect(page.locator(".tt-page")).to_contain_text("No saved accounts")
    expect(page.locator(".tt-page")).to_contain_text("Token configured")
    assert request.get(api + f"/media?model_id={model_id}").json()["total"] == 2
    print("PASS Profile-only replacement and confirmed local deletion, leaving media and token intact")
    result = request.post(api + "/register", data={"username": "viewer", "password": secrets.token_hex(16)},
                          headers={"X-CSRF-Token": request.get(api + "/session").json()["csrf"]})
    assert result.ok, result.text()
    page.reload()
    expect(page.get_by_role("heading", name="Administrator access required")).to_be_visible()
    page.goto(base + "/#/integrations")
    expect(page.locator(".integration-card").first).to_be_visible()
    expect(page.get_by_role("link", name="TikTok data")).to_have_count(0)
    print("PASS TikTok storage view restricted to administrators")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory(prefix="mm-tiktok-ui-") as folder, patch.dict(
            os.environ, MM_ENABLE_PROVIDER_APIS="1", MM_TIKTOK_ACCESS_TOKEN="", MM_TIKTOK_SCOPES=""):
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": "sqlite:///" + str(Path(folder) / "test.db"),
                          "TESTING": True, "INCLUDE_LEGACY": False, "REGISTRATION_OPEN": True})
        server = make_server("127.0.0.1", 0, app, threaded=True)
        base = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        errors = []
        try:
            with sync_playwright() as pw, patch("modelmanager.connectors._api_json", provider), \
                    patch("modelmanager.connectors.download_media", cover):
                browser = pw.chromium.launch(headless=True, executable_path=args.browser_executable)
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.set_default_timeout(7000)
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("response", lambda res: errors.append(f"{res.status} {res.url}") if res.status >= 400 else None)
                exercise(app, base, page, args.screenshots)
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()
        assert not errors, errors


if __name__ == "__main__":
    main()
