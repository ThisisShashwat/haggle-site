"""The Hours tab, the staff queue and the CSV for HQ, as people meet them: pages, forms, who may see what.
Hackatime, GitHub and Lapse are mocked (test_hours.Hours). All data is synthetic."""

import csv
import io
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, override_settings

from config import haggle
from rsvp import identity

from . import hours, ysws
from .models import HoursClaim, Ship
from .test_checks import LAPSE, make_ship, person
from .test_hours import Hours, form_data

URL = "/competitions/hour-detective/hours/"
HEADER = ["Code URL", "Playable URL", "Description", "GitHub Username", "First Name", "Last Name", "Email", "Slack ID",
          "Optional - Override Hours Spent", "Optional - Override Hours Spent Justification",
          "Justification - Hackatime Project Name(s) + Date Range(s)", "Justification - Submitter Hackatime ID", "Justification - Lapse Links"]


def sign_in(client, rsvp):
    session = client.session
    session[identity.KEY] = rsvp.pk
    session["me"] = {"name": rsvp.name.split(" ")[0], "number": 1}
    session.save()
    return client


def staff_client(user, ids=("U0ADMIN",)):
    client = Client()
    client.force_login(user)
    session = client.session
    session["admin_ids"] = list(ids)
    session.save()
    return client


class Pages(Hours):
    def setUp(self):
        super().setUp()
        self.me = sign_in(Client(), self.ada)

    def post(self, client=None, **changes):
        return (client or self.me).post(URL, form_data(**changes), follow=True)

    def page(self, client=None):
        return (client or self.me).get(URL).content.decode()


class Participant(Pages):
    def test_the_tab_sits_next_to_ship(self):
        html = Client().get("/competitions/hour-detective/").content.decode()
        self.assertIn(f'href="{URL}"', html)
        self.assertLess(html.index("/competitions/hour-detective/submit/"), html.index(URL))

    def test_strangers_are_asked_to_join_and_change_nothing(self):
        stranger = Client()
        html = self.page(stranger)
        self.assertIn("Join haggle to claim hours.", html)
        self.assertIn("<fieldset disabled", html)
        self.assertEqual(self.post(stranger).status_code, 200)
        self.assertFalse(HoursClaim.objects.exists())

    def test_no_scored_ship_no_claim(self):
        bo = person(2)
        make_ship(bo, status=Ship.FAILED)
        client = sign_in(Client(), bo)
        html = self.page(client)
        self.assertIn("Hours open once you have a scored ship this week.", html)
        self.assertIn("<fieldset disabled", html)
        self.post(client)
        self.assertFalse(HoursClaim.objects.exists())

    def test_nothing_before_the_week_starts(self):
        with mock.patch.object(haggle, "LAUNCHED", False):
            self.assertIn("This week hasn&#x27;t started.", self.page())
            self.post()
        self.assertFalse(HoursClaim.objects.exists())

    def test_the_form_starts_from_the_latest_ship(self):
        Ship.objects.filter(pk=self.ship.pk).update(hackatime_project="hour-detective", lapse=LAPSE)
        html = self.page()
        self.assertIn('name="projects" value="hour-detective"', html)
        self.assertIn(f">{LAPSE}</textarea>", html)
        self.assertIn("Send for review", html)

    def test_sending_puts_it_in_review_and_shows_the_checks(self):
        response = self.post()
        self.assertRedirects(response, URL)
        html = response.content.decode()
        self.assertIn("Sent. A person reviews it soon", html)
        self.assertIn("In review.", html)
        self.assertIn("What we checked", html)
        self.assertIn("Hackatime counted 7.5 hours in these projects this week.", html)
        self.assertIn("Send again", html)
        self.assertIn('name="projects" value="hd, notes"', html)
        self.assertEqual(HoursClaim.objects.get().status, "pending")

    def test_a_bad_form_shows_why_and_saves_nothing(self):
        response = self.post(hours_="0")
        self.assertContains(response, "Between 1 and")
        self.assertContains(response, "input-error")
        self.assertFalse(HoursClaim.objects.exists())

    def test_each_state_of_a_reviewed_claim(self):
        claim = hours.send(self.ada, self.week, self.cleaned())
        self.decide(claim, "changes", note="Please add your Lapse")
        html = self.page()
        self.assertIn("Changes requested:</b> Please add your Lapse", html)
        self.assertIn("<textarea", html)  # still editable
        claim = hours.send(self.ada, self.week, self.cleaned())
        self.decide(claim, "approve", "6.5", "Nice work")
        html = self.page()
        self.assertIn("Approved: 6.5 hours, 4.5 coins.", html)
        self.assertIn("Nice work", html)
        self.assertNotIn("<textarea", html)
        self.assertNotIn("Send again", html)
        self.assertContains(self.post(hours_="40"), "already reviewed")
        self.assertEqual(HoursClaim.objects.get().hours, Decimal("7.5"))
        HoursClaim.objects.update(status="rejected", reviewer_note="Not your own work")
        self.assertIn("Not approved:</b> Not your own work", self.page())

    def test_coins_never_go_below_zero(self):
        claim = hours.send(self.ada, self.week, self.cleaned())
        self.decide(claim, "approve", "1.5")
        self.assertIn("Approved: 1.5 hours, 0 coins.", self.page())

    def test_a_person_only_ever_sees_and_changes_their_own_claim(self):
        bo = person(2, name="Bo Secret")
        make_ship(bo, repo_url="https://github.com/bo/m", status=Ship.SCORED, public_score=0.8)
        theirs = HoursClaim.objects.create(rsvp=bo, competition="hour-detective", hours=9, hackatime_projects=["bo-secret-project"],
                                           status="changes", reviewer_note="BO'S PRIVATE NOTE", lapse_links=["https://lapse.hackclub.com/timelapse/bo-lapse"])
        self.me.post(URL, form_data() | {"pk": theirs.pk, "claim": theirs.pk, "rsvp": bo.pk, "rsvp_id": bo.pk})  # forged fields are ignored
        html = self.page()
        for secret in ("bo-secret-project", "BO'S PRIVATE NOTE", "bo-lapse", "Bo Secret", "U0P2"):
            self.assertNotIn(secret, html)
        theirs.refresh_from_db()
        self.assertEqual((theirs.status, theirs.hours, theirs.hackatime_projects), ("changes", 9, ["bo-secret-project"]))
        self.assertEqual(HoursClaim.objects.get(rsvp=self.ada).hours, Decimal("7.5"))

    def test_who_a_check_points_at_never_reaches_the_participant(self):
        bo = person(2, name="Bo Copier")
        make_ship(bo, status=Ship.SCORED, public_score=0.8)  # the same repo as Ada's
        html = self.post().content.decode()
        self.assertIn("Someone else shipped the same repo this week.", html)
        for secret in ("Bo Copier", f"RSVP #{bo.pk}", "/admin/db/"):
            self.assertNotIn(secret, html)

    def test_what_people_type_is_escaped(self):
        self.post(projects="<b>bold</b>")
        HoursClaim.objects.update(status="changes", reviewer_note="<script>alert(1)</script>")
        html = self.page()
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<b>bold</b>", html)

    def test_the_form_needs_the_csrf_token(self):
        strict = sign_in(Client(enforce_csrf_checks=True), self.ada)
        self.assertEqual(strict.post(URL, form_data()).status_code, 403)
        self.assertFalse(HoursClaim.objects.exists())
        self.assertIn("csrfmiddlewaretoken", strict.get(URL).content.decode())

    def test_sends_are_rate_limited(self):
        with mock.patch("django_ratelimit.core.time.time", return_value=1_800_000_000):  # one fixed window, so the count can't reset mid-test
            for _ in range(10):
                self.assertEqual(self.me.post(URL, form_data()).status_code, 302)
            self.assertEqual(self.me.post(URL, form_data()).status_code, 403)
            self.assertEqual(self.me.get(URL).status_code, 200)  # reading the tab is never limited


@override_settings(DASHBOARD_ADMINS={"U0ADMIN"})
class Staff(Pages):
    def setUp(self):
        super().setUp()
        self.staff = staff_client(self.boss)
        self.claim = hours.send(self.ada, self.week, self.cleaned(hours_="8"))  # Hackatime counted 7.5

    def review_url(self, claim=None):
        return f"/admin/reviews/{(claim or self.claim).pk}/"

    def decide(self, claim=None, follow=True, **data):
        claim = claim or self.claim
        return self.staff.post(self.review_url(claim), {"sent": claim.sent_at.isoformat(), **data}, follow=follow)

    def test_only_signed_in_allowlisted_staff_get_any_of_it(self):
        participant = sign_in(Client(), self.ada)
        off_the_list = staff_client(self.boss, ids=("U0GONE",))
        not_staff = staff_client(User.objects.create(username="someone"))
        for who, client in (("stranger", Client()), ("participant", participant), ("off the list", off_the_list), ("not staff", not_staff)):
            for url in ("/admin/reviews/", self.review_url(), "/admin/reviews/export.csv"):
                with self.subTest(who=who, url=url):
                    response = client.get(url)
                    self.assertEqual(response.status_code, 302)
                    self.assertIn("/auth/admin/", response["Location"])
            client.post(self.review_url(), {"sent": self.claim.sent_at.isoformat(), "decision": "approve", "hours": "7"})
        self.assertEqual(HoursClaim.objects.get().status, "pending")
        self.assertEqual(self.staff.get("/admin/reviews/").status_code, 200)

    def test_the_queue_lists_waiting_claims_with_their_flags(self):
        html = self.staff.get("/admin/reviews/").content.decode()
        self.assertIn("Person 1", html)
        self.assertIn("U0P1", html)
        self.assertIn("Hackatime hours", html)  # 8 claimed against 7.5 tracked
        self.assertIn(self.review_url(), html)
        self.assertIn("/admin/reviews/export.csv", html)
        self.decide(decision="approve", hours="7.5")
        html = self.staff.get("/admin/reviews/").content.decode()
        self.assertIn("Nothing is waiting.", html)
        self.assertIn("Seba", html)

    def test_a_claim_opens_with_its_checks_ship_and_links(self):
        bo = person(2)
        make_ship(bo, status=Ship.SCORED, public_score=0.8)  # same repo: the check names Bo for staff
        self.claim = hours.send(self.ada, self.week, self.cleaned(hours_="8"))
        html = self.staff.get(self.review_url()).content.decode()
        for text in ("Hackatime hours", "8 hours claimed, Hackatime counted 7.5", "Someone else shipped the same repo", f"RSVP #{bo.pk}",
                     f"/admin/db/rsvp/rsvp/{bo.pk}/change/", f'href="/ships/{self.ship.pk}/"', "a/b", LAPSE, "hd, notes"):
            self.assertIn(text, html)
        self.assertIn('name="hours" value="7.50"', html)  # suggests the smaller of the claim and Hackatime
        self.assertIn('name="decision" value="approve"', html)

    def test_approving_with_edited_hours(self):
        response = self.decide(decision="approve", hours="6.25", note="Fine")
        self.assertRedirects(response, "/admin/reviews/")
        self.assertContains(response, "Done: Person 1.")
        claim = HoursClaim.objects.get()
        self.assertEqual((claim.status, claim.approved_hours, claim.reviewed_by, claim.reviewer_note), ("approved", Decimal("6.25"), self.boss, "Fine"))
        self.assertNotIn('name="decision"', self.staff.get(self.review_url()).content.decode())  # decided: no form
        self.assertIn("Approved: 6.25 hours, 4.25 coins.", self.page())

    def test_after_a_decision_the_next_waiting_claim_opens(self):
        bo = person(2)
        make_ship(bo, repo_url="https://github.com/bo/m", status=Ship.SCORED, public_score=0.8)
        nxt = hours.send(bo, self.week, self.cleaned(lapse_=""))
        self.assertRedirects(self.decide(decision="approve", hours="7"), self.review_url(nxt))

    def test_changes_and_reject_need_a_note_the_person_then_reads(self):
        response = self.decide(decision="changes", note="")
        self.assertRedirects(response, self.review_url())
        self.assertContains(response, "Write a note")
        self.assertEqual(HoursClaim.objects.get().status, "pending")
        self.decide(decision="changes", note="Show us the commits")
        self.assertIn("Changes requested:</b> Show us the commits", self.page())

    def test_bad_hours_are_refused(self):
        for bad in ("", "abc", "0", "8.01"):
            with self.subTest(bad):
                self.assertContains(self.decide(decision="approve", hours=bad), "alert-error")
        self.assertEqual(HoursClaim.objects.get().status, "pending")

    def test_a_claim_sent_again_after_the_page_loaded_is_not_decided_unseen(self):
        seen = self.claim.sent_at.isoformat()
        self.post(hours_="40")  # Ada changes it meanwhile
        response = self.staff.post(self.review_url(), {"sent": seen, "decision": "approve", "hours": "7"}, follow=True)
        self.assertContains(response, "sent this claim again")
        self.assertEqual(HoursClaim.objects.get().status, "pending")

    def test_the_decision_needs_the_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.boss)
        session = strict.session
        session["admin_ids"] = ["U0ADMIN"]
        session.save()
        self.assertEqual(strict.post(self.review_url(), {"sent": self.claim.sent_at.isoformat(), "decision": "approve", "hours": "7"}).status_code, 403)
        self.assertEqual(HoursClaim.objects.get().status, "pending")

    def test_a_decision_whose_reviewer_is_gone_still_shows(self):
        self.decide(decision="approve", hours="7")
        HoursClaim.objects.update(reviewed_by=None)  # their account was deleted, or it was decided in the Django admin
        self.assertEqual(self.staff.get("/admin/reviews/").status_code, 200)
        self.assertContains(self.staff.get(self.review_url()), "by someone")

    def test_an_unknown_claim_is_a_404(self):
        self.assertEqual(self.staff.get("/admin/reviews/99999/").status_code, 404)

    def test_the_dashboard_links_here(self):
        self.assertIn('href="/admin/reviews/"', self.staff.get("/admin/").content.decode())


@override_settings(DASHBOARD_ADMINS={"U0ADMIN"})
class Export(Hours):
    """Ada's claim: 7.5 hours claimed, 7.5 tracked, 6.5 approved with a note."""

    def setUp(self):
        super().setUp()
        self.claim = hours.send(self.ada, self.week, self.cleaned())
        self.decide(self.claim, "approve", "6.5", "Nice work")

    def table(self):
        return list(csv.reader(io.StringIO("".join(ysws.lines()))))

    def test_one_approved_claim_with_the_column_names(self):
        table = self.table()
        self.assertEqual(table[0], HEADER)
        self.assertEqual(dict(zip(HEADER, table[1])), {
            "Code URL": "https://github.com/a/b",
            "Playable URL": f"https://haggle.hackclub.com/ships/{self.ship.pk}/",
            "Description": "x" * 30,
            "GitHub Username": "a",
            "First Name": "Person", "Last Name": "1",
            "Email": "p1@example.com", "Slack ID": "U0P1",
            "Optional - Override Hours Spent": "6.50",
            "Optional - Override Hours Spent Justification": "Claimed 7.5 hours. Hackatime counted 7.5 in those projects that week. Staff approved 6.5. Nice work",
            "Justification - Hackatime Project Name(s) + Date Range(s)":
                f"hd, notes ({self.week.opens_at.date().isoformat()} to {self.week.closes_at.date().isoformat()})",
            "Justification - Submitter Hackatime ID": "U0P1",
            "Justification - Lapse Links": LAPSE,
        })

    def test_the_playable_url_is_the_best_scored_ship(self):
        better = make_ship(self.ada, repo_url="https://github.com/ada/better", status=Ship.SCORED, public_score=0.5, description="Better model")
        make_ship(self.ada, status=Ship.FAILED)
        row = dict(zip(HEADER, self.table()[1]))
        self.assertEqual((row["Playable URL"], row["Code URL"], row["Description"], row["GitHub Username"]),
                         (f"https://haggle.hackclub.com/ships/{better.pk}/", "https://github.com/ada/better", "Better model", "ada"))

    def test_only_approved_claims(self):
        for status in ("pending", "changes", "rejected"):
            HoursClaim.objects.update(status=status)
            self.assertEqual(self.table(), [HEADER], status)

    def test_what_we_do_not_hold_is_blank(self):
        HoursClaim.objects.update(lapse_links=[], reviewer_note="", tracked_hours=None, competition="gone-week")
        self.ada.__class__.objects.filter(pk=self.ada.pk).update(name="Cher", slack_id="", hca_email="cher@hack.example")
        row = dict(zip(HEADER, self.table()[1]))
        for column in ("Code URL", "Playable URL", "Description", "GitHub Username", "Last Name", "Slack ID", "Justification - Lapse Links"):
            self.assertEqual(row[column], "", column)
        self.assertEqual((row["First Name"], row["Email"]), ("Cher", "cher@hack.example"))
        self.assertEqual(row["Optional - Override Hours Spent Justification"], "Claimed 7.5 hours. Hackatime couldn't be checked. Staff approved 6.5.")
        HoursClaim.objects.update(approved_hours=None)  # approved without hours, only possible in the Django admin
        row = dict(zip(HEADER, self.table()[1]))
        self.assertEqual((row["Optional - Override Hours Spent"], row["Optional - Override Hours Spent Justification"]), ("", ""))

    def test_a_cell_that_would_run_as_a_formula_is_defused(self):
        HoursClaim.objects.update(hackatime_projects=['=HYPERLINK("http://evil.example")'])
        Ship.objects.update(description="+1 cmd|' /C calc'!A0")
        self.ada.__class__.objects.filter(pk=self.ada.pk).update(name="@evil -x")
        row = dict(zip(HEADER, self.table()[1]))
        self.assertTrue(row["Justification - Hackatime Project Name(s) + Date Range(s)"].startswith("'=HYPERLINK"))
        self.assertTrue(row["Description"].startswith("'+1"))
        self.assertEqual((row["First Name"], row["Last Name"]), ("'@evil", "'-x"))

    def test_staff_download_it_streamed(self):
        response = staff_client(self.boss).get("/admin/reviews/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.streaming)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="haggle-approved-claims.csv"')
        self.assertEqual(response["Cache-Control"], "no-store")
        table = list(csv.reader(io.StringIO(b"".join(response.streaming_content).decode())))
        self.assertEqual((table[0], len(table)), (HEADER, 2))

    def test_nobody_else_gets_it(self):
        for client in (Client(), sign_in(Client(), self.ada)):
            response = client.get("/admin/reviews/export.csv")
            self.assertEqual(response.status_code, 302)
            self.assertFalse(response.streaming)
            self.assertNotIn(b"p1@example.com", response.content)
