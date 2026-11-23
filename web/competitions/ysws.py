"""Approved weeks as rows for Hack Club HQ's "YSWS Project Submission" table in Unified, for the staff CSV download: one
row per approved project, because each project is its own YSWS submission. The columns are that table's own (checked
2026-11-24, docs/20-pii.md), then Slack ID for haggle's own Airtable. The rows carry legal names, birthdays and
addresses, decrypted here and nowhere else (rsvp/pii.py), so only the staff export view may call this. Nothing is
written to disk."""

import csv
import io
from datetime import UTC
from decimal import Decimal
from urllib.parse import urlparse

from django.urls import reverse
from django.views.decorators.debug import sensitive_variables

from config import haggle
from rsvp import pii

from . import projects
from .models import WeekReview, hours_text, names

CENT = Decimal("0.01")
COLUMNS = (
    "Code URL", "Playable URL", "First Name", "Last Name", "Email", "Screenshot", "Description", "GitHub Username",
    "Address (Line 1)", "Address (Line 2)", "City", "State / Province", "Country", "ZIP / Postal Code", "Birthday",
    "Optional - Override Hours Spent", "Optional - Override Hours Spent Justification",
    "Justification - Hackatime Project Name(s) + Date Range(s)", "Justification - Submitter Hackatime ID",
    "Justification - Lapse Links", "Slack ID",
)
ADDRESS = {"Address (Line 1)": "address_line_1", "Address (Line 2)": "address_line_2", "City": "city",
           "State / Province": "state", "Country": "country", "ZIP / Postal Code": "postal_code", "Birthday": "birthdate"}


def rows(competition):
    """A dict by column name for every approved project of the week with hours above 0, oldest decision first. Each
    person's PII is decrypted once, here."""
    approved = WeekReview.objects.filter(competition=competition.slug, status=WeekReview.APPROVED)
    for review in approved.select_related("rsvp").order_by("reviewed_at", "pk").iterator():
        mine = {project.key: project for project in projects.for_person(review.rsvp, competition)}
        details = pii.read(review.rsvp)
        for key, hours in review.project_hours.items():
            if key in mine and Decimal(hours) > 0:
                yield row(review, competition, mine[key], Decimal(hours), details)


@sensitive_variables()
def row(review, competition, project, hours, details):
    """One approved project as a dict by column name. The playable page is the project's best scored ship, the
    description and screenshot the latest ship's; a value we don't hold is blank, never made up."""
    person, ships = review.rsvp, [r.ship for r in project.rows]
    first, last = (details["given_name"], details["family_name"]) if details["given_name"] else _split(person.name)
    return {
        "Code URL": project.repo_url,
        "Playable URL": _url("ship", project.best) if project.best else "",
        "First Name": first,
        "Last Name": last,
        "Email": person.hca_email or person.email,
        "Screenshot": _url("ship_screenshot", ships[-1]),
        "Description": ships[-1].description,
        "GitHub Username": details["github_username"] or urlparse(project.repo_url).path.strip("/").split("/")[0],
        **{column: details[field] for column, field in ADDRESS.items()},
        "Optional - Override Hours Spent": hours.quantize(CENT),
        "Optional - Override Hours Spent Justification": _justification(review, project, hours),
        "Justification - Hackatime Project Name(s) + Date Range(s)": _hackatime_ranges(ships, competition),
        "Justification - Submitter Hackatime ID": person.hackatime_id or "",
        "Justification - Lapse Links": " ".join(dict.fromkeys(link for s in ships for link in s.lapse.split())),
        "Slack ID": person.slack_id,
    }


def _split(name):
    """First word and the rest, for people whose sign-in predates given_name and family_name."""
    first, _, last = name.strip().partition(" ")
    return first, last.strip()


def _url(view, ship):
    return haggle.SITE_URL + reverse(view, args=[ship.pk])


def _hackatime_ranges(ships, competition):
    """Each Hackatime project with the UTC dates its hours were counted over, as Unified wants them: "name
    M/D/YYYY-M/D/YYYY", comma separated. A ship counts a project from its last ship naming it, else from the week's
    opening, so the hours run from the opening to the last ship that names it. `ships` come oldest first."""
    spelled, last = {}, {}
    for ship in ships:
        for name in names(ship.hackatime_project):
            spelled.setdefault(name.lower(), name)
            last[name.lower()] = ship.created
    start = _date(competition.opens_at)
    return ", ".join(f"{spelled[key]} {start}-{_date(at)}" for key, at in last.items())


def _date(moment):
    day = moment.astimezone(UTC).date()
    return f"{day.month}/{day.day}/{day.year}"


def _justification(review, project, hours):
    known = any(r.hours is not None for r in project.rows)
    tracked = hours_text(project.hours) if known else "unknown"
    return f"Ships: {len(project.rows)}. Hackatime hours: {tracked}. Approved hours: {hours_text(hours)}. {review.note}".strip()


def _safe(value):
    """A spreadsheet runs a cell that starts with = + - @ (or a tab or return) as a formula, and participants choose
    names, project names and descriptions, so such a cell gets a leading quote."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return "" if value is None else value


def text(table):
    """The CSV file for these rows (from `rows`), header first."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    writer.writerows([_safe(values[column]) for column in COLUMNS] for values in table)
    return out.getvalue()
