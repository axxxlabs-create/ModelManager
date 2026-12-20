"""Offline URL recognition for the share receiver. Hints are unverified.

Routes select a local workflow, never a destination URL. The worker must still
use the normal public fetcher (including DNS checks, robots and redirect checks).
"""
from __future__ import annotations

import ipaddress
import re
import unicodedata
from urllib.parse import parse_qsl, unquote, urlsplit

from .public_import import _checked
from .profile_lookup import RESERVED


# Detect a host at a token boundary; never pick a host out of an email, path,
# credentials, or the query string of a different URL.
_BARE = re.compile(r"^(?:[\w-]+\.)+[\w-]+(?::[0-9]+)?(?:[/?#]|$)")
_HTTP = re.compile(r"https?://", re.I)
_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\\\u202a-\u202e\u2066-\u2069]")
_ONE = "Share one public HTTP or HTTPS URL at a time."
_SECRETS = {
    "accesskey", "accesstoken", "apikey", "auth", "authkey", "authorization", "bearer",
    "clientsecret", "code", "cookie", "credentials", "csrftoken", "jwt", "oauth", "pass",
    "password", "passwd", "phpsessid", "pwd", "secret", "session", "sessionid", "sid",
    "sig", "signature", "token",
}


def _candidate(text: str) -> str:
    if not isinstance(text, str) or not 1 <= len(text) <= 16384:
        raise ValueError(_ONE)
    words = text.split()
    candidates = []
    dotted_words = []
    for word in words:
        part = word.lstrip("(<[{'“‘\"")
        absolute = _HTTP.match(part)
        if not absolute and not _BARE.match(part):
            if _HTTP.search(part) or "://" in part:
                raise ValueError(_ONE)
            continue
        # Social post captions can repeat the handle or site name. Check
        # other domain-like words for ambiguity once we have the URL.
        if not absolute and len(words) > 1 and "/" not in part and not part.lower().startswith("www."):
            dotted_words.append(part.casefold())
            continue
        if _HTTP.search(part, absolute.end() if absolute else 0):
            raise ValueError(_ONE)
        if any(_BARE.match(tail) and "/" in tail for tail in re.split(r"[,;|]", part)[1:]):
            raise ValueError(_ONE)
        if len(words) > 1:
            part = part.rstrip(".,;!，。！")
        # Keep balanced parentheses in names such as Jane_(actor).
        for opening, closing in (("(", ")"), ("[", "]"), ("{", "}"), ("<", ">"),
                                 ("“", "”"), ("‘", "’"), ('"', '"'), ("'", "'")):
            if part.endswith(closing) and (word.startswith(opening) or (
                    opening != closing and part.count(closing) > part.count(opening))):
                part = part[:-1]
        candidates.append(part if absolute else "https://" + part)
    if len(candidates) != 1:
        raise ValueError(_ONE)
    if dotted_words:
        parsed = urlsplit(candidates[0])
        context = {unquote(p).lstrip("@").casefold() for p in parsed.path.split("/")}
        context.add((parsed.hostname or "").removeprefix("www."))
        if not context.issuperset(dotted_words):
            raise ValueError(_ONE)
    return candidates[0]


def _host_check(host: str) -> None:
    if host.endswith((".localdomain", ".arpa", ".onion", ".i2p", ".intranet", ".corp")):
        raise ValueError("Use a public hostname.")
    # Legacy IP forms like 127.1 and 0x7f.0.0.1 can resolve as IPv4 on
    # some systems. Standard public IPv4/IPv6 have already passed _checked.
    if re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", host.rsplit(".", 1)[-1]):
        try:
            ipaddress.ip_address(host)
        except ValueError:
            raise ValueError("Use a public hostname.") from None


def clean_share(text: str) -> str:
    """Extract one public source URL from a share or paste, without network I/O."""
    candidate = _candidate(text)
    url = _checked(candidate, durable=True)
    parts = urlsplit(url)
    _host_check(parts.hostname)
    # Additional checks for encoded query separators, alternate spellings,
    # or credentials hidden in a path. _checked already drops fragments.
    if re.search(r"%(?![0-9a-f]{2})", url, re.I):
        raise ValueError("Invalid URL encoding.")
    try:
        decoded = unquote(candidate, errors="strict")
    except UnicodeDecodeError:
        raise ValueError("Invalid URL encoding.") from None
    if _UNSAFE.search(decoded) or any(p in {".", ".."} for p in unquote(parts.path).split("/")):
        raise ValueError("Use a direct public link without control characters or dot segments.")
    for pair in re.split(r"[?&;#]", decoded)[1:]:
        key = re.sub("[^a-z0-9]", "", unquote(pair.partition("=")[0]).casefold())
        if key in _SECRETS or key.endswith(("token", "password", "signature", "secret")):
            raise ValueError("Remove credentials or temporary signatures from the public link.")
    return url


def _domain(value: str) -> str:
    value = value.strip().lower()
    if value == "*":
        return value
    wildcard = value.startswith("*.")
    host = value.removeprefix("*.").removesuffix(".")
    if len(host) > 253 or not re.fullmatch(r"[\w.\-]+", host) or host.endswith("."):
        raise ValueError("Use a hostname, *.example.org for subdomains, or * for all hosts.")
    host = urlsplit(_checked("https://" + host + "/", durable=True)).hostname
    _host_check(host)
    return ("*." if wildcard else "") + host


def validate_rules(rules: list[dict]) -> list[dict]:
    """Normalize ordered, exact-segment routes. No regex or URL rewrites."""
    if not isinstance(rules, list) or len(rules) > 50:
        raise ValueError("Supply a list of up to 50 routing rules.")
    result = []
    for index, rule in enumerate(rules, 1):
        if (not isinstance(rule, dict) or set(rule) != {"domain", "path", "action"}
                or not all(isinstance(v, str) for v in rule.values())):
            raise ValueError(f"Rule {index} needs a domain, path and action.")
        action = rule["action"].strip().lower()
        if action not in {"profile", "inbox", "media", "bookmark"}:
            raise ValueError(f"Choose profile, inbox, media or bookmark for rule {index}.")
        path = rule["path"].strip()
        if (not path.startswith("/") or "//" in path or len(path) > 256
                or path.count("{name}") > 1):
            raise ValueError(f"Rule {index} needs a /path of up to 256 characters with at most one {{name}}.")
        path = path.rstrip("/") or "/"
        pieces = path.strip("/").split("/") if path != "/" else []
        for i, piece in enumerate(pieces):
            if piece in {"*", "{name}"} or (piece == "**" and i == len(pieces) - 1):
                continue
            if piece in {".", ".."} or not re.fullmatch(r"[\w.@~+ '’()-]+", piece):
                raise ValueError(f"Rule {index} accepts literals, {{name}}, * and a final ** as whole segments.")
        result.append({"domain": _domain(rule["domain"]), "path": path, "action": action})
    return result


def _match(rule: dict, host: str, parts: list[str]) -> str | None:
    domain = rule["domain"]
    if domain not in {"*", host} and not (domain.startswith("*.") and host.endswith(domain[1:])):
        return None
    pattern = [p for p in rule["path"].split("/") if p]
    rest = pattern[-1:] == ["**"]
    if rest:
        pattern.pop()
    if len(parts) < len(pattern) or (not rest and len(parts) != len(pattern)):
        return None
    hint = ""
    for expected, segment in zip(pattern, parts):
        if expected == "{name}":
            hint = _hint(segment)
        elif expected != "*" and expected.casefold() != segment.casefold():
            return None
    return hint


# Keep the original URL for provenance. Fold only markers for comparisons.
_MARKERS = set("""
    u user users username usernames member members account accounts profile profiles profil profils
    viewprofile userprofile modelprofile author authors entertainer entertainers channel channels
    model models modelle modelo modelos modeles modèle modèles modella modelka modelki
    actress actresses actor actors actoras actriz actrices ator atores atriz atrizes attrice attrici
    star stars pornstar pornstars performer performers talent talents artist artists creator creators
    pornactress pornactresses pornactor pornactors
    babe babes person persons people celebrity celebrities celeb celebs girl girls cast bio bios
    biography biographies biografia biografía biographie ficha perfil perfis usuario usuarios
    utente utenti benutzer mitglied пользователь пользователи модель модели звезда актриса
    профиль ユーザー モデル 女優 プロフィール 用户 模特 女演员 모델 프로필 배우
""".split())
_ENDINGS = {"bio", "biography", "biographie", "biografia", "biografía", "profile", "profil",
            "perfil", "about", "aboutme", "details", "info", "overview", "stats", "biodata"}
_RESERVED = RESERVED | _MARKERS | _ENDINGS | set("""
    index list browse popular new trending top all discover directory edit latest featured best
    page pages store shop gallery galleries photos photo videos video clips tags tag news channels
    posts post stories story reels reel p pin pins boards watch share groups events friends live
    i s j c joinchat invitations addstickers downloads following followers shorts dashboard
    images imagesearch categories category filter results upload mobile web
""".split())
_SOCIAL = {
    "onlyfans.com", "instagram.com", "instagr.am", "t.me", "telegram.me", "facebook.com", "fb.com",
    "tumblr.com", "pinterest.com", "freeones.com", "tinder.com", "bigo.tv", "bigolive.tv",
    "twitter.com", "x.com", "tiktok.com", "threads.net", "threads.com", "linktr.ee", "fansly.com",
}
_PAGE_EXT = re.compile(r"\.(?:s?html?|xhtml|php\d*|aspx?|jsp|cfm)$", re.I)
_ASSET = re.compile(r"\.(?:mp4|webm|mov|m4v|m3u8|jpe?g|png|avif|gif|webp|svg|bmp|pdf|json|xml|zip)$", re.I)


def _marker(segment: str) -> str:
    return re.sub(r"[\s._-]+", "", _PAGE_EXT.sub("", segment).casefold())


def _hint(segment: str) -> str:
    value = _PAGE_EXT.sub("", segment).strip().lstrip("@~")
    value = re.sub(r"^\d+[-_]+(?=[^\d])", "", value)
    value = re.sub(r"[\s_+-]+", " ", unicodedata.normalize("NFC", value)).strip()
    if (not 1 <= len(value) <= 120 or not any(c.isalpha() for c in value)
            or _UNSAFE.search(value) or re.search(r'[/\\?#:@<>="&%]', value)):
        return ""
    return value


def _possible(segment: str) -> bool:
    return (_marker(segment) not in _RESERVED and not _ASSET.search(segment)
            and (bool(_hint(segment)) or _PAGE_EXT.sub("", segment).isdigit()))


def _builtin(host: str, parts: list[str], query: str) -> tuple[str, str] | None:
    markers = [_marker(p) for p in parts]
    if parts and _ASSET.search(parts[-1]):
        return None
    # /en/models/name/bio, /name/bio/ and /name/profile.html
    end = len(parts)
    while end > 1 and markers[end - 1] in _ENDINGS:
        end -= 1
    if end:
        raw = parts[end - 1]
        if end > 1 and _PAGE_EXT.sub("", raw).isdigit() and _possible(parts[end - 2]):
            if end >= 3 and markers[end - 3] in _MARKERS:
                return _hint(parts[end - 2]), "Profile path · name and ID"
        if _possible(raw):
            if raw.startswith(("@", "~")):
                return _hint(raw), "Profile handle"
            prior = end - 2
            if prior > 0 and parts[prior].isdigit():
                prior -= 1
            if prior >= 0 and markers[prior] in _MARKERS:
                return _hint(raw), f"Profile path · /{markers[prior]}/{{name}}"
            if end < len(parts) and not re.fullmatch(r"[a-z]{2}(?:-[a-z]{2})?", raw, re.I):
                return _hint(raw), "Profile path · name before bio"
            if end == 1 and host.removeprefix("www.").removeprefix("m.") in _SOCIAL:
                return _hint(raw), "Social profile"
            # /model-Jane_Doe.html or /Jane_Doe-biography
            core = _PAGE_EXT.sub("", raw)
            prefix = re.fullmatch(r"([^_:-]+)[_:-]+(.+)", core)
            suffix = re.fullmatch(r"(.+)[_:-]+([^_:-]+)", core)
            if prefix and _marker(prefix[1]) in _MARKERS and _possible(prefix[2]):
                return _hint(prefix[2]), "Profile slug · prefix"
            if suffix and _marker(suffix[2]) in _ENDINGS and _possible(suffix[1]):
                return _hint(suffix[1]), "Profile slug · suffix"
    if not parts and host.endswith(".tumblr.com"):
        blog = host.removesuffix(".tumblr.com")
        if "." not in blog and blog not in {"www", "assets", "static", "media"} and _possible(blog):
            return _hint(blog), "Tumblr blog"
    context = bool(markers and markers[-1] in _MARKERS | _ENDINGS)
    numeric = None
    for name, value in parse_qsl(query, max_num_fields=100):
        key = _marker(name)
        if not (key in _MARKERS | {"handle", "screenname", "displayname"}
                or any(key.removesuffix(suffix) in _MARKERS for suffix in ("name", "id", "slug"))
                or (context and key in {"name", "slug", "id", "uid", "alias", "nickname"})):
            continue
        if _possible(value):
            hint = _hint(value)
            if hint:
                return hint, "Profile query · " + key[:32]
            numeric = "", "Profile query · ID"
    return numeric


def route_url(url: str, rules: list[dict] | None = None) -> dict:
    """The first local override wins. Unrecognized URLs wait in the inbox."""
    parsed = urlsplit(clean_share(url))
    parts = [unquote(piece) for piece in parsed.path.split("/") if piece]
    for index, rule in enumerate(validate_rules([] if rules is None else rules), 1):
        hint = _match(rule, parsed.hostname, parts)
        if hint is not None:
            return {"action": rule["action"], "hint": hint,
                    "rule": f"Rule {index} · {rule['domain']}{rule['path']}"}
    builtin = _builtin(parsed.hostname, parts, parsed.query)
    if builtin:
        return {"action": "profile", "hint": builtin[0], "rule": builtin[1]}
    return {"action": "inbox", "hint": "", "rule": "Unrecognized address"}
