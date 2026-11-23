"""The Ships tab of the admin panel, at /admin/ships/: every ship of a week that got past pre-flight, newest first, with
its status, live score and flags, and links to the ship and to its owner's review. Drafts never show."""

from django.core.paginator import Paginator
from django.shortcuts import render

from rsvp.views import admin_only

from . import catalog, issues, projects
from .models import Ship
from .review_views import week_of

PER_PAGE = 50
STATUSES = [(key, label) for key, label in Ship.STATUSES if key != Ship.DRAFT]


@admin_only
def ships(request):
    competition = week_of(request)
    status = request.GET.get("status", "")
    found = projects.shipped(competition).order_by("-created", "-pk")
    if status in dict(STATUSES):
        found = found.filter(status=status)
    page = Paginator(found, PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "competitions/ships.html", {
        "nav": "admin", "section": "ships", "competition": competition, "weeks": catalog.all_competitions(),
        "statuses": STATUSES, "status": status, "page": page,
        "rows": [{"ship": ship, "flags": _flags(ship)} for ship in page],
    })


def _flags(ship):
    return [{"level": issues.issue(f).level, "text": issues.text(f)} for f in issues.staff_flags(ship.findings)]
