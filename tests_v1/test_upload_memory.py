"""Regressions for the memory used by one upload on a phone."""
import io

from PIL import Image, features
import pytest

from modelmanager.media import image_data


@pytest.mark.parametrize("fmt, mode", [
    ("JPEG", "RGB"),
    ("PNG", "RGBA"),
    pytest.param("WEBP", "RGB", marks=pytest.mark.skipif(
        not features.check("webp"), reason="Pillow lacks WebP support")),
])
def test_standard_upload_avoids_full_frame_copies(monkeypatch, fmt, mode):
    size = (128, 96)
    with io.BytesIO() as buf:
        Image.new(mode, size, "green").save(buf, format=fmt)
        raw = buf.getvalue()
    copy = Image.Image.copy

    def check_copy(image):
        assert image.size != size, "Avoid a second full frame for an already oriented image"
        return copy(image)

    monkeypatch.setattr(Image.Image, "copy", check_copy)
    data, mime, _, width, height, digest = image_data(raw)
    assert (width, height) == size
    assert mime == ("image/png" if mode == "RGBA" else "image/jpeg")
    assert len(digest) == 16
    with Image.open(io.BytesIO(data)) as saved:
        saved.load()
        assert saved.mode == mode


@pytest.mark.parametrize("mode", ["P", "RGB", "LA", "RGBA"])
def test_transparency_survives_conversion_and_metadata_removal(mode):
    with io.BytesIO() as buf:
        image = Image.new(mode, (3, 1))
        if mode == "P":
            image.putpalette([10, 20, 30, 40, 50, 60])
            image.putpixel((1, 0), 1)
            image.info["transparency"] = 0
        elif mode == "RGB":
            image.putpixel((1, 0), (40, 50, 60))
            image.info["transparency"] = (0, 0, 0)
        else:
            image.putpixel((1, 0), (40, 255) if mode == "LA" else (40, 50, 60, 255))
        exif = Image.Exif()
        exif[315] = "PRIVATE-ARTIST"
        exif[274] = 6
        image.save(buf, format="PNG", exif=exif)
        data, mime, suffix, width, height, _ = image_data(buf.getvalue())
    assert (mime, suffix, width, height) == ("image/png", ".png", 1, 3)
    with Image.open(io.BytesIO(data)) as saved:
        assert saved.mode == "RGBA"
        assert saved.getchannel("A").tobytes() == bytes([0, 255, 0])
        assert not saved.getexif() and b"PRIVATE-ARTIST" not in data
