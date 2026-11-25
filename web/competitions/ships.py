"""Moving a ship along: submit (queued), claim (a runner takes it), finish (scored or failed), and the boards.

A runner reports an outcome code, never free text, so nothing it relays from a participant's code can reach a page.
The one exception is a crash's detail, which the runner builds from a fixed list of exception names and a line number.
"""

import gzip
import re
from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone

from config import haggle
from rsvp import pii
from rsvp.models import RSVP

from . import notify, results, scoring
from .models import AnswerKey, Ship

MAX_ATTEMPTS = 3  # a ship the runner loses this many times fails instead of going back in the queue
# Only with HCA_PII_SCOPES on: Unified can't take a project without the details in pii.REQUIRED. The Ship tab first sends
# the person to Hack Club sign-in once, with no message (ship_views.py); this note is for when that sign-in didn't bring them.
DETAILS_MISSING = "Add your address and birthday to your Hack Club account at auth.hackclub.com, then sign in again."
LOG_CHARS = 20_000

MESSAGES = {
    "clone_failed": "We couldn't clone your repo. Check the link, and that it's public or has the haggle app.",
    "no_predict": "Your repo has no predict.py at the top level.",
    "install_failed": "pip couldn't install your requirements.txt. The end of its output is below.",
    "install_timeout": f"Cloning your repo and installing requirements.txt took longer than {haggle.INSTALL_MINUTES} minutes.",
    "crashed": "predict.py stopped with an error{detail}. Run it on your computer first: save a few rows of train.csv "
               "without the hours columns as test.csv, then run python predict.py.",
    "timeout": f"predict.py ran longer than {haggle.RUN_MINUTES} minutes.",
    "out_of_memory": f"predict.py used more than {haggle.RUN_MEMORY} of memory.",
    "no_predictions": "predict.py finished but didn't write predictions.csv next to itself.",
    "too_big": "predictions.csv is too big. It should hold only the id and the guess, one row per project.",
    "bad_predictions": "predictions.csv isn't right.",
    "not_text": "predictions.csv isn't UTF-8 text.",
    "copy_failed": "Your repo and its installed packages are too big for us to run (over 1 GB).",
    "runner_error": "Something broke on our side, not yours. Ask in #haggle-help and we'll run it again.",
}
# How a crash is described: a known exception name and a line of predict.py (the runner allows nothing else).
DETAIL = re.compile(r"[A-Za-z]{1,40}( on line \d{1,6} of predict\.py)?")
COMMIT = re.compile(r"[0-9a-f]{40}")


def day_start(now=None):
    now = now or timezone.now()
    return datetime.combine(now.astimezone(dt_timezone.utc).date(), time.min, tzinfo=dt_timezone.utc)


def ships_today(rsvp, competition):
    """Every ship today counts, even one that broke on our side: a ship that could break the runner on purpose
    must not be a free extra look at the score. Staff can rerun a ship from the admin instead."""
    return Ship.objects.filter(rsvp=rsvp, competition=competition.slug, created__gte=day_start()).exclude(status=Ship.DRAFT).count()


def why_not(rsvp, competition):
    """Why this person can't ship right now, or None if they can."""
    if haggle.SHIPPING_OPENS:
        return f"Shipping opens {haggle.SHIPPING_OPENS}."
    if competition.status != "active":
        return "Shipping is closed for this week." if competition.status == "finished" else "This week hasn't started."
    if rsvp is None:
        return "Join haggle to ship."
    if settings.SHIP_ONLY and not settings.SHIP_ONLY & {rsvp.hca_id, rsvp.slack_id, rsvp.email.lower(), rsvp.hca_email.lower()}:
        return "Shipping is invite-only on this test site."
    if not rsvp.hackatime_connected_at:
        return "Connect Hackatime to ship: your hours come from it."
    if not rsvp.display_name:
        return "Pick your name on the leaderboard to ship."
    if Ship.objects.filter(rsvp=rsvp, competition=competition.slug, status__in=Ship.IN_FLIGHT).exists():
        return "Your last ship is still being scored. Ship again once it's done."
    if ships_today(rsvp, competition) >= haggle.SUBMISSIONS_PER_DAY:
        return f"That's your {haggle.SUBMISSIONS_PER_DAY} ships for today. More at midnight UTC."
    if settings.HCA_PII_SCOPES and not pii.complete(rsvp):
        return DETAILS_MISSING
    return None


def draft(rsvp, competition, data):
    """This person's one draft for the week, made or replaced from a valid ShipForm, for the pre-flight checks
    (preflight.py). A draft never counts toward the daily limit. Returns (ship, None), or (None, why not)."""
    with transaction.atomic():
        rsvp = RSVP.objects.select_for_update().get(pk=rsvp.pk)
        reason = why_not(rsvp, competition)
        if reason:
            return None, reason
        ship = Ship.objects.filter(rsvp=rsvp, competition=competition.slug, status=Ship.DRAFT).first() or Ship(
            rsvp=rsvp, competition=competition.slug, status=Ship.DRAFT)
        screenshot, kind = data["screenshot"]
        for field, value in {**FRESH_DRAFT, "repo_url": data["repo_url"], "description": data["description"],
                             "screenshot": screenshot, "screenshot_type": kind, "hackatime_project": data["hackatime_project"],
                             "lapse": data["lapse"], "changes": data["changes"], "created": timezone.now()}.items():
            setattr(ship, field, value)
        ship.save()
        return ship, None


def next_number(rsvp, competition):
    """The number for this person's next ship of the week: one more than their highest, so a ship deleted in the
    admin never makes a number repeat. Call it holding the lock on their row (preflight.go), so two ships never get
    the same number."""
    highest = Ship.objects.filter(rsvp=rsvp, competition=competition.slug).aggregate(Max("number"))["number__max"]
    return (highest or 0) + 1


# A draft's pre-flight results, emptied whenever it is checked from a new form.
FRESH_DRAFT = {"commit": "", "repo_id": None, "private": False, "root_commit": "", "predict_sha": "", "predict_py": "", "findings": [],
               "ai_status": "", "checked_at": None, "hackatime_seconds": None, "commits_since": None, "lines_changed": None}


def submit(rsvp, competition, data):
    """Queue a ship from a valid ShipForm's cleaned data.
    Returns (ship, None), or (None, why not). The check and the insert hold a lock on the person's row, so
    parallel requests can't slip past the daily limit or the one-ship-in-flight rule."""
    with transaction.atomic():
        rsvp = RSVP.objects.select_for_update().get(pk=rsvp.pk)
        reason = why_not(rsvp, competition)
        if reason:
            return None, reason
        screenshot, kind = data["screenshot"]
        return Ship.objects.create(
            competition=competition.slug, rsvp=rsvp, repo_url=data["repo_url"], description=data["description"],
            screenshot=screenshot, screenshot_type=kind, hackatime_project=data["hackatime_project"], lapse=data["lapse"],
        ), None


def requeue_stuck(now=None):
    """Ships a runner took and never reported on: back in the queue, or failed after MAX_ATTEMPTS."""
    now = now or timezone.now()
    stuck = Ship.objects.filter(status=Ship.RUNNING, claimed_at__lt=now - timedelta(minutes=haggle.STUCK_MINUTES))
    stuck.filter(attempts__gte=MAX_ATTEMPTS).update(
        status=Ship.FAILED, error_code="runner_error", error=MESSAGES["runner_error"], finished_at=now)
    stuck.update(status=Ship.QUEUED)


def claim(worker):
    """The oldest queued ship whose week has hidden rows, now marked running for this worker; None if none.
    The update only succeeds if the ship is still queued, so two runners never take the same ship."""
    requeue_stuck()
    ready = AnswerKey.objects.values_list("competition", flat=True)
    for pk in Ship.objects.filter(status=Ship.QUEUED, competition__in=ready).order_by("created").values_list("pk", flat=True)[:10]:
        taken = Ship.objects.filter(pk=pk, status=Ship.QUEUED).update(
            status=Ship.RUNNING, worker=worker[:60], claimed_at=timezone.now(), attempts=F("attempts") + 1)
        if taken:
            return Ship.objects.get(pk=pk)
    return None


def finish(ship, report, competition):
    """Apply a runner's report (a dict) to a running ship: score its predictions, or record why it failed. Then add
    what the result tells us (results.py) and tell the person on Slack (notify.py)."""
    code = report.get("error") or ""
    commit = str(report.get("commit", ""))
    if ship.commit and COMMIT.fullmatch(commit) and commit != ship.commit:
        code = "runner_error"  # it ran other code than the pre-flight checked: run it again on the pinned commit
    if code == "clone_failed" and ship.private and ship.attempts < MAX_ATTEMPTS:
        code = "runner_error"  # a private clone needs a fresh token from GitHub, which may have hiccuped: try again
    ship.commit = ship.commit or (commit if COMMIT.fullmatch(commit) else "")
    ship.seconds = _number(report.get("seconds"))
    ship.install_log = _text(report.get("install_log"))
    ship.log = _text(report.get("log"))
    ship.demo_log = _text(report.get("demo_log"))  # only ever the demo run's output, never the hidden run's
    ship.finished_at = timezone.now()
    if code == "runner_error" and ship.attempts < MAX_ATTEMPTS:
        ship.status, ship.finished_at = Ship.QUEUED, None
    elif code:
        _fail(ship, code if code in MESSAGES else "runner_error", str(report.get("detail", "")), report.get("run"))
    else:
        try:
            ship.demo = _demo_guesses(str(report.get("demo_predictions", "")), competition)
        except scoring.Invalid as problem:
            _fail(ship, "bad_predictions", "", "demo")
            ship.error = f"On the 20 public projects: {problem}"
        else:
            ship.predictions = gzip.compress(str(report.get("predictions", "")).encode())
            rescore(ship, competition, save=False)
    new = [{**f, "after": True} for f in results.after_run(ship, report, competition)]
    ship.findings = [*(f for f in ship.findings if not f.get("after")), *new]  # a rerun replaces the last run's
    ship.save()
    notify.finished(ship, new)


def rescore(ship, competition, save=True):
    """Score a ship's stored predictions against the hidden rows as they are now. The demo guesses come from their
    own run and stay as they are. Errors about the hidden predictions give no counts: those come from the run that
    had the hidden rows."""
    answers = scoring.read_answers(AnswerKey.objects.get(competition=ship.competition).answers_csv())
    try:
        guesses = scoring.read_predictions(gzip.decompress(bytes(ship.predictions)), set(answers),
                                           competition.id_column, competition.target_column, exact=False)
    except scoring.Invalid as problem:
        ship.status, ship.error_code, ship.error = Ship.FAILED, "bad_predictions", f"On the hidden projects: {problem}"
        ship.public_score = ship.private_score = None
    else:
        ship.public_score, ship.private_score = scoring.score(guesses, answers)
        ship.status, ship.error_code, ship.error = Ship.SCORED, "", ""
    if save:
        ship.save()


def _demo_guesses(text, competition):
    """{project: hours} from the demo run's predictions.csv. That run never had a hidden row in reach, so these
    numbers can be shown to anyone."""
    key = AnswerKey.objects.get(competition=competition.slug)
    demo = {row[competition.id_column] for row in scoring.read_demo(key.demo_csv())}
    guesses = scoring.read_predictions(text.encode(), demo, competition.id_column, competition.target_column)
    return {project: round(hours, 2) for project, hours in guesses.items()}


def _fail(ship, code, detail, run=None):
    """Mark a ship failed. Anything from an earlier attempt goes, so a later Rescore can't revive it. A crash's
    detail only ever comes from the demo run (the runner sends none from the hidden run)."""
    detail = f" ({detail})" if code == "crashed" and DETAIL.fullmatch(detail) else ""
    where = {"demo": "On the 20 public projects: ", "hidden": "On the hidden projects: "}.get(run, "")
    ship.status, ship.error_code, ship.error = Ship.FAILED, code, where + MESSAGES[code].format(detail=detail)
    ship.predictions, ship.public_score, ship.private_score, ship.demo = b"", None, None, {}


def _text(value):
    """A log tail from a runner, without NUL bytes (Postgres refuses them in text columns)."""
    return str(value or "").replace("\x00", "")[-LOG_CHARS:]


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
