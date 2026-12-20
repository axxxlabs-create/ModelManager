"""Exercise the Facebook dialogs, queue, worker and private library in Chromium.

Run python tests_v1/browser_facebook.py --browser-executable /path/to/chromium
The loopback server uses a fresh temporary SQLite database. External HTTP
responses are synthetic, including both permitted and denied robots rules.
"""
import argparse
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import secrets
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
from modelmanager.models import Job, Model

SOURCE = "https://www.facebook.com/studio.example"
CDN = "https://scontent.example.fbcdn.net"
PRIVATE = "synthetic-expiring-value"
DIRECT = [f"{CDN}/photo.png?sig={PRIVATE}", "https://images.example.fbsbx.com/second.png"]


def png(color):
    buffer = BytesIO()
    Image.new("RGB", (128, 128), color).save(buffer, "PNG")
    return buffer.getvalue()


def example_zip():
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("media/one.png", png("red"))
        archive.writestr("media/duplicate.png", png("red"))
    return {"name": "studio.zip", "mimeType": "application/zip", "buffer": buffer.getvalue()}


def snapshot(embedded=False):
    body = (f"Snapshot-Content-Location: {SOURCE}\r\nMIME-Version: 1.0\r\n"
            'Content-Type: multipart/related; boundary="demo"\r\n\r\n'
            f"--demo\r\nContent-Type: text/html\r\nContent-Location: {SOURCE}\r\n\r\n"
            f'<img src="{DIRECT[0]}">\r\n').encode()
    if embedded:
        body += (f"--demo\r\nContent-Type: image/png\r\nContent-Location: {DIRECT[0]}\r\n"
                 "Content-Transfer-Encoding: binary\r\n\r\n").encode() + png("purple") + b"\r\n"
    return {"name": "studio.mhtml", "mimeType": "multipart/related", "buffer": body + b"--demo--\r\n"}


def provider(url, method, headers, body, max_bytes, timeout):
    assert method == "GET" and body is None
    assert not {"authorization", "cookie"}.intersection(k.lower() for k in headers)
    if url.endswith("/robots.txt"):
        return safe_http.Response(200, {}, b"User-agent: *\nDisallow: /blocked.user", url)
    if url == SOURCE:
        html = f'<meta property="og:image" content="{CDN}/profile.png">'
        return safe_http.Response(200, {"content-type": "text/html"}, html.encode(), url)
    if url == CDN + "/expired.png":
        return safe_http.Response(403, {}, b"", url)
    color = {CDN + "/profile.png": "green", DIRECT[0]: "blue", DIRECT[1]: "orange"}[url]
    return safe_http.Response(200, {"content-type": "image/png"}, png(color), url)


def layout(page, name, screenshots):
    for width in (320, 390, 540, 960, 1200):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
        controls = page.locator("#dialog[open], #fb-fields, .fb-confirm, .fb-job, .job-card, .job-footer, .profile-banner, .integration-card:first-child")
        assert controls.evaluate_all("nodes => nodes.every(el => el.scrollWidth <= el.clientWidth)"), (name, width)
        if screenshots and width in (390, 1200):
            page.screenshot(path=str(screenshots / f"facebook-{name}-{width}.png"), animations="disabled")
    page.set_viewport_size({"width": 390, "height": 844})


def seed(app, req, api):
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    response = req.post(api + "/setup", data={"username": "studio_admin", "password": secrets.token_hex(16),
                                               "token": token},
                        headers={"X-CSRF-Token": req.get(api + "/session").json()["csrf"]})
    assert response.ok, response.text()
    response = req.post(api + "/models", data={"name": "Studio Arc", "links": [
        {"label": "Facebook", "url": SOURCE}, {"label": "Other", "url": "https://example.org"}]},
        headers={"X-CSRF-Token": response.json()["csrf"]})
    assert response.ok, response.text()
    target = response.json()
    # Place the destination beyond the initial 50 choices, including on fast machines.
    with app.extensions["mm_session"].begin() as db:
        for i in range(52):
            db.add(Model(owner_id=target["owner_id"], name=f"Recent {i}", slug=f"recent-{i}",
                         updated_at=target["updated_at"] + i + 1))
    first = req.get(api + "/review/targets").json()
    assert first["more"] and target["id"] not in {row["id"] for row in first["items"]}
    return target["id"]


def exercise(app, base, page, screenshots):
    api, req = base + "/api/v1", page.request
    mid = seed(app, req, api)
    action = page.locator("[data-action=facebook-bulk]")
    form = page.locator("#dialog-form")
    picker = form.locator("[name=model_id]")
    rights = form.locator("[name=rights_confirmed]")

    def open_dialog(route, label):
        page.goto(base + "/#/" + route)
        expect(action).to_be_visible()
        layout(page, label, screenshots)
        action.click()
        expect(form.get_by_role("radio", name="Saved file")).to_be_checked()
        expect(rights).not_to_be_checked()
        assert not form.evaluate("form => form.checkValidity()")

    def find_model():
        expect(picker.locator(f'option[value="{mid}"]')).to_have_count(0)
        form.locator("[name=query]").fill("Arc")
        expect(picker.locator(f'option[value="{mid}"]')).to_have_count(1)
        picker.select_option(str(mid))

    def submit(suffix, count=1):
        rights.check()
        with page.expect_response(api + "/imports/facebook" + suffix) as response:
            form.locator("button[type=submit]").click()
        assert response.value.status == 202, response.value.text()
        batch = response.value.json()["jobs"]
        assert len(batch) == count and all(job["facebook"]["model_id"] == mid for job in batch)
        expect(card(batch[0]).locator(".fb-job")).to_be_visible()
        for _ in batch:
            assert jobs.run_once(app)
        assert not jobs.run_once(app)
        page.locator("[data-action=refresh-jobs]").click()
        return req.get(api + "/jobs").json()["items"][:count]

    def card(job):
        return page.locator(".job-card").filter(has=page.get_by_text(f"Job #{job['id']}", exact=True))

    def recover(job):
        expect(card(job).locator("[data-action=retry-job], details")).to_have_count(0)
        card(job).get_by_role("button", name="Import saved file").click()
        expect(form.get_by_role("radio", name="Saved file")).to_be_checked()
        expect(picker).to_have_value(str(mid))
        expect(rights).not_to_be_checked()
        expect(form.locator("[name=file]")).to_have_value("")
        expect(form).to_contain_text("Links alone")

    open_dialog(f"models/{mid}", "model")
    expect(picker).to_have_value(str(mid))
    form.get_by_role("radio", name="Public sources").check()
    expect(form.locator("[data-fb-link]")).to_have_count(1)
    form.locator("[data-fb-link]").click()
    sources = form.locator("[name=sources]")
    expect(sources).to_have_value(SOURCE)
    sources.fill(SOURCE + "\n@blocked.user")
    expect(form).to_contain_text("express permission")
    layout(page, "public", screenshots)
    denied, allowed = submit("", count=2)
    assert allowed["status"] == "succeeded" and allowed["result"]["pages"] == 1
    assert denied["status"] == "failed" and "robots" in denied["error"]
    expect(card(allowed)).to_contain_text("1 saved")
    recover(denied)
    print("PASS Profile beyond first 50, saved link, two-source queue, permitted photo and robots denial")

    form.locator("[name=file]").set_input_files(snapshot())
    empty, = submit("/archive")
    assert empty["status"] == "failed"
    expect(card(empty).locator(".fb-archive-stats")).to_contain_text("0 embedded")
    expect(card(empty).get_by_role("button", name="Import saved file")).to_be_visible()
    layout(page, "recovery", screenshots)
    print("PASS Blocked profile opens a fresh saved-file dialog and a links-only page shows diagnostics")

    # Historical records predate archive counters. Recover one without copying permission or files.
    with app.extensions["mm_session"].begin() as db:
        old = db.get(Job, empty["id"])
        old.result = json.dumps({"created": 0, "failed": 0, "skipped": 0,
                                 "warnings": ["Skipped a resource without Chrome base64 encoding."]})
        old.error = "No matching embedded media found. Try a media-only ZIP or upload the files directly."
        db.get(Job, denied["id"]).error = "Facebook returned an unreadable robots policy."
    page.locator("[data-action=refresh-jobs]").click()
    expect(card(empty)).to_contain_text("Try the original saved page again")
    expect(card(denied).get_by_role("button", name="Retry")).to_be_visible()
    with app.extensions["mm_session"].begin() as db:
        db.get(Job, denied["id"]).error = "Facebook's robots policy does not permit this request. Use an authorized export."
    recover(empty)
    form.locator("[name=file]").set_input_files(snapshot(embedded=True))
    saved, = submit("/archive")
    assert saved["status"] == "succeeded" and saved["result"]["created"] == 1
    expect(card(saved).locator(".fb-archive-stats")).to_contain_text("1 embedded")
    expect(card(saved)).to_contain_text("1 saved")
    expect(card(denied).get_by_role("button", name="Import saved file")).to_be_visible()
    print("PASS Older failed archive can be resubmitted with binary media for the same model")

    open_dialog("integrations", "integrations")
    find_model()
    form.locator("[name=file]").set_input_files(example_zip())
    layout(page, "archive", screenshots)
    archive, = submit("/archive")
    assert archive["status"] == "succeeded" and archive["result"]["created"] == 1
    expect(card(archive)).to_contain_text("1 skipped")
    print("PASS Search beyond first 50, ZIP import and duplicate count")

    open_dialog("imports", "imports")
    find_model()
    rights.check()
    form.get_by_role("radio", name="Direct links").check()
    expect(rights).not_to_be_checked()
    expect(form.locator("[name=max_pages]")).to_be_disabled()
    form.locator("[name=links]").fill("\n".join(DIRECT))
    form.locator("[name=kind]").select_option("image")
    layout(page, "direct", screenshots)
    direct, = submit("/direct")
    assert direct["status"] == "succeeded" and direct["result"]["created"] == 2
    expect(card(direct)).to_contain_text("2 saved")
    assert PRIVATE not in page.content() and PRIVATE not in req.get(api + "/jobs").text()
    media = req.get(api + "/media").json()
    assert media["total"] == 5
    assert all(row["visibility"] == "private" and row["model_id"] == mid and
               row["source_platform"] == "facebook" for row in media["items"])
    print("PASS Two direct downloads, private model assignment and temporary link redaction")
    with page.expect_download() as download:
        card(direct).get_by_role("link", name="Download ZIP").click()
    assert download.value.suggested_filename == f"Facebook-model-{mid}-job-{direct['id']}.zip"
    with ZipFile(download.value.path()) as bundle:
        assert bundle.testzip() is None and len(bundle.namelist()) == 2
    print("PASS Private batch download contains both normalized files")

    open_dialog(f"models/{mid}", "model")
    form.get_by_role("radio", name="Direct links").check()
    form.locator("[name=links]").fill(CDN + "/expired.png")
    failed, = submit("/direct")
    assert failed["status"] == "failed"
    expect(card(failed)).to_contain_text("fresh direct links")
    expect(card(failed).locator("[data-action=retry-job]")).to_have_count(0)
    layout(page, "jobs", screenshots)
    print("PASS Expired links require resubmission and all three modes fit five viewport widths")

    with app.extensions["mm_session"].begin() as db:
        db.get(Model, mid).consent_status = "revoked"
    page.locator("[data-action=refresh-jobs]").click()
    expect(card(denied)).to_contain_text("no longer available")
    expect(card(empty).locator("[data-action=facebook-bulk]")).to_have_count(0)
    expect(card(saved).get_by_role("link", name="Download ZIP")).to_have_count(0)
    print("PASS A revoked destination loses its saved-file action")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    # Do not load an installed project's .env, keys, or provider settings.
    isolated = {k: v for k, v in os.environ.items() if not k.startswith(("MM_", "IMAGESPIDER_"))}
    with (tempfile.TemporaryDirectory(prefix="mm-facebook-ui-") as folder,
          patch.dict(os.environ, isolated, clear=True), patch("modelmanager.load_environment"),
          patch.object(safe_http, "_one_request", provider)):
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": "sqlite:///" + str(Path(folder) / "test.db"),
                          "TESTING": True, "INCLUDE_LEGACY": False})
        server = make_server("127.0.0.1", 0, app, threaded=True)
        Thread(target=server.serve_forever, daemon=True).start()
        errors = []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, executable_path=args.browser_executable)
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.set_default_timeout(7000)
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
