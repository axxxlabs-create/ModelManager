"""Private, temporary disk queue shared by the two recursive crawlers."""
from __future__ import annotations

import errno
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile


class CrawlQueue:
    """A FIFO plus a unique URL index, with no growing Python set or list."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.db = None
        self.seen = self.pending = self._cursor = self._writes = 0

    def check_space(self):
        if shutil.disk_usage(self.directory).free < 64 * 1024**2:
            raise OSError(errno.ENOSPC, "Crawl stopped because storage is low. Free space before retrying.")

    def __enter__(self):
        self.check_space()
        fd, name = tempfile.mkstemp(dir=self.directory, prefix=".mm-crawl-")
        os.close(fd)
        try:
            self.db = sqlite3.connect(name)
            # This disposable database is private to one job. An exclusive
            # transaction needs no recovery journal or per-URL sync to disk.
            self.db.executescript("""
                PRAGMA journal_mode=OFF;
                PRAGMA cache_size=-2048;
                PRAGMA locking_mode=EXCLUSIVE;
                CREATE TABLE pages (id INTEGER PRIMARY KEY, url TEXT UNIQUE, depth INTEGER);
                CREATE TABLE marks (scope TEXT, digest BLOB, PRIMARY KEY(scope, digest)) WITHOUT ROWID;
                BEGIN EXCLUSIVE;
            """)
            # Termux and Linux keep the open file until the last descriptor
            # closes, including if Android terminates the worker abruptly.
            os.unlink(name)
            return self
        except BaseException:
            if self.db is not None:
                self.db.close()
            Path(name).unlink(missing_ok=True)
            raise

    def __exit__(self, *_):
        self.db.close()

    def _insert(self, sql, args):
        changed = self.db.execute(sql, args).rowcount == 1
        if changed:
            self._writes += 1
            if self._writes % 256 == 0:
                self.check_space()
        return changed

    def add(self, url, depth=0):
        if not self._insert("INSERT OR IGNORE INTO pages(url, depth) VALUES (?, ?)", (url, depth)):
            return False
        self.seen += 1
        self.pending += 1
        return True

    def mark(self, url, group="media"):
        """Return True only for the first occurrence within this group."""
        digest = hashlib.sha256(url.encode("utf-8")).digest()
        return self._insert("INSERT OR IGNORE INTO marks VALUES (?, ?)", (group, digest))

    def pop(self):
        if not self.pending:
            return None
        row = self.db.execute("SELECT id, url, depth FROM pages WHERE id > ? ORDER BY id LIMIT 1",
                              (self._cursor,)).fetchone()
        self._cursor = row[0]
        self.pending -= 1
        return row[1], row[2]
