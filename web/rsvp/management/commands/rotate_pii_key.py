"""Encrypt every stored PII and Hackatime token again with the newest PII_KEY (docs/20-pii.md, "Rotating the key"): put
the new key first in PII_KEY and deploy, run this, then drop the old key. Values no key reads are counted and left alone."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ... import pii
from ...models import RSVP

FIELDS = ("pii", "hackatime_token")


class Command(BaseCommand):
    help = "Re-encrypt every RSVP's PII and Hackatime token with the first key in PII_KEY."

    def handle(self, **options):
        if not settings.PII_KEYS:
            raise CommandError("PII_KEY isn't set.")
        rotated = unreadable = 0
        for rsvp in RSVP.objects.exclude(pii="", hackatime_token="").only("pk", *FIELDS):
            for field in FIELDS:
                old = getattr(rsvp, field)
                new = pii.rotate(old) if old else ""
                if new is None:
                    unreadable += 1
                elif new:  # only if a sign-in didn't write it meanwhile
                    rotated += RSVP.objects.filter(pk=rsvp.pk, **{field: old}).update(**{field: new})
        self.stdout.write(f"Re-encrypted {rotated} values with the newest key. {unreadable} no key reads were left as they are.")
