"""Run the URL importer through Chromium, an isolated CMS and the real queue worker.

Only the external HTTP transport is replaced. No live accounts or provider calls.
Use --browser-executable /path/to/chromium and optionally --screenshots DIRECTORY.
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
from urllib.parse import parse_qs, urlsplit

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import connectors, create_app, jobs, safe_http


POST = "https://www.instagram.com/p/test-studio/"
BLOCKED = "https://www.instagram.com/p/limited/"
PHOTO = "https://static.example.org/photo.png"
PUBLIC = "public_media"


def simulate(url, method, headers, body, max_bytes, timeout):
    assert method == "GET" and not body
    assert not {"cookie", "authorization"}.intersection(key.lower() for key in headers)
    if url in ("https://www.instagram.com/robots.txt", "https://static.example.org/robots.txt"):
        return safe_http.Response(200, {"content-type": "text/plain"}, b"User-agent: *\nDisallow: /p/limited/", url)
    if url == POST:
        html = f'<title>Example studio</title><img src="{PHOTO}"><img src="/unused.png">'
        return safe_http.Response(200, {"content-type": "text/html"}, html.encode(), url)
    if url == PHOTO:
        image = BytesIO()
        Image.new("RGB", (240, 200), "#185836").save(image, "PNG")
        return safe_http.Response(200, {"content-type": "image/png"}, image.getvalue(), url)
    raise AssertionError(f"Unexpected network destination {url}")


def exercise(app, page, base, screenshots):
    api = base + "/api/v1"
    req = page.request
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    setup = req.post(api + "/setup", data={"username": "studio_admin", "password": secrets.token_hex(16),
                     "token": token}, headers={"X-CSRF-Token": req.get(api + "/session").json()["csrf"]})
    assert setup.ok, setup.text()
    response = req.post(api + "/models", data={"name": "Studio Example"},
                        headers={"X-CSRF-Token": setup.json()["csrf"]})
    assert response.ok, response.text()
    model = response.json()["id"]

    def layout(name):
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
            controls = page.locator("#import-form, #dialog-form, .job-card, .job-footer, .source-actions")
            assert controls.evaluate_all("nodes => nodes.every(el => el.scrollWidth <= el.clientWidth)"), (name, width)
            if screenshots and width in (390, 1280):
                page.screenshot(path=screenshots / f"public-{name}-{width}.png", animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})

    page.goto(base + "/#/integrations")
    cards = page.locator("article.integration-card")
    expect(cards).to_have_count(24)
    for card in cards.all():
        action = card.locator(".source-actions .source-primary")
        if card.get_attribute("data-source") == "reddit":
            expect(action).to_have_text("Reddit bulk download")
            continue
        expect(action).to_have_text("Import URLs")
        fragment = urlsplit(action.get_attribute("href")).fragment.split("?", 1)
        assert fragment[0] == "/imports"
        assert parse_qs(fragment[1]) == {"mode": [PUBLIC], "platform": [card.get_attribute("data-source")]}
    expect(page.locator("[data-action=collect], #advanced-connections")).to_have_count(0)
    print("PASS All 24 primary actions select the correct download source even with a saved credential")
    page.get_by_role("link", name="TikTok data").click()
    expect(page.locator(".tt-page")).to_contain_text("Add TikTok posts")
    expect(page.locator(".tt-page pre, .tt-page [data-action=collect]")).to_have_count(0)
    page.goto(base + "/#/integrations")
    page.locator("[data-source=google_images] .source-primary").click()
    expect(page.locator("#import-tip")).to_contain_text("original page")
    page.goto(base + "/#/imports")
    form = page.locator("#import-form")
    mode, rights = (form.locator(f"[name={name}]") for name in ("mode", "rights_confirmed"))
    expect(form.locator(".source-tag")).to_contain_text("Detect from URL")
    expect(mode).to_have_value(PUBLIC)
    for item in ("bookmark", "metadata", "crawl", PUBLIC):
        rights.check()
        mode.select_option(item)
        expect(rights).not_to_be_checked()
        for key, visible in (("limit", item == PUBLIC), ("kind", item == PUBLIC),
                             ("download", item in ("metadata", "crawl")), ("max_pages", item == "crawl")):
            control = form.locator(f"[name={key}]")
            assert control.is_enabled() == control.is_visible() == visible
    expect(form.locator("[name=limit]")).to_have_value("10")
    print("PASS Default download mode, original image source guidance, mode controls and permission reset")
    page.goto(base + "/#/integrations")
    page.locator("[data-source=instagram] .source-primary").click()
    expect(form.locator(".source-tag")).to_contain_text("Instagram")
    form.locator("[name=model_id]").select_option(str(model))
    form.locator("[name=urls]").fill(POST + "\n" + BLOCKED)
    form.locator("[name=kind]").select_option("image")
    rights.check()
    limit = form.locator("[name=limit]")
    limit.fill("51")
    expect(rights).not_to_be_checked()
    rights.check()
    assert not form.evaluate("f => f.checkValidity()")
    limit.fill("1")
    rights.check()
    layout("form")
    with page.expect_response(api + "/imports") as pending:
        form.locator("button[type=submit]").click()
    res = pending.value
    assert res.status == 202, res.text()
    assert res.request.post_data_json == {"urls": [POST, BLOCKED], "mode": PUBLIC, "platform": "instagram",
                                          "model_id": model, "kind": "image", "limit": 1, "rights_confirmed": True}
    assert len(res.json()["jobs"]) == 2
    expect(page.locator(".job-card")).to_have_count(2)
    assert jobs.run_once(app) and jobs.run_once(app) and not jobs.run_once(app)
    page.locator("[data-action=refresh-jobs]").click()
    completed = page.locator(".job-card").filter(has_text="1 saved")
    failed = page.locator(".job-card").filter(has_text="robots policy")
    expect(completed).to_contain_text("Instagram media")
    expect(completed.get_by_role("link", name="Open first item")).to_be_visible()
    expect(failed.get_by_role("button", name="Import archive")).to_be_visible()
    expect(failed.locator(".chips")).to_have_count(0)
    layout("jobs")
    media = req.get(api + "/media").json()
    assert media["total"] == 1
    item = media["items"][0]
    assert item["source_platform"] == "instagram" and item["model_id"] == model and item["visibility"] == "private"
    assert item["kind"] == "image" and req.get(base + item["file_url"]).ok
    failed.get_by_role("button", name="Import archive").click()
    expect(page.locator("#dialog-form [name=model_id]")).to_have_value(str(model))
    expect(page.locator("#dialog-form [name=rights_confirmed]")).not_to_be_checked()
    print("PASS Private file saved, blocked page creates no bookmark, correct model retained on archive fallback")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    isolated = {k: v for k, v in os.environ.items() if not k.startswith(("MM_", "IMAGESPIDER_"))}
    isolated["MM_INSTAGRAM_ACCESS_TOKEN"] = "synthetic-only"
    isolated["MM_TIKTOK_ACCESS_TOKEN"] = "synthetic-token-for-disabled-api"
    errors = []
    with (tempfile.TemporaryDirectory(prefix="mm-public-ui-") as folder,
          patch.dict(os.environ, isolated, clear=True), patch("modelmanager.load_environment"),
          patch.object(safe_http, "_one_request", side_effect=simulate) as network,
          patch.object(connectors, "_api_json", side_effect=AssertionError("Unexpected API call")) as provider):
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
        provider.assert_not_called()
        assert all(call.args[0] in (POST, PHOTO) or call.args[0].endswith("/robots.txt")
                   for call in network.call_args_list)
        assert not errors, errors
    print("PASS No API calls, browser exceptions or layout overflow at 320, 390, 768 and 1280 px")


if __name__ == "__main__":
    main()
