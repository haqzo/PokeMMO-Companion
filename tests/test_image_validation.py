"""Generated local test fixtures; no game/provider/user data."""
from io import BytesIO
import struct
import zlib

import pytest
from PIL import Image, ImageFile

from companion.services import image_validation as validator
from companion.services.image_validation import ImageValidationError, validate_image


def encode(fmt, size=(16, 8), frames=1):
    buf = BytesIO()
    pictures = [Image.new("RGB", size, (i % 256, (i * 13 + 80) % 256, 200)) for i in range(frames)]
    options = dict(save_all=True, append_images=pictures[1:], duration=80, loop=0) if frames > 1 else {}
    pictures[0].save(buf, format=fmt, **options)
    return buf.getvalue()


@pytest.mark.parametrize("fmt,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("GIF", "image/gif"), ("WEBP", "image/webp")])
def test_static_decodes(fmt, mime):
    raw = encode(fmt)
    info = validate_image(raw, mime)
    assert (info.width, info.height, info.frames, info.decoded_pixels) == (16, 8, 1, 128)


@pytest.mark.parametrize("fmt,mime", [("GIF", "image/gif"), ("WEBP", "image/webp"), ("PNG", "image/png")])
def test_animation_decodes_all_frames(fmt, mime):
    raw = encode(fmt, frames=4)
    info = validate_image(raw, mime)
    assert info.frames == 4
    assert info.decoded_pixels == 512


@pytest.mark.parametrize("raw,mime", [(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "image/png"), (b"GIF89a", "image/gif"), (b"\xff\xd8\xff", "image/jpeg"), (b"RIFF\x00\x00\x00\x00WEBP", "image/webp"), (b"<svg />", "image/png"), (b"", "image/png")])
def test_signature_only_is_rejected(raw, mime):
    with pytest.raises(ImageValidationError):
        validate_image(raw, mime)


def test_wrong_mime():
    with pytest.raises(ImageValidationError):
        validate_image(encode("JPEG"), "image/png")


def test_truncated_jpeg():
    with pytest.raises(ImageValidationError):
        validate_image(encode("JPEG")[:-30], "image/jpeg")


def test_corrupt_png_crc():
    raw = bytearray(encode("PNG"))
    p = raw.index(b"IDAT")
    raw[p + 5] ^= 32
    with pytest.raises(ImageValidationError):
        validate_image(bytes(raw), "image/png")


def test_axis_limit_before_decode():
    raw = encode("PNG", size=(4097, 1))
    with pytest.raises(ImageValidationError, match="dimensions"):
        validate_image(raw, "image/png")


def test_header_dimension_bomb():
    raw = bytearray(encode("PNG"))
    raw[16:24] = struct.pack(">II", 100000, 100000)
    raw[29:33] = struct.pack(">I", zlib.crc32(raw[12:29]))
    with pytest.raises(ImageValidationError):
        validate_image(bytes(raw), "image/png")


def test_total_animation_budget(monkeypatch):
    monkeypatch.setattr(validator, "MAX_TOTAL_PIXELS", 300)
    with pytest.raises(ImageValidationError, match="limit"):
        validate_image(encode("GIF", frames=4), "image/gif")


def test_frame_limit(monkeypatch):
    monkeypatch.setattr(validator, "MAX_FRAMES", 3)
    with pytest.raises(ImageValidationError, match="limit"):
        validate_image(encode("GIF", frames=4), "image/gif")
    assert validate_image(encode("GIF", frames=3), "image/gif").frames == 3


def test_reduced_archive_budget():
    with pytest.raises(ImageValidationError, match="budget"):
        validate_image(encode("PNG"), "image/png", pixel_budget=127)
    with pytest.raises(ImageValidationError, match="limit"):
        validate_image(encode("GIF", frames=2), "image/gif", pixel_budget=255)
    assert validate_image(encode("GIF", frames=2), "image/gif", pixel_budget=256).decoded_pixels == 256


def test_no_permissive_global_setting(monkeypatch):
    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)
    with pytest.raises(ImageValidationError, match="Strict"):
        validate_image(encode("PNG"), "image/png")
    assert ImageFile.LOAD_TRUNCATED_IMAGES is True


def test_encoded_limit():
    with pytest.raises(ImageValidationError, match="5 MB"):
        validate_image(b"a" * (validator.MAX_ENCODED + 1), "image/png")


@pytest.mark.parametrize("fmt,mime", [("GIF", "image/gif"), ("WEBP", "image/webp"), ("PNG", "image/png")])
def test_truncated_animation_rejected(fmt, mime):
    raw = encode(fmt, frames=3)
    for cut in (1, 5, 15, len(raw) // 3):
        with pytest.raises(ImageValidationError):
            validate_image(raw[:-cut], mime)


def test_gif_false_end_does_not_hide_later_corruption():
    raw = bytearray(encode("GIF", frames=3))
    # Locate last frame by scanning the same simple deterministic fixture.
    i = raw.rfind(b"\x2c")
    assert i > 0
    raw[i + 5:i + 7] = b"\x00\x00"  # invalid width in descriptor
    with pytest.raises(ImageValidationError):
        validate_image(bytes(raw), "image/gif")


def test_apng_default_image_is_counted_with_animation_frames():
    # APNG can have a separately displayed fallback still, not just frames.
    buf = BytesIO()
    still, first, second = [Image.new('RGBA', (12, 12), color) for color in ('red', 'blue', 'green')]
    still.save(buf, format='PNG', save_all=True, append_images=[first, second],
               default_image=True, duration=[100, 100], loop=0)
    info = validate_image(buf.getvalue(), 'image/png', pixel_budget=432)
    assert (info.frames, info.decoded_pixels) == (3, 432)
    with pytest.raises(ImageValidationError):
        validate_image(buf.getvalue(), 'image/png', pixel_budget=431)


def test_actual_existing_application_fixtures_decode():
    import base64
    for fixture in ('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGP8z8DAwMDAxMDAwMDAAAANHQEDasKb6QAAAABJRU5ErkJggg==', 'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGNkYPjPwMDAxMDAwMDAAAALHwEDmIWXfgAAAABJRU5ErkJggg==',
                    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='):
        assert validate_image(base64.b64decode(fixture), 'image/png').frames == 1
    gif = 'R0lGODlhEAAIAIEAAGQotAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQAHgAAACwAAAAAEAAIAAAIFQABCBxIsKDBgwgTKlzIsKHDhwgDAgAh+QQBHgABACwAAAAAEAAIAIEotHgAAAAAAAAAAAAIFQABCBxIsKDBgwgTKlzIsKHDhwgDAgA7'
    assert validate_image(base64.b64decode(gif), 'image/gif').frames == 2
