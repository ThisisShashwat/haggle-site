"""The local-only dev_session command: a test player, and with --admin an admin too."""

import re
from io import StringIO

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings

from rsvp.models import RSVP


def session_key(*args):
    out = StringIO()
    call_command("dev_session", *args, stdout=out)
    return re.search(r"=(\w+); path", out.getvalue()).group(1)


def client_with(key):
    client = Client()
    client.cookies[settings.SESSION_COOKIE_NAME] = key
    return client


@override_settings(DEBUG=True, DASHBOARD_ADMINS={"ident!local-admin"})
class DevSession(TestCase):
    def test_a_player_session_is_not_an_admin(self):
        client = client_with(session_key("--name", "Bo"))
        self.assertTrue(RSVP.objects.filter(hca_id="dev!bo").exists())
        self.assertTrue(client.get("/admin/metrics/")["Location"].startswith("/auth/admin/"))

    def test_with_admin_the_same_session_also_opens_the_admin_panel(self):
        client = client_with(session_key("--admin"))
        for url in ("/admin/metrics/", "/admin/reviews/", "/admin/ships/", "/admin/people/"):
            self.assertEqual(client.get(url).status_code, 200, url)
        self.assertEqual(client.session["me"]["name"], "Test")  # still the player

    @override_settings(DASHBOARD_ADMINS=set())
    def test_admin_needs_someone_on_the_list(self):
        with self.assertRaises(CommandError):
            session_key("--admin")

    @override_settings(DEBUG=False)
    def test_never_with_debug_off(self):
        with self.assertRaises(CommandError):
            session_key("--admin")
