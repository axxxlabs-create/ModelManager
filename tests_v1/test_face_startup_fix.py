"""The 1.6.0 startup controller should provide actionable and safe local errors."""
from types import SimpleNamespace
from pathlib import Path
import hashlib
import os
import pytest

from modelmanager import faces
import mm_setup as setup


def test_missing_settings_are_actionable(monkeypatch):
    monkeypatch.delenv("MM_FACE_DETECTOR", raising=False)
    with pytest.raises(faces.EngineIssue) as err:
        faces.FaceEngine()
    message = faces.startup_message(err.value)
    assert "YuNet" in message and "faces setup" in message
    assert "private" not in faces.startup_message(ValueError("private"))


def test_old_opencv_bindings():
    obj = SimpleNamespace(FaceDetectorYN_create=lambda: 7)
    assert faces.constructor(obj, "FaceDetectorYN")() == 7
    with pytest.raises(faces.EngineIssue, match="FaceRecognizerSF"):
        faces.constructor(obj, "FaceRecognizerSF")


def test_doctor_checks_both_files_without_printing_secrets(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(setup,"diagnose_runtime",lambda:True)
    monkeypatch.setenv("MM_FACE_DETECTOR", str(tmp_path/"private-string"))
    monkeypatch.setenv("MM_FACE_DETECTOR_SHA256","1"*64)
    monkeypatch.setenv("MM_FACE_RECOGNIZER","")
    with pytest.raises(ValueError, match="faces setup"):
        setup.face_doctor()
    message = capsys.readouterr().out
    assert "YuNet" in message and "SFace" in message
    assert "private-string" not in message and "1"*64 not in message


def test_reuse_known_good_cache_without_overwriting_invalid_weight(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME",str(tmp_path))
    original = tmp_path / "yunet.onnx"
    original.write_bytes(b"do not overwrite")
    cache = tmp_path/".cache/termux-face-grouper/yunet.onnx"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"checked bytes")
    checksum = hashlib.sha256(cache.read_bytes()).hexdigest()
    monkeypatch.setattr(setup.urllib.request,"urlopen",lambda *a,**k: pytest.fail("unexpected network request"))
    result = setup.pinned_weight(tmp_path, "detector/yunet.onnx", checksum)
    assert original.read_bytes() == b"do not overwrite" and result != original
    assert result.read_bytes() == cache.read_bytes()


def test_partial_configuration_only_recovers_default_weights(monkeypatch):
    monkeypatch.setattr(setup,"diagnose_runtime",lambda:True)
    key, _, expected = setup.MODELS[0]
    for k, _, _ in setup.MODELS:
        for suffix in ("", "_SHA256"):
            monkeypatch.delenv(k+suffix,raising=False)
    called = []
    monkeypatch.setattr(setup,"configure_vision",called.append)
    monkeypatch.setattr(setup,"read_settings",lambda:{key+"_SHA256":expected})
    setup.face_setup()
    assert called == ["2"]
    monkeypatch.setattr(setup,"read_settings",lambda:{key+"_SHA256":"f"*64})
    with pytest.raises(ValueError,match="Custom"):
        setup.face_setup()
    assert called == ["2"]


def test_probe_missing_runtime(monkeypatch):
    monkeypatch.setattr(setup.subprocess, "run", lambda *a,**k: SimpleNamespace(returncode=12,stderr="private"))
    assert setup.runtime_check() == (False, "OpenCV import or initialization failed")


@pytest.mark.parametrize("name", ["yunet", "sface"])
def test_cache_reuse_without_hardlink_support(monkeypatch, tmp_path, name):
    monkeypatch.delattr(os, "link", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    cached = tmp_path / ".cache/termux-face-grouper" / (name + ".onnx")
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"original " + name.encode())
    expected = hashlib.sha256(cached.read_bytes()).hexdigest()
    monkeypatch.setattr(setup.urllib.request, "urlopen",
                        lambda *a, **kw: pytest.fail("unnecessary download"))
    folder = tmp_path / "private"
    path = setup.pinned_weight(folder, "model/" + cached.name, expected)
    assert list(folder.iterdir()) == [path]
    assert path.read_bytes() == cached.read_bytes()
    assert not path.samefile(cached)
    assert path.stat().st_mode & 0o077 == 0
    assert setup.pinned_weight(folder, "model/" + cached.name, expected) == path


def test_cache_copy_verification_and_cleanup(monkeypatch, tmp_path):
    monkeypatch.delattr(os, "link", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    cached = tmp_path / ".cache/termux-face-grouper/yunet.onnx"
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"synthetic input")
    expected = hashlib.sha256(cached.read_bytes()).hexdigest()
    folder = tmp_path / "private"
    monkeypatch.setattr(setup.shutil, "copyfileobj", lambda src, out, **kw: out.write(b"truncated"))
    def unavailable(*args, **kwargs):
        raise setup.urllib.error.URLError("simulated failure")
    monkeypatch.setattr(setup.urllib.request, "urlopen", unavailable)
    with pytest.raises(ValueError, match="Download interrupted"):
        setup.pinned_weight(folder, "model/yunet.onnx", expected)
    assert not list(folder.iterdir())
    assert cached.read_bytes() == b"synthetic input"


def test_preserve_existing_weight_during_publish(tmp_path):
    staged, dest = tmp_path / "stage", tmp_path / "model"
    staged.write_bytes(b"verified")
    dest.write_bytes(b"unrelated")
    with pytest.raises(ValueError, match="preserved"):
        setup.publish_weight(staged, dest, hashlib.sha256(staged.read_bytes()).hexdigest())
    assert dest.read_bytes() == b"unrelated"
