"""Free coins for invites: every INVITES_PER_COIN people who signed up through someone's link and got more than
INVITE_MIN_HOURS approved, across all weeks, earn that someone 1 coin. Approved means staff's weekly review, so hours
nobody approved never count. Who invited whom is recorded at sign-up (rsvp/views.py)."""

from collections import defaultdict
from decimal import Decimal

from config import haggle

from .models import WeekReview


def approved_hours(people):
    """{rsvp id: approved hours across every week} for these people's ids; someone with none is left out."""
    hours = defaultdict(Decimal)
    for review in WeekReview.objects.filter(rsvp__in=people, status=WeekReview.APPROVED):
        hours[review.rsvp_id] += review.total_hours
    return hours


def progress(rsvp):
    """(people who signed up through their link, how many of them count, coins earned)."""
    invitees = list(rsvp.invitees.values_list("pk", flat=True))
    counted = sum(1 for hours in approved_hours(invitees).values() if hours > haggle.INVITE_MIN_HOURS)
    return len(invitees), counted, counted // haggle.INVITES_PER_COIN
