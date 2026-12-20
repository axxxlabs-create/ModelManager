"""Exercise lookup from a real model form against isolated fictional profiles.

Run python tests_v1/browser_profile_lookup.py [--browser-executable /path/to/chromium]
The optional --screenshots DIR captures only the fictional model editor.
"""
import argparse
import json
import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app
from modelmanager.safe_http import Response
from tests_v1.test_profile_fields import BABEPEDIA as BABEPEDIA_TEXT, FREEONES as FREEONES_TEXT

NAME = "Casey Example"
MANUAL = "Draft written by hand."
FREEONES = "https://www.freeones.com/casey-example/bio/"
BABEPEDIA = "https://www.babepedia.com/babe/Casey_Example"
ONLYFANS = "https://onlyfans.com/caseyexample"
CORRECTED = "https://onlyfans.com/real.handle"


def simulated_site(calls):
    """Replace the network boundary, keeping URL generation and parsers real."""
    def respond(url, method, headers, body, max_bytes, timeout):
        calls.append(url)
        assert method == "GET" and body is None and not ({"Cookie", "Authorization"} & headers.keys())
        if url.endswith("/robots.txt"):
            return Response(404, {}, b"", url)
        if url == ONLYFANS:
            return Response(403, {}, b"", url)
        assert url in (FREEONES, BABEPEDIA, CORRECTED), url
        if url == CORRECTED:
            html = ('<meta property="og:title" content="Casey Example | OnlyFans">'
                    '<meta property="og:description" content="Public studio journal.">')
        else:
            person = {
                "@context": "https://schema.org", "@type": "Person", "name": NAME,
                "description": "Portrait artist and studio photographer.",
                "height": {"value": 172 if url == FREEONES else 174, "unitText": "cm"},
                "weight": {"value": 61.5, "unitText": "kg"},
            }
            html = f'<title>{NAME}</title><script type="application/ld+json">{json.dumps(person)}</script>'
        return Response(200, {"content-type": "text/html"}, html.encode(), url)
    return respond


def exercise(page, base, token, calls, screenshots):
    def shot(filename):
        if screenshots:
            page.screenshot(path=screenshots / filename, animations="disabled")

    def no_overflow():
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth"), "Dialog overflow"
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Page overflow"

    page.goto(base)
    form = page.locator("#auth-form")
    password = secrets.token_hex(18)
    for key, value in {"token": token, "username": "lookup_admin", "email": "admin@example.com",
                       "password": password, "confirm_password": password}.items():
        form.locator(f"[name={key}]").fill(value)
    form.get_by_role("button", name="Create administrator account").click()
    page.get_by_role("button", name="Create a model", exact=True).click()
    dialog = page.locator("#dialog")
    panel = dialog.locator("#profile-lookup")
    name = dialog.locator("[name=name]")
    bio = dialog.locator("[name=bio]")
    height = dialog.locator("[name=height_cm]")
    bio_pick = panel.locator("[data-pick=bio]")
    height_pick = panel.locator("[data-pick=height_cm]")
    apply = panel.locator("#lookup-apply")
    expect(name).to_be_visible()
    expect(panel).to_be_hidden()
    name.fill("   ")
    name.blur()
    expect(panel).to_be_hidden()
    name.fill(NAME)
    for provider in ("freeones", "onlyfans", "babepedia"):
        expect(panel.locator(f"[data-provider={provider}]")).to_be_visible()
    name.press("Enter")
    expect(dialog).to_be_visible()
    expect(panel).to_be_visible()
    bio.fill(MANUAL)
    expect(panel).to_be_visible()
    assert not calls, calls
    shot("lookup-options.png")
    print("PASS Name completion, Enter and blur reveal choices without fetching or submitting")

    panel.locator("[data-provider=freeones]").click()
    expect(height_pick).to_be_checked()
    expect(bio_pick).not_to_be_checked()
    expect(height).to_have_value("")
    assert calls[-1] == FREEONES, calls
    shot("lookup-preview.png")
    apply.click()
    expect(height).to_have_value("172")
    expect(dialog.locator("[name=weight_kg]")).to_have_value("61.5")
    expect(bio).to_have_value(MANUAL)
    expect(name).to_have_value(NAME)
    assert page.request.get(base + "/api/v1/models").json()["total"] == 0
    dialog.get_by_role("button", name="Create model", exact=True).click()
    expect(page.locator(".profile-info h1")).to_have_text(NAME)
    expect(page.locator(".profile-info .badge")).to_have_text(["Draft", "Private"])
    expect(page.locator(".evidence-card a").first).to_have_attribute("href", FREEONES)
    print("PASS FreeOnes preview, selective apply and private save with source evidence")

    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="Edit profile", exact=True).click()
    expect(panel).to_be_visible()
    expect(height).to_have_value("172")
    expect(bio).to_have_value(MANUAL)
    no_overflow()
    shot("lookup-mobile.png")
    panel.locator("[data-provider=babepedia]").click()
    expect(height_pick).to_be_visible()
    expect(height_pick).not_to_be_checked()
    expect(bio_pick).not_to_be_checked()
    assert calls[-1] == BABEPEDIA, calls
    no_overflow()
    shot("lookup-mobile-preview.png")
    height_pick.check()
    apply.click()
    expect(height).to_have_value("174")
    expect(bio).to_have_value(MANUAL)
    print("PASS Mobile edit at 390 px, Babepedia conflict protection and explicit replacement")

    panel.locator("[data-provider=onlyfans]").click()
    expect(panel.locator("#lookup-status")).to_contain_text("restricted access")
    expect(panel.locator("#lookup-paste")).to_be_visible()
    assert calls[-1] == ONLYFANS, calls
    after_block = list(calls)
    if not panel.locator("#lookup-target").input_value():
        panel.locator("#lookup-target").fill("@caseyexample")
    panel.locator("#lookup-paste").click()
    panel.locator("#lookup-text").fill("Name: Casey Example\nBio: Studio notes from a copied profile.")
    panel.locator("#lookup-parse").click()
    expect(panel).to_contain_text("Studio notes from a copied profile.")
    expect(bio_pick).not_to_be_checked()
    assert calls == after_block, calls
    no_overflow()
    panel.locator("#lookup-target").fill("@real.handle")
    panel.locator("#lookup-retry").click()
    expect(panel).to_contain_text("Public studio journal.")
    assert [url for url in calls if not url.endswith("/robots.txt")] == [
        FREEONES, BABEPEDIA, ONLYFANS, CORRECTED], calls
    expect(bio_pick).not_to_be_checked()
    expect(bio).to_have_value(MANUAL)
    no_overflow()
    print("PASS OnlyFans unavailable page, pasted text and corrected public handle")

    name.fill("")
    expect(panel).to_be_hidden()
    name.fill("Different Example")
    name.blur()
    expect(panel).to_be_visible()
    expect(bio_pick).to_be_hidden()
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    page.reload()
    page.get_by_role("button", name="Edit profile", exact=True).click()
    expect(name).to_have_value(NAME)
    expect(height).to_have_value("172")
    expect(bio).to_have_value(MANUAL)
    print("PASS Changing the name clears stale results and cancel leaves saved details intact")

    # Paste two fictional public pages together, with their links at opposite ends.
    # The second preview must be available entirely from the editor's local cache.
    before_paste = list(calls)
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    page.goto(base + "/#/dashboard")
    page.get_by_role("button", name="Create a model", exact=True).click()
    name.fill("Studio Example")
    name.blur()
    panel.locator("#lookup-paste").click()
    panel.locator("#lookup-text").fill(FREEONES_TEXT + "\n\n" + BABEPEDIA_TEXT)
    panel.locator("#lookup-parse").click()
    weight = dialog.locator("[name=weight_kg]")
    size = dialog.locator("[name=measurements]")
    weight_pick = panel.locator("[data-pick=weight_kg]")
    size_pick = panel.locator("[data-pick=measurements]")
    preview = panel.locator("#lookup-preview")
    expect(panel.locator("[data-provider=freeones]")).to_have_attribute("aria-pressed", "true")
    expect(weight_pick).to_be_checked()
    expect(size_pick).to_be_checked()
    expect(preview).to_contain_text("32-26-37 in")
    expect(preview).to_contain_text("56.7")
    expect(weight).to_have_value("")
    panel.locator(".lookup-extra summary").click()
    birth = panel.locator("[data-pick=birth_date]")
    expect(birth).not_to_be_checked()
    expect(panel.locator(".lookup-extra")).to_contain_text("04/18/1993")
    birth.check()
    no_overflow()
    shot("lookup-paste-details.png")
    apply.click()
    expect(weight).to_have_value("56.7")
    expect(size).to_have_value("32-26-37 in")
    expect(bio).to_have_value("")
    print("PASS Two pasted pages, first profile preview and opt-in personal evidence")

    babepedia = panel.locator("[data-provider=babepedia]")
    babepedia.click()
    expect(weight_pick).to_be_visible()
    expect(weight_pick).not_to_be_checked()
    expect(size_pick).not_to_be_checked()
    expect(preview).to_contain_text("38–26–37 in")
    expect(weight_pick.locator("..").locator(".lookup-value")).to_have_text("55")
    expect(weight).to_have_value("56.7")
    expect(size).to_have_value("32-26-37 in")
    no_overflow()
    shot("lookup-paste-conflicts.png")
    weight_pick.check()
    apply.click()
    expect(weight).to_have_value("55")
    panel.locator("#lookup-undo").click()
    expect(weight).to_have_value("56.7")
    expect(bio).to_have_value("")
    babepedia.click()
    weight_pick.check()
    bio_pick.uncheck()
    panel.locator("#lookup-keep").click()
    expect(weight).to_have_value("56.7")
    expect(size).to_have_value("32-26-37 in")
    dialog.get_by_role("button", name="Create model", exact=True).click()
    expect(page.locator(".profile-info h1")).to_have_text("Studio Example")
    endpoint = base + "/api/v1/" + page.url.split("#/")[1]
    saved = page.request.get(endpoint).json()
    assert saved["weight_kg"] == 56.7 and saved["measurements"] == "32-26-37 in", saved
    evidence = page.request.get(endpoint + "/evidence").json()["items"]
    first = FREEONES_TEXT.splitlines()[0].rstrip("/")
    second = BABEPEDIA_TEXT.splitlines()[-1].rstrip("/")

    def observations(field):
        return sorted((row["value"], row["source_url"].rstrip("/"))
                      for row in evidence if row["field"] == field)

    assert observations("weight_kg") == [("55", second), ("56.7", first)], evidence
    assert observations("birth_date") == [("04/18/1993", first)], evidence
    assert not observations("bio"), evidence
    assert all(row["status"] == "pending" for row in evidence)
    assert calls == before_paste, calls
    print("PASS Cached second profile, undo and distinct pending sources with no provider requests")


    # The text file option uses the same preview flow and must not upload a file as form data.
    page.goto(base + "/#/dashboard")
    page.get_by_role("button", name="Create a model", exact=True).click()
    name.fill("Another Example")
    name.blur()
    panel.locator("#lookup-paste").click()
    with page.expect_file_chooser() as picker:
        panel.locator("#lookup-open").click()
    picker.value.set_files({"name": "example.txt", "mimeType": "text/plain",
                            "buffer": (FREEONES_TEXT + "\\n" + BABEPEDIA_TEXT).encode()})
    expect(panel.locator("#lookup-status")).to_contain_text("File loaded")
    panel.locator("#lookup-parse").click()
    expect(panel.locator("#lookup-status")).to_contain_text("Two pages")
    expect(weight_pick).not_to_be_checked()
    expect(panel.locator("#lookup-status")).to_contain_text("differs")
    assert calls == before_paste
    name.fill(NAME)
    name.blur()
    panel.locator("#lookup-exact").click()
    panel.locator("#lookup-target").fill("@real.handle")
    panel.locator("[data-provider=onlyfans]").click()
    expect(preview).to_contain_text("Public studio journal.")
    assert calls[-1] == CORRECTED
    bio.fill("Manual edit after preview.")
    apply.click()
    expect(bio).to_have_value("Manual edit after preview.")
    expect(bio_pick).not_to_be_checked()
    expect(panel.locator("#lookup-status")).to_contain_text("form changed")
    print("PASS File input, mismatched names, exact handles and late manual edits")

    # Delay the server response, then rename the model. A stale response must
    # never become selectable for the new display name.
    from threading import Event
    from modelmanager import profile_lookup as lookup
    started, release, done = Event(), Event(), Event()
    original = lookup.preview

    def held(*args, **kwargs):
        started.set()
        release.wait(timeout=6)
        try:
            return original(*args, **kwargs)
        finally:
            done.set()

    with patch.object(lookup, "preview", held):
        panel.locator("[data-provider=freeones]").click()
        try:
            assert started.wait(timeout=5)
            name.fill("Different Example")
            name.blur()
        finally:
            release.set()
        assert done.wait(timeout=5)
    expect(panel.locator("[data-pick]")).to_have_count(0)
    expect(bio).to_have_value("Manual edit after preview.")
    expect(panel).not_to_have_attribute("aria-busy", "true")
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    print("PASS A late public response cannot populate a renamed draft")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", default=os.environ.get("MM_TEST_CHROMIUM"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    calls, errors = [], []
    with tempfile.TemporaryDirectory(prefix="mm-lookup-") as folder, \
            patch("modelmanager.load_environment"), \
            patch("modelmanager.safe_http._one_request", simulated_site(calls)), \
            sync_playwright() as playwright:
        app = create_app({"DATA_DIR": folder, "DATABASE_URL": f"sqlite:///{folder}/lookup.sqlite3",
                          "TESTING": True, "INCLUDE_LEGACY": False, "SESSION_COOKIE_SECURE": False,
                          "SECRET_KEY": secrets.token_hex(32)})
        token = (Path(folder) / "setup-token.txt").read_text().strip()
        server = make_server("127.0.0.1", 0, app, threaded=True)
        base = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(executable_path=args.browser_executable,
                                                 args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(10000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 500 else None)
            try:
                exercise(page, base, token, calls, args.screenshots)
                assert not errors, errors
            except Exception:
                print("Profile requests", calls, "Browser errors", errors)
                print("Lookup status", page.locator("#lookup-status").all_text_contents())
                if args.screenshots and page.locator("#dialog").is_visible():
                    page.screenshot(path=args.screenshots / "lookup-failure.png")
                raise
            finally:
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions["mm_engine"].dispose()


if __name__ == "__main__":
    main()
