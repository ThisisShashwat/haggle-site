"""Pressing Ship: the draft, the checks, Ship anyway, Check again, holds, and the Slack messages around a run."""

import json
import re
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.html import escape

from config import haggle
from rsvp import identity, slack
from rsvp.models import RSVP

from . import ai, catalog, hackatime, issues, ship_views, testing
from .models import Ship
from .test_ships import AUTH, DEMO, PNG, TOKEN, make_key, make_ship, predictions, week_around_now

URL = "/competitions/hour-detective/submit/"


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class Pressing(TestCase):
    """Setup and helpers for pressing Ship; no tests of its own."""

    def setUp(self):
        week = mock.patch.object(haggle, "WEEK_1", week_around_now())
        week.start()
        self.addCleanup(week.stop)
        self.rsvp = RSVP.objects.create(hackatime_connected_at=timezone.now(), display_name="Ada", email="a@example.com", name="Ada Lovelace", hca_id="ident!a", slack_id="U0ADA",
                                        signed_in_at=timezone.now(), ysws_eligible=True)
        session = self.client.session
        session[identity.KEY], session["me"] = self.rsvp.pk, {"name": "Ada", "number": 1}
        session.save()
        self.staff = mock.patch.object(slack, "post_staff").start()
        self.dm = mock.patch.object(slack, "dm").start()
        self.addCleanup(mock.patch.stopall)
        cache.clear()

    def form(self, **changes):
        data = {"repo_url": "https://github.com/ada/hour-detective", "description": "A gradient boosted model on log hours, tuned with five fold cross validation and a few features.",
                "screenshot": SimpleUploadedFile("shot.png", PNG, "image/png"), "hackatime_project": "hour-detective", "lapse": "",
                "changes": "Trained on log hours and added two features."}  # only kept from a week's second ship on
        return data | changes

    def ship(self, **changes):
        response = self.client.post(URL, self.form(**changes))
        ship = Ship.objects.filter(rsvp=self.rsvp).order_by("-created").first()
        self.assertRedirects(response, f"/ships/{ship.pk}/", fetch_redirect_response=False)
        return ship

    def codes(self, ship):
        return [f["code"] for f in ship.findings]



@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class PressShip(Pressing):
    def test_a_clean_ship_goes_straight_to_the_queue_on_the_pinned_commit(self):
        testing.offline(self)
        ship = self.ship()
        self.assertEqual((ship.status, ship.commit, ship.repo_id, ship.root_commit), (Ship.QUEUED, testing.COMMIT, 101, testing.ROOT))
        self.assertEqual(ship.hackatime_seconds, 3 * 3600)
        self.assertEqual(ship.commits_since, 4)
        self.assertTrue(ship.predict_sha and "read_csv" in ship.predict_py)
        self.assertEqual([f for f in ship.findings if f["code"] not in ("lapse_minutes",)], [])
        text = self.staff.call_args.args[0]  # one line for staff on every ship (Shashwat, 2026-11-24), no alerts on it
        self.assertEqual(self.staff.call_count, 1)
        self.assertIn(":ship: Shipped:", text)
        self.assertIn("`ada/hour-detective`, 3.0 h on Hackatime.", text)
        self.assertNotIn("Flagged", text)

    def test_a_missing_repo_is_a_blocker_and_uses_no_ship(self):
        testing.offline(self, snap=testing.snapshot(status="missing", commit="", tree=[], files={}))
        ship = self.ship()
        self.assertEqual((ship.status, self.codes(ship)), (Ship.DRAFT, ["repo_missing"]))
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "No public repo at that link")
        self.assertNotContains(page, "Ship anyway")
        self.client.post(f"/ships/{ship.pk}/go/")
        self.assertEqual(Ship.objects.get(pk=ship.pk).status, Ship.DRAFT)
        self.assertContains(self.client.get(URL), "5 of 5 ships left today.")

    def test_no_predict_py_blocks_before_the_ai_is_asked(self):
        testing.offline(self, snap=testing.snapshot(tree=[("src/predict.py", 10)], files={}))
        with override_settings(AI_API_KEY="key"), mock.patch.object(ai, "review") as review:
            ship = self.ship()
        self.assertIn("predict_elsewhere", self.codes(ship))
        review.assert_not_called()

    def test_fixes_wait_for_ship_anyway(self):
        bad = testing.PREDICT.replace(b'"test.csv"', b'"/content/drive/MyDrive/test.csv"')
        testing.offline(self, snap=testing.snapshot(files={"predict.py": bad, "README.md": testing.README, "requirements.txt": b""}))
        ship = self.ship()
        self.assertEqual(ship.status, Ship.DRAFT)
        self.assertIn("fixed_path", self.codes(ship))
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "Ship anyway")
        self.client.post(f"/ships/{ship.pk}/go/")
        ship.refresh_from_db()
        self.assertEqual(ship.status, Ship.QUEUED)
        self.assertContains(self.client.get(URL), "4 of 5 ships left today.")

    def test_a_starter_template_readme_is_a_fix(self):
        starter = b"# Welcome to your Lovable project\n\n## Project info\n\n**URL**: https://lovable.dev/projects/abc\n"
        testing.offline(self, snap=testing.snapshot(files={"predict.py": testing.PREDICT, "README.md": starter, "requirements.txt": b""}))
        ship = self.ship()
        self.assertEqual((ship.status, self.codes(ship)), (Ship.DRAFT, ["readme_template"]))
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "Your README is still the starter template. Say what your model does and how to run it.")

    def test_a_description_that_says_unfinished_is_a_tip(self):
        testing.offline(self)
        ship = self.ship(description="Work in progress: a gradient boosted model on log hours, tuned with five fold cross validation.")
        self.assertEqual((ship.status, self.codes(ship)), (Ship.DRAFT, ["description_unfinished"]))
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "Your description says it&#x27;s unfinished. Describe what your model does now; you can ship again later.")

    def test_check_again_reads_the_newest_commit(self):
        bad = testing.PREDICT.replace(b"predictions.csv", b"out.csv")
        fakes = testing.offline(self, snap=testing.snapshot(files={"predict.py": bad, "README.md": testing.README}))
        ship = self.ship()
        self.assertIn("no_predictions_csv", self.codes(ship))
        fakes["snapshot"].return_value = testing.snapshot(commit="c" * 40)
        self.client.post(f"/ships/{ship.pk}/check/")
        ship.refresh_from_db()
        self.assertEqual((ship.status, ship.commit), (Ship.QUEUED, "c" * 40))

    def test_one_draft_per_person_is_reused(self):
        testing.offline(self, snap=testing.snapshot(status="missing", commit="", tree=[], files={}))
        first, second = self.ship(), self.ship(description="Another try at a model that guesses hours from the commit history.")
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Ship.objects.count(), 1)

    def test_a_draft_is_private_to_its_owner(self):
        testing.offline(self, snap=testing.snapshot(status="missing", commit="", tree=[], files={}))
        ship = self.ship()
        self.client.logout()
        self.assertEqual(self.client.get(f"/ships/{ship.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/ships/{ship.pk}/go/").status_code, 404)

    def test_the_same_commit_twice_is_a_blocker(self):
        testing.offline(self)
        make_ship(self.rsvp, status=Ship.SCORED, commit=testing.COMMIT, public_score=0.7)
        ship = self.ship()
        self.assertEqual(ship.status, Ship.DRAFT)
        self.assertIn("same_commit", self.codes(ship))

    def test_a_ship_that_broke_on_our_side_may_go_again_on_the_same_commit(self):
        testing.offline(self)
        make_ship(self.rsvp, status=Ship.FAILED, commit=testing.COMMIT, error_code="runner_error")
        self.assertEqual(self.ship().status, Ship.QUEUED)

    def test_someone_elses_repo_is_flagged_for_staff_only(self):
        testing.offline(self)
        other = RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b")
        make_ship(other, status=Ship.SCORED, repo_id=101, public_score=0.7)
        ship = self.ship()
        self.assertEqual(ship.status, Ship.QUEUED)  # the person sees nothing: it ships
        self.assertIn({"code": "same_repo_other", "by": "rule", "others": [other.pk]}, ship.findings)
        self.assertIn("Another person shipped this same repo.", self.staff.call_args.args[0])
        self.assertNotContains(self.client.get(f"/ships/{ship.pk}/"), "Another person")

    def test_the_ai_being_certain_holds_the_ship_silently(self):
        testing.offline(self)
        certain = {"code": "suspicious_code", "by": "ai", "file": "predict.py", "line": 3, "kind": "mining", "certain": True}
        with override_settings(AI_API_KEY="key"), mock.patch.object(ai, "review", return_value=("ok", [certain])):
            ship = self.ship()
        self.assertEqual(ship.status, Ship.HELD)
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "In the queue.")
        self.assertNotContains(page, "Suspicious")
        self.assertIn("Held for a person", self.staff.call_args.args[0])
        make_key()
        self.assertEqual(self.client.post("/runner/claim/", **AUTH).status_code, 204)  # the runner never gets it
        self.assertContains(self.client.get(URL), "still being scored")

    def test_an_unsure_ai_only_flags(self):
        testing.offline(self)
        unsure = {"code": "suspicious_code", "by": "ai", "file": "predict.py", "line": 3, "kind": "network", "certain": False}
        with override_settings(AI_API_KEY="key"), mock.patch.object(ai, "review", return_value=("ok", [unsure])):
            ship = self.ship()
        self.assertEqual(ship.status, Ship.QUEUED)
        self.assertIn("Suspicious code", self.staff.call_args.args[0])

    def test_a_broken_ai_never_stops_a_ship(self):
        testing.offline(self)
        with override_settings(AI_API_KEY="key"), mock.patch.object(ai, "_post", side_effect=ValueError("402")):
            ship = self.ship()
        self.assertEqual((ship.status, ship.ai_status), (Ship.QUEUED, "failed"))

    def test_hackatime_and_commits(self):
        testing.offline(self, hackatime_status="private")
        self.assertIn("hackatime_private", self.codes(self.ship()))
        Ship.objects.all().delete()
        testing.offline(self, seconds=6 * 3600, commits=(2, 50))
        ship = self.ship()
        self.assertIn({"code": "few_commits", "by": "rule", "hours": "6.0", "commits": 2}, ship.findings)
        self.assertIn("and 2 commits.", issues.text({"code": "few_commits", "hours": "6.0", "commits": 2}))
        self.assertIn("and 1 commit.", issues.text({"code": "few_commits", "hours": "2.0", "commits": 1}))

    def test_no_time_on_a_first_ship_names_the_project(self):
        testing.offline(self, seconds=0)
        self.assertIn({"code": "hackatime_no_project", "by": "rule", "project": "hour-detective"}, self.ship().findings)


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class FirstShipMinimum(Pressing):
    """A person's first ship of the week needs 30 minutes on Hackatime; later ships that week need none."""

    def test_a_first_ship_under_30_minutes_is_blocked_and_says_how_much_there_is(self):
        testing.offline(self, seconds=15 * 60 - 1)  # per project: 29 min 58 s in all
        with override_settings(AI_API_KEY="key"), mock.patch.object(ai, "review") as review:
            ship = self.ship(hackatime_project="haggle, site")
        self.assertEqual(ship.status, Ship.DRAFT)
        self.assertIn({"code": "first_ship_short", "by": "rule", "minutes": 29, "projects": "haggle, site"}, ship.findings)
        review.assert_not_called()  # no AI credits on a draft that can't ship
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "Hackatime has 29 min on haggle, site this week. Your first ship of the week needs at least 30 min. Ships after it don&#x27;t.")
        self.assertNotContains(page, "Ship anyway")
        self.client.post(f"/ships/{ship.pk}/go/")
        self.assertEqual(Ship.objects.get(pk=ship.pk).status, Ship.DRAFT)

    def test_30_minutes_is_enough(self):
        testing.offline(self, seconds=30 * 60)
        self.assertEqual(self.ship().status, Ship.QUEUED)

    def test_later_ships_that_week_need_no_minimum(self):
        testing.offline(self, seconds=60)
        make_ship(self.rsvp, status=Ship.FAILED, commit="c" * 40)  # any ship that isn't a draft was the first
        ship = self.ship()
        self.assertNotIn("first_ship_short", self.codes(ship))
        self.assertEqual(ship.status, Ship.QUEUED)

    def test_someone_elses_ship_or_another_weeks_doesnt_make_it_a_later_ship(self):
        testing.offline(self, seconds=600)
        make_ship(RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b"), status=Ship.SCORED, public_score=0.7)
        Ship.objects.filter(pk=make_ship(self.rsvp, status=Ship.SCORED, public_score=0.7).pk).update(competition="another-week")
        self.assertIn({"code": "first_ship_short", "by": "rule", "minutes": 10, "projects": "hour-detective"}, self.ship().findings)

    def test_no_block_when_hackatime_couldnt_be_read(self):
        for status, code in (("private", "hackatime_private"), ("unavailable", "hackatime_unknown")):
            with self.subTest(status):
                Ship.objects.all().delete()
                testing.offline(self, seconds=0, hackatime_status=status)
                ship = self.ship()
                self.assertIn(code, self.codes(ship))
                self.assertNotIn("first_ship_short", self.codes(ship))
        Ship.objects.all().delete()
        RSVP.objects.filter(pk=self.rsvp.pk).update(slack_id="")  # no Slack id and no token: Hackatime isn't asked at all
        testing.offline(self, seconds=0)
        self.assertEqual(self.codes(self.ship()), ["hackatime_no_slack"])


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class GoalBar(Pressing):
    """The Ship tab's big bar: the week's Hackatime hours across all projects against the person's own goal (10 h until
    they pick), with a mark at the 2 h a project needs to count. Never a small bar that makes 2 h look like the target."""

    TOTAL = '<b class="text-3xl tabular-nums">{}</b> <span class="text-lg">of <b class="tabular-nums">{} h</b> shipped this week</span>'

    def page(self):
        return self.client.get(URL).content.decode()

    def test_every_project_adds_up_and_none_is_listed_by_name(self):
        shipped = {"status": Ship.SCORED, "public_score": 0.7}
        make_ship(self.rsvp, repo_id=7, repo_url="https://github.com/ada/model", hackatime_seconds=3600, **shipped)
        make_ship(self.rsvp, repo_id=7, repo_url="https://github.com/ada/model", hackatime_seconds=800, status=Ship.FAILED)  # 1.22 h in all
        make_ship(self.rsvp, repo_id=8, repo_url="https://github.com/ada/big", hackatime_seconds=3 * 3600 + 360, **shipped)
        make_ship(self.rsvp, repo_id=9, repo_url="https://github.com/ada/almost", hackatime_seconds=2 * 3600 - 1, **shipped)
        make_ship(self.rsvp, repo_id=10, repo_url="https://github.com/ada/draft", hackatime_seconds=9000, status=Ship.DRAFT)
        make_ship(RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b"), repo_id=11, repo_url="https://github.com/bo/theirs", hackatime_seconds=60, **shipped)
        page = self.page()
        self.assertIn(self.TOTAL.format("6.3", 10), page)  # 22,759 seconds, drafts and other people left out
        self.assertIn("width: 63%", page)
        self.assertIn("left: 20.0%", page)
        self.assertIn("2 h to count", page)  # one mark on the bar, no line per project (Shashwat: "no need to show that project wise thing")
        self.assertNotIn("needs 2 h to count", page)
        self.assertNotIn("1.2 h, needs", page)

    def test_the_mark_says_when_it_counts(self):
        make_ship(self.rsvp, repo_id=7, repo_url="https://github.com/ada/model", hackatime_seconds=5400, status=Ship.SCORED, public_score=0.7)
        page = self.page()
        self.assertIn(self.TOTAL.format("1.5", 10), page)
        self.assertIn("2 h to count", page)
        Ship.objects.update(hackatime_seconds=9000)
        self.assertIn("2 h: counts", self.page())

    def test_before_any_ship_the_bar_is_empty_and_never_the_old_small_target(self):
        page = self.page()
        self.assertIn("Your personal goal</p>", page)
        self.assertIn(self.TOTAL.format("0", 10), page)
        self.assertIn("width: 0%", page)
        self.assertNotIn("Your projects", page)
        self.assertNotIn("by the end of the week to count", page)

    def test_the_goal_buttons_hide_behind_an_edit_button_until_it_is_opened(self):
        page = self.page()
        self.assertRegex(page, r'(?s)<details class="group">\s*<summary[^>]*>.*?Edit.*?</summary>.*?<form method="post" action="/goal/".*?</details>')  # closed: no `open`
        self.assertIn(self.TOTAL.format("0", 10), page)  # still 10 h until they pick one, and the total shows without opening
        self.assertEqual(page.count('name="hours"'), 4)  # the 5, 10, 20 and 30 h buttons are in the page, inside the closed details
        self.assertNotIn("<details open", page)

    def test_signed_out_there_is_no_bar(self):
        self.client.logout()
        self.assertNotIn("shipped this week", self.page())

    def test_a_goal_button_sets_the_goal_and_shows_as_picked(self):
        response = self.client.post("/goal/", {"hours": "20", "custom": "", "next": URL})
        self.assertRedirects(response, URL, fetch_redirect_response=False)
        self.assertEqual(RSVP.objects.get(pk=self.rsvp.pk).goal_hours, 20)
        page = self.page()
        self.assertIn(self.TOTAL.format("0", 20), page)
        self.assertIn('value="20" class="btn btn-sm btn-primary" aria-pressed="true"', page)
        self.assertIn("left: 10.0%", page)

    def test_a_typed_goal_then_a_button_each_take_effect(self):
        """The buttons and the Other box are separate forms: with a typed 15 showing in the box, pressing 20 h must
        give 20 (it kept 15 when the box went along with the buttons)."""
        self.client.post("/goal/", {"custom": "15", "next": URL})
        self.assertEqual(RSVP.objects.get(pk=self.rsvp.pk).goal, 15)
        page = self.page()
        self.assertIn('placeholder="Other" aria-label="Your own goal in hours" required value="15"', page)
        buttons_form = re.search(r'<form[^>]*class="contents">(.*?)</form>', page, re.S)[1]
        self.assertIn('name="hours"', buttons_form)
        self.assertNotIn('name="custom"', buttons_form)
        self.client.post("/goal/", {"hours": "20", "next": URL})
        self.assertEqual(RSVP.objects.get(pk=self.rsvp.pk).goal, 20)

    def test_a_goal_at_or_under_the_minimum_or_over_the_top_is_refused(self):
        for bad in ("2", "0", "-5", "101", "abc", "", "7.5"):
            with self.subTest(bad):
                response = self.client.post("/goal/", {"custom": bad, "next": URL}, follow=True)
                self.assertContains(response, "Pick a goal from 3 to 100 hours.")
        self.assertIsNone(RSVP.objects.get(pk=self.rsvp.pk).goal_hours)

    def test_hitting_the_goal_says_so_and_fills_the_bar(self):
        self.client.post("/goal/", {"hours": "5", "next": URL})
        make_ship(self.rsvp, repo_id=7, repo_url="https://github.com/ada/model", hackatime_seconds=6 * 3600, status=Ship.SCORED, public_score=0.7)
        page = self.page()
        self.assertIn("Goal hit. Raise it?", page)
        self.assertIn("width: 100%", page)

    def test_only_a_signed_in_post_back_to_this_site(self):
        self.assertEqual(self.client.get("/goal/").status_code, 405)
        self.assertRedirects(self.client.post("/goal/", {"hours": "20", "next": "https://evil.example/"}), "/", fetch_redirect_response=False)
        self.client.logout()
        response = self.client.post("/goal/", {"hours": "30", "next": URL})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/join/"))
        self.assertEqual(RSVP.objects.get(pk=self.rsvp.pk).goal_hours, 20)


class WaitingText(Pressing):
    """What a ship's own page tells its owner while it waits: leave if you like, with the Slack DM promised only when
    notify.py will really send one (the bot is set up and the person has a Slack id)."""

    LEAVE = "Feel free to leave."
    DM = "You'll get a Slack DM when it's done."

    def page(self, status=Ship.QUEUED):
        return self.client.get(f"/ships/{make_ship(self.rsvp, status=status).pk}/").content.decode()

    @override_settings(SLACK_BOT_TOKEN="xoxb-test")
    def test_with_a_slack_id_and_the_bot_the_owner_is_promised_the_dm(self):
        for status in (Ship.QUEUED, Ship.RUNNING):
            with self.subTest(status):
                page = self.page(status)
                self.assertIn("This page refreshes by itself. Most ships take a few minutes.", page)
                self.assertIn(f"{self.LEAVE} {self.DM}", page)

    @override_settings(SLACK_BOT_TOKEN="xoxb-test")
    def test_no_slack_id_means_no_dm_promise(self):
        RSVP.objects.filter(pk=self.rsvp.pk).update(slack_id="")
        page = self.page()
        self.assertIn(f"{self.LEAVE} Your result will be here, and under Your ships on the Ship tab.", page)
        self.assertNotIn("Slack DM", page)

    @override_settings(SLACK_BOT_TOKEN="")
    def test_no_bot_means_no_dm_promise(self):
        page = self.page()
        self.assertIn(f"{self.LEAVE} Your result will be here", page)
        self.assertNotIn("Slack DM", page)

    @override_settings(SLACK_BOT_TOKEN="xoxb-test")
    def test_anyone_else_just_sees_that_it_refreshes(self):
        url = f"/ships/{make_ship(self.rsvp).pk}/"
        for who in ("a signed-out visitor", "another person"):
            with self.subTest(who):
                self.client.logout()
                if who == "another person":
                    other = RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b", slack_id="U0BO", signed_in_at=timezone.now())
                    session = self.client.session
                    session[identity.KEY], session["me"] = other.pk, {"name": "Bo", "number": 2}
                    session.save()
                page = self.client.get(url).content.decode()
                self.assertIn("This page refreshes by itself.", page)
                self.assertNotIn("Feel free to leave", page)
                self.assertNotIn("Slack DM", page)  # not just "DM": the page's random CSRF token can hold those letters


class ShipTabAside(Pressing):
    def test_the_first_ship_link_says_it_is_a_guide_and_has_a_guide_icon(self):
        page = self.client.get(URL).content.decode()
        self.assertRegex(page, r'(?s)<a href="/guides/first-ship/"[^>]*>\s*<svg[^>]*>.*?</svg>\s*Guide: your first ship</a>')
        self.assertNotIn(">Your first ship</a>", page)


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class Running(TestCase):
    """Setup and helpers for a run's result; no tests of its own."""

    def setUp(self):
        week = mock.patch.object(haggle, "WEEK_1", week_around_now())
        week.start()
        self.addCleanup(week.stop)
        self.rsvp = RSVP.objects.create(hackatime_connected_at=timezone.now(), display_name="Ada", email="a@example.com", name="Ada Lovelace", hca_id="ident!a", slack_id="U0ADA", signed_in_at=timezone.now())
        self.staff = mock.patch.object(slack, "post_staff").start()
        self.dm = mock.patch.object(slack, "dm").start()
        self.addCleanup(mock.patch.stopall)
        make_key()

    def run_ship(self, report, **fields):
        ship = make_ship(self.rsvp, **fields)
        self.client.post("/runner/claim/", **AUTH)
        self.client.post("/runner/result/", json.dumps({"id": ship.pk, "commit": "d" * 40} | report), content_type="application/json", **AUTH)
        ship.refresh_from_db()
        return ship

    def good(self, guess=5.0):
        return {"seconds": 3, "demo_predictions": predictions(rows=DEMO), "predictions": predictions(guess=lambda _: guess)}



@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class AfterTheRun(Running):
    def test_a_scored_ship_is_dmed_once_with_its_rank(self):
        ship = self.run_ship(self.good())
        self.assertEqual(ship.status, Ship.SCORED)
        text = self.dm.call_args.args[1]
        self.assertEqual(self.dm.call_args.args[0], "U0ADA")
        self.assertIn("Your ship #1 ", text)
        self.assertIn("You're #1 on the live board.", text)
        self.assertIsNotNone(ship.notified_at)

    def test_a_failed_ship_is_dmed_with_why(self):
        ship = self.run_ship({"error": "no_predict"})
        self.assertIn("didn't run", self.dm.call_args.args[1])
        self.assertIn("predict.py", self.dm.call_args.args[1])

    def test_our_own_breakage_goes_back_in_the_queue_without_a_dm(self):
        ship = self.run_ship({"error": "runner_error"})
        self.assertEqual(ship.status, Ship.QUEUED)
        self.dm.assert_not_called()

    def test_a_crash_on_hidden_rows_is_never_explained(self):
        with override_settings(AI_API_KEY="key"), mock.patch.object(ai, "explain") as explain:
            ship = self.run_ship({"error": "crashed", "run": "hidden", "detail": "", "demo_log": "fine"})
        self.assertEqual([f["code"] for f in ship.findings], ["crash_hidden_only"])
        explain.assert_not_called()

    def test_a_known_crash_is_explained_by_rule_and_shows_the_demo_output(self):
        ship = self.run_ship({"error": "crashed", "run": "demo", "detail": "KeyError on line 6 of predict.py", "demo_log": "KeyError: 'log_hours'"})
        self.assertEqual([f["code"] for f in ship.findings], ["crash_missing_column"])
        session = self.client.session
        session[identity.KEY] = self.rsvp.pk
        session.save()
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "used a column that isn")
        self.assertContains(page, "KeyError: &#x27;log_hours&#x27;")

    def test_an_unknown_crash_asks_the_ai_with_the_demo_output_only(self):
        with override_settings(AI_API_KEY="key"), mock.patch.object(ai, "explain", return_value=("ok", [])) as explain:
            ship = self.run_ship({"error": "crashed", "run": "demo", "detail": "ZeroDivisionError", "demo_log": "demo output", "log": "--- hidden run ---\nsecret"})
        self.assertEqual([f["code"] for f in ship.findings], ["crash_unknown"])
        self.assertNotIn("secret", repr(explain.call_args))
        self.assertIn("demo output", explain.call_args.args)

    def test_pip_failures_are_read_by_rule(self):
        log = "ERROR: Could not find a version that satisfies the requirement sklearn (from versions: none)\nERROR: No matching distribution found for sklearn\n"
        ship = self.run_ship({"error": "install_failed", "install_log": log})
        self.assertEqual(ship.findings, [{"code": "pip_no_package", "by": "rule", "package": "sklearn", "after": True}])

    def test_scores_worse_than_a_plain_guess_and_copied_guesses_are_flagged(self):
        other = RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b")
        first = make_ship(other, status=Ship.SCORED, public_score=0.9, demo={})
        ship = self.run_ship(self.good(guess=500.0))
        self.assertIn("worse_than_guess", [f["code"] for f in ship.findings])
        Ship.objects.filter(pk=first.pk).update(demo=ship.demo)
        again = self.run_ship(self.good(guess=500.0))
        self.assertIn({"code": "same_guesses_other", "by": "rule", "others": [other.pk], "after": True}, again.findings)
        self.assertIn("same demo guesses", self.staff.call_args.args[0])


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class ReviewFixes(Pressing):
    """Regression tests for the independent review of the ship checks (2026-11-24)."""

    def test_an_unchecked_draft_cant_ship(self):
        testing.offline(self)
        ship = make_ship(self.rsvp, status=Ship.DRAFT)  # a draft whose check never finished
        self.client.post(f"/ships/{ship.pk}/go/")
        self.assertEqual(Ship.objects.get(pk=ship.pk).status, Ship.DRAFT)
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "finished checking")

    def test_a_check_never_overwrites_a_ship_that_moved_on(self):
        from . import preflight
        testing.offline(self)
        ship = make_ship(self.rsvp, status=Ship.DRAFT)
        Ship.objects.filter(pk=ship.pk).update(status=Ship.RUNNING, worker="w1")
        preflight.check(ship, catalog.get("hour-detective"))
        self.assertEqual(Ship.objects.filter(pk=ship.pk).values_list("status", "worker").get(), (Ship.RUNNING, "w1"))

    def test_a_crashing_check_leaves_an_unshippable_draft(self):
        testing.offline(self)
        with mock.patch("competitions.preflight._rules", side_effect=RuntimeError("boom")), self.assertLogs("competitions.ship_views", "ERROR"):
            ship = self.ship()
        self.assertEqual((ship.status, ship.checked_at), (Ship.DRAFT, None))
        self.client.post(f"/ships/{ship.pk}/go/")
        self.assertEqual(Ship.objects.get(pk=ship.pk).status, Ship.DRAFT)

    def test_github_failing_after_the_commit_is_no_false_blocker(self):
        testing.offline(self, snap=testing.snapshot(status="unavailable", tree=[], files={}))
        ship = self.ship()
        self.assertEqual(self.codes(ship)[:1], ["github_down"])
        self.assertNotIn("no_predict", self.codes(ship))

    def test_a_bom_or_utf16_predict_is_read_like_python_reads_it(self):
        for data in (b"\xef\xbb\xbf" + testing.PREDICT, testing.PREDICT.decode().encode("utf-16")):
            Ship.objects.all().delete()
            testing.offline(self, snap=testing.snapshot(files={"predict.py": data, "README.md": testing.README, "requirements.txt": b""}))
            self.assertNotIn("predict_syntax", self.codes(self.ship()))

    def test_a_cut_predict_is_not_called_broken(self):
        big = testing.PREDICT + b"x = '" + b"a" * 10 + b"\n"  # unterminated: what a cut file looks like
        testing.offline(self, snap=testing.snapshot(files={"predict.py": big, "README.md": testing.README}, cut={"predict.py"}))
        self.assertNotIn("predict_syntax", self.codes(self.ship()))

    def test_nul_bytes_never_reach_the_database(self):
        nul = testing.PREDICT + b'_ = "/content/\x00"\n'
        testing.offline(self, snap=testing.snapshot(files={"predict.py": nul, "README.md": testing.README}))
        ship = self.ship()
        self.assertNotIn("\x00", json.dumps(ship.findings) + ship.predict_py)

    def test_hours_are_counted_from_the_last_ship_on_the_same_hackatime_project(self):
        fakes = testing.offline(self)
        earlier = make_ship(self.rsvp, status=Ship.SCORED, repo_id=555, public_score=0.8)
        Ship.objects.filter(pk=earlier.pk).update(hackatime_project="Hour-Detective")
        self.ship()  # a different repo (101), same Hackatime project
        self.assertEqual(fakes["stats"].call_args.args[1], Ship.objects.get(pk=earlier.pk).created)

    def test_shipping_needs_hackatime_connected(self):
        testing.offline(self)
        RSVP.objects.filter(pk=self.rsvp.pk).update(hackatime_connected_at=None)
        page = self.client.get(URL)
        self.assertContains(page, "Connect Hackatime to ship")
        self.assertContains(page, "/hackatime/connect/")
        self.client.post(URL, self.form())
        self.assertFalse(Ship.objects.filter(rsvp=self.rsvp).exists())

    def test_too_many_checks_promises_no_time(self):
        testing.offline(self)
        with mock.patch.object(ship_views, "_too_many_checks", return_value=True):
            page = self.client.post(URL, self.form()).content.decode()
        self.assertIn(escape(f"That's {haggle.PREFLIGHTS_PER_DAY} checks in a day. Try again later."), page)
        self.assertNotIn("tomorrow", page)
        self.assertFalse(Ship.objects.filter(rsvp=self.rsvp).exists())

    def test_the_picker_lists_this_week_s_projects_with_hours(self):
        week = catalog.get("hour-detective")
        with mock.patch.object(hackatime, "projects", return_value=[("haggle", 5400.0), ("site", 360.0)]) as projects:
            answer = self.client.get(f"/competitions/{week.slug}/hackatime-projects/").json()
        self.assertEqual(answer["projects"], [{"name": "haggle", "hours": 1.5}, {"name": "site", "hours": 0.1}])
        self.assertEqual(projects.call_args.args[:2], ("U0ADA", week.opens_at))
        with mock.patch.object(hackatime, "projects", return_value=None):
            cache.clear()
            self.assertIsNone(self.client.get(f"/competitions/{week.slug}/hackatime-projects/").json()["projects"])

    def test_several_hackatime_projects_are_kept_once_each(self):
        testing.offline(self)
        ship = self.ship(hackatime_project="haggle, school-site,  Haggle ,")
        self.assertEqual(ship.hackatime_project, "haggle, school-site")
        self.assertContains(self.client.post(URL, self.form(hackatime_project=" , ")), "Pick at least one Hackatime project.")
        self.assertContains(self.client.post(URL, self.form(hackatime_project="")), "Pick at least one Hackatime project.")
        self.assertNotContains(self.client.post(URL, self.form(hackatime_project="")), "This field is required.")

    def test_each_hackatime_project_counts_from_its_own_last_ship_or_the_week_s_start(self):
        fakes = testing.offline(self, seconds=3600)
        first = self.ship(hackatime_project="haggle")
        Ship.objects.filter(pk=first.pk).update(status=Ship.SCORED)
        fakes["snapshot"].return_value = testing.snapshot(commit="b" * 40)
        second = self.ship(hackatime_project="Haggle, school-site")  # kept as Hackatime spells it, "haggle"
        windows = {call.args[3][0]: call.args[1] for call in fakes["stats"].call_args_list[1:]}
        self.assertEqual(windows, {"haggle": Ship.objects.get(pk=first.pk).created, "school-site": catalog.get("hour-detective").opens_at})
        self.assertEqual(second.hackatime_seconds, 2 * 3600)  # one fake hour per project, added up

    def test_a_draft_screenshot_is_private(self):
        testing.offline(self, snap=testing.snapshot(status="missing", commit="", tree=[], files={}))
        ship = self.ship()
        mine = self.client.get(f"/ships/{ship.pk}/screenshot/")
        self.assertEqual((mine.status_code, mine["Cache-Control"]), (200, "private, no-store"))
        self.client.logout()
        self.assertEqual(self.client.get(f"/ships/{ship.pk}/screenshot/").status_code, 404)

    def test_copying_someone_flags_the_copier_not_the_author(self):
        testing.offline(self)
        author_first = self.ship()
        copier = RSVP.objects.create(email="c@example.com", name="Cop", hca_id="ident!c")
        make_ship(copier, status=Ship.SCORED, repo_id=101, public_score=0.6)
        Ship.objects.filter(pk=author_first.pk).update(status=Ship.SCORED, public_score=0.7)
        testing.offline(self, snap=testing.snapshot(commit="e" * 40))
        again = self.ship()
        self.assertNotIn("same_repo_other", self.codes(again))

    def test_slack_alerts_show_participant_text_literally(self):
        testing.offline(self)
        RSVP.objects.filter(pk=self.rsvp.pk).update(name="*Ada*\n<!channel> `x`")
        other = RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b")
        make_ship(other, status=Ship.SCORED, repo_id=101, public_score=0.7)
        self.ship()
        text = self.staff.call_args.args[0]
        self.assertIn("`*Ada* &lt;!channel&gt; 'x'`", text)
        self.assertNotIn("\n", text)


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class RunFixes(Running):
    def test_a_rerun_replaces_the_last_runs_findings(self):
        ship = self.run_ship({"error": "crashed", "run": "demo", "detail": "KeyError", "demo_log": "x"})
        Ship.objects.filter(pk=ship.pk).update(status=Ship.QUEUED)
        self.client.post("/runner/claim/", **AUTH)
        self.client.post("/runner/result/", json.dumps({"id": ship.pk, "commit": "d" * 40} | self.good()), content_type="application/json", **AUTH)
        ship.refresh_from_db()
        self.assertNotIn("crash_missing_column", [f["code"] for f in ship.findings])

    def test_running_other_code_than_was_checked_is_our_error(self):
        ship = self.run_ship(self.good() | {"commit": "f" * 40}, commit="d" * 40)
        self.assertEqual((ship.status, ship.commit), (Ship.QUEUED, "d" * 40))


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="", SERVER_URL="https://haggle.example.test")
class TestServer(Pressing):
    def test_a_test_server_links_to_itself_and_says_so(self):
        testing.offline(self)
        other = RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b")
        make_ship(other, status=Ship.SCORED, repo_id=101, public_score=0.7)
        ship = self.ship()
        text = self.staff.call_args.args[0]
        self.assertTrue(text.startswith("[test server] :ship: Shipped:"))
        self.assertIn("Flagged:", text)
        self.assertIn(f"<https://haggle.example.test/ships/{ship.pk}/|", text)

