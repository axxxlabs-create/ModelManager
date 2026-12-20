"""Local installer controls for the Model Manager 1.15.0 Full edition."""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import getpass
import hashlib
import http.client
import importlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings
from pathlib import Path

from dotenv import dotenv_values, set_key
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

BASE = Path(__file__).resolve().parent
DOT = BASE / ".env"
PY = sys.executable
STAMP = "Model Manager 1.15.0 Full"
CREDENTIALS = {
    "telegram": ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_IDS"),
    "facebook": ("FACEBOOK_PAGE_TOKEN", "FACEBOOK_PAGE_ID", "META_GRAPH_VERSION"),
    "instagram": ("INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_USER_ID", "META_GRAPH_VERSION"),
    "pinterest": ("PINTEREST_ACCESS_TOKEN",),
    "tumblr": ("TUMBLR_API_KEY",),
    "google": ("GOOGLE_API_KEY", "GOOGLE_CSE_ID"),
}
RULES = {
    "TELEGRAM_BOT_TOKEN": r"\d{5,20}:[A-Za-z0-9_-]{20,100}",
    "TELEGRAM_CHAT_IDS": r"-?\d{1,24}(?:\s*,\s*-?\d{1,24})*",
    "FACEBOOK_PAGE_ID": r"\d{1,40}",
    "INSTAGRAM_USER_ID": r"\d{1,40}",
    "META_GRAPH_VERSION": r"v\d{1,2}\.0",
}
TIPS = {
    "TELEGRAM_CHAT_IDS": "comma-separated numeric IDs",
    "META_GRAPH_VERSION": "shared by Facebook and Instagram, vNN.0",
}
MODELS = (
    (
        "MM_FACE_DETECTOR",
        "face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    (
        "MM_FACE_RECOGNIZER",
        "face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
)
ZOO = "https://huggingface.co/opencv/opencv_zoo/resolve/d4938dfc9d4ec5d098bfa33e98b3f3345a236586/models/"


def ask(prompt):
    return input(prompt).strip()


def confirm(prompt):
    return ask(prompt + " [y/N] ").lower() in ("y", "yes")


def secret(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except getpass.GetPassWarning:
            raise ValueError("Use an interactive terminal with hidden input.") from None


def read_settings():
    if DOT.is_symlink():
        raise ValueError("Use a regular private .env file for this local installer.")
    return {**(dotenv_values(DOT) if DOT.is_file() else {}), **os.environ}


def write_settings(updates):
    # Stage a complete edit before replacing .env. Keep other keys and comments.
    read_settings()
    if not updates:
        return
    for k, v in updates.items():
        if k in os.environ:
            raise ValueError(f"Unset exported {k} before editing it here.")
        if any(c in v for c in ("\r", "\n", "\0", "$" + "{", "\\")):
            raise ValueError(f"Unsupported characters in {k}. Use a literal single-line value.")
    fd, temp = tempfile.mkstemp(dir=BASE, prefix=".env.")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(DOT.read_bytes() if DOT.exists() else b"# Model Manager private settings\n")
        for key, val in updates.items():
            set_key(temp, key, val, quote_mode="always")
        written = dotenv_values(temp)
        if any(written.get(k) != v for k, v in updates.items()):
            raise ValueError("Settings did not round-trip. No changes made.")
        os.chmod(temp, 0o600)
        os.replace(temp, DOT)
    finally:
        Path(temp).unlink(missing_ok=True)
    print("Saved privately. Restart the web server and workers for changes to take effect.")


def paths():
    env = read_settings()
    data = Path(
        env.get("MM_DATA_DIR") or env.get("IMAGESPIDER_DATA_DIR") or Path.home() / ".imagespider"
    ).expanduser()
    if not data.is_absolute() or str(data.resolve()).startswith(("/sdcard/", "/storage/")):
        raise ValueError("Use an absolute data path in private storage. Review .env before initializing.")
    data = data.resolve()
    raw = env.get("MM_DATABASE_URL")
    if raw:
        try:
            db = make_url(raw)
        except (ArgumentError, ValueError, TypeError):
            raise ValueError("Check the private database URL in .env.") from None
        if db.get_backend_name() == "sqlite":
            if not db.database or not Path(db.database).is_absolute() or db.query:
                raise ValueError("Use a persistent absolute SQLite filename without URI options.")
            dbpath = Path(db.database)
            if dbpath != data / "imagespider.sqlite3" and env.get("MM_ENABLE_LEGACY", "1") == "1":
                raise ValueError("Use matching SQLite and legacy paths, or set MM_ENABLE_LEGACY=0 in .env.")
            if str(dbpath.resolve()).startswith(("/sdcard/", "/storage/")):
                raise ValueError("Use private storage for SQLite.")
            return data, dbpath
        if db.drivername not in ("mysql+pymysql", "mariadb+pymysql"):
            raise ValueError("Use SQLite or a MariaDB URL with PyMySQL.")
        return data, None
    return data, data / "imagespider.sqlite3"


def port():
    val = read_settings().get("MM_PORT", "8765")
    if not val or not re.fullmatch(r"\d{1,5}", val) or not 1 <= int(val) <= 65535:
        raise ValueError("Expected a port from 1 to 65535.")
    return int(val)


def cli(*args):
    subprocess.run([PY, "-m", "modelmanager", *args], check=True)


def local(*args):
    subprocess.run([PY, str(BASE / "mm_setup.py"), *args], check=True)


@contextlib.contextmanager
def stopped(data):
    data.mkdir(parents=True, mode=0o700, exist_ok=True)
    descriptor = os.open(data, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                "Stop the existing Model Manager launcher first. No database changes made."
            ) from None
        yield
    finally:
        os.close(descriptor)


def snapshot(data, dbpath):
    if dbpath is None:
        raise ValueError("For MariaDB use mariadb-dump as described in FULL-SETUP.md.")
    if not dbpath.is_file():
        raise ValueError("There is no existing SQLite database to back up.")
    if dbpath.is_symlink():
        raise ValueError("Review the linked SQLite database before setup.")
    folder = data / "backups"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=folder, prefix=time.strftime("full-%Y%m%d-%H%M%S-"), suffix=".sqlite3")
    os.close(fd)
    dest = Path(name)
    try:
        with (
            contextlib.closing(sqlite3.connect(dbpath.as_uri() + "?mode=ro", uri=True)) as src,
            contextlib.closing(sqlite3.connect(dest)) as out,
        ):
            src.backup(out, pages=512)
            if out.execute("pragma quick_check").fetchone() != ("ok",):
                raise ValueError("Backup failed the SQLite consistency check.")
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    print(f"Verified SQLite snapshot at {dest}", flush=True)
    print(
        "Media, session key, private configuration and external originals need separate copies.", flush=True
    )


def copy_config(project):
    old = Path(project).expanduser().resolve()
    if old == BASE or not (
        (old / "modelmanager" / "__init__.py").is_file() or (old / "app" / "main.py").is_file()
    ):
        raise ValueError("Select the old Model Manager or ImageSpider program directory.")
    origin = old / ".env"
    if origin.is_symlink():
        raise ValueError(
            "Old .env is linked. Verify the target and copy the intended settings privately first."
        )
    if not origin.exists():
        print("Old project has no .env. Reusing the current shell settings or default data path.")
        return
    if not origin.is_file() or origin.stat().st_size > 1024 * 1024:
        raise ValueError("Cannot import this configuration file.")
    if DOT.exists():
        if DOT.read_bytes() != origin.read_bytes():
            raise ValueError("Destination .env already exists. No settings overwritten.")
        return
    origin.read_text(encoding="utf-8")
    with DOT.open("xb") as target:
        target.write(origin.read_bytes())
    print("Copied the old .env into this private project. The original remains in place.")


def new_database():
    if any(read_settings().get(k) for k in ("MM_DATABASE_URL", "MM_DATA_DIR", "IMAGESPIDER_DATA_DIR")):
        raise ValueError("Existing data configuration detected. Review .env before switching databases.")
    print("Connect to an existing local MariaDB database with dedicated application credentials.")
    print(
        "This creates a separate catalog. The old SQLite library is left in place. Back up any existing MariaDB tables first."
    )
    user = ask("Application username (non-root): ")
    name = ask("Database name: ")
    number = ask("Local TCP port [3306]: ") or "3306"
    if (
        user.lower() == "root"
        or not all(re.fullmatch(r"[A-Za-z0-9_]{1,64}", v) for v in (user, name))
        or not number.isdigit()
        or not 1 <= int(number) <= 65535
    ):
        raise ValueError("Check the database, username and port.")
    password = secret("Database password (hidden): ")
    if not password:
        raise ValueError("Supply the application user's password.")
    url = URL.create(
        "mysql+pymysql",
        username=user,
        password=password,
        host="127.0.0.1",
        port=int(number),
        database=name,
        query={"charset": "utf8mb4"},
    )
    import pymysql

    try:
        with (
            pymysql.connect(
                host="127.0.0.1",
                port=int(number),
                user=user,
                password=password,
                database=name,
                connect_timeout=6,
                read_timeout=6,
                write_timeout=6,
            ) as conn,
            conn.cursor() as cursor,
        ):
            cursor.execute("SELECT 1")
    except (pymysql.MySQLError, RuntimeError, ValueError, OSError):
        raise ValueError(
            "MariaDB connection failed. Check service, TCP port, database, account host and password. No new credentials saved."
        ) from None
    directory = str(Path.home() / (".modelmanager-db-" + name))
    write_settings(
        {
            "MM_DATABASE_URL": url.render_as_string(hide_password=False),
            "MM_DATA_DIR": directory,
            "IMAGESPIDER_DATA_DIR": directory,
            "MM_ENABLE_LEGACY": "0",
        }
    )


def prepare(args):
    print(STAMP + " · Stop old servers and separate workers before continuing.", flush=True)
    for module in ("flask", "waitress", "bs4", "httpx", "pymysql", "sqlalchemy", "PIL.Image"):
        importlib.import_module(module)

    if not hasattr(hashlib, "scrypt"):
        raise ValueError("Python needs scrypt support. Check the Termux Python and OpenSSL packages.")
    for program in ("ffmpeg", "ffprobe"):
        if not shutil.which(program):
            raise ValueError(f"Install FFmpeg with {program} first.")
    if DOT.is_symlink():
        raise ValueError("Refusing a linked .env.")
    if args.old:
        copy_config(args.old)
    elif not DOT.exists() and not args.defaults:
        projects = sorted(
            p
            for p in Path.home().iterdir()
            if p != BASE
            and not p.is_symlink()
            and p.name.startswith(("ModelManager", "ImageSpider"))
            and (p / ".env").is_file()
        )
        print("\nEnter   Use current shell settings or the standard ~/.imagespider SQLite library")
        for n, path in enumerate(projects, 1):
            print(f"{n:5}   Copy private settings from {path.name}")
        print(
            "    p   Enter a previous project folder\n    m   Configure a separate local MariaDB connection"
        )
        pick = ask("Choose configuration [Enter for standard]: ")
        if pick == "p":
            copy_config(ask("Old project folder: "))
        elif pick == "m":
            new_database()
        elif pick.isdigit() and 1 <= int(pick) <= len(projects):
            copy_config(projects[int(pick) - 1])
        elif pick:
            raise ValueError("Unknown selection. Rerun bash full_setup.sh.")
    if not DOT.exists():
        with DOT.open("xb") as target:
            target.write((BASE / ".env.example").read_bytes())
    DOT.chmod(0o600)
    data, path = paths()
    print(
        f"Data folder: {data}\nDatabase: {path if path else 'MariaDB, connection details hidden'}\nLocal port: {port()}",
        flush=True,
    )
    if path and read_settings().get("MM_ENABLE_LEGACY", "1") == "1":
        try:
            with contextlib.closing(sqlite3.connect(":memory:")) as db:
                db.execute("CREATE VIRTUAL TABLE demo USING fts5(body)")
        except sqlite3.Error:
            raise ValueError(
                "SQLite needs FTS5 for ImageSpider. Use MM_ENABLE_LEGACY=0 for CMS-only startup."
            ) from None
    if path is None and not confirm("MariaDB selected. Ready to initialize after checking your backup?"):
        raise ValueError("MariaDB initialization cancelled. Rerun full_setup.sh to resume.")
    if (
        path
        and path.exists()
        and not args.defaults
        and not args.old
        and ask("Press Enter to back up and reuse this database, or q to cancel: ")
    ):
        raise ValueError("Stopped before initialization.")
    with stopped(data):
        if path and path.exists():
            snapshot(data, path)
        cli("init")
    print("Integrations work without API keys. Run bash mm.sh providers to see import options.")
    print("Reopen setup with bash mm.sh menu. Keep the setup token private.")


def providers():
    from modelmanager import load_environment

    load_environment()
    from modelmanager.connectors import registry

    rows = registry()
    labels = {
        "public_media": "Download media from public URLs",
        "eporner_models": "Import models from three directory pages (admin)",
        "facebook_bulk": "Facebook bulk download",
        "reddit_bulk": "Reddit bulk download (written authorization required)",
        "tiktok_album": "Import TikTok posts",
        "profile": "Profile lookup",
        "search": "Browser search",
        "website": "Import URLs",
        "archive": "Media ZIP or saved MHTML",
        "upload": "Upload media",
        "bookmark": "Save a link",
    }
    width = min(78, max(32, shutil.get_terminal_size().columns - 1))
    print(f"\n{len(rows)} sources · No API keys required")
    print(textwrap.fill("Open Integrations in the web app. Use files you have permission to store.", width))
    print(textwrap.fill("Saved media imports need embedded files. Directory imports need profile links.", width))

    # Show shared actions just once on narrow phone screens.
    common = [key for key in labels if all(key in row["keyless_actions"] for row in rows)]
    groups = {}
    for row in rows:
        extra = tuple(labels[key] for key in row["keyless_actions"] if key not in common)
        groups.setdefault(extra, []).append(row["name"])
    if common:
        print("\nFor every source")
        for key in common:
            print("  " + labels[key])
    for extra, names in groups.items():
        title = " / ".join(extra) or "Standard imports"
        print("\n" + textwrap.fill(title, width))
        print(textwrap.fill(", ".join(names), width, initial_indent="  ", subsequent_indent="  "))

    if not any(row["credential_fields"] for row in rows):
        print(textwrap.fill("Account sync is off. No provider requests were sent.", width))
        return
    print("\nOptional API connections")
    for row in rows:
        if not row["credential_fields"]:
            continue
        state = "configured" if row["configured"] else "not configured"
        if row["api_status"] == "retired":
            state = "retired"
        elif row["id"] == "google_images":
            state += " (existing customers only)"
        print(textwrap.fill(f"{row['name']:<17} {state}", width, subsequent_indent="  "))
    print(textwrap.fill("Local settings only. No provider requests were sent.", width))


def configure_provider(name):
    if read_settings().get("MM_ENABLE_PROVIDER_APIS") != "1":
        raise ValueError("Account sync is off. Use Integrations → Import URLs for public media.")
    if name == "tiktok":
        print(
            "Enter only scopes already granted. Available scopes include user.info.basic, user.info.profile, user.info.stats and video.list."
        )
        scopes = ask("Granted scopes [user.info.basic,video.list]: ") or "user.info.basic,video.list"
        cli("tiktok", "configure", "--scopes", scopes)
        return
    if name not in CREDENTIALS:
        raise ValueError("Choose telegram, tiktok, facebook, instagram, pinterest, tumblr or google.")
    if name == "google" and time.strftime("%Y%m%d") >= "20270101":
        raise ValueError("This release has retired the Google API option. Use the search link.")
    old = read_settings()
    updates = {}
    print("Enter keeps each stored value. Use - to clear a value. No provider requests are sent.")
    for suffix in CREDENTIALS[name]:
        key = "MM_" + suffix
        state = "set" if old.get(key) else "empty"
        tip = " • " + TIPS[suffix] if suffix in TIPS else ""
        label = key + " (" + state + tip + "): "
        value = (secret(label) if suffix.endswith(("_TOKEN", "_KEY")) else ask(label)).strip()
        if not value:
            continue
        if value == "-":
            updates[key] = ""
            continue
        if suffix in RULES and not re.fullmatch(RULES[suffix], value):
            raise ValueError(f"Check the format of {key}. No changes made.")
        if suffix.endswith(("_TOKEN", "_KEY")) and re.search(r"\s", value):
            raise ValueError("Supply the token or key alone, without spaces.")
        updates[key] = value
    write_settings(updates)


def provider_menu():
    # Read .env in a child process. Importing settings into this menu's
    # environment would shadow subsequent changes and block secret rotation.
    local("providers")
    if read_settings().get("MM_ENABLE_PROVIDER_APIS") != "1":
        return
    while True:
        print("\nA   Optional API settings     8   Refresh     Enter   Back")
        pick = ask("Select an option: ").lower()
        if not pick:
            return
        if pick == "a":
            optional_api_menu()
            local("providers")
        elif pick == "8":
            local("providers")
        else:
            print("Use A for optional API settings or press Enter to return.")


def optional_api_menu():
    while True:
        print("\nOptional API settings · Leave these blank for files and links.")
        print("1 Telegram     2 TikTok       3 Facebook Page     4 Instagram professional")
        print("5 Pinterest    6 Tumblr       7 Google Images (existing customers)")
        print("8 Status       9 Remove TikTok token file         Enter Back")
        pick = ask("Select provider: ")
        if not pick:
            return
        names = ["telegram", "tiktok", "facebook", "instagram", "pinterest", "tumblr", "google"]
        if pick in list("1234567"):
            configure_provider(names[int(pick) - 1])
        elif pick == "8":
            local("providers")
        elif pick == "9" and confirm("Remove the local TikTok token file?"):
            cli("tiktok", "clear")


def digest(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 100 * 1024**2:
        raise ValueError("Use a regular ONNX file smaller than 100 MiB.")
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def publish_weight(staged, dest, expected):
    # Serialize cache and download writers. Keep any file that appeared while
    # staging and verify it against the same trusted digest.
    directory = os.open(dest.parent, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        if dest.exists() or dest.is_symlink():
            if digest(dest) != expected:
                raise ValueError("Destination changed during model setup. Existing file preserved.")
            return
        os.replace(staged, dest)
    finally:
        os.close(directory)


def get_weight(dest, relative, expected):
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        if digest(dest) != expected:
            raise ValueError(f"Unexpected existing file {dest.name}. Use a trusted copy.")
        return
    fd, tmp = tempfile.mkstemp(dir=dest.parent)
    path = Path(tmp)
    try:
        print("Downloading", dest.name, flush=True)
        with os.fdopen(fd, "wb") as handle, urllib.request.urlopen(ZOO + relative, timeout=60) as response:
            if urllib.parse.urlsplit(response.url).scheme != "https":
                raise ValueError("HTTPS required.")
            for block in iter(lambda: response.read(1024 * 1024), b""):
                if handle.tell() + len(block) > 100 * 1024**2:
                    raise ValueError("Download too large.")
                handle.write(block)
        if digest(path) != expected:
            raise ValueError("ONNX checksum mismatch. Configuration unchanged.")
        publish_weight(path, dest, expected)
    finally:
        path.unlink(missing_ok=True)


def runtime_check(executable=PY):
    # Test imports in a fresh process so installing native packages cannot
    # leave a partially imported cv2 or NumPy module in this interpreter.
    probe = """
import sys
try:
    import numpy
except Exception:
    sys.exit(11)
try:
    import cv2
    cv2.setNumThreads(1)
except Exception:
    sys.exit(12)
for i, name in enumerate(("FaceDetectorYN", "FaceRecognizerSF")):
    if not (callable(getattr(getattr(cv2, name, None), "create", None))
            or callable(getattr(cv2, name + "_create", None))):
        sys.exit(13+i)
print("OpenCV", cv2.__version__, "NumPy", numpy.__version__)
"""
    try:
        run = subprocess.run([str(executable), "-c", probe], text=True, capture_output=True, timeout=50)
    except (OSError, subprocess.TimeoutExpired):
        return False, "Python runtime check failed or timed out"
    labels = {11: "NumPy import failed", 12: "OpenCV import or initialization failed",
              13: "OpenCV lacks FaceDetectorYN", 14: "OpenCV lacks FaceRecognizerSF"}
    if run.returncode:
        return False, labels.get(run.returncode, "OpenCV probe exited with code " + str(run.returncode))
    versions = re.search(r"OpenCV ([0-9.]+) NumPy ([0-9.]+)", run.stdout)
    return True, versions[0] if versions else "OpenCV and NumPy imports passed"


def diagnose_runtime():
    ok, result = runtime_check()
    print("Application Python", sys.version.split()[0], "•", result, flush=True)
    if not ok and os.environ.get("PREFIX"):
        other = Path(os.environ["PREFIX"]) / "bin/python"
        if other.is_file():
            native, reason = runtime_check(other)
            print("Termux Python •", reason)
            if native:
                print("Termux can load OpenCV but the app cannot. Check .venv/pyvenv.cfg for include-system-site-packages = true.")
    return ok


def face_doctor():
    """Local inspection only. Never display .env values, paths or native tracebacks."""
    from modelmanager import load_environment, faces
    read_settings()
    for key, _, _ in MODELS:
        for k in (key, key + "_SHA256"):
            if k in os.environ:
                print("Shell override in effect for", k)
    load_environment()
    ok = diagnose_runtime()
    for key, _, _ in MODELS:
        try:
            faces.verified_model(key, key + "_SHA256")
            print(key, "• checksum verified")
        except faces.EngineIssue as exc:
            print("FAIL •", exc.description)
            ok = False
    if not ok:
        raise ValueError("Face setup is incomplete. Run bash mm.sh faces setup.")
    try:
        faces.FaceEngine()
    except Exception as exc:
        raise ValueError(faces.startup_message(exc)) from None
    print("PASS • YuNet and SFace loaded. Run bash mm.sh faces test for a synthetic comparison.")


def face_setup():
    """Restore the standard pinned models, preserving previously configured custom files."""
    if not diagnose_runtime():
        install_vision()
    env = read_settings()
    need_defaults = False
    for key, relative, trusted in MODELS:
        value = env.get(key) or ""
        sha = (env.get(key + "_SHA256") or "").lower()
        if value and sha:
            try:
                if digest(Path(value)) == sha:
                    continue
            except (ValueError, OSError):
                pass
        if ((sha and sha != trusted) or (value and not sha and Path(value).name != Path(relative).name)):
            raise ValueError("Custom face settings need review. Run bash mm.sh faces doctor, then bash mm.sh compare and choose 3.")
        need_defaults = True
    if need_defaults:
        # Do not replace a working custom model when its partner needs recovery.
        for key, _, trusted in MODELS:
            if (env.get(key + "_SHA256") or trusted).lower() != trusted:
                raise ValueError("Custom model pair is incomplete. Use bash mm.sh compare and choose 3.")
            for field in (key, key + "_SHA256"):
                if field in os.environ:
                    raise ValueError("Shell override for " + field + " prevents persistent repair. Unset it first.")
        configure_vision("2")
    else:
        face_doctor()
    print("Run bash mm.sh faces test, then bash mm.sh faces start.")
    print("Restart the web server and queue worker if you changed face settings.")


def install_vision():
    if shutil.which("pkg"):
        print("Installing native Termux OpenCV and NumPy from X11 and main.")
        for args in (
            ["install", "-y", "x11-repo"],
            ["update", "-y"],
            ["install", "-y", "opencv-python", "python-numpy"],
        ):
            subprocess.run(["pkg", *args], check=True)
    elif os.getenv("TERMUX_VERSION") or "com.termux" in os.getenv("PREFIX", ""):
        raise ValueError("Termux pkg is missing from PATH. Reopen a native Termux shell and retry.")
    else:
        subprocess.run([PY, "-m", "pip", "install", "-r", "requirements-face.txt"], check=True)
    if not diagnose_runtime():
        raise ValueError("The application cannot load native face support. Run bash mm.sh faces doctor.")


def pinned_weight(folder, relative, sha):
    dest = folder / Path(relative).name
    if folder.is_symlink():
        raise ValueError("Use a private directory for the model files.")
    if dest.is_symlink():
        raise ValueError("Linked model file detected. Check the private model directory.")
    if dest.exists() and (dest.stat().st_size > 100 * 1024**2 or digest(dest) != sha):
        print("Leaving unexpected file in place. Using a separate verified copy for", dest.name)
        dest = dest.with_name(dest.stem + "-" + sha[:12] + ".onnx")
    # Cache from the user's original Termux face grouper. Never trust an
    # unverified or linked cache entry, and never move or overwrite it.
    cached = Path.home()/".cache/termux-face-grouper"/("yunet.onnx" if "yunet" in relative else "sface.onnx")
    if not dest.exists() and not dest.is_symlink() and cached.is_file() and not cached.is_symlink():
        try:
            if digest(cached) == sha:
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                # Android builds may omit hard links. Close and verify a private
                # copy before renaming it in the same destination directory.
                fd, tmpname = tempfile.mkstemp(prefix=".face-copy-", dir=folder)
                staged = Path(tmpname)
                try:
                    with os.fdopen(fd, "wb") as tmp, cached.open("rb") as stream:
                        shutil.copyfileobj(stream, tmp, length=256 * 1024)
                        tmp.flush()
                        os.fsync(tmp.fileno())
                    if digest(staged) == sha:
                        publish_weight(staged, dest, sha)
                        print("Reused verified local copy of", dest.name)
                finally:
                    staged.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
    try:
        get_weight(dest, relative, sha)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Download failed for {dest.name} (HTTP {exc.code}). Retry bash mm.sh faces setup.") from None
    except (urllib.error.URLError, TimeoutError, http.client.HTTPException):
        raise ValueError("Download interrupted for " + dest.name + ". Check connectivity and retry bash mm.sh faces setup.") from None
    return dest


def compare():
    print("Compare already assigned, opted-in images with a consenting adult model's enrolled references.")
    print("1 Install OpenCV runtime   2 Download and verify OpenCV weights (~39 MB)")
    print("3 Use reviewed local files   4 Disable engine   Enter Back")
    pick = ask("Select action: ")
    if pick == "1":
        if shutil.which("pkg") and not confirm("Enable the Termux X11 repository and install OpenCV and NumPy?"):
            return
        install_vision()
        print("Bindings available. Choose option 2 or 3 next.")
        return
    if pick == "4":
        write_settings({key + s: "" for key, _, _ in MODELS for s in ("", "_SHA256")})
        print("Stored files, consents and enrollments are unchanged. Revoke consent in the CMS if needed.")
        return
    if pick in ("2", "3"):
        configure_vision(pick)


def configure_vision(pick):
    try:
        import cv2

        importlib.import_module("numpy")

        from modelmanager.faces import constructor
        detect = constructor(cv2, "FaceDetectorYN")
        recognize = constructor(cv2, "FaceRecognizerSF")
    except Exception:
        raise ValueError("Compatible OpenCV bindings are missing. Install the runtime first.") from None
    folder = paths()[0] / "mm-face-models"
    updates = {}
    for key, relative, sha in MODELS:
        path = folder / Path(relative).name
        if pick == "2":
            path = pinned_weight(folder, relative, sha)
        else:
            path = Path(ask("Path to " + path.name + " or compatible weight: ")).expanduser().absolute()
            sha = ask("Trusted SHA-256 for this weight: ").lower()
        if digest(path) != sha:
            raise ValueError("SHA-256 mismatch. No settings saved.")
        updates[key] = str(path)
        updates[key + "_SHA256"] = sha
    try:
        detect(updates["MM_FACE_DETECTOR"], "", (320, 320))
        recognize(updates["MM_FACE_RECOGNIZER"], "")
    except (cv2.error, TypeError, ValueError, RuntimeError):
        raise ValueError("OpenCV could not load these models. No settings saved.") from None
    write_settings(updates)
    print("Both digests and model loads passed. No photos processed.")


def legacy_worker():
    data, path = paths()
    if path != data / "imagespider.sqlite3" or read_settings().get("MM_ENABLE_LEGACY", "1") != "1":
        raise ValueError("Enable default SQLite ImageSpider tools first.")
    if not path.is_file():
        raise ValueError("Start the web service before running this worker.")
    from modelmanager import load_environment

    load_environment()
    os.environ["IMAGESPIDER_DATA_DIR"] = str(data)
    lock = os.open(data / "mm-upscale.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ValueError("The managed legacy worker is already active.") from None
    os.set_inheritable(lock, True)
    py = str(BASE / ".venv2/bin/python")
    print(
        "Starting ImageSpider processing. Leave this terminal open. Ctrl+C stops this worker.", flush=True
    )
    os.execv(py, [py, "-m", "app.upscale_worker"])


def legacy():
    if paths()[1] is None:
        raise ValueError("ImageSpider requires the standard SQLite database.")
    print("\n1 Enable ImageSpider    2 Disable ImageSpider      3 Set CMS legacy media roots")
    if read_settings().get("MM_ENABLE_PROVIDER_APIS") == "1":
        print("4 Enable gallery-dl     5 Disable gallery-dl       6 Set local Real-ESRGAN")
    else:
        print("6 Set local Real-ESRGAN")
    print("7 Set remote upscaler   8 Disable remote upscaler  9 Launch separate upscale worker")
    print("New upscale jobs default to offline processing with local AI or Pillow.")
    pick = ask("Select option or press Enter to go back: ")
    if pick == "1":
        if paths()[1] != paths()[0] / "imagespider.sqlite3":
            raise ValueError("The legacy database must match the CMS database.")
        write_settings({"MM_ENABLE_LEGACY": "1"})
    elif pick == "2":
        write_settings({"MM_ENABLE_LEGACY": "0", "MM_ENABLE_LEGACY_SOCIAL": "0"})
    elif pick == "3":
        roots = ask("Absolute paths separated by a colon. A single - restores defaults: ")
        if not roots:
            return
        if roots != "-" and not all(
            Path(s).is_absolute() and Path(s).is_dir() for s in roots.split(os.pathsep)
        ):
            raise ValueError("Use existing absolute directories.")
        write_settings({"MM_LEGACY_MEDIA_ROOTS": "" if roots == "-" else roots})
    elif pick == "4":
        if read_settings().get("MM_ENABLE_PROVIDER_APIS") != "1":
            raise ValueError("Use Integrations → TikTok → Import URLs or Import TikTok posts on a model.")
        if not confirm("Enable the third-party downloader for local authorized use?"):
            return
        subprocess.run([PY, "-m", "pip", "install", "-r", "requirements-legacy-social.txt"], check=True)
        if not shutil.which("gallery-dl"):
            raise ValueError("gallery-dl executable is missing.")
        write_settings({"MM_ENABLE_LEGACY_SOCIAL": "1"})
    elif pick == "5":
        write_settings({"MM_ENABLE_LEGACY_SOCIAL": "0"})
    elif pick == "6":
        value = ask("Absolute executable path or - to resume PATH lookup: ")
        if not value:
            return
        if value != "-" and not (
            Path(value).is_absolute() and Path(value).is_file() and os.access(value, os.X_OK)
        ):
            raise ValueError("Choose an existing executable file.")
        write_settings({"IMAGESPIDER_UPSCALER_BIN": "" if value == "-" else value})
    elif pick == "7":
        print("Choosing hybrid or remote for a job can send the original image to this service.")
        if not confirm("Configure this optional endpoint? Offline remains the default."):
            return
        value = ask("HTTPS endpoint without embedded credentials or query: ")
        parsed = urllib.parse.urlsplit(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.query
            or parsed.fragment
            or " " in value
        ):
            raise ValueError("Use an HTTPS endpoint without credentials, query or fragment.")
        token = secret("Bearer token (hidden, blank clears): ").strip()
        write_settings(
            {"IMAGESPIDER_REMOTE_UPSCALER_URL": value, "IMAGESPIDER_REMOTE_UPSCALER_TOKEN": token}
        )
    elif pick == "8":
        write_settings({"IMAGESPIDER_REMOTE_UPSCALER_URL": "", "IMAGESPIDER_REMOTE_UPSCALER_TOKEN": ""})
    elif pick == "9":
        legacy_worker()


def check():
    from PIL import features

    from modelmanager import VERSION

    data, path = paths()
    cfg = read_settings()
    print(f"Model Manager {VERSION}  •  Python {sys.version.split()[0]}")
    print("Data folder:", data)
    print("Free space: %.2f GiB" % (shutil.disk_usage(data if data.is_dir() else BASE).free / 1024**3))
    print(
        "Media tools:",
        ", ".join(
            f"{item} {'found' if shutil.which(item) else 'missing'}"
            for item in ("ffmpeg", "ffprobe")
        ),
    )
    print("Optional gallery-dl:", "installed" if shutil.which("gallery-dl") else "not installed")
    print("Image support:", ", ".join(name for name in ("jpg", "webp", "zlib") if features.check(name)))
    print("Legacy tools:", "enabled" if path and cfg.get("MM_ENABLE_LEGACY", "1") == "1" else "disabled")
    if path and path.is_file():
        with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            print("SQLite quick check:", db.execute("PRAGMA quick_check").fetchone()[0])
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='mm_settings'").fetchone():
                rows = dict(
                    db.execute(
                        "SELECT key,value FROM mm_settings WHERE key in ('worker_heartbeat','registration_open','setup_complete')"
                    )
                )
                age = time.time() - int(rows.get("worker_heartbeat", 0))
                print(
                    "Setup complete:",
                    rows.get("setup_complete"),
                    " Registration open:",
                    rows.get("registration_open"),
                )
                print(
                    "Queue heartbeat:",
                    f"{max(0, int(age))} seconds ago" if age < 45 else "no recent heartbeat",
                )
    elif path:
        print("SQLite missing. Run full_setup.sh.")
    else:
        print("MariaDB selected. Check worker status in the administrator Settings.")
    checked = 0
    for key, _, _ in MODELS:
        if cfg.get(key):
            try:
                checked += int(digest(Path(cfg[key])) == cfg.get(key + "_SHA256", "").lower())
            except (OSError, ValueError):
                pass
    print(f"Face references • {checked}/2 configured weight files verified")
    endpoint = f"http://127.0.0.1:{port()}"
    print("Checking", endpoint)
    conn = http.client.HTTPConnection("127.0.0.1", port(), timeout=4)
    try:
        conn.request("GET", "/api/v1/health")
        response = conn.getresponse()
        health = json.loads(response.read(4096))
        if (
            response.status != 200
            or not isinstance(health, dict)
            or health.get("status") != "ok"
            or health.get("version") != VERSION
            or health.get("upload_retries") is not True
        ):
            print("Unexpected web service or different version. Verify the port.")
        else:
            print("Web and database reachable. Upload retry support is active.")
    except (OSError, ValueError, http.client.HTTPException):
        print("No usable reply. Start the web server or check the port printed at startup.")
    finally:
        conn.close()
    providers()


def menu():
    while True:
        print(f"""
  {STAMP}    •    http://127.0.0.1:{port()}
  Enter   Start web + CMS worker        1   System checks
      2   Integrations (no key needed)  3   Face comparison
      4   Legacy tools and upscaling    5   Background and boot
      6   Administrator and setup       7   Change local port
      8   Back up SQLite                9   Import legacy index
      f   Automatic face checks
      d   Private demo data             q   Quit
  See FULL-SETUP.md and FEATURES.md for all options.
""")
        choice = ask("Select an option [Enter starts the server]: ").lower()
        try:
            if choice == "q":
                return
            if choice == "":
                os.execvp("bash", ["bash", "mm.sh", "start"])
            elif choice == "1":
                local("check")
            elif choice == "2":
                provider_menu()
            elif choice == "3":
                compare()
            elif choice == "f":
                print("Compare enrolled, opted-in photos in the background. No automatic identification.")
                print("setup installs OpenCV and downloads verified weights if needed (about 39 MB).")
                option = ask("setup, start, stop, restart, once, logs, boot-on, boot-off or status [status]: ") or "status"
                if option in ("setup", "start", "stop", "restart", "once", "logs", "boot-on", "boot-off", "status"):
                    subprocess.run(["bash", "mm.sh", "faces", option], check=True)
            elif choice == "4":
                legacy()
            elif choice == "5":
                action = ask("Enter enable, disable, start, status or stop [status]: ") or "status"
                subprocess.run([PY, "mm_boot.py", action], check=True)
            elif choice == "6":
                option = ask(
                    "1 Show pending setup token   2 Create an administrator   3 Reset password   Enter Back: "
                )
                if option == "1":
                    cli("init")
                elif option == "2" and confirm("Create a full administrator on this installation?"):
                    cli("create-admin")
                elif option == "3":
                    cli("reset-password", ask("Existing username: "))
            elif choice == "7":
                value = ask("Local port [Enter keeps current]: ")
                if not value:
                    continue
                if not re.fullmatch(r"\d{1,5}", value) or not 1024 <= int(value) <= 65535:
                    raise ValueError("Choose a port between 1024 and 65535.")
                write_settings({"MM_PORT": str(int(value))})
            elif choice == "8":
                snapshot(*paths())
            elif choice == "9" and confirm(
                "Privately reference the whole legacy index for the first active administrator?"
            ):
                cli("import-legacy")
            elif choice == "d" and confirm("Add a private fictional model, four images and an album?"):
                cli("seed-demo")
        except subprocess.CalledProcessError:
            print("Action failed. Check the message above.")
        except (ValueError, OSError, sqlite3.Error) as exc:
            print("Action failed.", str(exc) if type(exc) is ValueError else type(exc).__name__)


def main():
    os.umask(0o077)
    os.chdir(BASE)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("prepare")
    source = init.add_mutually_exclusive_group()
    source.add_argument("--from", dest="old")
    source.add_argument("--defaults", action="store_true")
    sub.add_parser("configure").add_argument("provider")
    actions = {
        "check": check,
        "menu": menu,
        "compare": compare,
        "face-setup": face_setup,
        "face-doctor": face_doctor,
        "providers": providers,
        "legacy-worker": legacy_worker,
        "snapshot": lambda: snapshot(*paths()),
    }
    for name in actions:
        sub.add_parser(name)
    args = p.parse_args()
    if args.action == "prepare":
        prepare(args)
    elif args.action == "configure":
        configure_provider(args.provider)
    else:
        actions[args.action]()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nSetup stopped. Reopen with bash mm.sh menu.")
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode or 1)
    except (OSError, sqlite3.Error) as exc:
        sys.exit(f"{type(exc).__name__} during setup. Check paths, access, connection and free space.")
    except ValueError as exc:
        sys.exit(str(exc) if type(exc) is ValueError else "Invalid input. Check .env and settings.")
