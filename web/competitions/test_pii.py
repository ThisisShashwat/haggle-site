"""Personal data on the competition side (docs/20-pii.md): the YSWS export for HQ with Unified's columns, who may take it
and what each download leaves behind, the ship gate for address and birthday, and retention. Every value is made up."""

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
from .models import ExportLog, Ship, WeekReview
from .test_reviews import SLUG, Week, person, ship

KEY = Fernet.generate_key().decode()
DETAILS = {"given_name": "Augusta Ada", "family_name": "King", "birthdate": "2009-04-01", "address_line_1": "12 Crescent Lane",
           "address_line_2": "Flat 4B", "city": "Riverton", "state": "Westshire", "postal_code": "560099", "country": "IN",
           "github_username": "octo-ada-77"}
SECRETS = ("Augusta", "12 Crescent Lane", "Flat 4B", "Riverton", "Westshire", "560099", "2009-04-01", "octo-ada-77")
EXPORT = f"/admin/reviews/export.csv?week={SLUG}"
SHIP_TAB = f"/competitions/{SLUG}/submit/"
TO_SIGN_IN = f"/join/?next=%2Fcompetitions%2F{SLUG}%2Fsubmit%2F"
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
        self.one = ship(self.ada, 0, repo_id=7, repo_url="https://github.com/ada/model", hackatime_project="hd-main, notebooks")
        self.two = ship(self.ada, 300, repo_id=7, repo_url="https://github.com/ada/model", hackatime_project="HD-Main")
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

    def test_the_row_carries_unifieds_columns_with_the_person_s_details(self):
        with mock.patch("rsvp.slack.post_staff"):
            (row,) = self.table(self.staff.post(EXPORT))
        self.assertEqual({column: row[column] for column in ysws.COLUMNS[2:15]}, {
            "First Name": "Augusta Ada", "Last Name": "King",  # Hack Club's given and family name, not "Ada" "Lovelace"
            "Email": "p1@example.com", "Screenshot": f"{haggle.SITE_URL}/ships/{self.two.pk}/screenshot/",
            "Description": "x" * 30, "GitHub Username": "octo-ada-77",  # Hackatime's, not the repo owner
            "Address (Line 1)": "12 Crescent Lane", "Address (Line 2)": "Flat 4B", "City": "Riverton", "State / Province": "Westshire",
            "Country": "IN", "ZIP / Postal Code": "560099", "Birthday": "2009-04-01"})
        self.assertEqual(row["Justification - Submitter Hackatime ID"], "4242")  # the numeric id, not the Slack id
        # each Hackatime project from the week's opening to its last ship, in UTC, spelled as first seen
        opened = day(self.week.opens_at)
        self.assertEqual(row["Justification - Hackatime Project Name(s) + Date Range(s)"],
                         f"hd-main {opened}-{day(self.two.created)}, notebooks {opened}-{day(self.one.created)}")

    def test_staff_post_and_every_download_is_logged_announced_and_never_cached(self):
        with mock.patch("rsvp.slack.post_staff") as told:
            response = self.staff.post(EXPORT)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["Content-Disposition"], f'attachment; filename="haggle-{SLUG}-approved.csv"')
        log = ExportLog.objects.get()
        self.assertEqual((log.competition, log.by, log.rows), (SLUG, "Seba (ident!boss)", 1))
        (text,), _ = told.call_args
        self.assertIn("Seba", text)
        self.assertIn("1 rows", text)
        for secret in SECRETS:
            self.assertNotIn(secret, text)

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
        self.assertFalse(ExportLog.objects.exists())

    def test_downloads_are_rate_limited_per_staff_account(self):
        with mock.patch("rsvp.slack.post_staff"):
            codes = [self.staff.post(EXPORT).status_code for _ in range(21)]
        self.assertEqual(codes, [200] * 20 + [403])
        self.assertEqual(ExportLog.objects.count(), 20)

    def test_someone_who_signed_in_before_given_name_gets_the_old_split(self):
        RSVP.objects.filter(pk=self.ada.pk).update(pii="")
        with mock.patch("rsvp.slack.post_staff"):
            (row,) = self.table(self.staff.post(EXPORT))
        self.assertEqual((row["First Name"], row["Last Name"], row["GitHub Username"], row["Birthday"]), ("Ada", "Lovelace", "ada", ""))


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
        self.assertContains(page, f'href="/join/?next={SHIP_TAB}"')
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

    def test_deleting_their_details_lets_the_ship_tab_send_them_once_more(self):
        remember(self.ada)
        RSVP.objects.filter(pk=self.ada.pk).update(pii_asked_at=timezone.now())
        pii.forget(RSVP.objects.filter(pk=self.ada.pk))
        self.assertIsNone(self.asked())


@override_settings(PII_KEYS=[KEY])
class Retention(Week):
    """`forget_pii --days 30` keeps what HQ may still need and deletes the rest."""

    def setUp(self):
        super().setUp()
        self.long_ago = timezone.now() - timedelta(days=40)

    def forget(self, *args):
        out = io.StringIO()
        call_command("forget_pii", *args, stdout=out)
        return out.getvalue()

    def kept(self, rsvp):
        return RSVP.objects.get(pk=rsvp.pk).pii != ""

    def test_who_is_kept_and_who_is_deleted(self):
        idle = person(3, hackatime_token="sealed")  # signed in long ago, never shipped
        recent = person(4)  # signed in today
        shipper = person(5)  # signed in long ago, shipped last week
        owed = person(6)  # approved, HQ doesn't have it yet
        sent = person(7)  # approved and exported long ago
        fresh = person(8)  # approved and exported last week
        for rsvp in (idle, shipper, owed, sent, fresh):
            remember(rsvp, at=self.long_ago)
        remember(recent)
        ship(shipper, -7 * 24 * 60)
        ExportLog.objects.create(competition="older-week", by="Seba", rows=1, at=timezone.now() - timedelta(days=35))
        for rsvp, competition in ((owed, "fresh-week"), (sent, "older-week"), (fresh, SLUG)):
            WeekReview.objects.create(competition=competition, rsvp=rsvp, status=WeekReview.APPROVED, reviewed_at=timezone.now() - timedelta(days=45))
        ExportLog.objects.create(competition=SLUG, by="Seba", rows=1, at=timezone.now() - timedelta(days=7))
        self.assertIn("Deleted the personal data of 2 people.", self.forget("--days", "30"))
        self.assertEqual([self.kept(r) for r in (idle, recent, shipper, owed, sent, fresh)], [False, True, True, True, False, True])
        self.assertEqual(RSVP.objects.get(pk=idle.pk).hackatime_token, "")

    def test_an_export_from_before_the_decision_doesn_t_count(self):
        rsvp = person(3)
        remember(rsvp, at=self.long_ago)
        ExportLog.objects.create(competition=SLUG, by="Seba", rows=1, at=timezone.now() - timedelta(days=50))
        WeekReview.objects.create(competition=SLUG, rsvp=rsvp, status=WeekReview.APPROVED, reviewed_at=timezone.now() - timedelta(days=45))
        self.forget("--days", "30")
        self.assertTrue(self.kept(rsvp))

    def test_everyone_at_the_season_s_end(self):
        for n in (3, 4):
            remember(person(n))
        self.assertIn("Deleted the personal data of 2 people.", self.forget("--everyone"))
        self.assertFalse(RSVP.objects.exclude(pii="").exists())
