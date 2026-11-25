"""The haggle GitHub App (docs/22-private-repos.md). A participant installs it on the private repo they ship. During the
week the site reads that repo through it; after the close `manage.py make_repos_public` makes the repo public, because
Unified needs public code.

The app's private key (settings.GITHUB_APP_KEY) never leaves the site's process. Every token made from it covers one
repo and only the permission its job needs, and is revoked as soon as the job is done (GitHub ends it within the hour
anyway): Contents read for the pre-flight and the runner's clone, Administration write only for the one call that makes
a repo public. An installation that covers "All repositories" is refused, so we never hold more than the repos someone
chose."""

import re
import time
from dataclasses import dataclass

import jwt
from django.conf import settings

from . import outbound

API = "https://api.github.com"
READ = {"contents": "read"}
ADMIN = {"administration": "write"}
FULL_NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
TOKEN = re.compile(r"ghs_[A-Za-z0-9]{20,250}")  # the shape of GitHub's installation tokens


@dataclass(frozen=True)
class Installation:
    id: int
    selected: bool  # only the repos they chose; False when they gave it "All repositories"


def configured():
    return bool(settings.GITHUB_APP_ID and settings.GITHUB_APP_KEY)


def install_url():
    """Where a participant installs the app on a repo, or "" when the app isn't set up."""
    return f"https://github.com/apps/{settings.GITHUB_APP_SLUG}/installations/new" if configured() and settings.GITHUB_APP_SLUG else ""


def installation(full_name):
    """The app's installation on "owner/name", or None: not installed there, not set up, or GitHub didn't answer."""
    if not configured() or not _valid(full_name):
        return None
    body = _json(_call("GET", f"{API}/repos/{full_name}/installation", _app_jwt()))
    try:
        return Installation(int(body["id"]), body["repository_selection"] == "selected")
    except (KeyError, TypeError, ValueError):
        return None


def token(found, full_name, permissions):
    """A token for this one repo with only `permissions`, or None. Never for an installation on all their repos."""
    if found is None or not found.selected or not _valid(full_name):
        return None
    body = _json(_call("POST", f"{API}/app/installations/{found.id}/access_tokens", _app_jwt(),
                       json={"repositories": [full_name.split("/")[1]], "permissions": permissions}), 201)
    made = body.get("token") if isinstance(body, dict) else None
    return made if isinstance(made, str) and TOKEN.fullmatch(made) else None


def read_token(full_name):
    """A Contents-read token for this one repo, or None when the app isn't installed on just the repos they chose."""
    return token(installation(full_name), full_name, READ)


def revoke(made):
    """End a token now instead of within the hour. Best effort: if GitHub doesn't answer, it still ends by itself."""
    if made:
        _call("DELETE", f"{API}/installation/token", made)


def make_public(full_name):
    """Make one repo public. "public" once GitHub says it is (made so now, or it already was), else why not:
    "not_installed", "all_repos" (refused, never touched), or "unavailable" (GitHub didn't answer or refused)."""
    found = installation(full_name)
    if found is None:
        return "not_installed"
    if not found.selected:
        return "all_repos"
    admin = token(found, full_name, ADMIN)
    if admin is None:
        return "unavailable"
    try:
        repo = _json(_call("PATCH", f"{API}/repos/{full_name}", admin, json={"private": False}))
    finally:
        revoke(admin)
    return "public" if isinstance(repo, dict) and repo.get("private") is False else "unavailable"


def _app_jwt():
    """Proof that we are the app, for 9 minutes (GitHub allows 10), back-dated a minute for clock drift."""
    now = int(time.time())
    return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": str(settings.GITHUB_APP_ID)}, settings.GITHUB_APP_KEY, algorithm="RS256")


def _call(method, url, bearer, **kwargs):
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {bearer}"}
    try:
        return outbound.get(url, method, headers=headers, **kwargs)
    except outbound.Unreachable:
        return None


def _json(response, status=200):
    """The JSON of an answer with this status; None for no answer, any other status, or a body that isn't JSON."""
    return outbound.json_of(response) if response is not None and response.status_code == status else None


def _valid(full_name):
    """"owner/name" and nothing else: neither part may be "." or "..", which would climb out of /repos/."""
    return isinstance(full_name, str) and FULL_NAME.fullmatch(full_name) is not None and not {".", ".."} & set(full_name.split("/"))
