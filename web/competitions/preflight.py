"""Pre-flight: between pressing Ship and the queue (docs/19-ship-checks.md, "What happens to one ship").

`check` reads the repo at one pinned commit, runs the plain rules, compares it with other ships, reads Hackatime,
then asks the AI, and stores everything on the draft. `go` queues a draft that finished its check, or holds it for a
person when the AI is certain the code is malicious (the owner still sees "queued"). Outside calls run in threads
with no database access; every query stays in the request's own thread.

A check writes only to the draft it started on, and only while it is still that draft: a ship that went on, or a
draft replaced by a newer form, is never overwritten. A draft whose check didn't finish can't be shipped.
"""

import codecs
import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from config import haggle
from rsvp import hackatime_link
from rsvp.models import RSVP

from . import ai, github, github_app, hackatime, issues, lapse, notify, rules, ships
from .models import Ship, names

TEXT_FILES = ("predict.py", "requirements.txt")
PREDICT_CHARS = 30_000
UNCHECKED = "Your repo hasn't finished being checked. Press Check again."


@dataclass
class Outside:
    """What the threads bring back besides the snapshot."""
    stats: hackatime.Stats | None
    commits: int | None
    lines: int | None
    lapses: list  # a lapse.Timelapse per readable Lapse link


def check(ship, competition):
    """Fill a draft's pre-flight fields and findings. Returns the ship as checked; it is saved only if it is still
    the same draft (same pk, still a draft, same form). A private repo's read token is revoked when the check ends."""
    snap = github.snapshot(ship.repo_url)
    try:
        return _check(ship, competition, snap)
    finally:
        github_app.revoke(snap.token)


def _check(ship, competition, snap):
    findings = _repo_status(snap)
    if snap.commit:
        _pin(ship, snap)
    if snap.status == "ok":
        findings += _rules(ship, snap, competition)
    if not issues.blocked(findings):
        findings += _against_others(ship, competition, snap)
        findings += _hours_and_work(ship, competition, snap)
        findings += _person(ship.rsvp)
    if not issues.blocked(findings):  # the AI costs credits: not for a draft that can't ship anyway
        status, found = _ai(ship, competition, snap, findings)
        ship.ai_status = status
        findings += found
    ship.findings, ship.checked_at = findings, timezone.now()
    Ship.objects.filter(pk=ship.pk, status=Ship.DRAFT, created=ship.created).update(
        **{field: getattr(ship, field) for field in ships.FRESH_DRAFT})
    return ship


def forget(ship):
    """Before checking again: the draft can't be shipped until the new check finishes."""
    Ship.objects.filter(pk=ship.pk, status=Ship.DRAFT).update(checked_at=None)
    for field, value in ships.FRESH_DRAFT.items():
        setattr(ship, field, value)


def go(ship, competition):
    """Queue a checked draft and number it. Returns None, or why it can't go. Held when the AI is certain it's malicious."""
    with transaction.atomic():
        RSVP.objects.select_for_update().get(pk=ship.rsvp_id)
        ship.refresh_from_db()
        if ship.status != Ship.DRAFT:
            return None  # a double click: it already went
        if ship.checked_at is None:
            return UNCHECKED
        reason = ships.why_not(ship.rsvp, competition)
        if reason or issues.blocked(ship.findings):
            return reason or "Fix the problems marked as blockers first."
        ship.status = Ship.HELD if hold(ship.findings) else Ship.QUEUED
        ship.created = timezone.now()  # the queue and the daily count go by when it was shipped, not checked
        ship.number = ships.next_number(ship.rsvp, competition)  # a held ship was shipped too
        ship.save(update_fields=["status", "created", "number"])
    notify.shipped(ship)
    return None


def hold(findings):
    """Held for a person only when the AI names suspicious code with certainty."""
    return any(f["code"] == "suspicious_code" and f.get("certain") for f in findings)


def _repo_status(snap):
    if snap.status == "missing":
        return [_f("repo_hidden" if github_app.configured() else "repo_missing")]
    if snap.status == "app_all":
        return [_f("repo_app_all")]
    if snap.status == "empty":
        return [_f("repo_empty")]
    if snap.status != "ok":
        return [_f("github_down")]
    return []


def _pin(ship, snap):
    """The code we check is the code the runner clones: it fetches exactly this commit."""
    ship.commit, ship.repo_id, ship.root_commit, ship.private = snap.commit, snap.repo_id, snap.root_commit, snap.private
    predict = snap.files.get("predict.py")
    ship.predict_sha = hashlib.sha256(predict).hexdigest() if predict is not None and "predict.py" not in snap.cut else ""
    ship.predict_py = _decode(predict or b"")[:PREDICT_CHARS]


def _rules(ship, snap, competition):
    """Only on a complete read of the repo: a missing tree or a cut predict.py would give false blockers."""
    paths = {path for path, _ in snap.tree}
    texts = _texts(snap)
    readme = _readme_name(snap)
    found = [] if snap.tree_truncated else [f for f in [rules.locate_predict(paths)] if f]
    found += rules.repo_findings(
        snap.tree, readme=texts.get(readme), gitattributes=texts.get(".gitattributes"),
        total_commits=snap.total_commits, created_at=snap.created_at, week_opens=competition.opens_at,
        fork_of=snap.fork_of, template=snap.template)
    if "predict.py" in texts and "predict.py" not in snap.cut:
        found += rules.predict_findings(texts["predict.py"], paths, texts.get("requirements.txt"))
    if "requirements.txt" in texts:
        found += rules.requirements_findings(texts["requirements.txt"])
    found += rules.text_for_ai_findings({name: texts[name] for name in ("predict.py", readme) if name in texts} | {"description": ship.description, "changes": ship.changes})
    found += rules.description_findings(ship.description)
    found += rules.changes_findings(ship.changes)
    found += _same_commit(ship)
    return [_clean(f) for f in found]


def _same_commit(ship):
    """The same commit as an earlier ship of theirs gives the same result. One that broke on our side may go again."""
    earlier = (Ship.objects.filter(rsvp=ship.rsvp, competition=ship.competition, commit=ship.commit)
               .exclude(pk=ship.pk).exclude(status=Ship.DRAFT).exclude(error_code="runner_error").order_by("-created").first())
    return [_f("same_commit", ship=earlier.pk, number=earlier.number, commit=ship.commit[:7])] if earlier else []


def _against_others(ship, competition, snap):
    """Copies across people (staff only), raised on whoever shipped the code later, so copying someone's public repo
    can't frame them; and the same code in two of one person's repos (information)."""
    week = Ship.objects.filter(competition=competition.slug).exclude(status=Ship.DRAFT).exclude(pk=ship.pk)
    others, mine = week.exclude(rsvp=ship.rsvp), week.filter(rsvp=ship.rsvp)
    found = []
    for code, field in (("same_repo_other", "repo_id"), ("same_root_other", "root_commit"), ("same_predict_other", "predict_sha")):
        value = getattr(ship, field)
        if value:
            mine_first = mine.filter(**{field: value}).order_by("created").values_list("created", flat=True).first() or timezone.now()
            people = sorted(set(others.filter(**{field: value}, created__lt=mine_first).values_list("rsvp_id", flat=True)))
            if people:
                found.append(_f(code, others=people))
    if snap.fork_of and others.filter(repo_url__iexact=f"https://github.com/{snap.fork_of}").exists():
        found.append(_f("fork_of_participant", parent=snap.fork_of))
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


def _earlier(ship, competition, **match):
    """This person's last shipped ship before this one that matches, or None."""
    return (Ship.objects.filter(rsvp=ship.rsvp, competition=competition.slug, **match)
            .exclude(status=Ship.DRAFT).exclude(pk=ship.pk).order_by("-created").first())


def _hours_and_work(ship, competition, snap):
    """Commits since this repo's last ship, and Hackatime time since the last ship on the same Hackatime project
    (whatever the repo), so the same hours are never counted twice. Asked at once."""
    previous = _earlier(ship, competition, repo_id=ship.repo_id) if ship.repo_id else None
    windows = _windows(ship, competition)
    outside = _outside(ship, snap, previous, windows, previous.created if previous else competition.opens_at)
    ship.commits_since, ship.lines_changed = outside.commits, outside.lines
    found = _hackatime(ship, outside.stats, any(start > competition.opens_at for start in windows.values()))
    found += _first_ship(ship, competition, outside.stats)
    found += _lapse(ship.rsvp, outside.lapses)
    hours = (ship.hackatime_seconds or 0) / 3600
    if hours >= 2 and outside.commits is not None and outside.commits < int(hours):
        found.append(_f("few_commits", hours=f"{hours:.1f}", commits=outside.commits))
    return found


def _windows(ship, competition):
    """{Hackatime project: from when its hours count}: its last ship this week that named it, else exactly when the
    week opened. So no hour counts twice and nothing from before the week counts."""
    earlier = list(Ship.objects.filter(rsvp=ship.rsvp, competition=competition.slug).exclude(status=Ship.DRAFT)
                   .exclude(pk=ship.pk).order_by("-created").values_list("hackatime_project", "created"))
    return {name: next((created for text, created in earlier if name.lower() in {n.lower() for n in names(text)}), competition.opens_at)
            for name in ship.hackatime_projects}


def _outside(ship, snap, previous, windows, commits_since):
    slack_id, token, now = ship.rsvp.slack_id, hackatime_link.token_of(ship.rsvp), timezone.now()
    with ThreadPoolExecutor() as pool:
        stats = pool.submit(hackatime.total, slack_id, windows, now, token) if slack_id or token else None
        if previous and previous.commit and snap.full_name:
            work = pool.submit(github.compare, snap.full_name, previous.commit, snap.commit, snap.token)
        elif snap.commit and snap.full_name:
            work = pool.submit(lambda: (github.commits_since(snap.full_name, snap.commit, commits_since, snap.token), None))
        else:
            work = None
        lapses = [pool.submit(lapse.timelapse, found) for found in map(lapse.parse, ship.lapse.splitlines()) if found]
        commits, lines = work.result() if work else (None, None)
        return Outside(stats and stats.result(), commits, lines, [future.result() for future in lapses])


def _hackatime(ship, stats, shipped_before):
    if stats is None:
        return [_f("hackatime_no_slack")]
    if stats.status == "private":
        return [_f("hackatime_private")]
    if stats.status != "ok":
        return [_f("hackatime_unknown")]
    ship.hackatime_seconds = round(stats.seconds)
    found = []
    if not stats.seconds:
        found.append(_f("no_new_time") if shipped_before else _f("hackatime_no_project", project=ship.hackatime_project))
    if stats.trust == "red":
        found.append(_f("hackatime_flagged"))
    elif stats.trust == "yellow":
        found.append(_f("hackatime_yellow"))
    return found


def _first_ship(ship, competition, stats):
    """A person's first ship of the week needs FIRST_SHIP_MINUTES of Hackatime time; later ships that week need none.
    Only when Hackatime answered: when it couldn't be read, its own finding says so and nothing blocks."""
    if stats is None or stats.status != "ok" or stats.seconds >= haggle.FIRST_SHIP_MINUTES * 60 or _earlier(ship, competition):
        return []
    return [_f("first_ship_short", minutes=int(stats.seconds // 60), projects=ship.hackatime_project)]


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
    return {name: _decode(data) for name, data in snap.files.items()}


def _decode(data):
    """Text the way Python and pip read it: a UTF-16 file by its byte order mark, UTF-8 with or without one. No NUL
    bytes: Postgres refuses them."""
    encoding = "utf-16" if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    return data.decode(encoding, errors="replace").replace("\x00", "")


def _readme_name(snap):
    """The top-level README's path ("" when there's none), shortest name first."""
    names = sorted((p for p in snap.files if p.lower().startswith("readme")), key=len)
    return names[0] if names else ""


def _clean(finding):
    """A finding safe to store: marked as a rule's, no NUL bytes in its values."""
    return {key: value.replace("\x00", "") if isinstance(value, str) else value for key, value in finding.items()} | {"by": "rule"}


def _f(code, **values):
    return _clean({"code": code, **values})
