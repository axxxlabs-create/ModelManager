"""Provider adapters and authorized public-page discovery.

API credentials stay on the server. Provider results are normalized
into source links, media references and *unverified* name hints. A connector can
never establish a person's identity, consent, age or physical measurements.
"""
from __future__ import annotations

from collections import deque
from datetime import date
from functools import lru_cache
import hashlib
import hmac
import html as html_module
from itertools import chain, islice
import json
import math
import os
import re
import time
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup, CData, NavigableString

from .robots import ignore_robots
from .safe_http import NetworkError, USER_AGENT, fetch, validate_public_url

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v", ".ogv"}
MAX_ITEMS = 200
MAX_PAGES = 25
MAX_MEDIA_HINTS = 6
# A hostile page can expand a tiny srcset using a very long base URL.
# This is a per-response parser safeguard, independent of site totals.
MAX_EXPANDED_URL_BYTES = 32 * 1024 ** 2
ACCOUNT_HINT_METHODS = {"authorized_api.display_name", "authorized_api.page_name", "public_api.blog_name"}

# mode describes the actual implementation, not an implied universal scraper.
SOURCES = [
    ("telegram", "Telegram", "official_api", ("MM_TELEGRAM_BOT_TOKEN", "MM_TELEGRAM_CHAT_IDS"), "Bot updates from explicitly allowed chats; not a user-account or channel-history scraper.", "https://core.telegram.org/bots/api", ("t.me", "telegram.me", "telegram.org")),
    ("tiktok", "TikTok", "official_api", ("MM_TIKTOK_ACCESS_TOKEN",), "Save the authorized account’s profile, statistics and public video details according to its granted permissions.", "https://developers.tiktok.com/doc/display-api-overview", ("tiktok.com",)),
    ("facebook", "Facebook", "official_api", ("MM_FACEBOOK_PAGE_TOKEN", "MM_FACEBOOK_PAGE_ID", "MM_META_GRAPH_VERSION"), "The Page API reads uploaded photos with a token. Facebook bulk download uses public pages or saved files without a key.", "https://developers.facebook.com/docs/graph-api/reference/page/photos/", ("facebook.com", "fb.com", "fb.watch", "fb.me")),
    ("instagram", "Instagram", "official_api", ("MM_INSTAGRAM_ACCESS_TOKEN", "MM_INSTAGRAM_USER_ID", "MM_META_GRAPH_VERSION"), "Media from the configured professional account through Instagram Login. Missing media URLs remain source links.", "https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login", ("instagram.com", "instagr.am")),
    ("bigo", "Bigo Live", "manual", (), "Import an authorized export or upload files and retain source links. No automated adapter is bundled.", "https://www.bigo.tv/", ("bigo.tv", "bigolive.tv")),
    ("scoopz", "Scoopz", "manual", (), "Upload authorized media or save source links; no automated adapter is bundled.", "https://www.scoopzapp.com/", ("scoopzapp.com", "scoopz.com")),
    ("tinder", "Tinder", "manual", (), "Import your own exported files and source links. No private-profile search, scraping or login automation.", "https://www.help.tinder.com/", ("tinder.com", "gotinder.com")),
    ("pof", "Plenty of Fish", "manual", (), "Import your own exported files and source links. No private-profile scraper.", "https://help.pof.com/", ("pof.com",)),
    ("onlyfans", "OnlyFans", "manual", (), "Look up public profile details in the model editor by handle, or paste authorized text. Media imports use saved links or uploads.", "https://onlyfans.com/", ("onlyfans.com",)),
    ("freeones", "FreeOnes", "manual", (), "Look up public bio details in the model editor by name or URL. Media imports use saved links or uploads.", "https://www.freeones.com/", ("freeones.com",)),
    ("babes", "Babes", "manual", (), "Source-link catalog and authorized uploads; no site-specific crawler is bundled.", "https://www.babes.com/", ("babes.com",)),
    ("sexcom", "sex.com", "manual", (), "Source-link catalog and authorized uploads; no automated collection is bundled.", "https://www.sex.com/", ("sex.com",)),
    ("babepedia", "Babepedia / Babespedia", "manual", (), "Look up public profile details in the model editor by name or URL. Media imports use saved links or uploads.", "https://www.babepedia.com/", ("babepedia.com", "babespedia.com")),
    ("babology", "Babology", "manual", (), "Source-link catalog and authorized uploads; no verified automated adapter is bundled.", "https://babology.com/", ("babology.com",)),
    ("pinterest", "Pinterest", "official_api", ("MM_PINTEREST_ACCESS_TOKEN",), "Read Pins owned by the authorized token account through API v5.", "https://developers.pinterest.com/docs/api/v5/pins-list/", ("pinterest.com", "pin.it")),
    ("tumblr", "Tumblr", "official_api", ("MM_TUMBLR_API_KEY",), "Read a public Tumblr blog through API v2. The operator must have permission to reuse imported media.", "https://github.com/tumblr/docs/blob/master/api.md", ("tumblr.com", "tmblr.co")),
    ("pornhub", "Pornhub", "manual", (), "Source-link catalog and authorized files; no site-specific automated collector.", "https://www.pornhub.com/", ("pornhub.com", "pornhub.org")),
    ("eporner", "Eporner", "manual", (), "Administrators can import private model drafts from three filtered directory pages or saved HTML and MHTML files.", "https://www.eporner.com/", ("eporner.com",)),
    ("xhamster", "xHamster", "manual", (), "Source-link catalog and authorized files; no site-specific automated collector.", "https://xhamster.com/", ("xhamster.com",)),
    ("google_images", "Google Images", "existing_customer_api", ("MM_GOOGLE_API_KEY", "MM_GOOGLE_CSE_ID"), "Custom Search JSON image results for existing eligible customers only; Google says this API ends January 1, 2027. Search links remain available.", "https://developers.google.com/custom-search/v1/overview", ("google.com", "images.google.com")),
    ("duckduckgo_images", "DuckDuckGo Images", "search_link", (), "Open a model profile and choose DuckDuckGo images to search its name with saved keywords and download permitted images without an API key. Browser search links remain available.", "https://duckduckgo.com/", ("duckduckgo.com",)),
    ("yandex_images", "Yandex Images", "search_link", (), "Open an image-search link, then import individual authorized source URLs. No automated search scraping.", "https://yandex.com/images/", ("yandex.com", "yandex.ru")),
    ("reddit", "Reddit", "manual", (), "Authorized Reddit r/ and u/ bulk imports and saved media archives.", "https://redditinc.com/policies/user-agreement", ("reddit.com", "redd.it")),
    ("web", "Authorized public website", "public_web", (), "Administrators can crawl a single origin with a page limit or until all links are visited. Requires rights confirmation.", "https://www.rfc-editor.org/rfc/rfc9309", ()),
]
ALIASES = {"bigo_live": "bigo", "bigo live": "bigo", "only fans": "onlyfans", "sex.com": "sexcom", "babespedia": "babepedia", "pof.com": "pof", "google": "google_images", "google images": "google_images", "duckduckgo": "duckduckgo_images", "yandex": "yandex_images"}


SOURCE_NAMES = {source[0]: source[1] for source in SOURCES}
_SPECIAL = {
    "reddit": ("reddit_bulk", "Import r/ communities or u/ profiles without keys if Reddit has authorized scraping. Otherwise use saved media ZIPs or MHTML files."),
    "eporner": ("eporner_models", "Administrators can import model names and profile links from the filtered directory or from saved HTML and MHTML pages."),
    "facebook": ("facebook_bulk", "Import a saved page or media ZIP, or try permitted public sources and direct media links."),
    "tiktok": ("tiktok_album", "Choose a model and add public posts, pasted links or a media ZIP to a private album."),
    "onlyfans": ("profile", "Preview a public creator bio by handle or paste authorized text. Import media from your files."),
    "freeones": ("profile", "Preview a public bio by name or URL, or paste authorized text in the profile editor."),
    "babepedia": ("profile", "Preview a public profile or paste authorized bio text. Review details before saving."),
    "web": ("website", "Save a link, read public page metadata or scan a permitted website. You can also import a saved page."),
}
_NOTES = {
    "telegram": "Upload photos and videos from your chat export or save individual message links.",
    "instagram": "Upload exported photos and videos, import a saved page with embedded media or bookmark a post.",
    "pinterest": "Import your saved Pin images or keep links to the original Pins.",
    "tumblr": "Upload photos and videos from a blog export or save individual post links.",
    "tinder": "Choose media you can use from your own export. Leave private messages out.",
    "pof": "Choose media you can use from your own export. Leave private messages out.",
}


def keyless_options(identifier):
    # The same labels drive both the phone UI and the Termux menu. These paths
    # remain available even when an optional provider token exists or expires.
    actions = ["upload", "archive", "bookmark"]
    if identifier in _SPECIAL:
        first, description = _SPECIAL[identifier]
        actions.insert(0, first)
    elif identifier.endswith("_images"):
        actions.insert(0, "search")
        description = "Search in your browser. Save an original source link or import permitted files."
    else:
        description = _NOTES.get(identifier, "Upload permitted media, import a ZIP or saved page, or keep a source link.")
    if identifier == "duckduckgo_images":
        description = "Open a model profile and choose DuckDuckGo images to search its name with saved keywords. Browser links and file imports are also available."
    elif identifier.endswith("_images"):
        description = "Search in your browser, then paste an original page or direct image URL. You can also import files."
    elif identifier not in _SPECIAL:
        description = "Download media from a public page or direct file URL. " + _NOTES.get(
            identifier, "If the site limits access, use files you have permission to store.")
    return (actions if identifier == "reddit" else ["public_media", *actions]), description


def provider_apis_enabled() -> bool:
    # Credentials from a previous installation never opt an operator in.
    return os.environ.get("MM_ENABLE_PROVIDER_APIS") == "1"


def require_provider_apis():
    if not provider_apis_enabled():
        raise ValueError("Account sync is off. Use Import URLs, Upload media or Import archive.")


def registry() -> list[dict]:
    result = []
    for identifier, name, mode, variables, description, docs, _domains in SOURCES:
        if not provider_apis_enabled():
            actions, how = keyless_options(identifier)
            result.append(dict(id=identifier, name=name, mode="public_media", status="ready",
                               default_mode="keyless", requires_credentials=False, keyless_actions=actions,
                               keyless_description=how, configured=False, description=how, docs_url="",
                               fields=[], credential_fields=[], api_status="disabled", api_configured=False,
                               api_requires_credentials=False))
            continue
        configured = all(bool(os.environ.get(v, "").strip()) for v in variables)
        if identifier == "tiktok":
            from .tiktok_credentials import get_credentials
            try:
                configured = bool(get_credentials().get("access_token"))
            except (ValueError, OSError):
                configured = False
        if not variables:
            configured = mode == "public_web"
        status = "ready" if configured else ("needs_credentials" if variables else "manual")
        if identifier == "google_images":
            status = "retired" if date.today() >= date(2027, 1, 1) else ("existing_customers_only" if configured else "needs_existing_credentials")
            if status == "retired":
                configured = False
        actions, how = keyless_options(identifier)
        result.append({"id": identifier, "name": name, "mode": mode, "status": "ready",
                       "default_mode": "keyless", "requires_credentials": False,
                       "keyless_actions": actions, "keyless_description": how,
                       "configured": configured, "description": description, "docs_url": docs,
                       "fields": list(variables), "credential_fields": list(variables),
                       "api_status": status if variables else "not_applicable",
                       "api_configured": bool(variables and configured),
                       "api_requires_credentials": bool(variables)})
    return result


def platform_for_url(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return "web"
    for identifier, _, _, _, _, _, domains in SOURCES:
        if any(host == d or host.endswith("." + d) for d in domains):
            return identifier
    return "web"


def _empty(platform: str, title: str = "", description: str = "") -> dict:
    return {"platform": platform, "title": title[:500], "description": description[:2000],
            "name_hints": [], "evidence_hints": [], "media": [], "links": [], "warnings": []}


def _text(value, limit=500) -> str:
    if not isinstance(value, str):
        return ""
    plain = value[:20000]
    plain = BeautifulSoup(plain, "html.parser").get_text(" ", strip=True) if "<" in plain and ">" in plain else html_module.unescape(plain)
    return re.sub(r"\s+", " ", plain).strip()[:limit]


def _valid_ref(value: str, base: str | None = None) -> str | None:
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        safe = validate_public_url(urljoin(base, value) if base else value)
        # Provider credentials must never become persisted source/media URLs.
        if any(key.casefold() in {"access_token", "api_key", "apikey", "client_secret", "password"} for key, _ in parse_qsl(urlsplit(safe).query)):
            return None
        return safe
    except ValueError:
        return None


def _add_media(result: dict, url: str, kind: str, title: str, source: str, **extra):
    safe = _valid_ref(url)
    source = _valid_ref(source) or ""
    if not safe:
        return
    for item in result["media"]:
        if item["url"] == safe:
            # An image often appears in both HTML and JSON-LD. Enrich its
            # original record only on the same page, never from another page.
            return item if item["source_url"] == source else None
    if len(result["media"]) >= MAX_ITEMS:
        return
    item = {"url": safe, "kind": kind, "title": _text(title), "source_url": source, "name_hints": [], **extra}
    result["media"].append(item)
    return item


def _hint(result: dict, value: str, source: str, method: str):
    limit = 30 if "media" in result else MAX_MEDIA_HINTS
    if len(result["name_hints"]) >= limit:
        return
    name = _text(value, 121)
    if not 2 <= len(name) <= 120 or len(name.split()) > 12:
        return
    source = _valid_ref(source)
    if not source or len(source) > 2048:
        return
    for existing in result["name_hints"]:
        if existing["name"].casefold() == name.casefold() and existing["source_url"] == source:
            ranks = {"page_title_hint": 0, "author_metadata": 1, "profile_metadata": 2, "schema.org/Person.name": 3}
            if ranks.get(method, 4) > ranks.get(existing["method"], 4):
                existing["method"] = method
            return
    result["name_hints"].append({"name": name, "source_url": source, "method": method, "status": "unverified"})


def _labels(target, source, method, *values):
    """Only explicit, complete Model/Model name lines. Ignore free text."""
    for value in values:
        if not isinstance(value, str):
            continue
        if len(value) > 4096:
            value = value[:4096].rpartition("\n")[0]  # Never parse a cut-off label.
        for line in value.splitlines()[:16]:
            match = re.fullmatch(r"\s*model(?:\s+name)?\s*[:=]\s*(@?[\w.'’ -]{2,120})", line, re.I)
            if match and any(ch.isalpha() for ch in match[1]):
                _hint(target, match[1], source, method)


def _post_hints(result, source, *captions, username=None):
    """Keep a post and its derivatives together, independent of other posts."""
    post = {"name_hints": []}
    _labels(post, source, "caption.model_label", *captions)
    if username:
        _hint(post, username, source, "authorized_api.username")
    for hint in post["name_hints"]:
        _hint(result, hint["name"], hint["source_url"], hint["method"])
    # These connectors each collect exactly one configured publishing account.
    for hint in result["name_hints"]:
        if hint["method"] in ACCOUNT_HINT_METHODS:
            _hint(post, hint["name"], hint["source_url"], hint["method"])
    return post["name_hints"]


def _measurement_hint(result, field, value, source, subject_name=""):
    """Retain explicit Person measurements as evidence, never infer them."""
    if len(result["evidence_hints"]) >= 30:
        return
    raw_value, unit = value, ""
    if isinstance(value, dict):
        raw_value = value.get("value")
        unit = _text(value.get("unitCode") or value.get("unitText") or "", 40)
    if not isinstance(raw_value, (str, int, float)) or isinstance(raw_value, bool):
        return
    if isinstance(raw_value, int) and abs(raw_value) >= 10**100:
        return
    if isinstance(raw_value, float) and not math.isfinite(raw_value):
        return
    raw_text = _text(str(raw_value), 100)
    if not raw_text:
        return
    stored_field = field
    stored_value = (raw_text + (" " + unit if unit else "")).strip()
    # Unit conversion uses only explicitly supplied units. No unit is assumed.
    conversions = {"height": {"cmt": 1.0, "cm": 1.0, "centimeter": 1.0, "centimeters": 1.0,
                               "mtr": 100.0, "m": 100.0, "meter": 100.0, "meters": 100.0,
                               "inh": 2.54, "in": 2.54, "inch": 2.54, "inches": 2.54},
                   "weight": {"kgm": 1.0, "kg": 1.0, "kilogram": 1.0, "kilograms": 1.0,
                               "lbr": 0.45359237, "lb": 0.45359237, "lbs": 0.45359237}}
    factor = conversions.get(field, {}).get(unit.casefold())
    if factor is not None:
        try:
            numeric = float(raw_value) * factor
            if math.isfinite(numeric) and numeric > 0:
                stored_field = "height_cm" if field == "height" else "weight_kg"
                stored_value = format(numeric, ".4g")
        except (TypeError, ValueError):
            pass
    evidence = {"field": stored_field, "value": stored_value, "source_url": source,
                "subject_name": _text(subject_name, 120), "method": "schema.org/Person." + field,
                "status": "unverified"}
    if evidence not in result["evidence_hints"]:
        result["evidence_hints"].append(evidence)


class RobotsPolicy:
    def __init__(self, robots_fetch=None, *, strict=False):
        self.strict = strict
        self._robots_fetch = robots_fetch or fetch
        self._cache = {}
        self._last_fetch = {}

    @staticmethod
    def origin(url):
        p = urlsplit(url)
        return f"{p.scheme}://{p.netloc}"

    def policy(self, url):
        # Some readers outlive a request. Never cache the override as a site rule.
        # Both allowed() and wait() enter here. wait() retains its base pacing.
        if not self.strict and ignore_robots():
            return True
        origin = self.origin(url)
        if origin not in self._cache:
            robot_url = origin + "/robots.txt"
            response = self._robots_fetch(robot_url, max_bytes=256 * 1024, timeout=10, max_redirects=2)
            if response.status == 404:
                self._cache[origin] = True
            elif response.status in {401, 403} or response.status >= 400:
                self._cache[origin] = False
            elif response.status == 200:
                rp = RobotFileParser()
                rp.set_url(robot_url)
                rp.parse(response.text.splitlines())
                self._cache[origin] = rp
            else:
                self._cache[origin] = False
        return self._cache[origin]

    def allowed(self, url):
        policy = self.policy(url)
        return policy if isinstance(policy, bool) else policy.can_fetch(USER_AGENT, url)

    def wait(self, url):
        origin = self.origin(url)
        policy = self.policy(url)
        delay = 1
        if not isinstance(policy, bool):
            delay = max(1, policy.crawl_delay(USER_AGENT) or policy.crawl_delay("*") or 1)
        if delay > 30:
            raise NetworkError("The website requests a crawl delay beyond this job's limit; import individual files manually")
        previous = self._last_fetch.get(origin)
        if previous is not None:
            remaining = delay - (time.monotonic() - previous)
            if remaining > 0:
                time.sleep(remaining)
        self._last_fetch[origin] = time.monotonic()


def _owned_descendants(tag):
    """Skip nested owners in malformed galleries, without recursing on the stack."""
    stack = [iter(tag.children)]
    while stack:
        node = next(stack[-1], None)
        if node is None:
            stack.pop()
        elif node.name != tag.name:
            yield node
            if node.name and node.contents:
                stack.append(iter(node.children))


def _media_link_title(tag):
    """Keep only the input length that _text will process."""
    parts = []
    remaining = 20000
    for node in _owned_descendants(tag):
        if type(node) in (NavigableString, CData):
            part = node.strip()
            if part:
                parts.append(part[:remaining])
                remaining -= len(part) + 1
                if remaining <= 0:
                    break
    return " ".join(parts)


def _extract_page(html: str | BeautifulSoup, url: str, *, unlimited: bool = False) -> dict:
    """Extract one response. Unlimited discovery is opt-in for recursive crawls."""
    def cap(count):
        return None if unlimited else count

    soup = html if isinstance(html, BeautifulSoup) else BeautifulSoup(html, "html.parser")
    meta = {}
    previews = {}
    images = ("og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src")
    videos = ("og:video", "og:video:url", "og:video:secure_url")
    for tag in soup.find_all("meta"):
        key = (tag.get("property") or tag.get("name") or tag.get("itemprop") or "").lower()
        if isinstance(tag.get("content"), str):
            meta.setdefault(key, tag["content"])
            if unlimited and (key in images or key in videos):
                previews.setdefault(key, []).append(tag["content"])
    title = _text(meta.get("og:title") or (soup.title.get_text(" ", strip=True) if soup.title else url))
    result = _empty(platform_for_url(url), title, _text(meta.get("description") or meta.get("og:description") or "", 2000))
    # Index this page only. Distinct pages must never share hints or media records.
    by_url = {}
    seen_links = set()
    source = _valid_ref(url) or ""
    expanded = 0

    def check_expansion(value):
        nonlocal expanded
        if unlimited:
            expanded += len(value.encode("utf-8"))
            if expanded > MAX_EXPANDED_URL_BYTES:
                raise NetworkError("The links on this page expand beyond the parser's memory budget.")

    @lru_cache(maxsize=256)
    def page_ref(raw):
        return _valid_ref(raw, url)

    @lru_cache(maxsize=64)
    def label(raw):
        return _text(raw)

    def add_media(safe, kind, raw_title):
        # Every caller resolves through _valid_ref, including the fallback link.
        if not safe or len(safe) > 4096:
            return None
        if safe in by_url:
            return by_url[safe]
        if not unlimited and len(by_url) >= MAX_ITEMS:
            return None
        check_expansion(safe)
        item = {"url": safe, "kind": kind, "title": label(raw_title), "source_url": source, "name_hints": []}
        by_url[safe] = item
        result["media"].append(item)
        return item

    profile = {"name_hints": []}
    if meta.get("profile:first_name") or meta.get("profile:last_name"):
        profile_name = " ".join(meta.get(k, "") for k in ["profile:first_name", "profile:last_name"])
        _hint(result, profile_name, url, "profile_metadata")
        _hint(profile, profile_name, url, "profile_metadata")
    if meta.get("author"):
        _hint(result, meta["author"], url, "author_metadata")
    # A short title is a name *suggestion*, never an identity assignment.
    short_title = re.split(r"\s+[|–—]\s+", title, maxsplit=1)[0]
    if 2 <= len(short_title.split()) <= 5 and len(short_title) <= 100:
        _hint(result, short_title, url, "page_title_hint")
    for key in images + videos:
        for raw in previews.get(key, (meta.get(key),)):
            value = page_ref(raw)
            if value:
                extension = "." + urlsplit(value).path.rsplit(".", 1)[-1].lower()
                kind = "image" if key in images else ("video" if extension in VIDEO_EXT else "link")
                add_media(value, kind, title)
    primary_urls = set(by_url)
    credit_urls = set()

    def tag_media(tag, values, kind, caption):
        hints = None
        for raw in values:
            safe = page_ref(raw)
            if not safe:
                continue
            item = add_media(safe, kind, caption)
            if item is None:
                continue
            if not item["name_hints"] and hints is not None:
                item["name_hints"] = [hint.copy() for hint in hints]
                continue
            # Reuse only the tag's own labels for other sizes of this image.
            remember = not item["name_hints"]
            if tag.get("data-model-name"):
                _hint(item, tag["data-model-name"], url, "media.model_label")
            _labels(item, url, "media.model_label", tag.get("alt"), tag.get("title"))
            if remember:
                hints = list(item["name_hints"])

    def image_refs(img):
        for attr in ("src", "data-src", "data-original", "data-lazy-src"):
            yield img.get(attr)
        srcset = img.get("srcset") or img.get("data-srcset") or ""
        if isinstance(srcset, str):
            # Read candidates one at a time, even for comma-heavy srcsets.
            entries = re.finditer(r"[^,]*(?:,|$)", srcset)
            for match in islice(entries, cap(MAX_ITEMS)):
                chunk = match[0].removesuffix(",").strip()
                if chunk:
                    yield chunk.partition(" ")[0]

    for img in soup.find_all("img", limit=cap(300)):
        tag_media(img, image_refs(img), "image", img.get("alt") or title)
    for video in soup.find_all("video", limit=cap(100)):
        if unlimited:
            sources = (s.get("src") for s in _owned_descendants(video) if s.name == "source")
        else:
            sources = (s.get("src") for s in video.find_all("source", limit=MAX_ITEMS))
        tag_media(video, chain((video.get("src"),), sources), "video", video.get("title") or title)

    def visit_schema(obj, depth=0, primary=True, byline=False):
        if depth > 12:
            return
        if isinstance(obj, dict):
            types = obj.get("@type", [])
            types = [types] if isinstance(types, str) else types
            person = isinstance(types, list) and "Person" in types
            if person and byline:
                _hint(result, obj.get("name"), url, "author_metadata")
            elif person:
                _hint(result, obj.get("name"), url, "schema.org/Person.name")
                if primary and not any(key in obj for key in ("image", "thumbnailUrl", "contentUrl")):
                    _hint(profile, obj.get("name"), url, "schema.org/Person.name")
                for field in ("height", "weight"):
                    if field in obj:
                        _measurement_hint(result, field, obj[field], url, obj.get("name", ""))
            for key, val in islice(obj.items(), cap(100)):
                if key in {"image", "thumbnailUrl", "contentUrl"}:
                    items = val if isinstance(val, list) else [val]
                    for item in islice(items, cap(30)):
                        raw = item.get("url") or item.get("contentUrl") if isinstance(item, dict) else item
                        safe = _valid_ref(raw, url)
                        if safe:
                            extension = "." + urlsplit(safe).path.rsplit(".", 1)[-1].lower()
                            kind = "video" if extension in VIDEO_EXT else "image"
                            media = add_media(safe, kind, title)
                            if byline and media is not None:
                                credit_urls.add(media["url"])
                            if person and not byline and media is not None:
                                _hint(media, obj.get("name"), url, "schema.org/Person.name")
                if isinstance(val, (dict, list)):
                    credit = byline or key in {"author", "publisher", "creator", "editor", "copyrightHolder", "photographer"}
                    visit_schema(val, depth + 1, primary and key == "mainEntity", credit)
        elif isinstance(obj, list):
            for child in islice(obj, cap(100)):
                visit_schema(child, depth + 1, primary, byline)
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}, limit=cap(30)):
        raw = script.string or script.get_text()
        if len(raw) > 200000:
            continue
        try:
            visit_schema(json.loads(raw))
        except NetworkError:
            raise
        except (ValueError, TypeError, RecursionError):
            continue
    del visit_schema  # Break the recursive closure's reference to the page data.
    for a in soup.find_all("a", href=True, limit=cap(1000)):
        safe = page_ref(a.get("href"))
        if not safe:
            continue
        extension = "." + urlsplit(safe).path.rsplit(".", 1)[-1].lower()
        if extension in IMAGE_EXT | VIDEO_EXT:
            if safe not in by_url:
                text = _media_link_title(a) if unlimited else a.get_text(" ", strip=True)
                add_media(safe, "video" if extension in VIDEO_EXT else "image", text or title)
        elif (unlimited or len(seen_links) < 200) and safe not in seen_links:
            check_expansion(safe)
            seen_links.add(safe)
            result["links"].append(safe)
    # Author and page title are summary hints only. A unique profile can
    # supply a missing hint for a single image or a declared primary preview.
    if not result["media"] and len(profile["name_hints"]) == 1:
        # A profile without photos should point to itself, not a navigation link.
        add_media(source, "link", title)
    for item in result["media"]:
        if (not item["name_hints"] and item["url"] not in credit_urls and len(profile["name_hints"]) == 1
                and (len(result["media"]) == 1 or item["url"] in primary_urls)):
            item["name_hints"] = list(profile["name_hints"])
        for hint in item["name_hints"]:
            _hint(result, hint["name"], url, hint["method"])
    return result


def discover_url(url: str, mode: str = "metadata", max_pages: int = 10) -> dict:
    url = validate_public_url(url)
    if mode not in {"metadata", "crawl"}:
        raise ValueError("Import mode must be metadata or crawl")
    platform = platform_for_url(url)
    if platform != "web":
        result = _empty(platform, SOURCE_NAMES[platform] + " source link", keyless_options(platform)[1])
        result["links"] = [url]
        result["media"] = [{"url": url, "kind": "link", "title": result["title"], "source_url": url}]
        result["warnings"] = ["This platform URL was saved as a link. For copies, choose Download media, Upload media or Import archive."]
        return result
    count = 1 if mode == "metadata" else min(MAX_PAGES, max(1, int(max_pages)))
    origin = RobotsPolicy.origin(url)
    robots = RobotsPolicy()
    queue = deque([url])
    seen = set()
    result = _empty("web")
    deadline = time.monotonic() + 180
    while queue and len(seen) < count:
        if time.monotonic() > deadline:
            result["warnings"].append("Stopped at the three-minute crawl limit")
            break
        target = queue.popleft()
        if target in seen or RobotsPolicy.origin(target) != origin:
            continue
        seen.add(target)
        if not robots.allowed(target):
            if target == url:
                raise NetworkError("The website's robots policy does not allow this import")
            continue
        robots.wait(target)
        def redirect_allowed(destination):
            return RobotsPolicy.origin(destination) == origin and platform_for_url(destination) == "web" and robots.allowed(destination)
        response = fetch(target, max_bytes=3 * 1024 * 1024, timeout=15, max_redirects=3, check_redirect=redirect_allowed)
        if response.status >= 400:
            if target == url:
                raise NetworkError(f"The source returned HTTP {response.status}")
            result["warnings"].append(f"A page returned HTTP {response.status}")
            continue
        content_type = response.headers.get("content-type", "").lower().split(";", 1)[0]
        if content_type.startswith("image/") or content_type.startswith("video/"):
            title = unquote(urlsplit(response.url).path.rsplit("/", 1)[-1])
            _add_media(result, response.url, "video" if content_type.startswith("video/") else "image", title, target)
            if not result["title"]:
                result["title"] = title
            continue
        if content_type not in {"text/html", "application/xhtml+xml"}:
            if target == url:
                raise NetworkError("The source is not an HTML page or supported media file")
            continue
        page = _extract_page(response.text, response.url)
        if not result["title"]:
            result["title"], result["description"] = page["title"], page["description"]
        for item in page["media"]:
            _add_media(result, item["url"], item["kind"], item["title"], item["source_url"],
                       name_hints=item["name_hints"], description=page["description"])
        for hint in page["name_hints"]:
            _hint(result, hint["name"], hint["source_url"], hint["method"])
        for hint in page["evidence_hints"]:
            if len(result["evidence_hints"]) < 30 and hint not in result["evidence_hints"]:
                result["evidence_hints"].append(hint)
        for link in page["links"]:
            if len(result["links"]) < MAX_ITEMS and link not in result["links"]:
                result["links"].append(link)
            if len(queue) < 500 and mode == "crawl" and RobotsPolicy.origin(link) == origin and link not in seen:
                queue.append(link)
        if len(result["media"]) >= MAX_ITEMS:
            break
    result["pages_visited"] = len(seen)
    return result


def _api_json(url: str, host: str, *, token: str | None = None, payload: dict | None = None):
    require_provider_apis()
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = None
    if payload is not None:
        body = json.dumps(payload, separators=(",", ":")).encode()
        headers["Content-Type"] = "application/json"
    response = fetch(url, method="POST" if payload is not None else "GET", headers=headers, body=body,
                     max_bytes=4 * 1024 * 1024, timeout=20, max_redirects=0, allowed_hosts={host})
    if response.status >= 400:
        raise NetworkError(f"Provider returned HTTP {response.status}; check account permissions, token expiry and quota")
    data = response.json()
    if not isinstance(data, dict):
        raise NetworkError("Provider returned an unexpected response")
    error = data.get("error")
    if error and (not isinstance(error, dict) or error.get("code") not in (None, "ok", 0)):
        raise NetworkError("Provider rejected the request; check account permissions and token expiry")
    return data


def _require(*names):
    missing = [name for name in names if not os.environ.get(name, "").strip()]
    if missing:
        raise ValueError("Configure " + ", ".join(missing) + " in the worker environment")
    return [os.environ[name].strip() for name in names]


def _own_account(account: str, expected: str = "me"):
    if account and account not in {"me", expected}:
        raise ValueError("This adapter only reads the configured authorized account; use 'me'")


def collect(platform: str, account: str = "", limit: int = 20, *, tiktok_config=None) -> dict:
    platform = ALIASES.get(str(platform).lower(), str(platform).lower())
    limit = min(100, max(1, int(limit)))
    account = str(account or "").strip()
    source = next((s for s in SOURCES if s[0] == platform), None)
    if source is None:
        raise ValueError("Unknown integration")
    if source[2] in {"manual", "search_link", "public_web"}:
        if source[2] == "search_link":
            result = _empty(platform, source[1] + " search")
            link = ("https://duckduckgo.com/?" + urlencode({"q": account, "iax": "images", "ia": "images"})
                    if platform == "duckduckgo_images" else "https://yandex.com/images/search/?" + urlencode({"text": account}))
            result["links"] = [link]
            result["media"] = [{"url": link, "kind": "link", "title": result["title"], "source_url": link}]
            return result
        raise ValueError("This source supports links and authorized uploads, not automated collection")
    require_provider_apis()
    if platform == "tiktok":
        return _tiktok(account, limit, tiktok_config)
    _require(*source[3])
    if platform == "telegram":
        return _telegram(account, limit)
    if platform == "facebook":
        return _facebook(account, limit)
    if platform == "instagram":
        return _instagram(account, limit)
    if platform == "pinterest":
        return _pinterest(account, limit)
    if platform == "tumblr":
        return _tumblr(account, limit)
    if platform == "google_images":
        return _google(account, limit)
    raise ValueError("No automated adapter is available for this source")


_TIKTOK_PROFILE = {
    "user.info.basic": ("open_id", "display_name", "avatar_url"),
    "user.info.profile": ("username", "bio_description", "profile_deep_link", "is_verified"),
    "user.info.stats": ("follower_count", "following_count", "likes_count", "video_count"),
}
_TIKTOK_VIDEO = ("id", "title", "video_description", "share_url", "create_time", "duration",
                 "width", "height", "like_count", "comment_count", "share_count", "view_count", "is_aigc")
_TIKTOK_TEXT = {"display_name": 255, "username": 80, "bio_description": 5000,
                "title": 300, "video_description": 5000}
_TIKTOK_BAD_RESPONSE = "TikTok returned incomplete or invalid data. Check the authorized scopes and retry."


def _tiktok_link(value, field, video_id=None):
    # Keep only a permanent page or avatar path. Query strings can include signatures.
    url = _valid_ref(value.split("?", 1)[0].split("#", 1)[0])
    if not url or not url.startswith("https://") or len(url) > 2048:
        return None
    parts = urlsplit(url)
    if field == "avatar_url":
        hosts = ("tiktok.com", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com", "tiktokv.com")
        return url if any(parts.netloc == h or parts.netloc.endswith("." + h) for h in hosts) else None
    if parts.netloc not in {"www.tiktok.com", "tiktok.com", "m.tiktok.com"}:
        return None
    path = r"/@[A-Za-z0-9._]{1,80}"
    if field == "share_url":
        path += r"/(?:video|photo)/" + re.escape(video_id)
    return url if re.fullmatch(path + "/?", parts.path) else None


def _tiktok_record(raw, fields, token):
    """Normalize only requested fields. Absent counts are distinct from observed zeroes."""
    if not isinstance(raw, dict):
        raise NetworkError(_TIKTOK_BAD_RESPONSE)
    record = {}
    for field in fields:
        value = raw.get(field)
        if value is None and field != "id":
            continue
        if field in {"is_verified", "is_aigc"}:
            if type(value) is not bool:
                raise NetworkError(_TIKTOK_BAD_RESPONSE)
        elif field.endswith("_count") or field in {"width", "height", "duration", "create_time"}:
            bits = 31 if field in {"width", "height", "duration"} else 63
            if type(value) is not int or not 0 <= value < 2**bits:
                raise NetworkError(_TIKTOK_BAD_RESPONSE)
        else:
            if not isinstance(value, str) or re.search(r"[\x00\ud800-\udfff]", value):
                raise NetworkError(_TIKTOK_BAD_RESPONSE)
            if field in _TIKTOK_TEXT:
                # Reject reflections before a length cap could retain part of a credential.
                if token in value:
                    raise NetworkError(_TIKTOK_BAD_RESPONSE)
                value = value[:_TIKTOK_TEXT[field]]
            elif field in {"id", "open_id"}:
                pattern = r"[0-9]{1,64}" if field == "id" else r"[A-Za-z0-9_.:-]{1,255}"
                if not re.fullmatch(pattern, value):
                    raise NetworkError(_TIKTOK_BAD_RESPONSE)
            else:
                value = _tiktok_link(value, field, record.get("id"))
                if not value:
                    continue
            if token in value or token in unquote(value) or token in html_module.unescape(value):
                raise NetworkError(_TIKTOK_BAD_RESPONSE)
        record[field] = value
    return record


def _tiktok(account, limit, config=None):
    from .tiktok_credentials import get_credentials
    _own_account(account)
    if config is None:
        config = get_credentials()
    token = config.get("access_token")
    scopes = [s for s in (*_TIKTOK_PROFILE, "video.list") if s in config.get("scopes", [])]
    if not token or "user.info.basic" not in scopes:
        raise ValueError("Configure a TikTok access token with user.info.basic on the server")

    def request_data(endpoint, fields, payload=None):
        host = "open.tiktokapis.com"
        url = f"https://{host}/v2/{endpoint}/?fields=" + ",".join(fields)
        data = _api_json(url, host, token=token, payload=payload).get("data")
        if not isinstance(data, dict):
            raise NetworkError(_TIKTOK_BAD_RESPONSE)
        return data

    fields = [field for scope, group in _TIKTOK_PROFILE.items() if scope in scopes for field in group]
    user = _tiktok_record(request_data("user/info", fields).get("user"), fields, token)
    if not user:
        raise NetworkError(_TIKTOK_BAD_RESPONSE)
    result = _empty("tiktok", _text(user.get("display_name")) or "Authorized TikTok account")
    _hint(result, user.get("display_name"), user.get("profile_deep_link") or "https://www.tiktok.com/",
          "authorized_api.display_name")
    result["tiktok"] = info = {"user": user, "videos": [], "scopes": scopes, "has_more": False}
    if "video.list" not in scopes:
        return result

    seen, cursors = set(), set()
    cursor = None
    for _ in range(5):
        payload = {"max_count": min(20, limit - len(seen))}
        if cursor is not None:
            payload["cursor"] = cursor
        data = request_data("video/list", (*_TIKTOK_VIDEO, "cover_image_url"), payload)
        videos = data.get("videos")
        if not isinstance(videos, list) or len(videos) > 20 or type(data.get("has_more")) is not bool:
            raise NetworkError(_TIKTOK_BAD_RESPONSE)
        info["has_more"] = data["has_more"] or len(videos) > payload["max_count"]
        for raw in videos[:payload["max_count"]]:
            video = _tiktok_record(raw, _TIKTOK_VIDEO, token)
            vid = video["id"]
            if vid in seen:
                continue
            seen.add(vid)
            info["videos"].append(video)
            source = video.get("share_url")
            if not source:
                continue
            hints = _post_hints(result, source, video.get("title"), video.get("video_description"))
            _add_media(result, source, "link", video.get("title") or video.get("video_description") or "TikTok video",
                       source, name_hints=hints, tiktok_id=vid)
            # Signed cover links are transient download inputs, never stored metadata.
            cover = _valid_ref(raw.get("cover_image_url"))
            if cover and cover.startswith("https://") and token not in cover and token not in unquote(cover):
                _add_media(result, cover, "image", video.get("title") or "Video cover", source,
                           name_hints=hints, tiktok_id=vid)
        if len(seen) >= limit or not data["has_more"]:
            break
        cursor = data.get("cursor")
        if type(cursor) is not int or not 0 <= cursor < 2**63 or cursor in cursors:
            raise NetworkError(_TIKTOK_BAD_RESPONSE)
        cursors.add(cursor)
    return result


def _meta_version():
    version = os.environ.get("MM_META_GRAPH_VERSION", "")
    if not re.fullmatch(r"v\d{1,2}\.0", version):
        raise ValueError("Set MM_META_GRAPH_VERSION to a supported Graph API version, for example v27.0")
    return version


def _facebook(account, limit):
    page = os.environ["MM_FACEBOOK_PAGE_ID"].strip()
    if not re.fullmatch(r"\d{1,40}", page):
        raise ValueError("MM_FACEBOOK_PAGE_ID must be the numeric authorized Page ID")
    _own_account(account, page)
    token = os.environ["MM_FACEBOOK_PAGE_TOKEN"]
    root = "https://graph.facebook.com/" + _meta_version()
    profile = _api_json(root + "/" + page + "?fields=name,link", "graph.facebook.com", token=token)
    result = _empty("facebook", _text(profile.get("name")) or "Authorized Facebook Page")
    source = _valid_ref(profile.get("link")) or "https://www.facebook.com/" + page
    _hint(result, profile.get("name"), source, "authorized_api.page_name")
    data = _api_json(root + "/" + page + "/photos?" + urlencode({"type": "uploaded", "fields": "id,name,images,link", "limit": limit}), "graph.facebook.com", token=token)
    for photo in data.get("data", [])[:limit]:
        images = photo.get("images") or []
        largest = max(images, key=lambda image: int(image.get("width", 0)), default={})
        reference = _valid_ref(photo.get("link")) or source
        _add_media(result, largest.get("source") or reference, "image" if largest.get("source") else "link",
                   photo.get("name") or result["title"], reference, name_hints=_post_hints(result, reference, photo.get("name")))
    if data.get("paging", {}).get("next"):
        result["warnings"].append("More Page photos exist; this run reads one bounded page")
    return result


def _instagram(account, limit):
    user = os.environ["MM_INSTAGRAM_USER_ID"].strip()
    if not re.fullmatch(r"\d{1,40}", user):
        raise ValueError("MM_INSTAGRAM_USER_ID must be the numeric authorized professional account ID")
    _own_account(account, user)
    token = os.environ["MM_INSTAGRAM_ACCESS_TOKEN"]
    root = "https://graph.instagram.com/" + _meta_version()
    data = _api_json(root + "/" + user + "/media?" + urlencode({"fields": "id,media_type,media_url,permalink,thumbnail_url,timestamp,username", "limit": min(limit, 50)}), "graph.instagram.com", token=token)
    result = _empty("instagram", "Authorized Instagram media")
    for item in data.get("data", [])[:limit]:
        source = _valid_ref(item.get("permalink")) or "https://www.instagram.com/"
        hints = _post_hints(result, source, username=item.get("username"))
        media_url = item.get("media_url")
        _add_media(result, media_url or source, ("video" if item.get("media_type") == "VIDEO" else "image") if media_url else "link",
                   item.get("username") or "Instagram media", source, name_hints=hints)
        if item.get("thumbnail_url"):
            _add_media(result, item["thumbnail_url"], "image", "Instagram video cover", source, name_hints=hints)
        if item.get("media_type") == "CAROUSEL_ALBUM" and re.fullmatch(r"\d{1,40}", str(item.get("id", ""))):
            children = _api_json(root + "/" + item["id"] + "/children?fields=id,media_type,media_url&limit=20", "graph.instagram.com", token=token)
            for child in children.get("data", [])[:20]:
                if child.get("media_url"):
                    _add_media(result, child["media_url"], "video" if child.get("media_type") == "VIDEO" else "image",
                               "Instagram carousel item", source, name_hints=hints)
    if data.get("paging", {}).get("next"):
        result["warnings"].append("More Instagram media exist; this run reads one bounded page")
    return result


def _pinterest(account, limit):
    _own_account(account)
    result = _empty("pinterest", "Authorized Pinterest Pins")
    token = os.environ["MM_PINTEREST_ACCESS_TOKEN"]
    data = _api_json("https://api.pinterest.com/v5/pins?" + urlencode({"page_size": min(limit, 100)}), "api.pinterest.com", token=token)
    for pin in data.get("items", [])[:limit]:
        pin_id = str(pin.get("id", ""))
        source = "https://www.pinterest.com/pin/" + quote(pin_id, safe="") + "/"
        title = pin.get("title") or pin.get("description") or "Pinterest Pin"
        images = (pin.get("media") or {}).get("images") or {}
        variants = list(images.values()) if isinstance(images, dict) else []
        largest = max((v for v in variants if isinstance(v, dict)), key=lambda v: int(v.get("width", 0)), default={})
        _add_media(result, largest.get("url") or source, "image" if largest.get("url") else "link", title, source,
                   name_hints=_post_hints(result, source, pin.get("title"), pin.get("description")))
    if data.get("bookmark"):
        result["warnings"].append("More Pins exist; this run reads one bounded page")
    return result


def _tumblr(account, limit):
    blog = account.lower()
    if blog.startswith("https://"):
        blog = urlsplit(blog).hostname or ""
    if "." not in blog:
        blog += ".tumblr.com"
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,250}", blog) or "/" in blog:
        raise ValueError("Enter a Tumblr blog hostname, for example yourblog.tumblr.com")
    query = urlencode({"api_key": os.environ["MM_TUMBLR_API_KEY"], "limit": min(limit, 20), "npf": "true"})
    data = _api_json("https://api.tumblr.com/v2/blog/" + quote(blog, safe="") + "/posts?" + query, "api.tumblr.com")
    if data.get("meta", {}).get("status", 200) != 200:
        raise NetworkError("Tumblr did not permit access to that public blog")
    payload = data.get("response", {})
    info = payload.get("blog", {})
    result = _empty("tumblr", _text(info.get("title")) or blog, _text(info.get("description"), 2000))
    source = _valid_ref(info.get("url")) or "https://" + blog
    _hint(result, info.get("name") or blog, source, "public_api.blog_name")
    for post in payload.get("posts", [])[:limit]:
        reference = _valid_ref(post.get("post_url")) or source
        title = post.get("summary") or post.get("title") or result["title"]
        hints = _post_hints(result, reference, post.get("summary"), post.get("title"))
        for photo in post.get("photos", [])[:30]:
            _add_media(result, photo.get("original_size", {}).get("url"), "image", title, reference, name_hints=hints)
        for block in post.get("content", [])[:60]:
            if block.get("type") == "image":
                variants = block.get("media", [])
                largest = max(variants, key=lambda v: int(v.get("width", 0)), default={})
                _add_media(result, largest.get("url"), "image", title, reference, name_hints=hints)
            elif block.get("type") == "video":
                raw = block.get("media", {}).get("url") if isinstance(block.get("media"), dict) else None
                _add_media(result, raw or block.get("url") or reference, "video" if raw else "link", title, reference, name_hints=hints)
        if post.get("video_url"):
            _add_media(result, post["video_url"], "video", title, reference, name_hints=hints)
    if int(payload.get("total_posts", 0)) > len(payload.get("posts", [])):
        result["warnings"].append("More blog posts exist; this run reads at most 20 published posts")
    return result


def _google(account, limit):
    if date.today() >= date(2027, 1, 1):
        raise ValueError("Google Custom Search JSON API is retired as of January 1, 2027; use source links or a separately configured replacement")
    if not account or len(account) > 300:
        raise ValueError("Enter a search query of 1–300 characters")
    params = {"key": os.environ["MM_GOOGLE_API_KEY"], "cx": os.environ["MM_GOOGLE_CSE_ID"], "q": account, "searchType": "image", "num": min(limit, 10), "safe": "active"}
    data = _api_json("https://www.googleapis.com/customsearch/v1?" + urlencode(params), "www.googleapis.com")
    result = _empty("google_images", "Image search: " + account)
    for item in data.get("items", [])[:limit]:
        source = item.get("image", {}).get("contextLink") or item.get("link")
        _add_media(result, item.get("link"), "image", item.get("title") or account, source)
    result["warnings"].append("Search results do not grant permission to copy or publish the media")
    return result


def _telegram_signature(chat_id: str, file_id: str, token: str) -> str:
    return hmac.new(token.encode(), (chat_id + "/" + file_id).encode(), hashlib.sha256).hexdigest()


def _telegram(account, limit):
    token = os.environ["MM_TELEGRAM_BOT_TOKEN"].strip()
    if not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{20,100}", token):
        raise ValueError("MM_TELEGRAM_BOT_TOKEN has an invalid format")
    allowed = {part.strip() for part in os.environ["MM_TELEGRAM_CHAT_IDS"].split(",") if part.strip()}
    if not allowed or any(not re.fullmatch(r"-?\d{1,24}", chat) for chat in allowed):
        raise ValueError("MM_TELEGRAM_CHAT_IDS must contain explicit comma-separated numeric chat IDs")
    if account:
        if account not in allowed:
            raise ValueError("That Telegram chat is not explicitly allowed")
        allowed = {account}
    params = urlencode({"limit": 100, "timeout": 0, "allowed_updates": json.dumps(["message", "channel_post"])})
    data = _api_json("https://api.telegram.org/bot" + token + "/getUpdates?" + params, "api.telegram.org")
    if not data.get("ok"):
        raise NetworkError("Telegram rejected this bot request; an existing webhook may prevent polling")
    result = _empty("telegram", "Authorized Telegram media")
    for update in data.get("result", []):
        message = update.get("message") or update.get("channel_post") or {}
        chat = message.get("chat") or {}
        chat_id = str(chat.get("id", ""))
        if chat_id not in allowed:
            continue
        media = None
        kind = "image"
        if message.get("photo"):
            media = max(message["photo"], key=lambda item: int(item.get("file_size", 0)))
        elif message.get("video"):
            media = message["video"]
            kind = "video"
        elif message.get("document", {}).get("mime_type", "").startswith(("image/", "video/")):
            media = message["document"]
            kind = "video" if media.get("mime_type", "").startswith("video/") else "image"
        if not media or not isinstance(media.get("file_id"), str) or len(media["file_id"]) > 1000:
            continue
        file_id = media["file_id"]
        signature = _telegram_signature(chat_id, file_id, token)
        # This is an opaque, signed provider reference, never a bot-token URL.
        reference = "telegram://" + chat_id + "/" + quote(file_id, safe="") + "?sig=" + signature
        username = chat.get("username", "")
        source = "https://t.me/" + username + "/" + str(message.get("message_id", "")) if re.fullmatch(r"[A-Za-z0-9_]{3,64}", str(username)) else "https://t.me/"
        result["media"].append({"url": reference, "kind": kind, "title": _text(message.get("caption") or media.get("file_name") or "Telegram media"),
                                "source_url": source, "provider_file": True,
                                "name_hints": _post_hints(result, source, message.get("caption"))})
        if len(result["media"]) >= limit:
            break
    result["warnings"].append("Reads pending bot updates only; polling does not retrieve chat history or acknowledge updates. Repeated media are deduplicated by the application.")
    return result


def _download_telegram(url: str, max_bytes: int):
    from urllib.parse import parse_qs
    require_provider_apis()
    _require("MM_TELEGRAM_BOT_TOKEN", "MM_TELEGRAM_CHAT_IDS")
    parsed = urlsplit(url)
    chat_id = parsed.netloc
    file_id = unquote(parsed.path.lstrip("/"))
    if not re.fullmatch(r"-?\d{1,24}", chat_id) or len(file_id) > 1000 or not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
        raise NetworkError("Invalid Telegram file reference")
    allowed = {part.strip() for part in os.environ["MM_TELEGRAM_CHAT_IDS"].split(",")}
    if chat_id not in allowed:
        raise NetworkError("Telegram chat is no longer allowed")
    token = os.environ["MM_TELEGRAM_BOT_TOKEN"]
    supplied = parse_qs(parsed.query).get("sig", [""])[0]
    expected = _telegram_signature(chat_id, file_id, token)
    if not hmac.compare_digest(supplied, expected):
        raise NetworkError("Invalid Telegram file reference signature")
    data = _api_json("https://api.telegram.org/bot" + token + "/getFile?" + urlencode({"file_id": file_id}), "api.telegram.org")
    payload = data.get("result") or {}
    path = payload.get("file_path", "")
    if not data.get("ok") or not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9_./-]{1,600}", path) or any(part in {"", ".", ".."} for part in path.split("/")):
        raise NetworkError("Telegram did not return a valid file path")
    if int(payload.get("file_size", 0)) > min(max_bytes, 20 * 1024 * 1024):
        raise NetworkError("Telegram file exceeds the supported download limit")
    response = fetch("https://api.telegram.org/file/bot" + token + "/" + path, max_bytes=min(max_bytes, 20 * 1024 * 1024), timeout=30, max_redirects=0, allowed_hosts={"api.telegram.org"})
    if response.status != 200:
        raise NetworkError("Telegram media download failed")
    return response.body, response.headers.get("content-type", "application/octet-stream").split(";", 1)[0]


def download_media(url: str, max_bytes: int = 20 * 1024 * 1024) -> tuple[bytes, str]:
    if isinstance(url, str) and url.startswith("telegram://"):
        return _download_telegram(url, max_bytes)
    url = validate_public_url(url)
    # Downloads and redirects use the same workspace robots setting.
    robots = RobotsPolicy()
    if not robots.allowed(url):
        raise NetworkError("The source robots policy does not permit this media download")
    response = fetch(url, max_bytes=max_bytes, timeout=30, max_redirects=3, check_redirect=robots.allowed)
    if response.status != 200:
        raise NetworkError(f"Media download returned HTTP {response.status}")
    content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
    if not content_type.startswith(("image/", "video/")) or content_type in {"image/svg+xml"}:
        raise NetworkError("The source did not return a supported image or video")
    return response.body, content_type
