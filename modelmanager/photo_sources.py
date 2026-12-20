"""Exact local image copies and metadata from an already saved source page.

No query image is uploaded, and neither person entities nor face features are
extracted. Page metadata is attributed to the page, never asserted as image
identity, authorship or licensing proof.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from flask import Blueprint, abort, jsonify
from sqlalchemy import select, update

from .api import body, can_edit, get_object, visible_clause
from .auth import current_user, rate_limit, require_user
from .db import database, set_setting, setting
from .models import Audit, Media, User, now
from .public_import import _checked, batch, validate_source
from .safe_http import NetworkError

bp = Blueprint("photo_sources", __name__, url_prefix="/api/v1/media")
MAX_PAGE = 1024 * 1024
MAX_COPIES = 50
MAX_CACHE = 64 * 1024
_DIGEST = re.compile(r"[0-9a-fA-F]{64}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_GATE = re.compile(r"captcha|security check|access denied|just a moment|verify (?:you|your)|sign ?in|log ?in", re.I)
_INFO_TEXT = {"title": 300, "description": 2000, "publisher": 200,
              "publication_date": 120, "note": 500, "content_type": 100}


def _key(media_id):
    return f"photo_source_{media_id}"


def _text(value, maximum):
    if not isinstance(value, str):
        return ""
    value = _CONTROL.sub("", value)
    return " ".join(value.split())[:maximum]


def _link(value, base=""):
    if not isinstance(value, str) or not value or len(value) > 2048:
        return ""
    try:
        return _checked(urljoin(base, value.strip()), durable=True)
    except ValueError:
        return ""


def _target(media_id):
    media = get_object(Media, media_id, edit=True)
    if media.kind != "image":
        abort(400, "Source lookup is available for photos only.")
    return media


def _source(media):
    try:
        return validate_source("web", media.source_url)
    except (ValueError, TypeError):
        return ""


def _row(media, *, selected=False):
    # A public image does not expose its manager-only original source details.
    original = _link(media.source_url) if can_edit(media) else ""
    return {"id": media.id, "title": _text(media.title, 300),
            "thumbnail_url": f"/api/v1/media/{media.id}/thumbnail" if media.path else None,
            "width": media.width, "height": media.height, "mime": media.mime,
            "size_bytes": media.size_bytes, "source_url": original,
            "source_platform": media.source_platform, "created_at": media.created_at,
            "exact_copy": not selected, "source": "selected" if selected else "local_exact"}


def _cache(media, original):
    raw = setting(database(), _key(media.id), "")
    if not original or not isinstance(raw, str) or len(raw) > MAX_CACHE:
        return None
    try:
        cached = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if (not isinstance(cached, dict) or cached.get("version") != 1
            or cached.get("source_url") != original or cached.get("sha256") != media.sha256):
        return None
    info = cached.get("info")
    if (not isinstance(info, dict) or not isinstance(info.get("kind"), str) or info.get("kind") not in {"page", "image"}
            or info.get("source_url") != original or type(info.get("fetched_at")) is not int):
        return None
    result = {name: _text(info.get(name), maximum) for name, maximum in _INFO_TEXT.items()}
    result.update({name: _link(info.get(name)) for name in
                   ("source_url", "final_url", "canonical_url", "license_url")})
    result.update(kind=info["kind"], direct_image=info["kind"] == "image", fetched_at=info["fetched_at"])
    return result


def _reply(media):
    original = _source(media)
    notices, matches = [], []
    if isinstance(media.sha256, str) and _DIGEST.fullmatch(media.sha256):
        matches = database().scalars(select(Media).where(
            Media.id != media.id, Media.kind == "image", Media.status == "active",
            Media.sha256 == media.sha256, visible_clause(Media)
        ).order_by(Media.id.desc()).limit(MAX_COPIES + 1)).all()
    else:
        notices.append("This image has no indexed SHA-256 digest, so exact-copy matching is unavailable.")
    if not original:
        notices.append("No usable public source URL is saved for this image. Available local copies are still shown.")
    return dict(query=_row(media, selected=True), items=[_row(row) for row in matches[:MAX_COPIES]],
                source_info=_cache(media, original), can_refresh=bool(original),
                notice=" ".join(notices), truncated=len(matches) > MAX_COPIES,
                method="Exact file copies in your accessible collection; saved original-page metadata")


@bp.get("/<int:media_id>/source-lookup")
@require_user
def lookup(media_id):
    return jsonify(_reply(_target(media_id)))


def parse_page(response, original):
    """Read bounded, attributed page fields, excluding person/entity extraction."""
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    final = _checked(response.url, durable=True)
    info = dict(source_url=original, final_url=final, canonical_url="", license_url="",
                title="", description="", publisher=urlsplit(final).hostname,
                publication_date="", content_type=mime, fetched_at=now(),
                kind="page", direct_image=False, note="Published page metadata; not verified information about the selected image.")
    if mime.startswith("image/"):
        info.update(kind="image", direct_image=True,
                    note="The saved source points directly to an image. It provides no page title, caption or publication details.")
        return info
    if mime not in {"text/html", "application/xhtml+xml"}:
        raise NetworkError("The saved source did not return an HTML page or an image. Open the original source to review it.")
    soup = BeautifulSoup(response.body, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if (_GATE.search(title[:500]) or soup.select_one("#challenge-form, .anomaly-modal, #cf-challenge-running")
            or soup.find("input", {"type": "password"}) and not title.strip()):
        raise NetworkError("The source requires sign-in or an access challenge. Open the original page; no page metadata was saved.")
    metadata = {}
    for tag in soup.find_all("meta", limit=200):
        name = tag.get("property") or tag.get("name") or tag.get("itemprop")
        if isinstance(name, str):
            metadata.setdefault(name.casefold(), tag.get("content"))
    info.update(title=_text(metadata.get("og:title") or metadata.get("twitter:title") or title, 300),
                description=_text(metadata.get("og:description") or metadata.get("description") or metadata.get("twitter:description"), 2000),
                publisher=_text(metadata.get("og:site_name"), 200) or urlsplit(final).hostname,
                publication_date=_text(metadata.get("article:published_time") or metadata.get("datepublished")
                    or metadata.get("date") or metadata.get("dc.date.issued"), 120))
    for tag in soup.find_all("link", limit=100):
        rels = tag.get("rel") or []
        if "canonical" in rels and not info["canonical_url"]:
            info["canonical_url"] = _link(tag.get("href"), final)
        if "license" in rels and not info["license_url"]:
            info["license_url"] = _link(tag.get("href"), final)
    if not info["title"] and not info["description"]:
        info["note"] = "This page did not publish a title or description. Open the original source for context."
    return info


@bp.post("/<int:media_id>/source-lookup/refresh")
@require_user
def refresh(media_id):
    media = _target(media_id)
    if body():
        abort(400, "Source lookup uses the image's saved original URL. Submit an empty JSON object.")
    original = _source(media)
    if not original:
        abort(409, "This image has no usable public original source URL.")
    actor = current_user()
    uid, session_version = actor.id, actor.session_version
    snapshot = (media.owner_id, media.model_id, media.source_url, media.sha256, media.path)
    rate_limit("media.source_lookup", 12, 3600, str(uid))
    db = database()
    db.commit()  # A source request must never hold an open catalog transaction.
    with batch() as client:
        response = client.request(original, MAX_PAGE, durable=True)
    info = parse_page(response, original)
    # Serialize the cached write with updates/deletion and recheck authorization.
    changed = db.execute(update(Media).where(Media.id == media_id, Media.status == "active")
                         .values(updated_at=Media.updated_at))
    if changed.rowcount != 1:
        abort(409, "The image changed or was removed while loading the source. Reopen its details.")
    db.expire_all()
    actor = db.scalar(select(User).where(User.id == uid, User.status == "active",
        User.session_version == session_version).with_for_update())
    if not actor:
        abort(403, "Your access changed while loading the source. Sign in again.")
    media = _target(media_id)
    if snapshot != (media.owner_id, media.model_id, media.source_url, media.sha256, media.path):
        abort(409, "The image or its saved source changed. Reopen the details and try again.")
    cached = {"version": 1, "source_url": original, "sha256": media.sha256, "info": info}
    serialized = json.dumps(cached, ensure_ascii=True)
    if len(serialized) > MAX_CACHE:
        abort(422, "The source metadata exceeds the storage limit. Open the original page instead.")
    set_setting(db, _key(media_id), serialized)
    db.add(Audit(actor_id=uid, action="media.source_lookup", target_type="media", target_id=media_id))
    db.commit()
    return jsonify(_reply(media))
