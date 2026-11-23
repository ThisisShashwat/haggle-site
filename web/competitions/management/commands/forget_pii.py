"""Delete people's personal data (rsvp/pii.py: first and last name, birthday, address, GitHub username, and the Hackatime token)
once Hack Club HQ has what it needs. docs/20-pii.md, "Retention", says when to run which:

    manage.py forget_pii --days 30    every day: everyone nothing needs any more (see `done_with`)
    manage.py forget_pii --everyone   at the season's end, once HQ has the last week

One person, on request: the "Delete their encrypted details for HQ" action on RSVPs in /admin/db/."""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from rsvp import pii
from rsvp.models import RSVP

from ...models import ExportLog, WeekReview


class Command(BaseCommand):
    help = "Delete the encrypted personal data of people Hack Club HQ no longer needs it for (--days N), or of everyone."

    def add_arguments(self, parser):
        which = parser.add_mutually_exclusive_group(required=True)
        which.add_argument("--days", type=int, help="Keep it this many days after the last sign-in, ship and export.")
        which.add_argument("--everyone", action="store_true", help="Everyone, at the season's end.")

    def handle(self, days=None, everyone=False, **options):
        people = RSVP.objects.all() if everyone else RSVP.objects.filter(pk__in=list(done_with(timezone.now() - timedelta(days=days))))
        self.stdout.write(f"Deleted the personal data of {pii.forget(people)} people.")


def done_with(cutoff):
    """Ids of people whose personal data nothing needs any more: last written (at a sign-in) before `cutoff`, no ship
    since, and every approved week of theirs sent to HQ (an export after the decision) before it."""
    sent = ExportLog.objects.filter(at__lte=cutoff)
    for rsvp in RSVP.objects.exclude(pii="", hackatime_token="").only("pk", "pii"):
        written = pii.written_at(rsvp)
        if (written and written > cutoff) or rsvp.ships.filter(created__gt=cutoff).exists():
            continue
        weeks = rsvp.week_reviews.filter(status=WeekReview.APPROVED)
        if all(sent.filter(competition=week.competition, at__gte=week.reviewed_at).exists() for week in weeks):
            yield rsvp.pk
