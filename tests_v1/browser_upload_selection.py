"""Check a model's upload selection and retry flow at phone width.

Run python tests_v1/browser_upload_selection.py --browser-executable /path/to/chromium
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


def artwork(index):
    data = io.BytesIO()
    Image.new("RGB", (128, 128), (index * 20, 100, 180)).save(data, "PNG")
    return {"name": f"study-{index}.png", "mimeType": "image/png", "buffer": data.getvalue()}


def exercise(page, base, token):
    page.goto(base)
    form = page.locator("#auth-form")
    password = secrets.token_hex(18)
    for key, value in {"token": token, "username": "upload_admin", "email": "admin@example.com",
                       "password": password, "confirm_password": password}.items():
        form.locator(f"[name={key}]").fill(value)
    form.get_by_role("button", name="Create administrator account").click()
    page.get_by_role("button", name="Create a model", exact=True).click()
    dialog = page.locator("#dialog")
    dialog.locator("[name=name]").fill("Study Collection")
    dialog.get_by_role("button", name="Create model", exact=True).click()
    expect(page.locator(".profile-info h1")).to_have_text("Study Collection")
    model_id = int(page.url.rsplit("/", 1)[-1])
    page.locator(".profile-actions [data-action=upload]").click()
    expect(dialog.locator("[name=model_id]")).to_have_value(str(model_id))

    files = [artwork(i) for i in range(10)]
    files[3]["name"] = "very-long-" * 16 + "<literal>&.png"
    dialog.locator("#upload-files").set_input_files(files)
    rows = dialog.locator("#selected-files .upload-item input")
    master = dialog.locator("#upload-all")
    clear = dialog.get_by_role("button", name="Clear selection", exact=True)
    count = dialog.locator("#upload-count")
    submit = dialog.locator("button[type=submit]")
    permission = dialog.locator("[name=rights_confirmed]")
    expect(rows).to_have_count(10)
    expect(dialog.locator("#selected-files")).to_contain_text(files[3]["name"])
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
    expect(count).to_contain_text("10 of 10 selected")
    expect(master).to_be_checked()
    rows.last.uncheck()
    expect(count).to_contain_text("9 of 10 selected")
    assert master.evaluate("el => el.indeterminate")
    master.click()
    expect(rows.last).to_be_checked()
    expect(count).to_contain_text("10 of 10 selected")
    assert not master.evaluate("el => el.indeterminate")
    print("PASS All ten files, escaped names, mobile width and mixed selection")

    clear.click()
    expect(count).to_contain_text("0 of 10 selected")
    expect(master).not_to_be_checked()
    expect(submit).to_be_disabled()
    master.check()
    assert rows.evaluate_all("items => items.every(item => item.checked)")
    master.uncheck()
    assert rows.evaluate_all("items => items.every(item => !item.checked)")
    rows.first.check()
    rows.last.check()
    expect(count).to_contain_text("2 of 10 selected")
    expect(permission).not_to_be_checked()
    assert permission.evaluate("el => el.required && !el.checkValidity()")
    permission.check()
    expect(submit).to_be_enabled()
    print("PASS Clear selection, disabled empty upload, select all and separate permission")

    # One transient rejection keeps the retry path deterministic. All successful
    # uploads still go through the real server and temporary SQLite database.
    attempts = []

    def upload(route):
        attempts.append(route.request.method)
        if len(attempts) == 2:
            route.fulfill(status=409, json={"error": "Test interruption"})
        else:
            route.continue_()

    page.route("**/api/v1/media/upload", upload)
    submit.click()
    expect(dialog.locator(".form-error")).to_contain_text("Test interruption")
    expect(submit).to_be_enabled()
    expect(count).to_contain_text("1 of")
    assert attempts == ["POST", "POST"], attempts
    assert page.request.get(base + "/api/v1/media").json()["total"] == 1
    submit.click()
    expect(dialog).to_be_hidden()
    assert attempts == ["POST"] * 3, attempts
    media = page.request.get(base + "/api/v1/media").json()
    assert media["total"] == 2, media
    assert {row["title"] for row in media["items"]} == {files[0]["name"], files[-1]["name"]}
    for row in media["items"]:
        assert row["model_id"] == model_id and row["rights_confirmed"] and row["visibility"] == "private"
    print("PASS Only checked files uploaded to the model and retry skipped the earlier success")

    page.unroute("**/api/v1/media/upload", upload)
    page.get_by_role("button", name="Upload media", exact=True).first.click()
    expect(dialog.locator("[name=model_id]")).to_have_value(str(model_id))
    expect(submit).to_be_disabled()
    with tempfile.TemporaryDirectory(prefix="mm-folder-") as root:
        nested = Path(root) / "sets"
        nested.mkdir()
        (Path(root) / "ignore.txt").write_text("Unrelated document")
        for i in range(102):
            (nested / f"sample-{i:03d}.PNG").write_bytes(files[i % 10]["buffer"])
        with page.expect_file_chooser() as picker:
            dialog.locator("#choose-folder").click()
        picker.value.set_files(root)
        expect(count).to_contain_text("102 of 102 selected")
        expect(rows).to_have_count(100)
        expect(dialog.locator("#upload-status")).to_contain_text("Skipped 1")
        expect(dialog.locator("#upload-list")).to_contain_text("sets/")
        clear.click()
        rows.first.check()
        dialog.locator("[name=title]").fill("Only the first file")
        dialog.locator("#upload-next").click()
        expect(rows).to_have_count(2)
        expect(count).to_contain_text("1 of 102 selected")
        master.click()
        expect(count).to_contain_text("102 of 102 selected")
        dialog.locator("#upload-prev").click()
        assert rows.evaluate_all("items => items.every(item => item.checked)")
        print("PASS Folder with subfolder, skipped document and Select all across pages")

        def limited(route):
            attempts.append("limited")
            route.fulfill(status=429, json={"error": "Slow down"})

        page.route("**/api/v1/media/upload", limited)
        permission.check()
        submit.click()
        expect(dialog.locator(".form-error")).to_contain_text("Slow down")
        expect(count).to_contain_text("102 of 102 selected")
        assert attempts.count("limited") == 1
        page.unroute("**/api/v1/media/upload", limited)
        clear.click()
        dialog.locator("#upload-next").click()
        rows.last.check()
        expected_name = dialog.locator(".upload-item bdi").last.inner_text().split("/")[-1]
        expect(dialog.locator("[name=title]")).to_have_value("")
        # The folder deliberately reuses the ten initial images. Exercise
        # saving another copy under the nested file's title.
        skip = dialog.locator("[name=skip_existing]")
        expect(skip).to_be_checked()
        skip.uncheck()
        submit.click()
        expect(dialog).to_be_hidden()
        media = page.request.get(base + "/api/v1/media").json()
        saved = [row for row in media["items"] if row["title"] == expected_name]
        assert media["total"] == 3 and len(saved) == 1 and saved[0]["model_id"] == model_id
        print("PASS Rate limit paused the batch and retry sent only the checked nested file")

    page.get_by_role("button", name="Upload media", exact=True).first.click()
    dialog.locator("#upload-zone").evaluate("""zone => {
        const drop = new DataTransfer();
        for (const ext of ['jpg', 'mp4']) {
            drop.items.add(new File(['abc'], 'dropped.' + ext));
        }
        zone.dispatchEvent(new DragEvent('drop', {dataTransfer: drop, bubbles: true, cancelable: true}));
    }""")
    expect(count).to_contain_text("2 of 2 selected")
    expect(permission).not_to_be_checked()
    permission.check()
    with page.expect_file_chooser() as picker:
        dialog.locator("#choose-files").click()
    picker.value.set_files(files[:1])
    expect(count).to_contain_text("1 of 1 selected")
    expect(permission).not_to_be_checked()
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog.locator("#upload-fields")).to_have_count(0)
    assert page.request.get(base + "/api/v1/media").json()["total"] == 3
    print("PASS Drag and drop, batch replacement, permission reset and cancellation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    args = parser.parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory(prefix="mm-upload-") as folder, \
            patch("modelmanager.load_environment"), sync_playwright() as playwright:
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": f"sqlite:///{folder}/upload.sqlite3",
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
                exercise(page, f"http://127.0.0.1:{server.server_port}", token)
                assert not errors, errors
            finally:
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()


if __name__ == "__main__":
    main()
