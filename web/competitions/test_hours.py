"""Hours claims: the form, sending, the staff decisions. Hackatime, GitHub and Lapse are mocked and a missed mock
fails the test. All data is synthetic. Adapted from the season branch's tests."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.utils import timezone

from config import haggle

from . import catalog, checks, hackatime, hours, lapse
from .forms import HoursForm
from .hours import Refused
from .models import HoursClaim, Ship
from .test_checks import GOOD_REPO, LAPSE, NOTHING, Week, make_ship, person
from .test_ships import week_over


def form_data(projects="hd, notes", hours_="7.5", lapse_=LAPSE):
    return {"projects": projects, "hours": hours_, "lapse": lapse_}


class Hours(Week):
    """Week 1 running, Ada with a scored ship, and every outside site answering well: 7.5 hours in Hackatime."""

    def setUp(self):
        super().setUp()
        self.stats = self.enterContext(mock.patch("competitions.hackatime.stats", return_value=hackatime.Stats("ok", 7.5 * 3600, "green")))
        self.repo = self.enterContext(mock.patch("competitions.github.repo_facts", return_value=GOOD_REPO))
        self.enterContext(mock.patch("competitions.lapse.timelapse", return_value=lapse.Timelapse("ok", "U0P1", 1800)))
        self.boss = User.objects.create(username="boss", first_name="Seba", is_staff=True)

    def cleaned(self, **changes):
        form = HoursForm(form_data(**changes), competition=self.week)
        self.assertTrue(form.is_valid(), form.errors)
        return form.cleaned_data

    def send(self, rsvp=None, **changes):
        return hours.send(rsvp or self.ada, self.week, self.cleaned(**changes))

    def decide(self, claim, decision="approve", hours_="7", note="", sent=None):
        return hours.decide(claim, self.boss, decision, hours_, note, claim.sent_at.isoformat() if sent is None else sent)

    def reload(self, claim):
        claim.refresh_from_db()
        return claim


class Form(Hours):
    def test_projects_are_split_trimmed_and_kept_once(self):
        self.assertEqual(self.cleaned(projects=" hd ,notes\nhd,, ")["projects"], ["hd", "notes"])

    def test_bad_projects_are_refused(self):
        for projects in ("", " , ", ",".join(f"p{n}" for n in range(11)), "x" * 101):
            with self.subTest(projects=projects[:20]):
                self.assertIn("projects", HoursForm(form_data(projects=projects), competition=self.week).errors)

    def test_hours_must_fit_the_week(self):
        week_hours = int((self.week.closes_at - self.week.opens_at).total_seconds() // 3600)
        for good in (str(haggle.MIN_CLAIM_HOURS), "7.25", str(week_hours)):
            self.assertTrue(HoursForm(form_data(hours_=good), competition=self.week).is_valid(), good)
        for bad in ("", "0", "0.5", "-3", str(week_hours + 1), "7.255", "nan", "inf", "seven", "1e3"):
            with self.subTest(bad):
                self.assertIn("hours", HoursForm(form_data(hours_=bad), competition=self.week).errors)

    def test_lapse_links_are_optional_https_and_few(self):
        self.assertEqual(self.cleaned(lapse_="")["lapse"], [])
        self.assertEqual(self.cleaned(lapse_=f"{LAPSE}\n  {LAPSE} https://youtu.be/x")["lapse"], [LAPSE, "https://youtu.be/x"])
        for bad in ("javascript:alert(1)", "http://lapse.hackclub.com/x", "https://x/" + "a" * 300,
                    " ".join(f"https://lapse.hackclub.com/timelapse/l{n}" for n in range(6))):
            with self.subTest(bad[:30]):
                self.assertIn("lapse", HoursForm(form_data(lapse_=bad), competition=self.week).errors)


class Send(Hours):
    def test_a_claim_goes_to_the_queue_with_its_checks(self):
        claim = self.reload(self.send())
        self.assertEqual((claim.status, claim.competition, claim.hackatime_projects, claim.lapse_links), ("pending", "hour-detective", ["hd", "notes"], [LAPSE]))
        self.assertEqual((claim.hours, claim.tracked_hours), (Decimal("7.5"), Decimal("7.5")))
        self.assertEqual(len(claim.checks), 9)
        self.assertEqual(claim.worst, "ok")
        self.stats.assert_called_once_with("U0P1", self.week.opens_at, self.week.closes_at, ["hd", "notes"])

    def test_outside_sites_down_never_stop_a_claim(self):
        self.stats.return_value = hackatime.Stats("unavailable")
        self.repo.return_value = NOTHING
        claim = self.reload(self.send())
        self.assertEqual((claim.status, claim.tracked_hours, claim.worst), ("pending", None, "unknown"))

    def test_more_hours_than_hackatime_is_flagged_not_refused(self):
        claim = self.reload(self.send(hours_="9"))
        self.assertEqual((claim.status, claim.worst), ("pending", "warn"))

    def test_who_may_claim(self):
        with self.assertRaisesMessage(Refused, "Join haggle"):
            hours.send(None, self.week, self.cleaned())
        bo = person(2)
        make_ship(bo, status=Ship.FAILED)
        make_ship(bo, status=Ship.QUEUED)
        with self.assertRaisesMessage(Refused, "scored ship"):  # only a scored ship opens hours
            self.send(bo)
        with mock.patch.object(haggle, "LAUNCHED", False), self.assertRaisesMessage(Refused, "hasn't started"):
            self.send()
        self.assertFalse(HoursClaim.objects.exists())

    def test_claims_stay_open_after_the_week_closes(self):
        with mock.patch.object(haggle, "WEEK_1", week_over()):
            self.week = catalog.get("hour-detective")
            self.assertEqual(self.send().status, "pending")

    def test_one_claim_a_week_which_can_change_until_it_is_decided(self):
        first = self.send()
        second = self.send(hours_="6", projects="hd")
        self.assertEqual(HoursClaim.objects.count(), 1)
        self.assertEqual((second.pk, second.hours, second.hackatime_projects), (first.pk, Decimal("6"), ["hd"]))
        self.decide(second, "changes", note="Add your Lapse")
        third = self.reload(self.send())
        self.assertEqual((third.status, third.reviewer_note, third.reviewed_by, third.reviewed_at), ("pending", "", None, None))
        self.decide(third, "approve", "7")
        for _ in range(2):
            with self.assertRaisesMessage(Refused, "already reviewed"):
                self.send(hours_="20")
        self.assertEqual(self.reload(third).hours, Decimal("7.5"))
        HoursClaim.objects.filter(pk=third.pk).update(status="rejected")
        with self.assertRaisesMessage(Refused, "already reviewed"):
            self.send()

    def meanwhile(self, act):
        """While the checks ask the outside sites, `act` happens (a reviewer decides, another tab sends)."""
        collect = checks.collect
        return mock.patch("competitions.checks.collect", side_effect=lambda *args: (act(), collect(*args))[1])

    def test_a_decision_landing_during_a_resend_wins(self):
        claim = self.send()
        with self.meanwhile(lambda: self.decide(claim, "approve", "7")), self.assertRaisesMessage(Refused, "changed while you sent it"):
            self.send(hours_="8")
        self.assertEqual((self.reload(claim).status, claim.hours), ("approved", Decimal("7.5")))

    def test_two_first_sends_at_once_make_one_claim(self):
        other_tab = lambda: HoursClaim.objects.create(rsvp=self.ada, competition="hour-detective", hours=3, hackatime_projects=["hd"])  # noqa: E731
        with self.meanwhile(other_tab), self.assertRaisesMessage(Refused, "changed while you sent it"):
            self.send()
        self.assertEqual(HoursClaim.objects.get().hours, 3)


class Decide(Hours):
    def setUp(self):
        super().setUp()
        self.claim = self.send()

    def test_approving_records_hours_note_reviewer_and_time(self):
        self.decide(self.claim, "approve", "6.5", " Nice work ")
        claim = self.reload(self.claim)
        self.assertEqual((claim.status, claim.approved_hours, claim.reviewer_note, claim.reviewed_by), ("approved", Decimal("6.5"), "Nice work", self.boss))
        self.assertLess(timezone.now() - claim.reviewed_at, timedelta(seconds=5))
        self.assertEqual(claim.coins, Decimal("4.5"))

    def test_approved_hours_must_make_sense(self):
        for bad in ("", "abc", "0", "0.004", "-1", "7.51", "nan", "inf", "1e40", None):
            with self.subTest(bad), self.assertRaises(Refused):
                self.decide(self.claim, "approve", bad)
        self.assertEqual(self.reload(self.claim).status, "pending")
        self.decide(self.claim, "approve", "7.5")
        self.assertEqual(self.reload(self.claim).approved_hours, Decimal("7.5"))

    def test_changes_and_rejections_need_a_note(self):
        for decision in ("changes", "reject"):
            with self.subTest(decision), self.assertRaisesMessage(Refused, "Write a note"):
                self.decide(self.claim, decision, note="  ")
        with self.assertRaises(Refused):
            self.decide(self.claim, "maybe", note="x")
        self.decide(self.claim, "reject", note="Not your own work")
        claim = self.reload(self.claim)
        self.assertEqual((claim.status, claim.reviewer_note, claim.approved_hours, claim.coins), ("rejected", "Not your own work", None, None))

    def test_a_claim_is_decided_once(self):
        self.decide(self.claim, "approve", "7")
        for decision in ("approve", "reject", "changes"):
            with self.assertRaisesMessage(Refused, "isn't waiting"):
                self.decide(self.claim, decision, "7", "x")
        self.assertEqual(self.reload(self.claim).approved_hours, 7)

    def test_a_claim_sent_again_after_the_page_loaded_is_not_decided_unseen(self):
        seen = self.claim.sent_at.isoformat()
        self.send(hours_="20")
        with self.assertRaisesMessage(Refused, "sent this claim again"):
            self.decide(self.reload(self.claim), "approve", "7", sent=seen)
        self.assertEqual(self.reload(self.claim).status, "pending")

    def test_the_queue_puts_the_worst_first_then_the_oldest(self):
        people = [person(n) for n in (2, 3, 4)]
        for p in people:
            make_ship(p, repo_url=f"https://github.com/p{p.pk}/m", status=Ship.SCORED, public_score=0.7)
        self.repo.return_value = {**GOOD_REPO, "readme": False}
        warn = self.send(people[0], lapse_="")  # the mocked Lapse says every timelapse is Ada's
        self.repo.return_value = {**GOOD_REPO, "public": False}
        fail = self.send(people[1], lapse_="")
        self.repo.return_value = GOOD_REPO
        clean = self.send(people[2], lapse_="")
        self.assertEqual([c.pk for c in hours.queue()], [fail.pk, warn.pk, self.claim.pk, clean.pk])
        self.decide(fail, "reject", note="x")
        self.assertEqual([c.pk for c in hours.recent()], [fail.pk])
        self.assertNotIn(fail.pk, [c.pk for c in hours.queue()])
