"""Live predictions (docs/17-runner.md, "Live predictions"): anyone may run a project's latest scored ship on rows
they upload as a CSV (the page uploads a chosen file, a sample, or what was edited in its editor). A runner
(`vercel_worker.py trials`) runs predict.py on a fresh VM with no network, made from a snapshot of the ship's
installed code (taken from a VM that never held any data), with the public train.csv and the visitor's rows as
test.csv. Only numbers come back. Every try starts a paid VM, so tries are capped per person or IP (in the view) and
per day (here)."""

import csv
import io
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from config import haggle

from . import scoring
from .models import AnswerKey, Ship, Trial

SNAPSHOT = re.compile(r"snap_[A-Za-z0-9]{8,60}")
CELL = 100  # characters a visitor's cell may hold
SAMPLE_ROWS = 5  # public demo projects in the sample CSV
SETUP = ("clone_failed", "no_predict", "install_failed", "install_timeout", "copy_failed")
ERRORS = {  # what the visitor reads when a try fails: our words, never anything the ship printed
    "timeout": f"This model took longer than {haggle.TRIAL_SECONDS // 60} minutes on your rows.",
    "out_of_memory": "This model ran out of memory on your rows.",
    "crashed": "This model's predict.py crashed on your rows.",
    "no_predictions": "This model didn't write predictions for your rows.",
    "not_text": "This model didn't write predictions for your rows.",
    "too_big": "This model's predictions were far too big.",
    "setup": "This model couldn't be set up for live predictions.",
    "waited": "Too many predictions right now. Try again in a minute.",
    "runner_error": "Something broke on our side. Try again.",
}


def available(ship):
    """Live predictions are on, the ship is scored, and it is its project's latest scored ship."""
    return (settings.LIVE_PREDICTIONS and ship.status == Ship.SCORED
            and project_ships(ship).order_by("-created").values_list("pk", flat=True).first() == ship.pk)


def project_ships(ship):
    """The scored ships of the same person's same project (the same GitHub repo)."""
    same = Ship.objects.filter(rsvp_id=ship.rsvp_id, competition=ship.competition, status=Ship.SCORED)
    return same.filter(repo_id=ship.repo_id) if ship.repo_id else same.filter(repo_url__iexact=ship.repo_url)


def columns(competition):
    """test.csv's columns, as the demo test.csv has them; [] before the week has hidden rows."""
    key = AnswerKey.objects.filter(competition=competition.slug).only("demo_features").first()
    return next(csv.reader(io.StringIO(key.demo_features_csv().decode())), []) if key else []


def examples(competition):
    """The demo projects' features (no answers), as test.csv has them."""
    key = AnswerKey.objects.filter(competition=competition.slug).only("demo_features").first()
    return list(csv.DictReader(io.StringIO(key.demo_features_csv().decode()))) if key else []


def sample(competition):
    """A few public demo projects as a CSV with test.csv's columns, for a visitor to download, edit or try."""
    return _csv(columns(competition), examples(competition)[:SAMPLE_ROWS])


def rows_from_upload(data, competition):
    """A visitor's CSV as a test.csv: the week's columns in its order (others dropped), 1 to TRIAL_ROWS rows, ids
    filled in where missing. Raises scoring.Invalid in words for the visitor."""
    if len(data) > haggle.TRIAL_BYTES:
        raise scoring.Invalid(f"That file is bigger than {haggle.TRIAL_BYTES // 1000} KB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise scoring.Invalid("That file isn't UTF-8 text. Save it as CSV.") from None
    header = columns(competition)
    try:
        return _csv(header, _rows(text, header, competition.id_column))
    except csv.Error:  # a cell over csv's field size limit, most often an unclosed quote
        raise scoring.Invalid("That file isn't a CSV we can read. Check for a stray quote.") from None


def _rows(text, header, id_column):
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in header if c != id_column and c not in (reader.fieldnames or [])]
    if missing:
        raise scoring.Invalid(f"Your CSV is missing {len(missing)} of test.csv's columns, for example {missing[0]}.")
    rows = []
    for number, row in enumerate(reader, 1):
        if number > haggle.TRIAL_ROWS:
            raise scoring.Invalid(f"Up to {haggle.TRIAL_ROWS} rows at a time.")
        rows.append({c: str(row.get(c) or "")[:CELL] for c in header} | {id_column: str(row.get(id_column) or f"row-{number}")[:CELL]})
    if not rows:
        raise scoring.Invalid("Your CSV has no rows.")
    if len({row[id_column] for row in rows}) < len(rows):
        raise scoring.Invalid(f"Two rows share a {id_column}.")
    return rows


def _csv(header, rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def start(ship, rows, rsvp=None):
    """A queued try for `rsvp` (None: not signed in), unless a daily cap is spent: the site's, the half of it that
    people who aren't signed in share (their limit is per IP, and IPs are cheap), or the person's own."""
    today = Trial.objects.filter(created__gte=timezone.now() - timedelta(days=1))
    if today.count() >= haggle.TRIALS_PER_DAY:
        raise scoring.Invalid("Live predictions are busy today. Try again tomorrow.")
    if rsvp is None and today.filter(rsvp__isnull=True).count() >= haggle.TRIALS_PER_DAY // 2:
        raise scoring.Invalid("Today's tries for visitors are used up. Sign in to try.")
    if rsvp is not None and today.filter(rsvp=rsvp).count() >= haggle.TRIALS_PER_PERSON:
        raise scoring.Invalid(f"That's {haggle.TRIALS_PER_PERSON} tries today. Try again tomorrow.")
    return Trial.objects.create(ship=ship, rows=rows, rsvp=rsvp)


def status(trial):
    """What the page polls: {status, guesses, error}."""
    expire()
    trial.refresh_from_db()
    return {"status": trial.status, "guesses": trial.guesses, "error": trial.error}


def expire():
    """Tries nobody picked up in time, and tries a runner never finished, fail."""
    now = timezone.now()
    Trial.objects.filter(status=Trial.QUEUED, created__lt=now - timedelta(minutes=haggle.TRIAL_WAIT_MINUTES)).update(
        status=Trial.FAILED, error=ERRORS["waited"], finished_at=now)
    Trial.objects.filter(status=Trial.RUNNING, claimed_at__lt=now - timedelta(minutes=haggle.TRIAL_STUCK_MINUTES)).update(
        status=Trial.FAILED, error=ERRORS["runner_error"], finished_at=now)


def claim():
    """The oldest waiting try, now running; None if none. Only one runner can take it."""
    expire()
    for pk in Trial.objects.filter(status=Trial.QUEUED).order_by("created").values_list("pk", flat=True)[:10]:
        if Trial.objects.filter(pk=pk, status=Trial.QUEUED).update(status=Trial.RUNNING, claimed_at=timezone.now()):
            return Trial.objects.select_related("ship").get(pk=pk)
    return None


def finish(trial, report, competition):
    """Apply a runner's report. Returns the snapshot ids the runner should delete: a project keeps one. The ship's
    row is locked while its snapshot changes, so two tries finishing at once can't both keep theirs."""
    with transaction.atomic():
        delete = _keep_one_snapshot(Ship.objects.select_for_update().get(pk=trial.ship_id), report)
        _apply(trial, report, competition)
    return delete


def late(report):
    """A report on a try that already ended (it waited too long): the try stays as it is, and a snapshot made for it
    is deleted unless a ship holds it."""
    new = str(report.get("snapshot_id") or "")
    return [new] if SNAPSHOT.fullmatch(new) and not Ship.objects.filter(snapshot_id=new).exists() else []


def _keep_one_snapshot(ship, report):
    delete, new = [], str(report.get("snapshot_id") or "")
    if SNAPSHOT.fullmatch(new):
        delete = [s for s in project_ships(ship).exclude(snapshot_id="").values_list("snapshot_id", flat=True) if s != new]
        project_ships(ship).exclude(pk=ship.pk).update(snapshot_id="")
        Ship.objects.filter(pk=ship.pk).update(snapshot_id=new)
    if report.get("error") == "runner_error" and not new and ship.snapshot_id:
        delete.append(ship.snapshot_id)  # maybe the snapshot is what broke: the next try makes a fresh one
        Ship.objects.filter(pk=ship.pk).update(snapshot_id="")
    return delete


def _apply(trial, report, competition):
    code = str(report.get("error") or "")
    if code:
        detail = str(report.get("detail") or "") if code == "crashed" else ""
        trial.guesses, trial.error = [], (ERRORS["setup"] if code in SETUP else ERRORS.get(code, ERRORS["runner_error"])) + (f" {detail[:100]}." if detail else "")
    else:
        trial.guesses, trial.error = _guesses(trial, report, competition)
    trial.status, trial.finished_at = Trial.DONE if trial.guesses else Trial.FAILED, timezone.now()
    trial.save()


def _guesses(trial, report, competition):
    """([[project, hours], ...] in the visitor's order, "") or ([], why not)."""
    ids = [row[competition.id_column] for row in csv.DictReader(io.StringIO(trial.rows))]
    try:
        found = scoring.read_predictions(str(report.get("predictions", "")).encode(), set(ids), competition.id_column, competition.target_column)
    except scoring.Invalid as problem:
        return [], f"{ERRORS['no_predictions']} {problem}"[:300]
    return [[project, round(found[project], 2)] for project in ids], ""
