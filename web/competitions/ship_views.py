"""Pages about ships: the Ship tab (form and your ships), a ship's playable page, and its screenshot."""

from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET
from django_ratelimit.decorators import ratelimit

from config import haggle
from rsvp.models import RSVP

from . import catalog, scoring, ships
from .forms import ShipForm
from .models import AnswerKey, Ship
from .views import competition_or_404, tab_context


def _me(request):
    return RSVP.objects.filter(pk=request.session.get("rsvp"), signed_in_at__isnull=False).first()


@ratelimit(key="ip", rate="20/m", method="POST", block=True)
def submit(request, slug):
    competition = competition_or_404(slug)
    me = _me(request)
    blocked = ships.why_not(me, competition)
    form = ShipForm(request.POST or None, request.FILES or None, initial={"display_name": me.board_name if me else ""})
    if request.method == "POST" and not blocked and form.is_valid():
        ship, blocked = ships.submit(me, competition, form.cleaned_data)
        if ship:
            return redirect("ship", pk=ship.pk)
    mine = list(Ship.objects.filter(rsvp=me, competition=slug).defer("screenshot", "predictions", "log")[:20]) if me else []
    return render(request, "competitions/submit.html", tab_context(competition, "submit") | {
        "form": form, "blocked": blocked, "mine": mine,
        "left_today": me and max(0, haggle.SUBMISSIONS_PER_DAY - ships.ships_today(me, competition)),
        "runner": {"python": haggle.RUNNER_PYTHON, "packages": haggle.RUNNER_PACKAGES, "minutes": haggle.RUN_MINUTES,
                   "install_minutes": haggle.INSTALL_MINUTES, "memory": haggle.RUN_MEMORY},
    })


def ship(request, pk):
    """A ship's own page: its playable URL. Anyone can open it; only the person who shipped sees why one failed."""
    ship = get_object_or_404(Ship.objects.select_related("rsvp").defer("predictions", "log", "screenshot"), pk=pk)
    competition = catalog.get(ship.competition)
    if competition is None:
        raise Http404("No such competition")
    return render(request, "competitions/ship.html", {
        "nav": "competitions", "competition": competition, "ship": ship,
        "owner": request.session.get("rsvp") == ship.rsvp_id,
        "final": competition.status == "finished",
        "projects": _demo_projects(ship, competition) if ship.status == Ship.SCORED else [],
    })


@require_GET
def screenshot(request, pk):
    ship = get_object_or_404(Ship.objects.only("screenshot", "screenshot_type"), pk=pk)
    response = HttpResponse(bytes(ship.screenshot), content_type=ship.screenshot_type)
    response["Cache-Control"] = "public, max-age=86400"
    response["Content-Security-Policy"] = "default-src 'none'"
    return response


def _demo_projects(ship, competition):
    """The demo projects this ship guessed: what the page shows about each, its real hours and the model's guess."""
    key = AnswerKey.objects.filter(competition=ship.competition).only("demo").first()
    if key is None:
        return []
    return [
        {"facts": [(label, row.get(column, "")) for column, label in competition.demo_columns],
         "truth": float(row[competition.target_column]), "guess": ship.demo[row[competition.id_column]]}
        for row in scoring.read_demo(key.demo_csv()) if row[competition.id_column] in ship.demo
    ]
