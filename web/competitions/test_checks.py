"""The automatic checks on an hours claim. Every outside call is mocked and a missed mock fails the test.
All data is synthetic. Ported from the season branch, adapted to ships run by the runner."""

from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from config import haggle
from rsvp.models import RSVP

from . import catalog, checks, hackatime, lapse, leaderboard
from .models import HoursClaim, Ship, hours_text
from .test_ships import PNG, week_around_now

GOOD_REPO = {"public": True, "empty": False, "commits": 12, "readme": True}
NOTHING = {"public": None, "empty": None, "commits": None, "readme": None}
LAPSE = "https://lapse.hackclub.com/timelapse/abc"


def person(n, **fields):
    return RSVP.objects.create(**{"email": f"p{n}@example.com", "name": f"Person {n}", "hca_id": f"ident!p{n}", "slack_id": f"U0P{n}",
                                  "signed_in_at": timezone.now(), "ysws_eligible": True, "verification_status": "verified"} | fields)


def make_ship(rsvp, **fields):
    return Ship.objects.create(**{"competition": "hour-detective", "rsvp": rsvp, "repo_url": "https://github.com/a/b", "description": "x" * 30,
                                  "screenshot": PNG, "screenshot_type": "image/png", "hackatime_project": "hd"} | fields)


class Week(TestCase):
    """Week 1 running now, and Ada with a Slack id and one scored ship. A test that reaches another site fails."""

    def setUp(self):
        cache.clear()
        self.enterContext(mock.patch.object(haggle, "WEEK_1", week_around_now()))
        self.enterContext(mock.patch("requests.request", side_effect=AssertionError("a test tried to reach another site")))
        self.week = catalog.get("hour-detective")
        self.ada = person(1)
        self.ship = make_ship(self.ada, status=Ship.SCORED, public_score=0.7, demo={"p500": 3.0, "p501": 9.5})


class Singles(Week):
    def test_beating_a_plain_guess(self):
        self.assertEqual(checks.beats_a_plain_guess(self.week, self.ship)["level"], "ok")  # RMSLE: lower is better
        self.ship.public_score = 1.2
        result = checks.beats_a_plain_guess(self.week, self.ship)
        self.assertEqual((result["level"], result["detail"]),
                         ("warn", "Best live RMSLE 1.2000. Guessing the same number for everything scores about 0.97."))

    def test_hackatime_hours_against_the_claim(self):
        stats = hackatime.Stats("ok", 7.5 * 3600, "green")
        self.assertEqual(checks.hackatime_hours(Decimal("7.5"), stats),
                         {"name": "Hackatime hours", "level": "ok", "detail": "Hackatime counted 7.5 hours in these projects this week."})
        self.assertEqual(checks.hackatime_hours(Decimal("8"), stats)["detail"], "8 hours claimed, Hackatime counted 7.5 in these projects this week.")
        self.assertEqual(checks.hackatime_hours(Decimal("8"), stats)["level"], "warn")

    def test_hackatime_trouble_is_unknown_and_says_what_to_do(self):
        self.assertEqual(checks.hackatime_hours(Decimal(5), None)["level"], "unknown")
        for status, words in (("private", "Turn on public stats"), ("not_found", "no account"), ("unavailable", "didn't answer")):
            with self.subTest(status):
                result = checks.hackatime_hours(Decimal(5), hackatime.Stats(status))
                self.assertEqual(result["level"], "unknown")
                self.assertIn(words, result["detail"])

    def test_tracked_hours(self):
        self.assertEqual(checks.tracked_hours(hackatime.Stats("ok", 27030)), Decimal("7.51"))
        self.assertIsNone(checks.tracked_hours(hackatime.Stats("private")))
        self.assertIsNone(checks.tracked_hours(None))

    def test_trust(self):
        ask = lambda trust, status="ok": checks.hackatime_trust(hackatime.Stats(status, 1, trust))["level"]  # noqa: E731
        self.assertEqual([ask("green"), ask("blue"), ask("yellow"), ask("red")], ["ok", "ok", "warn", "fail"])
        self.assertEqual([ask(""), ask("green", "unavailable"), ask("purple")], ["unknown"] * 3)
        self.assertEqual(checks.hackatime_trust(None)["level"], "unknown")

    def test_eligibility_from_what_hack_club_said_at_sign_in(self):
        for eligible, status, wanted in ((True, "verified", "ok"), (False, "pending", "warn"), (None, "pending", "warn"),
                                         (False, "needs_submission", "fail"), (False, "", "fail"), (None, "", "unknown")):
            with self.subTest(eligible=eligible, status=status):
                self.assertEqual(checks.eligible(RSVP(ysws_eligible=eligible, verification_status=status))["level"], wanted)

    def test_lapse(self):
        mine, theirs = lapse.Timelapse("ok", "U0P1", 1800), lapse.Timelapse("ok", "U0P2", 600)
        ask = lambda *items, slack="U0P1": checks.lapse_owned(list(items), slack)  # noqa: E731
        self.assertEqual(ask()["level"], "ok")  # none added: Lapse is a backup
        self.assertEqual(ask(mine, theirs, lapse.Timelapse("not_found"))["detail"], "1 of 3 links are this account's, 30 minutes in all.")
        self.assertEqual(ask(theirs)["level"], "fail")
        self.assertEqual(ask(lapse.Timelapse("not_found"), lapse.Timelapse("ok"))["level"], "fail")
        self.assertEqual(ask(theirs, lapse.Timelapse("unavailable"))["level"], "unknown")
        self.assertEqual(ask(theirs, None)["level"], "unknown")  # a link that isn't one Lapse can be asked about
        self.assertEqual(ask(mine, lapse.Timelapse("unavailable"))["level"], "ok")  # one good link is enough
        self.assertEqual(ask(lapse.Timelapse("ok", "", 60), slack="")["level"], "unknown")  # no Slack id: nothing to match

    def test_the_repo(self):
        self.assertEqual([f(GOOD_REPO)["level"] for f in (checks.repo_public, checks.readme)], ["ok"] * 2)
        self.assertEqual([f(NOTHING)["level"] for f in (checks.repo_public, checks.readme)], ["unknown"] * 2)
        self.assertEqual(checks.repo_public({**GOOD_REPO, "public": False})["level"], "fail")
        self.assertEqual(checks.readme({**GOOD_REPO, "readme": False})["level"], "warn")

    def test_commits_against_the_60_minute_rule(self):
        ask = lambda hours, **repo: checks.commits({**GOOD_REPO, **repo}, Decimal(hours))  # noqa: E731
        self.assertEqual(ask("12.9")["level"], "ok")
        self.assertEqual((ask("13")["level"], ask("13")["detail"]),
                         ("warn", "12 commits this week for 13 hours. The rules ask for one at least every 60 minutes of coding."))
        self.assertEqual(ask("2", commits=0)["detail"], "No commits this week.")
        self.assertEqual(ask("2", commits=0, empty=True)["detail"], "The repo is empty.")
        self.assertEqual(ask("2", commits=None)["level"], "unknown")


class Shared(Week):
    def setUp(self):
        super().setUp()
        self.bo = person(2)

    def test_nobody_else_shares_it(self):
        self.assertEqual(checks.not_shared(self.ada, self.week, self.ship)["level"], "ok")

    def test_the_same_repo_in_any_case_fails_and_only_staff_get_who(self):
        make_ship(self.bo, repo_url="https://github.com/A/B", status=Ship.FAILED)
        result = checks.not_shared(self.ada, self.week, self.ship)
        self.assertEqual(result, {"name": "Not shared", "level": "fail", "detail": "Someone else shipped the same repo this week.",
                                  "people": [self.bo.pk]})
        self.assertNotIn("Person 2", result["detail"])

    def test_the_same_demo_guesses_warn(self):
        make_ship(self.bo, repo_url="https://github.com/bo/own", status=Ship.SCORED, public_score=0.7, demo=dict(self.ship.demo))
        self.assertEqual(checks.not_shared(self.ada, self.week, self.ship)["level"], "warn")

    def test_other_guesses_other_weeks_and_their_own_ships_do_not_count(self):
        make_ship(self.bo, repo_url="https://github.com/bo/own", status=Ship.SCORED, public_score=0.7, demo={"p500": 3.0, "p501": 9.6})
        make_ship(self.bo, competition="another-week", status=Ship.SCORED, public_score=0.7, demo=dict(self.ship.demo))
        make_ship(self.ada, status=Ship.SCORED, public_score=0.8, demo=dict(self.ship.demo))
        self.assertEqual(checks.not_shared(self.ada, self.week, self.ship)["level"], "ok")

    def test_a_ship_without_demo_guesses_matches_nobody(self):
        self.ship.demo = {}
        make_ship(self.bo, repo_url="https://github.com/bo/own", status=Ship.SCORED, public_score=0.7, demo={})
        self.assertEqual(checks.not_shared(self.ada, self.week, self.ship)["level"], "ok")


class Collect(Week):
    def setUp(self):
        super().setUp()
        self.stats = self.enterContext(mock.patch("competitions.hackatime.stats", return_value=hackatime.Stats("ok", 27000, "green")))
        self.repo = self.enterContext(mock.patch("competitions.github.repo_facts", return_value=GOOD_REPO))
        self.lapse = self.enterContext(mock.patch("competitions.lapse.timelapse", return_value=lapse.Timelapse("ok", "U0P1", 1800)))

    def collect(self, links=(LAPSE,)):
        return checks.collect(self.ada, self.week, self.ship, ["hd", "notes"], list(links))

    def test_it_asks_with_the_claims_own_window_projects_repo_and_ids(self):
        facts = self.collect()
        self.assertEqual((facts.stats.seconds, facts.repo, facts.lapses), (27000, GOOD_REPO, [lapse.Timelapse("ok", "U0P1", 1800)]))
        self.stats.assert_called_once_with("U0P1", self.week.opens_at, self.week.closes_at, ["hd", "notes"])
        self.repo.assert_called_once_with("https://github.com/a/b", self.week.opens_at, self.week.closes_at)
        self.lapse.assert_called_once_with("abc")

    def test_without_a_slack_id_hackatime_is_not_asked(self):
        self.ada.slack_id = ""
        self.assertIsNone(self.collect().stats)
        self.stats.assert_not_called()

    def test_links_that_are_not_lapse_links_are_kept_but_never_asked_about(self):
        facts = self.collect(["https://youtu.be/x", "https://lapse.hackclub.com/timelapse/real"])
        self.assertEqual(facts.lapses[0], None)
        self.lapse.assert_called_once_with("real")

    def test_a_clean_claim_passes_every_check(self):
        results = checks.run(self.ada, self.week, self.ship, Decimal("7.5"), self.collect())
        self.assertEqual(len(results), 9)
        self.assertEqual({r["level"] for r in results}, {"ok"}, results)

    def test_everything_down_gives_unknowns_never_an_error_or_a_fail(self):
        self.stats.return_value = hackatime.Stats("unavailable")
        self.repo.return_value = NOTHING
        self.lapse.return_value = lapse.Timelapse("unavailable")
        results = checks.run(self.ada, self.week, self.ship, Decimal("7.5"), self.collect())
        self.assertEqual({r["name"]: r["level"] for r in results if r["level"] != "ok"},
                         {"Hackatime hours": "unknown", "Hackatime trust": "unknown", "Lapse timelapses": "unknown",
                          "Repo is public": "unknown", "Commits": "unknown", "README": "unknown"})

    def test_the_worst_level_wins_and_flags_list_what_is_not_ok(self):
        claim = HoursClaim(checks=[{"name": "a", "level": "ok"}, {"name": "b", "level": "unknown"}, {"name": "c", "level": "warn"}])
        self.assertEqual((claim.worst, [f["name"] for f in claim.flags]), ("warn", ["b", "c"]))
        claim.checks.append({"name": "d", "level": "fail"})
        self.assertEqual(claim.worst, "fail")
        self.assertEqual(HoursClaim(checks=[]).worst, "")


class Helpers(Week):
    def test_best_ship_is_the_one_the_board_ranks_ties_to_the_earlier(self):
        make_ship(self.ada, status=Ship.SCORED, public_score=0.9)
        tie = make_ship(self.ada, status=Ship.SCORED, public_score=0.7)
        make_ship(self.ada, status=Ship.FAILED)
        self.assertEqual(leaderboard.best_ship(self.week, self.ada), self.ship)
        self.assertNotEqual(leaderboard.best_ship(self.week, self.ada), tie)
        self.assertIsNone(leaderboard.best_ship(self.week, person(3)))

    def test_coins_are_approved_hours_minus_the_fee_never_below_zero(self):
        for approved, coins in (("6.5", Decimal("4.5")), ("2", 0), ("1.25", 0), ("10", 8)):
            self.assertEqual(HoursClaim(status="approved", approved_hours=Decimal(approved)).coins, coins)
        self.assertIsNone(HoursClaim(status="pending", hours=5).coins)
        self.assertIsNone(HoursClaim(status="rejected", approved_hours=None).coins)

    def test_hours_text(self):
        self.assertEqual([hours_text(Decimal(v)) for v in ("7.50", "10.00", "6.25", "0.10")], ["7.5", "10", "6.25", "0.1"])

