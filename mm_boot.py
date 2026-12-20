"""Optional Termux:Boot and background control for this installation."""

import argparse
import fcntl
import os
import shlex
import signal
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUN = ROOT / ".mm-background"
LOG = RUN / "server.log"
BOOT = Path.home() / ".termux/boot/20-modelmanager"
OLD = BOOT.with_name("10-imagespider")
SCRIPT = (
    "#!/data/data/com.termux/files/usr/bin/bash\n"
    "umask 077\ncd " + shlex.quote(str(ROOT)) + " || exit 1\n"
    "exec .venv/bin/python mm_boot.py start\n"
).encode()


def boot_state():
    if not os.path.lexists(BOOT):
        return "disabled"
    if BOOT.is_symlink() or not BOOT.is_file() or BOOT.stat().st_size != len(SCRIPT):
        return "different file"
    return "enabled" if BOOT.read_bytes() == SCRIPT else "different file"


def identity(pid):
    """Session leader, app directory, command and kernel start ticks must agree."""
    proc = Path("/proc") / str(pid)
    try:
        fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z" or int(fields[3]) != pid or proc.stat().st_uid != os.getuid():
            return None
        args = (proc / "cmdline").read_bytes().split(b"\0")
        if (
            len(args) < 4
            or Path(os.fsdecode(args[0])).name != "bash"
            or (proc / "cwd").resolve(strict=True) != ROOT
            or (ROOT / os.fsdecode(args[1])).resolve() != ROOT / "start_v1.sh"
            or args[2:4] != [b"--host", b"127.0.0.1"]
        ):
            return None
        return f"{pid} {fields[19]}"
    except (FileNotFoundError, ProcessLookupError):
        return None


def launch(state):
    with LOG.open("ab") as log:
        os.fchmod(log.fileno(), 0o600)
        child = subprocess.Popen(
            ["bash", "mm.sh", "start"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    try:
        for _ in range(100):
            if child.poll() is not None:
                raise SystemExit(f"Launch failed. Check {LOG}")
            tag = identity(child.pid)
            if tag:
                state.seek(0)
                state.truncate()
                state.write(tag)
                state.flush()
                break
            time.sleep(0.1)
        else:
            raise SystemExit("Cannot verify this launcher. Use bash mm.sh start in the foreground.")
    except BaseException:
        if child.poll() is None:
            child.terminate()
        raise
    time.sleep(2)
    if child.poll() is not None:
        state.truncate(0)
        raise SystemExit(f"Launcher exited. Check {LOG}")
    print(f"Background launcher started. Check the server address in {LOG}")


def run(action, state):
    boot = boot_state()
    if os.path.lexists(OLD):
        print(f"Existing ImageSpider boot entry at {OLD}. Check it for conflicts.")
        if action in ("enable", "start"):
            raise SystemExit("Resolve the older boot entry first. No services changed.")
    if action in ("enable", "disable"):
        if boot == "different file" or BOOT.parent.is_symlink():
            raise SystemExit(f"Refusing to change another boot configuration at {BOOT}")
        if action == "enable" and boot == "disabled":
            BOOT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with BOOT.open("xb") as handle:
                handle.write(SCRIPT)
                os.fchmod(handle.fileno(), 0o700)
        if action == "disable" and boot == "enabled":
            BOOT.unlink()
        print(f"Boot entry {boot_state()}. Running services are unchanged.")
        return
    state.seek(0)
    tag = state.read().strip()
    pid = int(tag.split()[0]) if tag else 0
    alive = pid > 1 and identity(pid) == tag
    if action == "status":
        print(f"Boot entry {boot}. Managed launcher {'running' if alive else 'not running'}.")
        print(f"Private log at {LOG}")
    elif action == "start":
        if boot == "different file":
            raise SystemExit(f"Check the other boot entry at {BOOT} first.")
        if alive:
            print("Managed launcher already running.")
        else:
            launch(state)
    elif not alive:
        print("No verified managed launcher. No signal sent.")
    else:
        os.kill(pid, signal.SIGTERM)
        for _ in range(150):
            if identity(pid) != tag:
                state.truncate(0)
                print("Managed launcher stopped.")
                return
            time.sleep(0.1)
        raise SystemExit("Shutdown is still pending. Check status again after active jobs finish.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "disable", "start", "status", "stop"))
    action = parser.parse_args().action
    try:
        RUN.mkdir(mode=0o700, exist_ok=True)
        if RUN.is_symlink() or LOG.is_symlink() or (RUN / "launcher.pid").is_symlink():
            raise SystemExit("Refusing linked background control files.")
        RUN.chmod(0o700)
        with (RUN / "launcher.pid").open("a+") as state:
            fcntl.flock(state, fcntl.LOCK_EX)
            run(action, state)
    except (OSError, ValueError):
        raise SystemExit(
            "Cannot access or verify the private launcher state. Check permissions and status."
        ) from None
