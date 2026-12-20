"""One public TikTok profile page or a pasted list of post links.

Only read links and post captions. Never follow short links, execute scripts,
request a private feed, or keep a signed media address.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, SoupStrainer

from . import safe_http
from .connectors import RobotsPolicy
from .safe_http import NetworkError
from .tiktok_archive import normalize_handle


HOST = "www.tiktok.com"
ORIGIN = "https://" + HOST
_LINK = re.compile(r"/@([A-Za-z0-9._]{1,30})/(video|photo)/([0-9]{1,64})/?")
_FALLBACK = "Paste post links, choose TikTok data or import a media ZIP."


class Blocked(NetworkError):
    """Stop the batch when the host denies access or requests a pause."""


def _post(raw):
    if not isinstance(raw, str) or len(raw) > 4096:
        raise ValueError
    raw = raw.strip()
    safe_http.validate_public_url(raw)
    parts = urlsplit(raw)
    match = _LINK.fullmatch(parts.path)
    if (parts.scheme != "https" or parts.netloc.lower() not in {HOST, "tiktok.com", "m.tiktok.com"}
            or not match):
        raise ValueError
    name, kind, post_id = match.groups()
    handle = normalize_handle(name)
    return handle, {"id": post_id, "share_url": f"{ORIGIN}/@{handle}/{kind}/{post_id}"}


def parse_links(links):
    """Validate the entire batch before processing it. Preserve first-seen order."""
    if not isinstance(links, list) or not 1 <= len(links) <= 100:
        raise ValueError("Submit 1–100 TikTok post links.")
    profile, posts = None, {}
    for index, raw in enumerate(links, 1):
        try:
            author, post = _post(raw)
        except ValueError:
            raise ValueError(f"Link {index} must be a full HTTPS TikTok link to "
                             "/@username/video/ID or /@username/photo/ID.") from None
        if profile is not None and author != profile:
            raise ValueError(f"Link {index} belongs to a different profile. Import one profile at a time.")
        profile = author
        posts.setdefault(post["id"], post)
    return list(posts.values())


def _check_access(status):
    if status == 429:
        raise Blocked("TikTok is limiting requests. Try again later.")
    if status in (401, 403, 451):
        raise Blocked(f"TikTok restricted access (HTTP {status}).")


def public_rules():
    """Cache rules and request pacing within a job, only for the public HTML host."""
    def read_rules(robots_url, **_):
        response = safe_http.fetch(robots_url, allowed_hosts={HOST}, max_redirects=0,
                                   max_bytes=256 * 1024, timeout=6)
        _check_access(response.status)
        if response.status == 200 and ("html" in response.headers.get("content-type", "").lower()
                                       or response.body.lstrip().startswith(b"<")):
            raise Blocked("TikTok did not return a readable robots policy.")
        return response

    return RobotsPolicy(robots_fetch=read_rules)


def read_public_page(url, *, rules=None):
    """Allow only a TikTok profile or post. Never follow a switch to another page."""
    if (not isinstance(url, str) or not url.startswith(ORIGIN + "/@") or len(url) > 256
            or "?" in url or "#" in url or url != url.strip()):
        raise NetworkError("Use a canonical TikTok profile or post URL.")
    try:
        if _LINK.fullmatch(url[len(ORIGIN):]):
            _post(url)
        else:
            normalize_handle(url)
    except ValueError:
        raise NetworkError("Use a canonical TikTok profile or post URL.") from None
    rules = rules or public_rules()
    path = url.lower().removesuffix("/")

    def allowed(target):
        if urlsplit(target).path.lower().startswith(("/login", "/captcha", "/verify")):
            raise Blocked("TikTok requested sign-in or verification.")
        if target.lower() not in (path, path + "/"):
            return False
        if not rules.allowed(target):
            raise Blocked("TikTok's robots policy disallows this request.")
        rules.wait(target)
        return True

    allowed(url)
    page = safe_http.fetch(url, allowed_hosts={HOST}, max_redirects=1, check_redirect=allowed,
                           max_bytes=3 * 1024 * 1024, timeout=15, headers={"Accept": "text/html"})
    _check_access(page.status)
    if page.status != 200:
        raise NetworkError(f"TikTok did not provide a public page (HTTP {page.status}).")
    mime = page.headers.get("content-type", "").partition(";")[0].lower().strip()
    if mime not in {"text/html", "application/xhtml+xml"}:
        raise NetworkError("TikTok did not return an HTML page.")
    return page.text


def _records(obj, depth=0):
    """Only inspect known post containers and structured data, never arbitrary JS."""
    if depth > 8:
        return
    if isinstance(obj, list):
        for entry in obj[:500]:
            yield from _records(entry, depth + 1)
    elif isinstance(obj, dict):
        yield obj
        items = obj.get("ItemModule")
        if isinstance(items, dict):
            for entry in list(items.values())[:500]:
                if isinstance(entry, dict):
                    yield entry
        for key in ("__DEFAULT_SCOPE__", "webapp.user-post", "itemList", "item_list",
                    "itemStruct", "@graph", "mainEntity", "itemListElement", "item"):
            if key in obj:
                yield from _records(obj[key], depth + 1)


def _embedded_post(entry, handle):
    # A plain numeric ID is insufficient. Require an explicit author and
    # post body, or a complete post URL which goes through the same parser.
    if any(entry.get(flag) for flag in ("privateItem", "isPrivate", "secret")):
        return
    author = entry.get("author")
    if isinstance(author, dict):
        if author.get("privateAccount"):
            return
        author = author.get("uniqueId")
    post_id = entry.get("id")
    link = entry.get("shareUrl") or entry.get("share_url") or entry.get("url")
    if isinstance(author, str) and author.lower().removeprefix("@") != handle:
        return
    if link is None and isinstance(author, str) and isinstance(post_id, (str, int)):
        if isinstance(entry.get("imagePost"), dict):
            kind = "photo"
        elif isinstance(entry.get("video"), dict):
            kind = "video"
        else:
            return
        link = f"{ORIGIN}/@{handle}/{kind}/{post_id}"
    try:
        name, post = _post(link)
    except ValueError:
        return
    if name != handle or (post_id is not None and str(post_id) != post["id"]):
        return
    desc = entry.get("desc") or entry.get("description")
    if isinstance(desc, str) and desc.strip() and not re.search(r"[\x00\ud800-\udfff]", desc):
        post["video_description"] = desc.strip()[:5000]
        post["title"] = " ".join(desc.split())[:300]
    return post


def _extract(html, handle, limit):
    if html.count("<") > 50000:
        raise NetworkError("This profile page is too complex to scan.")
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(["a", "script", "title", "link", "input"]))
    title = soup.title.get_text(" ", strip=True)[:200] if soup.title else ""
    if (re.search(r"\b(log ?in|sign ?in|security check|captcha|page not found)\b", title, re.I)
            or soup.find("input", type="password")):
        raise Blocked("TikTok restricted access to the profile.")
    canonical = soup.find("link", rel="canonical", href=True)
    if canonical:
        href = canonical["href"]
        if normalize_handle(ORIGIN + href if href.startswith("/@") else href) != handle:
            raise NetworkError("TikTok returned a different profile.")
    posts = {}
    for anchor in soup.find_all("a", href=True, limit=2500):
        link = anchor["href"]
        if link.startswith("/@"):
            link = ORIGIN + link
        try:
            name, post = _post(link)
        except ValueError:
            continue
        if name == handle:
            posts.setdefault(post["id"], post)
            if len(posts) == limit:
                break
    for script in soup.find_all("script", limit=100):
        if (script.get("type") not in {"application/ld+json", "application/json"}
                and script.get("id") not in {"SIGI_STATE", "__UNIVERSAL_DATA_FOR_REHYDRATION__"}):
            continue
        raw = script.string or ""
        if (len(raw) > 2 * 1024 * 1024 or raw.count(",") > 80000
                or raw.count("{") + raw.count("[") > 30000):
            continue
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        for record in _records(data):
            post = _embedded_post(record, handle)
            if not post:
                continue
            existing = posts.get(post["id"])
            if existing is not None and post["share_url"] == existing["share_url"]:
                existing.update(post)
            elif existing is None and len(posts) < limit:
                posts[post["id"]] = post
    if not posts:
        raise NetworkError("No matching posts were visible on TikTok's public profile page.")
    return list(posts.values())


def discover(handle, *, limit=100, rules=None):
    """Public HTML only. A profile page can expose fewer posts than the account has."""
    handle = normalize_handle(handle)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Select 1–100 TikTok posts.")
    try:
        return _extract(read_public_page(f"{ORIGIN}/@{handle}", rules=rules), handle, limit)
    except NetworkError as exc:
        raise type(exc)(f"{exc} {_FALLBACK}") from None
    except (ValueError, RecursionError, AssertionError):
        raise NetworkError("TikTok returned an unreadable profile. " + _FALLBACK) from None
