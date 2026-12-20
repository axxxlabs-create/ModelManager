"""Exercise an interrupted multi-file upload at phone width with temporary SQLite.

Run python tests_v1/browser_upload_recovery.py --browser-executable /path/to/chromium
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
from modelmanager import create_app


def artwork(index, name):
    kind = {".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[Path(name).suffix]
    data = io.BytesIO()
    Image.new("RGB", (128, 128), (index * 20, 100, 180)).save(data, kind)
    return {"name": name, "mimeType": "image/" + kind.lower(), "buffer": data.getvalue()}


def exercise(page, base, token):
    api = base + "/api/v1"
    request = page.request
    setup = request.post(api + "/setup", data={"username": "upload_admin", "token": token,
                                              "password": secrets.token_hex(18)},
                         headers={"X-CSRF-Token": request.get(api + "/session").json()["csrf"]})
    assert setup.ok, setup.status
    profile = request.post(api + "/models", data={"name": "Study Collection"},
                           headers={"X-CSRF-Token": setup.json()["csrf"]})
    assert profile.ok, profile.status
    model_id = profile.json()["id"]
    page.goto(f"{base}/#/models/{model_id}")
    page.locator(".profile-actions [data-action=upload]").click()
    dialog = page.locator("#dialog")
    names = ["first.jpg", "70456.jpg", "70453.jpg", "70449.jpg", "70405.webp", "70399.png",
             "70398.jpg", "70376.jpg", "70379.jpg", "70374.jpg", "70371.png"]
    files = [artwork(i, name) for i, name in enumerate(names)]
    dialog.locator("#upload-files").set_input_files(files)
    permission = dialog.locator("[name=rights_confirmed]")
    permission.check()
    submit = dialog.locator("button[type=submit]")

    # Allow one real upload. Simulate a lost connection on the second POST
    # and any subsequent requests, including reachability probes.
    attempts = 0
    offline = False

    def interrupt(route):
        nonlocal attempts, offline
        if route.request.url == api + "/media/upload" and route.request.method == "POST":
            attempts += 1
            if attempts == 2:
                offline = True
        if offline:
            route.abort("connectionrefused")
        else:
            route.continue_()

    page.route(base + "/**", interrupt)
    submit.click()
    expect(dialog.locator(".form-error")).to_be_visible(timeout=15000)
    expect(submit).to_be_enabled()
    assert attempts == 2, f"Expected a pause after POST 2, saw {attempts} POSTs"
    expect(dialog.locator(".upload-item bdi")).to_have_text(names[1:])
    expect(dialog.locator(".upload-item input:checked")).to_have_count(len(names) - 1)
    expect(dialog.locator("[name=model_id]")).to_have_value(str(model_id))
    expect(permission).to_be_checked()
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
    # APIRequestContext bypasses page routing, so we can inspect the committed row.
    saved = request.get(api + "/media").json()
    assert saved["total"] == 1 and saved["items"][0]["title"] == names[0]
    print("PASS One interrupted POST paused the batch and preserved ten checked files")

    offline = False
    submit.click()
    expect(dialog).to_be_hidden(timeout=15000)
    assert attempts == len(files) + 1, attempts
    media = request.get(api + "/media").json()
    assert media["total"] == len(names)
    assert {row["title"] for row in media["items"]} == set(names)
    assert any(row["id"] == saved["items"][0]["id"] for row in media["items"])
    for row in media["items"]:
        assert row["model_id"] == model_id and row["rights_confirmed"] and row["visibility"] == "private"
    print("PASS Retry completed JPEG, PNG and WebP uploads without replaying the earlier success")
    page.unroute(base + "/**", interrupt)

    def choose(batch):
        page.get_by_role("button", name="Upload media", exact=True).first.click()
        expect(dialog.locator("[name=model_id]")).to_have_value(str(model_id))
        dialog.locator("#upload-files").set_input_files(batch)
        permission.check()

    upload_url = api + "/media/upload"
    health_url = api + "/health*"
    upload_ids, committed, probes = [], [], []

    def check_health(route):
        probes.append(route.request.method)
        route.continue_()

    def lose_response(route):
        upload_ids.append(route.request.headers.get("x-upload-id"))
        if len(upload_ids) == 1:
            # Let SQLite commit before dropping only the response to the browser.
            result = route.fetch()
            assert result.ok, result.status
            committed.append(result.json()["id"])
            route.abort("connectionreset")
        else:
            route.continue_()

    page.route(health_url, check_health)
    page.route(upload_url, lose_response)
    choose([artwork(11, "lost-reply.jpg")])
    submit.click()
    expect(dialog).to_be_hidden(timeout=15000)
    assert probes == ["GET"], probes
    assert len(upload_ids) == 2 and upload_ids[0] and upload_ids[0] == upload_ids[1]
    media = request.get(api + "/media").json()
    assert media["total"] == len(names) + 1
    assert [row["id"] for row in media["items"] if row["title"] == "lost-reply.jpg"] == committed
    print("PASS A lost success response triggered one automatic retry and kept the original row")
    page.unroute(upload_url, lose_response)

    def failed_transfer(route):
        upload_ids.append(route.request.headers.get("x-upload-id"))
        route.abort("connectionreset")

    # The web server answers health checks, but every upload is interrupted.
    upload_ids.clear()
    probes.clear()
    page.route(upload_url, failed_transfer)
    choose([artwork(11, "interrupted.png"), artwork(12, "queued.webp")])
    submit.click()
    error = dialog.locator(".form-error")
    expect(error).to_be_visible(timeout=15000)
    expect(submit).to_be_enabled()
    assert probes and all(method == "GET" for method in probes)
    assert len(upload_ids) == 2 and upload_ids[0] and upload_ids[0] == upload_ids[1]
    expect(dialog.locator(".upload-item input:checked")).to_have_count(2)
    print("PASS Repeated transport failure stopped after one automatic retry")
    page.unroute(health_url, check_health)

    # A pre-upgrade server may answer /health without supporting replay.
    def old_server(route):
        route.fulfill(json={"status": "ok", "version": "1.3.0"})

    page.route(health_url, old_server)
    upload_ids.clear()
    submit.click()
    expect(error).to_be_visible(timeout=15000)
    expect(submit).to_be_enabled()
    assert len(upload_ids) == 1, upload_ids
    expect(dialog.locator(".upload-item input:checked")).to_have_count(2)
    print("PASS A server without upload retry support did not trigger an automatic replay")
    page.unroute(health_url, old_server)
    page.unroute(upload_url, failed_transfer)

    def unavailable(route):
        upload_ids.append(route.request.headers.get("x-upload-id"))
        route.fulfill(status=503, content_type="text/html", body="<h1>Proxy test response</h1>")

    upload_ids.clear()
    page.route(upload_url, unavailable)
    submit.click()
    expect(error).to_contain_text("503")
    expect(error).not_to_contain_text("Proxy test response")
    expect(submit).to_be_enabled()
    assert len(upload_ids) == 1, upload_ids
    expect(dialog.locator(".upload-item input:checked")).to_have_count(2)
    assert request.get(api + "/media").json()["total"] == len(names) + 1
    print("PASS An HTML 503 response paused immediately with the HTTP status")

    page.unroute(upload_url, unavailable)
    # The OS can revoke a picker handle while the server stays available.
    # Remove only a synthetic file in a private, temporary test directory.
    with tempfile.TemporaryDirectory(prefix="mm-picker-") as folder:
        sample = Path(folder) / "unavailable.jpg"
        sample.write_bytes(files[0]["buffer"])
        dialog.locator("#upload-files").set_input_files(sample)
        permission.check()
        sample.unlink()
        submit.click()
        expect(error).to_contain_text("cannot read this file", timeout=15000)
        expect(dialog.locator(".upload-item input:checked")).to_have_count(1)
        assert request.get(api + "/health").json()["status"] == "ok"
        assert request.get(api + "/media").json()["total"] == len(names) + 1
    print("PASS A vanished local file was distinguished from an offline service")


def main(run=exercise):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    args = parser.parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory(prefix="mm-recovery-") as folder, \
            patch("modelmanager.load_environment"), sync_playwright() as playwright:
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": f"sqlite:///{folder}/recovery.sqlite3",
                          "TESTING": True, "INCLUDE_LEGACY": False, "SESSION_COOKIE_SECURE": False,
                          "SECRET_KEY": secrets.token_hex(32)})
        token = (Path(folder) / "setup-token.txt").read_text().strip()
        server = make_server("127.0.0.1", 0, app, threaded=True)
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(executable_path=args.browser_executable,
                                                 args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.set_default_timeout(10000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                run(page, f"http://127.0.0.1:{server.server_port}", token)
                assert not errors, errors
            finally:
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()


if __name__ == "__main__":
    main()
