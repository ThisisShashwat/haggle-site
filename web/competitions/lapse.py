"""Lapse timelapses by id, from the public API (no key). The id is parsed out of the link a person pastes and the
request URL is built here, so a pasted link never decides where we connect. The link format and the success answer
were read from Lapse's public source and never seen live (docs/18-hours.md)."""

import re
from dataclasses import dataclass

from . import outbound

URL = "https://api.lapse.hackclub.com/api/timelapse/query"
LINK = re.compile(r"https://lapse\.hackclub\.com/timelapse/([A-Za-z0-9_-]{1,64})/?(?:[?#]\S*)?")


@dataclass
class Timelapse:
    status: str  # ok; not_found (no such timelapse, or it failed processing); unavailable (down or an answer we can't read)
    owner: str = ""  # the owner's Slack id
    seconds: float = 0


def parse(text):
    """The id inside a Lapse link, or None when the text is not a link to a timelapse on lapse.hackclub.com."""
    match = LINK.fullmatch(text.strip())
    return match.group(1) if match else None


def link(timelapse_id):
    """The timelapse's page on Lapse, rebuilt from its id, so a stored link's extra query or fragment never reaches a page."""
    return f"https://lapse.hackclub.com/timelapse/{timelapse_id}"


def timelapse(timelapse_id):
    try:
        response = outbound.get(URL, params={"id": timelapse_id})
    except outbound.Unreachable:
        return Timelapse("unavailable")
    return _read(outbound.json_of(response))


def _read(body):
    """Lapse answers HTTP 200 even when nothing is found, so the verdict is in the body: {"ok": false, "error": "NOT_FOUND"}."""
    if not isinstance(body, dict):
        return Timelapse("unavailable")
    if body.get("ok") is False:
        return Timelapse("not_found" if body.get("error") == "NOT_FOUND" else "unavailable")
    item = (body.get("data") if isinstance(body.get("data"), dict) else {}).get("timelapse")
    if not isinstance(item, dict):
        return Timelapse("unavailable")
    if item.get("visibility") == "FAILED_PROCESSING":
        return Timelapse("not_found")
    owner = item.get("owner", {}).get("slackId") if isinstance(item.get("owner"), dict) else ""
    seconds = item.get("duration")
    return Timelapse("ok", owner if isinstance(owner, str) else "",
                     seconds if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else 0)
