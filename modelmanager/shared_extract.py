"""Offline extraction and inert previews for shared public profile pages.

The archive is the original response, never the parsed tree. These helpers emit
unverified suggestions only and never load a referenced resource.
"""
from __future__ import annotations

from html import escape
from itertools import chain
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, ParserRejectedMarkup, Tag

from . import profile_fields as profile
from .connectors import platform_for_url
from .profile_lookup import _fold
from .public_import import _best_image
from .shared_routes import clean_share

_SKIP = {"script", "style", "iframe", "frame", "frameset", "object", "embed", "form",
         "input", "select", "textarea", "button", "canvas", "svg", "math", "template",
         "noscript", "audio", "video", "link", "base", "meta", "head", "title"}
_FORMAT = {
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "div", "section", "article",
    "header", "footer", "nav", "aside", "main", "blockquote", "pre", "code", "hr",
    "ul", "ol", "li", "dl", "dt", "dd", "strong", "em", "b", "i", "u", "s", "sub",
    "sup", "small", "table", "thead", "tbody", "tfoot", "caption", "tr", "td", "th",
}
_RELATED = re.compile(r"(?:^|[\s_-])(?:comments?|recommendations?|recommended|similar|related|"
                      r"suggestions?|suggested|byline|sidebar|adverts?|advertising)(?:$|[\s_-])", re.I)
_SENSITIVE = re.compile(r"\b(?:passw(?:or)?d|access[_ -]?token|api[_ -]?key|client[_ -]?secret|"
                        r"authorization|sessionid|auth[_ -]?token|cookie|csrf|secret|signature)\b", re.I)
_NOT_FACT = {"email", "telephone", "phone", "phonenumber", "address", "contactpoint", "legalname",
             "realname", "birthname", "http", "https", "constructor", "prototype", "javascript"}
_PROPERTIES = {"birthDate": "Date of birth", "birthPlace": "Birthplace", "alternateName": "Aliases",
               "jobTitle": "Profession", "nationality": "Nationality", "givenName": "Given name",
               "familyName": "Family name", "gender": "Gender", "height": "Height", "weight": "Weight",
               "description": "Biography", "name": "Name", "award": "Awards", "knowsLanguage": "Languages"}
_EXTRA = {"about": "bio", "about me": "bio", "profile description": "bio", "hair": "hair color",
          "eyes": "eye color", "height (cm)": "height", "weight (kg)": "weight"}
_NAMES = {"name", "stage name", "model name", "display name", "performer name", "artist name"}
_MORE_LABELS = {"age", "birthday", "gender", "ethnicity", "official website", "country",
                "feature dancer", "shoe size (us)", "shoe size", "astrological sign", "languages",
                "occupation", "followers", "following", "rank", "views", "hometown", "zodiac sign"}
_GATE = re.compile(r"\b(?:private account|security check|verification required|challenge required)\b", re.I)
_OTHER_SECTION = re.compile(
    r"^(?:(?:user |recent |latest )?comments?|reviews?|(?:similar|related|suggested|recommended)\s+"
    r"(?:models?|profiles?|people|artists?|performers?|actresses|babes)|you may also like)\b", re.I)
_MAX_CHARS = 3 * 1024 * 1024
_MAX_TAGS = 50000


def _parse(html):
    if not isinstance(html, str) or len(html) > _MAX_CHARS or html.count("<") > _MAX_TAGS:
        return None
    try:
        return BeautifulSoup(html, "html.parser")
    except (ParserRejectedMarkup, AssertionError, ValueError, RecursionError, OverflowError):
        return None


def render_preview(html: str) -> str:
    """Construct fresh, allowlisted markup. No original tag attributes survive."""
    soup = _parse(html)
    if soup is None:
        return "<p>Preview unavailable. Open the saved source instead.</p>"
    parts = []
    remaining = 512 * 1024
    clipped = False

    def emit(value):
        nonlocal remaining, clipped
        if len(value) > remaining:
            remaining = 0
            clipped = True
        else:
            parts.append(value)
            remaining -= len(value)

    def walk(node, depth):
        nonlocal clipped
        if depth > 90:
            clipped = True
            return
        for child in node.children:
            if not remaining:
                break
            if type(child) is NavigableString:
                emit(escape(str(child)))
            elif isinstance(child, Tag) and child.name not in _SKIP and not _hidden(child):
                if child.name == "img":
                    label = _clean(child.get("alt"), 150)
                    if label:
                        emit("[Image: " + escape(label) + "]")
                elif child.name in {"hr", "br"}:
                    emit("<" + child.name + ">")
                elif child.name in _FORMAT:
                    emit("<" + child.name + ">")
                    if remaining:
                        walk(child, depth + 1)
                        parts.append("</" + child.name + ">")
                else:
                    walk(child, depth + 1)

    walk(soup.body or soup, 0)
    if clipped:
        parts.append("<p>Preview shortened. The saved source contains the full page.</p>")
    return "".join(parts).strip() or "<p>No static page content. Open the saved source.</p>"


def _clean(value, limit=2000):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", " ", value[:limit])
    return " ".join(value.split())


def _hidden(tag):
    return ("hidden" in tag.attrs or str(tag.get("aria-hidden", "")).lower() == "true"
            or re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", tag.get("style", "")[:500], re.I))


def _node_text(tag, limit=2000):
    """Do not repeatedly materialize an entire nested table to read one cell."""
    parts = []
    for part in tag.strings:
        piece = part[:limit].strip()
        if piece:
            parts.append(piece)
            limit -= len(piece) + 1
            if limit <= 0:
                break
    return " ".join(parts)


def _reference(value, base):
    """Keep public, durable links only. Never expand the page into a crawl."""
    if not isinstance(value, str) or len(value) > 2048:
        return ""
    value = value.strip()
    if not value or value.startswith("#") or any(c.isspace() for c in value):
        return ""
    try:
        joined = urljoin(base, value)
        return "" if _SENSITIVE.search(joined) else clean_share(joined)
    except (ValueError, UnicodeError):
        return ""


def _list(value):
    return value[:150] if isinstance(value, list) else [value]


def _person(soup):
    """Resolve a ProfilePage mainEntity, including an @id reference in @graph."""
    nodes = []
    for tag in soup.find_all("script", type=re.compile(r"^application/ld\+json\b", re.I), limit=24):
        data = tag.string or ""
        if len(data) > 250000:
            continue
        try:
            items = _list(json.loads(data))
        except (ValueError, RecursionError, OverflowError):
            continue
        for item in items:
            if isinstance(item, dict):
                nodes.append(item)
                nodes.extend(x for x in _list(item.get("@graph")) if isinstance(x, dict))
            if len(nodes) > 500:
                return None
    def is_person(node):
        return any(value in ("Person", "http://schema.org/Person", "https://schema.org/Person")
                   for value in _list(node.get("@type")))

    by_id = {x["@id"]: x for x in nodes if isinstance(x.get("@id"), str)}
    primary, people = [], []
    for obj in nodes:
        if is_person(obj):
            people.append(obj)
        for entity in _list(obj.get("mainEntity")):
            if isinstance(entity, str):
                entity = by_id.get(entity)
            if isinstance(entity, dict):
                if isinstance(entity.get("@id"), str) and "@type" not in entity:
                    entity = by_id.get(entity["@id"], entity)
                if is_person(entity):
                    primary.append(entity)
    choices = primary or people
    if len(choices) > 1:
        return None
    return choices[0] if choices else {}


def _value(item):
    """Flatten human-readable schema.org quantities and descriptive values."""
    if isinstance(item, dict):
        if "value" in item:
            amount = item.get("value")
            unit = item.get("unitText") or item.get("unitCode") or ""
            if isinstance(amount, (int, float, str)) and isinstance(unit, str):
                return _clean(f"{amount} {unit}")
        item = item.get("name") or item.get("@value")
    if isinstance(item, (int, float)):
        return str(item)[:100]
    return profile._plain(item, 2000)


def _properties(person):
    for label, items in list(person.items())[:150]:
        if label.startswith("@") or label in {"image", "thumbnailUrl", "sameAs", "url", "mainEntityOfPage"}:
            continue
        if label == "additionalProperty":
            for attr in _list(items):
                if isinstance(attr, dict) and isinstance(attr.get("name"), str):
                    yield attr["name"], _value(attr)
            continue
        if label == "interactionStatistic":
            for attr in _list(items):
                if isinstance(attr, dict):
                    kind = attr.get("interactionType")
                    kind = kind.get("@type") if isinstance(kind, dict) else kind
                    if isinstance(kind, str):
                        yield kind.rsplit("/", 1)[-1], _value(attr.get("userInteractionCount"))
            continue
        values = [_value(item) for item in _list(items)]
        yield _PROPERTIES.get(label, label), ", ".join(filter(None, values))[:2000]


def _pairs(root, lines):
    """Read both known profile fields and arbitrary site-specific label/value pairs."""
    for tag in root.find_all(["tr", "dt"], limit=400):
        if tag.name == "tr":
            cells = tag.find_all(["td", "th"], recursive=False, limit=3)
            if len(cells) == 2:
                yield _node_text(cells[0], 81), _node_text(cells[1])
        else:
            other = tag.find_next_sibling()
            if other and other.name == "dd":
                yield _node_text(tag, 81), _node_text(other)
    for tag in root.find_all(class_=re.compile(r"(?:^|[-_])label$", re.I), limit=200):
        value = tag.find_next_sibling()
        if value:
            yield _node_text(tag, 81), _node_text(value)
    for item in root.find_all("li", limit=300):
        label = item.find(["strong", "b", "label", "span"], recursive=False)
        if label and label.next_sibling:
            key = _node_text(label, 81).strip(" :")
            line = _node_text(item)
            if 0 < len(key) <= 70 and line.startswith(key):
                yield key, line[len(key):].strip(" :")
    for index, line in enumerate(lines):
        label, sep, value = line.partition(":")
        label = label.strip()
        if len(label) > 70:
            continue
        if not sep and not (label.casefold() in _NAMES or label.casefold() in _MORE_LABELS
                            or label.casefold() in profile.EXTRA_LABELS
                            or profile._key(label)):
            continue
        if not value.strip():
            value = profile.next_value(lines, index)
        yield label, value
    for key, value in profile._structured_rows(root):
        if _fold(key) not in {"image", "url", "sameas", "thumbnailurl", "contenturl"}:
            yield _PROPERTIES.get(key, key), value


def _name(value):
    value = profile._display_name(value)
    value = re.sub(r"^(?:profile|bio(?:graphy)?|model|actress|performer)\s*:\s*", "", value, flags=re.I)
    return "" if value.casefold() in {"bio", "model", "about", "about me", "profiles", "models"} else value


def _prune(root, depth=0):
    """Remove unrelated regions before reading names, facts or media URLs."""
    # End a related section at the next heading of equal or higher rank.
    skip = 0
    for tag in list(root.children):
        if not isinstance(tag, Tag):
            if skip:
                tag.extract()
            continue
        if tag.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            rank = int(tag.name[1])
            if rank <= skip:
                skip = 0
            if not skip and _OTHER_SECTION.match(_node_text(tag, 120)):
                skip = rank
        roles = " ".join([tag.get("id", ""), *tag.get("class", [])])
        if (skip or depth > 95 or _hidden(tag) or _RELATED.search(roles)
                or tag.name in {"nav", "aside", "footer"}
                or tag.get("itemprop") in {"author", "publisher", "review", "comment"}
                or (tag.name in _SKIP and tag.name not in {"head", "script", "meta"})):
            tag.decompose()
        elif tag.name not in {"meta", "script"}:
            _prune(tag, depth + 1)


def _profile_meta(meta):
    for key, value in meta.items():
        if key.startswith(("og:profile:", "profile:")):
            yield key.split(":")[-1].replace("_", " ").capitalize(), value
        elif key in {"keywords", "og:locale", "og:site_name"}:
            yield key.removeprefix("og:").replace("_", " ").capitalize(), value


def extract_profile(html: str, url: str, hint: str = "") -> dict:
    """Return a bounded private record with source details and CMS suggestions."""
    out = dict(fields={}, facts={}, links=[], images=[], text="", title="", canonical=url, warning="")
    soup = _parse(html)
    if soup is None:
        out["warning"] = "This page is too complex to parse safely. Review its saved source."
        return out
    base_tag = soup.find("base", href=True)
    base = (_reference(base_tag["href"], url) if base_tag else "") or url
    meta = {}
    for tag in soup.find_all("meta", content=True, limit=200):
        key = tag.get("property") or tag.get("name")
        if key:
            meta.setdefault(key.lower(), _clean(tag["content"], 4096))
    title = _clean(soup.title.get_text(" ", strip=True), 500) if soup.title else ""
    out["title"] = title or meta.get("og:title", "")[:500] or meta.get("twitter:title", "")[:500]
    canonical = soup.find("link", rel=re.compile("^canonical$", re.I), href=True)
    out["canonical"] = ((_reference(canonical["href"], base) if canonical else "")
                        or _reference(meta.get("og:url"), base) or url)
    me = [tag["href"] for tag in soup.find_all("link", href=True, rel="me", limit=32)]
    _prune(soup)
    person = _person(soup)
    for tag in soup.find_all("script"):
        tag.decompose()
    root = soup.find("main") or soup.body or soup
    headings = [_clean(h.get_text(" ", strip=True), 500) for h in root.find_all("h1", limit=3)]
    if any(profile._GATE.search(s) or _GATE.search(s) for s in [title, meta.get("og:title", ""), *headings]):
        out["warning"] = "The page appears to be an access prompt or error. Check the saved source."
        return out
    if person is None or len(headings) > 1 or len(root.find_all(itemtype=re.compile(r"/Person/?$"), limit=2)) > 1:
        out["warning"] = "Several possible subjects. Review the saved page before choosing a profile."
        return out

    provider = platform_for_url(url)
    lines = profile._html_lines(provider, root)[:2500]
    out["text"] = "\n".join(_clean(line, 5000) for line in lines)[:50000]
    rows = []
    seen = set()
    names = []
    for key, value in chain(_properties(person), _pairs(root, lines), _profile_meta(meta)):
        key, value = _clean(key, 80).strip(" :"), _clean(value)
        folded = _fold(key)
        if (not folded or folded in _NOT_FACT or not value or _SENSITIVE.search(key + " " + value)
                or not key[0].isalpha() or (folded, value) in seen):
            continue
        seen.add((folded, value))
        if len(out["facts"]) < 150:
            label, index = key, 1
            while label in out["facts"]:
                index += 1
                label = f"{key} ({index})"
            out["facts"][label] = value
        if key.casefold() in _NAMES and _name(value):
            names.append(_name(value))
        if key.casefold() in {"height (cm)", "weight (kg)"} and re.fullmatch(r"\d{1,3}(?:[.,]\d+)?", value):
            value += " " + key[-3:-1].lower()
        rows.append((_EXTRA.get(key.casefold(), key), value))

    if headings and _name(headings[0]):
        names.append(_name(headings[0]))
    if len({_fold(name) for name in names}) > 1:
        out["warning"] = "The profile names disagree. Check the saved page before assigning it."
        return out
    if provider == "babepedia":
        candidates, extras = profile._from_lines(provider, lines)
        if not names and len(candidates) == 1:
            names.extend(candidates)
        rows.extend(extras)
    bio = root.select_one("#bio, .bio, .profile-bio, .profile-description, #biography, .biography, .about-me, "
                          "[data-test='bio-description'], [itemprop='description']")
    if bio and not bio.find(["table", "dl", "ul", "h1", "h2"]):
        rows.insert(0, ("bio", bio.get_text(" ", strip=True)))
    for tag in root.find_all(["h2", "h3", "h4"], limit=48):
        if re.fullmatch(r"about(?: .{1,120})?|bio(?:graphy)?", tag.get_text(" ", strip=True), re.I):
            block = tag.find_next_sibling()
            if block and block.name in {"p", "div"}:
                rows.append(("bio", block.get_text(" ", strip=True)))
    rows.extend(("bio", meta.get(key)) for key in ("og:description", "twitter:description", "description"))
    # A plain lead paragraph can be the only biography on a small portfolio.
    if headings and names:
        lead = root.find("h1").find_next_sibling()
        if lead and lead.name == "p" and not lead.find(["img", "a", "button"]):
            intro = lead.get_text(" ", strip=True)
            if 20 <= len(intro) <= 2000 and ":" not in intro:
                rows.append(("bio", intro))
    out["fields"] = profile._normalize(rows)
    if not names:
        full = " ".join(meta.get(k, "") for k in ("profile:first_name", "profile:last_name"))
        for value in (full, meta.get("og:title"), meta.get("twitter:title"), title, meta.get("profile:username"),
                      hint if out["fields"] or out["facts"] else ""):
            if _name(value):
                names.append(_name(value))
                break
    if names:
        out["fields"]["display_name"] = names[0]

    def collect(category, ref):
        if len(out[category]) < 100:
            link = _reference(ref, base)
            if link and link != url and link not in out[category]:
                out[category].append(link)

    for key in ("url", "sameAs"):
        for link in _list(person.get(key)):
            collect("links", link.get("url") if isinstance(link, dict) else link)
    for link in me:
        collect("links", link)
    for key in ("image", "thumbnailUrl"):
        for image in _list(person.get(key)):
            collect("images", (image.get("contentUrl") or image.get("url")) if isinstance(image, dict) else image)
    for key in ("og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src"):
        collect("images", meta.get(key))
    for tag in root.find_all(["img", "a", "meta"], limit=1000):
        if tag.name == "img":
            _best_image(tag, base)
            collect("images", tag.get("src"))
        elif tag.name == "a":
            collect("links", tag.get("href"))
        elif tag.get("itemprop") in {"image", "thumbnailUrl", "sameAs", "url"}:
            collect("links" if tag["itemprop"] in {"sameAs", "url"} else "images", tag.get("content"))
    return out
