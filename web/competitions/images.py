"""Is an uploaded screenshot an animation? Plain byte checks on the file's own chunks: nothing is decoded, nothing
raised on odd input. JPEG can't animate, so only PNG (APNG) and WebP are looked at."""

PNG_HEADER = 8
WEBP_HEADER = 12
WEBP_ANIMATION_FLAG = 0x02  # in the first byte of the VP8X chunk's data


def animated(data, kind):
    if kind == "image/png":
        return _animated_png(data)
    if kind == "image/webp":
        return _animated_webp(data)
    return False


def _animated_png(data):
    """An APNG has an acTL chunk before its first IDAT. Chunks: 4 bytes length, 4 bytes type, data, 4 bytes CRC."""
    position = PNG_HEADER
    while position + 8 <= len(data):
        kind = data[position + 4:position + 8]
        if kind == b"acTL":
            return True
        if kind == b"IDAT":
            return False
        position += 12 + int.from_bytes(data[position:position + 4], "big")
    return False


def _animated_webp(data):
    """The VP8X header's animation flag, or an ANIM or ANMF chunk, before the picture's own data (VP8 or VP8L).
    Chunks: 4 bytes type, 4 bytes length (little endian), data padded to an even length."""
    position = WEBP_HEADER
    while position + 8 <= len(data):
        kind, size = data[position:position + 4], int.from_bytes(data[position + 4:position + 8], "little")
        if kind in (b"ANIM", b"ANMF"):
            return True
        if kind == b"VP8X" and data[position + 8:position + 9] and data[position + 8] & WEBP_ANIMATION_FLAG:
            return True
        if kind in (b"VP8 ", b"VP8L"):
            return False
        position += 8 + size + size % 2
    return False
