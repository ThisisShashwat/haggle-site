"""Live predictions (trials.py): who may try, what a visitor may send, the limits, and the runner's side."""

import csv
import io
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from config import haggle
from rsvp import identity
from rsvp.models import RSVP

from . import scoring, trials
from .models import Ship, Trial
from .test_ships import AUTH, TOKEN, competition, make_key, make_ship

ON = override_settings(LIVE_PREDICTIONS=True, RUNNER_TOKEN=TOKEN)


def upload(text):
    return SimpleUploadedFile("mine.csv", text.encode(), content_type="text/csv")


MINE = "num_commits,lines_of_code,project_category\n4,100,web\n"


def mine():
    """One project of the visitor's, as the site stores it."""
    return trials.rows_from_upload(MINE.encode(), competition())


@ON
class Trials(TestCase):
    def setUp(self):
        cache.clear()
        make_key()
        self.ada = RSVP.objects.create(email="ada@example.com", hca_id="ident!ada", signed_in_at=timezone.now())
        self.ship = make_ship(self.ada, status=Ship.SCORED, repo_id=7, commit="a" * 40)

    def test_only_a_project_s_latest_scored_ship_offers_it(self):
        self.assertTrue(trials.available(self.ship))
        newer = make_ship(self.ada, status=Ship.SCORED, repo_id=7, commit="b" * 40)
        self.assertFalse(trials.available(self.ship))
        self.assertTrue(trials.available(newer))
        self.assertTrue(trials.available(make_ship(self.ada, status=Ship.SCORED, repo_id=8)))  # another project
        self.assertFalse(trials.available(make_ship(self.ada, status=Ship.FAILED, repo_id=9)))
        with override_settings(LIVE_PREDICTIONS=False):
            self.assertFalse(trials.available(newer))

    def test_the_latest_ship_goes_by_time_not_id(self):
        older = make_ship(self.ada, status=Ship.SCORED, repo_id=70, id=9_999_999_999, created=timezone.now() - timedelta(minutes=5))
        newer = make_ship(self.ada, status=Ship.SCORED, repo_id=70, id=1_000_000_000)
        self.assertEqual((trials.available(older), trials.available(newer)), (False, True))
        self.assertEqual(self.client.post(f"/ships/{newer.pk}/try/", {"csv": upload(trials.sample(competition()))}).status_code, 200)
        self.assertEqual(self.client.post(f"/ships/{older.pk}/try/", {"csv": upload(trials.sample(competition()))}).status_code, 404)

    def test_the_ship_page_offers_it_only_where_it_is_offered(self):
        self.assertContains(self.client.get(f"/ships/{self.ship.pk}/"), "Try your own project")
        with override_settings(LIVE_PREDICTIONS=False):
            self.assertNotContains(self.client.get(f"/ships/{self.ship.pk}/"), "Try your own project")

    def test_the_page_is_an_upload_with_a_sample_and_no_form_of_fields(self):
        page = self.client.get(f"/ships/{self.ship.pk}/").content.decode()
        self.assertIn('name="csv"', page)
        self.assertIn('id="tryout-sample"', page)
        self.assertIn("have a CSV yet?", page)
        self.assertIn(f'data-rows="{haggle.TRIAL_ROWS}"', page)
        self.assertNotIn("col_", page)
        self.assertNotIn("Start from", page)

    def test_the_sample_is_a_few_public_projects_that_the_upload_accepts(self):
        table = list(csv.reader(io.StringIO(trials.sample(competition()))))
        self.assertEqual(table[0], ["project_id", "num_commits", "lines_of_code", "project_category"])
        self.assertEqual(len(table) - 1, trials.SAMPLE_ROWS)
        self.assertEqual([row[0] for row in table[1:]], [row["project_id"] for row in trials.examples(competition())[:trials.SAMPLE_ROWS]])
        rows = trials.rows_from_upload(trials.sample(competition()).encode(), competition())
        self.assertEqual(len(list(csv.DictReader(io.StringIO(rows)))), trials.SAMPLE_ROWS)

    def test_an_upload_is_checked_and_tidied(self):
        rows = trials.rows_from_upload(b"num_commits,lines_of_code,project_category,extra\n3,40,game,x\n5,90,web,y\n", competition())
        table = list(csv.DictReader(io.StringIO(rows)))
        self.assertEqual([r["project_id"] for r in table], ["row-1", "row-2"])
        self.assertNotIn("extra", table[0])
        for bad, says in ((b"num_commits\n3\n", "missing"), (b"num_commits,lines_of_code,project_category\n", "no rows"),
                          (b"project_id,num_commits,lines_of_code,project_category\na,1,1,g\na,2,2,g\n", "share"),
                          (b"num_commits,lines_of_code,project_category\n" + b"1,1,g\n" * (haggle.TRIAL_ROWS + 1), "Up to")):
            with self.assertRaisesMessage(scoring.Invalid, says):
                trials.rows_from_upload(bad, competition())

    def test_a_cell_over_csv_s_size_limit_is_a_plain_message_not_a_crash(self):
        stray_quote = b'num_commits,lines_of_code,project_category\n3,40,"web\n' + b"x" * 140_000 + b"\n"  # under TRIAL_BYTES
        with self.assertRaisesMessage(scoring.Invalid, "stray quote"):
            trials.rows_from_upload(stray_quote, competition())
        answer = self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(stray_quote.decode())})
        self.assertEqual(answer.status_code, 400)

    def test_an_upload_keeps_quoted_commas_quotes_and_newlines(self):
        rows = trials.rows_from_upload(b'num_commits,lines_of_code,project_category\n3,40,"a, ""b""\nc"\n', competition())
        self.assertEqual(list(csv.DictReader(io.StringIO(rows)))[0]["project_category"], 'a, "b"\nc')

    def test_a_visitor_starts_a_try_and_polls_it(self):
        answer = self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(MINE)}).json()
        self.assertEqual(self.client.get(answer["url"]).json()["status"], "queued")
        answer = self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload("num_commits\n3\n")})
        self.assertEqual(answer.status_code, 400)
        self.assertIn("missing", answer.json()["error"])

    def test_the_sample_can_be_tried_as_it_is(self):
        answer = self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(trials.sample(competition()))}).json()
        self.assertEqual(self.client.get(answer["url"]).json()["status"], "queued")
        self.assertEqual(len(list(csv.DictReader(io.StringIO(Trial.objects.get().rows)))), trials.SAMPLE_ROWS)

    def test_a_try_needs_a_file(self):
        answer = self.client.post(f"/ships/{self.ship.pk}/try/", {"col_num_commits": "4"})
        self.assertEqual((answer.status_code, answer.json()["error"]), (400, "Choose a CSV first."))
        self.assertEqual(Trial.objects.count(), 0)

    def test_tries_are_capped_per_visitor_and_per_day(self):
        for _ in range(10):
            self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(MINE)})
        self.assertEqual(self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(MINE)}).status_code, 429)
        cache.clear()
        with mock.patch.object(haggle, "TRIALS_PER_DAY", Trial.objects.count()):
            answer = self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(MINE)})
        self.assertEqual(answer.status_code, 400)
        self.assertIn("busy today", answer.json()["error"])

    def try_as(self, rsvp=None, ip="203.0.113.5"):
        """One try from a fresh browser at `ip`, signed in as `rsvp` if given."""
        self.client.logout()
        if rsvp:
            session = self.client.session
            session[identity.KEY] = rsvp.pk
            session.save()
        return self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(MINE)}, REMOTE_ADDR=ip)

    def test_a_signed_in_person_s_limit_follows_them_not_their_address(self):
        for n in range(10):
            self.assertEqual(self.try_as(self.ada, ip=f"198.51.100.{n}").status_code, 200)
        self.assertEqual(self.try_as(self.ada, ip="198.51.100.99").status_code, 429)  # a new address doesn't help
        bo = RSVP.objects.create(email="bo@example.com", hca_id="ident!bo", signed_in_at=timezone.now())
        self.assertEqual(self.try_as(bo, ip="198.51.100.1").status_code, 200)  # nor does sharing one hurt
        cache.clear()
        with mock.patch.object(haggle, "TRIALS_PER_PERSON", 10):
            answer = self.try_as(self.ada)
        self.assertIn("10 tries today", answer.json()["error"])

    def test_visitors_not_signed_in_share_half_the_day_s_tries(self):
        with mock.patch.object(haggle, "TRIALS_PER_DAY", 6):
            for n in range(3):
                self.assertEqual(self.try_as(ip=f"198.51.100.{n}").status_code, 200)
            answer = self.try_as(ip="198.51.100.50")
            self.assertEqual(answer.status_code, 400)
            self.assertIn("Sign in to try", answer.json()["error"])
            self.assertEqual(self.try_as(self.ada).status_code, 200)  # the other half is for people signed in
        self.assertEqual([t.rsvp_id for t in Trial.objects.order_by("created")], [None, None, None, self.ada.pk])

    def test_no_try_on_a_ship_that_doesn_t_offer_it(self):
        make_ship(self.ada, status=Ship.SCORED, repo_id=7)
        self.assertEqual(self.client.post(f"/ships/{self.ship.pk}/try/", {"csv": upload(MINE)}).status_code, 404)

    def test_a_try_nobody_picks_up_fails_in_time(self):
        trial = trials.start(self.ship, mine())
        Trial.objects.filter(pk=trial.pk).update(created=timezone.now() - timedelta(minutes=haggle.TRIAL_WAIT_MINUTES + 1))
        self.assertEqual(trials.status(trial)["status"], "failed")

    def run_one(self, report):
        """Claim a try through the runner API and report on it."""
        trial = trials.start(self.ship, mine())
        job = self.client.post("/runner/trials/claim/", "{}", content_type="application/json", **AUTH).json()
        self.assertEqual((job["id"], job["commit"], job["run_seconds"]), (trial.pk, "a" * 40, haggle.TRIAL_SECONDS))
        self.assertIn("row-1", job["rows"])
        answer = self.client.post("/runner/trials/result/", {"id": trial.pk} | report, content_type="application/json", **AUTH).json()
        trial.refresh_from_db()
        return trial, answer

    def test_the_runner_s_guesses_reach_the_visitor(self):
        trial, answer = self.run_one({"predictions": "project_id,hours_spent\nrow-1,12.345\n"})
        self.assertEqual((trial.status, trial.guesses, answer["delete"]), ("done", [["row-1", 12.35]], []))

    def test_a_failure_says_why_in_our_words(self):
        trial, _ = self.run_one({"error": "crashed", "detail": "KeyError on line 4 of predict.py"})
        self.assertEqual(trial.status, "failed")
        self.assertIn("crashed on your rows. KeyError on line 4", trial.error)
        trial, _ = self.run_one({"error": "install_failed"})
        self.assertEqual(trial.error, trials.ERRORS["setup"])
        trial, _ = self.run_one({"predictions": "project_id,hours_spent\nsomeone-else,3\n"})
        self.assertEqual(trial.status, "failed")

    def test_a_project_keeps_one_snapshot(self):
        older = make_ship(self.ada, status=Ship.SCORED, repo_id=7, snapshot_id="snap_older000001")
        Ship.objects.filter(pk=older.pk).update(created=self.ship.created - timedelta(days=1))
        _, answer = self.run_one({"snapshot_id": "snap_newer0000001", "predictions": "project_id,hours_spent\nrow-1,2\n"})
        self.assertEqual(answer["delete"], ["snap_older000001"])
        self.ship.refresh_from_db()
        older.refresh_from_db()
        self.assertEqual((self.ship.snapshot_id, older.snapshot_id), ("snap_newer0000001", ""))

    def test_a_broken_try_drops_the_snapshot_so_the_next_makes_a_fresh_one(self):
        Ship.objects.filter(pk=self.ship.pk).update(snapshot_id="snap_maybebroken01")
        _, answer = self.run_one({"error": "runner_error"})
        self.assertEqual(answer["delete"], ["snap_maybebroken01"])
        self.ship.refresh_from_db()
        self.assertEqual(self.ship.snapshot_id, "")

    def test_a_late_report_changes_nothing_and_its_new_snapshot_is_deleted(self):
        trial = trials.start(self.ship, mine())
        self.client.post("/runner/trials/claim/", "{}", content_type="application/json", **AUTH)
        Trial.objects.filter(pk=trial.pk).update(status=Trial.FAILED, error=trials.ERRORS["runner_error"])  # it waited too long
        report = {"id": trial.pk, "snapshot_id": "snap_toolate00001", "predictions": "project_id,hours_spent\nrow-1,2\n"}
        answer = self.client.post("/runner/trials/result/", report, content_type="application/json", **AUTH)
        self.assertEqual(answer.json(), {"delete": ["snap_toolate00001"]})
        trial.refresh_from_db()
        self.ship.refresh_from_db()
        self.assertEqual((trial.status, trial.guesses, self.ship.snapshot_id), (Trial.FAILED, [], ""))
        Ship.objects.filter(pk=self.ship.pk).update(snapshot_id="snap_toolate00001")  # never one a ship holds
        answer = self.client.post("/runner/trials/result/", report, content_type="application/json", **AUTH)
        self.assertEqual(answer.json(), {"delete": []})

    def test_two_finishes_can_t_both_keep_their_snapshot(self):
        """The ship's row is locked and read again, so the second finish sees the first one's snapshot and deletes it."""
        trial = trials.start(self.ship, mine())
        trials.claim()
        trial = Trial.objects.select_related("ship").get(pk=trial.pk)  # the ship as the view read it
        Ship.objects.filter(pk=self.ship.pk).update(snapshot_id="snap_firstfinish1")  # another try finished meanwhile
        report = {"id": trial.pk, "snapshot_id": "snap_secondfinish", "predictions": "project_id,hours_spent\nrow-1,2\n"}
        with mock.patch.object(Ship.objects, "select_for_update", wraps=Ship.objects.select_for_update) as lock:
            delete = trials.finish(trial, report, competition())
        lock.assert_called_once_with()
        self.assertEqual(delete, ["snap_firstfinish1"])
        self.ship.refresh_from_db()
        self.assertEqual(self.ship.snapshot_id, "snap_secondfinish")

    def test_the_runner_api_needs_the_token(self):
        self.assertEqual(self.client.post("/runner/trials/claim/", "{}", content_type="application/json").status_code, 404)
