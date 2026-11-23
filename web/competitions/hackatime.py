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


def projects(slack_id, start, end):
    """[(project name, seconds)] the person tracked from `start` to `end`, most first; None when Hackatime didn't say
    (private stats, no such user, down)."""
    params = {"features": "projects", "start_date": _iso(start), "end_date": _iso(end)}
    try:
        response = outbound.get(URL.format(quote(slack_id, safe="")), params=params)
    except outbound.Unreachable:
        return None
    body = outbound.json_of(response) if response.status_code == 200 else None
    data = body.get("data") if isinstance(body, dict) and isinstance(body.get("data"), dict) else body
    found = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(found, list):
        return None
    tracked = [(p["name"], float(p["total_seconds"])) for p in found
               if isinstance(p, dict) and isinstance(p.get("name"), str) and isinstance(p.get("total_seconds"), (int, float))]
    return sorted(tracked, key=lambda item: -item[1])


def total(slack_id, windows, end):
    """Stats for several projects, each from its own start ({name: start}) to `end`: the seconds add up (time is
    never in two projects). Private, missing or down if any answer was; the trust level from any that said it."""
    answers = [stats(slack_id, start, end, [name]) for name, start in windows.items()]
    for status in ("private", "not_found", "unavailable"):
        if any(answer.status == status for answer in answers):
            return Stats(status)
    return Stats("ok", sum(answer.seconds for answer in answers), next((a.trust for a in answers if a.trust), ""))
