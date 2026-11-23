"""Pressing Ship: the draft, the checks, Ship anyway, Check again, holds, and the Slack messages around a run."""

import json
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from config import haggle
from rsvp import identity, slack
from rsvp.models import RSVP

from . import ai, testing
from .models import Ship
from .test_ships import AUTH, DEMO, PNG, TOKEN, make_key, make_ship, predictions, week_around_now

URL = "/competitions/hour-detective/submit/"


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class PressShip(TestCase):
    def setUp(self):
        week = mock.patch.object(haggle, "WEEK_1", week_around_now())
        week.start()
        self.addCleanup(week.stop)
        self.rsvp = RSVP.objects.create(email="a@example.com", name="Ada Lovelace", hca_id="ident!a", slack_id="U0ADA",
                                        signed_in_at=timezone.now(), ysws_eligible=True)
        session = self.client.session
        session[identity.KEY], session["me"] = self.rsvp.pk, {"name": "Ada", "number": 1}
        session.save()
        self.staff = mock.patch.object(slack, "post_staff").start()
        self.dm = mock.patch.object(slack, "dm").start()
        self.addCleanup(mock.patch.stopall)
        cache.clear()

    def form(self, **changes):
        data = {"repo_url": "https://github.com/ada/hour-detective", "display_name": "ada", "description": "A gradient boosted model on log hours, tuned with five fold cross validation and a few features.",
                "screenshot": SimpleUploadedFile("shot.png", PNG, "image/png"), "hackatime_project": "hour-detective", "lapse": ""}
        return data | changes

    def ship(self, **changes):
        response = self.client.post(URL, self.form(**changes))
        ship = Ship.objects.filter(rsvp=self.rsvp).order_by("-pk").first()
        self.assertRedirects(response, f"/ships/{ship.pk}/", fetch_redirect_response=False)
        return ship

    def codes(self, ship):
        return [f["code"] for f in ship.findings]

    def test_a_clean_ship_goes_straight_to_the_queue_on_the_pinned_commit(self):
        testing.offline(self)
        ship = self.ship()
        self.assertEqual((ship.status, ship.commit, ship.repo_id, ship.root_commit), (Ship.QUEUED, testing.COMMIT, 101, testing.ROOT))
        self.assertEqual(ship.hackatime_seconds, 3 * 3600)
        self.assertEqual(ship.commits_since, 4)
        self.assertTrue(ship.predict_sha and "read_csv" in ship.predict_py)
        self.assertEqual([f for f in ship.findings if f["code"] not in ("lapse_minutes",)], [])
        self.staff.assert_not_called()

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

    def test_no_time_on_a_first_ship_names_the_project(self):
        testing.offline(self, seconds=0)
        self.assertIn({"code": "hackatime_no_project", "by": "rule", "project": "hour-detective"}, self.ship().findings)


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class AfterTheRun(TestCase):
    def setUp(self):
        week = mock.patch.object(haggle, "WEEK_1", week_around_now())
        week.start()
        self.addCleanup(week.stop)
        self.rsvp = RSVP.objects.create(email="a@example.com", name="Ada Lovelace", hca_id="ident!a", slack_id="U0ADA", signed_in_at=timezone.now())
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

    def test_a_scored_ship_is_dmed_once_with_its_rank(self):
        ship = self.run_ship(self.good())
        self.assertEqual(ship.status, Ship.SCORED)
        text = self.dm.call_args.args[1]
        self.assertEqual(self.dm.call_args.args[0], "U0ADA")
        self.assertIn(f"Your ship #{ship.pk}", text)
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
        self.assertEqual(ship.findings, [{"code": "pip_no_package", "by": "rule", "package": "sklearn"}])

    def test_scores_worse_than_a_plain_guess_and_copied_guesses_are_flagged(self):
        other = RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b")
        first = make_ship(other, status=Ship.SCORED, public_score=0.9, demo={})
        ship = self.run_ship(self.good(guess=500.0))
        self.assertIn("worse_than_guess", [f["code"] for f in ship.findings])
        Ship.objects.filter(pk=first.pk).update(demo=ship.demo)
        again = self.run_ship(self.good(guess=500.0))
        self.assertIn({"code": "same_guesses_other", "by": "rule", "others": [other.pk]}, again.findings)
        self.assertIn("same demo guesses", self.staff.call_args.args[0])
