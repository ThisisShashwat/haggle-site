import re
from functools import cache

import markdown as md
from django import template
from django.conf import settings
from django.utils.safestring import mark_safe

from competitions import telescreen
from competitions.models import hours_text

register = template.Library()


@cache
def _svg(name):
    svg = (settings.BASE_DIR / "assets" / "icons" / f"{name}.svg").read_text(encoding="utf-8")
    return re.sub(r'\s(width|height|aria-label)="[^"]*"', "", svg)


@register.simple_tag
def icon(name, css="size-6"):
    """Inline a Hack Club icon so it picks up the text color."""
    return mark_safe(_svg(name).replace("<svg ", f'<svg class="{css} shrink-0" aria-hidden="true" ', 1))


@register.filter
def markdown(text):
    return mark_safe(md.markdown(text, extensions=["tables", "fenced_code"]))


@register.filter
def telescreen_hackatime(rsvp):
    """The person's Hackatime account in Telescreen, or "" when they never connected one. Staff pages only."""
    return telescreen.hackatime(rsvp.hackatime_id)


@register.filter
def hours(value):
    """Hours without trailing zeros (7.5, 10), or "" for none."""
    return "" if value is None else hours_text(value)
