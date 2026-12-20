"""Real socket/process checks for the Termux web-and-worker launcher."""
from __future__ import annotations

from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

import pytest


ROOT = Path(__file__).resolve().parents[1]


def isolated_environment(tmp_path, port):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("MM_", "IMAGESPIDER_"))}
    env.update(MM_DATA_DIR=str(tmp_path / "data"),
               IMAGESPIDER_DATA_DIR=str(tmp_path / "data"),
               MM_ENABLE_LEGACY="0", MM_HOST="127.0.0.1", MM_PORT=str(port),
               PYTHONUNBUFFERED="1", PYTHONPATH=str(ROOT))
    return env


@contextmanager
def occupied_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        yield listener.getsockname()[1]


def unused_port():
    with occupied_port() as port:
        return port


def wait_until(predicate, process, log, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        if process.poll() is not None:
            pytest.fail(f"Process exited before readiness ({process.returncode}):\n{log.read_text()}")
        time.sleep(0.05)
    pytest.fail(f"Process did not become ready:\n{log.read_text()}")


def healthy(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=0.5) as response:
            return response.status == 200 and json.load(response)["status"] == "ok"
    except (OSError, URLError):
        return False


@contextmanager
def running(command, tmp_path, env, cwd=ROOT):
    log = tmp_path / "process.log"
    with log.open("w") as output:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=output,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        try:
            yield process, log
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5)
            # Failure cleanup targets only this test's dedicated process group.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def launcher_project(tmp_path):
    project = tmp_path / "launcher"
    interpreter = project / ".venv" / "bin" / "python"
    interpreter.parent.mkdir(parents=True)
    invocations = tmp_path / "invocations.log"
    # Use the real test interpreter with its virtual environment, while recording
    # whether the shell launched a worker at all (including a quiet/failed worker).
    interpreter.write_text("#!/usr/bin/env bash\n"
                           f"printf '%s\\n' \"$*\" >> {shlex.quote(str(invocations))}\n"
                           f"exec {shlex.quote(sys.executable)} \"$@\"\n")
    interpreter.chmod(0o700)
    shutil.copy2(ROOT / "start_v1.sh", project / "start_v1.sh")
    return project, invocations


def test_occupied_port_reports_conflict_without_initializing_database(tmp_path):
    with occupied_port() as port:
        result = subprocess.run([sys.executable, "-m", "modelmanager", "serve"],
                                cwd=ROOT, env=isolated_environment(tmp_path, port),
                                capture_output=True, text=True, timeout=15)
        assert result.returncode == 1
        assert "already in use" in result.stderr.lower()
        assert "Traceback" not in result.stderr
        assert "Model Manager" not in result.stdout
        assert not (tmp_path / "data" / "imagespider.sqlite3").exists()
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            pass  # The unrelated listener remains available.


@pytest.mark.parametrize("port", ["0", "65536", "-1", "invalid"])
def test_invalid_configured_port_fails_before_database_work(tmp_path, port):
    result = subprocess.run([sys.executable, "-m", "modelmanager", "serve"],
                            cwd=ROOT, env=isolated_environment(tmp_path, port),
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 1
    assert "port" in result.stderr.lower()
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "data" / "imagespider.sqlite3").exists()


def test_init_directs_admin_to_actual_startup_url(tmp_path):
    result = subprocess.run([sys.executable, "-m", "modelmanager", "init"],
                            cwd=ROOT, env=isolated_environment(tmp_path, 9876),
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0
    assert "URL printed at web startup" in result.stdout
    assert "127.0.0.1:8765" not in result.stdout
    assert "One-time setup token" in result.stdout


def test_cli_port_override_has_private_readiness_and_real_http(tmp_path):
    port = unused_port()
    marker = tmp_path / "ready"
    with occupied_port() as configured_port:
        command = [sys.executable, "-m", "modelmanager", "serve", "--port", str(port),
                   "--ready-file", str(marker)]
        with running(command, tmp_path, isolated_environment(tmp_path, configured_port)) as (process, log):
            wait_until(lambda: marker.exists() and healthy(port), process, log)
            assert marker.stat().st_mode & 0o777 == 0o600
            assert f"http://127.0.0.1:{port}" in log.read_text()
            process.terminate()
            process.wait(timeout=10)
            assert not healthy(port)
            with socket.create_connection(("127.0.0.1", configured_port), timeout=1):
                pass


def test_existing_readiness_file_is_never_overwritten(tmp_path):
    marker = tmp_path / "ready"
    marker.write_text("existing file must survive")
    result = subprocess.run([sys.executable, "-m", "modelmanager", "serve", "--ready-file", str(marker)],
                            cwd=ROOT, env=isolated_environment(tmp_path, unused_port()),
                            capture_output=True, text=True, timeout=15)
    assert result.returncode != 0
    assert marker.read_text() == "existing file must survive"
    assert "Model Manager" not in result.stdout


@pytest.mark.skipif(os.name != "posix", reason="The Termux launcher requires Bash/POSIX")
def test_launcher_does_not_start_worker_after_bind_failure(tmp_path):
    project, invocations = launcher_project(tmp_path)
    with occupied_port() as port:
        with running(["bash", "start_v1.sh"], tmp_path,
                     isolated_environment(tmp_path, port), cwd=project) as (process, log):
            process.wait(timeout=15)
            assert process.returncode != 0
            assert "already in use" in log.read_text().lower()
            assert "-m modelmanager worker" not in invocations.read_text()
            assert not (tmp_path / "data" / "imagespider.sqlite3").exists()
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass


@pytest.mark.skipif(os.name != "posix", reason="The Termux launcher requires Bash/POSIX")
@pytest.mark.parametrize("pass_port_argument", [False, True])
@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGINT], ids=["sigterm", "ctrl_c"])
def test_launcher_starts_both_services_and_stops_its_process_group(tmp_path, pass_port_argument, stop_signal):
    project, invocations = launcher_project(tmp_path)
    port = unused_port()
    with occupied_port() as unrelated_port:
        configured_port = unrelated_port if pass_port_argument else port
        command = ["bash", "start_v1.sh"]
        if pass_port_argument:
            command.extend(["--port", str(port)])
        with running(command, tmp_path, isolated_environment(tmp_path, configured_port),
                     cwd=project) as (process, log):
            wait_until(lambda: healthy(port) and "Worker ready" in log.read_text(), process, log)
            calls = [line for line in invocations.read_text().splitlines()
                     if line.startswith("-m modelmanager ")]
            assert calls[0].startswith("-m modelmanager serve")
            assert calls[1] == "-m modelmanager worker"
            process.send_signal(stop_signal)
            process.wait(timeout=10)
            assert not healthy(port)
            with pytest.raises(ProcessLookupError):
                os.killpg(process.pid, 0)
            with socket.create_connection(("127.0.0.1", unrelated_port), timeout=1):
                pass


@contextmanager
def occupied_pair():
    """Keep two adjacent real listeners open with the next port initially free."""
    for _ in range(30):
        with occupied_port() as first, socket.socket() as second:
            if first > 65532:
                continue
            try:
                second.bind(("127.0.0.1", first + 1))
                second.listen()
                with socket.socket() as probe:
                    probe.bind(("127.0.0.1", first + 2))
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    continue
                raise
            yield first
            return
    pytest.fail("Could not allocate three consecutive loopback ports")


@pytest.mark.skipif(os.name != "posix", reason="The Termux launcher requires Bash/POSIX")
def test_auto_port_skips_busy_pair_and_blocks_duplicate_launcher(tmp_path):
    project, invocations = launcher_project(tmp_path)
    with occupied_pair() as first:
        selected = first + 2
        env = isolated_environment(tmp_path, first)
        env["TMPDIR"] = str(tmp_path)
        command = ["bash", "start_v1.sh", "--auto-port"]
        with running(command, tmp_path, env, cwd=project) as (process, log):
            wait_until(lambda: "Worker ready" in log.read_text() and healthy(selected), process, log)
            assert f"http://127.0.0.1:{selected}" in log.read_text()
            assert f"http://127.0.0.1:{first}" not in log.read_text()
            marker, = tmp_path.glob("modelmanager-start-*/web-ready.json")
            assert json.loads(marker.read_text())["port"] == selected

            second_run = tmp_path / "second-run"
            second_run.mkdir()
            with running(command, second_run, env, cwd=project) as (duplicate, second_log):
                duplicate.wait(timeout=15)
                assert duplicate.returncode != 0
                assert "already running for this data directory" in second_log.read_text()
            assert invocations.read_text().count("-m modelmanager worker") == 1
            assert healthy(selected)
        assert not marker.exists()
        assert not healthy(selected)
        for port in (first, first + 1):
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass

        # The lock must disappear on shutdown, and an explicit free port wins.
        with running([*command, "--port", str(selected)], tmp_path, env, cwd=project) as (process, log):
            wait_until(lambda: "Worker ready" in log.read_text() and healthy(selected), process, log)
            assert "for this launch only" not in log.read_text()


@pytest.mark.parametrize("first,reason,count", [
    (8765, errno.EADDRINUSE, 10),
    (65534, errno.EADDRINUSE, 2),
    (8765, errno.EACCES, 1),
])
def test_auto_port_attempts_are_bounded_and_clean_partial_binds(monkeypatch, first, reason, count):
    import waitress
    from modelmanager.cli import _reserve_server

    attempts = []
    sockets = []

    def fail_bind(app, map, **options):
        assert not map
        assert options["host"] == "127.0.0.1"
        attempts.append(options["port"])
        listener = socket.socket()
        sockets.append(listener)
        map[listener.fileno()] = listener
        raise OSError(reason, os.strerror(reason))

    monkeypatch.setattr(waitress, "create_server", fail_bind)
    message = "already in use" if reason == errno.EADDRINUSE else "Cannot bind"
    with pytest.raises(RuntimeError, match=message):
        _reserve_server(None, {}, {"host": "127.0.0.1", "port": first}, True)
    assert attempts == list(range(first, first + count))
    assert all(listener.fileno() == -1 for listener in sockets)


@pytest.mark.skipif(os.name != "posix", reason="The Termux launcher requires Bash/POSIX")
def test_direct_upload_survives_worker_exit(tmp_path):
    """A queue failure must not tear down an active web upload session."""
    import io
    import secrets
    import httpx
    from PIL import Image

    project, _ = launcher_project(tmp_path)
    port = unused_port()
    wrapper = project / ".venv/bin/python"
    wrapper.write_text(wrapper.read_text().replace(
        "exec ", 'if [[ "$*" == "-m modelmanager worker" ]]; then echo "$$" > worker.pid; fi\nexec '))
    with running(["bash", "start_v1.sh"], tmp_path, isolated_environment(tmp_path, port),
                 cwd=project) as (process, log):
        wait_until(lambda: healthy(port) and "Worker ready" in log.read_text(), process, log)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1/", trust_env=False) as client:
            token = (tmp_path / "data/setup-token.txt").read_text().strip()
            session = client.get("session").json()
            setup = client.post("setup", headers={"X-CSRF-Token": session["csrf"]},
                                json={"token": token, "username": "upload_admin", "password": secrets.token_hex(16)})
            assert setup.status_code == 201
            worker = int((project / "worker.pid").read_text())
            assert os.getpgid(worker) == process.pid
            os.kill(worker, signal.SIGKILL)
            wait_until(lambda: "worker stopped" in log.read_text().lower(), process, log)
            assert healthy(port)
            stream = io.BytesIO()
            Image.new("RGB", (12, 16), "blue").save(stream, "JPEG")
            upload = client.post("media/upload", headers={"X-CSRF-Token": setup.json()["csrf"],
                                "X-Upload-ID": "b" * 32}, data={"rights_confirmed": "1"},
                                files={"file": ("test.jpg", stream.getvalue(), "image/jpeg")})
            assert upload.status_code == 201 and upload.json()["title"] == "test.jpg"
        process.send_signal(signal.SIGINT)
        process.wait(timeout=10)
        assert not healthy(port)
