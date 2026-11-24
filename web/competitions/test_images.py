"""Uploaded screenshots (images.py): only a still PNG, JPEG or WebP, stored shrunk and re-encoded as WebP."""

import io

from django.test import SimpleTestCase
from PIL import Image

from . import images, testing


def opened(data):
    return Image.open(io.BytesIO(data))


class Screenshot(SimpleTestCase):
    def test_a_still_png_jpeg_or_webp_is_stored_as_webp(self):
        for kind in ("PNG", "JPEG", "WEBP"):
            with self.subTest(kind):
                data, content_type = images.screenshot(testing.image(kind, size=(40, 30)))
                self.assertEqual((content_type, opened(data).format, opened(data).size), ("image/webp", "WEBP", (40, 30)))

    def test_a_big_one_is_shrunk_keeping_its_shape(self):
        big = testing.image("PNG", size=(3200, 1800))
        data, _ = images.screenshot(big)
        self.assertEqual(opened(data).size, (1600, 900))
        self.assertLess(len(data), len(big))

    def test_a_long_notebook_stays_readable(self):
        data, _ = images.screenshot(testing.image("PNG", size=(1200, 3500)))
        self.assertEqual(opened(data).size, (1200, 3500))

    def test_transparency_is_kept(self):
        out = io.BytesIO()
        Image.new("RGBA", (4, 4), (255, 0, 0, 0)).save(out, "PNG")
        self.assertEqual(opened(images.screenshot(out.getvalue())[0]).mode, "RGBA")

    def test_a_phone_s_gps_and_other_metadata_are_dropped(self):
        exif = Image.Exif()
        exif[0x010F] = "PhoneMaker"  # Make
        photo = testing.image("JPEG", size=(20, 20), exif=exif.tobytes())
        self.assertIn(b"PhoneMaker", photo)
        self.assertNotIn(b"PhoneMaker", images.screenshot(photo)[0])

    def test_animations_are_refused(self):
        frames = {"save_all": True, "append_images": [Image.new("RGB", (4, 3), "black")]}
        for kind in ("PNG", "WEBP", "GIF"):
            with self.subTest(kind), self.assertRaises(images.Refused):
                images.screenshot(testing.image(kind, **frames))

    def test_anything_else_is_refused_and_never_crashes(self):
        for data in (b"", b"<html><script>alert(1)</script>", b"\x89PNG\r\n\x1a\n" + b"\0" * 64, b"\xff\xd8\xff" + b"\1" * 64,
                     testing.image("GIF"), testing.image("BMP"), b"<svg xmlns='http://www.w3.org/2000/svg'/>"):
            with self.subTest(data[:12]), self.assertRaises(images.Refused):
                images.screenshot(data)
