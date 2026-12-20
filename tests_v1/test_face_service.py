"""Exercise the real launcher in isolated Termux-style homes with a stub service."""
import os
from pathlib import Path
import select
import shlex
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
STUB = """
import logging
import os
from pathlib import Path

class SetupError(RuntimeError):
    pass

def serve(stop, ready, once=False):
    mode = os.getenv("STUB_MODE")
    if mode == "reject":
        raise SetupError("Finish admin setup first.")
    if mode == "private":
        raise ValueError("never print private_data")
    with Path("launches").open("a") as trace:
        print(os.getpid(), file=trace)
    ready()
    if mode == "large":
        for _ in range(800):
            logging.getLogger(__name__).info("test record " + "x" * 1024)
    if not once:
        stop.wait(60)
    Path("finished").write_text("once" if once else "stopped")
"""


@pytest.fixture
def service(tmp_path):
    workspace = tmp_path / "app with space"
    workspace.mkdir()
    for name in ("mm_faces.py", "mm.sh"):
        shutil.copy(ROOT / name, workspace)
    launcher = workspace / ".venv/bin/python"
    launcher.parent.mkdir(parents=True)
    launcher.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
    launcher.chmod(0o700)
    module = workspace / "modelmanager"
    module.mkdir()
    (module / "__init__.py").touch()
    (module / "face_daemon.py").write_text(STUB)
    data = tmp_path / "data"
    data.mkdir()
    (workspace / ".env").write_text(f"MM_DATA_DIR='{data}'\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MM_", "IMAGESPIDER_", "STUB_MODE"))}
    env["HOME"] = str(tmp_path)

    def command(action, *, success=True, mode="normal"):
        result = subprocess.run(["bash", "mm.sh", "faces", action], env={**env, "STUB_MODE": mode},
                                cwd=workspace, text=True, capture_output=True, timeout=15)
        output = result.stdout + result.stderr
        assert (result.returncode == 0) == success, output
        return output

    yield command, workspace, data / ".mm-faces"
    if (data / ".mm-faces/state").is_file():
        command("stop")


def test_detach_lock_restart_and_stop(service):
    call, app, folder = service
    assert "stopped" in call("status")
    assert "ready" in call("start")
    assert "running" in call("status")
    assert "already active" in call("start")
    assert "already active" in call("once", success=False)
    assert len((app / "launches").read_text().splitlines()) == 1
    previous = (folder / "state").read_text().split()[0]
    assert "ready" in call("restart")
    assert previous != (folder / "state").read_text().split()[0]
    assert len((app / "launches").read_text().splitlines()) == 2
    assert "stopped" in call("stop")
    assert "stopped" in call("stop")
    assert (app / "finished").read_text() == "stopped"
    assert "ready" in call("logs")
    assert folder.stat().st_mode & 0o777 == 0o700
    assert (folder / "service.log").stat().st_mode & 0o777 == 0o600


def test_stale_marker_and_one_shot(service):
    call, app, folder = service
    assert "No face service log" in call("logs")
    (folder / "state").write_text("a" * 32 + " running")
    assert "stopped" in call("status")
    assert "stopped" in call("stop")
    assert "ready" in call("once")
    assert (app / "finished").read_text() == "once"
    assert not (folder / "state").exists()
    assert "stopped" in call("status")


def test_start_waits_for_setup_and_sanitizes_errors(service):
    call, app, _ = service
    assert "Finish admin setup" in call("start", success=False, mode="reject")
    assert "stopped" in call("status")
    result = call("start", success=False, mode="private")
    assert "ValueError" in result
    assert "private_data" not in result + call("logs")
    assert not (app / "launches").exists()


def test_boot_entry_does_not_touch_other_launchers(service, tmp_path):
    call, app, _ = service
    directory = tmp_path / ".termux/boot"
    directory.mkdir(parents=True)
    web = directory / "20-modelmanager"
    web.write_text("unrelated")
    face = directory / "30-modelmanager-faces"
    assert "enabled" in call("boot-on")
    assert "enabled" in call("boot-on")
    assert "bash mm.sh faces start" in face.read_text()
    assert shlex.quote(str(app)) in face.read_text()
    assert face.stat().st_mode & 0o777 == 0o700
    assert "disabled" in call("boot-off")
    assert not face.exists()
    face.symlink_to(web)
    assert "Refusing" in call("boot-on", success=False)
    assert "Refusing" in call("boot-off", success=False)
    assert web.read_text() == "unrelated"
    assert not (app / "launches").exists()


def test_logs_rotate_and_reject_links(service):
    call, app, folder = service
    call("once", mode="large")
    logs = list(folder.glob("service.log*"))
    assert len(logs) == 3
    assert all(log.stat().st_size <= 256 * 1024 for log in logs)
    assert len(call("logs").splitlines()) <= 40
    (folder / "service.log").unlink()
    (folder / "service.log").symlink_to(app / "finished")
    assert "Refusing" in call("start", success=False)
    assert (app / "finished").read_text() == "once"


def test_setup_dispatch(service):
    call, app, _ = service
    (app / "mm_setup.py").write_text("import sys\nprint(sys.argv[1])\n")
    assert call("setup").strip() == "face-setup"
    assert not (app / "launches").exists()


def test_foreground_run_responds_to_sigterm(service):
    call, app, folder = service
    env = {**os.environ, "MM_DATA_DIR": str(folder.parent), "STUB_MODE": "normal"}
    worker = subprocess.Popen(["bash", "mm.sh", "faces", "run"], cwd=app, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        assert select.select([worker.stdout], [], [], 10)[0]
        assert "ready" in worker.stdout.readline()
        assert "running" in call("status")
        worker.terminate()
        output, _ = worker.communicate(timeout=10)
        assert worker.returncode == 0, output
        assert "stopped" in call("status")
        assert (app / "finished").read_text() == "stopped"
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()
