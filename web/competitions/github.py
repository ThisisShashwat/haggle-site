"""Facts about a ship's GitHub repo, from GitHub's API. It works without a token at a low rate limit; GITHUB_TOKEN
raises it. A private repo is read through the haggle GitHub App (github_app.py) with a read token for that repo alone,
which the Snapshot carries for the reads after the first. The owner and name come from a repo link the Ship form
already checked, and the request URLs are built here. `repo_facts` is the hours check's quick look. `snapshot`,
`compare` and `commits_since` are the pre-flight's: they read the repo at one pinned commit, so the code we check is
the code we run."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import quote

import requests
from django.conf import settings

from . import github_app, outbound

REPO = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
FULL_NAME = re.compile(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
MOVED = re.compile(r"https://api\.github\.com/repositories/\d+")  # where GitHub says a renamed repo went
SHA = re.compile(r"[0-9a-f]{40}")
API = "https://api.github.com/repos/{}/{}"
UNKNOWN = {"public": None, "empty": None, "commits": None, "readme": None}
BAD_SHAPE = (KeyError, IndexError, TypeError, ValueError, AttributeError)  # what reading a JSON answer of the wrong shape raises
MAX_FILE_BYTES = 300_000
MAX_READMES = 5  # a repo can hold any number of files named readme*; these are read in name order
READ = ("predict.py", "requirements.txt", ".gitattributes", ".gitignore")  # the top-level files read, besides the READMEs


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


@dataclass
class Snapshot:
    """Status "ok"; "missing" (no such repo we can read: not there, or private without the haggle app); "app_all" (private,
    and the app was given all their repos: refused); "empty" (no commits); "unavailable" (GitHub didn't answer, or
    answered something we can't read)."""

    status: str
    repo_id: int | None = None
    full_name: str = ""  # "owner/name" as GitHub has it now, after a rename
    fork_of: str = ""  # the parent's "owner/name" when the repo is a fork
    template: str = ""  # the template's "owner/name" when the repo was made from one
    created_at: datetime | None = None  # timezone-aware, UTC
    size_kb: int | None = None
    commit: str = ""  # the head of the default branch, 40 lowercase hex: every later read is at this commit
    root_commit: str = ""  # the oldest commit reachable from `commit`; equal to it when there is only one
    total_commits: int | None = None
    tree: list = field(default_factory=list)  # (path, size in bytes) of every file at `commit`
    tree_truncated: bool = False  # GitHub cut the tree short, so `tree` is not every file
    files: dict = field(default_factory=dict)  # path -> bytes, for the files in READ and the READMEs, each cut at MAX_FILE_BYTES
    cut: set = field(default_factory=set)  # the paths in `files` that were cut
    private: bool = False  # read through the haggle GitHub App: GitHub hides it from everyone else
    token: str = ""  # the app's read token for this repo alone, for the reads after the first; revoke it when done


def repo_name(repo_url):
    """"owner/name" from a repo link, or ""."""
    match = REPO.fullmatch(repo_url or "")
    return "/".join(match.groups()) if match and _base("/".join(match.groups())) else ""


def is_public(full_name):
    """Whether anyone can see "owner/name": False for a private or deleted repo, None when GitHub didn't say (down, or
    the repo was renamed)."""
    base = _base(full_name)
    return _public(base) if base else False


def seen_by_id(repo_id):
    """How the repo with this id looks now, whatever it's called: (True, "owner/name") when public, (False, "") when
    GitHub hides it (private or deleted), (None, "") when GitHub didn't say."""
    response = _call(f"https://api.github.com/repositories/{int(repo_id)}")
    if response is None or response.status_code not in (200, 404):
        return None, ""
    if response.status_code == 404:
        return False, ""
    body = outbound.json_of(response)
    try:
        return (False, "") if body["private"] else (True, body["full_name"])
    except BAD_SHAPE:
        return None, ""


def snapshot(repo_url):
    """The repo at the head of its default branch. When a step fails after the repo itself was read, the Snapshot
    is "unavailable" but keeps what was read, so the caller still knows the repo's id. The caller revokes `token`."""
    snap, branch = _find_repo(repo_url)
    if snap.status == "missing":  # no such repo, or a private one: try the haggle GitHub App
        snap, branch = _through_app(repo_url)
    if snap.status != "ok":
        return snap
    try:
        _read_rest(snap, branch)
    except Exception:  # the caller never gets the token to revoke
        github_app.revoke(snap.token)
        raise
    return snap


def _read_rest(snap, branch):
    base = _base(snap.full_name)
    snap.status = _read_history(snap, base, branch)
    if snap.status != "ok":
        return
    snap.status = _read_tree(snap, base)
    if snap.status == "ok":
        snap.files, snap.cut = _read_files(base, snap.commit, snap.tree, snap.token)


def _through_app(repo_url):
    """A repo GitHub hides from us, read through the haggle GitHub App when they installed it on just the repos they
    chose. "missing" when it isn't installed there; "app_all" when it was given all their repos; "unavailable" when
    GitHub didn't say."""
    name = repo_name(repo_url)
    found = github_app.installation(name)
    if found is None:
        return Snapshot("unavailable"), ""
    if not found:
        return Snapshot("missing"), ""
    if not found.selected:
        return Snapshot("app_all"), ""
    token = github_app.token(found, name, github_app.READ)
    if not token:
        return Snapshot("unavailable"), ""
    snap, branch = _find_repo(repo_url, token)
    if snap.status != "ok":
        github_app.revoke(token)
        return snap, branch
    snap.token = token
    return snap, branch


def compare(full_name, base, head, token=""):
    """(commits from `base` to `head`, lines changed in them), or (None, None) when GitHub can't say. GitHub lists
    at most 300 changed files, so for a bigger change the lines are a floor."""
    repo = _base(full_name)
    if repo is None or not (_is_sha(base) and _is_sha(head)):
        return None, None
    body = _body(_call(f"{repo}/compare/{base}...{head}", token=token))
    try:
        return body["ahead_by"], sum(changed["changes"] for changed in body["files"])
    except BAD_SHAPE:
        return None, None


def commits_since(full_name, commit, since, token=""):
    """How many commits reachable from `commit` were made at or after `since` (a datetime), or None when GitHub can't say."""
    repo = _base(full_name)
    if repo is None or not _is_sha(commit):
        return None
    response = _call(f"{repo}/commits", params={"sha": commit, "since": _iso(since), "per_page": 1}, token=token)
    items = _body(response)
    return _count(response, len(items)) if isinstance(items, list) else None


def _call(url, method="GET", accept="application/vnd.github+json", token="", **kwargs):
    """`token`: a private repo's read token from the haggle app; otherwise GITHUB_TOKEN, if set."""
    headers = {"Accept": accept}
    if token or settings.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {token or settings.GITHUB_TOKEN}"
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
    return _count(response, len(items)), False


def _readme(base):
    response = _call(base + "/readme", "HEAD")  # the status says whether there is one; the file itself isn't needed
    return None if response is None or response.status_code not in (200, 404) else response.status_code == 200


def _base(full_name):
    """The API address of "owner/name", or None for anything else. Neither part may be "." or "..": a path that climbs out of /repos/."""
    match = FULL_NAME.fullmatch(full_name) if isinstance(full_name, str) else None
    return API.format(*match.groups()) if match and not {".", ".."} & set(match.groups()) else None


def _is_sha(text):
    return isinstance(text, str) and SHA.fullmatch(text) is not None


def _body(response):
    """The JSON of a 200 answer. None for no answer, any other status, or a body that isn't JSON."""
    return outbound.json_of(response) if response is not None and response.status_code == 200 else None


def _count(response, alone):
    """The number of items in a list asked for one item a page: the last page's number, `alone` when there is no later page,
    None when there is a later page but GitHub didn't say where the last one is."""
    page = re.search(r"[?&]page=(\d+)", response.links.get("last", {}).get("url", ""))
    if page:
        return int(page.group(1))
    return None if "next" in response.links else alone


def _find_repo(repo_url, token=""):
    """(Snapshot, default branch). Status "ok" with the repo's facts filled in, or just the failing status. A private
    repo is "missing" unless it is read with the app's `token`."""
    match = REPO.fullmatch(repo_url)
    base = _base("/".join(match.groups())) if match else None
    if base is None:
        return Snapshot("missing"), ""
    response = _call(base, token=token)
    if response is not None and response.status_code == 301:  # renamed or moved: follow it once
        moved = outbound.json_of(response)
        url = moved.get("url", "") if isinstance(moved, dict) else ""
        response = _call(url, token=token) if isinstance(url, str) and MOVED.fullmatch(url) else None
    if response is None or response.status_code not in (200, 404):
        return Snapshot("unavailable"), ""
    if response.status_code == 404:
        return Snapshot("missing"), ""
    return _read_repo(outbound.json_of(response), bool(token))


def _read_repo(body, through_app):
    try:
        if body["private"] and not through_app:
            return Snapshot("missing"), ""
        snap = Snapshot(
            "ok", repo_id=body["id"], full_name=body["full_name"], size_kb=body["size"], private=bool(body["private"]),
            fork_of=(body.get("parent") or {}).get("full_name", "") if body["fork"] else "",
            template=(body.get("template_repository") or {}).get("full_name", ""),
            created_at=datetime.fromisoformat(body["created_at"]).astimezone(UTC),
        )
        branch = body["default_branch"]
    except BAD_SHAPE:
        return Snapshot("unavailable"), ""
    return (snap, branch) if _base(snap.full_name) else (Snapshot("unavailable"), "")


def _first_sha(response):
    """The sha of the first commit in a commits answer, or "" when there isn't one or it isn't a sha."""
    try:
        sha = _body(response)[0]["sha"]
    except BAD_SHAPE:
        return ""
    return sha if _is_sha(sha) else ""


def _read_history(snap, base, branch):
    """Fills in commit, total_commits and root_commit. Returns "ok", "empty" or "unavailable"."""
    response = _call(base + "/commits", params={"sha": branch, "per_page": 1}, token=snap.token)
    if response is not None and response.status_code == 409:  # GitHub's answer for a repo with no commits at all
        return "empty"
    snap.commit = _first_sha(response)
    if not snap.commit:
        return "unavailable"
    snap.total_commits = _count(response, 1)  # one commit a page, so the last page's number is the count
    if not snap.total_commits:
        return "unavailable"
    if snap.total_commits == 1:
        snap.root_commit = snap.commit
    else:  # the last page of the same list, pinned to the head so a push in between can't shift it
        snap.root_commit = _first_sha(_call(base + "/commits", params={"sha": snap.commit, "per_page": 1, "page": snap.total_commits}, token=snap.token))
    return "ok" if snap.root_commit else "unavailable"


def _read_tree(snap, base):
    """Fills in tree and tree_truncated. Returns "ok" or "unavailable"."""
    body = _body(_call(f"{base}/git/trees/{snap.commit}", params={"recursive": 1}, token=snap.token))
    try:
        tree = [(item["path"], item["size"]) for item in body["tree"] if item["type"] == "blob"]
        truncated = bool(body["truncated"])
    except BAD_SHAPE:
        return "unavailable"
    snap.tree, snap.tree_truncated = tree, truncated
    return "ok"


def _read_files(base, commit, tree, token=""):
    """({path: bytes}, {paths that were cut}) for the files worth reading, fetched all at once. A file that can't be fetched is left out."""
    top = {path for path, _ in tree if "/" not in path}  # nothing in subfolders
    readmes = sorted(path for path in top if path.lower().startswith("readme"))[:MAX_READMES]
    paths = [path for path in READ if path in top] + readmes
    with ThreadPoolExecutor() as pool:
        fetched = dict(zip(paths, pool.map(lambda path: _fetch_file(base, commit, path, token), paths)))
    got = {path: result for path, result in fetched.items() if result}
    return {path: data for path, (data, _) in got.items()}, {path for path, (_, was_cut) in got.items() if was_cut}


def _fetch_file(base, commit, path, token=""):
    """(the file's bytes cut at MAX_FILE_BYTES, whether they were cut), or None when GitHub didn't give the file.
    The body is streamed and dropped after one byte more than the limit, so a huge file costs little."""
    response = _call(f"{base}/contents/{quote(path)}", params={"ref": commit}, accept="application/vnd.github.raw", stream=True, token=token)
    if response is None:
        return None
    try:
        if response.status_code != 200:
            return None
        data = b""
        for chunk in response.iter_content(65536):
            data += chunk
            if len(data) > MAX_FILE_BYTES:
                break
    except requests.RequestException:  # the connection dropped part way through the body
        return None
    finally:
        response.close()
    return data[:MAX_FILE_BYTES], len(data) > MAX_FILE_BYTES


def _iso(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
