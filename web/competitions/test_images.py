"""Animated screenshots are spotted from the file's own bytes. All images here are hand-built chunks, not real pictures."""

from django.test import SimpleTestCase

from . import images


def png_chunk(kind, data=b""):
    return len(data).to_bytes(4, "big") + kind + data + b"\0\0\0\0"  # the CRC is never read


def png(*chunks):
    return b"\x89PNG\r\n\x1a\n" + b"".join(png_chunk(kind, data) for kind, data in chunks)


def webp_chunk(kind, data=b""):
    return kind + len(data).to_bytes(4, "little") + data + b"\0" * (len(data) % 2)


def webp(*chunks):
    body = b"WEBP" + b"".join(webp_chunk(kind, data) for kind, data in chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


IHDR = (b"IHDR", b"\0" * 13)
STILL_PNG = png(IHDR, (b"IDAT", b"\1\2\3"), (b"IEND", b""))
VP8X = lambda flags: (b"VP8X", bytes([flags]) + b"\0" * 9)


class Png(SimpleTestCase):
    def test_a_still_png(self):
        self.assertFalse(images.animated(STILL_PNG, "image/png"))

    def test_an_apng_has_acTL_before_the_picture(self):
        self.assertTrue(images.animated(png(IHDR, (b"acTL", b"\0" * 8), (b"IDAT", b"\1"), (b"IEND", b"")), "image/png"))
        self.assertTrue(images.animated(png(IHDR, (b"tEXt", b"x\0y"), (b"acTL", b"\0" * 8), (b"IDAT", b"\1")), "image/png"))

    def test_the_letters_inside_another_chunk_are_not_a_chunk(self):
        self.assertFalse(images.animated(png(IHDR, (b"tEXt", b"Comment\0acTL"), (b"IDAT", b"\1"), (b"IEND", b"")), "image/png"))

    def test_acTL_after_the_picture_is_ignored(self):
        self.assertFalse(images.animated(png(IHDR, (b"IDAT", b"\1"), (b"acTL", b"\0" * 8), (b"IEND", b"")), "image/png"))


class Webp(SimpleTestCase):
    def test_a_still_webp(self):
        self.assertFalse(images.animated(webp((b"VP8 ", b"\1\2\3")), "image/webp"))
        self.assertFalse(images.animated(webp(VP8X(0x10), (b"VP8L", b"\1")), "image/webp"))  # a VP8X with alpha only
        self.assertFalse(images.animated(webp(VP8X(0x2C), (b"ICCP", b"abc"), (b"VP8L", b"\1")), "image/webp"))  # ICC, EXIF and XMP flags

    def test_the_animation_flag(self):
        self.assertTrue(images.animated(webp(VP8X(0x02), (b"ANIM", b"\0" * 6), (b"ANMF", b"\0" * 16)), "image/webp"))
        self.assertTrue(images.animated(webp(VP8X(0x12), (b"VP8L", b"\1")), "image/webp"))  # alpha and animation together

    def test_an_anim_or_anmf_chunk(self):
        self.assertTrue(images.animated(webp((b"ANIM", b"\0" * 6)), "image/webp"))
        self.assertTrue(images.animated(webp(VP8X(0x00), (b"ANMF", b"\0" * 16)), "image/webp"))

    def test_odd_sized_chunks_are_padded(self):
        self.assertTrue(images.animated(webp((b"ICCP", b"abc"), (b"ANIM", b"\0" * 6)), "image/webp"))


class Anything(SimpleTestCase):
    def test_jpeg_and_unknown_types_are_never_animated(self):
        self.assertFalse(images.animated(b"\xff\xd8\xff" + b"acTL" * 10, "image/jpeg"))
        self.assertFalse(images.animated(STILL_PNG, "image/gif"))

    def test_odd_input_never_raises(self):
        for data in (b"", b"\x89PNG\r\n\x1a\n", STILL_PNG[:10], STILL_PNG[:20], b"RIFF", b"RIFF\0\0\0\0WEBP", b"RIFF\0\0\0\0WEBPVP8X",
                     b"RIFF\0\0\0\0WEBPVP8X\xff\xff\xff\xff", png((b"tEXt", b"")) + b"\xff" * 7):
            for kind in ("image/png", "image/webp"):
                self.assertFalse(images.animated(data, kind), (data, kind))

    def test_a_chunk_that_claims_more_than_the_file_has_ends_the_scan(self):
        self.assertFalse(images.animated(b"\x89PNG\r\n\x1a\n" + b"\xff\xff\xff\xffxxxx", "image/png"))
