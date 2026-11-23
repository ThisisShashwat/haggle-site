"""What staff do at the end of the week (docs/19-ship-checks.md): decide on a person's week, approving hours per
project, and settle a ship the AI held. A broken rule raises Refused with a sentence for whoever clicked. Sits above
projects.py."""

from decimal import Decimal, InvalidOperation

from django.utils import timezone

from config import haggle

from . import projects
from .models import Ship, WeekReview, hours_text

CENT = Decimal("0.01")
HELD_REJECTED = "A person looked at this ship and didn't run it. Ask in #haggle-help."


class Refused(Exception):
    """A rule said no. The message is for whoever clicked."""


def decide(rsvp, competition, user, status, project_hours, note):
    """Save staff's one decision on this person's week. `project_hours` maps a project key to the hours approved for
    it, as text. Deciding again replaces the earlier decision."""
    note = note.strip()
    if status not in dict(WeekReview.STATUSES):
        raise Refused("Choose approve, ask for changes or reject.")
    if status != WeekReview.APPROVED and not note:
        raise Refused("Write a note so they know what to do.")
    mine = {project.key: project for project in projects.for_person(rsvp, competition)}
    hours = _hours_by_project(project_hours, mine, week_hours(competition))
    review, _ = WeekReview.objects.update_or_create(rsvp=rsvp, competition=competition.slug, defaults={
        "status": status, "project_hours": hours, "note": note, "reviewed_at": timezone.now(), "reviewed_by": user})
    return review


def release(ship):
    """A held ship goes in the queue. False if it wasn't held any more (a double click, or someone else got there)."""
    return bool(Ship.objects.filter(pk=ship.pk, status=Ship.HELD).update(status=Ship.QUEUED))


def reject_held(ship):
    """A held ship is not run: it fails, and its owner is told a person looked at it. False if it wasn't held any more."""
    return bool(Ship.objects.filter(pk=ship.pk, status=Ship.HELD).update(
        status=Ship.FAILED, error_code="held_rejected", error=HELD_REJECTED, finished_at=timezone.now()))


def week_hours(competition):
    return int((competition.closes_at - competition.opens_at).total_seconds() // 3600)  # the whole week, awake or not


def _hours_by_project(project_hours, mine, most):
    """{project key: hours as text} from the form, for this person's projects (`mine`, by key). A project under
    PROJECT_MIN_HOURS doesn't count: it may only get 0."""
    if set(project_hours) - set(mine):
        raise Refused("That isn't one of their projects this week. Reload the page.")
    hours = {key: _hours(raw, most) for key, raw in project_hours.items()}
    short = next((mine[key] for key, value in hours.items() if value and not mine[key].counts), None)
    if short:
        raise Refused(f"{short.repo_url.removeprefix('https://github.com/')} has {hours_text(short.hours)} h this week. "
                      f"A project needs {haggle.PROJECT_MIN_HOURS} h to count, so it gets no hours.")
    return {key: hours_text(value) for key, value in hours.items()}


def _hours(raw, most):
    try:
        hours = Decimal(str(raw).strip())
    except InvalidOperation:
        raise Refused("Hours must be a number.") from None
    if not hours.is_finite() or hours.is_signed() or hours > most or hours != hours.quantize(CENT):
        raise Refused(f"Hours go from 0 to {most}, with at most two decimal places.")
    return hours
