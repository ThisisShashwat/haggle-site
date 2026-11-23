"""Personal data on the competition side (docs/20-pii.md): the staff export never carries it (Shashwat 2026-11-24: never
exportable by hand), who may take the export, and the ship gate for address and birthday. Every value is made up."""

import csv
import io
from contextlib import nullcontext
from datetime import timedelta
from unittest import mock

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, override_settings
from django.utils import timezone

from config import haggle
from rsvp import hackclub, identity, pii
from rsvp.models import RSVP
from rsvp.tests import TO_HACK_CLUB

from . import ships, ysws
from .models import Ship, WeekReview
from .test_reviews import SLUG, Week, person, ship

KEY = Fernet.generate_key().decode()
DETAILS = {"given_name": "Augusta Ada", "family_name": "King", "birthdate": "2009-04-01", "address_line_1": "12 Crescent Lane",
           "address_line_2": "Flat 4B", "city": "Riverton", "state": "Westshire", "postal_code": "560099", "country": "IN",
           "github_username": "octo-ada-77"}
SECRETS = ("Augusta", "12 Crescent Lane", "Flat 4B", "Riverton", "Westshire", "560099", "2009-04-01", "octo-ada-77")
EXPORT = f"/admin/reviews/export.csv?week={SLUG}"
SHIP_TAB = f"/competitions/{SLUG}/submit/"
TO_SIGN_IN = f"/join/?details=1&next=%2Fcompetitions%2F{SLUG}%2Fsubmit%2F"
EVERY_SCOPE = f"{hackclub.SCOPES} {hackclub.PII_SCOPES}"


def remember(rsvp, details=DETAILS, at=None):
    """Store made-up PII for `rsvp` as a sign-in would, optionally as if written at `at`."""
    with mock.patch("time.time", return_value=at.timestamp()) if at else nullcontext():
        pii.write(rsvp, details)
    RSVP.objects.filter(pk=rsvp.pk).update(pii=rsvp.pii)


def day(moment):
    return f"{moment.month}/{moment.day}/{moment.year}"


@override_settings(PII_KEYS=[KEY], DASHBOARD_ADMINS={"U0ADMIN"})
class Export(Week):
    def setUp(self):
        super().setUp()
        cache.clear()
        RSVP.objects.filter(pk=self.ada.pk).update(hackatime_id="4242")
        self.ada.refresh_from_db()
        remember(self.ada)
        self.one = ship(self.ada, 0, repo_id=7, repo_url="https://github.com/ada/model", hackatime_project="hd-main, notebooks", hackatime_seconds=2 * 3600)
        self.two = ship(self.ada, 300, repo_id=7, repo_url="https://github.com/ada/model", hackatime_project="HD-Main", hackatime_seconds=3600)
        self.boss = User.objects.create(username="ident!boss", first_name="Seba", is_staff=True)
        WeekReview.objects.create(competition=SLUG, rsvp=self.ada, status=WeekReview.APPROVED, project_hours={"7": "4"}, reviewed_by=self.boss)
        self.staff = self.signed_in(self.boss)

    def signed_in(self, user, ids=("U0ADMIN",), **kwargs):
        client = Client(**kwargs)
        client.force_login(user)
        session = client.session
        session["admin_ids"] = list(ids)
        session.save()
        return client

    def table(self, response):
        return [dict(zip(ysws.COLUMNS, row)) for row in list(csv.reader(io.StringIO(response.content.decode())))[1:]]

    def test_the_export_never_carries_their_personal_details(self):
        response = self.staff.post(EXPORT)
        text = response.content.decode()
        for secret in SECRETS:
            self.assertNotIn(secret, text)
        for column in ("Address (Line 1)", "City", "ZIP / Postal Code", "Birthday"):
            self.assertNotIn(column, ysws.COLUMNS)
        (row,) = self.table(response)
        self.assertEqual((row["First Name"], row["Last Name"], row["Email"], row["GitHub Username"]), ("Ada", "Lovelace", "p1@example.com", "ada"))
        self.assertEqual(row["Justification - Submitter Hackatime ID"], "4242")  # the numeric id, not the Slack id
        opened = day(self.week.opens_at)
        self.assertEqual(row["Justification - Hackatime Project Name(s) + Date Range(s)"],
                         f"hd-main {opened}-{day(self.two.created)}, notebooks {opened}-{day(self.one.created)}")

    def test_staff_post_and_it_is_never_cached(self):
        response = self.staff.post(EXPORT)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["Content-Disposition"], f'attachment; filename="haggle-{SLUG}-approved.csv"')

    def test_get_strangers_and_other_sites_get_nothing(self):
        self.assertEqual(self.staff.get(EXPORT).status_code, 405)  # a link, an <img> or a prefetch can't start it
        strict = self.signed_in(self.boss, enforce_csrf_checks=True)
        self.assertEqual(strict.post(EXPORT).status_code, 403)  # another site's form has no CSRF token
        strangers = {"anonymous": Client(), "participant": self.signed_in(User.objects.create(username="p")),
                     "staff off the list": self.signed_in(User.objects.create(username="gone", is_staff=True), ids=["U0OLD"])}
        for who, client in strangers.items():
            with self.subTest(who):
                response = client.post(EXPORT)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith("/auth/admin/"))

    def test_downloads_are_rate_limited_per_staff_account(self):
        codes = [self.staff.post(EXPORT).status_code for _ in range(21)]
        self.assertEqual(codes, [200] * 20 + [403])


@override_settings(PII_KEYS=[KEY], HCA_PII_SCOPES=False)
class Gate(Week):
    def setUp(self):
        super().setUp()
        RSVP.objects.filter(pk=self.ada.pk).update(hackatime_connected_at=timezone.now(), display_name="ada")
        self.ada.refresh_from_db()

        session = self.client.session
        session[identity.KEY], session["me"] = self.ada.pk, {"name": "Ada", "number": 1}
        session.save()

    def asked(self):
        return RSVP.objects.get(pk=self.ada.pk).pii_asked_at

    def hack_club_sign_in(self, claims):
        """Follow the redirect into Hack Club sign-in and back, with Hack Club's answer made up."""
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=TO_HACK_CLUB):
            self.client.get(TO_SIGN_IN)
        with mock.patch("rsvp.hackclub.finish_signin", return_value=claims), mock.patch("rsvp.slack.post_staff"):
            return self.client.get("/auth/callback/?code=x&state=y")

    def test_off_nothing_changes(self):
        self.assertIsNone(ships.why_not(self.ada, self.week))
        page = self.client.get(SHIP_TAB)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Sign in again")
        self.assertIsNone(self.asked())

    def test_missing_details_send_them_straight_to_sign_in_once(self):
        with self.settings(HCA_PII_SCOPES=True):
            self.assertRedirects(self.client.get(SHIP_TAB), TO_SIGN_IN, fetch_redirect_response=False)  # no note, no message
            self.assertIsNotNone(self.asked())
            page = self.client.get(SHIP_TAB)  # back without them: the note, never a second trip
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Add your address and birthday to your Hack Club account at auth.hackclub.com, then sign in again.")
        self.assertContains(page, f'href="/join/?details=1&next={SHIP_TAB}"')
        self.assertContains(page, "Sign in again")

    def test_pressing_ship_sends_them_too(self):
        with self.settings(HCA_PII_SCOPES=True):
            self.assertRedirects(self.client.post(SHIP_TAB, {}), TO_SIGN_IN, fetch_redirect_response=False)
            self.assertFalse(Ship.objects.filter(rsvp=self.ada).exists())

    def test_the_round_trip_stores_them_or_ends_on_the_note(self):
        signed = {"sub": self.ada.hca_id, "name": "Ada Lovelace", "email": self.ada.email, "slack_id": self.ada.slack_id,
                  "given_name": "Ada", "family_name": "Lovelace", "scope": EVERY_SCOPE}
        with self.settings(HCA_PII_SCOPES=True):
            self.client.get(SHIP_TAB)
            back = self.hack_club_sign_in(signed)  # their Hack Club account has no address or birthday
            self.assertRedirects(back, SHIP_TAB, fetch_redirect_response=False)
            self.assertContains(self.client.get(SHIP_TAB), "Sign in again")  # a second miss: the note, no loop
            self.hack_club_sign_in(signed | {"birthdate": "2009-04-01", "address": {
                "street_address": "12 Crescent Lane\nFlat 4B", "locality": "Riverton", "postal_code": "560099", "country": "IN"}})
            page = self.client.get(SHIP_TAB)
            self.assertIsNone(ships.why_not(RSVP.objects.get(pk=self.ada.pk), self.week))
        self.assertNotContains(page, "Sign in again")
        for secret in SECRETS[1:]:
            self.assertNotContains(page, secret)

    def test_every_field_unified_needs_counts(self):
        with self.settings(HCA_PII_SCOPES=True):
            for field in pii.REQUIRED:
                with self.subTest(field):
                    remember(self.ada, DETAILS | {field: ""})
                    self.assertEqual(ships.why_not(self.ada, self.week), ships.DETAILS_MISSING)
            remember(self.ada, DETAILS | {"address_line_2": "", "state": ""})  # optional in Unified
            self.assertIsNone(ships.why_not(self.ada, self.week))
