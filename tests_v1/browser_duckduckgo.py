"""DuckDuckGo profile workflow with Chromium, real jobs and synthetic HTTP responses.

Run .venv/bin/python tests_v1/browser_duckduckgo.py --browser-executable /usr/bin/chromium
No third-party requests, accounts or pictures are used.
"""
import argparse
from io import BytesIO
import json
import logging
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
from modelmanager import create_app, jobs, safe_http


class Transport:
    """Only a fake search engine, robots rules and two generated images exist."""

    def __init__(self):
        self.calls = []
        self.blocked = False

    def __call__(self, url, method, headers, body, max_bytes, timeout):
        self.calls.append(url)
        assert method == "GET" and not body
        assert not {"authorization", "cookie"}.intersection(key.lower() for key in headers)
        parsed = urlsplit(url)
        if parsed.path == "/robots.txt":
            return safe_http.Response(200, {"content-type": "text/plain"}, b"User-agent: *\nAllow: /\n", url)
        if parsed.hostname == "duckduckgo.com":
            if self.blocked:
                return safe_http.Response(429, {"retry-after": "900"}, b"Rate limited", url)
            query = parse_qs(parsed.query)["q"][0]
            if parsed.path == "/":
                return safe_http.Response(200, {"content-type": "text/html"}, b'<script>vqd="4-12345678901234567890";</script>', url)
            assert parsed.path == "/i.js", url
            number = 1 if query.endswith("editorial") else 2
            result = {"results": [{"image": f"https://images.example.org/{number}.png",
                                   "url": f"https://studio.example.org/work/{number}",
                                   "title": f"Fictional studio image {number}", "width": 100, "height": 100}]}
            return safe_http.Response(200, {"content-type": "application/json"}, json.dumps(result).encode(), url)
        assert parsed.hostname == "images.example.org" and parsed.path in ("/1.png", "/2.png"), url
        data = BytesIO()
        Image.new("RGB", (100, 100), "orange" if parsed.path == "/1.png" else "purple").save(data, "PNG")
        return safe_http.Response(200, {"content-type": "image/png"}, data.getvalue(), url)


def exercise(app, page, base, network, screenshots):
    req, api = page.request, base + "/api/v1"
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    setup = req.post(api + "/setup", data={"username": "image_admin", "password": secrets.token_hex(20), "token": token},
                     headers={"X-CSRF-Token": req.get(api + "/session").json()["csrf"]})
    assert setup.ok, setup.text()
    csrf = {"X-CSRF-Token": setup.json()["csrf"]}
    result = req.post(api + "/models", data={"name": "Autumn Studio"}, headers=csrf)
    assert result.ok, result.text()
    mid = result.json()["id"]
    endpoint = api + f"/models/{mid}/duckduckgo"
    form = page.locator("#ddg-form")
    start = page.locator("#ddg-start")
    rights = form.locator("[name=rights_confirmed]")
    keywords = form.locator("[name=keywords]")
    action = page.locator(".profile-actions [data-action=duckduckgo-images]")

    def layout(label):
        for width in (320, 390, 1280):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, width)
            assert page.locator("#dialog[open], #ddg-form, .ddg-job").evaluate_all(
                "nodes => nodes.every(node => node.scrollWidth <= node.clientWidth)"), (label, width)
            if screenshots:
                page.screenshot(path=screenshots / f"duckduckgo-{label}-{width}.png", animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})

    def close():
        page.get_by_role("button", name="Close dialog", exact=True).click()
        expect(page.locator("#dialog")).not_to_be_visible()

    page.goto(base + f"/#/models/{mid}")
    expect(action).to_be_visible()
    layout("profile")
    action.click()
    expect(start).to_be_disabled()
    expect(keywords).to_have_value("portrait\nphotos")
    expect(page.locator("#ddg-queries")).to_contain_text('"Autumn Studio" portrait')
    keywords.fill("")
    expect(page.locator("#ddg-queries li")).to_have_count(1)
    expect(page.locator("#ddg-queries li")).to_have_text('"Autumn Studio"')
    keywords.fill("editorial\nportrait")
    form.locator("[name=limit]").fill("2")
    form.locator("[name=safesearch]").select_option("strict")
    with page.expect_response(endpoint) as saved:
        page.locator("#ddg-save").click()
    assert saved.value.status == 200, saved.value.text()
    expect(page.locator("#ddg-status")).to_have_text("Search settings saved for this model.")
    assert not network.calls, network.calls
    expect(rights).not_to_be_checked()
    layout("settings")
    close()
    action.click()
    expect(keywords).to_have_value("editorial\nportrait")
    expect(form.locator("[name=safesearch]")).to_have_value("strict")
    expect(form.locator("[name=limit]")).to_have_value("2")
    print("PASS Per-model settings, exact query preview, name-only search and offline settings save")

    def save_error(route):
        if route.request.method == "PUT":
            route.fulfill(status=503, content_type="application/json", body='{"error":"Temporary settings error"}')
        else:
            route.continue_()

    page.route(endpoint, save_error)
    page.locator("#ddg-save").click()
    expect(form.locator(".form-error")).to_have_text("Temporary settings error")
    expect(page.locator("#ddg-save")).to_be_enabled()
    expect(keywords).to_have_value("editorial\nportrait")
    page.unroute(endpoint, save_error)
    keywords.fill("\n".join(f"phrase {number}" for number in range(9)))
    assert not keywords.evaluate("input => input.checkValidity()")
    keywords.fill("editorial\nportrait")
    close()
    page.get_by_role("button", name="Edit profile", exact=True).click()
    editor = page.locator("#dialog-form")
    editor_action = editor.locator("[data-action=duckduckgo-images]")
    expect(editor_action).to_be_enabled()
    editor.locator("[name=name]").fill("Autumn Revised")
    expect(editor_action).to_be_disabled()
    expect(page.locator("#ddg-editor-help")).to_contain_text("Save these profile changes first")
    editor.get_by_role("button", name="Save profile", exact=True).click()
    expect(page.locator("#main h1")).to_have_text("Autumn Revised")
    page.get_by_role("button", name="Edit profile", exact=True).click()
    editor_action.click()
    expect(page.locator(".ddg-destination strong")).to_have_text("Autumn Revised")
    expect(page.locator("#ddg-queries")).to_contain_text('"Autumn Revised" editorial')
    print("PASS Inline error recovery, keyword bounds and saved profile name without discarding edits")

    rights.check()
    expect(start).to_be_enabled()
    keywords.fill("editorial\nportrait\n")
    expect(rights).not_to_be_checked()
    expect(start).to_be_disabled()
    rights.check()
    with page.expect_response(endpoint + "/scrape") as queued:
        start.click()
    assert queued.value.status == 202, queued.value.text()
    job = queued.value.json()["job"]
    card = page.locator(".job-card").filter(has=page.get_by_text(f"Job #{job['id']}", exact=True))
    expect(card).to_contain_text("DuckDuckGo images")
    expect(card).to_contain_text("Autumn Revised")
    assert not network.calls, "Queuing must not perform provider work in the request thread"
    page.goto(base + f"/#/models/{mid}")
    action.click()
    expect(page.locator("#ddg-active")).to_contain_text("already queued")
    rights.check()
    expect(start).to_be_disabled()
    page.get_by_role("link", name="Open job queue", exact=True).click()
    assert jobs.run_once(app) and not jobs.run_once(app)
    done = req.get(api + "/jobs").json()["items"][0]
    assert done["status"] == "succeeded" and done["result"]["created"] == 2, done
    assert [parse_qs(urlsplit(url).query)["q"][0] for url in network.calls if urlsplit(url).path == "/i.js"] == [
        '"Autumn Revised" editorial', '"Autumn Revised" portrait']
    page.locator("[data-action=refresh-jobs]").click()
    expect(card.locator(".ddg-job")).to_contain_text("2 saved")
    layout("jobs")
    card.get_by_role("link", name="Review model images", exact=True).click()
    expect(page.locator(".media-card")).to_have_count(2)
    images = req.get(api + f"/media?model_id={mid}").json()["items"]
    assert all(image["visibility"] == "private" and image["model_id"] == mid and image["review_state"] == "unreviewed"
               for image in images), images
    print("PASS Permission reset, background queue, active-job guard, real worker and two private review images")

    network.blocked = True
    page.goto(base + f"/#/models/{mid}")
    action.click()
    keywords.fill("")
    rights.check()
    with page.expect_response(endpoint + "/scrape") as queued:
        start.click()
    failed_id = queued.value.json()["job"]["id"]
    assert jobs.run_once(app)
    failed = req.get(api + "/jobs").json()["items"][0]
    assert failed["id"] == failed_id and failed["status"] == "failed", failed
    assert "restricted" in failed["error"].lower(), failed
    page.locator("[data-action=refresh-jobs]").click()
    fail_card = page.locator(".job-card").filter(has=page.get_by_text(f"Job #{failed_id}", exact=True))
    expect(fail_card).to_contain_text("Search stopped")
    print("PASS Access restriction stops the worker and produces a visible failed-job explanation")

    publish = req.patch(api + f"/models/{mid}", headers=csrf, data={
        "status": "published", "visibility": "public", "consent_status": "granted", "adult_confirmed": True})
    assert publish.ok, publish.text()
    anonymous = page.context.browser.new_context()
    try:
        guest = anonymous.new_page()
        guest.goto(base + f"/#/models/{mid}")
        expect(guest.locator("#main h1")).to_have_text("Autumn Revised")
        expect(guest.locator("[data-action=duckduckgo-images]")).to_have_count(0)
        expect(guest.locator(".media-card")).to_have_count(0)
        assert guest.request.get(endpoint).status == 401
    finally:
        anonymous.close()
    print("PASS Search controls and imported images remain unavailable to an anonymous profile viewer")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser-executable")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    errors, network = [], Transport()
    with (tempfile.TemporaryDirectory() as directory, patch("modelmanager.load_environment"),
          patch.object(safe_http, "_one_request", side_effect=network)):
        app = create_app(dict(DATA_DIR=directory, TESTING=True, INCLUDE_LEGACY=False,
                              DATABASE_URL="sqlite:///" + str(Path(directory) / "test.db"), SESSION_COOKIE_SECURE=False))
        server = make_server("127.0.0.1", 0, app, threaded=True)
        base = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()

        def local(route):
            if route.request.url.startswith(base + "/"):
                route.continue_()
            else:
                errors.append("Unexpected browser request: " + route.request.url)
                route.abort()

        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=args.browser_executable)
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.set_default_timeout(10000)
                page.context.route("**/*", local)
                page.on("pageerror", lambda error: errors.append(str(error)))
                try:
                    exercise(app, page, base, network, args.screenshots)
                except Exception:
                    print(errors, page.locator("body").inner_text()[-2500:])
                    raise
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()
    assert not errors, errors
    print("PASS 320, 390 and 1280 px with no JavaScript errors or offsite browser requests")


if __name__ == "__main__":
    main()
