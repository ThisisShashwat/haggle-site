"""Uploaded screenshots, read with Pillow: only a still PNG, JPEG or WebP is taken, and it is stored shrunk and re-encoded
as WebP. That keeps each one small (the database volume is small), and re-encoding drops whatever else the file
carried: EXIF with a phone's GPS position, text chunks, anything hidden after the image."""

import io

from PIL import Image, UnidentifiedImageError

FORMATS = {"PNG", "JPEG", "WEBP"}
MAX_SIZE = (1600, 4000)  # wide enough to read a notebook, tall enough for a long one
QUALITY = 82
NOT_AN_IMAGE = "The screenshot must be a PNG, JPEG or WebP image."
ANIMATED = "Use a still screenshot, not an animation."


class Refused(ValueError):
    """What to tell the person about an upload that can't be a screenshot."""


def screenshot(data):
    """(WebP bytes, "image/webp") for an uploaded still image, at most MAX_SIZE. Raises Refused otherwise."""
    image = _open(data)
    if getattr(image, "is_animated", False):
        raise Refused(ANIMATED)
    image.thumbnail(MAX_SIZE)
    out = io.BytesIO()
    image.convert("RGBA" if _has_alpha(image) else "RGB").save(out, "WEBP", quality=QUALITY, method=6)
    return out.getvalue(), "image/webp"


def _open(data):
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise Refused(NOT_AN_IMAGE) from None
    if image.format not in FORMATS:
        raise Refused(NOT_AN_IMAGE)
    return image


def _has_alpha(image):
    return image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
