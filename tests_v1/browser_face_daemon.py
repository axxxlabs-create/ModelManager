"""Test the background comparison controls on a temporary local server.

Uses solid colors, simulated heartbeat and test vectors. No model files needed.
Run python tests_v1/browser_face_daemon.py --browser-executable /path/to/chromium
"""
import argparse
import io
import json
import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
from threading import Event, Thread
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app
from modelmanager.db import set_setting
from modelmanager.face_daemon import HEARTBEAT, scan_batch
from modelmanager.models import Media, now


def artwork(number):
    image = io.BytesIO()
    Image.new("RGB", (192, 128), (140, 100, number * 50)).save(image, "PNG")
    return {"buffer": image.getvalue(), "name": f"Color {number}.png", "mimeType": "image/png"}


def exercise(page, base, token, factory, shots):
    api = base + "/api/v1"
    request = page.request
    setup = request.post(api + "/setup", data={"username": "face_admin", "token": token,
                                              "password": secrets.token_hex(18)},
                         headers={"X-CSRF-Token": request.get(api + "/session").json()["csrf"]})
    assert setup.ok, setup.status
    headers = {"X-CSRF-Token": setup.json()["csrf"]}
    profile = request.post(api + "/models", data={
        "name": "Synthetic Example", "biometric_consent": True, "consent_status": "granted",
        "adult_confirmed": True, "consent_note": "Generated colors for interface testing."
    }, headers=headers)
    assert profile.ok, profile.status
    mid = profile.json()["id"]
    profile_url = f"{base}/#/models/{mid}"
    page.goto(profile_url)
    enroll = page.locator('[data-action=face-enroll]')
    compare = page.locator('[data-action=face-check]')
    expect(enroll).to_be_enabled()
    expect(compare).to_be_disabled()
    page.locator('.profile-actions [data-action=upload]').click()
    modal = page.locator('#dialog')
    consent = modal.locator('[name=biometric_consent]')
    files = modal.locator('#upload-files')
    submit = modal.locator('button[type=submit]')
    picker = modal.locator('[name=model_id]')
    expect(consent).to_be_hidden()
    files.set_input_files([artwork(1), {"name": "Video.mp4", "mimeType": "video/mp4", "buffer": b""}])
    expect(consent).to_be_hidden()
    files.set_input_files([artwork(1), artwork(2)])
    expect(consent).to_be_visible()
    expect(consent).not_to_be_checked()
    consent.check()
    picker.select_option("")
    expect(consent).to_be_hidden()
    picker.select_option(str(mid))
    expect(consent).not_to_be_checked()
    consent.check()
    modal.locator('#upload-list input').first.uncheck()
    expect(consent).not_to_be_checked()
    consent.check()
    files.set_input_files([artwork(1), artwork(2)])
    expect(consent).not_to_be_checked()
    consent.check()
    modal.locator('[name=rights_confirmed]').check()
    submit.click()
    expect(modal).to_be_hidden()
    rows = request.get(api + f"/media?model_id={mid}").json()["items"]
    assert len(rows) == 2 and all(x["biometric_consent"] for x in rows)
    print("PASS Upload requires separate opt-in and resets on model, selection or file changes")

    page.goto(profile_url)
    enroll.click()
    select = modal.locator('[name=media_id]')
    expect(select.locator('option')).to_have_count(2)
    select.select_option(str(rows[1]["id"]))
    expect(modal.locator('#face-preview')).to_have_attribute("src", f"/api/v1/media/{rows[1]['id']}/thumbnail")
    modal.locator('[name=consent_note]').fill('Synthetic test data for enrollment controls.')
    assert modal.evaluate("el => el.scrollWidth <= el.clientWidth")
    submit.click()
    expect(compare).to_be_enabled()
    reference = page.locator(f'.chips a[href="#/media/{rows[1]["id"]}"]')
    expect(reference).to_be_visible()
    compare.click()
    expect(modal.locator('[data-select-media]')).to_have_count(1)
    expect(modal.locator('[data-select-media]')).to_have_attribute('data-select-media', str(rows[0]["id"]))
    modal.get_by_role("button", name="Cancel").click()
    print("PASS Enrollment preview, reference link and exclusion from manual comparisons")

    settings = base + "/#/admin/settings"
    page.goto(settings)
    service = page.locator('#face-service')
    signal = service.locator('.face-state')
    refresh = page.get_by_role("button", name="Refresh face service")
    toggle = service.locator('[data-action=face-toggle]')
    retry = service.locator('[data-action=face-retry]')
    expect(service).to_contain_text("bash mm.sh faces start")
    expect(toggle).to_be_hidden()
    expect(service.locator("dd")).to_have_text(["1", "1", "0", "0", "0"])
    name = page.locator('#settings-form [name=site_name]')
    name.fill("Unsaved title")
    with factory.begin() as db:
        db.get(Media, rows[0]["id"]).review_state = "face_error"
        set_setting(db, HEARTBEAT, json.dumps({"heartbeat": now(), "state": "idle", "interval": 15,
                                                "last_error": "<b>literal</b>"}))
    refresh.click()
    expect(signal).to_contain_text("Running")
    expect(service.locator('.notice')).to_have_text("<b>literal</b>")
    expect(service.locator(".notice b")).to_have_count(0)
    expect(service.locator("dd")).to_have_text(["1", "0", "0", "0", "1"])
    toggle.click()
    expect(signal).to_contain_text("Paused")
    expect(name).to_have_value("Unsaved title")
    assert request.get(api + "/face-daemon").json()["paused"] is True
    print("PASS Stopped, running and paused states, escaped errors and unsaved settings preserved")
    page.goto(f"{base}/#/media/{rows[0]['id']}")
    expect(page.get_by_text("Check this image and the enrolled references.", exact=False)).to_be_visible()
    page.goto(settings)
    expect(toggle).to_have_text("Resume checks")
    retry.click()
    expect(retry).to_be_hidden()
    expect(service.locator("dd")).to_have_text(["1", "1", "0", "0", "0"])
    toggle.click()
    expect(signal).to_contain_text("Running")
    assert request.get(api + "/face-daemon").json()["paused"] is False

    class Engine:
        def current(self):
            return True

        def vector(self, media):
            return (1., 0.)

    with factory.begin() as db:
        set_setting(db, HEARTBEAT, json.dumps({"heartbeat": now(), "state": "idle", "interval": 15}))
    with patch("modelmanager.faces.cosine", return_value=0.6):
        scan_batch(factory, Engine(), Event())
    refresh.click()
    expect(service.locator("dd")).to_have_text(["1", "0", "1", "0", "0"])
    for width in (320, 390, 1440):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), width
        assert service.evaluate('el => el.scrollWidth <= el.clientWidth'), width
        if shots:
            service.locator('xpath=ancestor::section[1]').screenshot(path=str(shots / f"faces-{width}.png"))
    service.get_by_role("link", name="View comparisons").click()
    expect(page.get_by_text("Cosine similarity 0.600", exact=True)).to_be_visible()
    print("PASS Retry, resume, completed score, inbox link and 320/390/1440px widths")

    page.goto(profile_url)
    reference.click()
    page.locator('[data-action=edit-media]').click()
    expect(consent).to_be_checked()
    picker.select_option("")
    expect(consent).to_be_hidden()
    picker.select_option(str(mid))
    expect(consent).not_to_be_checked()
    submit.click()
    expect(modal).to_be_hidden()
    page.goto(settings)
    expect(service.locator("dd")).to_have_text(["0", "0", "0", "0", "0"])
    print("PASS Changing the model clears opt-in and withdrawing a reference invalidates results")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory(prefix="mm-face-ui-") as folder, \
            patch("modelmanager.load_environment"), \
            patch("modelmanager.faces.engine_status", return_value={"available": True}), \
            patch("modelmanager.faces.face_vector", return_value=(1., 0.)), sync_playwright() as pw:
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": f"sqlite:///{folder}/face.sqlite3",
                          "TESTING": True, "INCLUDE_LEGACY": False, "SESSION_COOKIE_SECURE": False,
                          "SECRET_KEY": secrets.token_hex(32)})
        server = make_server("127.0.0.1", 0, app, threaded=True)
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=args.browser_executable,
                                     args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(7000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            exercise(page, f"http://127.0.0.1:{server.server_port}",
                     (Path(folder) / 'setup-token.txt').read_text().strip(),
                     app.extensions["mm_session"], args.screenshots)
            assert not errors, errors
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()


if __name__ == "__main__":
    main()
