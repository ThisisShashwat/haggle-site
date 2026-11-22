"""Hours claims. A person with a scored ship sends one claim a week (Hackatime projects, Lapse links, hours) and can
change and resend it until staff decide. Staff approve some hours, ask for changes or reject, with a note the person
reads. Sits above checks.py. A broken rule raises Refused with a sentence for whoever clicked. Every write is guarded
by the claim's status and when it was sent, so a resend and a decision at the same moment can't overwrite each other."""

from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import checks, leaderboard
from .models import HoursClaim, hours_text

DECISIONS = {"approve": HoursClaim.APPROVED, "changes": HoursClaim.CHANGES, "reject": HoursClaim.REJECTED}
CHANGED = "Your claim changed while you sent it. Reload the page and try again."
CENT = Decimal("0.01")


class Refused(Exception):
    """A rule said no. The message is for whoever clicked."""


def why_not(rsvp, competition):
    """Why this person can't claim hours for this week, or None if they can. Claims stay open after the week closes."""
    if competition.status == "upcoming":
        return "This week hasn't started."
    if rsvp is None:
        return "Join haggle to claim hours."
    if leaderboard.best_ship(competition, rsvp) is None:
        return "Hours open once you have a scored ship this week."
    return None


def claim_for(rsvp, competition):
    return HoursClaim.objects.filter(rsvp=rsvp, competition=competition.slug).first()


def send(rsvp, competition, data):
    """Check a claim from a valid HoursForm's cleaned data and put it in the review queue. Sending again replaces the
    claim and starts a fresh review. Returns the claim."""
    reason = why_not(rsvp, competition)
    if reason:
        raise Refused(reason)
    before = claim_for(rsvp, competition)
    if before and not before.editable:
        raise Refused("This claim was already reviewed, so it can't change.")
    ship = leaderboard.best_ship(competition, rsvp)
    facts = checks.collect(rsvp, competition, ship, data["projects"], data["lapse"])
    fields = {
        "hackatime_projects": data["projects"], "lapse_links": data["lapse"], "hours": data["hours"],
        "tracked_hours": checks.tracked_hours(facts.stats), "checks": checks.run(rsvp, competition, ship, data["hours"], facts),
        "sent_at": timezone.now(), "status": HoursClaim.PENDING,
        "approved_hours": None, "reviewer_note": "", "reviewed_at": None, "reviewed_by": None,
    }
    if before is None:
        return _create(rsvp, competition, fields)
    if not HoursClaim.objects.filter(pk=before.pk, status__in=HoursClaim.EDITABLE, sent_at=before.sent_at).update(**fields):
        raise Refused(CHANGED)
    return HoursClaim.objects.get(pk=before.pk)


def _create(rsvp, competition, fields):
    try:
        with transaction.atomic():
            return HoursClaim.objects.create(rsvp=rsvp, competition=competition.slug, **fields)
    except IntegrityError:  # another send for the same week got there first
        raise Refused(CHANGED) from None


# Staff ------------------------------------------------------------------------------------------

def queue():
    """Claims waiting for review: the worst check first, then the oldest."""
    waiting = HoursClaim.objects.filter(status=HoursClaim.PENDING).select_related("rsvp")
    return sorted(waiting, key=lambda claim: (-_severity(claim), claim.sent_at))


def _severity(claim):
    return HoursClaim.LEVELS.index(claim.worst) if claim.worst else len(HoursClaim.LEVELS)  # nothing checked: look first


def recent(limit=20):
    """The latest decisions, so one can be checked after the fact."""
    return HoursClaim.objects.exclude(status=HoursClaim.PENDING).select_related("rsvp", "reviewed_by").order_by("-reviewed_at")[:limit]


def decide(claim, reviewer, decision, hours="", note="", sent=""):
    """One decision on a waiting claim, as the reviewer saw it: `sent` is when it was sent according to their page.
    Approving takes the hours (at least 0.01, at most what was claimed); asking for changes or rejecting needs a note."""
    note = note.strip()
    if decision not in DECISIONS:
        raise Refused("Choose approve, ask for changes or reject.")
    approved = _approved_hours(hours, claim.hours) if decision == "approve" else None
    if decision != "approve" and not note:
        raise Refused("Write a note so they know what to do.")
    if sent != claim.sent_at.isoformat():
        raise Refused("They sent this claim again after the page loaded. Look at it again.")
    updated = HoursClaim.objects.filter(pk=claim.pk, status=HoursClaim.PENDING, sent_at=claim.sent_at).update(
        status=DECISIONS[decision], approved_hours=approved, reviewer_note=note, reviewed_at=timezone.now(), reviewed_by=reviewer)
    if not updated:
        raise Refused("That claim isn't waiting for review any more.")


def _approved_hours(raw, claimed):
    try:
        hours = Decimal(str(raw).strip())
    except InvalidOperation:
        raise Refused("Hours must be a number.") from None
    if not hours.is_finite() or not CENT <= hours <= claimed:
        raise Refused(f"Approve at least 0.01 and at most the {hours_text(claimed)} hours claimed.")
    return hours.quantize(CENT)
