"""Re-select a partial folder and test safe retry and rejection handling on mobile."""
from collections import Counter
import io
from pathlib import Path
import secrets
import tempfile
import time

from PIL import Image
from playwright.sync_api import expect
from browser_upload_recovery import main


def picture(index):
    # Tiny unique PNGs with transparency, deliberately named .jpg.
    stream = io.BytesIO()
    Image.new("RGBA", (20, 20), (index, 100, 120, 128)).save(stream, "PNG")
    return stream.getvalue()


def exercise(page, base, token):
    api = base + "/api/v1"
    endpoint = api + "/media/upload"
    req = page.request
    setup = req.post(api + "/setup", data={"username": "bulk_admin", "token": token,
                     "password": secrets.token_hex(18)},
                     headers={"X-CSRF-Token": req.get(api + "/session").json()["csrf"]})
    headers = {"X-CSRF-Token": setup.json()["csrf"]}
    mid = req.post(api + "/models", data={"name": "Test Collection"}, headers=headers).json()["id"]
    page.goto(f"{base}/#/models/{mid}")
    dialog = page.locator("#dialog")
    status = dialog.locator("#upload-status")
    submit = dialog.locator("button[type=submit]")
    rights = dialog.locator("[name=rights_confirmed]")
    skip = dialog.locator("[name=skip_existing]")

    with tempfile.TemporaryDirectory(prefix="mm-bulk-") as folder:
        root = Path(folder) / "Mixed folder"
        root.mkdir()
        for i in range(160):
            name = f"photo-{i:03}.jpg"
            image = picture(i)
            assert len(image) < 284
            (root / name).write_bytes(image)
            if i < 74:
                # Simulate records from the old uploader with fresh, unrelated IDs.
                reply = req.post(endpoint, multipart={
                    "file": {"name": name, "mimeType": "image/jpeg", "buffer": image},
                    "model_id": str(mid), "rights_confirmed": "1"
                }, headers={**headers, "X-Upload-ID": secrets.token_hex(16)})
                assert reply.status == 201
        for i in range(43):
            raw = b'<html><body>PRIVATE</body></html>'.ljust(284 if i % 2 else 604 * 1024)
            (root / f"page-{i:03}.jpg").write_bytes(raw)
        for i in range(3):
            (root / f"🩷 <b>broken-{i}..jpg").write_bytes(b"\xff\xd8\xff\xe0PRIVATE")
        page.locator(".profile-actions [data-action=upload]").click()
        dialog.locator("#upload-folder").set_input_files(root)
        expect(dialog.locator("#upload-count")).to_contain_text("206 of 206")
        expect(skip).to_be_checked()
        rights.check()
        sent = []
        page.on("response", lambda r: sent.append(r.status) if r.url == endpoint else None)
        submit.click()
        expect(status).to_contain_text("86 uploaded · 74 already saved · 46 skipped", timeout=60000)
        assert Counter(sent) == {200: 74, 201: 86, 415: 3}, Counter(sent)
        expect(submit).to_be_disabled()
        expect(submit).to_be_hidden()
        assert req.get(api + "/media?model_id=" + str(mid)).json()["total"] == 160
        dialog.locator("#upload-results summary").click()
        expect(dialog.locator("#upload-results li")).to_have_count(50)
        expect(dialog.locator("#upload-results li").first).to_contain_text("Skipped")
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
        with page.expect_download() as download:
            dialog.locator("#upload-report").click()
        report = download.value.path().read_text()
        assert report.count("Skipped ·") == 46 and report.count("Already saved (#") == 74
        assert "PRIVATE" not in report and "HTML page" in report and "JPEG" in report
        assert "🩷 <b>broken" in report and not dialog.locator("#upload-results b").count()
        dialog.locator("#upload-view").click()
        expect(dialog).to_be_hidden()
        print("PASS Mixed folder of 206, 74 existing items, 86 new, 46 skipped and full text report")

    def choose(files):
        page.get_by_role("button", name="Upload media", exact=True).first.click()
        expect(dialog.locator("[name=model_id]")).to_have_value(str(mid))
        dialog.locator("#upload-files").set_input_files([
            {"name": name, "mimeType": "image/jpeg", "buffer": raw} for name, raw in files])
        rights.check()

    attempts = []

    def throttle(route):
        attempts.append((route.request.headers["x-upload-id"], time.monotonic()))
        if len(attempts) == 1:
            route.fulfill(status=429, headers={"Retry-After": "1"}, json={"error": "Rate limited"})
        else:
            route.continue_()

    page.route(endpoint, throttle)
    choose([("first.jpg", picture(190)), ("next.jpg", picture(191))])
    submit.click()
    expect(status).to_contain_text("Resuming in")
    expect(dialog).to_be_hidden(timeout=10000)
    assert len(attempts) == 3 and attempts[0][0] == attempts[1][0] != attempts[2][0]
    assert attempts[1][1] - attempts[0][1] >= 0.95
    assert req.get(api + "/media").json()["total"] == 162
    print("PASS Timed 429 waits, retries with the same ID and finishes the batch")
    page.unroute(endpoint, throttle)

    def limited(route):
        attempts.append(route.request.headers["x-upload-id"])
        route.fulfill(status=429, json={"error": "Rate limited", "retry_after": 2})

    attempts.clear()
    page.route(endpoint, limited)
    choose([("bad.jpg", b'{"error":"PRIVATE"}'), ("pending.jpg", picture(200))])
    submit.click()
    expect(status).to_contain_text("Resuming in")
    dialog.locator("#upload-pause").click()
    expect(status).to_contain_text("1 still selected")
    expect(dialog.locator("#upload-count")).to_contain_text("1 of 1 selected")
    expect(dialog.locator(".upload-item bdi")).to_have_text("pending.jpg")
    expect(rights).to_be_checked()
    assert len(attempts) == 1
    submit.click()
    expect(dialog.locator(".form-error")).to_contain_text("Rate limited", timeout=10000)
    assert len(attempts) == 3 and len(set(attempts)) == 1
    expect(status).to_contain_text("1 skipped")
    page.unroute(endpoint, limited)
    submit.click()
    expect(status).to_contain_text("1 uploaded · 0 already saved · 1 skipped")
    expect(dialog.locator("#upload-view")).to_be_visible()
    dialog.locator("#upload-view").click()
    print("PASS Manual pause, bounded cooldown, retry of pending files only and cumulative totals")

    attempts.clear()
    page.route(endpoint, limited)
    choose([("stop.jpg", picture(201))])
    submit.click()
    expect(status).to_contain_text("Resuming in")
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog).to_be_hidden()
    page.wait_for_timeout(2200)
    assert len(attempts) == 1
    assert req.get(api + "/media").json()["total"] == 163
    print("PASS Closing the dialog cancels the scheduled request")


if __name__ == "__main__":
    main(exercise)
