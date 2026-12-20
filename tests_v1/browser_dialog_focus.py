"""Regression for the model dialog reclaiming focus from a second field.

Run with the development requirements from the installed project root:
    .venv/bin/python tests_v1/browser_dialog_focus.py --browser-executable /path/to/chromium

A new loopback server, temporary SQLite database and throwaway administrator
keep this check separate from the active catalog. No provider requests are made.
"""
from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


def check(page, url: str, token: str) -> None:
    page.goto(url, wait_until="networkidle")
    form = page.locator("#auth-form")
    form.locator("[name=token]").fill(token)
    form.locator("[name=username]").fill("focus_test_admin")
    password = secrets.token_urlsafe(24)
    form.locator("[name=password]").fill(password)
    form.locator("[name=confirm_password]").fill(password)
    form.get_by_role("button", name="Create administrator account").click()
    expect(page.get_by_role("heading", name="Overview", exact=True)).to_be_visible()

    # Move to the bio as soon as the dialog opens. A MutationObserver runs at
    # the next microtask checkpoint, before any pending focus timer can fire.
    page.evaluate("""() => {
        const dialog = document.querySelector('#dialog');
        const observer = new MutationObserver(() => {
            const bio = dialog.querySelector('[name=bio]');
            if (!dialog.open || !bio) return;
            observer.disconnect();
            const name = dialog.querySelector('[name=name]');
            name.focus();
            name.value = 'Studio Test';
            name.dispatchEvent(new Event('input', {bubbles: true}));
            bio.focus();
        });
        observer.observe(dialog, {childList: true, subtree: true, attributes: true});
    }""")
    page.get_by_role("button", name="Create a model", exact=True).click()
    form = page.locator("#dialog-form")
    bio = form.locator("[name=bio]")
    expect(bio).to_be_visible()
    # Let the former 50 ms delayed focus run if it is ever reintroduced.
    page.evaluate("() => new Promise(resolve => setTimeout(resolve, 140))")
    assert bio.evaluate("(input) => document.activeElement === input"), (
        "The dialog stole focus from the bio after it opened"
    )
    page.keyboard.insert_text("Biography entered after the name.")
    expect(form.locator("[name=name]")).to_have_value("Studio Test")
    expect(bio).to_have_value("Biography entered after the name.")
    print("PASS The open dialog keeps focus on the bio and leaves the model name unchanged")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    args = parser.parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory(prefix="mm-focus-") as folder:
        app = create_app({
            "DATA_DIR": folder, "DATABASE_URL": "sqlite:///" + str(Path(folder) / "test.sqlite3"),
            "TESTING": True, "INCLUDE_LEGACY": False, "SECRET_KEY": secrets.token_hex(32),
            "SESSION_COOKIE_SECURE": False,
        })
        server = make_server("127.0.0.1", 0, app, threaded=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, executable_path=args.browser_executable)
                try:
                    page = browser.new_page(viewport={"width": 390, "height": 844})
                    token = (Path(folder) / "setup-token.txt").read_text().strip()
                    check(page, f"http://127.0.0.1:{server.server_port}", token)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            app.extensions["mm_engine"].dispose()


if __name__ == "__main__":
    main()
