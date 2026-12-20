"""Local comparison with a known consenting model's approved reference images.

A daemon may keep one FaceEngine in its own thread. It caches the two networks,
never reference or candidate vectors. Callers recheck consent before each use.
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import os
from pathlib import Path
import stat
import threading

from flask import abort
from werkzeug.exceptions import Conflict


_WEIGHTS = ("MM_FACE_DETECTOR", "MM_FACE_RECOGNIZER")
_MAX_WEIGHT = 100 * 1024 * 1024
_runtime_lock = threading.Lock()
_runtime = None


def _stamp(env_path, env_digest):
    """Detect replaced, modified, missing or newly configured weights cheaply."""
    path = Path(os.environ.get(env_path, ""))
    expected = os.environ.get(env_digest, "").lower()
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        return None
    try:
        info = path.lstat()
    except (OSError, ValueError):
        return None
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= _MAX_WEIGHT:
        return None
    return (path, expected, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _stamps():
    return tuple(_stamp(key, key + "_SHA256") for key in _WEIGHTS)


def engine_status():
    configured = all(os.environ.get(key + suffix) for key in _WEIGHTS for suffix in ("", "_SHA256"))
    available = configured and all(_stamps()) and all(importlib.util.find_spec(key) for key in ("cv2", "numpy"))
    return {"available": bool(available), "configured": configured,
            "mode": "local consented model verification", "stores_embeddings": False,
            "description": "Requires optional OpenCV, operator-provided YuNet/SFace weights and SHA-256 digests."}


class EngineIssue(Conflict):
    """Only fixed operator-safe text from engine initialization goes into logs."""


def startup_message(exc):
    if isinstance(exc, EngineIssue):
        return str(exc.description) + ". Run bash mm.sh faces setup."
    return "Face engine initialization failed. Run bash mm.sh faces doctor."


def constructor(cv, name):
    build = getattr(getattr(cv, name, None), "create", None)
    if not callable(build):
        build = getattr(cv, name + "_create", None)
    if not callable(build):
        raise EngineIssue("OpenCV is missing " + name + " support")
    return build


def verified_model(env_path, env_digest):
    label = "YuNet detector" if env_path == "MM_FACE_DETECTOR" else "SFace recognizer"
    if not os.getenv(env_path):
        raise EngineIssue(label + " model path is not configured")
    expected = os.getenv(env_digest, "").lower()
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise EngineIssue(label + " SHA-256 is missing or invalid")
    before = _stamp(env_path, env_digest)
    if before is None:
        raise EngineIssue(label + " file is missing, empty, linked, inaccessible or too large")
    path, expected = before[:2]
    try:
        with path.open("rb") as handle:
            digest = hashlib.sha256()
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        raise EngineIssue(label + " file could not be read") from None
    if digest.hexdigest() != expected or _stamp(env_path, env_digest) != before:
        raise EngineIssue(label + " checksum mismatch or file changed")
    return str(path)


def require_enrollment_consent(model, media):
    if not model or model.status not in {"draft", "published"}:
        abort(403, "Use an active known profile for comparison")
    if not model.adult_confirmed or model.consent_status != "granted" or not model.biometric_consent or not (model.consent_note or "").strip():
        abort(403, "Document the adult model's explicit biometric consent before processing")
    if not media or media.model_id != model.id or not media.biometric_consent or not media.rights_confirmed:
        abort(403, "Each input must be authorized, assigned to this known model and opted into biometric processing")
    if media.kind != "image" or not media.path or media.status != "active":
        abort(400, "A local active image is required")


def _hash_input(handle):
    from .media import MAX_FILE
    digest = hashlib.sha256()
    total = 0
    for block in iter(lambda: handle.read(256 * 1024), b""):
        total += len(block)
        if total > MAX_FILE:
            abort(413, "Image exceeds the comparison size limit")
        digest.update(block)
    return digest.hexdigest()


def consent_digest(media):
    """Bind a legacy path to the reviewed bytes on explicit opt-in."""
    from .media import permitted_path
    try:
        with permitted_path(media).open("rb") as handle:
            return _hash_input(handle)
    except OSError:
        abort(415, "Cannot read the local image")


def _frame(media):
    """Decode without writing a preview. JPEGs can downsample inside the decoder."""
    import numpy as np
    from PIL import Image, ImageOps
    from .media import MAX_FILE, MAX_PIXELS, permitted_path

    try:
        source = permitted_path(media)
        with source.open("rb") as handle:
            if os.fstat(handle.fileno()).st_size > MAX_FILE:
                abort(413, "Image exceeds the comparison size limit")
            expected = getattr(media, "sha256", None)
            if expected:
                if _hash_input(handle) != expected:
                    abort(415, "Comparison image changed. Review the original and its permission.")
                handle.seek(0)
            elif getattr(media, "legacy_key", "") and media.legacy_key.startswith(("images:", "videos:")):
                abort(415, "Review and opt in this legacy image again before comparing it")
            with Image.open(handle, formats=("JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF", "AVIF")) as image:
                if image.width * image.height > MAX_PIXELS:
                    abort(413, "Image exceeds the comparison pixel limit")
                image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
                ImageOps.exif_transpose(image, in_place=True)
                if min(image.size) < 32:
                    abort(422, "Image too small for reliable face detection")
                with image.convert("RGB") as rgb:
                    return np.ascontiguousarray(np.asarray(rgb)[:, :, ::-1])
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        abort(413, "Image exceeds the comparison pixel limit")
    except (OSError, ValueError, SyntaxError, KeyError):
        abort(415, "Could not decode the comparison image")


def _opencv():
    # setNumThreads is process-wide. Do not change it during an inference.
    global _runtime
    with _runtime_lock:
        if _runtime is None:
            try:
                import numpy
            except Exception:
                raise EngineIssue("NumPy cannot be imported in the application environment") from None
            try:
                import cv2
                cv2.setNumThreads(1)
            except Exception:
                raise EngineIssue("OpenCV cannot be imported or initialized in the application environment") from None
            _runtime = cv2
        return _runtime


class FaceEngine:
    """One sequential YuNet/SFace pair. Do not share an instance across threads."""

    def __init__(self):
        self._signature = _stamps()
        detector, recognizer = (verified_model(key, key + "_SHA256") for key in _WEIGHTS)
        cv2 = self.cv2 = _opencv()
        detect = constructor(cv2, "FaceDetectorYN")
        recognize = constructor(cv2, "FaceRecognizerSF")
        try:
            self.detector = detect(detector, "", (320, 320), 0.9, 0.3, 500)
        except Exception:
            raise EngineIssue("OpenCV could not load the verified YuNet detector") from None
        try:
            self.recognizer = recognize(recognizer, "")
        except Exception:
            raise EngineIssue("OpenCV could not load the verified SFace recognizer") from None
        if not self.current():
            abort(409, "Face model configuration changed during loading")

    def current(self):
        return self._signature == _stamps()

    def vector(self, media):
        import numpy as np
        if not self.current():
            abort(409, "Face models changed. Reload the face engine")
        frame = _frame(media)
        try:
            self.detector.setInputSize((frame.shape[1], frame.shape[0]))
            _, faces = self.detector.detect(frame)
            if faces is None or len(faces) != 1:
                abort(422, "Enrollment and comparison require exactly one detectable face")
            face = faces[0]
            if not np.isfinite(face).all() or min(face[2:4]) < 25:
                abort(422, "A larger, clearer face is required")
            aligned = self.recognizer.alignCrop(frame, face)
            vector = self.recognizer.feature(aligned).reshape(-1).copy()
        except (self.cv2.error, AttributeError, TypeError, ValueError, RuntimeError):
            abort(409, "OpenCV could not run the local face models")
        if not np.isfinite(vector).all() or not 1e-12 < float(np.linalg.norm(vector)) < math.inf:
            abort(422, "Could not extract a usable face feature")
        if not self.current():
            abort(409, "Face models changed during comparison")
        return vector


def face_vector(media):
    """Single-use web enrollment and manually queued comparison entry point."""
    return FaceEngine().vector(media)


def cosine(a, b):
    import numpy as np
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if not math.isfinite(denom) or denom <= 0:
        abort(422, "Invalid face feature")
    score = float(np.dot(a, b) / denom)
    if not math.isfinite(score):
        abort(422, "Invalid comparison score")
    return max(-1.0, min(1.0, score))
