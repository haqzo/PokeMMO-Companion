"""Bounded decoding of newly supplied local picture bytes, not legacy recovery.

Candidate policy: 5 MiB encoded, 4096 pixels per axis, 16 Mi pixels per
frame, 256 frames, 64 Mi pixels across frames. No re-encoding or metadata
rewriting. No global Pillow setting changes. Full-profile restore stays a
separate byte-preserving recovery operation.
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import struct
import zlib
from PIL import Image, ImageFile, UnidentifiedImageError

MAX_ENCODED = 5 * 1024 * 1024
MAX_AXIS = 4096
MAX_FRAME_PIXELS = 16 * 1024 * 1024
MAX_FRAMES = 256
MAX_TOTAL_PIXELS = 64 * 1024 * 1024
FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/gif": "GIF", "image/webp": "WEBP"}


class ImageValidationError(ValueError):
    """An invalid or over-budget picture; do not register it."""


@dataclass(frozen=True)
class ImageInfo:
    width: int
    height: int
    frames: int
    decoded_pixels: int


def _pixels(image: Image.Image) -> int:
    w, h = image.size
    if not (0 < w <= MAX_AXIS and 0 < h <= MAX_AXIS and w * h <= MAX_FRAME_PIXELS):
        raise ImageValidationError("Picture dimensions exceed the supported limit (4096 pixels per side)")
    return w * h




def _check_png(data: bytes) -> None:
    # Pillow verify() can accept missing/truncated IEND. Check every chunk's
    # boundary and CRC, including IEND, before asking Pillow to decode pixels.
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ImageValidationError("PNG picture has invalid container data")
    p = 8
    while p + 12 <= len(data):
        size = struct.unpack_from(">I", data, p)[0]
        tag = data[p + 4:p + 8]
        end = p + 8 + size
        if end + 4 > len(data):
            break
        crc = struct.unpack_from(">I", data, end)[0]
        if zlib.crc32(memoryview(data)[p + 4:end]) != crc:
            break
        p = end + 4
        if tag == b"IEND":
            if size == 0 and p == len(data):
                return
            break
    raise ImageValidationError("PNG picture has incomplete or invalid container data")


def _gif_frames(data: bytes) -> int:
    # Pillow's GIF seek can use EOFError for both end of animation and an
    # incomplete stream. Count well-bounded image blocks independently.
    def fail():
        raise ImageValidationError("GIF picture has incomplete or invalid frame data")

    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        fail()
    w, h = struct.unpack_from("<HH", data, 6)
    if not (0 < w <= MAX_AXIS and 0 < h <= MAX_AXIS and w * h <= MAX_FRAME_PIXELS):
        raise ImageValidationError("Picture dimensions exceed the supported limit (4096 pixels per side)")
    p = 13
    packed = data[10]
    if packed & 128:
        p += 3 * (2 ** ((packed & 7) + 1))

    def blocks(pos):
        while pos < len(data):
            size = data[pos]
            pos += 1
            if size == 0:
                return pos
            pos += size
        fail()

    count = 0
    while p < len(data):
        marker = data[p]
        p += 1
        if marker == 0x3B:
            if not count:
                fail()
            return count
        if marker == 0x21:  # Extension label followed by sub-blocks.
            if p >= len(data):
                fail()
            p = blocks(p + 1)
        elif marker == 0x2C:
            if p + 9 > len(data):
                fail()
            x, y, fw, fh = struct.unpack_from("<HHHH", data, p)
            if not (fw and fh and x + fw <= w and y + fh <= h):
                fail()
            packed = data[p + 8]
            p += 9
            if packed & 128:
                p += 3 * (2 ** ((packed & 7) + 1))
            if p >= len(data) or not 2 <= data[p] <= 8:
                fail()
            p = blocks(p + 1)
            count += 1
            if count > MAX_FRAMES:
                raise ImageValidationError("Picture animation exceeds the supported decoding limit")
        else:
            fail()
    fail()


def _webp_frames(data: bytes) -> int:
    # RIFF uses padded chunks, and animation frames are ANMF chunks.
    # Reject truncated chunks before handing bytes to libwebp.
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP" or struct.unpack_from("<I", data, 4)[0] + 8 != len(data):
        raise ImageValidationError("WebP picture has incomplete or invalid container data")
    p, count = 12, 0
    while p < len(data):
        if p + 8 > len(data):
            raise ImageValidationError("WebP picture has incomplete or invalid container data")
        tag = data[p:p + 4]
        size = struct.unpack_from("<I", data, p + 4)[0]
        p += 8 + size + (size & 1)
        if p > len(data):
            raise ImageValidationError("WebP picture has incomplete or invalid container data")
        if tag == b"ANMF":
            count += 1
            if count > MAX_FRAMES:
                raise ImageValidationError("Picture animation exceeds the supported decoding limit")
    return count or 1


def validate_image(data: bytes, mime: str, *, pixel_budget: int = MAX_TOTAL_PIXELS) -> ImageInfo:
    """Decode each frame sequentially under bounded work; preserve original bytes.

    ``pixel_budget`` may reduce the limit across multiple imported pictures.
    Count the full decoded canvas, not just a GIF's changed rectangle. Never
    use n_frames (some decoders scan all frames to calculate it).
    """
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_ENCODED:
        raise ImageValidationError("Picture is empty or exceeds 5 MB")
    if mime not in FORMATS:
        raise ImageValidationError("Only PNG, JPEG, GIF or WebP images can be attached")
    if type(pixel_budget) is not int or pixel_budget <= 0:
        raise ImageValidationError("Picture decoding budget exceeded")
    # Fail closed if another component configured permissive decoding; do not
    # mutate process-global settings in a threaded application.
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise ImageValidationError("Strict picture decoding is unavailable")
    fmt = FORMATS[mime]
    try:
        if fmt == "PNG":
            _check_png(data)
        expected_frames = _gif_frames(data) if fmt == "GIF" else _webp_frames(data) if fmt == "WEBP" else None
        # Header/structure verification catches e.g. PNG CRC failures; verify
        # does not decode JPEG/GIF, so reopen and actually load each frame.
        with Image.open(BytesIO(data), formats=[fmt]) as im:
            if im.format != fmt:
                raise ImageValidationError("Picture type does not match its contents")
            canvas_pixels = _pixels(im)
            # APNG count is available directly from its animation header.
            if fmt == "PNG":
                expected_frames = getattr(im, "n_frames", 1)
            if canvas_pixels > pixel_budget:
                raise ImageValidationError("Picture decoding budget exceeded")
            if expected_frames is not None and (expected_frames > MAX_FRAMES or canvas_pixels * expected_frames > min(pixel_budget, MAX_TOTAL_PIXELS)):
                raise ImageValidationError("Picture animation exceeds the supported decoding limit")
            im.verify()
        with Image.open(BytesIO(data), formats=[fmt]) as im:
            width, height = im.size
            total = 0
            count = 0
            while True:
                # Dimensions may differ between frames. Check before load.
                frame_pixels = _pixels(im)
                if count >= MAX_FRAMES or total + frame_pixels > min(pixel_budget, MAX_TOTAL_PIXELS):
                    raise ImageValidationError("Picture animation exceeds the supported decoding limit")
                im.load()
                count += 1
                total += frame_pixels
                try:
                    im.seek(count)
                except EOFError:
                    break
            if expected_frames is not None and count != expected_frames:
                raise ImageValidationError("Picture contains incomplete animation frame data")
            return ImageInfo(width, height, count, total)
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError,
            SyntaxError, EOFError, OverflowError, TypeError, IndexError, RuntimeError) as exc:
        raise ImageValidationError("Picture cannot be decoded as a valid PNG, JPEG, GIF or WebP image") from exc
