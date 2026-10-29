"""First-party analytics: events from the browser beacon and from the server. No IP addresses, no third-party calls."""

import json
from urllib.parse import urlparse

import pytz
from django.utils import timezone
from user_agents import parse as parse_ua

from .models import Event, Visitor

# What the browser may report. Server-only events (rsvp_submit, auth_*, slack_*) cannot be sent from the page.
BROWSER_EVENTS = {
    "pageview", "engage", "speed", "scroll", "section", "click", "outbound", "dead_click", "rage_click",
    "hover", "faq", "copy", "print", "email_focus", "email_typed", "email_paste", "email_invalid",
    "email_blur", "rsvp_click", "js_error",
}
TZ_COUNTRY = {tz: cc for cc, zones in pytz.country_timezones.items() for tz in zones}
# Old timezone names some browsers still report (Chrome says Asia/Calcutta for India).
TZ_COUNTRY |= {"Asia/Calcutta": "IN", "Asia/Katmandu": "NP", "Asia/Saigon": "VN", "Asia/Rangoon": "MM",
               "Europe/Kiev": "UA", "America/Buenos_Aires": "AR", "America/Godthab": "GL", "Atlantic/Faeroe": "FO",
               "Africa/Asmera": "ER", "America/Indianapolis": "US", "America/Louisville": "US", "Pacific/Enderbury": "KI"}


def _clip(value, length=300):
    return str(value or "")[:length]


def _clean(data):
    """Keep at most 40 flat values from the client, strings clipped."""
    if not isinstance(data, dict):
        return {}
    flat = {k: v for k, v in data.items() if isinstance(v, (str, int, float, bool)) and v != ""}
    return {_clip(k, 30): _clip(v) if isinstance(v, str) else v for k, v in list(flat.items())[:40]}


def _device(ua):
    return "mobile" if ua.is_mobile else "tablet" if ua.is_tablet else "desktop"


def _country(request, tz, lang):
    """Cloudflare's country header if the site sits behind Cloudflare, else the timezone's country,
    else the region in the browser language (en-IN gives IN)."""
    header = request.headers.get("CF-IPCountry", "")
    if len(header) == 2 and header not in ("XX", "T1"):
        return header
    region = lang.replace("_", "-").split("-")[-1].upper() if "-" in lang or "_" in lang else ""
    return TZ_COUNTRY.get(tz) or (region if len(region) == 2 else "")


def _first_touch(request, ua, page):
    ref = urlparse(page.get("ref", "")).netloc
    tz = _clip(page.get("tz"), 64)
    lang = _clip(page.get("lang") or request.headers.get("Accept-Language", "").split(",")[0], 35)
    return {
        "landing_path": _clip(page.get("path") or request.path),
        "referrer": "" if ref == request.get_host() else _clip(ref),
        "utm_source": _clip(page.get("utm_source"), 100),
        "utm_medium": _clip(page.get("utm_medium"), 100),
        "utm_campaign": _clip(page.get("utm_campaign"), 100),
        "timezone": tz,
        "country": _country(request, tz, lang),
        "language": lang,
        "device": _device(ua),
        "browser": _clip(ua.browser.family, 50),
        "browser_version": _clip(ua.browser.version_string.split(".")[0], 20),
        "os": _clip(ua.os.family, 50),
        "os_version": _clip(ua.os.version_string, 20),
        "device_model": _clip(" ".join(filter(None, (ua.device.brand, ua.device.model))), 60),
        "screen": _clip(page.get("screen"), 20),
    }


def visitor(request, page=None):
    """This request's visitor, created on first sight. Fills timezone and country later if the first hit lacked them."""
    ua = parse_ua(request.headers.get("User-Agent", ""))
    first = _first_touch(request, ua, page or {})
    found, created = Visitor.objects.get_or_create(id=request.vid, defaults=first)
    if not created:
        found.last_seen = timezone.now()
        if not found.timezone and first["timezone"]:
            found.timezone, found.country, found.screen = first["timezone"], first["country"], first["screen"]
        found.save()
    return found


def _skip(request):
    """Admins, bots and headless browsers are not counted."""
    ua = parse_ua(request.headers.get("User-Agent", ""))
    return request.user.is_staff or ua.is_bot or "Headless" in ua.browser.family


def track(request, name, **data):
    """Record a server-side event (form posts, sign-in, Slack)."""
    if _skip(request):
        return
    Event.objects.create(visitor=visitor(request), session=request.sid, name=name, path=request.path, data=_clean(data))


def ingest(request):
    """Record one event from the browser beacon. Bad or unknown input is dropped silently."""
    try:
        payload = json.loads(request.body[:8192])
    except ValueError:
        return
    if not isinstance(payload, dict) or payload.get("name") not in BROWSER_EVENTS or _skip(request):
        return
    data, path = _clean(payload.get("data")), _clip(payload.get("path"))
    page = {**data, "path": path} if payload["name"] == "pageview" else None
    Event.objects.create(visitor=visitor(request, page), session=request.sid, name=payload["name"], path=path, data=data)
