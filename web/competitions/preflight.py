"""Pre-flight: between pressing Ship and the queue (docs/19-ship-checks.md, "What happens to one ship").

`check` reads the repo at one pinned commit, runs the plain rules, compares it with other ships, reads Hackatime,
then asks the AI, and stores everything on the draft. `go` queues the draft, or holds it for a person when the AI is
certain the code is malicious (the owner still sees "queued"). Outside calls run in threads with no database
access; every query stays in the request's own thread.
"""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from rsvp.models import RSVP

from . import ai, github, hackatime, issues, lapse, notify, rules, ships
from .models import Ship

TEXT_FILES = ("predict.py", "requirements.txt")
PREDICT_CHARS = 30_000


@dataclass
class Outside:
    """What the threads bring back besides the snapshot."""
    stats: hackatime.Stats | None
    commits: int | None
    lines: int | None
    lapses: list  # a lapse.Timelapse per readable Lapse link


def check(ship, competition):
    """Fill a draft's pre-flight fields and findings, and save it. It stays a draft."""
    snap = github.snapshot(ship.repo_url)
    findings = _repo_status(snap)
    if snap.commit:
        _pin(ship, snap)
        findings += _rules(ship, snap, competition)
    if not issues.blocked(findings):
        findings += _against_others(ship, competition)
        previous = _previous(ship, competition)
        findings += _hours_and_work(ship, competition, snap, previous)
        findings += _person(ship.rsvp)
        status, found = _ai(ship, competition, snap, findings)
        ship.ai_status = status
        findings += found
    ship.findings, ship.checked_at = findings, timezone.now()
    ship.save()
    return ship


def go(ship, competition):
    """Queue a checked draft. Returns None, or why it can't go. Held when the AI is certain it's malicious."""
    with transaction.atomic():
        RSVP.objects.select_for_update().get(pk=ship.rsvp_id)
        ship.refresh_from_db()
        if ship.status != Ship.DRAFT:
            return None  # a double click: it already went
        reason = ships.why_not(ship.rsvp, competition)
        if reason or issues.blocked(ship.findings):
            return reason or "Fix the problems marked as blockers first."
        ship.status = Ship.HELD if hold(ship.findings) else Ship.QUEUED
        ship.created = timezone.now()  # the queue and the daily count go by when it was shipped, not checked
        ship.save(update_fields=["status", "created"])
    notify.shipped(ship)
    return None


def hold(findings):
    """Held for a person only when the AI names suspicious code with certainty."""
    return any(f["code"] == "suspicious_code" and f.get("certain") for f in findings)


def _repo_status(snap):
    if snap.status == "missing":
        return [_f("repo_missing")]
    if snap.status == "empty":
        return [_f("repo_empty")]
    if snap.status != "ok":
        return [_f("github_down")]
    return []


def _pin(ship, snap):
    """The code we check is the code the runner clones: it fetches exactly this commit."""
    ship.commit, ship.repo_id, ship.root_commit = snap.commit, snap.repo_id, snap.root_commit
    predict = snap.files.get("predict.py")
    ship.predict_sha = hashlib.sha256(predict).hexdigest() if predict is not None and "predict.py" not in snap.cut else ""
    ship.predict_py = (predict or b"").decode("utf-8", errors="replace")[:PREDICT_CHARS]


def _rules(ship, snap, competition):
    paths = {path for path, _ in snap.tree}
    found = [f for f in [rules.locate_predict(paths)] if f]
    texts = _texts(snap)
    readme = _readme_name(snap)
    found += rules.repo_findings(
        snap.tree, readme=texts.get(readme), gitattributes=texts.get(".gitattributes"),
        total_commits=snap.total_commits, created_at=snap.created_at, week_opens=competition.opens_at,
        fork_of=snap.fork_of, template=snap.template)
    if "predict.py" in texts:
        found += rules.predict_findings(texts["predict.py"], paths, texts.get("requirements.txt"))
    if "requirements.txt" in texts:
        found += rules.requirements_findings(texts["requirements.txt"])
    found += rules.text_for_ai_findings({name: texts[name] for name in ("predict.py", readme) if name in texts} | {"description": ship.description})
    found += rules.description_findings(ship.description)
    found += _same_commit(ship)
    return _by_rule(found)


def _same_commit(ship):
    """The same commit as an earlier ship of theirs gives the same result. One that broke on our side may go again."""
    earlier = (Ship.objects.filter(rsvp=ship.rsvp, competition=ship.competition, commit=ship.commit)
               .exclude(pk=ship.pk).exclude(status=Ship.DRAFT).exclude(error_code="runner_error").order_by("-created").first())
    return [_f("same_commit", ship=earlier.pk, commit=ship.commit[:7])] if earlier else []


def _against_others(ship, competition):
    """Copies across people (staff only) and the same code in two of one person's repos (information)."""
    week = Ship.objects.filter(competition=competition.slug).exclude(status=Ship.DRAFT).exclude(pk=ship.pk)
    others, mine = week.exclude(rsvp=ship.rsvp), week.filter(rsvp=ship.rsvp)
    found = []
    for code, field in (("same_repo_other", "repo_id"), ("same_root_other", "root_commit"), ("same_predict_other", "predict_sha")):
        value = getattr(ship, field)
        people = sorted(set(others.filter(**{field: value}).values_list("rsvp_id", flat=True))) if value else []
        if people:
            found.append(_f(code, others=people))
    twin = _same_code_own(ship, mine)
    if twin:
        found.append(_f("same_code_own", repo=twin.repo_url))
    return found


def _same_code_own(ship, mine):
    if not ship.repo_id:
        return None
    other_repos = mine.exclude(repo_id=ship.repo_id).exclude(repo_id=None)
    for field in ("root_commit", "predict_sha"):
        value = getattr(ship, field)
        twin = value and other_repos.filter(**{field: value}).first()
        if twin:
            return twin
    return None


def _previous(ship, competition):
    """This project's last shipped ship before this one, or None for its first."""
    if not ship.repo_id:
        return None
    return (Ship.objects.filter(rsvp=ship.rsvp, competition=competition.slug, repo_id=ship.repo_id)
            .exclude(status=Ship.DRAFT).exclude(pk=ship.pk).order_by("-created").first())


def _hours_and_work(ship, competition, snap, previous):
    """Hackatime time and commits since this project's last ship (or the week's start), asked at once."""
    since = previous.created if previous else competition.opens_at
    outside = _outside(ship, snap, previous, since)
    ship.commits_since, ship.lines_changed = outside.commits, outside.lines
    found = _hackatime(ship, outside.stats, previous) + _lapse(ship.rsvp, outside.lapses)
    hours = (ship.hackatime_seconds or 0) / 3600
    if hours >= 2 and outside.commits is not None and outside.commits < int(hours):
        found.append(_f("few_commits", hours=f"{hours:.1f}", commits=outside.commits))
    return found


def _outside(ship, snap, previous, since):
    slack_id, now = ship.rsvp.slack_id, timezone.now()
    with ThreadPoolExecutor() as pool:
        stats = pool.submit(hackatime.stats, slack_id, since, now, [ship.hackatime_project]) if slack_id else None
        if previous and previous.commit and snap.commit:
            work = pool.submit(github.compare, snap.full_name, previous.commit, snap.commit)
        elif snap.commit:
            work = pool.submit(lambda: (github.commits_since(snap.full_name, snap.commit, since), None))
        else:
            work = None
        lapses = [pool.submit(lapse.timelapse, found) for found in map(lapse.parse, ship.lapse.splitlines()) if found]
        commits, lines = work.result() if work else (None, None)
        return Outside(stats and stats.result(), commits, lines, [future.result() for future in lapses])


def _hackatime(ship, stats, previous):
    if stats is None:
        return [_f("hackatime_no_slack")]
    if stats.status == "private":
        return [_f("hackatime_private")]
    if stats.status != "ok":
        return [_f("hackatime_unknown")]
    ship.hackatime_seconds = round(stats.seconds)
    found = []
    if not stats.seconds:
        found.append(_f("no_new_time") if previous else _f("hackatime_no_project", project=ship.hackatime_project[:120]))
    if stats.trust == "red":
        found.append(_f("hackatime_flagged"))
    elif stats.trust == "yellow":
        found.append(_f("hackatime_yellow"))
    return found


def _lapse(rsvp, timelapses):
    """Lapse is an optional backup: staff see its minutes, and a flag when a link is someone else's."""
    read = [t for t in timelapses if t.status == "ok"]
    mine = [t for t in read if rsvp.slack_id and t.owner == rsvp.slack_id]
    found = [_f("lapse_not_theirs")] if len(mine) < len(read) else []
    if mine:
        found.append(_f("lapse_minutes", minutes=round(sum(t.seconds for t in mine) / 60), count=len(mine)))
    return found


def _person(rsvp):
    return [_f("not_eligible")] if rsvp.ysws_eligible is False or rsvp.verification_status == "pending" else []


def _ai(ship, competition, snap, found):
    texts = _texts(snap)
    shown = {name: texts[name] for name in (*TEXT_FILES, _readme_name(snap)) if name in texts}
    return ai.review(competition, shown, snap.tree, ship.description, bytes(ship.screenshot), ship.screenshot_type, found)


def _texts(snap):
    return {name: data.decode("utf-8", errors="replace") for name, data in snap.files.items()}


def _readme_name(snap):
    """The top-level README's path ("" when there's none), shortest name first."""
    names = sorted((p for p in snap.files if p.lower().startswith("readme")), key=len)
    return names[0] if names else ""


def _by_rule(findings):
    return [{**f, "by": "rule"} for f in findings]


def _f(code, **values):
    return {"code": code, "by": "rule", **values}
