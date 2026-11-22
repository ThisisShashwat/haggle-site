"""Approved hours claims as rows for HQ, for the staff CSV download. The column names come from an old brief for HQ's
"YSWS Project Submission" table and were never checked against the real table (docs/18-hours.md). The rows carry
names and emails, so only staff pages may call this. Nothing is written to disk."""

import csv
from urllib.parse import urlparse

from django.urls import reverse

from config import haggle

from . import catalog, leaderboard
from .models import HoursClaim, hours_text

COLUMNS = (
    "Code URL", "Playable URL", "Description", "GitHub Username", "First Name", "Last Name", "Email", "Slack ID",
    "Optional - Override Hours Spent", "Optional - Override Hours Spent Justification",
    "Justification - Hackatime Project Name(s) + Date Range(s)", "Justification - Submitter Hackatime ID", "Justification - Lapse Links",
)


def claims():
    return HoursClaim.objects.filter(status=HoursClaim.APPROVED).select_related("rsvp").order_by("competition", "reviewed_at", "pk")


def row(claim):
    """One approved claim as a dict by column name. Code, playable page and description come from the person's best
    scored ship that week; a value we don't hold is blank, never made up."""
    person, competition = claim.rsvp, catalog.get(claim.competition)
    ship = competition and leaderboard.best_ship(competition, person)
    repo = ship.repo_url if ship else ""
    first, _, last = person.name.strip().partition(" ")  # Hack Club gives one name field: the first word is the first name
    window = f" ({competition.opens_at.date().isoformat()} to {competition.closes_at.date().isoformat()})" if competition else ""
    return {
        "Code URL": repo,
        "Playable URL": haggle.SITE_URL + reverse("ship", args=[ship.pk]) if ship else "",
        "Description": ship.description if ship else "",
        "GitHub Username": urlparse(repo).path.strip("/").split("/")[0],
        "First Name": first,
        "Last Name": last.strip(),
        "Email": person.hca_email or person.email,
        "Slack ID": person.slack_id,
        "Optional - Override Hours Spent": claim.approved_hours,
        "Optional - Override Hours Spent Justification": _justification(claim),
        "Justification - Hackatime Project Name(s) + Date Range(s)": ", ".join(claim.hackatime_projects) + window,
        "Justification - Submitter Hackatime ID": person.slack_id,  # Hackatime is asked by Slack id, so that is the id we hold for it
        "Justification - Lapse Links": ", ".join(claim.lapse_links),
    }


def _justification(claim):
    if claim.approved_hours is None:  # only possible through the Django admin
        return ""
    tracked = (f"Hackatime counted {hours_text(claim.tracked_hours)} in those projects that week" if claim.tracked_hours is not None
               else "Hackatime couldn't be checked")
    return f"Claimed {hours_text(claim.hours)} hours. {tracked}. Staff approved {hours_text(claim.approved_hours)}. {claim.reviewer_note}".strip()


class _Echo:
    """csv.writer wants something to write to; this hands each line back instead, so it can be streamed."""

    def write(self, line):
        return line


def _safe(value):
    """A spreadsheet runs a cell that starts with = + - @ (or a tab or return) as a formula, and participants choose
    names, project names and descriptions, so such a cell gets a leading quote."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return "" if value is None else value


def lines():
    """The CSV, one line at a time (header first), for a streaming response."""
    writer = csv.writer(_Echo())
    yield writer.writerow(COLUMNS)
    for claim in claims().iterator():
        values = row(claim)
        yield writer.writerow([_safe(values[column]) for column in COLUMNS])
