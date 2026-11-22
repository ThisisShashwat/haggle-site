"""Facts about a ship's public GitHub repo, from GitHub's public API. It works without a token at a low rate limit;
GITHUB_TOKEN raises it. The owner and name come from a repo link the Ship form already checked, and the request
URLs are built here."""

import re
from datetime import UTC

from django.conf import settings

from . import outbound

REPO = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
API = "https://api.github.com/repos/{}/{}"
UNKNOWN = {"public": None, "empty": None, "commits": None, "readme": None}


def repo_facts(repo_url, start, end):
    """{"public", "empty", "commits" (made between start and end), "readme"}. Each is True or False (commits a count),
    or None where GitHub couldn't say (rate limited, down, a renamed repo)."""
    match = REPO.fullmatch(repo_url)
    if not match or {".", ".."} & set(match.groups()):  # "..": a path that climbs out of /repos/
        return dict(UNKNOWN)
    base = API.format(*match.groups())
    public = _public(base)
    if not public:  # False: no such public repo (a private one looks the same). None: GitHub didn't say
        return {**UNKNOWN, "public": public}
    commits, empty = _commits(base, start, end)
    return {"public": True, "empty": empty, "commits": commits, "readme": _readme(base)}


def _call(url, method="GET", **kwargs):
    headers = {"Accept": "application/vnd.github+json"}
    if settings.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {settings.GITHUB_TOKEN}"
    try:
        return outbound.get(url, method, headers=headers, **kwargs)
    except outbound.Unreachable:
        return None


def _public(base):
    response = _call(base)
    if response is None or response.status_code not in (200, 404):
        return None
    if response.status_code == 404:
        return False
    body = outbound.json_of(response)
    private = body.get("private") if isinstance(body, dict) else None
    return not private if isinstance(private, bool) else None


def _commits(base, start, end):
    """(commits in the window, whether the repo is empty). One commit a page, so the last page's number is the count."""
    response = _call(base + "/commits", params={"since": _iso(start), "until": _iso(end), "per_page": 1})
    if response is None:
        return None, None
    if response.status_code == 409:  # GitHub's answer for a repo with no commits at all
        return 0, True
    items = outbound.json_of(response) if response.status_code == 200 else None
    if not isinstance(items, list):
        return None, None
    page = re.search(r"[?&]page=(\d+)", response.links.get("last", {}).get("url", ""))
    return (int(page.group(1)) if page else len(items)), False


def _readme(base):
    response = _call(base + "/readme", "HEAD")  # the status says whether there is one; the file itself isn't needed
    return None if response is None or response.status_code not in (200, 404) else response.status_code == 200


def _iso(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
