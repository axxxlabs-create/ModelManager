"""Check upload feedback without real files, network requests or large images."""
import io

import pytest
from PIL import Image, features
from werkzeug.exceptions import HTTPException

from modelmanager import media


def picture(fmt):
    with io.BytesIO() as buf:
        Image.new("RGB", (32, 32), "blue").save(buf, fmt)
        return buf.getvalue()


def rejection(raw, status=415):
    with pytest.raises(HTTPException) as exc:
        media.image_data(raw)
    assert exc.value.code == status
    assert "PRIVATE" not in exc.value.description
    return exc.value.description


@pytest.mark.parametrize(("raw", "hint"), [
    (b"\xef\xbb\xbf \r\n<!DOCTYPE HTML><title>PRIVATE</title>".ljust(604 * 1024), "HTML"),
    (b"<html>PRIVATE</html>".ljust(284), "HTML"),
    (b'{"error": "PRIVATE"}'.ljust(386), "text"),
    (b"Access denied: PRIVATE", "text"),
    (b"<svg><script>PRIVATE</script></svg>", "SVG"),
    (b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1", "HEIC"),
    (b"\xff\xd8\xff\xe0PRIVATE", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "PNG"),
    (b"\x00\x01\x02\x03PRIVATE", "unrecognized"),
])
def test_rejection_hints_do_not_echo_input(raw, hint):
    assert hint.lower() in rejection(raw).lower()


def test_recognized_but_disallowed_image():
    assert "PPM" in rejection(picture("PPM"))


@pytest.mark.parametrize(("raw", "codec"), [
    (b"RIFF\x00\x00\x00\x00WEBP", "WebP"),
    (b"\x00\x00\x00\x18ftypavif", "AVIF"),
])
def test_missing_decoder(monkeypatch, raw, codec):
    monkeypatch.setattr(features, "check", lambda name: name != codec.lower())
    message = rejection(raw)
    assert codec in message and "unavailable" in message


@pytest.mark.skipif(not features.check("avif"), reason="Pillow lacks AVIF support")
def test_truncated_avif_is_a_file_error():
    assert "AVIF" in rejection(picture("AVIF")[:-4])


@pytest.mark.parametrize("limit", [1000, 100])
def test_pixel_warning_and_error_keep_size_limit(monkeypatch, limit):
    raw = picture("PNG")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", limit)
    assert "32 million pixels" in rejection(raw, 413)


def test_small_genuine_image_with_wrong_suffix_is_accepted(monkeypatch):
    raw = picture("PNG")
    assert len(raw) < 284
    monkeypatch.setattr(media, "write_blob", lambda *a, **kw: ("dummy.jpg", "0" * 64))
    saved = media.store_upload(io.BytesIO(raw), "🩷 . Study..jpg", owner_id=1)
    assert (saved.width, saved.height, saved.mime) == (32, 32, "image/jpeg")
