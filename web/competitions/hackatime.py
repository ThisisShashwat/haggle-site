"""Hackatime hours for a person over a window, from the public stats API (no key). The total is Hackatime's own:
a total for several projects is asked for, never added up here, because overlapping time must count once.
The success answer was read from Hackatime's public source and never seen live (docs/18-hours.md)."""

from dataclasses import dataclass
from datetime import UTC
from urllib.parse import quote

from . import outbound

URL = "https://hackatime.hackclub.com/api/v1/users/{}/stats"
# With the person's own OAuth token (they connected Hackatime): works even when their public stats are off. Its
# projects endpoint honours start/end and a projects filter (since/until are silently ignored: tested 2026-11-24,
# where start/end with one project gave exactly the public stats' hours).
AUTHED = "https://hackatime.hackclub.com/api/v1/authenticated/{}"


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


def projects(slack_id, start, end, token=None):
    """[(project name, seconds)] the person tracked from `start` to `end`, most first; None when Hackatime didn't say
    (private stats and no token, no such user, down). Their own token first, then the public stats."""
    found = _authed_projects(token, start, end) if token else None
    if found is None and slack_id:
        found = _public_projects(slack_id, start, end)
    return None if found is None else sorted(found, key=lambda item: -item[1])


def _public_projects(slack_id, start, end):
    params = {"features": "projects", "start_date": _iso(start), "end_date": _iso(end)}
    try:
        response = outbound.get(URL.format(quote(slack_id, safe="")), params=params)
    except outbound.Unreachable:
        return None
    body = outbound.json_of(response) if response.status_code == 200 else None
    data = body.get("data") if isinstance(body, dict) and isinstance(body.get("data"), dict) else body
    return _named_seconds(data.get("projects") if isinstance(data, dict) else None)


def _authed_projects(token, start, end, names=()):
    """[(name, seconds)] from the person's token, or None (a revoked token, down, an odd answer)."""
    params = {"start": _iso(start), "end": _iso(end)} | ({"projects": ",".join(names)} if names else {})
    try:
        response = outbound.get(AUTHED.format("projects"), params=params, headers={"Authorization": f"Bearer {token}"})
    except outbound.Unreachable:
        return None
    body = outbound.json_of(response) if response.status_code == 200 else None
    return _named_seconds(body.get("projects") if isinstance(body, dict) else None)


def _named_seconds(found):
    if not isinstance(found, list):
        return None
    return [(p["name"], float(p["total_seconds"])) for p in found
            if isinstance(p, dict) and isinstance(p.get("name"), str) and isinstance(p.get("total_seconds"), (int, float))
            and not isinstance(p.get("total_seconds"), bool) and p["total_seconds"] >= 0]


def _seconds_of(name, found):
    """Only the asked-for project's seconds (case aside): an answer that ignored the filter must not add the rest."""
    return sum(seconds for project, seconds in found if project.lower() == name.lower())


def trust(token):
    """The person's Hackatime trust level from their token ("" when it didn't say)."""
    try:
        response = outbound.get(AUTHED.format("me"), headers={"Authorization": f"Bearer {token}"})
    except outbound.Unreachable:
        return ""
    body = outbound.json_of(response) if response.status_code == 200 else None
    level = body.get("trust_factor", {}).get("trust_level") if isinstance(body, dict) and isinstance(body.get("trust_factor"), dict) else ""
    return level if isinstance(level, str) else ""


def total(slack_id, windows, end, token=None):
    """Stats for several projects, each from its own start ({name: start}) to `end`: the seconds add up (time is
    never in two projects). With the person's token when it answers, else the public stats by Slack id. Private,
    missing or down if any public answer was; the trust level from whichever said it."""
    if token:
        answers = {name: _authed_projects(token, start, end, [name]) for name, start in windows.items()}
        if all(answer is not None for answer in answers.values()):
            return Stats("ok", sum(_seconds_of(name, answer) for name, answer in answers.items()), trust(token))
    if not slack_id:
        return Stats("unavailable")
    answers = [stats(slack_id, start, end, [name]) for name, start in windows.items()]
    for status in ("private", "not_found", "unavailable"):
        if any(answer.status == status for answer in answers):
            return Stats(status)
    return Stats("ok", sum(answer.seconds for answer in answers), next((a.trust for a in answers if a.trust), ""))
