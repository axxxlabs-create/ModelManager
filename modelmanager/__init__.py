from __future__ import annotations

from datetime import timedelta
import logging
import os
from pathlib import Path
import secrets

from flask import Flask, jsonify, redirect, request, send_from_directory
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

VERSION = "1.15.0"
BASE = Path(__file__).resolve().parent.parent


def load_environment():
    try:
        from dotenv import load_dotenv
        load_dotenv(BASE / ".env", override=False)
    except ImportError:
        pass


def persistent_secret(data):
    supplied = os.environ.get("MM_SECRET_KEY")
    if supplied:
        if len(supplied) < 32:
            raise RuntimeError("MM_SECRET_KEY must contain at least 32 random characters")
        return supplied
    path = Path(data) / "mm_session_secret"
    if path.is_symlink():
        raise RuntimeError("Session key cannot be a symlink")
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(descriptor, "w") as handle:
            handle.write(secrets.token_hex(48))
    except FileExistsError:
        pass
    if not path.is_file() or path.stat().st_size != 96:
        raise RuntimeError("Invalid session key file; restore the original key")
    os.chmod(path, 0o600)
    return path.read_text().strip()


def create_app(config=None):
    load_environment()
    overrides = dict(config or {})
    data = Path(overrides.get("DATA_DIR") or os.environ.get("MM_DATA_DIR") or os.environ.get("IMAGESPIDER_DATA_DIR") or Path.home()/".imagespider").expanduser().resolve()
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    db_url = overrides.get("DATABASE_URL") or os.environ.get("MM_DATABASE_URL") or "sqlite:///" + str(data / "imagespider.sqlite3")
    legacy_requested = overrides.get("INCLUDE_LEGACY", os.environ.get("MM_ENABLE_LEGACY", "1") == "1")
    legacy = bool(legacy_requested and db_url.startswith("sqlite") and not overrides.get("TESTING"))
    if legacy:
        os.environ["IMAGESPIDER_DATA_DIR"] = str(data)
        from app.main import app
    else:
        app = Flask(__name__, static_folder=None)
    app.config.update(
        VERSION=VERSION, DATA_DIR=str(data), DATABASE_URL=db_url, INCLUDE_LEGACY=legacy_requested,
        LEGACY_AVAILABLE=legacy, MAX_CONTENT_LENGTH=66*1024*1024, MAX_FORM_MEMORY_SIZE=256*1024,
        MAX_FORM_PARTS=100, SESSION_COOKIE_NAME="mm_session", SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=os.environ.get("MM_COOKIE_SECURE", "0") == "1", SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8), REGISTRATION_OPEN=os.environ.get("MM_REGISTRATION_OPEN", "0") == "1",
        LEGACY_MEDIA_ROOTS=[str(data), str(Path.home()), "/storage/emulated/0"],
    )
    app.config.update(overrides)
    roots = os.environ.get("MM_LEGACY_MEDIA_ROOTS")
    if roots:
        app.config["LEGACY_MEDIA_ROOTS"] = [str(data)] + roots.split(os.pathsep)
    app.secret_key = overrides.get("SECRET_KEY") or persistent_secret(data)
    from .auth import password_hash, security_hook
    app.config["DUMMY_PASSWORD_HASH"] = password_hash(secrets.token_hex(24))
    if os.environ.get("MM_TRUST_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    from .db import init_database
    init_database(app)
    from .api import bp
    app.register_blueprint(bp)
    from .review import bp as review_bp
    app.register_blueprint(review_bp)
    from .shared_pages import bp as shares_bp
    app.register_blueprint(shares_bp)
    from .eporner import bp as eporner_bp
    app.register_blueprint(eporner_bp)
    from .duckduckgo_jobs import bp as duckduckgo_bp
    app.register_blueprint(duckduckgo_bp)
    from .photo_sources import bp as photo_sources_bp
    app.register_blueprint(photo_sources_bp)
    # Put the guard ahead of legacy worker hooks and CMS blueprint middleware.
    app.before_request_funcs.setdefault(None, []).insert(0, security_hook)

    @app.errorhandler(HTTPException)
    def http_error(error):
        if error.code == 429 and isinstance(getattr(error, "retry_after", None), int):
            return (jsonify(error=error.description, retry_after=error.retry_after),
                    429, {"Retry-After": str(error.retry_after)})
        return jsonify(error=error.description), error.code

    @app.errorhandler(IntegrityError)
    def conflict(error):
        from .db import database
        database().rollback()
        return jsonify(error="This value already exists or conflicts with an existing record"), 409

    @app.errorhandler(ValueError)
    def validation_error(error):
        from .db import database
        database().rollback()
        return jsonify(error=str(error)[:400]), 400

    @app.errorhandler(SQLAlchemyError)
    def database_error(error):
        from .db import database
        database().rollback()
        app.logger.error("Database operation failed: %s", type(error).__name__)
        return jsonify(error="Database temporarily unavailable; retry shortly"), 503

    @app.after_request
    def secure_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        if request.path.startswith(("/legacy", "/search", "/player/")):
            response.headers["Content-Security-Policy"] = response.headers["Content-Security-Policy"].replace("img-src 'self' data: blob:", "img-src 'self' data: blob: https:").replace("media-src 'self' blob:", "media-src 'self' blob: https:")
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def index():
        return send_from_directory(BASE / "modelmanager" / "static", "index.html")

    if legacy:
        app.view_functions["home"] = index
        def legacy_search():
            html = (BASE / "app/static/search.html").read_text()
            return html.replace("</head>", '<script src="/manager-static/legacy-auth.js"></script></head>')
        app.view_functions["search_page"] = legacy_search
        # The old CMS has a separate session namespace. Preserve its tables and
        # source for migration, and use the unified UI for account/CMS actions.
        for endpoint, view in list(app.view_functions.items()):
            if endpoint == "model_cms.cms_home":
                app.view_functions[endpoint] = lambda: redirect("/#/models")
        # Retained originals remain reachable only through the admin guard.
        @app.get("/legacy")
        def legacy_index():
            html = (BASE / "app/static/index.html").read_text()
            if (os.environ.get("MM_ENABLE_LEGACY_SOCIAL") == "1"
                    and os.environ.get("MM_ENABLE_PROVIDER_APIS") == "1"
                    and os.environ.get("MM_TRUST_PROXY") != "1"):
                html = html.replace('id="tt-legacy" hidden', 'id="tt-legacy"')
            return html.replace("</head>", '<script src="/manager-static/legacy-auth.js"></script></head>')
    else:
        app.add_url_rule("/", "manager_home", index)
    app.add_url_rule("/manager", "manager_index", index)
    @app.get("/models/<int:item_id>")
    @app.get("/media/<int:item_id>")
    @app.get("/albums/<int:item_id>")
    def detail_page(item_id):
        return redirect("/#" + request.path)

    @app.get("/manager-static/<path:filename>")
    def static_file(filename):
        return send_from_directory(BASE / "modelmanager/static", filename)

    return app
