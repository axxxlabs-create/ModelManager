"""Local end-to-end diagnostic. Uses an isolated synthetic catalog and no user photos."""
from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modelmanager import create_app, load_environment


def test(folder):
    # Only load configured paths for the verified networks. Isolate all data,
    # credentials, sessions, service locks and the temporary setup account.
    load_environment()
    weights = {key: value for key, value in os.environ.items()
               if key.startswith(("MM_FACE_DETECTOR", "MM_FACE_RECOGNIZER"))}
    for key in list(os.environ):
        if key.startswith(("MM_", "IMAGESPIDER_")):
            del os.environ[key]
    database = "sqlite:///" + str(folder / "imagespider.sqlite3")
    os.environ.update(weights, MM_DATA_DIR=str(folder), IMAGESPIDER_DATA_DIR=str(folder),
                      MM_DATABASE_URL=database, MM_FACE_INTERVAL="5", MM_ENABLE_LEGACY="0",
                      MM_SECRET_KEY=secrets.token_hex(32), MM_COOKIE_SECURE="0", MM_TRUST_PROXY="0")
    app = create_app({"TESTING": True, "DATA_DIR": str(folder), "DATABASE_URL": database,
                      "INCLUDE_LEGACY": False, "IMPORT_LEGACY_ACCOUNTS": False})
    client = app.test_client()

    def request(path, method="GET", **kwargs):
        token = client.get("/api/v1/session").json["csrf"]
        response = client.open("/api/v1" + path, method=method, headers={"X-CSRF-Token": token}, **kwargs)
        if not 200 <= response.status_code < 300:
            raise RuntimeError("Diagnostic request failed at " + path + ". " +
                               (response.get_json(silent=True) or {}).get("error", "Check the runtime."))
        return response.json

    def service(command):
        response = subprocess.run([sys.executable, str(ROOT / "mm_faces.py"), command], cwd=ROOT,
                                  text=True, capture_output=True, timeout=100)
        if response.returncode:
            raise RuntimeError("Diagnostic worker could not " + command + ". " + response.stderr.strip())

    def send(image):
        stream = BytesIO()
        image.save(stream, format="PNG")
        stream.seek(0)
        return request("/media/upload", "POST", data={"file": (stream, "fixture.png"), "model_id": str(mid),
                           "rights_confirmed": "1", "biometric_consent": "1"})["id"]

    request("/setup", "POST", json={"token": (folder / "setup-token.txt").read_text().strip(),
                        "username": "diagnostic", "password": secrets.token_urlsafe(24)})
    mid = request("/models", "POST", json={"name": "Synthetic pattern", "consent_status": "granted",
                  "consent_note": "Synthetic fixture, no human subjects", "adult_confirmed": True,
                  "biometric_consent": True})["id"]
    with Image.open(ROOT / "tests_v1/fixtures/face-pattern.png") as pattern:
        reference = send(pattern)
        request(f"/models/{mid}/face-enroll", "POST",
                json={"media_id": reference, "consent_note": "Synthetic data"})
        smaller = pattern.resize((280, 280), Image.Resampling.LANCZOS)
    print("PASS  Verified model files and enrolled a synthetic reference.", flush=True)
    try:
        service("start")
        target = send(smaller)
        blank = send(Image.new("RGB", (192, 192), (91, 120, 180)))
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            info = request("/face-daemon")
            if info["running"] and info["compared"] == info["review"] == 1:
                break
            time.sleep(.5)
        else:
            raise RuntimeError("The synthetic comparison and review did not finish within 45 seconds.")
        score = request(f"/media/{target}")["face_score"]
        if score is None or score < .363 or request(f"/media/{blank}")["face_score"] is not None:
            raise RuntimeError("Unexpected diagnostic scores.")
        print(f"PASS  A resized pattern scored {score:.3f}. The blank image went to review.", flush=True)
        request(f"/models/{mid}/face-enroll", "DELETE")
        if request(f"/media/{target}")["face_score"] is not None or request("/face-daemon")["eligible"]:
            raise RuntimeError("Revocation failed.")
    finally:
        service("stop")
        app.extensions["mm_engine"].dispose()
    print("PASS  Revocation cleared the score and the temporary service stopped.")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix="mm-face-test-") as temp:
            test(Path(temp).resolve())
    except RuntimeError as error:
        sys.exit("Face test failed. " + str(error))
    except Exception as error:
        sys.exit("Face test failed (" + type(error).__name__ + "). Run bash mm.sh faces setup and retry.")
    print("Local processing works on the synthetic fixture. This does not measure recognition accuracy.")
