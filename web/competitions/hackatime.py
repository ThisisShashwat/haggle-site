"""Hackatime hours for a person over a window, from the public stats API (no key). The total is Hackatime's own:
a total for several projects is asked for, never added up here, because overlapping time must count once.
The success answer was read from Hackatime's public source and never seen live (docs/18-hours.md)."""

from dataclasses import dataclass
from datetime import UTC
from urllib.parse import quote

from . import outbound

URL = "https://hackatime.hackclub.com/api/v1/users/{}/stats"


@dataclass
class Stats:
    status: str  # ok; private (public stats are off); not_found (no such user); unavailable (down or an answer we can't read)
    seconds: float = 0
    trust: str = ""  # Hackatime's trust level for the person, "" when it didn't say


def stats(slack_id, start, end, projects):
    """The person's coding time in the named projects from `start` to `end` (datetimes)."""
    params = {"features": "projects", "start_date": _iso(start), "end_date": _iso(end), "filter_by_project": ",".join(projects)}
    try:
        response = outbound.get(URL.format(quote(slack_id, safe="")), params=params)
    except outbound.Unreachable:
        return Stats("unavailable")
    if response.status_code in (403, 404):
        return Stats("private" if response.status_code == 403 else "not_found")
    return _read(outbound.json_of(response)) if response.status_code == 200 else Stats("unavailable")


def _read(body):
    """Both shapes Hackatime has: {"data": {"total_seconds", ...}, "trust_factor": {"trust_level"}} and a bare {"total_seconds"}."""
    if not isinstance(body, dict):
        return Stats("unavailable")
    data = body["data"] if isinstance(body.get("data"), dict) else body
    seconds = data.get("total_seconds")
    if not (isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and seconds >= 0):
        return Stats("unavailable")
    trust = body["trust_factor"].get("trust_level") if isinstance(body.get("trust_factor"), dict) else ""
    return Stats("ok", seconds, trust if isinstance(trust, str) else "")


def _iso(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
