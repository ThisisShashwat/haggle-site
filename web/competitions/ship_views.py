"""Pages about ships: the Ship tab (form and your ships), a ship's playable page, and its screenshot."""

import logging
from decimal import ROUND_DOWN, Decimal

from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_GET, require_POST
from django_ratelimit.core import is_ratelimited
from django_ratelimit.decorators import ratelimit

from config import haggle
from rsvp import identity, slack
from rsvp.models import RSVP

from . import catalog, github_app, issues, lapse, lookups, preflight, projects, scoring, ships, trials
from .forms import ShipForm
from .models import AnswerKey, Ship, Trial
from .views import competition_or_404, tab_context


log = logging.getLogger(__name__)


def _me(request):
    return identity.signed_in(request)


def _person_key(group, request):
    """Pre-flight checks are limited per person (each reads GitHub and may call the AI)."""
    me = _me(request)
    return f"rsvp:{me.pk}" if me else request.META.get("REMOTE_ADDR", "")


def _too_many_checks(request):
    """Counts one pre-flight against the person's daily limit; True once they're over it. Only real checks count,
    not a form sent back with a typo."""
    return is_ratelimited(request, group="preflight", key=_person_key, rate=f"{haggle.PREFLIGHTS_PER_DAY}/d", increment=True)


TOO_MANY_CHECKS = f"That's {haggle.PREFLIGHTS_PER_DAY} checks in a day. Try again later."


def _send_for_details(me, blocked):
    """True when the only thing between this person and shipping is the details Unified needs (HCA_PII_SCOPES on) and
    they haven't been sent for them yet: they go straight to Hack Club sign-in, with no message. Marked first
    (pii_asked_at), so an account with no address on file isn't sent round in a loop; it gets the note instead."""
    if blocked != ships.DETAILS_MISSING or me.pii_asked_at:
        return False
    return bool(RSVP.objects.filter(pk=me.pk, pii_asked_at__isnull=True).update(pii_asked_at=timezone.now()))


def _to_sign_in(competition):
    """Hack Club sign-in (asking for birthday and address too), then back to the Ship tab."""
    return redirect(f"{reverse('join')}?{urlencode({'details': 1, 'next': reverse('submit', args=[competition.slug])})}")


@ratelimit(key="ip", rate="20/m", method="POST", block=True)
def submit(request, slug):
    competition = competition_or_404(slug)
    me = _me(request)
    blocked = ships.why_not(me, competition)
    if _send_for_details(me, blocked):
        return _to_sign_in(competition)
    mine = list(Ship.objects.filter(rsvp=me, competition=slug).exclude(status=Ship.DRAFT)
                .defer("screenshot", "predictions", "log", "demo_log", "predict_py")[:20]) if me else []
    draft = Ship.objects.filter(rsvp=me, competition=slug, status=Ship.DRAFT).defer("predictions", "log", "demo_log", "predict_py").first() if me else None
    form = ShipForm(request.POST or None, request.FILES or None, last=mine[0] if mine else None,  # their own latest ship
                    draft=draft, person=me, competition=competition)
    if request.method == "POST" and not blocked and form.is_valid():
        ship, blocked = (None, TOO_MANY_CHECKS) if _too_many_checks(request) else ships.draft(me, competition, form.cleaned_data)
        if ship:
            return _checked(request, ship, competition)
    return render(request, "competitions/submit.html", tab_context(competition, "submit") | {
        "form": form, "blocked": blocked, "sign_in_again": blocked == ships.DETAILS_MISSING, "mine": mine, "person": me,
        "left_today": me and max(0, haggle.SUBMISSIONS_PER_DAY - ships.ships_today(me, competition)),
        "tracked": _tracked(me, competition) if me else None,
        "github_app_url": github_app.install_url(),
        "goal": _goal(me, competition) if me else None,
        "runner": {"python": haggle.RUNNER_PYTHON, "packages": haggle.RUNNER_PACKAGES, "minutes": haggle.RUN_MINUTES,
                   "install_minutes": haggle.INSTALL_MINUTES, "memory": haggle.RUN_MEMORY},
    })


def ship(request, pk):
    """A ship's own page: its playable URL. Anyone can open it; only the person who shipped sees why one failed, the
    checks, and a draft at all."""
    ship = get_object_or_404(Ship.objects.select_related("rsvp").defer("predictions", "log", "screenshot", "predict_py"), pk=pk)
    competition = catalog.get(ship.competition)
    owner = getattr(_me(request), "pk", None) == ship.rsvp_id
    if competition is None or (ship.status == Ship.DRAFT and not owner):
        raise Http404("No such ship")
    return render(request, "competitions/ship.html", {
        "nav": "competitions", "competition": competition, "ship": ship, "owner": owner,
        "final": competition.status == "finished",
        "projects": _demo_projects(ship, competition) if ship.status == Ship.SCORED else [],
        "tryout": _tryout(ship, competition),
        "dm": owner and slack.can_dm(ship.rsvp),
        "checklist": [{"level": issues.issue(f).level, "text": issues.text(f)} for f in issues.for_person(ship.findings)] if owner else [],
        "blocked": issues.blocked(ship.findings),
    })


@require_POST
def go(request, pk):
    """Ship a checked draft (the "Ship it" or "Ship anyway" button)."""
    ship = _own_draft(request, pk)
    competition = catalog.get(ship.competition)
    if _send_for_details(ship.rsvp, ships.why_not(ship.rsvp, competition)):
        return _to_sign_in(competition)
    reason = preflight.go(ship, competition)
    if reason:
        messages.error(request, reason)
    return redirect("ship", pk=ship.pk)


@require_POST
@ratelimit(key="ip", rate="20/m", block=True)
def check_again(request, pk):
    """Run the checks again on the draft, at the repo's newest commit (after the person pushed a fix)."""
    ship = _own_draft(request, pk)
    competition = catalog.get(ship.competition)
    reason = ships.why_not(ship.rsvp, competition) or (_too_many_checks(request) and TOO_MANY_CHECKS)
    if reason:
        messages.error(request, reason)
        return redirect("ship", pk=ship.pk)
    preflight.forget(ship)
    return _checked(request, ship, competition)


def _checked(request, ship, competition):
    """Run the checks. A draft with nothing to tell the person ships at once; otherwise they see the list. A check
    that crashes leaves the draft unchecked, which can't be shipped: the page offers Check again."""
    try:
        ship = preflight.check(ship, competition)
    except Exception:
        log.exception("Pre-flight check failed for ship %s", ship.pk)
        messages.error(request, "We couldn't finish checking your repo. Press Check again in a minute.")
        return redirect("ship", pk=ship.pk)
    if not issues.for_person(ship.findings):
        reason = preflight.go(ship, competition)
        if reason:
            messages.error(request, reason)
    return redirect("ship", pk=ship.pk)


def _own_draft(request, pk):
    me = _me(request)
    if me is None:
        raise Http404("No such ship")
    return get_object_or_404(Ship.objects.select_related("rsvp"), pk=pk, rsvp=me, status=Ship.DRAFT)


@require_GET
def screenshot(request, pk):
    """Public once shipped. A draft's screenshot is its owner's alone and never cached: the person may still crop it."""
    ship = get_object_or_404(Ship.objects.only("screenshot", "screenshot_type", "status", "rsvp_id"), pk=pk)
    draft = ship.status == Ship.DRAFT
    if draft and getattr(_me(request), "pk", None) != ship.rsvp_id:
        raise Http404("No such ship")
    response = HttpResponse(bytes(ship.screenshot), content_type=ship.screenshot_type)
    response["Cache-Control"] = "private, no-store" if draft else "public, max-age=86400"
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


def _tracked(me, competition):
    """Hackatime hours across this person's ships this week (each ship counts the time since the last one on the same
    project, so they add up), or None when Hackatime never answered."""
    seconds = [s for s in Ship.objects.filter(rsvp=me, competition=competition.slug).exclude(status=Ship.DRAFT)
               .values_list("hackatime_seconds", flat=True) if s is not None]
    return (Decimal(sum(seconds)) / 3600).quantize(Decimal("0.1")) if seconds else None


def _goal(me, competition):
    """The Ship tab's goal bar: this week's Hackatime hours across all their projects against the goal they picked,
    with the mark a project needs to count (reached once every project has it)."""
    mine = projects.for_person(me, competition)
    hours, goal = _tenths(sum(p.seconds for p in mine)), me.goal
    return {"hours": hours, "goal": goal, "hit": hours >= goal, "fill": min(100, int(hours * 100 / goal)),
            "mark": round(haggle.PROJECT_MIN_HOURS * 100 / goal, 1), "min_hours": haggle.PROJECT_MIN_HOURS,
            "counted": bool(mine) and all(p.counts for p in mine),
            "choices": haggle.GOAL_CHOICES, "lowest": haggle.PROJECT_MIN_HOURS + 1, "highest": haggle.GOAL_MAX_HOURS}


def _tenths(seconds):
    """Hours to a tenth, never rounded up, so a project just under the minimum never shows as having it."""
    return (Decimal(seconds) / 3600).quantize(Decimal("0.1"), ROUND_DOWN)


def _tryout(ship, competition):
    """What the live-prediction section needs, or None when this ship doesn't offer it (trials.available)."""
    if not trials.available(ship):
        return None
    return {"sample": trials.sample(competition), "rows": haggle.TRIAL_ROWS, "bytes": haggle.TRIAL_BYTES, "seconds": haggle.TRIAL_SECONDS}


@require_POST
def try_ship(request, pk):
    """Start a live prediction on a visitor's CSV (the page uploads the file, or the sample or the editor's rows as one). JSON: where to poll."""
    ship = get_object_or_404(Ship.objects.defer("predictions", "log", "screenshot", "predict_py"), pk=pk)
    competition = catalog.get(ship.competition)
    if competition is None or not trials.available(ship):
        raise Http404("No live predictions here")
    me = _me(request)
    if is_ratelimited(request, group="trial", key=_person_key if me else "ip", rate=haggle.TRIALS_PER_VISITOR, increment=True):
        return JsonResponse({"error": "That's a lot of tries. Try again in an hour."}, status=429)
    try:
        upload = request.FILES.get("csv")
        if not upload:
            raise scoring.Invalid("Choose a CSV first.")
        trial = trials.start(ship, trials.rows_from_upload(upload.read(haggle.TRIAL_BYTES + 1), competition), me)
    except scoring.Invalid as problem:
        return JsonResponse({"error": str(problem)}, status=400)
    return JsonResponse({"url": reverse("trial", args=[trial.key])})


@require_GET
def trial_status(request, key):
    return JsonResponse(trials.status(get_object_or_404(Trial, key=key)))


@require_GET
def hackatime_projects(request, slug):
    """The signed-in person's Hackatime projects with their hours since the week opened, for the Ship form's picker: the
    only names the form takes (ShipForm checks again). `projects` is null when Hackatime didn't say (private stats and
    no token, down), and empty when it has no time for them this week."""
    competition, me = competition_or_404(slug), _me(request)
    if me is None:
        raise Http404("Sign in first")
    found = lookups.hackatime_projects(me, competition)
    return JsonResponse({"projects": None if found is None else
                         [{"name": name, "hours": round(seconds / 3600, 1)} for name, seconds in found]})


@require_GET
@ratelimit(key=_person_key, rate="60/m", block=True)
def lapse_check(request):
    """One link from a Lapse row of the Ship form: the timelapse's real recorded minutes and whether Lapse lists the
    signed-in person as its owner, or that Lapse can't find it (`not_found`) or didn't answer (`unavailable`). The
    owner's Slack id itself is never sent. ShipForm checks again on Ship."""
    me = _me(request)
    if me is None:
        raise Http404("Sign in first")
    found = lapse.parse(request.GET.get("link", ""))
    if found is None:
        return JsonResponse({"status": "invalid"}, status=400)
    timelapse = lookups.timelapse(found)
    if timelapse.status != "ok":
        return JsonResponse({"status": timelapse.status})
    return JsonResponse({"status": "ok", "minutes": round(timelapse.seconds / 60),
                         "mine": bool(me.slack_id) and timelapse.owner == me.slack_id})
