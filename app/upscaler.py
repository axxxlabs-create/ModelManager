"""Local-first image upscaling adapters for ImageSpider.

Offline is the default. Only explicit remote or hybrid jobs can call a provider.

Priority in hybrid mode: local Real-ESRGAN -> configured remote AI service ->
Pillow resize fallback. Pillow is explicitly not generative AI.
Remote adapter contract: HTTPS POST of the source image bytes, with
Content-Type, X-ImageSpider-Scale, and optional Bearer authorization headers;
response must be raw image bytes with an image/* Content-Type.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

MAX_INPUT_PIXELS = 40_000_000
MAX_INPUT_BYTES = 50 * 1024 * 1024
MAX_OUTPUT_PIXELS = 100_000_000
MAX_OUTPUT_BYTES = 200 * 1024 * 1024
VALID_SCALES = (2, 4)


def _local_binary() -> str | None:
    configured = os.environ.get("IMAGESPIDER_UPSCALER_BIN", "").strip()
    candidate = Path(configured).expanduser() if configured else None
    if candidate and candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which("realesrgan-ncnn-vulkan")


def _remote_config() -> tuple[str, str] | None:
    endpoint = os.environ.get("IMAGESPIDER_REMOTE_UPSCALER_URL", "").strip()
    token = os.environ.get("IMAGESPIDER_REMOTE_UPSCALER_TOKEN", "").strip()
    if not endpoint:
        return None
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    return endpoint, token


def engine_status() -> dict:
    local = _local_binary()
    remote = _remote_config()
    available = [name for name, ok in (("realesrgan-ncnn-vulkan", bool(local)), ("remote-ai", bool(remote)), ("pillow-lanczos", True)) if ok]
    preferred = "realesrgan-ncnn-vulkan" if local else "pillow-lanczos"
    return {
        "engine": "offline",
        "available": True,
        "default_scale": 4,
        "preferred_backend": preferred,
        "backends": {
            "local_ai": {"available": bool(local), "binary": local or None},
            "remote_ai": {"available": bool(remote), "configured": bool(remote), "endpoint_configured": bool(remote)},
            "fallback": {"available": True, "engine": "pillow-lanczos", "generative_ai": False},
        },
        "available_backends": available,
        "detail": "Default processing stays local with Real-ESRGAN or Pillow. Select hybrid or remote to allow a configured service.",
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _run_remote(source: Path, output: Path, scale: int) -> dict:
    config = _remote_config()
    if not config:
        raise RuntimeError("Remote AI is not configured. Set IMAGESPIDER_REMOTE_UPSCALER_URL to an HTTPS endpoint.")
    endpoint, token = config
    headers = {
        "Content-Type": "application/octet-stream",
        "Accept": "image/*",
        "X-ImageSpider-Scale": str(scale),
        "User-Agent": "ImageSpider-Hybrid-Upscaler/1.0",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(endpoint, data=source.read_bytes(), headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=900) as response:
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if not content_type.startswith("image/"):
                raise RuntimeError("Remote upscaler must return raw image bytes with an image/* Content-Type")
            data = response.read(MAX_OUTPUT_BYTES + 1)
            if not data or len(data) > MAX_OUTPUT_BYTES:
                raise RuntimeError("Remote upscaler returned an empty or oversized image")
            output.write_bytes(data)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Remote upscaler returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Remote upscaler connection failed: {exc.reason}") from exc
    return {"engine": "remote-ai", "note": "AI super-resolution was processed by the configured remote HTTPS provider; inspect output for artifacts."}


def _run_realesrgan(source: Path, output: Path, scale: int) -> dict:
    binary = _local_binary()
    if not binary:
        raise RuntimeError("Local Real-ESRGAN NCNN Vulkan executable is unavailable")
    cmd = [binary, "-i", str(source), "-o", str(output), "-n", "realesrgan-x4plus", "-s", str(scale)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=900, check=False)
    except subprocess.TimeoutExpired as exc:
        output.unlink(missing_ok=True)
        raise RuntimeError("Local Real-ESRGAN timed out after 15 minutes") from exc
    if result.returncode != 0 or not output.is_file():
        output.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout or "No diagnostic output")[-1000:]
        raise RuntimeError(f"Local Real-ESRGAN failed (exit {result.returncode}): {detail}")
    return {"engine": "realesrgan-ncnn-vulkan", "note": "Local AI super-resolution; generated detail may differ from the original. Review output for artifacts."}


def _run_pillow(source: Path, output: Path, scale: int) -> dict:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    with Image.open(source) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        width, height = im.size
        im = im.resize((width * scale, height * scale), Image.Resampling.LANCZOS)
        im = ImageEnhance.Contrast(im).enhance(1.015)
        im = ImageEnhance.Sharpness(im).enhance(1.10)
        im = im.filter(ImageFilter.UnsharpMask(radius=1.0, percent=90, threshold=4))
        im.save(output, "PNG", optimize=True)
    return {"engine": "pillow-lanczos", "note": "Conventional Lanczos resizing and restrained sharpening; no AI detail regeneration."}


def upscale_image(source: Path, output_dir: Path, scale: int = 4, engine: str = "offline") -> tuple[Path, dict]:
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Pillow is required in the image-processing environment") from exc
    if isinstance(scale, bool) or int(scale) not in VALID_SCALES:
        raise ValueError("Scale must be 2 or 4")
    scale = int(scale)
    engine = (engine or "offline").lower()
    if engine == "auto":
        engine = "offline"
    if engine not in ("offline", "hybrid", "local", "remote", "pillow", "realesrgan"):
        raise ValueError("Engine must be offline, hybrid, local, remote, pillow, or realesrgan")
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Source image is not a file")
    if source.stat().st_size > MAX_INPUT_BYTES:
        raise ValueError("Input image exceeds the 50 MB safety limit")
    with Image.open(source) as probe:
        oriented = ImageOps.exif_transpose(probe)
        width, height = oriented.size
        if width < 1 or height < 1 or width * height > MAX_INPUT_PIXELS:
            raise ValueError("Input image dimensions exceed the supported limit")
        if width * height * scale * scale > MAX_OUTPUT_PIXELS:
            raise ValueError("Requested output would exceed the 100-megapixel safety limit")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f"{source.stem}_up{scale}x_{uuid.uuid4().hex[:8]}.png"

    status = engine_status()
    if engine in ("offline", "hybrid"):
        candidates = []
        if status["backends"]["local_ai"]["available"]:
            candidates.append(("local", _run_realesrgan))
        if engine == "hybrid" and status["backends"]["remote_ai"]["available"]:
            candidates.append(("remote", _run_remote))
        candidates.append(("pillow", _run_pillow))
    elif engine in ("local", "realesrgan"):
        candidates = [("local", _run_realesrgan)]
    elif engine == "remote":
        candidates = [("remote", _run_remote)]
    else:
        candidates = [("pillow", _run_pillow)]

    failures = []
    meta = None
    for name, runner in candidates:
        output.unlink(missing_ok=True)
        try:
            meta = runner(source, output, scale)
            break
        except Exception as exc:
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            output.unlink(missing_ok=True)
            if engine not in ("offline", "hybrid"):
                raise
    if meta is None:
        raise RuntimeError("All selected backends failed: " + " | ".join(failures))

    try:
        with Image.open(output) as result:
            out_width, out_height = result.size
            if out_width < 1 or out_height < 1 or out_width * out_height > MAX_OUTPUT_PIXELS:
                raise ValueError("Upscaler output exceeds the 100-megapixel safety limit")
            result.verify()
    except Exception:
        output.unlink(missing_ok=True)
        raise
    if failures:
        meta["fallbacks"] = failures
    meta.update(scale=scale, width=out_width, height=out_height)
    return output, meta
