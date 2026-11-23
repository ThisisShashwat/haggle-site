"""The Metrics and People tabs of the admin panel, and one visitor's journey. The panel's other tabs (Reviews, Ships)
live in competitions/review_views.py. Every view is admin_only, which checks the allowlist on each request."""

from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from . import dashboard
from .models import RSVP, Event, Visitor
from .views import admin_only


@admin_only
def home(request):
    return redirect("metrics")


@admin_only
def metrics(request, view="overview"):
    """One sub-tab of the metrics. The range (?days=) stays on every sub-tab link."""
    if view not in dashboard.VIEWS:
        raise Http404("No such metrics page")
    days = request.GET.get("days", "30")
    days = int(days) if days in dashboard.RANGES else 30
    page = dashboard.build(days, view)
    return render(request, "rsvp/metrics.html", {
        **page, "nav": "admin", "section": "metrics", "view": view, "subtabs": _subtabs(view, days),
        "setup": _setup(request) if view == "health" else None,
    })


def _subtabs(current, days):
    url = lambda slug: reverse("metrics") if slug == "overview" else reverse("metrics_view", args=[slug])
    return [{"label": label, "url": f"{url(slug)}?days={days}", "active": slug == current} for slug, label in dashboard.VIEWS.items()]


def _setup(request):
    """Which headers carry the visitor's IP behind the host's proxy, to set RATELIMIT_IP_META_KEY. Shown, never stored."""
    setup = {key: request.META.get(key, "") for key in
             ("REMOTE_ADDR", "HTTP_X_REAL_IP", "HTTP_X_FORWARDED_FOR", "HTTP_CF_CONNECTING_IP", "HTTP_X_FORWARDED_PROTO")}
    setup["RATELIMIT_IP_META_KEY"] = settings.RATELIMIT_IP_HEADER or "(not set: REMOTE_ADDR)"
    return setup


@admin_only
def people(request):
    return render(request, "rsvp/people.html", {"nav": "admin", "section": "people", "rsvps": dashboard.rsvp_rows()})


@admin_only
def journey(request, vid):
    """One visitor's journey. For a signed-in person, every browser they signed in on, merged."""
    visitor = get_object_or_404(Visitor, pk=vid)
    browsers = Visitor.objects.filter(hca_id=visitor.hca_id) if visitor.hca_id else Visitor.objects.filter(pk=vid)
    rsvp = RSVP.objects.filter(hca_id=visitor.hca_id).first() if visitor.hca_id else RSVP.objects.filter(visitor=visitor).first()
    return render(request, "rsvp/visitor.html", {
        "nav": "admin", "section": "people",
        "visitor": visitor,
        "browsers": browsers.order_by("first_seen"),
        "first_seen": min(b.first_seen for b in browsers), "last_seen": max(b.last_seen for b in browsers),
        "rsvp": rsvp,
        "events": Event.objects.filter(visitor__in=browsers).select_related("visitor")[:1000],
    })
