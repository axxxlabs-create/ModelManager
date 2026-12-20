from PIL import Image
import pytest

from app.upscaler import upscale_image


def test_pillow_upscale_writes_new_file_without_touching_source(tmp_path, monkeypatch):
    source = tmp_path / "source.png"
    with Image.new("RGB", (32, 24), (100, 120, 140)) as image:
        image.save(source)
    original = source.read_bytes()

    output, meta = upscale_image(source, tmp_path / "enhanced", 2, "pillow")

    assert output.is_file()
    assert output != source
    assert source.read_bytes() == original
    with Image.open(output) as result:
        assert result.size == (64, 48)
    assert meta["engine"] == "pillow-lanczos"
    assert meta["scale"] == 2
    assert "no AI detail regeneration" in meta["note"]


def test_upscale_rejects_unsupported_scale(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (8, 8)).save(source)
    with pytest.raises(ValueError, match="Scale must be 2 or 4"):
        upscale_image(source, tmp_path / "out", 3, "pillow")


def test_upscale_rejects_output_over_pixel_limit(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (6000, 5000)).save(source)
    with pytest.raises(ValueError, match="100-megapixel"):
        upscale_image(source, tmp_path / "out", 2, "pillow")


def test_hybrid_default_prefers_fallback_when_no_ai_backend_is_configured(tmp_path, monkeypatch):
    source = tmp_path / "hybrid-source.png"
    Image.new("RGB", (20, 10), (20, 40, 60)).save(source)
    monkeypatch.delenv("IMAGESPIDER_UPSCALER_BIN", raising=False)
    monkeypatch.delenv("IMAGESPIDER_REMOTE_UPSCALER_URL", raising=False)
    monkeypatch.delenv("IMAGESPIDER_REMOTE_UPSCALER_TOKEN", raising=False)

    output, meta = upscale_image(source, tmp_path / "hybrid-out")

    assert meta["engine"] == "pillow-lanczos"
    assert meta["scale"] == 4
    with Image.open(output) as result:
        assert result.size == (80, 40)


def test_hybrid_falls_back_after_local_ai_failure(tmp_path, monkeypatch):
    import app.upscaler as module

    source = tmp_path / "fallback-source.png"
    Image.new("RGB", (12, 8), (90, 80, 70)).save(source)
    monkeypatch.setattr(module, "_local_binary", lambda: "/fake/realesrgan")
    monkeypatch.setattr(module, "_remote_config", lambda: None)

    def fail_local(src, out, scale):
        raise RuntimeError("simulated local runtime failure")

    monkeypatch.setattr(module, "_run_realesrgan", fail_local)
    output, meta = module.upscale_image(source, tmp_path / "fallback-out", 2, "hybrid")

    assert output.is_file()
    assert meta["engine"] == "pillow-lanczos"
    assert any("simulated local runtime failure" in item for item in meta["fallbacks"])


def test_remote_endpoint_requires_https(tmp_path, monkeypatch):
    from app.upscaler import engine_status

    monkeypatch.setenv("IMAGESPIDER_REMOTE_UPSCALER_URL", "http://example.com/upscale")
    assert engine_status()["backends"]["remote_ai"]["available"] is False
    monkeypatch.setenv("IMAGESPIDER_REMOTE_UPSCALER_URL", "https://example.com/upscale")
    assert engine_status()["backends"]["remote_ai"]["available"] is True


def test_hybrid_prefers_remote_after_local_failure(tmp_path, monkeypatch):
    import app.upscaler as module

    source = tmp_path / "remote-source.png"
    Image.new("RGB", (10, 6), (10, 20, 30)).save(source)
    monkeypatch.setattr(module, "_local_binary", lambda: "/fake/realesrgan")
    monkeypatch.setattr(module, "_remote_config", lambda: ("https://provider.example/upscale", "token"))

    def fail_local(src, out, scale):
        raise RuntimeError("local backend unavailable")

    def remote(src, out, scale):
        Image.new("RGB", (src and 40, 24), (30, 40, 50)).save(out)
        return {"engine": "remote-ai", "note": "remote test adapter"}

    monkeypatch.setattr(module, "_run_realesrgan", fail_local)
    monkeypatch.setattr(module, "_run_remote", remote)
    output, meta = module.upscale_image(source, tmp_path / "remote-out", 4, "hybrid")

    assert output.is_file()
    assert meta["engine"] == "remote-ai"
    assert meta["width"] == 40 and meta["height"] == 24
    assert any("local backend unavailable" in item for item in meta["fallbacks"])


def test_configured_remote_does_not_run_by_default(tmp_path,monkeypatch):
    import app.upscaler as module
    source=tmp_path/"example.png"
    Image.new("RGB",(16,10)).save(source)
    monkeypatch.setattr(module,"_local_binary",lambda: None)
    monkeypatch.setenv("IMAGESPIDER_REMOTE_UPSCALER_URL","https://example.org/demo")
    monkeypatch.setattr(module,"_run_remote",lambda *a: pytest.fail("unexpected upload"))
    assert module.engine_status()["preferred_backend"]=="pillow-lanczos"
    for kwargs in ({},{"engine":"offline"},{"engine":"auto"}):
        _,meta=module.upscale_image(source,tmp_path/"out",2,**kwargs)
        assert meta["engine"]=="pillow-lanczos"
