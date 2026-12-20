from __future__ import annotations

import argparse
import errno
import getpass
import io
import json
import os
from pathlib import Path
import secrets
import signal
import sys
import threading

from sqlalchemy import delete, select

from . import VERSION, create_app, load_environment

AUTO_PORT_RETRIES = 9


def cli_app():
    # Management commands never start the legacy HTTP job thread.
    return create_app({"INCLUDE_LEGACY": False})


def init_command(args):
    from .db import setting
    from .models import User
    app = cli_app()
    with app.extensions["mm_session"]() as db:
        ready = setting(db, "setup_complete") == "true"
    print(f"Model Manager {VERSION}: database ready")
    if ready:
        print("Administrator already configured. Sign in with your existing account.")
    else:
        print("Open the URL printed at web startup and choose Create administrator.")
        print("One-time setup token: " + (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip())


def robots_command(args):
    """Use the same catalog and activity log as the workspace settings screen."""
    from . import robots
    app = cli_app()
    with app.extensions["mm_session"].begin() as db:
        if args.mode != "status":
            robots.configure(db, args.mode == "ignore")
        enabled = robots.configured(db)
    print("Ignore robots is " + ("ON" if enabled else "OFF") + " for this workspace.")
    if args.mode != "status":
        print("New requests and jobs will use this setting. Running jobs can finish in the previous mode.")


def _lock_combined_launch():
    """Hold a process-scoped advisory lock for this launcher's data directory."""
    if os.name != "posix":
        return None
    import fcntl

    data = Path(os.environ.get("MM_DATA_DIR") or os.environ.get("IMAGESPIDER_DATA_DIR")
                or Path.home() / ".imagespider").expanduser().resolve()
    descriptor = None
    try:
        data.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(data, os.O_RDONLY | os.O_DIRECTORY)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return descriptor
    except OSError as exc:
        if descriptor is not None:
            os.close(descriptor)
        if isinstance(exc, BlockingIOError):
            raise RuntimeError(
                "Model Manager is already running for this data directory. "
                "Use the existing launcher or stop it with Ctrl+C before restarting."
            ) from exc
        raise RuntimeError(f"Cannot lock the Model Manager data directory: {exc.strerror}") from exc


def _reserve_server(application, server_map, options, auto_port):
    from waitress import create_server, wasyncore

    host, first = options["host"], options["port"]
    last = min(first + AUTO_PORT_RETRIES, 65535) if auto_port else first
    options = options.copy()
    for port in range(first, last + 1):
        options["port"] = port
        try:
            server = create_server(application, map=server_map, **options)
            return server, port
        except OSError as exc:
            # Partial binds can leave sockets or trigger pipes in the map.
            wasyncore.close_all(server_map)
            if exc.errno != errno.EADDRINUSE:
                raise RuntimeError(f"Cannot bind web server to {host}:{port}: {exc.strerror or exc}") from exc
            if port == last:
                occupied = (f"{host}:{first} is already in use" if last == first
                            else f"Ports {first}-{last} on {host} are already in use")
                alternative = last + 1 if last < 65535 else 8765
                raise RuntimeError(
                    f"{occupied}. Existing services were left running. "
                    f"Choose a free port, for example: MM_PORT={alternative} bash start_v1.sh"
                ) from exc


def serve_command(args):
    from waitress import wasyncore

    host = args.host or os.environ.get("MM_HOST", "127.0.0.1")
    try:
        port = args.port if args.port is not None else int(os.environ.get("MM_PORT", "8765"))
    except ValueError as exc:
        raise ValueError("MM_PORT must be a whole number from 1 to 65535") from exc
    if not 1 <= port <= 65535:
        raise ValueError("Port must be from 1 to 65535")
    # Reserve the listener before initializing the database. With zero dispatch
    # threads, neither a failed bind nor a partial multi-address bind leaks threads.
    # Requests are not dispatched until app initialization completes and run starts.
    app = None
    def application(environ, start_response):
        return app(environ, start_response)

    options = {"host": host, "port": port, "threads": 0, "max_request_body_size": 66*1024*1024,
               "channel_timeout": 60, "clear_untrusted_proxy_headers": True}
    if os.environ.get("MM_TRUST_PROXY") == "1":
        # ProxyFix processes exactly one trusted reverse-proxy hop. Waitress must
        # preserve those headers. This option is only for an isolated proxy listener.
        options["clear_untrusted_proxy_headers"] = False
    server_map = {}
    server = None
    lock_fd = None
    ready_file = Path(args.ready_file) if args.ready_file else None
    ready_written = False
    previous_signals = {}
    def halt(_signal, _frame):
        raise KeyboardInterrupt
    try:
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous_signals[signum] = signal.signal(signum, halt)
        server, port = _reserve_server(application, server_map, options, args.auto_port)
        if ready_file is not None:
            lock_fd = _lock_combined_launch()
        app = create_app()
        server.task_dispatcher.set_thread_count(4)
        if ready_file is not None:
            # The launcher supplies a fresh private directory. Refuse an existing
            # marker, including symlinks, so a previous service cannot signal ready.
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
                fd = os.open(ready_file, flags, 0o600)
                ready_written = True
                with os.fdopen(fd, "w") as marker:
                    json.dump({"pid": os.getpid(), "host": host, "port": port}, marker)
            except OSError as exc:
                raise RuntimeError(f"Cannot write startup readiness marker: {exc.strerror or exc}") from exc
        display_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
        if port != options["port"]:
            print(f"Port {options['port']} is in use. Using port {port} for this launch only.", flush=True)
        print(f"Model Manager {VERSION}: http://{display_host}:{port}", flush=True)
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        # Only this invocation's sockets/threads are closed. Waitress's single-
        # socket close alone does not stop its request threads.
        try:
            if server is not None:
                server.task_dispatcher.shutdown()
        finally:
            try:
                wasyncore.close_all(server_map)
                if ready_written:
                    ready_file.unlink(missing_ok=True)
            finally:
                if lock_fd is not None:
                    os.close(lock_fd)
                for signum, previous in previous_signals.items():
                    signal.signal(signum, previous)


def worker_command(args):
    from .jobs import run_once, worker_loop
    app = cli_app()
    if args.once:
        ran = run_once(app)
        print("Processed one queued job" if ran else "No queued jobs")
        return
    stop = threading.Event()
    def halt(_signal, _frame):
        stop.set()
    signal.signal(signal.SIGTERM, halt)
    signal.signal(signal.SIGINT, halt)
    print("Worker ready; waiting for jobs.", flush=True)
    worker_loop(app, stop)


def import_command(args):
    from .db import import_legacy_media
    app = cli_app()
    print(json.dumps(import_legacy_media(app, args.owner_id)))


def admin_command(args):
    from .auth import USERNAME_RE, password_hash
    from .db import set_setting
    from .models import User
    app = cli_app()
    username = (args.username or input("Administrator username: ")).strip().lower()
    if not USERNAME_RE.fullmatch(username):
        raise ValueError("Username must be 3–32 letters, digits, dots, underscores or hyphens")
    password = getpass.getpass("Password (12+ characters): ")
    if password != getpass.getpass("Confirm password: ") or not 12 <= len(password) <= 256:
        raise ValueError("Passwords must match and contain 12–256 characters")
    with app.extensions["mm_session"].begin() as db:
        if db.scalar(select(User.id).where(User.username == username)):
            raise ValueError("Username already exists; use reset-password for recovery")
        db.add(User(username=username, display_name=username, password_hash=password_hash(password), role="administrator"))
        set_setting(db, "setup_complete", "true")
        set_setting(db, "setup_token_hash", "consumed")
    (Path(app.config["DATA_DIR"])/"setup-token.txt").unlink(missing_ok=True)
    print("Administrator created")


def reset_password(args):
    from .auth import password_hash
    from .models import User
    app = cli_app()
    password = getpass.getpass("New password (12+ characters): ")
    if password != getpass.getpass("Confirm password: ") or not 12 <= len(password) <= 256:
        raise ValueError("Passwords must match and contain 12–256 characters")
    with app.extensions["mm_session"].begin() as db:
        user = db.scalar(select(User).where(User.username == args.username.lower(), User.status == "active"))
        if not user:
            raise ValueError("Active account not found")
        user.password_hash = password_hash(password)
        user.session_version += 1
    print("Password reset; existing sessions revoked")


def backup_command(args):
    from .db import backup_sqlite
    app = cli_app()
    engine = app.extensions["mm_engine"]
    if engine.dialect.name != "sqlite":
        raise ValueError("Use mariadb-dump for MariaDB; see docs/INSTALL.md. Back up managed-media and the session secret separately.")
    directory = Path(args.output).expanduser() if args.output else Path(app.config["DATA_DIR"])/"backups"
    print(backup_sqlite(Path(engine.url.database), directory))
    print("Database backup created. Back up managed-media and mm_session_secret separately.")


def seed_demo(args):
    from PIL import Image, ImageDraw
    from .media import store_upload
    from .models import Album, AlbumItem, Media, Model, User
    app = cli_app()
    with app.app_context(), app.extensions["mm_session"].begin() as db:
        owner = db.scalar(select(User).where(User.role == "administrator", User.status == "active").order_by(User.id))
        if not owner:
            raise ValueError("Create the administrator before seeding demo content")
        if db.scalar(select(Model.id).where(Model.slug == "studio-demo")):
            print("Demo content already exists")
            return
        model = Model(owner_id=owner.id, name="Studio Demo", slug="studio-demo", bio="A fictional workspace example with abstract sample artwork. Replace it with your authorized content.",
                      status="draft", visibility="private", tags_json='["Demo", "Studio"]', categories_json='["Creative"]')
        db.add(model)
        db.flush()
        album = Album(owner_id=owner.id, model_id=model.id, title="Color studies", description="Generated abstract geometric examples", visibility="private")
        db.add(album)
        db.flush()
        palette = [((26,23,51),(157,126,249)), ((17,42,48),(76,195,185)), ((49,25,40),(237,142,177)), ((31,34,51),(239,191,117))]
        for i, (background, foreground) in enumerate(palette):
            image = Image.new("RGB", (800, 1000), background)
            draw = ImageDraw.Draw(image)
            for ring in range(12,0,-1):
                shade = tuple(int(a+(b-a)*(13-ring)/13) for a,b in zip(background, foreground))
                x, y = 200+i*50, 300+i*40
                draw.ellipse((x-ring*32,y-ring*32,x+ring*32,y+ring*32), fill=shade)
            draw.rectangle((80,760,720,770),fill=foreground)
            stream=io.BytesIO();image.save(stream,"PNG");stream.seek(0)
            media=store_upload(stream, f"study-{i+1}.png", owner.id, title=f"Color study {i+1}", model_id=model.id)
            media.category="Abstract";media.tags_json='["Demo", "Geometry"]'
            db.add(media);db.flush()
            db.add(AlbumItem(album_id=album.id,media_id=media.id,position=i))
            if i==0:model.avatar_media_id=media.id
    print("Created one fictional model, one album and four abstract images, all private")


def export_schema(args):
    from sqlalchemy import create_mock_engine
    from .models import Base
    url = "mysql+pymysql://" if args.dialect == "mariadb" else "sqlite://"
    statements=[]
    engine=create_mock_engine(url, lambda sql,*_args,**_kwargs: statements.append(str(sql.compile(dialect=engine.dialect)).strip()+";"))
    Base.metadata.create_all(engine)
    content="-- Model Manager 1.10.1 additive schema\n\n"+"\n\n".join(statements)+"\n"
    if args.output:
        Path(args.output).write_text(content)
    else:
        print(content)


def main(argv=None):
    from .tiktok_credentials import DEFAULT_SCOPES, tiktok_command
    load_environment()
    parser=argparse.ArgumentParser(prog="python -m modelmanager",description="Model Manager Scraper & CMS")
    parser.add_argument("--version",action="version",version=VERSION)
    commands=parser.add_subparsers(dest="command",required=True)
    tiktok = commands.add_parser("tiktok", help="Manage the local TikTok Display API access token")
    tiktok.set_defaults(func=tiktok_command)
    actions = tiktok.add_subparsers(dest="action", required=True)
    configure = actions.add_parser("configure", help="Save or rotate a token at a hidden terminal prompt")
    configure.add_argument("--scopes", default=DEFAULT_SCOPES, help=(
        "Comma-separated granted scopes (default %(default)s). "
        "Optional profile fields use user.info.profile and user.info.stats."))
    actions.add_parser("status", help="Show the credential source and selected scopes without the token")
    actions.add_parser("clear", help="Remove the local token file only")
    commands.add_parser("init",help="Initialize additive schema and display one-time admin token").set_defaults(func=init_command)
    robots = commands.add_parser("robots", help="Show or change the workspace robots setting")
    robots.add_argument("mode", choices=("status", "ignore", "respect"), nargs="?", default="status")
    robots.set_defaults(func=robots_command)
    server=commands.add_parser("serve",help="Serve with Waitress")
    server.add_argument("--host");server.add_argument("--port",type=int)
    server.add_argument("--auto-port", action="store_true",
                        help=f"If occupied, try up to {AUTO_PORT_RETRIES} higher ports on the same host, stopping at 65535")
    server.add_argument("--ready-file", help=argparse.SUPPRESS)
    server.set_defaults(func=serve_command)
    worker=commands.add_parser("worker",help="Run the durable import/processing worker")
    worker.add_argument("--once",action="store_true");worker.set_defaults(func=worker_command)
    importer=commands.add_parser("import-legacy",help="Privately reference existing ImageSpider media")
    importer.add_argument("--owner-id",type=int);importer.set_defaults(func=import_command)
    admin=commands.add_parser("create-admin",help="Create an administrator through a local terminal")
    admin.add_argument("--username");admin.set_defaults(func=admin_command)
    reset=commands.add_parser("reset-password",help="Recover an account through local administrative access")
    reset.add_argument("username");reset.set_defaults(func=reset_password)
    backup=commands.add_parser("backup",help="Create a consistent SQLite database backup")
    backup.add_argument("--output");backup.set_defaults(func=backup_command)
    commands.add_parser("seed-demo",help="Create private synthetic demonstration content").set_defaults(func=seed_demo)
    schema=commands.add_parser("schema",help="Export the additive schema")
    schema.add_argument("--dialect",choices=["sqlite","mariadb"],default="sqlite");schema.add_argument("--output");schema.set_defaults(func=export_schema)
    args=parser.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, RuntimeError) as exc:
        print("Error: "+str(exc),file=sys.stderr)
        return 1
    return 0
