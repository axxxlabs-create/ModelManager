"""Control the optional local face comparison service independently of the Web UI."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import select
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
BOOT = Path.home() / ".termux/boot/30-modelmanager-faces"
SCRIPT = (
    "#!/data/data/com.termux/files/usr/bin/bash\n"
    "umask 077\ncd " + shlex.quote(str(ROOT)) + " || exit 1\n"
    "exec bash mm.sh faces start\n"
).encode()
LOG = logging.getLogger("modelmanager.face_daemon")
READY = "Face service ready."


class ControlError(Exception):
    """Safe operator-facing message."""


def boot_state():
    if BOOT.parent.is_symlink() or BOOT.parent.parent.is_symlink() or BOOT.is_symlink():
        return "conflict"
    if not BOOT.exists():
        return "disabled"
    if not BOOT.is_file() or BOOT.stat().st_size != len(SCRIPT) or BOOT.read_bytes() != SCRIPT:
        return "conflict"
    return "enabled"


def boot(enable):
    state = boot_state()
    if state == "conflict":
        raise ControlError(f"Refusing to change a different boot entry or symlink at {BOOT}.")
    if enable and state == "disabled":
        BOOT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with BOOT.open("xb") as handle:
            handle.write(SCRIPT)
            os.fchmod(handle.fileno(), 0o700)
    if not enable and state == "enabled":
        BOOT.unlink()
    print(f"Face service boot entry {boot_state()}. Running services unchanged.")


def private_directory():
    load_dotenv(ROOT / ".env", override=False)
    data = Path(os.getenv("MM_DATA_DIR") or os.getenv("IMAGESPIDER_DATA_DIR")
                or Path.home() / ".imagespider").expanduser()
    if not data.is_absolute() or str(data.resolve()).startswith(("/sdcard/", "/storage/")):
        raise ControlError("Set MM_DATA_DIR to an absolute path in private storage.")
    if not data.is_dir():
        raise ControlError("Model Manager data directory missing. Check .env and run full setup first.")
    folder = data.resolve() / ".mm-faces"
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise ControlError("Refusing a linked or unowned face service directory.")
    folder.chmod(0o700)
    for name in ("state", "next", "service.log", "service.log.1", "service.log.2"):
        try:
            item = (folder / name).lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_uid != os.getuid():
            raise ControlError("Refusing a linked or unsafe face service file.")
    return folder


@contextmanager
def lock(folder, *, probe=False):
    """A kernel-owned lock survives a detached launch and clears on a crash."""
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            mode = fcntl.LOCK_SH if probe else fcntl.LOCK_EX
            fcntl.flock(fd, mode | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(fd)


def active(folder):
    with lock(folder, probe=True) as free:
        if free:
            return None
        try:
            with (folder / "state").open() as state:
                token, phase = state.read(128).split()
            if len(token) == 32 and token.isalnum() and phase in ("starting", "running"):
                return token, phase
        except (FileNotFoundError, ValueError):
            pass
        return "", "starting or stopping"


def stop_service(folder):
    current = active(folder)
    if not current:
        print("Face service already stopped.")
        return
    # A per-run request cannot stop a subsequent launch or signal a recycled PID.
    token = current[0]
    if not token:
        raise ControlError("Service state is changing. Check status again shortly.")
    request = folder / ("stop-" + token)
    try:
        request.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass  # Another controller already requested shutdown.
    for _ in range(300):
        state = active(folder)
        if not state or (state[0] and state[0] != token):
            request.unlink(missing_ok=True)
            print("Face service stopped.")
            return
        time.sleep(0.1)
    raise ControlError("Stop requested. Check status after the current image finishes.")


def run(folder, once, reply, foreground):
    with lock(folder) as free:
        if not free:
            raise ControlError("Face service already active for this data directory.")
        handler = RotatingFileHandler(folder / "service.log", maxBytes=256*1024, backupCount=2, encoding="utf-8")
        os.fchmod(handler.stream.fileno(), 0o600)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        LOG.setLevel(logging.INFO)
        LOG.propagate = False
        LOG.addHandler(handler)
        token = secrets.token_hex(16)
        stop = threading.Event()
        request = folder / ("stop-" + token)
        terminating = False

        def mark(phase):
            (folder / "next").write_text(token + " " + phase)
            (folder / "next").replace(folder / "state")

        def halt(*_):
            nonlocal terminating
            terminating = True

        def watch():
            while not stop.wait(0.5):
                if terminating or request.exists():
                    stop.set()

        def ready():
            if terminating or request.exists():
                raise ControlError("Startup cancelled.")
            mark("running")
            LOG.info(READY)
            reply(READY)
            if foreground:
                stream = logging.StreamHandler(sys.stdout)
                stream.addFilter(lambda event: event.levelno < logging.ERROR)
                LOG.addHandler(stream)

        signal.signal(signal.SIGTERM, halt)
        signal.signal(signal.SIGINT, halt)
        mark("starting")
        threading.Thread(target=watch, daemon=True).start()
        try:
            from modelmanager.face_daemon import SetupError, serve
            try:
                serve(stop, ready, once=once)
            except SetupError as exc:
                raise ControlError(str(exc)) from None
            LOG.info("Face service stopped.")
        finally:
            stop.set()
            (folder / "state").unlink(missing_ok=True)
            request.unlink(missing_ok=True)


def start(folder):
    if active(folder):
        print("Face service already active. Use bash mm.sh faces status.")
        return
    # Readiness is sent solely by our child after DB and engine checks.
    read_fd, write_fd = os.pipe()
    try:
        try:
            child = subprocess.Popen(
                [sys.executable, str(ROOT / "mm_faces.py"), "run", "--notify-fd", str(write_fd)],
                cwd=ROOT, pass_fds=(write_fd,), start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        finally:
            os.close(write_fd)
        try:
            if not select.select([read_fd], [], [], 90)[0]:
                raise ControlError("Face service startup timed out. Check configuration and logs.")
            response = os.read(read_fd, 4096).decode("utf-8", "replace")
            if response != READY or child.poll() is not None:
                raise ControlError(response if response and response != READY else
                                   "Startup failed. Check bash mm.sh faces logs or try bash mm.sh faces run.")
        except BaseException:
            # Only our own unreaped child can be terminated here.
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            raise
        print(READY)
    finally:
        os.close(read_fd)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, epilog="Install dependencies and weights with bash mm.sh faces setup.")
    parser.add_argument("action", nargs="?", default="status", choices=(
        "start", "stop", "status", "restart", "once", "run", "logs", "boot-on", "boot-off"))
    parser.add_argument("--notify-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    notify = args.notify_fd

    def reply(message, error=False):
        nonlocal notify
        if notify is None:
            print(message, file=sys.stderr if error else sys.stdout, flush=True)
        else:
            fd, notify = notify, None
            try:
                os.write(fd, message.encode()[:2048])
            finally:
                os.close(fd)

    action = args.action
    try:
        if action in ("boot-on", "boot-off"):
            return boot(action == "boot-on")
        folder = private_directory()
        if action in ("stop", "restart"):
            stop_service(folder)
        if action in ("start", "restart"):
            start(folder)
        elif action in ("run", "once"):
            run(folder, action == "once", reply, foreground=notify is None)
        elif action == "status":
            state = active(folder)
            print(f"Face service {state[1] if state else 'stopped'}. Boot entry {boot_state()}.")
        elif action == "logs":
            log = folder / "service.log"
            if not log.exists():
                print("No face service log yet.")
            else:
                with log.open("rb") as stream:
                    stream.seek(max(0, os.fstat(stream.fileno()).st_size - 256*1024))
                    print("\n".join(stream.read().decode(errors="replace").splitlines()[-40:]))
    except Exception as exc:
        message = str(exc) if isinstance(exc, ControlError) else (
            f"Face service failed ({type(exc).__name__}). Check private storage, database and face setup.")
        if LOG.handlers:
            LOG.error("%s", message)
        reply(message, error=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
