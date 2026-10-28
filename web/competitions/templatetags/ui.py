import re
from functools import cache
from zlib import crc32

import markdown as md
from django import template
from django.conf import settings
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from competitions.covers import cover_svg, decision_boundary_svg

register = template.Library()

ICON_DIR = settings.BASE_DIR / "assets" / "icons"
AVATAR_COLORS = ("#ec3750", "#ff8c37", "#33d6a6", "#5bc0de", "#338eda", "#a633d6", "#1f2d3d")


@cache
def _icon_markup(name):
    svg = (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8")
    return re.sub(r'\s(width|height|aria-label)="[^"]*"', "", svg)


@register.simple_tag
def icon(name, css="size-6"):
    return mark_safe(_icon_markup(name).replace("<svg ", f'<svg class="{css} shrink-0" aria-hidden="true" ', 1))


@register.simple_tag
def cover(competition):
    return mark_safe(cover_svg(competition.cover, competition.slug))


@register.simple_tag
def scatter_art():
    return mark_safe(decision_boundary_svg())


@register.filter
def initials(handle):
    return "".join(part[0] for part in handle.split("-")[:2]).upper()


@register.filter
def avatar_color(handle):
    return AVATAR_COLORS[crc32(handle.encode()) % len(AVATAR_COLORS)]


@register.filter
def markdown(text):
    return mark_safe(md.markdown(text, extensions=["tables", "fenced_code", "sane_lists"]))


@register.filter
def score(value, competition):
    return f"{value:.{competition.metric.decimals}f}"


@register.simple_tag(takes_context=True)
def nav_class(context, name, active="", idle=""):
    return active if context.get("nav") == name else idle


@register.simple_tag
def site_name():
    return settings.SITE_NAME


@register.filter
def signed(value):
    return format_html("+{}", value) if value > 0 else str(value)
