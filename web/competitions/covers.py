"""Generated SVG cover art, one style per competition. Seeded by slug, so covers never change."""

import math
import random
from functools import cache

RED, ORANGE, YELLOW, GREEN, CYAN, BLUE, PURPLE = (
    "#ec3750", "#ff8c37", "#f1c40f", "#33d6a6", "#5bc0de", "#338eda", "#a633d6",
)
INK, STEEL, NIGHT, WASH = "#1f2d3d", "#273444", "#17171d", "#f9fafc"
BRIGHT = (RED, ORANGE, YELLOW, GREEN, CYAN, BLUE, PURPLE)


def _svg(body, background, width=320, height=180):
    return (
        f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid slice" '
        f'aria-hidden="true" xmlns="http://www.w3.org/2000/svg" class="size-full">'
        f'<rect width="{width}" height="{height}" fill="{background}"/>{body}</svg>'
    )


def _polygon(cx, cy, radius, sides, rotation=0, inner=None):
    points = []
    steps = sides * 2 if inner else sides
    for i in range(steps):
        r = inner if inner and i % 2 else radius
        a = rotation + math.pi * 2 * i / steps - math.pi / 2
        points.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    return " ".join(points)


def _shape(kind, x, y, size, color, rotation=0, opacity=1.0):
    style = f'fill="{color}" opacity="{opacity:.2f}"'
    if kind == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{size:.1f}" {style}/>'
    if kind == "square":
        return (
            f'<rect x="{x - size:.1f}" y="{y - size:.1f}" width="{size * 2:.1f}" height="{size * 2:.1f}" '
            f'rx="3" transform="rotate({math.degrees(rotation):.0f} {x:.1f} {y:.1f})" {style}/>'
        )
    sides, inner = {"triangle": (3, None), "hexagon": (6, None), "star": (5, size * 0.45)}[kind]
    return f'<polygon points="{_polygon(x, y, size, sides, rotation, inner)}" {style}/>'


def _pulse(rng):
    cell, gap, cols, rows = 9, 3, 24, 7
    x0, y0 = (320 - cols * (cell + gap) + gap) / 2, (180 - rows * (cell + gap) + gap) / 2
    padded_row = 4
    cells = []
    for r in range(rows):
        for c in range(cols):
            x, y = x0 + c * (cell + gap), y0 + r * (cell + gap)
            if r == padded_row:
                cells.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{YELLOW}" opacity=".8"/>')
                continue
            daytime = math.sin(math.pi * max(0, c - 7) / 17) if c > 7 else 0
            level = daytime * rng.random() + (0.2 if rng.random() < 0.08 else 0)
            fill, opacity = (RED, 0.25 + 0.75 * level) if level > 0.18 else (STEEL, 1)
            cells.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{fill}" opacity="{opacity:.2f}"/>')
    band_y = y0 + padded_row * (cell + gap) - 4
    band = (
        f'<rect x="{x0 - 5}" y="{band_y}" width="{cols * (cell + gap) + 7}" height="{cell + 8}" rx="5" '
        f'fill="none" stroke="{YELLOW}" stroke-width="1.5" stroke-dasharray="4 3"/>'
    )
    return _svg("".join(cells) + band, INK)


def _digits(rng):
    glyphs = []
    cols, rows, target = 12, 5, (2, 7)
    for r in range(rows):
        for c in range(cols):
            x, y = 26 + c * 24.5, 44 + r * 28
            digit = rng.randint(0, 9)
            if (r, c) == target:
                glyphs.append(f'<rect x="{x - 10}" y="{y - 20}" width="21" height="27" rx="4" fill="none" stroke="{RED}" stroke-width="2"/>')
                glyphs.append(f'<text x="{x}" y="{y}" fill="{RED}" text-anchor="middle">{digit}</text>')
            else:
                glyphs.append(f'<text x="{x}" y="{y}" fill="#fff" opacity="{0.06 + rng.random() * 0.4:.2f}" text-anchor="middle">{digit}</text>')
    body = f'<g font-family="ui-monospace, monospace" font-size="20" font-weight="700">{"".join(glyphs)}</g>'
    return _svg(body, NIGHT)


def _shapes(rng):
    kinds = ("circle", "square", "triangle", "star", "hexagon")
    body = []
    for i in range(16):
        shifted = i % 3 == 0
        body.append(_shape(
            rng.choice(kinds), rng.uniform(20, 300), rng.uniform(20, 160), rng.uniform(10, 24),
            rng.choice(BRIGHT), rng.uniform(0, math.pi), 0.3 if shifted else 1,
        ))
    return _svg("".join(body), WASH)


def _dots(rng):
    count = 37
    dots = "".join(
        f'<circle cx="{rng.uniform(14, 306):.1f}" cy="{rng.uniform(14, 166):.1f}" r="{rng.uniform(3, 7):.1f}" '
        f'fill="#fff" opacity="{rng.uniform(0.55, 1):.2f}"/>'
        for _ in range(count)
    )
    badge = (
        f'<rect x="252" y="128" width="54" height="36" rx="10" fill="#fff"/>'
        f'<text x="279" y="153" fill="{BLUE}" font-size="20" font-weight="700" text-anchor="middle" '
        f'font-family="Phantom Sans, sans-serif">{count}</text>'
    )
    return _svg(dots + badge, BLUE)


def _boxes(rng):
    items = (("circle", 70, 95, 26, YELLOW, 0.93), ("hexagon", 165, 80, 30, GREEN, 0.88), ("triangle", 252, 105, 28, ORANGE, 0.71))
    body = []
    for kind, x, y, size, color, iou in items:
        pad = size + 7
        body.append(_shape(kind, x, y, size, color, rng.uniform(0, 0.6)))
        body.append(
            f'<rect x="{x - pad}" y="{y - pad}" width="{pad * 2}" height="{pad * 2}" fill="none" '
            f'stroke="#fff" stroke-width="1.5" stroke-dasharray="5 3"/>'
            f'<rect x="{x - pad}" y="{y - pad - 15}" width="34" height="15" fill="{RED}"/>'
            f'<text x="{x - pad + 17}" y="{y - pad - 4}" fill="#fff" font-size="10" font-weight="700" '
            f'text-anchor="middle" font-family="ui-monospace, monospace">{iou:.2f}</text>'
        )
    return _svg("".join(body), INK)


STYLES = {"pulse": _pulse, "digits": _digits, "shapes": _shapes, "dots": _dots, "boxes": _boxes}


@cache
def cover_svg(style, seed):
    return STYLES[style](random.Random(seed))


@cache
def decision_boundary_svg(seed="haggle", width=360, height=240):
    rng = random.Random(seed)

    def boundary(x):
        return height * 0.52 + 46 * math.sin(x / 58) - (x - width / 2) * 0.12

    points = []
    for _ in range(90):
        x, y = rng.uniform(16, width - 16), rng.uniform(16, height - 16)
        above = y < boundary(x)
        if rng.random() < 0.06:
            above = not above
        color = BLUE if above else RED
        points.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{color}" opacity=".9"/>')
    curve = " ".join(f"{x},{boundary(x):.1f}" for x in range(0, width + 1, 6))
    grid = "".join(
        f'<line x1="{x}" y1="0" x2="{x}" y2="{height}" stroke="#e0e6ed"/>' for x in range(0, width + 1, 40)
    ) + "".join(
        f'<line x1="0" y1="{y}" x2="{width}" y2="{y}" stroke="#e0e6ed"/>' for y in range(0, height + 1, 40)
    )
    body = (
        f"{grid}<polyline points=\"{curve}\" fill=\"none\" stroke=\"{INK}\" stroke-width=\"2.5\" "
        f"stroke-dasharray=\"7 5\" stroke-linecap=\"round\"/>{''.join(points)}"
    )
    return (
        f'<svg viewBox="0 0 {width} {height}" aria-hidden="true" xmlns="http://www.w3.org/2000/svg" '
        f'class="size-full">{body}</svg>'
    )
