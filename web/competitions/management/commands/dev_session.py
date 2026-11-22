"""Local testing only: sign a browser in as a test player without Hack Club Auth.

    manage.py dev_session            (prints a line to paste into the browser console on the local site)
    manage.py dev_session --name Bo  (another player)
"""

from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from rsvp import identity
from rsvp.models import RSVP


class Command(BaseCommand):
    help = "Debug only: make a signed-in test player and print the session cookie to set."

    def add_arguments(self, parser):
        parser.add_argument("--name", default="Test Player")

    def handle(self, name, **options):
        if not settings.DEBUG:
            raise CommandError("Only with debug on (the local dev server).")
        handle = name.lower().replace(" ", "-")
        rsvp, _ = RSVP.objects.get_or_create(hca_id=f"dev!{handle}", defaults={
            "email": f"{handle}@example.com", "name": name, "signed_in_at": timezone.now()})
        session = SessionStore()
        identity.remember(session, rsvp)
        session["me"] = {"name": name.split(" ")[0], "number": rsvp.pk}
        session.create()
        self.stdout.write(f'document.cookie = "{settings.SESSION_COOKIE_NAME}={session.session_key}; path=/"; location.reload();')
