"""One authorized public page or direct file. No accounts, API clients or scripts.

Page addresses are durable provenance. Discovered CDN URLs only live in the
running job. The caller must persist only their digests, never the URLs.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from itertools import islice
import json
import re
from urllib.parse import parse_qsl, unquote, urlsplit

from bs4 import BeautifulSoup

from . import connectors, safe_http
from .robots import ignore_robots
from .safe_http import NetworkError, validate_public_url

_MIB = 1024 * 1024
_SEARCH = {"google_images", "duckduckgo_images", "yandex_images"}
_IMAGES = {"image/" + x for x in ("png", "jpeg", "jpg", "webp", "gif", "bmp", "tiff", "avif")}
_VIDEOS = {"video/mp4", "video/webm", "video/quicktime", "video/x-m4v"}
_SECRET = {"access_token", "api_key", "apikey", "client_secret", "password", "auth",
           "authorization", "bearer", "session", "sessionid", "cookie", "oauth", "jwt",
           "appsecret_proof", "xs", "c_user", "fb_dtsg", "key", "authkey", "refresh_token"}
_SIGNED = {"sig", "signature", "expires", "token", "policy", "key_pair_id", "awsaccesskeyid",
           "hdnea", "hdnts", "oh", "oe", "auth_key", "auth_token", "secure_token", "hmac"}
_API = re.compile(r"^(?:api\d*|graph|graphql)\.|(?:^|\.)(?:googleapis|tiktokapis)\.com$")
_GATE = re.compile(r"(?:^|/)(?:login|logout|log_in|signin|sign-in|checkpoint|oauth\d*|captcha|challenge|"
                   r"account/login|verify|register|signup|api\d*|graphql)(?:[./;]|$)", re.I)
_GATE_TITLE = re.compile(r"\b(?:log ?in|sign ?in|security check|captcha|verification required|"
                         r"access denied|just a moment|page not found|age verification|private account)\b", re.I)
_FALLBACK = "Try an authorized media ZIP or saved page with embedded files."
_SHARED = ContextVar("public_import_session", default=None)


def _extension_kind(url):
    path = urlsplit(url).path.lower()
    if path.endswith(tuple(connectors.IMAGE_EXT)):
        return "image"
    if path.endswith((".mp4", ".webm", ".mov", ".m4v")):
        return "video"


def _checked(url, *, durable=False):
    url = validate_public_url(url)
    parts = urlsplit(url)
    path = unquote(parts.path)
    if (_API.search(parts.hostname) or parts.hostname == "i.instagram.com" or _GATE.search(path)
            or re.search(r"/bot\d+:[\w-]+|/[^/]*~hmac=|/token/|[?;&](?:access_token|session|api_key|signature|password)=", path, re.I)):
        raise NetworkError("Use a public page or media file without a login or API address.")
    try:
        params = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)
    except ValueError:
        raise NetworkError("Use a shorter public link.") from None
    for name, _ in params:
        name = name.casefold().strip().replace("-", "_")
        if name in _SECRET or (durable and (name in _SIGNED or name.startswith(("x_amz_", "x_goog_"))
                                             or name.endswith(("_token", "_signature")))):
            raise NetworkError("Remove credentials or temporary signatures. Paste the original public page URL.")
    if durable and len(url) > 2048:
        raise NetworkError("Use a public source URL up to 2048 characters.")
    return url


def validate_source(platform, url):
    """Validate a queue input without resolving its hostname or reading credentials."""
    if not isinstance(platform, str) or platform not in connectors.SOURCE_NAMES:
        raise NetworkError("Choose a supported source.")
    url = _checked(url, durable=True)
    found = connectors.platform_for_url(url)
    if platform == "reddit" or found == "reddit":
        raise NetworkError("Use Reddit bulk import with written authorization, or import a saved archive.")
    if found in _SEARCH and not _extension_kind(url):
        raise NetworkError("Paste the original image or publisher page URL from the search result.")
    if (platform not in _SEARCH and platform != "web" and found not in (platform, "web")
            and not _extension_kind(url)):
        raise NetworkError("Choose the source matching the public page URL.")
    return url


def _mime(response):
    return response.headers.get("content-type", "").partition(";")[0].strip().lower()


def _media_kind(mime):
    if mime in _IMAGES:
        return "image"
    if mime in _VIDEOS:
        return "video"


def _read_rules(url, **_):
    def same_site(target):
        original = urlsplit(url)
        final = urlsplit(_checked(target, durable=True))
        return (final.hostname.removeprefix("www.") == original.hostname.removeprefix("www.")
                and (original.scheme != "https" or final.scheme == "https")
                and final.path.rstrip("/") == "/robots.txt")

    response = safe_http.fetch(url, max_bytes=256 * 1024, timeout=8, max_redirects=2,
                               check_redirect=same_site)
    if response.status == 200 and ("html" in _mime(response) or response.body.lstrip().startswith(b"<")):
        raise NetworkError("Could not read the site's robots policy. " + _FALLBACK)
    return response


class _Session:
    def __init__(self, *, strict=False):
        self.rules = connectors.RobotsPolicy(robots_fetch=_read_rules, strict=strict)
        self.target_check = None
        self.strict = strict
        self.halted = False
        self.blocked = set()
        self.prefetched = {}
        self.remaining = 256 * _MIB

    def request(self, url, max_bytes, *, media=False, head=False, durable=False):
        def allowed(target):
            _checked(target, durable=durable)
            if self.halted:
                raise NetworkError("The site restricted further requests. Try a saved archive.")
            if not self.strict and connectors.platform_for_url(target) == "reddit":
                raise NetworkError("Use the authorized Reddit bulk importer or a saved archive.")
            if self.target_check is not None and not self.target_check(target):
                raise NetworkError("Reddit request left the approved scope.")
            if url.startswith("https:") and not target.startswith("https:"):
                return False
            if self.rules.origin(target) in self.blocked:
                raise NetworkError("The site restricted further requests. " + _FALLBACK)
            if not self.rules.allowed(target):
                raise NetworkError("The site's robots policy does not permit this request. " + _FALLBACK)
            self.rules.wait(target)
            return True

        available = min(self.remaining, max_bytes)
        if available <= 0:
            raise NetworkError("The download limit was reached. Try a smaller batch.")
        allowed(url)
        self.remaining -= available
        response = safe_http.fetch(url, method="HEAD" if head else "GET",
                                   max_bytes=available, timeout=30 if media else 15,
                                   max_redirects=3, check_redirect=allowed)
        self.remaining += available - len(response.body)
        if response.status in {401, 403, 429, 451}:
            self.blocked.add(self.rules.origin(response.url))
            if self.strict:
                self.halted = True
        if response.status != 200:
            raise NetworkError(f"The site returned HTTP {response.status}. " + _FALLBACK)
        return response


@contextmanager
def batch(*, strict=False):
    """Keep robots checks, throttling and in-memory media local to one job."""
    if _SHARED.get() is not None:
        yield _SHARED.get()
        return
    token = _SHARED.set(_Session(strict=strict))
    try:
        yield _SHARED.get()
    finally:
        _SHARED.reset(token)


def _direct(platform, url, kind):
    title = unquote(urlsplit(url).path.rsplit("/", 1)[-1])[:250] or connectors.SOURCE_NAMES[platform]
    result = connectors._empty(platform, title)
    connectors._add_media(result, url, kind, title, url)
    return result


def _best_image(tag, url):
    """Choose one responsive or lazy image instead of also saving the placeholder."""
    variants = []
    parent = tag.parent
    tags = [tag]
    if parent.name == "picture":
        tags.extend(parent.find_all("source", limit=8))
    for node in tags:
        for key in ("srcset", "data-srcset"):
            for value in str(node.get(key, ""))[:8192].split(",", 32)[:32]:
                pair = value.split()
                if len(pair) == 2 and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,2})?[wx]", pair[1]):
                    variants.append((float(pair[1][:-1]), pair[0]))
    choices = [v for _, v in sorted(variants, reverse=True)]
    for key in ("data-original", "data-src", "data-lazy-src", "data-url", "src"):
        choices.append(tag.get(key))
        tag.attrs.pop(key, None)
    for key in ("srcset", "data-srcset"):
        tag.attrs.pop(key, None)
    for choice in choices:
        ref = connectors._valid_ref(choice, url)
        if ref and ref != url:
            tag["src"] = ref
            return


def _parse(html, page, platform):
    if html.count("<") > 50000:
        raise NetworkError("This page is too complex. Try a single post.")
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True)[:250] if soup.title else ""
    if _GATE_TITLE.search(title) or soup.find("input", type=re.compile("^password$", re.I)):
        raise NetworkError("This page restricts public access or indexing. " + _FALLBACK)
    if (not ignore_robots() and
            soup.find("meta", attrs={"name": "robots", "content": re.compile(r"\bnoimageindex\b", re.I)})):
        raise NetworkError("This page restricts public access or indexing. " + _FALLBACK)
    if connectors.platform_for_url(page) == "tiktok" and soup.find("script", id=["__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE"]):
        from . import tiktok_files, tiktok_profile
        if tiktok_profile._LINK.fullmatch(urlsplit(page).path):
            source = tiktok_profile.parse_links([page])[0]["share_url"]
            result = connectors._empty(platform, title)
            for kind, _, ref in tiktok_files.post_files(html, source):
                try:
                    ref = tiktok_files._cdn(ref)
                except NetworkError:
                    continue
                connectors._add_media(result, ref, kind, title or "TikTok post", source)
            return result
    for tag in soup.find_all(["nav", "footer", "aside", "template"]):
        tag.decompose()
    for tag in soup.find_all("img", limit=600):
        if any(re.fullmatch(r"[0-9]{1,2}", str(tag.get(dim))) for dim in ("width", "height")):
            tag.decompose()
        else:
            _best_image(tag, page)
    video_refs = set()
    denied = set()
    for video in soup.find_all("video", limit=150):
        if video.decomposed:
            continue
        targets = [video, *video.find_all("source", limit=12)]
        refs = {connectors._valid_ref(tag.get(attr), page) for tag in targets for attr in ("data-src", "src")}
        if "nodownload" in str(video.get("controlslist", "")).lower():
            denied.update(refs)
            video.decompose()
            continue
        video_refs.update(refs)
        for tag in targets:
            if tag.get("data-src"):
                tag["src"] = tag["data-src"]
    if connectors.platform_for_url(page) == "telegram":
        # Public Telegram message previews can represent a photo as a background
        # on a specific link. Read only those links, never arbitrary CSS.
        for tag in soup.find_all("a", class_="tgme_widget_message_photo_wrap", limit=100):
            photo = re.search(r"""(?:^|;)\s*background-image\s*:\s*url\(\s*(['"]?)([^'"()\s]+)\1\s*\)""",
                              str(tag.get("style", ""))[:8192], re.I)
            if photo:
                ref = connectors._valid_ref(photo[2], page)
                if ref:
                    tag.append(soup.new_tag("img", src=ref))
    result = connectors._extract_page(soup, page)
    result["platform"] = platform
    result["links"] = []
    declares_video = soup.find("meta", property="og:video:type", content=list(_VIDEOS))
    for tag in soup.find_all("meta", content=True, limit=150):
        key = str(tag.get("property") or tag.get("name")).lower()
        if key in {"og:image", "og:image:url", "twitter:image", "twitter:player:stream",
                   "og:video", "og:video:url", "og:video:secure_url"}:
            ref = connectors._valid_ref(tag["content"], page)
            kind = "video" if key == "twitter:player:stream" or key.startswith("og:video") else "image"
            if ref:
                if kind == "video" and (ref in video_refs or key == "twitter:player:stream" or declares_video):
                    video_refs.add(ref)
                if kind == "image" or _extension_kind(ref) == "video" or ref in video_refs:
                    connectors._add_media(result, ref, kind, result["title"], page)
    # The shared metadata parser can only infer a contentUrl's type from
    # the extension. An explicit schema.org media type handles CDN routes.
    from .facebook_public import _structured_media
    for node in soup.find_all("script", type="application/ld+json", limit=30):
        raw = node.string or ""
        if len(raw) > 200000 or not any(key in raw for key in ("VideoObject", "ImageObject", "Photograph")):
            continue
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        for kind, value in islice(_structured_media(data), connectors.MAX_ITEMS):
            ref = connectors._valid_ref(value, page)
            if ref:
                if kind == "video":
                    video_refs.add(ref)
                connectors._add_media(result, ref, kind, result["title"], page)
    denied.add(page)
    result["media"] = [item for item in result["media"] if item["url"] not in denied]
    for item in result["media"]:
        if item["url"] in video_refs:
            item["kind"] = "video"
    return result


def _eligible(item, kind, *, direct):
    if item["kind"] not in ("image", "video") or kind not in ("all", item["kind"]):
        return False
    try:
        ref = _checked(item["url"])
    except NetworkError:
        return False
    if direct:
        return True
    path = urlsplit(ref).path.lower()
    return not (path.endswith((".svg", ".ico", ".js", ".css", ".m3u8", ".mpd", ".html", ".ogv"))
                or re.search(r"(?:^|[/_.-])(?:logo|icon|sprite|pixel|spacer|placeholder|favicon)(?:[/_.-]|$)", path))


def _contains_address(value):
    return bool(re.search(r"//|[?&][\w-]+=", unquote(value)))


def load_public(platform, url, limit=20, *, kind="all"):
    """Return bounded file candidates. Never return or fall back to bookmarks."""
    url = validate_source(platform, url)
    if kind not in ("all", "image", "video"):
        raise NetworkError("Choose photos, videos or both.")
    limit = max(1, min(connectors.MAX_ITEMS, int(limit)))
    direct = True
    file_kind = _extension_kind(url)
    if file_kind:
        result = _direct(platform, url, file_kind)
    else:
        with batch() as session:
            try:
                response = session.request(url, 3 * _MIB)
            except safe_http.ResponseTooLarge as exc:
                # An extensionless direct file may exceed the HTML limit.
                # Only probe headers in that case, never parse larger pages.
                response = session.request(url, 1, head=True)
                if not _media_kind(_mime(response)):
                    raise exc
            mime = _mime(response)
            if _media_kind(mime):
                # The original input is safe to store. A redirect may be signed.
                if response.body:
                    session.prefetched[url] = response
                result = _direct(platform, url, _media_kind(mime))
            elif mime in ("text/html", "application/xhtml+xml"):
                final = validate_source(platform, response.url)
                source = connectors.platform_for_url(url)
                if (source != connectors.platform_for_url(final) or (platform not in _SEARCH and platform not in ("web", source))
                        or (source == "web" and urlsplit(url).hostname.removeprefix("www.") !=
                            urlsplit(final).hostname.removeprefix("www."))):
                    raise NetworkError("The page does not match the selected source. Use the original public page.")
                direct = False
                result = _parse(response.text, final, platform)
            else:
                raise NetworkError("Expected a public HTML page or supported photo or video. " + _FALLBACK)
    selected = list(islice((item for item in result["media"] if _eligible(item, kind, direct=direct)), limit + 1))
    if not selected:
        raise NetworkError("No matching downloadable media in the public response. " + _FALLBACK)
    if len(selected) > limit:
        result["warnings"].append("Reached the selected file limit.")
    # Keep discovered addresses out of persistent metadata even when a site
    # uses a CDN URL as an alt label, title, or structured data value.
    for entry in [result, *selected, *result["evidence_hints"]]:
        for field in ("title", "description", "value", "subject_name"):
            if field in entry and _contains_address(entry[field]):
                entry[field] = ""
        if "name_hints" in entry:
            entry["name_hints"] = [h for h in entry["name_hints"] if not _contains_address(h["name"])]
    result["evidence_hints"] = [h for h in result["evidence_hints"] if h["value"]]
    result["media"] = selected[:limit]
    return result


def download_media(url, max_bytes=20 * _MIB):
    """Fetch a vetted candidate with a size cap. store_upload verifies actual bytes."""
    url = _checked(url)
    with batch() as session:
        response = session.prefetched.pop(url, None) or session.request(url, max_bytes, media=True)
        if len(response.body) > max_bytes or not _media_kind(_mime(response)):
            raise NetworkError("The site did not return a supported media file within the size limit.")
        return response.body, _mime(response)
