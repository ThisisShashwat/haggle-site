"""Approved weeks as rows for HQ, for the staff CSV download: one row per approved project, because each project is its
own YSWS submission. The column names come from an old brief for HQ's "YSWS Project Submission" table and were never
checked against the real table (docs/18-hours.md). The rows carry names and emails, so only staff pages may call this.
Nothing is written to disk."""

import csv
from decimal import Decimal
from urllib.parse import urlparse

from django.urls import reverse

from config import haggle

from . import projects
from .models import WeekReview, hours_text

CENT = Decimal("0.01")
COLUMNS = (
    "Code URL", "Playable URL", "Description", "GitHub Username", "First Name", "Last Name", "Email", "Slack ID",
    "Optional - Override Hours Spent", "Optional - Override Hours Spent Justification",
    "Justification - Hackatime Project Name(s) + Date Range(s)", "Justification - Submitter Hackatime ID", "Justification - Lapse Links",
)


def rows(competition):
    """A dict by column name for every approved project of the week with hours above 0, oldest decision first."""
    approved = WeekReview.objects.filter(competition=competition.slug, status=WeekReview.APPROVED)
    for review in approved.select_related("rsvp").order_by("reviewed_at", "pk").iterator():
        mine = {project.key: project for project in projects.for_person(review.rsvp, competition)}
        for key, hours in review.project_hours.items():
            if key in mine and Decimal(hours) > 0:
                yield row(review, competition, mine[key], Decimal(hours))


def row(review, competition, project, hours):
    """One approved project as a dict by column name. The playable page is the project's best scored ship, the
    description the latest ship's; a value we don't hold is blank, never made up."""
    person, ships = review.rsvp, [r.ship for r in project.rows]
    first, _, last = person.name.strip().partition(" ")  # Hack Club gives one name field: the first word is the first name
    window = f" ({competition.opens_at.date().isoformat()} to {competition.closes_at.date().isoformat()})"
    return {
        "Code URL": project.repo_url,
        "Playable URL": haggle.SITE_URL + reverse("ship", args=[project.best.pk]) if project.best else "",
        "Description": ships[-1].description,
        "GitHub Username": urlparse(project.repo_url).path.strip("/").split("/")[0],
        "First Name": first,
        "Last Name": last.strip(),
        "Email": person.hca_email or person.email,
        "Slack ID": person.slack_id,
        "Optional - Override Hours Spent": hours.quantize(CENT),
        "Optional - Override Hours Spent Justification": _justification(review, project, hours),
        "Justification - Hackatime Project Name(s) + Date Range(s)": ", ".join(dict.fromkeys(s.hackatime_project for s in ships)) + window,
        "Justification - Submitter Hackatime ID": person.slack_id,  # Hackatime is asked by Slack id, so that is the id we hold for it
        "Justification - Lapse Links": " ".join(dict.fromkeys(link for s in ships for link in s.lapse.split())),
    }


def _justification(review, project, hours):
    known = any(r.hours is not None for r in project.rows)
    tracked = f"Hackatime counted {hours_text(project.hours)} hours" if known else "Hackatime hours are unknown"
    return f"{tracked} across {len(project.rows)} ships. Staff approved {hours_text(hours)}. {review.note}".strip()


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


def lines(competition):
    """The CSV, one line at a time (header first), for a streaming response."""
    writer = csv.writer(_Echo())
    yield writer.writerow(COLUMNS)
    for values in rows(competition):
        yield writer.writerow([_safe(values[column]) for column in COLUMNS])
