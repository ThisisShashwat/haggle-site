"""The Reviews tab of the admin panel, at /admin/reviews/: the queue (ships held for a person, then one row per person),
every project of the week with its flags, one person with their projects and the decision form, the held-ship buttons,
and the CSV for HQ. Every view is admin_only, which checks the allowlist on each request, and finds everything by the
ids in the URL, in that week."""

from decimal import Decimal

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from config import haggle
from rsvp.models import RSVP
from rsvp.views import _back_to, admin_only

from . import catalog, issues, lapse, notify, projects, reviews, telescreen, ysws
from .models import Ship, WeekReview, hours_text


@admin_only
def queue(request):
    competition = week_of(request)
    return render(request, "competitions/reviews.html", {
        **_shell(competition, "queue"), "held": _held(competition), "people": projects.week_people(competition),
    })


@admin_only
def all_projects(request):
    """Every project of the week with its flags and ships, and the buttons for any held ship."""
    competition = week_of(request)
    mine = projects.week_projects(competition)
    names = _names(mine)
    done = {r.rsvp_id: r for r in WeekReview.objects.filter(competition=competition.slug)}
    return render(request, "competitions/review_projects.html", {
        **_shell(competition, "projects"), "projects": [_shown(p, competition, names) | {"review": done.get(p.owner.pk)} for p in mine],
    })


@admin_only
def review(request, rsvp_id, slug):
    competition = _competition(slug)
    rsvp = get_object_or_404(RSVP, pk=rsvp_id)
    mine = projects.for_person(rsvp, competition)
    if not mine:
        raise Http404("No ships that week")
    saved = WeekReview.objects.filter(rsvp=rsvp, competition=slug).first()
    form = _form(saved, mine)
    if request.method == "POST":
        form = _posted(request.POST)
        try:
            reviews.decide(rsvp, competition, request.user, form["status"], form["hours"], form["note"])
        except reviews.Refused as problem:
            messages.error(request, str(problem))
        else:
            messages.success(request, f"Saved {rsvp}.")
            return _next(competition)
    names = _names(mine)
    return render(request, "competitions/review.html", {
        **_shell(competition, None), "rsvp": rsvp, "saved": saved, "form": form,
        "inputs": [(project, form["hours"].get(project.key, "")) for project in mine], "most": reviews.week_hours(competition),
        "totals": _totals(mine), "projects": [_shown(project, competition, names) for project in mine], "lapses": _lapses(rsvp, mine),
    })


@admin_only
@require_POST
def release(request, pk):
    return _settle(request, pk, reviews.release, "Released")


@admin_only
@require_POST
def reject(request, pk):
    return _settle(request, pk, reviews.reject_held, "Rejected")


@admin_only
@require_POST
@ratelimit(key="user", rate=haggle.RATE_LIMITS["ysws_export"], block=True)
def export(request):
    """The week's approved projects as a CSV, with no personal details beyond name and email: address, birthday and
    the rest are never exportable by hand (Shashwat, 2026-11-24; docs/20-pii.md). POST with the CSRF token only, so no
    other site, link or prefetch can start a download. Never on disk or cached."""
    competition = week_of(request)
    table = list(ysws.rows(competition))
    response = HttpResponse(ysws.text(table), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="haggle-{competition.slug}-approved.csv"'
    response["Cache-Control"] = "no-store"
    return response


def _competition(slug):
    competition = catalog.get(slug)
    if competition is None:
        raise Http404("No such competition")
    return competition


def week_of(request):
    """The week in ?week=, else the live one, else the most recent."""
    slug = request.GET.get("week")
    return _competition(slug) if slug else catalog.live() or max(catalog.all_competitions(), key=lambda c: c.opens_at)


def _shell(competition, current):
    """What every Reviews page hands the admin shell: the week, the other weeks, and the section's tabs (the one named
    `current` lit)."""
    week = f"?week={competition.slug}"
    tabs = (("queue", "Queue", reverse("reviews")), ("projects", "Projects", reverse("review_projects")))
    return {"nav": "admin", "section": "reviews", "competition": competition, "weeks": catalog.all_competitions(), "export": True,
            "subtabs": [{"label": label, "url": url + week, "active": slug == current} for slug, label, url in tabs],
            "min_hours": haggle.PROJECT_MIN_HOURS}


def _queue_url(slug):
    return f"{reverse('reviews')}?week={slug}"


def _next(competition):
    """On to the next person nobody has reviewed yet, or back to the queue."""
    waiting = next((p for p in projects.week_people(competition) if p.review is None), None)
    return redirect("review", waiting.rsvp.pk, competition.slug) if waiting else redirect(_queue_url(competition.slug))


def _settle(request, pk, action, done):
    """Release or reject, then back to the page the button was on (its `next`), else the week's queue."""
    ship = get_object_or_404(Ship.objects.defer("screenshot", "predictions", "log", "demo_log", "predict_py"), pk=pk)
    if action(ship):
        messages.success(request, f"{done} ship #{ship.number} by {ship.rsvp}.")
        notify.finished(Ship.objects.select_related("rsvp").get(pk=ship.pk), [])  # a rejected ship's owner gets the DM
    else:
        messages.error(request, f"Ship #{ship.number} by {ship.rsvp} isn't held any more.")
    return redirect(_back_to(request, request.POST.get("next")) or _queue_url(ship.competition))


def _held(competition):
    """Ships the AI held for a person, oldest first, each with what alarmed it."""
    held = Ship.objects.filter(competition=competition.slug, status=Ship.HELD).select_related("rsvp")
    held = held.defer("screenshot", "predictions", "log", "demo_log", "predict_py").order_by("created")
    return [(ship, [issues.text(f) for f in issues.alerts(ship.findings)]) for ship in held]


# The decision form -----------------------------------------------------------------------------

def _form(saved, mine):
    """What the form starts with: the saved decision, or approve with each project's Hackatime hours. A project under
    the minimum has no hours to approve."""
    hours = {p.key: hours_text(p.hours) for p in mine if p.counts}
    if saved:
        hours |= {key: value for key, value in saved.project_hours.items() if key in hours}
    return {"status": saved.status if saved else WeekReview.APPROVED, "note": saved.note if saved else "", "hours": hours}


def _posted(post):
    """The form as it was sent, hours inputs named hours:<project key>."""
    hours = {name.removeprefix("hours:"): value for name, value in post.items() if name.startswith("hours:")}
    return {"status": post.get("status", ""), "note": post.get("note", ""), "hours": hours}


# What the person page shows --------------------------------------------------------------------

def _totals(mine):
    return {"projects": len(mine), "ships": sum(len(p.rows) for p in mine), "commits": sum(p.commits for p in mine),
            "hours": sum((p.hours for p in mine), Decimal(0))}


def _lapses(rsvp, mine):
    """Every Lapse timelapse on the person's ships this week, once each, in the order they first shipped it, with the
    ship numbers that listed it. Both links are rebuilt from the timelapse id, never copied from what was typed."""
    found = {}
    for ship in sorted((row.ship for project in mine for row in project.rows), key=lambda s: (s.created, s.pk)):
        for timelapse_id in filter(None, map(lapse.parse, ship.lapse.split())):
            found.setdefault(timelapse_id, []).append(ship.number)
    return [{"id": found_id, "lapse": lapse.link(found_id), "telescreen": telescreen.timelapse(rsvp.hackatime_id, found_id), "ships": numbers}
            for found_id, numbers in found.items()]


def _names(mine):
    """Names of the other people any finding points at, by id."""
    ids = {pk for p in mine for row in p.rows for f in row.ship.findings for pk in f.get("others", [])}
    return {rsvp.pk: str(rsvp) for rsvp in RSVP.objects.filter(pk__in=ids)}


def _note(finding, names):
    """A finding as the page shows it: its level, its sentence, the ship it points at (id and number) and the people it points at."""
    return {"level": issues.issue(finding).level, "text": issues.text(finding), "ship": finding.get("ship"), "number": finding.get("number"),
            "people": [(pk, names.get(pk, f"#{pk}")) for pk in finding.get("others", [])]}


def _shown(project, competition, names):
    return {"project": project, "flags": _grouped([_note(f, names) for f in project.flags]),
            "timeline": _timeline(project, competition, names), "held": [row.ship for row in project.rows if row.ship.status == Ship.HELD]}


def _grouped(notes):
    """One line per distinct flag in a project's header, with every ship that raised it."""
    lines = {}
    for note in notes:
        line = lines.setdefault((note["level"], note["text"], tuple(note["people"])), note | {"ship": None, "ships": []})
        line["ships"].append((note["ship"], note["number"]))
    return list(lines.values())


def _timeline(project, competition, names):
    timeline, previous = [], None
    for row in project.rows:
        ship = row.ship
        timeline.append({
            "row": row, "gap": _span(row.gap), "change": _change(row.score_change), "trend": _trend(row.score_change, competition),
            "commit_url": f"{ship.repo_url}/commit/{ship.commit}" if ship.commit else "",
            "diff_url": f"{ship.repo_url}/compare/{previous.commit}...{ship.commit}" if previous and previous.commit and ship.commit else "",
            "seen": [_note(f, names) for f in issues.for_person(ship.findings)],
            "staff": [_note(f, names) for f in issues.staff_flags(ship.findings) + _info(ship)],
        })
        previous = ship
    return timeline


def _info(ship):
    return [f for f in ship.findings if issues.issue(f).level == issues.INFO]


def _span(gap):
    """2h 15m, or "first" for a project's first ship."""
    if gap is None:
        return "first"
    minutes = int(gap.total_seconds() // 60)
    parts = [(minutes // 1440, "d"), (minutes % 1440 // 60, "h"), (minutes % 60, "m")]
    return " ".join(f"{n}{unit}" for n, unit in parts if n) or "0m"


def _change(change):
    return "" if change is None else f"{change:+.4f}"


def _trend(change, competition):
    """"better" or "worse" for a score change, "" for none."""
    if not change:
        return ""
    return "better" if (change > 0) == competition.metric.higher_is_better else "worse"
