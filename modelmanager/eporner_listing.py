"""Read only the three selected public directory pages, without any I/O.

Labels and slugs are unverified stage names. No page scripts run, and links
to images, videos or other sites never become candidate profiles.
"""
from __future__ import annotations

from html import unescape
from html.parser import HTMLParser
import re
import unicodedata
from urllib.parse import parse_qsl, quote, unquote, urlsplit

URL_TEMPLATE = (
    "https://www.eporner.com/pornstar-list/female/{1,2,3}/?"
    "age_max=32&height_max=79.57885866&bust_max=47&waist_max=28&hips_max=36&"
    "cup%5B0%5D=BB&cup%5B1%5D=C&cup%5B2%5D=D&cup%5B3%5D=DD&ethnicity=Caucasian&"
    "eye%5B0%5D=Black&eye%5B1%5D=Blue&eye%5B2%5D=Green&eye%5B3%5D=Grey&unit=in"
)
MAX_MHTML = 32 * 1024 * 1024
MAX_HTML = 4 * 1024 * 1024
MAX_PROFILES = 500
_HOSTS = {"eporner.com", "www.eporner.com"}
_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\\\u202a-\u202e\u2066-\u2069\ufffd]")
_GATE = re.compile(
    r"\b(?:access denied|just a moment|checking your browser|security check|"
    r"verify (?:that )?you(?: are|'re) (?:a )?human|captcha|challenge required|"
    r"age verification required|sign in required|attention required|request blocked|"
    r"too many requests|forbidden|unusual traffic|service unavailable)\b", re.I)
_SKIP = {"script", "style", "template", "noscript", "textarea", "iframe", "footer", "nav",
         "aside", "svg", "object"}
_GENERIC = re.compile(r"(?:view|open|see|more|visit|profile|pornstar|videos?|photos?|pictures?|"
                      r"watch|details|read more|click here|view profile|eporner|\d+[kmb]?)", re.I)
_SUFFIX = re.compile(
    r"\s*(?:[|·–—-]\s*)?(?:(?:\(?[\d,.]+[kmb]?\)?\s+)?(?:porn\s+|xxx\s+)?"
    r"(?:videos?|clips?|pics?|pictures?|photos?|movies?)|pornstar(?: profile)?|"
    r"profile|(?:on |@ )?eporner(?:\.com)?)(?:\s+.*)?$", re.I)


def page_url(number: int) -> str:
    if type(number) is not int or number not in (1, 2, 3):
        raise ValueError("Choose directory page 1, 2 or 3.")
    return URL_TEMPLATE.replace("{1,2,3}", str(number))


def listing_matches(url: str, number: int) -> bool:
    """Check an archive origin or a redirect, including every filter value."""
    try:
        expected = urlsplit(page_url(number))
        if not isinstance(url, str) or len(url) > 4096 or _UNSAFE.search(url):
            return False
        parsed = urlsplit(url)
        paths = {expected.path.rstrip("/")}
        if number == 1:
            paths.add("/pornstar-list/female")
        return (parsed.scheme == "https" and parsed.netloc.lower() in _HOSTS
                and parsed.path.removesuffix("/") in paths
                and sorted(parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=32))
                == sorted(parse_qsl(expected.query)))
    except ValueError:
        return False


def canonical_profile(url: str) -> str | None:
    """Accept only direct Eporner profile routes. Drop query and fragment."""
    if not isinstance(url, str) or len(url) > 4096 or _UNSAFE.search(url):
        return None
    try:
        url = url.strip()
        parts = urlsplit(url)
        if parts.netloc:
            if parts.netloc.lower() not in _HOSTS or parts.scheme not in ("", "http", "https"):
                return None
        elif parts.scheme or url.startswith("//"):
            return None
        match = re.fullmatch(
            r"/?(?:[a-z]{2}(?:-[a-z]{2})?/)?pornstar/([0-9]{1,16}/)?([^/]{1,1200})(?:/(?:photos|videos))?/?",
            parts.path, re.I)
        if not match:
            return None
        slug = unicodedata.normalize("NFC", unquote(match[2], errors="strict"))
    except ValueError:
        return None
    if (not re.fullmatch(r"[\w.'’()+~ -]{1,120}", slug) or slug.strip() != slug
            or not any(c.isalpha() for c in slug)
            or slug.casefold() in {"list", "all", "page", "male", "female", "popular", "search", "top",
                                "videos", "photos", "index", "latest", "new", "categories"}
            or re.search(r"\.(?:webp|jpe?g|png|gif|svg|mp4|webm|php|js|json|xml|css)$", slug, re.I)):
        return None
    return "https://www.eporner.com/pornstar/" + (match[1] or "") + quote(slug, safe="()+'") + "/"


def _html_bytes(data: bytes, number: int) -> bytes:
    if not isinstance(data, bytes) or not data:
        raise ValueError("The directory page is empty.")
    if len(data) > MAX_MHTML:
        raise ValueError("Choose a saved page up to 32 MiB.")
    prefix = data[:16384].removeprefix(b"\xef\xbb\xbf").lstrip()
    if not prefix.startswith(b"<") and re.search(
            br"(?im)^(?:content-type:\s*multipart/|snapshot-content-location:|mime-version:)", prefix):
        # Share the archive reader's bounded MIME framing and transfer decoders.
        # Read the root HTML part only. Frames and embedded resources are ignored.
        from . import facebook_archive as reader

        def validate(locations):
            if not any(locations) or any(not listing_matches(loc, number) for loc in locations if loc):
                raise ValueError(f"Choose the saved Eporner page {number} with the original filters.")

        _, offsets = reader._parts(data, validate)
        marker, stop = offsets[0][1], offsets[1][0]
        headers, body = reader._headers(data, marker, stop)
        encoding = headers.get("content-transfer-encoding", "binary").lower()
        if encoding not in reader._TRANSFERS or stop - body > 3 * MAX_HTML + 1024:
            raise ValueError("Unsupported encoding or oversized HTML in the saved page.")
        try:
            data = reader._part_bytes(data, marker, body, stop, encoding)
        except ValueError:
            raise ValueError("Could not decode the saved HTML. Save the page again.") from None
    if len(data) > MAX_HTML or data.count(b"<") > 100000:
        raise ValueError("Choose an HTML directory page up to 4 MiB and 100,000 tags.")
    saved = re.search(br"<!--\s*saved from url=\(\d+\)(\S+?)\s*-->", data[:8192], re.I)
    if saved and not listing_matches(unescape(saved[1].decode("utf-8", "replace")), number):
        raise ValueError(f"The HTML was saved from a different page or filters. Choose page {number}.")
    return data


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


def _best_label(url, labels):
    slug = unquote(url.rstrip("/").rsplit("/", 1)[-1])
    base = re.sub(r"^\d+[-_](?=[^\d])", "", slug)
    stem, _, suffix = base.rpartition("-")
    # A short mixed-case key can be part of the URL, but isn't a stage name.
    if (stem and re.fullmatch(r"[a-zA-Z0-9]{5}", suffix)
            and any(c.islower() for c in suffix) and any(c.isupper() for c in suffix)
            and any(c.isdigit() for c in suffix)):
        base = stem
    fallback = re.sub(r"[\s_+\-]+", " ", base).strip()
    if fallback.islower():
        fallback = fallback.title()[:120]
    wanted = _fold(base)
    best = (0, fallback)
    for weight, raw in labels:
        label = unicodedata.normalize("NFC", " ".join(raw.split()))
        if _fold(label) != wanted:
            label = _SUFFIX.sub("", label).strip(" |·–—-")
        if (not 1 <= len(label) <= 120 or not any(c.isalpha() for c in label)
                or _UNSAFE.search(label) or _GENERIC.fullmatch(label)
                or re.search(r"[<>/#=?]|https?:|\d+\s*(?:views|votes|%)", label, re.I)):
            continue
        score = weight + (10 if _fold(label) == wanted else 0)
        if score > best[0]:
            best = (score, label)
    return best


class _Directory(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = {}
        self.skip = []
        self.active = None
        self.heading = False
        self.headings = []

    def _finish(self):
        if self.active:
            if len(self.chunks) > 1:
                self.labels.append((4, " ".join(self.chunks)))
            score, name = _best_label(self.active, self.labels)
            key = self.active.casefold()
            if score > self.found.get(key, (-1,))[0]:
                self.found[key] = (score, name, self.active)
            if len(self.found) > MAX_PROFILES:
                raise ValueError("More than 500 profiles on one page. Check the directory source.")
        self.active = None

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip.append(tag)
        if self.skip:
            return
        if tag in ("title", "h1"):
            self.heading = True
        if tag == "a":
            self._finish()
            self.active = canonical_profile(dict(attrs).get("href"))
            self.labels = []
            self.chunks = []
        if self.active and tag in ("a", "img"):
            for key, value in attrs:
                if key in ("title", "aria-label", "alt", "data-name") and value and len(value) <= 256:
                    if len(self.labels) < 50:
                        self.labels.append((2 if key == "title" else 3, value))

    def handle_data(self, data):
        if self.skip:
            return
        if self.heading and len(self.headings) < 20:
            self.headings.append(data[:512])
        if self.active and len(self.chunks) < 24 and 0 < len(data.strip()) <= 256:
            self.chunks.append(data.strip())
            self.labels.append((5, data.strip()))

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag in ("title", "h1"):
            self.heading = False
        if tag == "a":
            self._finish()


def parse_listing(data: bytes, number: int) -> list[dict]:
    """Return unique names and profile URLs in first-seen order."""
    page_url(number)
    html = _html_bytes(data, number).decode("utf-8-sig", "replace")
    parser = _Directory()
    try:
        parser.feed(html)
        parser.close()
        parser._finish()
    except (AssertionError, RecursionError, OverflowError):
        raise ValueError("Invalid HTML in the directory page.") from None
    # A background challenge-platform script alone can also occur on a full page.
    if (_GATE.search(" ".join(parser.headings))
            or re.search(r"""id=["']challenge-form["']""", html, re.I)
            or not parser.found and (_GATE.search(html[:16384]) or "/cdn-cgi/challenge-platform/" in html)):
        raise ValueError(f"Eporner page {number} was blocked or requires verification.")
    if not parser.found:
        raise ValueError(f"No profile links found on page {number}. Check the filter results or try saved HTML.")
    return [{"url": url, "name": name} for _, name, url in parser.found.values()]
