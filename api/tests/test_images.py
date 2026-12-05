import io

import pytest
from PIL import Image

from app.images import MAX_SIDE, InvalidImage, clean


def make(fmt="JPEG", size=(800, 600), color=(200, 120, 60), exif=None):
    buf = io.BytesIO()
    img = Image.new("RGB", size, color)
    kwargs = {"exif": exif} if exif is not None else {}
    img.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


def test_reencodes_as_jpeg_and_hashes():
    out = clean(make("PNG"))
    assert Image.open(io.BytesIO(out.data)).format == "JPEG"
    assert (out.width, out.height) == (800, 600)
    assert len(out.sha256) == 64


def test_strips_gps_and_other_metadata():
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"                      # camera make
    exif.get_ifd(0x8825)[2] = (37.0, 20.0, 0.0)      # GPS latitude
    out = clean(make(exif=exif))
    assert not Image.open(io.BytesIO(out.data)).getexif()


def test_applies_camera_rotation():
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90° clockwise"
    out = clean(make(size=(800, 600), exif=exif))
    assert (out.width, out.height) == (600, 800)


def test_shrinks_large_photos():
    out = clean(make(size=(4000, 3000)))
    assert max(out.width, out.height) == MAX_SIDE


@pytest.mark.parametrize("raw", [b"not an image", make("GIF")])
def test_rejects_non_photos(raw):
    with pytest.raises(InvalidImage):
        clean(raw)


def test_rejects_oversized_uploads():
    with pytest.raises(InvalidImage):
        clean(b"\xff" * 10_000_001)
