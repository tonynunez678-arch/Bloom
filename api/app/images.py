"""Clean up uploaded photos before they are stored.

Every upload is decoded and re-encoded as a JPEG. That rejects files that
aren't really images, applies the camera's rotation, shrinks large photos, and
drops all metadata, including the GPS location many phones embed.
"""
import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 10_000_000
MAX_SIDE = 1600
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
# Refuse absurd dimensions before decoding (guards against decompression bombs).
Image.MAX_IMAGE_PIXELS = 50_000_000


class InvalidImage(ValueError):
    pass


@dataclass
class CleanImage:
    data: bytes
    width: int
    height: int
    sha256: str


def clean(raw: bytes) -> CleanImage:
    if len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidImage(f"Photos must be under {MAX_UPLOAD_BYTES // 1_000_000} MB.")
    try:
        img = Image.open(io.BytesIO(raw))
        if img.format not in ALLOWED_FORMATS:
            raise InvalidImage("Use a JPEG, PNG or WebP photo.")
        img.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as e:
        raise InvalidImage("That file isn't a readable image.") from e

    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    # No exif= argument, so no metadata is written.
    img.save(out, format="JPEG", quality=85, optimize=True)
    data = out.getvalue()
    return CleanImage(data, img.width, img.height, hashlib.sha256(data).hexdigest())
