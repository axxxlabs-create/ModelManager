from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

from flask import current_app, g
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.orm import sessionmaker

from .models import Base, Migration, Setting, User, Media, Album, AlbumItem, now


def database():
    if "mm_db" not in g:
        g.mm_db = current_app.extensions["mm_session"]()
    return g.mm_db


def setting(db, key, default=""):
    row = db.get(Setting, key)
    return row.value if row else default


def set_setting(db, key, value):
    row = db.get(Setting, key)
    if row:
        row.value = str(value)
    else:
        db.add(Setting(key=key, value=str(value)))


def backup_sqlite(path: Path, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = directory / ("imagespider-" + time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3) + ".sqlite3")
    source = sqlite3.connect(str(path))
    destination = sqlite3.connect(str(target))
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    os.chmod(target, 0o600)
    return target


@contextlib.contextmanager
def migration_lock(directory):
    # Linux, Termux and Ubuntu all provide flock. Windows gets a sequential fallback.
    path = Path(directory) / "mm_migration.lock"
    with path.open("a") as handle:
        try:
            import fcntl
        except ImportError:
            yield
            return
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def init_database(app):
    data = Path(app.config["DATA_DIR"])
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    url = app.config["DATABASE_URL"]
    opts = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        opts["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, **opts)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def sqlite_pragmas(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=30000")
            connection.execute("PRAGMA journal_mode=WAL")
    app.extensions["mm_engine"] = engine
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    app.extensions["mm_session"] = factory
    with migration_lock(data):
        tables = set(inspect(engine).get_table_names())
        with engine.connect() as conn:
            versions = (set(conn.scalars(select(Migration.version)))
                        if Migration.__tablename__ in tables else set())
        tiktok = {"mm_tiktok_accounts", "mm_tiktok_videos"}
        shared = {"mm_shared_pages"}
        schema = {1: set(Base.metadata.tables) - tiktok - shared, 2: tiktok, 3: shared}
        path = Path(engine.url.database) if engine.dialect.name == "sqlite" else None
        needs_migration = not (set(schema) <= versions and set(Base.metadata.tables) <= tables)
        if needs_migration and tables and path and path.is_file() and path.stat().st_size:
            backup_sqlite(path, data / "backups")
        if needs_migration:
            with engine.begin() as conn:
                # sqlite3 legacy transaction control would otherwise autocommit DDL.
                if path is not None:
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
                Base.metadata.create_all(conn)
                for version, names in schema.items():
                    if version not in versions:
                        digest = hashlib.sha256("\n".join(sorted(names)).encode()).hexdigest()
                        conn.execute(Migration.__table__.insert().values(version=version, checksum=digest))
        with factory.begin() as db:
            defaults = {
                "site_name": "Model Manager", "theme": "violet",
                "ignore_robots": "false",
                "registration_open": "true" if app.config.get("REGISTRATION_OPEN") else "false",
                "setup_complete": "false",
                "worker_heartbeat": "0",
                "tiktok_generation": "0",
            }
            for key, value in defaults.items():
                if not db.get(Setting, key):
                    db.add(Setting(key=key, value=value))
        if app.config.get("IMPORT_LEGACY_ACCOUNTS", True) and engine.dialect.name == "sqlite":
            with factory() as db:
                import_legacy_accounts(db, path)
                db.commit()
        with factory.begin() as db:
            has_users = db.scalar(select(User.id).limit(1)) is not None
            if has_users:
                set_setting(db, "setup_complete", "true")
            elif not db.get(Setting, "setup_token_hash"):
                token = secrets.token_urlsafe(32)
                token_path = data / "setup-token.txt"
                if token_path.exists():
                    if token_path.is_symlink() or not token_path.is_file() or token_path.stat().st_size > 200:
                        raise RuntimeError("Invalid setup token file; restore or remove it before initialization")
                    token = token_path.read_text().strip()
                    if len(token) < 32:
                        raise RuntimeError("Invalid setup token file")
                else:
                    fd = os.open(token_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
                    with os.fdopen(fd, "w") as handle:
                        handle.write(token + "\n")
                set_setting(db, "setup_token_hash", hashlib.sha256(token.encode()).hexdigest())

    @app.teardown_appcontext
    def close_database(_exc=None):
        db = g.pop("mm_db", None)
        if db is not None:
            db.close()


def import_legacy_accounts(db, path):
    if not path or not path.is_file():
        return 0
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    try:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "cms_users" not in names:
            return 0
        count = 0
        for row in con.execute("SELECT * FROM cms_users ORDER BY id"):
            if db.scalar(select(User.id).where(User.legacy_id == row["id"])):
                continue
            username = row["username"].lower()
            if db.scalar(select(User.id).where(User.username == username)):
                continue
            email = (row["email"] or "").lower() or None
            if email and db.scalar(select(User.id).where(User.email == email)):
                email = None
            user = User(username=username, email=email, display_name=row["username"],
                        password_hash=row["password_hash"], legacy_id=row["id"],
                        role="administrator" if row["role"] == "administrator" else "user",
                        status=row["status"], session_version=row["session_version"],
                        created_at=row["created_at"], updated_at=row["updated_at"])
            db.add(user)
            db.flush()
            count += 1
        return count
    finally:
        con.close()


def import_legacy_media(app, owner_id=None):
    """Reference legacy rows privately; never move/delete files or change old tables."""
    engine = app.extensions["mm_engine"]
    source_path = Path(app.config["DATA_DIR"]) / "imagespider.sqlite3"
    if not source_path.is_file():
        return {"imported": 0, "skipped": 0}
    con = sqlite3.connect(str(source_path))
    con.row_factory = sqlite3.Row
    added = skipped = 0
    try:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with app.extensions["mm_session"].begin() as db:
            owner = db.get(User, owner_id) if owner_id else db.scalar(select(User).where(User.role == "administrator", User.status == "active").order_by(User.id))
            if not owner:
                raise ValueError("Create an administrator before importing the legacy library")
            mapping = {}
            for table, kind in [("images", "image"), ("videos", "video")]:
                if table not in names:
                    continue
                for row in con.execute(f"SELECT * FROM {table} ORDER BY id"):
                    key = f"{table}:{row['id']}"
                    prior = db.scalar(select(Media).where(Media.legacy_key == key))
                    if prior:
                        mapping[(kind, row["id"])] = prior.id
                        skipped += 1
                        continue
                    path = row["local_path"] if row["local_path"] else None
                    obj = Media(owner_id=owner.id, title=(row["title"] or row["filename"] or f"Imported {kind}")[:300],
                                kind=kind, path=path, source_url=row["source_page"] or row["url"] or "",
                                source_platform="legacy", legacy_key=key, visibility="private",
                                created_at=row["added_at"] or now())
                    if path:
                        p = Path(path).expanduser()
                        if p.is_file() and not p.is_symlink():
                            obj.size_bytes = p.stat().st_size
                    db.add(obj)
                    db.flush()
                    mapping[(kind, row["id"])] = obj.id
                    added += 1
            # Galleries remain unchanged in the original CMS. The new secure media
            # index can be organized explicitly after reviewing ownership.
        return {"imported": added, "skipped": skipped}
    finally:
        con.close()
