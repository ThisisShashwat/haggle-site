"""The staff side of hours claims at /admin/reviews/: the queue, one claim with its decision form, and the CSV of
approved claims for HQ. Every view is admin_only, which checks the allowlist on each request."""

from django.contrib import messages
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from rsvp.views import admin_only

from . import catalog, hours, leaderboard, ysws
from .models import HoursClaim


@admin_only
def queue(request):
    return render(request, "competitions/reviews.html", {"nav": "admin", "waiting": hours.queue(), "recent": hours.recent()})


@admin_only
def review(request, pk):
    claim = get_object_or_404(HoursClaim.objects.select_related("rsvp", "reviewed_by"), pk=pk)
    if request.method == "POST":
        return _decide(request, claim)
    competition = catalog.get(claim.competition)
    return render(request, "competitions/review.html", {
        "nav": "admin", "claim": claim, "week": competition,
        "ship": competition and leaderboard.best_ship(competition, claim.rsvp),
        "suggested": min(claim.hours, claim.tracked_hours) if claim.tracked_hours is not None else claim.hours,
    })


def _decide(request, claim):
    """Approve, ask for changes or reject, then open the next waiting claim (or go back to the queue)."""
    post = request.POST
    try:
        hours.decide(claim, request.user, post.get("decision", ""), post.get("hours", ""), post.get("note", ""), post.get("sent", ""))
    except hours.Refused as problem:
        messages.error(request, str(problem))
        return redirect("review", pk=claim.pk)
    messages.success(request, f"Done: {claim.rsvp}.")
    waiting = hours.queue()
    return redirect("review", pk=waiting[0].pk) if waiting else redirect("reviews")


@admin_only
def export(request):
    """Every approved claim as a CSV for HQ. Built a line at a time and streamed, never written to disk."""
    response = StreamingHttpResponse(ysws.lines(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="haggle-approved-claims.csv"'
    response["Cache-Control"] = "no-store"
    return response
