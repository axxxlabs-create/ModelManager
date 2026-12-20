"""Best-effort public attachments. Only the canonical post page survives a job."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, SoupStrainer

from . import safe_http, tiktok_profile
from .connectors import RobotsPolicy, _valid_ref
from .safe_http import NetworkError
from .tiktok_profile import Blocked

CDNS = ("tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com", "tiktokv.com", "tiktokv.us",
        "tiktok.com", "tiktokcdn-us.net")
MIB = 1024 * 1024


def _cdn(url):
    safe = _valid_ref(url)
    if safe and safe.startswith("https://"):
        host = urlsplit(safe).netloc
        if any(host == domain or host.endswith("." + domain) for domain in CDNS):
            return safe
    raise NetworkError("The post has no supported public file URL.")


def _field(obj, *keys):
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def _media_from_item(item, handle, vid, kind):
    if not isinstance(item, dict) or str(item.get("id")) != vid:
        return []
    author = item.get("author")
    if isinstance(author, dict):
        if author.get("privateAccount") or author.get("secret"):
            return []
        author = author.get("uniqueId")
    if not isinstance(author, str) or author.lower() != handle:
        return []
    if (item.get("privateItem") or item.get("secret") or item.get("friendsOnly")
            or item.get("isForStory") or item.get("isContentClassified")
            or item.get("downloadOff") or item.get("isPrivate")
            or item.get("allowDownload") in (False, "0", "false") or item.get("downloadDisabled")
            or _field(item, "video", "allowDownload") in (False, "0", "false")
            or _field(item, "video", "downloadOff")
            or _field(item, "imagePost", "allowDownload") in (False, "0", "false")
            or _field(item, "imagePost", "downloadOff")):
        return []
    if kind == "video":
        # A playback stream is not a download offer.
        value = _field(item, "video", "downloadAddr")
        return [("video", 1, value)] if isinstance(value, str) and value else []
    images = _field(item, "imagePost", "images")
    if not isinstance(images, list) or len(images) > 50:
        return []
    refs = []
    for index, image in enumerate(images, 1):
        urls = _field(image, "imageURL", "urlList")
        refs.append(("image", index, urls[0] if isinstance(urls, list) and urls else None))
    return refs


def post_files(html, source):
    """Only inspect a matching post and author in recognized public JSON containers."""
    if html.count("<") > 50000:
        raise NetworkError("The post is too complex to read.")
    handle, kind, vid = urlsplit(source).path.strip("/").lower().split("/")
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(["input", "title", "link", "script"]))
    title = soup.title.get_text(" ", strip=True)[:200] if soup.title else ""
    if (re.search(r"\b(log ?in|sign ?in|security check|captcha|verification)\b", title, re.I)
            or soup.find("input", type="password")):
        raise Blocked("TikTok requires sign-in or verification.")
    canonical = soup.find("link", rel="canonical", href=True)
    if canonical:
        href = canonical["href"]
        if href.startswith("/@"):
            href = tiktok_profile.ORIGIN + href
        if tiktok_profile.parse_links([href])[0]["share_url"] != source:
            raise NetworkError("The requested post changed.")
    for node in soup.find_all("script", id=["__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE"], limit=4):
        raw = node.string or ""
        if len(raw) > 2 * MIB or raw.count("{") + raw.count("[") > 30000 or raw.count(",") > 60000:
            continue
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if node["id"] == "SIGI_STATE":
            item = _field(data, "ItemModule", vid)
        else:
            detail = _field(data, "__DEFAULT_SCOPE__", "webapp.video-detail")
            if _field(detail, "statusCode") not in (None, 0, "0"):
                return []
            item = _field(detail, "itemInfo", "itemStruct")
        if item is not None:
            return _media_from_item(item, handle.removeprefix("@"), vid, kind)
    return []


class PublicFiles:
    """Bound each job and stop further file requests after a provider block."""
    def __init__(self, check):
        self.check = check
        self.page_rules = tiktok_profile.public_rules()
        self.file_rules = RobotsPolicy(robots_fetch=self._robots)
        self.left = 256 * MIB
        self.requests = 0
        self.notice = ""

    def _blocked(self):
        self.notice = "TikTok restricted file requests. Remaining links were kept without downloads. Try a media ZIP."
        raise Blocked(self.notice)

    def _robots(self, url, **kwargs):
        resp = safe_http.fetch(_cdn(url), max_redirects=0, max_bytes=256 * 1024, timeout=8)
        if resp.status not in (200, 404) or (resp.status == 200 and
                (resp.body.lstrip().startswith(b"<") or "html" in resp.headers.get("content-type", "").lower())):
            self._blocked()
        return resp

    def _allowed(self, url):
        self.check()
        _cdn(url)
        if not self.file_rules.allowed(url):
            self._blocked()
        self.file_rules.wait(url)
        return True

    def _check(self):
        self.check()
        if self.notice:
            raise NetworkError(self.notice)
        if self.left <= 0 or self.requests >= 200:
            self.notice = "The download limit was reached. Use smaller batches for additional files."
            raise NetworkError(self.notice)

    def post(self, source):
        self._check()
        try:
            html = tiktok_profile.read_public_page(source, rules=self.page_rules)
            return post_files(html, source)
        except Blocked:
            self._blocked()

    def fetch(self, url, kind):
        self._check()
        url = _cdn(url)
        self.requests += 1
        self._allowed(url)
        allowance = min(self.left, (32 if kind == "video" else 12) * MIB)
        self.left -= allowance
        resp = safe_http.fetch(url, check_redirect=self._allowed, max_redirects=2,
                               max_bytes=allowance, timeout=30)
        self.left += allowance - len(resp.body)
        if resp.status in (401, 403, 429, 451):
            self._blocked()
        mime = resp.headers.get("content-type", "").partition(";")[0].lower().strip()
        if resp.status == 200:
            if kind == "video" and mime in ("video/mp4", "video/webm"):
                return resp.body, "post.webm" if mime == "video/webm" else "post.mp4"
            if kind in ("image", "cover") and mime in ("image/jpeg", "image/webp", "image/png", "image/avif"):
                return resp.body, "image.jpg"
        raise NetworkError("TikTok did not provide a supported file.")
