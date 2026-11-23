"""Local testing only: sign a browser in as a test player without Hack Club Auth.

    manage.py dev_session            (prints a line to paste into the browser console on the local site)
    manage.py dev_session --name Bo  (another player)
    manage.py dev_session --admin    (the same session is also an admin; needs DASHBOARD_ADMINS set)
"""

from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.core.management.base import BaseCommand, CommandError
from django.test import RequestFactory
from django.utils import timezone

from rsvp import identity
from rsvp.models import RSVP
from rsvp.views import _make_admin


class Command(BaseCommand):
    help = "Debug only: make a signed-in test player and print the session cookie to set."

    def add_arguments(self, parser):
        parser.add_argument("--name", default="Test Player")
        parser.add_argument("--admin", action="store_true", help="also sign in as an admin, on the first DASHBOARD_ADMINS id")

    def handle(self, name, admin, **options):
        if not settings.DEBUG:
            raise CommandError("Only with debug on (the local dev server).")
        if admin and not settings.DASHBOARD_ADMINS:
            raise CommandError("Set DASHBOARD_ADMINS first (for example DASHBOARD_ADMINS=ident!local-admin).")
        handle = name.lower().replace(" ", "-")
        rsvp, _ = RSVP.objects.get_or_create(hca_id=f"dev!{handle}", defaults={
            "email": f"{handle}@example.com", "name": name, "signed_in_at": timezone.now()})
        session = SessionStore()
        identity.remember(session, rsvp)
        session["me"] = {"name": name.split(" ")[0], "number": rsvp.pk}
        if admin:
            request = RequestFactory().get("/")
            request.session = session
            _make_admin(request, {"sub": "dev!admin", "name": "Dev Admin"}, [sorted(settings.DASHBOARD_ADMINS)[0]])
        session.save()
        self.stdout.write(f'document.cookie = "{settings.SESSION_COOKIE_NAME}={session.session_key}; path=/"; location.reload();')
