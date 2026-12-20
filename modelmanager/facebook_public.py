"""Bounded public Facebook HTML discovery. No cookies, scripts or Graph requests.

Only persist normalized page URLs. Media URLs and pagination cursors may contain
short-lived signatures and must stay local to the running job.
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from itertools import chain
import json
import re
import time
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from . import safe_http
from .connectors import RobotsPolicy
from .safe_http import NetworkError, validate_public_url

_ORIGIN = "https://www.facebook.com"
_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "mobile.facebook.com", "web.facebook.com"}
_HANDLE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_\-.]{0,99}")
_ID = re.compile(r"[0-9]{1,30}")
_OBJECT = re.compile(r"(?:[0-9]{1,30}|pfbid[a-zA-Z0-9]{5,180})")
_GALLERIES = {"photos", "photos_by", "photos_all", "photos_albums", "videos", "reels"}
_RESERVED = _GALLERIES | {
    "login", "recover", "logout", "checkpoint", "home", "friends", "groups", "messages",
    "watch", "profile", "photo", "photos", "posts", "reel", "video", "share", "help",
    "marketplace", "events", "settings", "dialog", "plugins", "search", "privacy", "stories",
    "notifications", "ads", "people", "pages", "oauth", "policies", "gaming", "ajax", "api",
    "security", "register", "connect", "story", "public", "feed", "media", "me", *_HOSTS,
}
_SENSITIVE = {"access_token", "token", "auth", "api_key", "apikey", "client_secret", "password",
              "appsecret_proof", "authorization", "fb_dtsg", "session", "cookie", "xs", "c_user"}
_BAD_SOURCE = "Enter a Facebook username, numeric ID or public HTTPS profile, photo, album, post, reel or video link."
POLICY_DENIED = "Facebook's robots policy does not permit this request."


class RateLimited(NetworkError):
    """Stop the batch, including requests to other Facebook hosts."""

    retry_after = 900


def _check_cooldown(response):
    if response.status != 429:
        return
    error = RateLimited("Facebook is limiting requests. Try later.")
    retry = response.headers.get("retry-after", "").strip()
    try:
        if re.fullmatch(r"[0-9]{1,10}", retry):
            seconds = int(retry)
        else:
            seconds = int(parsedate_to_datetime(retry).timestamp() - time.time()) + 1
        error.retry_after = max(error.retry_after, seconds)
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    raise error


def _parts(url):
    parts = urlsplit(validate_public_url(url))
    if parts.scheme != "https" or parts.port is not None:
        raise NetworkError(_BAD_SOURCE)
    try:
        pairs = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=64)
    except ValueError:
        raise NetworkError(_BAD_SOURCE) from None
    params = {}
    for key, value in pairs:
        if key.casefold() in _SENSITIVE:
            raise NetworkError("Remove account credentials from Facebook links.")
        if key in params and params[key] != value:
            raise NetworkError(_BAD_SOURCE)
        params[key] = value
    return parts, params


def _profile(name, tab=""):
    name = name.lower()
    if tab and tab not in _GALLERIES:
        raise NetworkError(_BAD_SOURCE)
    if _ID.fullmatch(name):
        return _ORIGIN + "/profile.php?id=" + name + ("&sk=" + tab if tab else "")
    if (not _HANDLE.fullmatch(name) or name in _RESERVED or name.endswith((".", ".php"))
            or ".." in name or name.isdigit()):
        raise NetworkError(_BAD_SOURCE)
    return _ORIGIN + "/" + name + ("/" + tab if tab else "")


def normalize_source(value: str) -> str:
    """Accept only known public routes. Rebuild query strings from stable IDs."""
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 4096:
        raise NetworkError(_BAD_SOURCE)
    value = value.strip()
    if _HANDLE.fullmatch(value.removeprefix("@")):
        return _profile(value.removeprefix("@"))
    if value.partition("/")[0].lower() in _HOSTS:
        value = "https://" + value
    parts, q = _parts(value)
    if parts.hostname not in _HOSTS or "//" in parts.path:
        raise NetworkError(_BAD_SOURCE)
    route, *tail = parts.path.strip("/").split("/")
    base = _ORIGIN + "/" + route
    if route == "profile.php" and not tail and _ID.fullmatch(q.get("id", "")):
        return _profile(q["id"], q.get("sk", ""))
    if route == "people" and len(tail) == 2 and _HANDLE.fullmatch(tail[0]) and _ID.fullmatch(tail[1]):
        return _profile(tail[1])
    if route in ("photo", "photo.php", "album.php") and not tail and _OBJECT.fullmatch(q.get("fbid", "")):
        return base + "?fbid=" + q["fbid"]
    if route in ("video.php", "watch") and not tail and _ID.fullmatch(q.get("v", "")):
        return base + "?v=" + q["v"]
    if route in ("story.php", "permalink.php") and not tail and _OBJECT.fullmatch(q.get("story_fbid", "")) and _ID.fullmatch(q.get("id", "")):
        return base + "?story_fbid=" + q["story_fbid"] + "&id=" + q["id"]
    if route == "reel" and len(tail) == 1 and _ID.fullmatch(tail[0]):
        return base + "/" + tail[0]
    if route == "share" and (len(tail) == 1 or len(tail) == 2 and tail[0] in {"p", "v", "r"}) and re.fullmatch(r"[a-zA-Z0-9_-]{4,120}", tail[-1]):
        return base + "/" + "/".join(tail)
    if route == "media" and tail in ([], ["set"]) and re.fullmatch(r"(?:a|pcb|pb|o|gm)\.[0-9.]{1,100}", q.get("set", "")):
        return base + "/set?set=" + q["set"]
    name = route.removeprefix("@")
    if not tail:
        return _profile(name, q.get("sk", ""))
    if len(tail) == 1 and tail[0] in _GALLERIES:
        return _profile(name, tail[0])
    owner = _ORIGIN + "/" + name if _ID.fullmatch(name) else _profile(name)
    if len(tail) == 2 and tail[0] in {"videos", "posts", "reel", "photos"} and _OBJECT.fullmatch(tail[1]):
        return owner + "/" + "/".join(tail)
    if tail[0] == "photos" and len(tail) <= 3 and re.fullmatch(r"(?:a|pcb|pb|o)\.[0-9.]{1,100}", tail[1]) and (len(tail) == 2 or _ID.fullmatch(tail[2])):
        return owner + "/" + "/".join(tail)
    raise NetworkError(_BAD_SOURCE)


def _cdn(url):
    """Keep a CDN signature intact for download, never as page provenance."""
    url = validate_public_url(url)
    parts, _ = _parts(url)
    if (not parts.hostname.endswith((".fbcdn.net", ".fbsbx.com"))
            or parts.hostname.startswith(("static.", "static-"))
            or parts.path.lower().endswith((".svg", ".js", ".css", ".html", ".m3u8", ".mpd"))
            or "/rsrc.php" in parts.path or parts.path == "/"):
        raise NetworkError("Only HTTPS Facebook media links are supported.")
    return url


def is_media_url(value: str) -> bool:
    try:
        _cdn(value)
        return True
    except ValueError:
        return False


def _read_rules(url, **kwargs):
    response = safe_http.fetch(url, allowed_hosts={urlsplit(url).hostname},
                               max_redirects=0, max_bytes=256 * 1024, timeout=8)
    if response.status == 200 and ("html" in response.headers.get("content-type", "").lower()
                                   or response.body.lstrip().startswith(b"<")):
        raise NetworkError("Facebook returned an unreadable robots policy.")
    _check_cooldown(response)
    if response.status not in {200, 401, 403, 404}:
        raise NetworkError("Could not verify Facebook's robots policy. Try later or import a saved file.")
    return response


_rules = ContextVar("facebook_robots", default=None)


@contextmanager
def batch():
    """Reuse rules and per-origin pacing for the lifetime of one worker job."""
    if _rules.get() is not None:
        yield
        return
    token = _rules.set(RobotsPolicy(robots_fetch=_read_rules))
    try:
        yield
    finally:
        _rules.reset(token)


def _request(url, *, page, max_bytes, checkpoint):
    rules = _rules.get()

    def check(target):
        checkpoint()
        if page:
            if urlsplit(target).path.lower().startswith(("/login", "/checkpoint", "/recover")):
                raise NetworkError("Facebook requires sign-in. Use an authorized export instead.")
            try:
                original, final = normalize_source(url), normalize_source(target)
            except ValueError:
                raise NetworkError("Facebook redirected outside supported public pages.") from None
            if original != final and not original.startswith(_ORIGIN + "/share/"):
                raise NetworkError("Facebook redirected to a different account or media page.")
        else:
            _cdn(target)
        if not rules.allowed(target):
            raise NetworkError(POLICY_DENIED + " Import an authorized saved page or media ZIP.")
        rules.wait(target)
        checkpoint()
        return True

    check(url)
    response = safe_http.fetch(url, max_bytes=max_bytes, timeout=15 if page else 30,
                               max_redirects=3, check_redirect=check)
    _check_cooldown(response)
    if response.status in {401, 403, 451}:
        raise NetworkError("Facebook restricted access. Use an authorized export instead.")
    if response.status != 200:
        raise NetworkError(f"Facebook returned HTTP {response.status}.")
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    return response, mime


def download(url: str, max_bytes: int = 20 * 1024 * 1024) -> tuple[bytes, str]:
    """Read one candidate. The CMS still verifies the actual file via Pillow/FFmpeg."""
    with batch():
        response, mime = _request(_cdn(url), page=False, max_bytes=max_bytes, checkpoint=lambda: None)
    if mime not in {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif",
                    "image/bmp", "image/tiff", "video/mp4", "video/webm", "video/quicktime"}:
        raise NetworkError("Facebook did not return a supported photo or video.")
    if not response.body or len(response.body) > max_bytes:
        raise NetworkError("Facebook returned empty or oversized media.")
    return response.body, mime


def _profile_scope(url):
    """Map profile roots, tabs and detail pages to a user without guessing aliases."""
    p, q = _parts(url)
    name, *tail = p.path.strip("/").split("/")
    if name == "profile.php":
        return q["id"], q.get("sk", "")
    if name in _RESERVED or name.endswith(".php") or name == "media":
        return "", "detail"
    return name, (tail[0] if len(tail) == 1 else "detail" if tail else "")


def _related(link, current, kind):
    """Follow same-user galleries, their entries and same-page pagination only."""
    if not isinstance(link, str) or not link or len(link) > 4096:
        return
    try:
        raw = urljoin(current, link)
        target = normalize_source(raw)
        _, params = _parts(raw)
    except ValueError:
        return
    if target == current:
        cursor = {k: v for k, v in params.items() if k in {"page", "startindex", "offset", "after", "cursor"}
                  and re.fullmatch(r"[A-Za-z0-9_+=/-]{1,512}", v)}
        if cursor:
            return target + ("&" if "?" in target else "?") + urlencode(sorted(cursor.items()))
        return
    owner, tab = _profile_scope(current)
    candidate, destination = _profile_scope(target)
    if not owner or tab == "detail" or owner != candidate:
        return
    if tab and destination != "detail":
        return
    if (kind == "video" and "/photos" in target) or (kind == "image" and ("/videos" in target or "/reel" in target)):
        return
    if destination:
        return target


_IGNORE = re.compile(r"\b(?:avatar|emoji|logo|icon|navigation|suggestions?|suggested|recommendations?|"
                     r"comments?|sponsored|profile (?:photo|picture)|people you may know)\b", re.I)


def _ignored(tag, page, owner):
    for depth, node in enumerate(chain((tag,), tag.parents)):
        if depth >= 48:
            return True
        if node.name in {"aside", "nav", "footer", "template", "noscript", "form"}:
            return True
        if node.get("role") in ("navigation", "banner", "complementary", "menu") or node.get("aria-hidden") == "true":
            return True
        if owner and node.name == "a" and node is not tag and node.get("href"):
            try:
                target = urljoin(page, node["href"])
                if not is_media_url(target):
                    linked_owner, _ = _profile_scope(normalize_source(target))
                    if linked_owner and linked_owner != owner:
                        return True
            except ValueError:
                return True
        text = " ".join(str(node.get(key, ""))[:250] for key in ("alt", "aria-label", "id", "class"))
        if _IGNORE.search(text.replace("_", " ").replace("-", " ")):
            return True
        if node.name == "body":
            break
    return False


def _image_candidates(tag):
    """Prefer one large variant from a responsive image."""
    sizes = []
    for key in ("srcset", "data-srcset"):
        for source in str(tag.get(key, "")).split(",", 32)[:32]:
            parts = source.split()
            if len(parts) == 2 and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,2})?[wx]", parts[1]):
                sizes.append((float(parts[1][:-1]), parts[0]))
    yield from (url for _, url in sorted(sizes, reverse=True))
    for key in ("data-original", "data-src", "data-lazy-src", "src"):
        yield tag.get(key)


def _structured_media(value, depth=0):
    """Read schema.org media at the top level and in explicit content fields."""
    if depth > 8:
        return
    if isinstance(value, list):
        for child in value[:200]:
            yield from _structured_media(child, depth + 1)
    if not isinstance(value, dict):
        return
    typ = value.get("@type")
    if typ in ("VideoObject", "ImageObject", "Photograph"):
        yield ("video" if typ == "VideoObject" else "image"), value.get("contentUrl") or value.get("url")
    for key in ("@graph", "mainEntity", "associatedMedia", "image", "video", "itemListElement", "item"):
        child = value.get(key)
        if key in ("image", "video"):
            for item in (child[:200] if isinstance(child, list) else [child]):
                if isinstance(item, str):
                    yield key, item
                elif isinstance(item, dict):
                    yield key, item.get("contentUrl") or item.get("url")
        elif isinstance(child, (dict, list)):
            yield from _structured_media(child, depth + 1)


def _extract(html, page, selected):
    if html.count("<") > 50000:
        raise NetworkError("This Facebook page is too complex to scan. Try an individual post.")
    soup = BeautifulSoup(html, "html.parser")
    owner, _ = _profile_scope(page)
    title = soup.title.get_text(" ", strip=True)[:180] if soup.title else ""
    if (re.search(r"\b(?:log ?in|sign ?in|create an account|security check|captcha)\b", title, re.I)
            or soup.find("form", id="login_form") or soup.find("input", type="password")):
        raise NetworkError("Facebook requires sign-in. Use an authorized export instead.")
    if re.search(r"\b(?:content (?:isn't|is not) available|page not found|temporarily blocked)\b", title, re.I):
        raise NetworkError("Facebook did not make this page available.")
    links, media = [], []

    def add(kind, *variants):
        if selected not in ("both", kind) or len(media) >= 300:
            return
        for url in variants:
            if not isinstance(url, str):
                continue
            try:
                url = _cdn(urljoin(page, url))
            except ValueError:
                continue
            media.append({"kind": kind, "url": url, "source": page,
                          "title": "Facebook photo" if kind == "image" else "Facebook video"})
            return

    for meta in soup.find_all("meta", content=True, limit=120):
        key = str(meta.get("property") or meta.get("name")).lower()
        if key in {"og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src"}:
            add("image", meta["content"])
        if key in {"og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream"}:
            add("video", meta["content"])
    for tag in soup.find_all(["img", "video", "a", "link"], limit=1200):
        if tag.name == "link" and "next" not in tag.get("rel", []):
            continue
        if _ignored(tag, page, owner):
            continue
        if tag.name in ("a", "link"):
            href = tag.get("href")
            other = _related(href, page, selected)
            if other and len(links) < 200:
                if tag.name == "link" or "next" in tag.get("rel", []):
                    links.insert(0, other)
                else:
                    links.append(other)
            if isinstance(href, str) and is_media_url(href):
                path = urlsplit(href).path.lower()
                if path.endswith((".mp4", ".mov", ".webm", ".m4v")):
                    add("video", href)
                elif path.endswith((".png", ".webp", ".jpeg", ".jpg", ".gif", ".avif")):
                    add("image", href)
            continue
        if tag.name == "img":
            if any(re.fullmatch(r"[0-9]{1,2}", str(tag.get(dim))) for dim in ("width", "height")):
                continue
            add("image", *_image_candidates(tag))
        elif tag.name == "video":
            add("video", tag.get("src"), *(src.get("src") for src in tag.find_all("source", limit=12)))
    for script in soup.find_all("script", type="application/ld+json", limit=24):
        raw = script.string or ""
        if len(raw) > 256 * 1024:
            continue
        try:
            for kind, url in _structured_media(json.loads(raw)):
                add(kind, url)
        except (ValueError, RecursionError):
            continue
    return media, links


def discover(source: str, *, kind: str = "both", limit: int = 50, max_pages: int = 8,
             checkpoint=lambda: None) -> dict:
    """Inspect public pages in order. Keep partial discoveries on ordinary child errors."""
    if kind not in ("both", "image", "video"):
        raise ValueError("Select photos, videos or both.")
    limit, max_pages = max(1, min(200, int(limit))), max(1, min(25, int(max_pages)))
    queue = deque([normalize_source(source)])
    media, warnings = [], []
    seen, found = set(), set()
    deadline = time.monotonic() + 180
    with batch():
        while queue and len(seen) < max_pages and len(media) < limit:
            if time.monotonic() >= deadline:
                warnings.append("Reached the three-minute page scan limit.")
                break
            url = queue.popleft()
            if url in seen:
                continue
            seen.add(url)
            try:
                response, mime = _request(url, page=True, max_bytes=3 * 1024 * 1024, checkpoint=checkpoint)
                if mime not in ("text/html", "application/xhtml+xml"):
                    raise NetworkError("Facebook did not return an HTML page.")
                page = normalize_source(response.url)
                items, links = _extract(response.text, page, kind)
            except RateLimited:
                raise
            except NetworkError as exc:
                if len(seen) == 1:
                    raise
                warnings.append(str(exc))
                break
            for item in items:
                if item["url"] not in found:
                    found.add(item["url"])
                    media.append(item)
                    if len(media) == limit:
                        break
            for target in links:
                if target not in seen and target not in queue and len(queue) < 200:
                    queue.append(target)
    if len(media) >= limit:
        warnings.append("Reached the requested media limit.")
    elif queue and len(seen) >= max_pages:
        warnings.append("Reached the page scan limit.")
    if not media:
        warnings.append("No matching media in public HTML. Dynamic or sign-in-only content needs an authorized export.")
    return {"media": media, "warnings": warnings, "pages": len(seen)}
