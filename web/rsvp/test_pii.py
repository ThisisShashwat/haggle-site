"""Personal data for Hack Club HQ (rsvp/pii.py, docs/20-pii.md): never in the database in clear, nothing without PII_KEY,
keys that rotate, claims read right, the scopes asked for, and never on an admin page, in an event or in a log.
Every value here is made up."""

import base64
import hashlib
import io
import logging
import os
import runpy
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings

from . import hackatime_link, hackclub, pii
from .models import RSVP, Event
from .tests import CHROME, PERSON, TO_HACK_CLUB

KEY, NEW_KEY = Fernet.generate_key().decode(), Fernet.generate_key().decode()
EVERY_SCOPE = f"{hackclub.SCOPES} {hackclub.PII_SCOPES}"
ADDRESS = {"street_address": "12 Crescent Lane\nFlat 4B", "locality": "Riverton", "region": "Westshire", "postal_code": "560099", "country": "IN"}
CLAIMS = {**PERSON, "given_name": "Ada", "family_name": "Lovelace", "birthdate": "2009-04-01", "address": ADDRESS, "scope": EVERY_SCOPE}
STORED = {"given_name": "Ada", "family_name": "Lovelace", "birthdate": "2009-04-01", "address_line_1": "12 Crescent Lane",
          "address_line_2": "Flat 4B", "city": "Riverton", "state": "Westshire", "postal_code": "560099", "country": "IN",
          "github_username": "octo-ada-77"}
HACKATIME_ME = {"id": 4242, "slack_id": "U0ADA", "github_username": "octo-ada-77"}
# Everything personal that may never be found in clear: the address, the birthday, the GitHub username, the token.
SECRETS = ("12 Crescent Lane", "Flat 4B", "Riverton", "Westshire", "560099", "2009-04-01", "octo-ada-77", "hackatime-secret-token")


def sign_in(client, claims=CLAIMS):
    """A full Hack Club sign-in through the real views, with Hack Club's answer made up."""
    with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
        client.get("/join/")
    with mock.patch("rsvp.hackclub.finish_signin", return_value=claims), mock.patch("rsvp.slack.post_staff"):
        client.get("/auth/callback/?code=x&state=y")
    return RSVP.objects.get(hca_id=claims["sub"])


def raw_table():
    """Every RSVP row as the database holds it, every column as text, read with plain SQL."""
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT * FROM {connection.ops.quote_name(RSVP._meta.db_table)}")
        return " ".join(str(value) for row in cursor.fetchall() for value in row)


class Signed(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client(HTTP_USER_AGENT=CHROME)

    def connect_hackatime(self, rsvp):
        hackatime_link.link(rsvp, HACKATIME_ME, "hackatime-secret-token")
        return RSVP.objects.get(pk=rsvp.pk)


@override_settings(PII_KEYS=[KEY], HCA_PII_SCOPES=True)
class Storage(Signed):
    def test_the_database_never_holds_it_in_clear(self):
        me = self.connect_hackatime(sign_in(self.client))
        table = raw_table()
        for secret in SECRETS:
            self.assertNotIn(secret, table)
        self.assertNotIn("Lovelace", me.pii)  # the plain name column already holds the full name; the field adds nothing in clear
        self.assertTrue(me.pii.startswith("gAAAA"))  # a Fernet token

    def test_what_goes_in_comes_back_out(self):
        me = self.connect_hackatime(sign_in(self.client))
        self.assertEqual(pii.read(me), STORED)
        self.assertEqual(hackatime_link.token_of(me), "hackatime-secret-token")
        self.assertEqual(me.hackatime_id, "4242")

    def test_every_sign_in_refreshes_it_and_keeps_what_hack_club_didn_t_settle(self):
        me = self.connect_hackatime(sign_in(self.client))
        moved = sign_in(self.client, CLAIMS | {"address": ADDRESS | {"street_address": "9 Elm Row", "locality": "Lakeside"}})
        self.assertEqual(pii.read(moved), STORED | {"address_line_1": "9 Elm Row", "address_line_2": "", "city": "Lakeside"})
        removed = sign_in(self.client, {key: value for key, value in CLAIMS.items() if key != "address"})  # granted, but none on file
        self.assertEqual([pii.read(removed)[field] for field in pii.ADDRESS], [""] * 6)
        old_scopes = sign_in(self.client, PERSON | {"scope": hackclub.SCOPES, "given_name": "Ada", "family_name": "Byron"})
        self.assertEqual(pii.read(old_scopes)["family_name"], "Byron")
        self.assertEqual(pii.read(old_scopes)["birthdate"], "2009-04-01")  # birthdate wasn't asked for: what we had stays
        self.assertEqual(pii.read(old_scopes)["github_username"], "octo-ada-77")  # from Hackatime, untouched by sign-in
        self.assertEqual(RSVP.objects.filter(hca_id=PERSON["sub"]).count(), 1)
        self.assertEqual(me.pk, old_scopes.pk)

    def test_no_event_and_no_log_line_carries_it(self):
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger("test").debug("start")  # assertLogs needs one line
            self.connect_hackatime(sign_in(self.client))
        events = " ".join(f"{e.name} {e.path} {e.data}" for e in Event.objects.all())
        self.assertIn("auth_done", events)
        for secret in SECRETS:
            self.assertNotIn(secret, "\n".join(logs.output))
            self.assertNotIn(secret, events)

    def test_the_session_holds_none_of_it(self):
        sign_in(self.client)
        session = str(dict(self.client.session))
        for secret in (*SECRETS, "Lovelace"):
            self.assertNotIn(secret, session)


@override_settings(PII_KEYS=[], HCA_PII_SCOPES=False)
class WithoutAKey(Signed):
    def test_nothing_is_stored_and_everything_else_works(self):
        me = self.connect_hackatime(sign_in(self.client))
        self.assertEqual((me.pii, me.hackatime_token), ("", ""))
        self.assertEqual(me.hackatime_id, "4242")
        self.assertIsNotNone(me.hackatime_connected_at)  # connected: shipping still works
        self.assertEqual(pii.read(me), dict.fromkeys(pii.FIELDS, ""))
        self.assertIsNone(hackatime_link.token_of(me))
        for secret in SECRETS:
            self.assertNotIn(secret, raw_table())


@override_settings(HCA_PII_SCOPES=False)
class Keys(Signed):
    def test_a_new_key_goes_first_and_the_old_one_still_reads(self):
        with self.settings(PII_KEYS=[KEY]):
            me = self.connect_hackatime(sign_in(self.client))
        with self.settings(PII_KEYS=[NEW_KEY, KEY]):
            self.assertEqual(pii.read(me), STORED)
            self.assertEqual(hackatime_link.token_of(me), "hackatime-secret-token")

    def test_new_writes_use_the_newest_key(self):
        with self.settings(PII_KEYS=[NEW_KEY, KEY]):
            me = sign_in(self.client)
        with self.settings(PII_KEYS=[NEW_KEY]):
            self.assertEqual(pii.read(me)["birthdate"], "2009-04-01")

    def test_a_token_sealed_with_the_old_secret_key_reads_as_nothing(self):
        """Tokens from before PII_KEY (a key made from SECRET_KEY) can't be read: that person connects again."""
        old =Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"hackatime-token|{settings.SECRET_KEY}".encode()).digest()))
        me = RSVP.objects.create(email="a@example.com", hackatime_token=old.encrypt(b"old-token").decode())
        with self.settings(PII_KEYS=[KEY]):
            self.assertIsNone(hackatime_link.token_of(me))


class SettingsGuard(SimpleTestCase):
    """The server refuses to start with a key that isn't one, or with the scopes on and nowhere safe to keep them."""

    def load(self, **env):
        with mock.patch.dict(os.environ, {"DJANGO_SECRET_KEY": "test-only"} | env):
            return runpy.run_path(str(Path(settings.BASE_DIR) / "config" / "settings.py"))

    def test_bad_or_missing_keys_stop_the_server(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "isn't a Fernet key"):
            self.load(PII_KEY="not-a-key", HCA_PII_SCOPES="0")
        with self.assertRaisesMessage(ImproperlyConfigured, "needs PII_KEY"):
            self.load(PII_KEY="", HCA_PII_SCOPES="1")
        self.assertEqual(self.load(PII_KEY=f" {NEW_KEY} , {KEY} ", HCA_PII_SCOPES="1")["PII_KEYS"], [NEW_KEY, KEY])


class Claims(SimpleTestCase):
    def test_line_two_comes_after_the_newline(self):
        self.assertEqual(pii.from_claims(CLAIMS), {field: STORED[field] for field in (*pii.NAME, "birthdate", *pii.ADDRESS)})

    def test_one_line_street_and_untidy_spaces(self):
        found = pii.from_claims(CLAIMS | {"address": {"street_address": "  12   Crescent Lane ", "locality": "Riverton\n"}})
        self.assertEqual([found[f] for f in pii.ADDRESS], ["12 Crescent Lane", "", "Riverton", "", "", ""])

    def test_a_granted_scope_without_its_claim_empties_its_fields(self):
        found = pii.from_claims({**PERSON, "scope": EVERY_SCOPE, "birthdate": None})
        self.assertEqual({f: found[f] for f in ("birthdate", *pii.ADDRESS, *pii.NAME)}, dict.fromkeys(("birthdate", *pii.ADDRESS, *pii.NAME), ""))

    def test_a_scope_not_granted_settles_nothing(self):
        self.assertEqual(pii.from_claims({**PERSON, "scope": hackclub.SCOPES, "given_name": "Ada", "family_name": "L"}),
                         {"given_name": "Ada", "family_name": "L"})
        self.assertEqual(pii.from_claims(PERSON), {})  # a token response without a scope: only claims that came count

    def test_a_claim_that_came_counts_even_without_a_scope_list(self):
        self.assertEqual(pii.from_claims({**PERSON, "birthdate": "2009-04-01"}), {"birthdate": "2009-04-01"})


@override_settings(HCA_PII_SCOPES=False)
class Scopes(TestCase):
    def redirect_scope(self, url):
        with mock.patch("rsvp.hackclub.oauth.hackclub.authorize_redirect", return_value=TO_HACK_CLUB) as authorize:
            self.client.get(url)
        return authorize.call_args.kwargs["scope"]

    def test_birthdate_and_address_only_on_the_way_to_shipping_with_the_switch_never_for_admins(self):
        self.assertEqual(self.redirect_scope("/join/?details=1"), hackclub.SCOPES)
        with self.settings(HCA_PII_SCOPES=True, PII_KEYS=[KEY]):
            self.assertEqual(self.redirect_scope("/join/"), hackclub.SCOPES)  # a plain Join never asks for an address
            self.assertEqual(self.redirect_scope("/join/?details=1"), EVERY_SCOPE)  # only the Ship tab's way in
            self.assertEqual(self.redirect_scope("/auth/admin/"), hackclub.SCOPES)
        self.assertNotIn("phone", EVERY_SCOPE)  # HQ's table has no phone: never asked for

    def test_finish_signin_adds_the_granted_scopes(self):
        token = {"userinfo": {"sub": "ident!a"}, "scope": EVERY_SCOPE}
        with mock.patch("rsvp.hackclub.oauth.hackclub.authorize_access_token", return_value=token):
            self.assertEqual(hackclub.finish_signin(mock.Mock(GET={})), {"sub": "ident!a", "scope": EVERY_SCOPE})


@override_settings(PII_KEYS=[KEY], HCA_PII_SCOPES=True, DASHBOARD_ADMINS={"U0ADMIN"})
class Admin(Signed):
    def setUp(self):
        super().setUp()
        self.me = self.connect_hackatime(sign_in(self.client))
        self.staff = Client()
        self.staff.force_login(User.objects.create(username="ident!boss", is_staff=True, is_superuser=True))
        session = self.staff.session
        session["admin_ids"] = ["U0ADMIN"]
        session.save()

    def test_no_admin_page_shows_it_in_clear_or_encrypted(self):
        for url in ("/admin/db/rsvp/rsvp/", f"/admin/db/rsvp/rsvp/{self.me.pk}/change/", f"/admin/visitors/{self.me.visitor_id}/"):
            with self.subTest(url):
                html = self.staff.get(url).content.decode()
                self.assertIn("Ada", html)  # the page did render the person
                for secret in (*SECRETS, self.me.pii[:40], self.me.hackatime_token[:40]):
                    self.assertNotIn(secret, html)


@override_settings(DASHBOARD_ADMINS={"U0ADMIN"})
class SharedBrowser(Signed):
    """The security review's high finding (2026-11-24): an admin signs in, then a participant signs in on the same browser."""

    def test_a_participant_never_inherits_an_admin_login(self):
        admin = {"sub": "ident!boss", "name": "Seba Admin", "email": "boss@example.com", "slack_id": "U0ADMIN"}
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            self.client.get("/auth/admin/")
        with mock.patch("rsvp.hackclub.finish_signin", return_value=admin):
            self.client.get("/auth/callback/?code=x&state=y")
        self.assertEqual(self.client.get("/admin/reviews/").status_code, 200)
        key = self.client.session.session_key
        sign_in(self.client)  # a different, ordinary account
        self.assertNotEqual(self.client.session.session_key, key)
        self.assertNotIn("admin_ids", self.client.session)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get("/admin/reviews/").status_code, 302)
        self.assertEqual(self.client.post(f"/admin/reviews/export.csv").status_code, 302)


@override_settings(PII_KEYS=[KEY])
class WrongKey(Signed):
    def test_details_unreadable_with_the_current_key_are_never_overwritten(self):
        me = sign_in(self.client)
        sealed = me.pii
        with self.settings(PII_KEYS=[NEW_KEY]):  # a wrong or changed key
            pii.write(me, {"city": "Elsewhere"})
        self.assertEqual(me.pii, sealed)
        self.assertEqual(pii.read(me)["city"], STORED["city"])

