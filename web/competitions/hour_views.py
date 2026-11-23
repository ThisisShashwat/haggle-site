"""The Hours tab: claim the week's hours, see the automatic checks and what staff decided. A person only ever sees
their own claim: it is looked up by who is signed in, never by anything in the request."""

from django.contrib import messages
from django.shortcuts import redirect, render
from django_ratelimit.decorators import ratelimit

from config import haggle
from rsvp import identity

from . import hours
from .forms import HoursForm
from .models import Ship
from .views import competition_or_404, tab_context


@ratelimit(key="ip", rate="10/m", method="POST", block=True)  # each send asks Hackatime, GitHub and Lapse
def hours_tab(request, slug):
    competition = competition_or_404(slug)
    me = identity.signed_in(request)
    blocked = hours.why_not(me, competition)
    claim = hours.claim_for(me, competition) if me else None
    form = HoursForm(request.POST or None, competition=competition, initial=_initial(me, competition, claim))
    if request.method == "POST" and not blocked and form.is_valid():
        try:
            hours.send(me, competition, form.cleaned_data)
        except hours.Refused as problem:
            messages.error(request, str(problem))
        else:
            messages.success(request, "Sent. A person reviews it soon, and the result shows here.")
        return redirect("hours", slug=slug)
    return render(request, "competitions/hours.html", tab_context(competition, "hours") | {
        "form": form, "blocked": blocked, "claim": claim, "min_hours": haggle.MIN_CLAIM_HOURS,
    })


def _initial(rsvp, competition, claim):
    """The form as they last sent it, or else filled from their latest ship's Hackatime project and Lapse links."""
    if claim:
        return {"projects": ", ".join(claim.hackatime_projects), "hours": claim.hours, "lapse": "\n".join(claim.lapse_links)}
    ship = Ship.objects.filter(rsvp=rsvp, competition=competition.slug).only("hackatime_project", "lapse").first() if rsvp else None
    return {"projects": ship.hackatime_project, "lapse": ship.lapse} if ship else {}
