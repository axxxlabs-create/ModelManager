"""Check TikTok album imports in Chromium with a real queue, worker and isolated SQLite DB.

Run python tests_v1/browser_tiktok_albums.py --browser-executable /path/to/chromium
Requires FFmpeg and FFprobe. No external provider or live credentials are used.
"""
import argparse
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from threading import Thread
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app, jobs, safe_http
from browser_tiktok import FULL_SCOPES, TOKEN, VIDEO_ID, provider

PROFILE = "https://www.tiktok.com/@autumn_studio"
LINK = PROFILE + "/video/7123456789012345678"
PHOTO = PROFILE + "/photo/7123456789012345679"
PUBLIC = PROFILE + "/photo/7123456789012345682"
RESTRICTED = PROFILE + "/video/7123456789012345683"
TITLE = "Autumn sketches"
SIGNATURE = "temporary-signature-for-ui-test"
CDN = "https://p16.tiktokcdn.com"


def picture(color):
    buf = BytesIO()
    Image.new("RGB", (100, 100), color).save(buf, "PNG")
    return buf.getvalue()


def example_zip():
    with tempfile.TemporaryDirectory() as folder, BytesIO() as buf:
        clip = Path(folder) / "sample.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
                        "-i", "color=s=128x128:d=0.2", "-c:v", "mpeg4", str(clip)], check=True, timeout=20)
        with ZipFile(buf, "w") as archive:
            archive.write(clip, LINK.rsplit("/", 1)[1] + ".mp4")
            for index, color in [(2, "orange"), (1, "blue")]:
                archive.writestr("@autumn_studio/" + PHOTO.rsplit("/", 1)[1] + f"_{index}.png", picture(color))
        return {"name": "autumn.zip", "mimeType": "application/zip", "buffer": buf.getvalue()}


def transport(url, method, headers, body, max_bytes, timeout):
    if url.startswith("https://open.tiktokapis.com/"):
        assert headers.get("Authorization") == "Bearer " + TOKEN
        payload = json.loads(body) if body else None
        info = provider(url, "open.tiktokapis.com", token=TOKEN, payload=payload)
        for video in info["data"].get("videos", []):
            video["cover_image_url"] = f"{CDN}/cover/{video['id']}.png?sig={SIGNATURE}"
        return safe_http.Response(200, {"content-type": "application/json"}, json.dumps(info).encode(), url)
    assert method == "GET" and body is None
    assert not {"authorization", "cookie"}.intersection(key.lower() for key in headers)
    if url.endswith("/robots.txt"):
        return safe_http.Response(200, {"content-type": "text/plain"}, b"User-agent: *\nAllow: /\n", url)
    if url.startswith(CDN + "/cover/"):
        return safe_http.Response(200, {"content-type": "image/png"}, picture("green"), url)
    if url == CDN + "/photo.png?sig=" + SIGNATURE:
        return safe_http.Response(200, {"content-type": "image/png"}, picture("purple"), url)
    if url in (PUBLIC, RESTRICTED):
        post_id = url.rsplit("/", 1)[1]
        item = {"id": post_id, "author": {"uniqueId": "autumn_studio"}}
        if url == PUBLIC:
            item["imagePost"] = {"images": [{"imageURL": {"urlList": [CDN + "/photo.png?sig=" + SIGNATURE]}}]}
        else:
            item.update(downloadOff=True, video={"downloadAddr": CDN + "/blocked.mp4"})
        state = json.dumps({"ItemModule": {post_id: item}})
        html = f'<script id="SIGI_STATE" type="application/json">{state}</script>'
        return safe_http.Response(200, {"content-type": "text/html"}, html.encode(), url)
    assert url == PROFILE, url
    html = (f'<link rel="canonical" href="{PROFILE}">'
            f'<a href="{LINK}?sig={SIGNATURE}">Video</a><a href="{PHOTO}">Slideshow</a>'
            '<a href="/@other/video/7123456789012345680">Recommendation</a>')
    return safe_http.Response(200, {"content-type": "text/html"}, html.encode(), url)


def exercise(app, base, page, screenshots):
    req, api = page.request, base + "/api/v1"
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    setup = req.post(api + "/setup", data={"username": "album_admin", "password": secrets.token_hex(16),
                                          "token": token},
                     headers={"X-CSRF-Token": req.get(api + "/session").json()["csrf"]})
    assert setup.ok, setup.text()
    csrf = {"X-CSRF-Token": setup.json()["csrf"]}
    result = req.post(api + "/models", data={"name": "Autumn Studio", "links": [
        {"label": "TikTok", "url": PROFILE}]}, headers=csrf)
    assert result.ok, result.text()
    mid = result.json()["id"]
    form = page.locator("#dialog-form")
    mode = form.locator("[name=mode]")
    album = form.locator("[name=album_id]")
    rights = form.locator("[name=rights_confirmed]")
    action = page.get_by_role("button", name="Import TikTok posts", exact=True)
    links = form.locator("[name=links]")
    download = form.locator("[name=download]")

    def layout(label):
        for width in [320, 390, 1280]:
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, width)
            controls = page.locator("#dialog[open], #tt-album-fields, .tt-album-target, .profile-banner, .tt-album-job")
            assert controls.evaluate_all("nodes => nodes.every(n => n.scrollWidth <= n.clientWidth)"), (label, width)
            if screenshots:
                page.screenshot(path=str(screenshots / f"tiktok-albums-{label}-{width}.png"), animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})

    def submit(added, count, failed=0):
        expect(rights).not_to_be_checked()
        rights.check()
        assert form.evaluate("form => form.checkValidity()")
        with page.expect_response(api + "/imports/tiktok") as response:
            form.locator("button[type=submit]").click()
        assert response.value.status == 202, response.value.text()
        ticket = response.value.json()["job"]
        card = page.locator(".job-card").filter(has=page.get_by_text(f"Job #{ticket['id']}", exact=True))
        expect(card).to_contain_text("TikTok album import")
        assert jobs.run_once(app) and not jobs.run_once(app)
        finished = req.get(api + "/jobs").json()["items"][0]
        assert finished["id"] == ticket["id"] and finished["status"] == "succeeded", finished
        summary = finished["result"]
        assert summary["added"] == added and summary["failed"] == failed, summary
        page.locator("[data-action=refresh-jobs]").click()
        expect(card.locator(".tt-album-job")).to_contain_text(f"{added} added to album")
        if failed:
            expect(card.locator(".tt-album-job")).to_contain_text(f"{failed} failed")
            expect(card.locator(".tt-album-job")).to_contain_text(summary["warnings"][0])
        if count == 2 and added:
            layout("jobs")
        card.get_by_role("link", name="Open album").click()
        expect(page.locator("#main h1")).to_have_text(TITLE)
        expect(page.locator(".media-card")).to_have_count(count)
        details = req.get(api + f"/albums/{summary['album_id']}").json()
        assert details["album"]["model_id"] == mid and details["album"]["visibility"] == "private"
        assert len(details["media"]) == count
        assert all(row["visibility"] == "private" and row["model_id"] == mid and row["source_platform"] == "tiktok"
                   for row in details["media"])
        return summary, details["media"]

    page.goto(base + f"/#/models/{mid}")
    expect(action).to_be_visible()
    layout("profile")
    action.click()
    expect(form.locator("[name=profile]")).to_have_value("@autumn_studio")
    expect(mode).to_have_value("profile")
    expect(form.locator("[name=model_id]")).to_have_value(str(mid))
    expect(album).to_have_value("")
    expect(download).not_to_be_checked()
    form.locator("[name=album_title]").fill(TITLE)
    rights.check()
    mode.select_option("links")
    expect(rights).not_to_be_checked()
    assert not form.evaluate("form => form.checkValidity()")
    links.fill(f"{LINK}?sig={SIGNATURE}\n{PHOTO}\n{LINK}")
    layout("links")
    result, media = submit(2, 2)
    aid = result["album_id"]
    assert result["skipped"] == 1 and [item["source_url"] for item in media] == [LINK, PHOTO]
    assert all(item["kind"] == "link" for item in media)
    print("PASS Model action, permission reset, private album creation, clean source links and queue navigation")

    action.click()
    expect(album).to_have_value(str(aid))
    expect(form.locator("[name=album_title]")).to_be_hidden()
    mode.select_option("links")
    links.fill(f"{LINK}\n{PHOTO}")
    result, _ = submit(0, 2)
    assert result["album_id"] == aid and result["existing"] == result["skipped"] == 2
    print("PASS Album shortcut preselects the destination and repeat imports skip existing posts")

    action.click()
    mode.select_option("archive")
    expect(download).to_be_disabled()
    form.locator("[name=file]").set_input_files(example_zip())
    layout("archive")
    result, media = submit(3, 5)
    assert result["posts"] == 2 and [row["kind"] for row in media[2:]] == ["video", "image", "image"]
    assert media[3]["title"].endswith("Photo 1") and media[4]["title"].endswith("Photo 2")
    assert all(req.get(base + row["file_url"]).ok for row in media[2:])
    assert not list((Path(app.config["DATA_DIR"]) / "tiktok-inbox").iterdir())
    print("PASS ZIP, FFmpeg video, photo order, private file serving and staged upload cleanup")

    page.goto(base + f"/#/models/{mid}")
    expect(page.locator(".album-card")).to_contain_text(TITLE)
    action.click()
    expect(album.locator(f'option[value="{aid}"]')).to_have_count(1)
    form.locator("[name=album_title]").fill(TITLE)
    result, _ = submit(0, 5)
    assert result["posts"] == 2 and result["existing"] == 2 and result["album_id"] == aid
    print("PASS Public profile scan excludes another creator and reuses the matching album")

    seed = req.post(api + "/integrations/tiktok/collect", headers=csrf, data={
        "account": "me", "metadata_only": True, "limit": 21, "download": False, "rights_confirmed": True})
    assert seed.status == 202 and jobs.run_once(app), seed.text()
    accounts = api + "/integrations/tiktok/accounts"
    saved = req.get(accounts).json()["items"][0]
    page.goto(base + f"/#/integrations/tiktok/{saved['id']}")
    action.click()
    expect(mode).to_have_value("saved")
    selection = form.locator("#tt-selected")
    expect(selection).to_have_text("21 of 21 selected")
    form.get_by_role("button", name="Clear selection").click()
    expect(selection).to_have_text("0 of 21 selected")
    form.get_by_role("button", name="Select all").click()
    expect(selection).to_have_text("21 of 21 selected")
    form.get_by_role("button", name="Clear selection").click()
    form.locator("[name=video_ids]").last.check()
    expect(selection).to_have_text("1 of 21 selected")
    form.locator("[name=model_id]").select_option(str(mid))
    album.select_option(str(aid))
    layout("selection")
    result, media = submit(1, 6)
    assert result["posts"] == 1 and media[-1]["source_url"] == f"{PROFILE}/video/{VIDEO_ID + 20}"
    print("PASS Saved account picker, all and none controls, text ID precision and one post from page two")

    action.click()
    mode.select_option("live")
    form.locator("[name=limit]").fill("1")
    download.check()
    layout("live")
    result, media = submit(2, 8)
    assert result["posts"] == 1 and [row["kind"] for row in media[-2:]] == ["link", "image"]
    assert req.get(accounts).json()["items"][0] == saved
    assert req.get(api + f"/albums?model_id={mid}").json()["total"] == 1
    public_output = page.content() + req.get(api + "/jobs").text() + json.dumps(media)
    assert SIGNATURE not in public_output and TOKEN not in public_output
    print("PASS Connected account, cover, unchanged metadata snapshot, redaction and three viewport widths")

    action.click()
    mode.select_option("links")
    links.fill(f"{PUBLIC}\n{RESTRICTED}")
    download.check()
    result, media = submit(3, 11, failed=1)
    assert [row["kind"] for row in media[-3:]] == ["link", "image", "link"]
    assert [row["source_url"] for row in media[-3:]] == [PUBLIC, PUBLIC, RESTRICTED]
    assert SIGNATURE not in json.dumps(media) + req.get(api + "/jobs").text()
    print("PASS Public photo download, retained link for a disabled download and visible partial-failure warning")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    isolated = {k: v for k, v in os.environ.items() if not k.startswith(("MM_", "IMAGESPIDER_"))}
    isolated.update(MM_ENABLE_PROVIDER_APIS="1", MM_TIKTOK_ACCESS_TOKEN=TOKEN, MM_TIKTOK_SCOPES=FULL_SCOPES)
    with (tempfile.TemporaryDirectory(prefix="mm-tiktok-albums-ui-") as folder,
          patch.dict(os.environ, isolated, clear=True), patch("modelmanager.load_environment"),
          patch.object(safe_http, "_one_request", transport)):
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": "sqlite:///" + str(Path(folder) / "test.db"),
                          "TESTING": True, "INCLUDE_LEGACY": False})
        server = make_server("127.0.0.1", 0, app, threaded=True)
        Thread(target=server.serve_forever, daemon=True).start()
        errors = []
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, executable_path=args.browser_executable)
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.set_default_timeout(7500)
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
                exercise(app, f"http://127.0.0.1:{server.server_port}", page, args.screenshots)
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()
        assert not errors, errors


if __name__ == "__main__":
    main()
