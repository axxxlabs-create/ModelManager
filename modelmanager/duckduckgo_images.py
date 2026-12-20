"""Bounded public DuckDuckGo image search; no account or API credentials.

The browser's ephemeral search token and image download URLs are never stored.
An access challenge stops the search rather than being solved or worked around.
"""
from __future__ import annotations

import html
import json
import math
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from . import safe_http
from .public_import import _checked
from .safe_http import NetworkError

ORIGIN = "https://duckduckgo.com"
HOSTS = {"duckduckgo.com"}
DEFAULTS = {"keywords": ["portrait", "photos"], "limit": 25, "safesearch": "moderate"}
MAX_KEYWORDS = 8
MAX_PAGES = 3
MAX_RESPONSE = 3 * 1024 * 1024
MAX_SECONDS = 300
_TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,200}")
_BLOCK = re.compile(r"unfortunately, bots use duckduckgo too|anomaly-modal|id=[\"']challenge-form", re.I)
_CONTROLS = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


class SearchBlocked(NetworkError):
    """Search stopped; the caller may retain a bounded cooldown."""

    def __init__(self, message, retry_after=900):
        super().__init__(message)
        self.retry_after = min(max(int(retry_after), 60), 86400)


def options(data):
    """Normalize a complete settings object without network access."""
    if not isinstance(data, dict):
        raise ValueError("DuckDuckGo settings must be an object.")
    keywords = data.get("keywords", DEFAULTS["keywords"])
    if not isinstance(keywords, list) or len(keywords) > MAX_KEYWORDS:
        raise ValueError("Enter up to eight keyword lines.")
    unique = {}
    for value in keywords:
        if not isinstance(value, str) or len(value) > 100 or _CONTROLS.search(value):
            raise ValueError("Each keyword line must contain at most 100 characters without control characters.")
        value = " ".join(value.split())
        if value:
            unique.setdefault(value.casefold(), value)
    limit = data.get("limit", DEFAULTS["limit"])
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("The image limit must be a whole number from 1 to 100.")
    safe = data.get("safesearch", DEFAULTS["safesearch"])
    if safe not in ("strict", "moderate", "off"):
        raise ValueError("Choose strict, moderate or off for SafeSearch.")
    return {"keywords": list(unique.values()), "limit": limit, "safesearch": safe}


def queries_for(name, keywords):
    if not isinstance(name, str) or not name.strip() or len(name) > 120 or _CONTROLS.search(name):
        raise ValueError("Save a valid model name before starting an image search.")
    # Quoted names reduce unrelated word matches. Embedded quotes are separators.
    quoted = '"' + " ".join(name.replace('"', " ").split()) + '"'
    return [quoted + (" " + value if value else "") for value in (keywords or [""])]


def search_page(query, safesearch="moderate"):
    return ORIGIN + "/?" + urlencode({"q": query, "iax": "images", "ia": "images",
                                      "kp": {"strict": "1", "moderate": "-1", "off": "-2"}[safesearch]})


def extract_token(text):
    text = html.unescape(text)
    patterns = (r'\bvqd\s*=\s*"([^"\s]+)"', r"\bvqd\s*=\s*'([^'\s]+)'",
                r'"vqd"\s*:\s*"([^"\s]+)"', r"\bvqd=([^&\s<>\"']+)")
    for pattern in patterns:
        match = re.search(pattern, text)
        if match and _TOKEN.fullmatch(match.group(1)):
            return match.group(1)
    raise NetworkError("DuckDuckGo did not provide a search token. It may have changed or restricted access; try later.")


def next_page(value, query, token, safesearch):
    """Use only an explicitly returned next cursor, preserving query and token."""
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise NetworkError("DuckDuckGo returned an invalid next page.")
    target = safe_http.validate_public_url(urljoin(ORIGIN + "/", value))
    parts = urlsplit(target)
    if parts.scheme != "https" or parts.netloc != "duckduckgo.com" or parts.path != "/i.js":
        raise NetworkError("DuckDuckGo returned a next page outside image search.")
    try:
        pairs = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=30)
    except ValueError:
        raise NetworkError("DuckDuckGo returned an invalid next page.") from None
    params = {}
    for key, val in pairs:
        if key in params or key not in {"q", "o", "p", "s", "u", "l", "vqd", "f", "ct", "v7exp"}:
            raise NetworkError("DuckDuckGo returned an unsupported next page.")
        params[key] = val
    if params.get("q", query) != query or not re.fullmatch(r"\d{1,6}", params.get("s", "")):
        raise NetworkError("DuckDuckGo changed the image query or cursor.")
    if "vqd" in params and params["vqd"] != token:
        raise NetworkError("DuckDuckGo changed the search token; start a fresh search.")
    # The returned next link often omits vqd. Never change the user's settings.
    params.update(q=query, vqd=token, o="json", p="-1" if safesearch == "off" else "1", l="wt-wt")
    return ORIGIN + "/i.js?" + urlencode(params)


def parse_results(payload, query):
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise NetworkError("DuckDuckGo returned an unexpected image response. Try later or update the scraper.")
    if len(payload["results"]) > 1000:
        raise NetworkError("DuckDuckGo returned too many results in one response.")
    result = []
    for row in payload["results"]:
        if not isinstance(row, dict):
            continue
        try:
            image = _checked(row.get("image"))
            source = _checked(row.get("url"), durable=True)
        except (NetworkError, TypeError, ValueError):
            continue
        title = row.get("title")
        if not isinstance(title, str) or _CONTROLS.search(title) or re.search(r"https?://", title, re.I):
            title = "DuckDuckGo image"
        result.append({"image_url": image, "source_url": source,
                       "title": html.unescape(title).strip()[:300] or "DuckDuckGo image",
                       "query": query})
    return result


class Search:
    def __init__(self, checkpoint=None):
        self.checkpoint = checkpoint or (lambda: None)
        self.deadline = time.monotonic() + MAX_SECONDS
        self.previous = 0.0
        self.pages = 0

    def _read(self, url):
        self.checkpoint()
        if time.monotonic() > self.deadline:
            raise NetworkError("The five-minute image-search limit was reached. Use fewer keywords or a smaller limit.")
        wait = 1.0 - (time.monotonic() - self.previous)
        if wait > 0:
            time.sleep(wait)
            self.checkpoint()
        self.previous = time.monotonic()
        response = safe_http.fetch(url, allowed_hosts=HOSTS, max_redirects=0,
                                   max_bytes=MAX_RESPONSE, timeout=20,
                                   headers={"Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
                                            "Accept-Language": "en-US,en;q=0.8", "Referer": ORIGIN + "/"})
        if response.status in {202, 401, 403, 429, 451} or _BLOCK.search(response.text):
            retry = 900
            try:
                raw = response.headers.get("retry-after", "")
                retry = int(raw) if raw.isdigit() else int(parsedate_to_datetime(raw).timestamp() - time.time()) + 1
            except (TypeError, ValueError, OverflowError, OSError):
                pass
            raise SearchBlocked("DuckDuckGo restricted this search or requested a challenge. Search stopped; try later.", retry)
        if response.status != 200:
            raise NetworkError(f"DuckDuckGo returned HTTP {response.status}. Try the search later.")
        return response

    def results(self, queries, limit=25, safesearch="moderate"):
        """Distribute a total candidate budget over keywords, downloading serially."""
        found, seen = 0, set()
        for index, query in enumerate(queries):
            remaining = limit - found
            if remaining <= 0:
                return
            share = math.ceil(remaining / (len(queries) - index))
            landing = self._read(search_page(query, safesearch))
            token = extract_token(landing.text)
            address = ORIGIN + "/i.js?" + urlencode({"q": query, "o": "json", "l": "wt-wt",
                        "vqd": token, "p": "-1" if safesearch == "off" else "1"})
            visited, selected = set(), 0
            for _ in range(MAX_PAGES):
                if address in visited:
                    raise NetworkError("DuckDuckGo repeated a page cursor. Search stopped to avoid a loop.")
                visited.add(address)
                response = self._read(address)
                self.pages += 1
                try:
                    payload = json.loads(response.body)
                except (ValueError, UnicodeError):
                    raise NetworkError("DuckDuckGo did not return image results. It may require a browser challenge; try later.") from None
                rows = parse_results(payload, query)
                for row in rows:
                    if row["image_url"] in seen:
                        continue
                    seen.add(row["image_url"])
                    found += 1
                    selected += 1
                    yield row
                    if selected >= share or found >= limit:
                        break
                if selected >= share or found >= limit or not payload.get("next") or not payload["results"]:
                    break
                address = next_page(payload["next"], query, token, safesearch)
