"""Administrator preview and atomic private draft import for one filtered directory."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import threading
import time
import unicodedata
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, jsonify, request, session
from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import select, update

from . import safe_http
from .api import apply_model, body, boolean, integer, parsed
from .auth import audit, current_user, rate_limit, require_admin
from .connectors import RobotsPolicy
from .db import database
from .eporner_listing import (MAX_HTML, MAX_MHTML, MAX_PROFILES, canonical_profile,
                              listing_matches, page_url, parse_listing)
from .models import Evidence, Job, Model, Setting, SharedPage, User
from .public_import import _read_rules
from .shared_pages import enqueue_share

bp = Blueprint("eporner", __name__, url_prefix="/api/v1/admin/eporner")
HOSTS = {"www.eporner.com", "eporner.com"}
PAGES = (1, 2, 3)
MAX_ROWS = MAX_PROFILES * len(PAGES)
PREVIEW_SECONDS = 7200


class _PublicPages:
    """Serialize public requests and share a short robots cache in each process."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset_at = self.blocked_until = 0

    def read(self, url, limit, valid):
        if not self.lock.acquire(timeout=5):
            raise ValueError("Another page is being read. Retry this page shortly.")
        try:
            if time.monotonic() < self.blocked_until:
                raise ValueError("Eporner restricted access. Wait before trying again.")
            if time.monotonic() >= self.reset_at:
                self.rules = RobotsPolicy(robots_fetch=_read_rules)
                self.reset_at = time.monotonic() + 300

            def permitted(target):
                if (urlsplit(target).scheme != "https" or urlsplit(target).netloc not in HOSTS
                        or not valid(target)):
                    raise ValueError("The destination changed. Check the page number and filters.")
                if not self.rules.allowed(target):
                    raise ValueError("The site's robots policy does not allow this page.")
                self.rules.wait(target)
                return True

            permitted(url)
            result = safe_http.fetch(url, allowed_hosts=HOSTS, check_redirect=permitted,
                                     max_redirects=2, max_bytes=limit, timeout=15)
            if result.status in (401, 403, 429, 451):
                self.blocked_until = time.monotonic() + 300
            if result.status != 200:
                raise ValueError(f"Eporner returned HTTP {result.status}. Check access in your browser.")
            if not valid(result.url):
                raise ValueError("The returned address does not match the requested page.")
            mime = result.headers.get("content-type", "").split(";")[0].strip().lower()
            if mime not in ("text/html", "application/xhtml+xml"):
                raise ValueError("The page did not return HTML.")
            return result
        finally:
            self.lock.release()


def _reader(key):
    return current_app.extensions.setdefault("eporner_" + key, _PublicPages())


def read_profile(url, limit):
    """Use the same public request checks when the optional archive worker runs."""
    expected = canonical_profile(url)
    if not expected:
        raise ValueError("Invalid Eporner profile address.")
    def same_profile(target):
        parts = urlsplit(target)
        return not parts.query and canonical_profile(target) == expected
    return _reader("profiles").read(url, limit, same_profile)


def _name_key(name):
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def _slug(key):
    # A stable unique key also prevents recreation after a profile is archived.
    return "eporner-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:40]


def _matches(db, rows):
    """Stream only metadata, retaining hits for this selection and bounded name hints."""
    urls = {row["url"].casefold() for row in rows}
    slugs = {_slug(key): key for key in urls}
    names = {_name_key(row["name"]) for row in rows}
    matches, similar = {}, defaultdict(list)

    def record(link, mid):
        if not isinstance(link, str) or "eporner.com" not in link.casefold():
            return
        canonical = canonical_profile(link)
        if canonical and canonical.casefold() in urls:
            matches.setdefault(canonical.casefold(), mid)

    query = select(Model.id, Model.name, Model.slug, Model.links_json).order_by(Model.id)
    for mid, name, slug, links in db.execute(query.execution_options(yield_per=100)):
        if slug in slugs:
            matches[slugs[slug]] = mid
        key = _name_key(name)
        if key in names and len(similar[key]) < 10:
            similar[key].append(mid)
        if links and "eporner.com" in links.casefold():
            data = parsed(links)
            if isinstance(data, list):
                for entry in data:
                    record(entry.get("url") if isinstance(entry, dict) else entry, mid)
    # Older reviewed Shared URLs can be attached without adding a public profile link.
    shares = select(SharedPage.model_id, SharedPage.url, SharedPage.final_url).where(
        SharedPage.model_id.is_not(None), SharedPage.reviewed_at.is_not(None))
    for mid, original, final in db.execute(shares.execution_options(yield_per=100)):
        record(original, mid)
        record(final, mid)
    return matches, similar


def _signer(actor):
    # No source HTML or persistent preview file. Bind each choice to the current login.
    salt = f"eporner.v1/{actor.id}/{actor.session_version}/{session.get('mm_csrf')}"
    return URLSafeTimedSerializer(current_app.secret_key, salt=salt, signer_kwargs={"digest_method": hashlib.sha256})


@bp.get("")
@require_admin
def preset():
    return jsonify(pages=[{"number": n, "url": page_url(n)} for n in PAGES])


@bp.post("/scan")
@require_admin
def scan():
    actor = current_user()
    local = request.mimetype == "multipart/form-data"
    if local and request.content_length and request.content_length > MAX_MHTML + 65536:
        abort(413, "Choose one MHTML file up to 32 MiB or an HTML file up to 4 MiB.")
    data = request.form if local else body()
    number = integer(data.get("number"), 1, 3)
    confirmed = data.get("rights_confirmed") == "1" if local else data.get("rights_confirmed") is True
    if not confirmed:
        abort(400, "Confirm permission to read and save these directory entries.")
    rate_limit("eporner-saved" if local else "eporner-live", 60 if local else 24, 300, str(actor.id))
    database().commit()
    if local:
        if len(request.files.getlist("file")) != 1:
            abort(400, "Choose one saved page for this page number.")
        raw = request.files["file"].stream.read(MAX_MHTML + 1)
        if len(raw) > MAX_MHTML:
            abort(413, "Saved pages must fit within 32 MiB.")
    else:
        raw = _reader("listings").read(page_url(number), MAX_HTML,
                                        lambda url: listing_matches(url, number)).body
    rows = parse_listing(raw, number)
    if not rows or len(rows) > MAX_PROFILES:
        abort(400, "Expected between 1 and 500 profiles. Check the saved directory page.")
    found, similar = _matches(database(), rows)
    signer = _signer(actor)
    for row in rows:
        url, name = row["url"], row["name"]
        mid = found.get(url.casefold())
        row.update(existing_id=mid, similar_ids=[i for i in similar[_name_key(name)] if i != mid],
                   token=signer.dumps([number, local, name, url]))
    return jsonify(number=number, rows=rows)


def _validated(tokens, actor):
    if not isinstance(tokens, list) or not 1 <= len(tokens) <= MAX_ROWS:
        abort(400, "Choose at least one profile from the three pages.")
    signer = _signer(actor)
    unique = {}
    for token in tokens:
        if not isinstance(token, str) or not token.isascii() or len(token) > 4096:
            abort(400, "Invalid selection. Scan the pages again.")
        try:
            number, local, name, url = signer.loads(token, max_age=PREVIEW_SECONDS)
        except (BadData, ValueError, TypeError):
            abort(400, "This preview changed or expired. Scan the pages again.")
        if (number not in PAGES or canonical_profile(url) != url or not 1 <= len(name) <= 120
                or len(url) > 2048):
            abort(400, "Invalid profile. Scan the pages again.")
        unique.setdefault(url.casefold(), dict(number=number, local=local, name=name, url=url))
    return unique


def _queue(db, actor, created):
    queued, warning = 0, ""
    for row in created:
        try:
            received = enqueue_share(db, actor, row["url"], origin="eporner", action="profile")
        except ValueError as exc:
            warning = str(exc)
            break
        page = db.get(SharedPage, received["id"])
        if page.origin != "eporner" or page.model_id is not None:
            warning = "Some profile addresses already have an active job. Check Shared URLs."
            continue
        page.model_id = row["id"]
        page.hint = row["name"]
        page.rule = "Eporner directory"
        job = db.get(Job, page.job_id)
        job.payload = json.dumps({**json.loads(job.payload), "model_id": page.model_id})
        queued += 1
    if queued < len(created):
        warning += f" {len(created) - queued} drafts received no new page job. Their profile links were saved."
    return queued, warning.strip()


@bp.post("/import")
@require_admin
def import_models():
    actor = current_user()
    rate_limit("eporner-save", 30, 300, str(actor.id))
    data = body()
    if data.get("confirmed") is not True:
        abort(400, "Review the selection and confirm the private import.")
    capture = boolean(data.get("capture", False))
    selected = _validated(data.get("tokens"), actor)
    db = database()
    db.commit()  # release any read snapshot before acquiring the shared writer lock
    # Serialize all directory imports, including different administrators on MariaDB.
    lock = db.execute(update(Setting).where(Setting.key == "setup_complete").values(value=Setting.value))
    if lock.rowcount != 1:
        abort(409, "Finish administrator setup first.")
    guard = db.scalar(select(User.id).where(
        User.id == actor.id, User.session_version == actor.session_version,
        User.status == "active", User.role == "administrator").with_for_update())
    if not guard:
        abort(403, "Administrator access changed. Sign in again.")
    matches, _ = _matches(db, selected.values())
    pending, existing = [], []
    for key, row in selected.items():
        if key in matches:
            existing.append(dict(id=matches[key], name=row["name"], url=row["url"]))
            continue
        model = Model(owner_id=actor.id, slug=_slug(key), visibility="private", status="draft")
        apply_model(model, {"name": row["name"], "tags": ["Eporner"],
                            "links": [{"label": "Eporner", "url": row["url"]}]})
        db.add(model)
        pending.append((model, row))
    db.flush()
    created = []
    for model, row in pending:
        origin = "Saved" if row["local"] else "Public"
        db.add(Evidence(model_id=model.id, actor_id=actor.id, field="name",
                        value=model.name, source_url=row["url"],
                        note=f"{origin} Eporner directory page {row['number']} · Pending verification"))
        audit("model.create", "model", model.id, f"Eporner directory page {row['number']}")
        created.append(dict(id=model.id, name=model.name, url=row["url"]))
    queued, warning = _queue(db, actor, created) if capture else (0, "")
    audit("eporner.import", detail=f"{len(created)} drafts · {len(existing)} existing · {queued} page jobs")
    db.commit()
    return jsonify(created=created, existing=existing, queued=queued, warning=warning)
