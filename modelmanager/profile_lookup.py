"""Single-page, public profile previews for the model editor. No login or media."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote, unquote, urlsplit

from . import safe_http
from .connectors import RobotsPolicy
from .profile_fields import EXTRA_LABELS, next_value, parse_profile, parse_profile_text

HOSTS = {
    "freeones": "www.freeones.com",
    "onlyfans": "onlyfans.com",
    "babepedia": "www.babepedia.com",
}
PROFILE_FIELDS = ("bio", "height_cm", "weight_kg", "measurements", "appearance", "likes", "dislikes")
RESERVED = {"about", "account", "admin", "api", "auth", "contact", "explore", "faq",
            "feed", "help", "home", "login", "logout", "messages", "my", "notifications",
            "privacy", "register", "search", "settings", "signin", "signup", "support", "terms"}


def _fold(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if c.isalnum())


def _profile_path(provider, slug):
    """Build a path from a single safe segment. Never accept a query or nested URL."""
    if (not slug or len(slug) > 150 or not any(c.isalnum() for c in slug)
            or slug.casefold() in RESERVED or ".." in slug or slug.startswith(".")):
        raise ValueError("Check the public profile address or use a different handle.")
    if provider == "onlyfans":
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.]{0,63}", slug):
            raise ValueError("Enter the creator’s exact @handle or public OnlyFans profile URL.")
        return "/" + slug.lower()
    if provider == "freeones":
        if not re.fullmatch(r"[A-Za-z0-9_-]+", slug):
            raise ValueError("Enter the FreeOnes profile URL or the name from its address.")
        return "/" + slug.lower() + "/bio/"
    if not re.fullmatch(r"[\w.'’()\-]+", slug):
        raise ValueError("Enter the exact Babepedia profile URL.")
    return "/babe/" + quote(slug, safe="()'")


def _path_slug(provider, path):
    parts = path.removesuffix("/").split("/")
    if not parts or parts[0] != "":
        raise ValueError("Use a direct profile link.")
    if provider == "babepedia" and len(parts) == 3 and parts[1] == "babe":
        return unquote(parts[2], errors="strict")
    if provider == "freeones" and len(parts) == 3 and parts[2] == "bio":
        return parts[1]
    if provider != "babepedia" and len(parts) == 2:
        return parts[1]
    raise ValueError("Use a direct public profile link, without post or gallery paths.")


def profile_url(provider: str, name: str, target: str = "") -> str:
    """Resolve a name, exact slug, @handle or public URL to a fixed HTTPS origin."""
    if provider not in HOSTS:
        raise ValueError("Unknown profile site.")
    host = HOSTS[provider]
    target = target.strip()
    name = " ".join(name.split()).removeprefix("@")
    if target and any(ch in target for ch in "/\\:?#%"):
        if any(ord(ch) < 33 for ch in target) or "\\" in target or "?" in target or "#" in target:
            raise ValueError("Use a clean HTTPS profile link without extra parameters.")
        parts = urlsplit(target)
        domain = host.removeprefix("www.")
        if parts.scheme != "https" or parts.netloc.lower() not in (domain, "www." + domain):
            raise ValueError(f"Use an HTTPS profile link on {domain}.")
        slug = _path_slug(provider, parts.path)
    elif target:
        slug = target.removeprefix("@")
    elif provider == "onlyfans":
        slug = re.sub(r"\s+", "", name)
    elif provider == "freeones":
        ascii_name = unicodedata.normalize("NFKD", name.casefold()).encode("ascii", "ignore").decode()
        slug = re.sub("[^a-z0-9]+", "-", ascii_name.replace("'", "")).strip("-")
    else:
        words = re.split(r"[\s_]+", name)
        slug = "_".join(word[:1].upper() + word[1:] if word.islower() else word for word in words)
    return "https://" + host + _profile_path(provider, slug)


def _read_page(provider, url):
    host = HOSTS[provider]

    def read_rules(robots_url, **_):
        response = safe_http.fetch(robots_url, allowed_hosts={host}, max_redirects=0,
                                   max_bytes=256 * 1024, timeout=5)
        if response.status == 200 and ("html" in response.headers.get("content-type", "").lower()
                                       or response.body.lstrip().startswith(b"<")):
            raise safe_http.NetworkError("The site did not return a readable robots policy.")
        return response

    policy = RobotsPolicy(robots_fetch=read_rules)
    if not policy.allowed(url):
        raise safe_http.NetworkError("The site’s robots policy prevents this lookup.")
    policy.wait(url)

    def redirect(dest):
        # Limit redirects to canonical spelling or a trailing slash on this profile.
        try:
            canonical = profile_url(provider, "", dest)
            return (urlsplit(dest).netloc == host and unquote(canonical).casefold() == unquote(url).casefold()
                    and policy.allowed(dest))
        except ValueError:
            return False

    response = safe_http.fetch(url, allowed_hosts={host}, max_redirects=1, check_redirect=redirect,
                               max_bytes=2 * 1024 * 1024, timeout=7,
                               headers={"Accept": "text/html,application/xhtml+xml"})
    if response.status in (404, 410):
        raise safe_http.NetworkError("No public profile at that address. Check the name or supply a profile link.")
    if response.status in (401, 403, 451):
        raise safe_http.NetworkError("The site restricted access. Only public profile information is available.")
    if response.status == 429:
        raise safe_http.NetworkError("The site is limiting requests. Try again later.")
    if response.status != 200:
        raise safe_http.NetworkError(f"The site returned HTTP {response.status}. Try again later.")
    kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind not in ("text/html", "application/xhtml+xml"):
        raise safe_http.NetworkError("The profile address did not return an HTML page.")
    return profile_url(provider, "", response.url), response.text


def preview(provider: str, name: str, target: str = "", profile_text: str | None = None) -> dict:
    """Keep the candidate URL available for corrections even on blocked or missing pages."""
    if not name.strip() or not any(c.isalnum() for c in name):
        raise ValueError("Enter a model name first.")
    if profile_text is not None and not target:
        raise ValueError("Enter the source profile link or handle for the pasted text.")
    url = profile_url(provider, name, target)
    method = "pasted" if profile_text is not None else "public"
    result = dict(provider=provider, url=url, method=method, fields={}, name_matches=False, message="")
    lines = []
    try:
        if profile_text is None:
            result["url"], html = _read_page(provider, url)
            values = parse_profile(provider, html, extra_lines=lines)
        else:
            values = parse_profile_text(provider, profile_text, extra_lines=lines)
    except safe_http.NetworkError as exc:
        result["message"] = str(exc)
        return result
    except (ValueError, RecursionError, OverflowError, AssertionError):
        result["message"] = "The profile could not be read. Check the address or paste authorized profile text."
        return result
    result["fields"] = {field: values[field] for field in ("name", *PROFILE_FIELDS) if values.get(field)}
    result["name_matches"] = bool(_fold(name) and _fold(values.get("name", "")) == _fold(name))
    if values.get("name"):
        result["fields"].update(_details(provider, lines))
    if not any(key in result["fields"] for key in EVIDENCE_FIELDS):
        result["message"] = ("No usable details found. Check the text and try again." if profile_text is not None
                             else "No public details found. Check the profile link or paste authorized profile text.")
    return result


EVIDENCE_FIELDS = set(PROFILE_FIELDS) | set(EXTRA_LABELS.values())


def _details(provider, lines):
    if provider == "onlyfans":
        return {}
    details = {}
    for index, row in enumerate(lines[:1000]):
        key, _, val = row.partition(":")
        field = EXTRA_LABELS.get(key.strip().casefold())
        if not field:
            continue
        if not val.strip():
            val = next_value(lines, index)
        val = " ".join(val.split()).strip(": ")
        val = re.sub(r"\s+More info on (?:her |their )?aliases.*$", "", val, flags=re.I)
        if field == "birthplace":
            val = re.sub(r"\s+\(#\d+\)$", "", val)
        if field == "nationality":
            val = val.removeprefix("(").removesuffix(")").strip()
        if (not val or len(val) > 450 or val.casefold() in
                {"n/a", "na", "-", "none", "unknown", "not available", "show more", *EXTRA_LABELS}
                or any(ord(ch) < 32 or 0xd800 <= ord(ch) <= 0xdfff for ch in val)
                or re.search(r"https?://|password|access_token|api_key|[<>]", val, re.I)):
            continue
        if field in ("birth_date", "career_start", "career_end", "years_active") and not re.search(r"\b(?:19|20)\d{2}\b", val):
            continue
        details.setdefault(field, val)
    return details
