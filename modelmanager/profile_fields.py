"""Read candidate fields from a single public profile. No fetching or persistence."""
from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup, Comment, NavigableString, ParserRejectedMarkup

_PROVIDERS = {"freeones", "babepedia", "onlyfans"}

_LIMITS = {"name": 120, "bio": 2000, "appearance": 500, "measurements": 120,
           "likes": 2000, "dislikes": 2000, "tattoos": 300, "tattoo_areas": 300,
           "piercings": 150, "piercing_areas": 150}
_APPEARANCE = {"hair": "Hair", "eyes": "Eyes", "bodytype": "Body type", "bra": "Bra",
               "tattoos": "Tattoos", "piercings": "Piercings"}
_LABELS = {
    "height": "height", "weight": "weight", "measurements": "measurements",
    "bodymeasurements": "measurements", "appearance": "appearance",
    "haircolor": "hair", "haircolour": "hair", "eyecolor": "eyes", "eyecolour": "eyes",
    "bodytype": "bodytype", "build": "bodytype", "likes": "likes", "dislikes": "dislikes",
    "bra": "bra", "bracupsize": "bra", "brasize": "bra", "bust": "bust", "waist": "waist",
    "hip": "hips", "hips": "hips", "tattoo": "tattoos", "tattoos": "tattoos",
    "piercings": "piercings", "tattoolocations": "tattoo_areas", "piercinglocations": "piercing_areas",
    "bio": "bio", "biography": "bio", "aboutme": "bio", "description": "bio",
}
# Preserve personal and career information as separate pending source evidence.
# In particular, a date such as 08/02/1994 is not safe to interpret as MM/DD.
EXTRA_LABELS = {
    "aliases": "aliases", "also known as": "aliases",
    "date of birth": "birth_date", "born": "birth_date",
    "place of birth": "birthplace", "birthplace": "birthplace",
    "nationality": "nationality", "profession": "professions", "professions": "professions",
    "career status": "career_status", "career start": "career_start", "career end": "career_end",
    "years active": "years_active",
}
_GATE = re.compile(
    r"\b(?:age (?:verification|check|restricted)|verify your age|confirm your age|"
    r"sign in|log in|login|sign up|access denied|just a moment|checking your browser|"
    r"not found|404|forbidden|captcha|attention required|search results|enable javascript)\b", re.I)
_GENERIC = {"freeones", "babepedia", "onlyfans", "home", "profile", "biography", "unknown", "n/a", "-"}


def _plain(value, limit=2000):
    if not isinstance(value, str) or len(value) > 20000:
        return ""
    if "<" in value and ">" in value:
        try:
            value = BeautifulSoup(value, "html.parser").get_text(" ", strip=True)
        except ParserRejectedMarkup:
            return ""
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", " ", value)
    value = re.sub(r" +([.,!?])", r"\1", " ".join(value.split()))
    if not value or value.casefold() in _GENERIC or re.search(
            r"(?:access_token|api_key|password|client_secret|authorization)\s*[:=]", value, re.I):
        return ""
    # HTML input lengths are measured in UTF-16 code units.
    return value if len(value.encode("utf-16-le")) <= 2 * limit else ""


def _people(item, depth=0):
    """Walk primary entities only. Authors, publishers and related profiles are separate."""
    if depth > 6:
        return
    if isinstance(item, list):
        for child in item:
            yield from _people(child, depth + 1)
    elif isinstance(item, dict):
        types = item.get("@type", [])
        if types == "Person" or isinstance(types, list) and "Person" in types:
            yield item
        else:
            for key in ("@graph", "mainEntity"):
                if key in item:
                    yield from _people(item[key], depth + 1)


def _quantity(field, value):
    """Prefer explicitly labelled metric values. Permit a second unit in parentheses."""
    if isinstance(value, dict):
        number = value.get("value")
        if not isinstance(number, (int, float, str)) or isinstance(number, bool):
            return ""
        value = f"{number} {value.get('unitCode') or value.get('unitText') or ''}"
    raw = _plain(value, 90).lower().replace(",", ".")
    parts = re.fullmatch(r"([^()]+?)(?:\s*\(\s*(?:or\s+)?([^()]+)\))?", raw)
    if not parts:
        return ""
    units = ({"cm": 1, "cmt": 1, "centimeter": 1, "centimeters": 1,
              "m": 100, "mtr": 100, "meter": 100, "meters": 100,
              "in": 2.54, "inh": 2.54, "inch": 2.54, "inches": 2.54}
             if field == "height" else
             {"kg": 1, "kgs": 1, "kgm": 1, "kilogram": 1, "kilograms": 1,
              "lb": .45359237, "lbs": .45359237, "lbr": .45359237, "pounds": .45359237})
    result = None
    for part in filter(None, parts.groups()):
        amount = re.fullmatch(r"(\d{1,3}(?:\.\d{1,4})?)\s*([a-z]+)\.?", part.strip())
        feet = re.fullmatch(r"""(\d)\s*(?:['′]|ft|feet)\s*(\d{1,2})\s*(?:["″]|''|in|inches)?""", part.strip())
        if amount and amount[2] in units:
            factor = units[amount[2]]
            number = float(amount[1]) * factor
        elif field == "height" and feet and int(feet[2]) < 12:
            factor = 2.54
            number = (int(feet[1]) * 12 + int(feet[2])) * factor
        else:
            continue
        if not (50 if field == "height" else 20) <= number <= 300:
            return ""
        if result is not None and abs(number - result) > 2:
            return ""
        if result is None or factor in (1, 100):
            result = number
    return f"{result:.1f}".removesuffix(".0") if result is not None else ""


def _structured_rows(root):
    """Recognize biography rows, never scan unstructured page text for numbers."""
    for tag in root.find_all(attrs={"data-test": True}, limit=250):
        key = re.sub(r"^(?:(?:link|span|bio|subject|profile|value)[_-])+", "", tag["data-test"], flags=re.I)
        yield key, tag.get_text(" ", strip=True)
    for tag in root.find_all(attrs={"itemprop": True}, limit=150):
        yield tag["itemprop"], tag.get("content") or tag.get_text(" ", strip=True)


def _display_name(value):
    value = _plain(value, 500)
    name = re.split(r"\s*[|–—]\s*|\s+-\s+", value, maxsplit=1)[0].strip()
    name = re.sub(r"\s+(?:biography|bio|profile|on onlyfans)$", "", name, flags=re.I)
    name = re.sub(r"\s+\(@[\w.-]+\)$", "", name)
    if _GATE.search(name) or not any(c.isalpha() for c in name):
        return ""
    return _plain(name, 120)


_PAGE_END = re.compile(
    r"^(?:(?:current )?overall rank\b|(?:user |recent |latest )?comments?\b|"
    r"similar (?:models|profiles|babes)|recommendations\b|(?:related |more )?(?:galleries|videos|photos|links)\b|"
    r"[^:]{1,120} (?:photos|videos|links|galleries)(?: \(|$)|[^:]+ biography:|read more on\b)", re.I)
_SECTIONS = {"body", "extra", "personal", "personal info", "appearance", "metric", "imperial",
             "performances", "biography", "show more", "show less"}
_NAMES = {"name", "display name", "stage name"}
_BLOCK = {"address", "article", "br", "dd", "div", "dl", "dt", "h1", "h2", "h3", "h4", "h5",
          "h6", "hr", "li", "main", "ol", "p", "section", "table", "tr", "td", "th", "ul"}


def _trim(provider, lines):
    lines = [" ".join(line.split()) for line in lines if line.strip()]
    lines = [line for line in lines if not re.fullmatch(r"https?://\S+", line, re.I)]
    folded = [line.casefold().rstrip(":") for line in lines]
    if provider == "freeones" and "personal info" in folded:
        lines = lines[folded.index("personal info"):]
    elif provider == "babepedia" and "personal" in folded:
        personal = folded.index("personal")
        # Preserve the alias line just above the biography heading.
        aliases = next((i for i in range(personal - 1, -1, -1)
                        if folded[i].startswith("also known as")), None)
        start = max(0, (aliases if aliases is not None else personal) - 1)
        lines = lines[start:]
    if provider == "onlyfans" or len(lines) == 1:
        return lines
    result, performances = [], False
    for i, line in enumerate(lines):
        heading = line.casefold().rstrip(":")
        if heading == "performances":
            performances = True
        elif heading == "extra" or heading.startswith("about "):
            performances = False
        elif _PAGE_END.search(line[:250]):
            if i + 1 >= len(lines) or lines[i + 1].casefold() != "personal":
                break
        if not performances:
            result.append(line)
    return result


def profile_lines(provider: str, text: str) -> list[str]:
    """Trim navigation and discussion from pasted public profile text."""
    if provider not in _PROVIDERS or not isinstance(text, str) or len(text) > 50000:
        return []
    return _trim(provider, text.splitlines())


def _html_lines(provider, root):
    """Preserve inline text and insert line breaks between block-level elements."""
    def render(tag, depth=0):
        if depth > 96:
            return
        for child in tag.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                yield " ".join(child.split())
                continue
            if child.name in _BLOCK:
                yield "\n"
            yield from render(child, depth + 1)
            # Some biography grids use two inline spans without punctuation.
            # Keep the first span as a label for both this parser and the
            # downstream source-evidence reader.
            if (child.name in {"span", "strong", "label", "b"} and len(child.contents) == 1
                    and isinstance(child.contents[0], NavigableString)):
                line = child.contents[0].strip().casefold()
                if line in _NAMES or _key(line) or line in EXTRA_LABELS:
                    if not line.endswith(":") and not (isinstance(child.next_sibling, NavigableString)
                                                      and child.next_sibling.lstrip().startswith(":")):
                        yield ":"
            if child.name in _BLOCK:
                yield "\n"
    return _trim(provider, " ".join(render(root)).splitlines())


def _document(html):
    try:
        soup = BeautifulSoup(html, "html.parser")
    except ParserRejectedMarkup:
        return None
    for tag in soup.find_all(["style", "template", "noscript", "nav", "aside", "footer", "form"]):
        tag.extract()
    for tag in soup.select("[hidden], [aria-hidden='true'], #comments, .comments, .recommendations"):
        tag.extract()
    return soup


def html_profile_lines(provider: str, html: str) -> list[str]:
    if provider not in _PROVIDERS or not isinstance(html, str):
        return []
    soup = _document(html)
    if not soup:
        return []
    for tag in soup.find_all("script"):
        tag.extract()
    return _html_lines(provider, soup.find("main") or soup.body or soup)


def _key(label):
    return _LABELS.get(re.sub(r"[\s:/_-]+", "", label.lower()))


def next_value(lines, index):
    """Skip blank cells followed by another heading, even for unimported fields."""
    if index + 1 >= len(lines):
        return ""
    value = lines[index + 1]
    label, colon, _ = value.partition(":")
    label = label.strip().casefold()
    if colon or label in _SECTIONS or label in _NAMES or _key(label) or label in EXTRA_LABELS:
        return ""
    if label in {"age", "gender", "ethnicity", "official website", "country", "sexual orientation",
                 "sexuality", "feature dancer", "date of death", "shoe size (us)", "astrological sign"}:
        return ""
    return value


def _labelled(lines):
    """Support 'Height: 165 cm' and heading/value rows rendered on adjacent lines."""
    for index, line in enumerate(lines):
        label, _, value = line.partition(":")
        label, value = label.strip().casefold(), value.strip()
        if label not in _NAMES and not _key(label):
            continue
        if not value:
            value = next_value(lines, index)
        if value:
            yield label, value


def _from_lines(provider, lines):
    rows = list(_labelled(lines))
    names = {_plain(value, 120) for key, value in rows if key in _NAMES}
    names.discard("")
    if provider == "babepedia":
        for i, line in enumerate(lines):
            if (line.lower().rstrip(":").endswith(" biography") and i + 1 < len(lines)
                    and lines[i + 1].lower() == "personal"):
                names.add(_display_name(line.rstrip(":")))
            if line.lower().startswith("about "):
                paragraphs = []
                for part in lines[i + 1:]:
                    if part.lower() in _SECTIONS or part.endswith(":"):
                        break
                    paragraphs.append(part)
                if paragraphs:
                    rows.append(("bio", " ".join(paragraphs)))
                break
    return names, rows


def parse_profile(provider: str, html: str, *, extra_lines: list | None = None) -> dict[str, str]:
    """Return only sourced suggestions. The caller must still review the profile match."""
    if provider not in _PROVIDERS or not isinstance(html, str):
        return {}
    soup = _document(html)
    if not soup:
        return {}
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if _GATE.search(title[:500]):
        return {}
    people = []
    for script in soup.find_all("script", type="application/ld+json", limit=20):
        raw = script.string or ""
        if len(raw) > 200000:
            continue
        try:
            people.extend(_people(json.loads(raw)))
        except (ValueError, RecursionError):
            continue
        if len(people) > 1:
            return {}
    person = people[0] if people else {}
    meta = {}
    for tag in soup.find_all("meta", content=True, limit=150):
        key = tag.get("property") or tag.get("name") or ""
        meta.setdefault(key.lower(), tag["content"])
    for tag in soup.find_all("script"):
        tag.extract()
    root = soup.find("main") or soup.body or soup
    headings = root.find_all("h1", limit=2)
    if len(headings) > 1:
        return {}
    heading_text = headings[0].get_text(" ", strip=True) if headings else ""
    if _GATE.search(heading_text[:500]):
        return {}
    lines = _html_lines(provider, root)
    names, labelled = _from_lines(provider, lines) if provider != "onlyfans" else (set(), [])
    schema_name = _display_name(person.get("name"))
    page_name = _display_name(heading_text)
    # Search-oriented titles can append occupations, tags and other prose.
    # Only use one as a fallback when the page has no direct name.
    if not names and not schema_name and not page_name:
        page_name = _display_name(meta.get("og:title") or meta.get("twitter:title", ""))
    names.update((schema_name, page_name))
    names.discard("")
    if len({name.casefold() for name in names}) != 1:
        return {}
    name = schema_name or page_name or names.pop()
    if re.match(r"^(?:OnlyFans|FreeOnes|Babepedia)\b", name, re.I):
        return {}

    rows = [(key, person.get(key)) for key in ("description", "height", "weight")]
    if provider != "onlyfans":
        rows.extend(labelled)
        bio = root.select_one("#biography, #bio, .biography, .profile-bio, [data-test='bio-description']")
        if bio and not bio.find(["table", "ul", "dl", "h1", "h2"]):
            rows.append(("bio", bio.get_text(" ", strip=True)))
        rows.extend(_structured_rows(root))
    rows.extend(("bio", meta.get(key)) for key in ("og:description", "twitter:description", "description"))
    if extra_lines is not None:
        extra_lines.extend(lines)
    return {"name": name, **_normalize(rows)}


def _normalize(rows):
    fields = {}
    for label, value in rows:
        key = _key(label)
        if key in ("height", "weight"):
            amount = _quantity(key, value)
            if amount:
                fields.setdefault("height_cm" if key == "height" else "weight_kg", amount)
        elif key:
            limit = _LIMITS.get(key, 80)
            val = _plain(value, 500 if key in ("measurements", "bra") else limit)
            if key in ("likes", "dislikes") and re.fullmatch(r"[\d,.\s]+[kmb]?", val, re.I):
                continue
            if key == "bio" and re.search(
                    r"(?:onlyfans is (?:a|the) social|revolutionizing creator|log in to|sign up to|"
                    r"enable javascript|verify your age|confirm your age|you must be 18)", val, re.I):
                continue
            if key == "measurements":
                val = re.split(r"\s*(?:[·|]|\(B[-–]W[-–]H\)|\bWHR\b)", val, 1, re.I)[0].strip()
            elif key == "bra":
                val = re.split(r"\s+(?:show conversions|\()", val, 1, re.I)[0].strip()
            if val and len(val.encode("utf-16-le")) <= 2 * limit:
                fields.setdefault(key, val)

    # Never combine incompatible units or fill in a missing dimension.
    parts = [re.fullmatch(r"(\d{1,3}(?:[.,]\d+)?)\s*(in|cm)", fields.pop(k, ""), re.I)
             for k in ("bust", "waist", "hips")]
    if all(parts) and len({p[2].lower() for p in parts}) == 1:
        fields.setdefault("measurements", "-".join(p[1] for p in parts) + " " + parts[0][2])
    appearance = [fields.get("appearance", "")]
    for feature, areas in (("tattoos", "tattoo_areas"), ("piercings", "piercing_areas")):
        if areas in fields:
            fields[feature] = fields.pop(areas)
    for key, display in _APPEARANCE.items():
        if key in fields:
            item = f"{display}: {fields.pop(key)}"
            if len(" · ".join(filter(None, [*appearance, item])).encode("utf-16-le")) <= 1000:
                appearance.append(item)
    combined = _plain(" · ".join(filter(None, appearance)), 500)
    if combined:
        fields["appearance"] = combined
    return fields


def parse_profile_text(provider: str, text: str, *, extra_lines: list | None = None) -> dict[str, str]:
    """Accept a pasted bio, labelled fields or a copied page. Never guess a name."""
    lines = profile_lines(provider, text)
    names, rows = _from_lines(provider, lines)
    if len(names) > 1:
        return {}
    if not rows and lines:
        plain_bio = not any(":" in line or line.lower() in _SECTIONS for line in lines)
        creator_bio = provider == "onlyfans" and len(lines) == 1 and not re.match(
            r"(?:email|phone|address|legal name|real name|account|status|private|age)\s*:", lines[0], re.I)
        if plain_bio or creator_bio:
            rows.append(("bio", " ".join(lines)))
    fields = _normalize(rows)
    if names:
        fields["name"] = names.pop()
    if extra_lines is not None:
        extra_lines.extend(lines)
    return fields
