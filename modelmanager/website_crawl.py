"""Stream an opt-in same-origin crawl to the existing private media catalog."""
from __future__ import annotations

from collections import OrderedDict
import re
import sqlite3
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from . import connectors, public_import
from .crawl_queue import CrawlQueue
from .safe_http import NetworkError


class _Stop(Exception):
    """A host restriction stops this crawl, including during an item download."""


def _check_rate(response):
    if response.status == 429:
        raise _Stop("The source returned HTTP 429. Wait before retrying this crawl.")
    return response


def _read_rules(url, **options):
    return _check_rate(public_import._read_rules(url, **options))


class _Crawl:
    def __init__(self, ctx, queue, seed):
        self.ctx, self.queue, self.seed = ctx, queue, seed
        self.origin = connectors.RobotsPolicy.origin(seed)
        self.rules = connectors.RobotsPolicy(robots_fetch=_read_rules)
        self.media_rules = OrderedDict()
        self.names_remaining = 30
        self.evidence_remaining = 30
        self.already_saved = False
        self.summary = dict(platform="web", pages_visited=0, pages_pending=1, errors=0,
                            created=0, skipped=0, failed=0, media_ids=[],
                            media_ids_truncated=False, warnings=[])

    def _guard(self, url, *, media=False):
        public_import._checked(url, durable=not media)
        origin = self.rules.origin(url)
        policy = self.rules
        if origin != self.origin:
            if not media:
                raise NetworkError("A page redirected outside the starting website.")
            # Only file downloads may use a separate media host. Bound the
            # number of robots files kept in RAM, independent of site size.
            if origin not in self.media_rules:
                if len(self.media_rules) >= 8:
                    self.media_rules.popitem(last=False)
                self.media_rules[origin] = connectors.RobotsPolicy(robots_fetch=_read_rules)
            self.media_rules.move_to_end(origin)
            policy = self.media_rules[origin]
        if not policy.allowed(url):
            raise NetworkError("The website's robots policy does not allow this request.")
        policy.wait(url)
        self.ctx.check()
        return True

    def _fetch(self, url, *, media=False):
        def allow(target):
            if url.startswith("https:") and not target.startswith("https:"):
                return False
            return self._guard(target, media=media)

        allow(url)
        response = connectors.fetch(url, max_bytes=(20 if media else 3) * 1024**2,
                                    timeout=30 if media else 15, max_redirects=3,
                                    check_redirect=allow)
        _check_rate(response)
        if response.status != 200:
            raise NetworkError(f"The source returned HTTP {response.status}.")
        return response

    def download(self, url):
        response = self._fetch(url, media=True)
        mime = public_import._mime(response)
        if not mime.startswith(("image/", "video/")) or mime == "image/svg+xml":
            raise NetworkError("The source did not return a supported image or video.")
        return response.body, mime

    def _page(self, url):
        response = self._fetch(url)
        current = response.url
        if self.rules.origin(current) != self.origin:
            raise NetworkError("The returned address is outside the starting website.")
        if current != url and not self.queue.mark(current, "visited"):
            return None
        mime = public_import._mime(response)
        if mime.startswith(("image/", "video/")):
            title = unquote(urlsplit(current).path.rsplit("/", 1)[-1])
            page = connectors._empty("web", title)
            connectors._add_media(page, current, mime.split("/")[0], title, url)
            return page
        if mime not in ("text/html", "application/xhtml+xml"):
            raise NetworkError("The source is not an HTML page or supported media file.")
        soup = BeautifulSoup(response.text, "html.parser")
        title = soup.title.get_text(" ", strip=True)[:250] if soup.title else ""
        if public_import._GATE_TITLE.search(title) or soup.find("input", type=re.compile("^password$", re.I)):
            raise NetworkError("The page requires sign-in or an access check.")
        if not public_import.ignore_robots() and soup.find(
                "meta", attrs={"name": re.compile(r"^robots$", re.I),
                               "content": re.compile(r"\bnoimageindex\b", re.I)}):
            raise NetworkError("The page's robots rules restrict image indexing.")
        return connectors._extract_page(soup, current, unlimited=True)

    def visit(self, url, depth):
        from .jobs import import_result
        self.queue.check_space()
        self.ctx.check(partial=self.summary)
        try:
            page = self._page(url)
        except (NetworkError, _Stop) as error:
            self.summary["errors"] += 1
            if len(self.summary["warnings"]) < 10:
                self.summary["warnings"].append(str(error)[:180])
            if url == self.seed or isinstance(error, _Stop):
                raise
            return
        if page is None:
            return
        for index, link in enumerate(page["links"]):
            if index and index % 512 == 0:
                self.ctx.check()
            if self.rules.origin(link) == self.origin:
                self.queue.add(link, depth + 1)
        self.summary["pages_pending"] = self.queue.pending
        # Save each page immediately. Empty navigation pages only add links to
        # the queue, without filling the catalog with unrelated bookmarks.
        if page["media"] or (self.evidence_remaining and self.ctx.payload.get("model_id") and page["evidence_hints"]):
            import_result(self.ctx, page, crawl=self)

    def run(self):
        self.queue.add(self.seed)
        self.ctx.check(progress=0, partial=self.summary)
        while self.queue.pending:
            url, depth = self.queue.pop()
            if not self.queue.mark(url, "visited"):
                # Already handled as the final address of a redirect.
                self.summary["pages_pending"] = self.queue.pending
                continue
            try:
                self.visit(url, depth)
            finally:
                self.summary["pages_visited"] += 1
                self.summary["pages_pending"] = self.queue.pending
                self.ctx.check(partial=self.summary)
        if self.summary["failed"] and not (self.summary["created"] or self.already_saved):
            raise ValueError("No media could be saved. Review the crawl warnings.")
        return self.summary


def run(ctx):
    payload = ctx.payload
    if payload.get("rights_confirmed") is not True or payload.get("mode") != "crawl":
        raise ValueError("Confirm authorization to crawl this website.")
    seed = public_import.validate_source("web", payload["url"])
    if connectors.platform_for_url(seed) != "web":
        raise ValueError("Choose a regular website URL for an unlimited crawl.")
    try:
        with CrawlQueue(ctx.app.config["DATA_DIR"]) as queue:
            return _Crawl(ctx, queue, seed).run()
    except _Stop as exc:
        raise NetworkError(str(exc)) from None
    except sqlite3.Error:
        raise ValueError("The temporary crawl queue could not be used. Check private storage and retry.") from None
