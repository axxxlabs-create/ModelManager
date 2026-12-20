"""Exercise the keyless source cards against an isolated browser, SQLite and worker.

Run python tests_v1/browser_keyless.py --browser-executable /path/to/chromium
Optional --screenshots DIR captures only synthetic data. Any attempt to contact a
provider fails the test, including requests initiated by the browser.
"""
import argparse
from io import BytesIO
import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app, jobs, safe_http


def picture(color):
    buffer = BytesIO()
    Image.new("RGB", (128, 128), color).save(buffer, "PNG")
    return buffer.getvalue()


def archive(color):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as bundle:
        bundle.writestr("export/media/photo.png", picture(color))
    return {"name": "studio.zip", "mimeType": "application/zip", "buffer": buffer.getvalue()}


def exercise(app, page, base, screenshots):
    req = page.request
    api = base + "/api/v1"
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    setup = req.post(api + "/setup", data={"username": "studio_admin",
                     "password": secrets.token_hex(16), "token": token},
                     headers={"X-CSRF-Token": req.get(api + "/session").json()["csrf"]})
    assert setup.ok, setup.text()
    csrf = {"X-CSRF-Token": setup.json()["csrf"]}
    response = req.post(api + "/models", data={"name": "Studio Example"}, headers=csrf)
    assert response.ok, response.text()
    model_id = response.json()["id"]
    sources = req.get(api + "/integrations").json()["items"]
    assert len(sources) == 24 and all(
        row["default_mode"] == "keyless" and not row["requires_credentials"]
        and row["status"] == "ready" and not row["api_configured"] for row in sources)
    grid = page.locator("article.integration-card[data-source]")
    form = page.locator("#dialog-form")

    def card(source):
        return page.locator(f"article.integration-card[data-source='{source}']")

    def integrations():
        page.goto(base + "/#/integrations")
        expect(grid).to_have_count(len(sources))

    def layout(label):
        for width in (320, 390, 1280):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, width)
            controls = page.locator("article.integration-card, .source-actions, #dialog[open], #dialog-form")
            assert controls.evaluate_all("nodes => nodes.every(el => el.scrollWidth <= el.clientWidth)"), (label, width)
            if screenshots and width != 320:
                page.screenshot(path=screenshots / f"keyless-{label}-{width}.png", animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})

    def queued(path, target):
        rights = target.locator("[name=rights_confirmed]")
        expect(rights).not_to_be_checked()
        assert not target.evaluate("form => form.checkValidity()")
        rights.check()
        with page.expect_response(api + path) as pending:
            target.locator("button[type=submit]").click()
        response = pending.value
        assert response.status == 202, response.text()
        batch = response.json()
        ticket = batch["job"] if "job" in batch else batch["jobs"][0]
        expect(page.locator(".job-card")).not_to_have_count(0)
        assert jobs.run_once(app) and not jobs.run_once(app)
        job = next(row for row in req.get(api + "/jobs").json()["items"] if row["id"] == ticket["id"])
        assert job["status"] == "succeeded", job
        return job["result"]

    def check_media(source, kind):
        media = req.get(api + "/media").json()["items"][0]
        assert media["source_platform"] == source and media["kind"] == kind, media
        assert media["visibility"] == "private" and media["model_id"] == model_id
        return media

    integrations()
    assert {row["id"] for row in sources} == set(grid.evaluate_all("xs => xs.map(x => x.dataset.source)"))
    expect(page.locator("[data-action=collect]")).to_have_count(0)
    assert not any(term in page.locator("#main").inner_text().lower() for term in
                   ("needs credentials", "credentials required", "needs existing credentials"))
    for row in sources:
        actions = card(row["id"]).locator(".source-actions")
        expect(actions).to_be_visible()
        expect(actions.locator("[data-action=upload]")).to_be_visible()
        expect(actions.locator("[data-action=source-archive]")).to_be_visible()
        expect(actions.get_by_role("link", name="Save a link")).to_be_visible()
        if row["id"] == "reddit":
            expect(actions.locator("[data-action=reddit-bulk]")).to_be_visible()
        else:
            expect(actions.get_by_role("link", name="Import URLs", exact=True)).to_be_visible()
    layout("overview")
    query = page.locator("#source-search")
    query.fill("Instagram")
    expect(page.locator("article.integration-card:visible")).to_have_count(1)
    expect(card("instagram")).to_be_visible()
    query.fill("")
    expect(page.locator("article.integration-card:visible")).to_have_count(24)
    print("PASS All 24 sources offer actions without credentials, filtering and layout at 320, 390 and 1280 px")

    for source, domain in (("google_images", "google.com"), ("duckduckgo_images", "duckduckgo.com"),
                           ("yandex_images", "yandex.com")):
        link = card(source).get_by_role("link", name="Search images")
        expect(link).to_be_visible()
        address = urlsplit(link.get_attribute("href"))
        assert address.scheme == "https" and address.hostname.removeprefix("www.").removeprefix("images.") == domain
        assert "noreferrer" in link.get_attribute("rel").split() and not address.fragment
    for provider in ("freeones", "babepedia", "onlyfans"):
        expect(card(provider).locator("[data-action=source-profile]")).to_be_visible()
    card("freeones").locator("[data-action=source-profile]").click()
    form.locator("[name=name]").fill("Studio Example")
    expect(form.locator("#profile-lookup [data-provider=freeones]")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#dialog")).not_to_be_visible()
    card("web").get_by_role("link", name="Import URLs").click()
    expect(page.locator("#import-form")).to_be_visible()
    print("PASS Image search destinations, public profile editor and web import without a provider request")

    integrations()
    card("telegram").get_by_role("link", name="Save a link").click()
    links = page.locator("#import-form")
    expect(links.locator("[name=mode]")).to_have_value("bookmark")
    source_url = "https://t.me/example_studio/15"
    links.locator("[name=urls]").fill(source_url)
    links.locator("[name=model_id]").select_option(str(model_id))
    assert queued("/imports", links)["created"] == 1
    assert check_media("telegram", "link")["source_url"] == source_url
    integrations()
    card("telegram").locator("[data-action=upload]").click()
    form.locator("[name=files]").set_input_files(
        {"name": "studio.png", "mimeType": "image/png", "buffer": picture("blue")})
    form.locator("[name=model_id]").select_option(str(model_id))
    expect(form.locator("[name=rights_confirmed]")).not_to_be_checked()
    form.locator("[name=rights_confirmed]").check()
    with page.expect_response(api + "/media/upload") as uploaded:
        form.locator("button[type=submit]").click()
    assert uploaded.value.status == 201, uploaded.value.text()
    expect(page.locator("#main h1")).to_have_text("Media library")
    check_media("telegram", "image")
    print("PASS Telegram link and upload retain source, model and private visibility without a bot")

    integrations()
    card("instagram").locator("[data-action=source-archive]").click()
    form.locator("[name=model_id]").select_option(str(model_id))
    form.locator("[name=file]").set_input_files(archive("orange"))
    layout("archive")
    assert queued("/imports/archive", form)["created"] == 1
    check_media("instagram", "image")
    print("PASS Instagram offline media ZIP imported and attributed through the local job queue")

    integrations()
    card("facebook").locator("[data-action=facebook-bulk]").click()
    expect(form.get_by_role("radio", name="Saved file")).to_be_checked()
    form.locator("[name=model_id]").select_option(str(model_id))
    form.locator("[name=file]").set_input_files(archive("green"))
    assert queued("/imports/facebook/archive", form)["created"] == 1
    check_media("facebook", "image")
    integrations()
    card("tiktok").locator("[data-action=tiktok-album]").click()
    mode = form.locator("[name=mode]")
    expect(mode).to_have_value("profile")
    expect(mode.locator("[value=live]")).to_have_count(0)
    mode.select_option("links")
    form.locator("[name=model_id]").select_option(str(model_id))
    expect(form.locator("[name=album_id]")).to_be_enabled()
    expect(form.locator("[name=download]")).not_to_be_checked()
    post = "https://www.tiktok.com/@studio_example/video/7123456789012345678"
    form.locator("[name=links]").fill(post)
    result = queued("/imports/tiktok", form)
    assert result["added"] == 1 and check_media("tiktok", "link")["source_url"] == post
    album = req.get(api + f"/albums/{result['album_id']}").json()["album"]
    assert album["model_id"] == model_id and album["visibility"] == "private"
    print("PASS Facebook saved ZIP and TikTok offline links create private media and album without API access")

    with patch.dict(os.environ, MM_TUMBLR_API_KEY="synthetic-test-value"):
        integrations()
        tumblr = card("tumblr")
        expect(tumblr.locator("[data-action=upload]")).to_be_visible()
        expect(page.locator("[data-action=collect], #advanced-connections")).to_have_count(0)
        assert "synthetic-test-value" not in page.content()
        assert req.patch(api + "/admin/settings", headers=csrf, data={"registration_open": True}).ok
        assert req.post(api + "/logout", headers=csrf, data={}).ok
        assert req.post(api + "/register", data={"username": "studio_member", "password": secrets.token_hex(16)},
                        headers={"X-CSRF-Token": req.get(api + "/session").json()["csrf"]}).ok
        page.reload()
        expect(grid).to_have_count(24)
        expect(tumblr.locator("[data-action=upload]")).to_be_visible()
        expect(page.locator("[data-action=collect], [data-action=source-profile], "
                            "[data-action=tiktok-album], [data-action=facebook-bulk]")).to_have_count(0)
        assert req.get(api + "/media").json()["total"] == 0
    print("PASS Saved API key stays inactive for admins and ordinary users see only permitted actions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    isolated = {k: v for k, v in os.environ.items() if not k.startswith(("MM_", "IMAGESPIDER_"))}
    errors = []
    with (tempfile.TemporaryDirectory(prefix="mm-keyless-ui-") as folder,
          patch.dict(os.environ, isolated, clear=True), patch("modelmanager.load_environment"),
          patch.object(safe_http, "_one_request", side_effect=AssertionError("Unexpected provider call")) as network):
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": "sqlite:///" + str(Path(folder) / "test.db"),
                          "TESTING": True, "INCLUDE_LEGACY": False})
        server = make_server("127.0.0.1", 0, app, threaded=True)
        base = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()

        def local_only(route):
            if route.request.url.startswith(base + "/") and not route.request.url.endswith("/collect"):
                route.continue_()
            else:
                errors.append("External navigation or automatic API call")
                route.abort()

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, executable_path=args.browser_executable)
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.context.route("**/*", local_only)
                page.set_default_timeout(8000)
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
                exercise(app, page, base, args.screenshots)
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()
        network.assert_not_called()
        assert not errors, errors
    print("PASS Zero browser exceptions, HTTP errors, automatic API imports or outbound provider requests")


if __name__ == "__main__":
    main()
