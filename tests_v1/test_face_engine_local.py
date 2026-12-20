"""Synthetic, local-only engine tests. No real images or weight downloads."""
import hashlib
from types import SimpleNamespace
from unittest.mock import Mock

from flask import Flask
from PIL import Image
import pytest
from werkzeug.exceptions import Conflict, HTTPException, UnprocessableEntity

from modelmanager import faces


@pytest.fixture
def weights(tmp_path, monkeypatch):
    files = []
    for key in ("MM_FACE_DETECTOR", "MM_FACE_RECOGNIZER"):
        file = tmp_path / (key + ".onnx")
        file.write_bytes(key.encode())
        files.append(file)
        monkeypatch.setenv(key, str(file))
        monkeypatch.setenv(key + "_SHA256", hashlib.sha256(file.read_bytes()).hexdigest())
    return files


@pytest.fixture
def photo(tmp_path):
    app = Flask(__name__)
    app.config["DATA_DIR"] = str(tmp_path)
    file = tmp_path / "managed-media" / "color.jpg"
    file.parent.mkdir()
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (2560, 640), "red").save(file, exif=exif)
    with app.app_context():
        yield SimpleNamespace(path=file, legacy_key=None)


@pytest.fixture
def runtime(monkeypatch):
    np = pytest.importorskip("numpy")
    cv = Mock(error=RuntimeError)
    detector = cv.FaceDetectorYN.create.return_value
    recognizer = cv.FaceRecognizerSF.create.return_value
    detector.detect.return_value = (1, np.asarray([[0, 0, 60, 80] + [1] * 11], dtype=np.float32))
    recognizer.feature.return_value = np.asarray([[3, 4]], dtype=np.float32)
    monkeypatch.setattr(faces, "_opencv", lambda: cv)
    return cv, detector, recognizer


def test_networks_reused_bounded_frame_no_previews(weights, runtime, photo, tmp_path):
    cv, detector, recognizer = runtime
    original = photo.path.read_bytes()
    engine = faces.FaceEngine()
    first = engine.vector(photo)
    recognizer.feature.return_value[0, 0] = 2
    second = engine.vector(photo)
    assert list(first) == [3, 4] and list(second) == [2, 4]
    assert faces.cosine(first, second) == pytest.approx(22 / (5 * 20**0.5))
    assert detector.detect.call_count == 2
    assert cv.FaceDetectorYN.create.call_count == cv.FaceRecognizerSF.create.call_count == 1
    assert detector.setInputSize.call_args.args == ((320, 1280),)
    frame = detector.detect.call_args.args[0]
    assert frame.shape == (1280, 320, 3) and frame.flags.c_contiguous
    assert frame[0, 0, 2] > 240 and frame[0, 0, 0] < 10
    assert not (tmp_path / "previews").exists()
    assert photo.path.read_bytes() == original


@pytest.mark.parametrize("change", ["replaced", "removed", "digest", "path", "symlink"])
def test_cached_engine_stale_before_next_image(weights, runtime, monkeypatch, change):
    _, detector, _ = runtime
    engine = faces.FaceEngine()
    assert engine.current()
    path = weights[0]
    if change == "replaced":
        replacement = path.with_suffix(".new")
        replacement.write_bytes(path.read_bytes())
        replacement.replace(path)
    elif change == "removed":
        path.unlink()
    elif change == "digest":
        monkeypatch.setenv("MM_FACE_RECOGNIZER_SHA256", "0" * 64)
    elif change == "path":
        monkeypatch.setenv("MM_FACE_DETECTOR", str(weights[1]))
    else:
        path.unlink()
        path.symlink_to(weights[1])
    assert not engine.current()
    with pytest.raises(Conflict):
        engine.vector(None)
    detector.detect.assert_not_called()


def test_corrupt_weight_rejected_before_model_load(weights, monkeypatch):
    weights[1].write_bytes(b"changed")
    native = Mock()
    monkeypatch.setattr(faces, "_opencv", native)
    with pytest.raises(Conflict, match="checksum"):
        faces.FaceEngine()
    native.assert_not_called()


@pytest.mark.parametrize("issue", ["none", "multiple", "tiny", "landmark", "zero", "nonfinite"])
def test_invalid_inputs_need_review(weights, runtime, photo, issue):
    _, detector, recognizer = runtime
    _, rows = detector.detect.return_value
    if issue == "none":
        detector.detect.return_value = (0, None)
    elif issue == "multiple":
        detector.detect.return_value = (1, [rows[0], rows[0]])
    elif issue == "tiny":
        rows[0, 2] = 3
    elif issue == "landmark":
        rows[0, 6] = float("nan")
    elif issue == "zero":
        recognizer.feature.return_value[:] = 0
    else:
        recognizer.feature.return_value[0, 1] = float("inf")
    with pytest.raises(UnprocessableEntity):
        faces.face_vector(photo)


@pytest.mark.parametrize(("issue", "status"), [
    ("missing", 404), ("outside", 404), ("corrupt", 415),
    ("bytes", 413), ("pixels", 413), ("narrow", 422),
])
def test_invalid_sources_do_not_reach_networks(weights, runtime, photo, issue, status, monkeypatch):
    _, detector, _ = runtime
    if issue == "missing":
        photo.path.unlink()
    elif issue == "outside":
        photo.path = photo.path.rename(photo.path.parent.parent / "outside.jpg")
    elif issue == "corrupt":
        photo.path.write_bytes(b"broken")
    elif issue == "bytes":
        monkeypatch.setattr("modelmanager.media.MAX_FILE", 1)
    elif issue == "pixels":
        monkeypatch.setattr("modelmanager.media.MAX_PIXELS", 1)
    else:
        Image.new("RGB", (1, 2000)).save(photo.path)
    with pytest.raises(HTTPException) as error:
        faces.face_vector(photo)
    assert error.value.code == status
    detector.detect.assert_not_called()


def test_model_change_during_native_processing(weights, runtime, photo):
    _, _, recognizer = runtime

    def replace(crop):
        weights[1].unlink()
        return recognizer.feature.return_value

    recognizer.feature.side_effect = replace
    with pytest.raises(Conflict):
        faces.face_vector(photo)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), 0.0])
def test_unusable_scores(invalid):
    pytest.importorskip("numpy")
    with pytest.raises(UnprocessableEntity):
        faces.cosine([invalid], [1.0])


def test_digest_mismatch_blocks_replaced_input(weights, runtime, photo):
    photo.sha256 = hashlib.sha256(photo.path.read_bytes()).hexdigest()
    photo.path.write_bytes(b"unapproved replacement")
    with pytest.raises(HTTPException) as exc:
        faces.FaceEngine().vector(photo)
    assert exc.value.code == 415
    runtime[1].detect.assert_not_called()
