"""Ships end to end, without Docker: the form, the queue, the runner API, scoring, boards and the playable page."""

import csv
import dataclasses
import gzip
import io
import json
import math
import random
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from config import haggle
from rsvp import identity
from rsvp.models import RSVP

from . import catalog, keys, scoring, ships, testing
from .models import AnswerKey, Ship

TOKEN = "test-runner-token"
AUTH = {"HTTP_AUTHORIZATION": f"Bearer {TOKEN}"}
PNG = testing.image("PNG")
COLUMNS = ["project_id", "num_commits", "lines_of_code", "project_category", "hours_spent", "log_hours", "hours_bucket"]


def table(rows):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([COLUMNS] + rows)
    return out.getvalue()


def project(i, hours):
    return [f"p{i:03d}", str(i), str(i * 10), "game", str(hours), str(math.log(hours)), "<10"]


HIDDEN = table([project(i, 1 + i % 40) for i in range(100)])
DEMO = table([project(i, 2 + i) for i in range(500, 510)])


def week_around_now():
    now = timezone.now()
    return ((now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M"), (now + timedelta(days=1)).strftime("%Y-%m-%d %H:%M"))


def week_over():
    now = timezone.now()
    return ((now - timedelta(days=8)).strftime("%Y-%m-%d %H:%M"), (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M"))


def competition():
    return catalog.get("hour-detective")


def make_key():
    built = scoring.build_key(HIDDEN, DEMO, competition(), 30, rng=random.Random(1))
    key = keys.fill(AnswerKey(competition="hour-detective"), built)
    key.save()
    return key


def make_ship(rsvp, **fields):
    """A shipped ship (queued unless told otherwise), numbered like go() would; a draft has no number."""
    fields = {"competition": "hour-detective", "rsvp": rsvp, "repo_url": "https://github.com/a/b", "description": "x" * 30,
              "screenshot": PNG, "screenshot_type": "image/png", "hackatime_project": "hd"} | fields
    if fields.get("status") != Ship.DRAFT and "number" not in fields:
        fields["number"] = ships.next_number(rsvp, catalog.get(fields["competition"]))
    return Ship.objects.create(**fields)


def predictions(guess=lambda project_id: 5.0, drop=0, extra_column=False, rows=HIDDEN):
    """A predictions.csv for the hidden rows (or, with rows=DEMO, the demo run)."""
    ids = [r[0] for r in csv.reader(io.StringIO(rows))][1:]
    header = "project_id,hours_spent" + (",x" if extra_column else "")
    rows = [f"{i},{guess(i)}" + (",1" if extra_column else "") for i in ids[drop:]]
    return "\n".join([header] + rows) + "\n"


class Scoring(TestCase):
    def test_key_splits_public_rows_and_hides_labels(self):
        built = scoring.build_key(HIDDEN, DEMO, competition(), 30, rng=random.Random(1))
        answers = scoring.read_answers(built["answers"])
        self.assertEqual(len(answers), 100)
        self.assertEqual(sum(public for _, public in answers.values()), 30)
        header = built["features"].splitlines()[0].split(",")
        self.assertEqual(header, ["project_id", "num_commits", "lines_of_code", "project_category"])
        self.assertEqual(len(built["features"].splitlines()), 101)  # header and the 100 hidden rows, no demo rows
        self.assertEqual(built["demo_features"].splitlines()[0].split(","), header)
        self.assertEqual(len(built["demo_features"].splitlines()), 11)
        self.assertNotIn("hours", built["features"] + built["demo_features"])

    def test_a_new_upload_keeps_each_surviving_row_in_its_part(self):
        first = scoring.read_answers(scoring.build_key(HIDDEN, DEMO, competition(), 30)["answers"])
        previous = {project: public for project, (_, public) in first.items()}
        again = scoring.read_answers(scoring.build_key(HIDDEN, DEMO, competition(), 30, previous=previous)["answers"])
        self.assertEqual({p: public for p, (_, public) in again.items()}, previous)

    def test_both_parts_need_a_row(self):
        with self.assertRaisesMessage(scoring.Invalid, "at least one row each"):
            scoring.build_key(table([project(1, 3)]), DEMO, competition(), 30)

    def test_key_rejects_bad_uploads(self):
        for hidden, demo, problem in (
            (HIDDEN.replace("hours_spent", "hours"), DEMO, "no hours_spent column"),
            (HIDDEN, HIDDEN, "appear once"),
            (HIDDEN.replace("p001,1,10,game,2", "p001,1,10,game,-2"), DEMO, "0 or more"),
            (HIDDEN, table([]).replace("num_commits,", ""), "lacks columns"),
        ):
            with self.subTest(problem), self.assertRaisesMessage(scoring.Invalid, problem):
                scoring.build_key(hidden, demo, competition(), 30)

    def test_predictions_are_checked(self):
        ids = {f"p{i:03d}" for i in range(100)}
        self.assertEqual(len(scoring.read_predictions(predictions().encode(), ids, "project_id", "hours_spent")), 100)
        for text, problem in (
            (predictions(extra_column=True), "exactly two columns"),
            (predictions(drop=3), "has 97 rows but needs 100"),
            (predictions(drop=99), "has 1 row but needs 100"),
            (predictions().replace("p004,", "zzz,"), "don't match test.csv"),
            (predictions(lambda i: -1), "0 or more"),
            (predictions(lambda i: "nan"), "0 or more"),
            ("", "is empty"),
        ):
            with self.subTest(problem), self.assertRaisesMessage(scoring.Invalid, problem):
                scoring.read_predictions(text.encode(), ids, "project_id", "hours_spent")
        with self.assertRaisesMessage(scoring.Invalid, "bigger than"):
            scoring.read_predictions(b"x" * (scoring.MAX_PREDICTION_BYTES + 1), ids, "project_id", "hours_spent")

    def test_not_utf8_has_one_wording(self):
        with self.assertRaises(scoring.Invalid) as raised:
            scoring.read_predictions(b"\xff\xfe\x00", {"p1"}, "project_id", "hours_spent")
        self.assertEqual(str(raised.exception), ships.MESSAGES["not_text"])

    def test_rmsle(self):
        self.assertAlmostEqual(scoring.rmsle([(9, 9)]), 0)
        self.assertAlmostEqual(scoring.rmsle([(math.e - 1, 0)]), 1)


@override_settings(RUNNER_TOKEN=TOKEN)
class ShipFlow(TestCase):
    def setUp(self):
        self.week = mock.patch.object(haggle, "WEEK_1", week_around_now())
        self.week.start()
        self.addCleanup(self.week.stop)
        self.rsvp = RSVP.objects.create(hackatime_connected_at=timezone.now(), display_name="Ada", email="a@example.com", name="Ada Lovelace", hca_id="ident!a", slack_id="U0ADA", signed_in_at=timezone.now())
        cache.clear()
        testing.offline(self)  # pressing Ship reads GitHub and Hackatime: answered by fakes here

    def sign_in(self, rsvp=None):
        session = self.client.session
        session[identity.KEY] = (rsvp or self.rsvp).pk
        session["me"] = {"name": "Ada", "number": 1}
        session.save()

    def form(self, **changes):
        data = {"repo_url": "https://github.com/ada/hour-detective", "description": "A gradient boosted model on log hours, tuned with five fold cross validation and a few extra features.",
                "screenshot": SimpleUploadedFile("shot.png", PNG, "image/png"), "hackatime_project": "hour-detective", "lapse": ""}
        return data | changes

    def post_result(self, body):
        return self.client.post("/runner/result/", json.dumps(body), content_type="application/json", **AUTH)

    # The Ship tab ------------------------------------------------------------------------------

    def test_strangers_are_asked_to_join(self):
        page = self.client.get("/competitions/hour-detective/submit/")
        self.assertContains(page, "Join haggle to ship.")
        self.assertContains(page, "<fieldset disabled")
        self.client.post("/competitions/hour-detective/submit/", self.form())
        self.assertFalse(Ship.objects.exists())

    def test_ship_is_queued(self):
        self.sign_in()
        response = self.client.post("/competitions/hour-detective/submit/", self.form(repo_url="https://github.com/ada/hour-detective.git/"))
        ship = Ship.objects.get()
        self.assertRedirects(response, f"/ships/{ship.pk}/")
        self.assertEqual((ship.status, ship.repo_url, ship.screenshot_type), (Ship.QUEUED, "https://github.com/ada/hour-detective", "image/webp"))
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "In the queue.")

    def test_the_ship_form_never_asks_for_a_name(self):
        self.sign_in()
        page = self.client.get("/competitions/hour-detective/submit/")
        self.assertNotContains(page, 'name="display_name"')
        self.assertNotContains(page, "Your name on the leaderboard")
        self.client.post("/competitions/hour-detective/submit/", self.form(display_name="Someone Else"))
        self.rsvp.refresh_from_db()
        self.assertEqual(self.rsvp.display_name, "Ada")  # a name sent with a ship is ignored
        self.assertTrue(Ship.objects.exists())

    def test_shipping_needs_a_leaderboard_name(self):
        self.sign_in()
        RSVP.objects.filter(pk=self.rsvp.pk).update(display_name="")
        page = self.client.get("/competitions/hour-detective/submit/")
        self.assertContains(page, "Pick your name on the leaderboard to ship.")
        self.assertContains(page, 'href="/name/?next=/competitions/hour-detective/submit/"')
        self.assertNotContains(page, "Connect Hackatime")
        self.client.post("/competitions/hour-detective/submit/", self.form())
        self.assertFalse(Ship.objects.exists())

    def test_bad_fields_are_refused(self):
        self.sign_in()
        for field, value, problem in (
            ("repo_url", "https://gitlab.com/ada/x", "public GitHub repo"),
            ("repo_url", "https://github.com/ada/x/tree/main", "public GitHub repo"),
            ("screenshot", SimpleUploadedFile("x.png", b"<html><script>alert(1)</script>", "image/png"), "PNG, JPEG or WebP"),
            ("lapse", "javascript:alert(1)", "Each link must be a Lapse timelapse"),
            ("lapse", "https://youtube.com/watch?v=lapse", "Each link must be a Lapse timelapse"),
            ("lapse", "\n".join(f"https://lapse.hackclub.com/timelapse/t{n}" for n in range(21)), "Up to 20 links."),
        ):
            with self.subTest(field):
                response = self.client.post("/competitions/hour-detective/submit/", self.form(**{field: value}))
                self.assertContains(response, problem)
        self.assertFalse(Ship.objects.exists())

    def test_an_animated_screenshot_is_refused_and_a_still_webp_is_not(self):
        self.sign_in()
        frames = {"save_all": True, "append_images": [Image.new("RGB", (4, 3), "black")]}
        apng, animated_webp = testing.image("PNG", **frames), testing.image("WEBP", **frames)
        for name, data, kind in (("a.png", apng, "image/png"), ("a.webp", animated_webp, "image/webp")):
            with self.subTest(name):
                response = self.client.post("/competitions/hour-detective/submit/", self.form(screenshot=SimpleUploadedFile(name, data, kind)))
                self.assertContains(response, "Use a still screenshot, not an animation.")
        self.assertFalse(Ship.objects.exists())
        self.client.post("/competitions/hour-detective/submit/", self.form(screenshot=SimpleUploadedFile("a.webp", testing.image("WEBP"), "image/webp")))
        self.assertEqual(Ship.objects.get().screenshot_type, "image/webp")

    def test_lapse_links_are_kept_once_each_in_order(self):
        self.sign_in()
        a, b = "https://lapse.hackclub.com/timelapse/a", "https://lapse.hackclub.com/timelapse/b-2?t=4"
        self.client.post("/competitions/hour-detective/submit/", self.form(lapse=f" {a}\r\n\r\n{b}\n{a} "))
        self.assertEqual(Ship.objects.get().lapse, f"{a}\n{b}")

    def test_one_ship_in_flight_and_five_a_day(self):
        self.sign_in()
        make_ship(self.rsvp)
        self.assertContains(self.client.get("/competitions/hour-detective/submit/"), "still being scored")
        Ship.objects.update(status=Ship.SCORED)
        for _ in range(4):
            make_ship(self.rsvp, status=Ship.FAILED)
        self.assertContains(self.client.get("/competitions/hour-detective/submit/"), "That&#x27;s your 5 ships for today.")
        Ship.objects.filter(status=Ship.FAILED).first().delete()
        self.assertContains(self.client.get("/competitions/hour-detective/submit/"), "1 of 5 ships left today.")
        make_ship(self.rsvp, status=Ship.FAILED, error_code="runner_error")  # even our failures count: no free reruns
        self.assertContains(self.client.get("/competitions/hour-detective/submit/"), "That&#x27;s your 5 ships for today.")

    def test_closed_week_takes_no_ships(self):
        self.sign_in()
        with mock.patch.object(haggle, "WEEK_1", week_over()):
            self.client.post("/competitions/hour-detective/submit/", self.form())
            self.assertContains(self.client.get("/competitions/hour-detective/submit/"), "Shipping is closed for this week.")
            self.assertEqual(ships.why_not(self.rsvp, competition()), "Shipping is closed for this week.")  # the tab and the buttons agree
        self.assertFalse(Ship.objects.exists())

    # The runner API ----------------------------------------------------------------------------

    def test_runner_api_hides_without_the_token(self):
        make_key()
        make_ship(self.rsvp)
        for headers in ({}, {"HTTP_AUTHORIZATION": "Bearer wrong"}, {"HTTP_AUTHORIZATION": TOKEN}):
            self.assertEqual(self.client.post("/runner/claim/", **headers).status_code, 404)
            self.assertEqual(self.client.get("/runner/data/hour-detective/test.csv", **headers).status_code, 404)
        with override_settings(RUNNER_TOKEN=""):
            self.assertEqual(self.client.post("/runner/claim/", HTTP_AUTHORIZATION="Bearer ").status_code, 404)
        self.assertEqual(Ship.objects.get().status, Ship.QUEUED)

    def test_claim_waits_for_hidden_rows_then_hands_out_one_ship(self):
        ship = make_ship(self.rsvp)
        self.assertEqual(self.client.post("/runner/claim/", **AUTH).status_code, 204)  # no answer key yet
        make_key()
        job = self.client.post("/runner/claim/", json.dumps({"worker": "w1"}), content_type="application/json", **AUTH).json()
        self.assertEqual((job["id"], job["repo_url"]), (ship.pk, ship.repo_url))
        self.assertTrue(job["train_url"].endswith("/train.csv"))
        self.assertEqual(job["run_seconds"], haggle.RUN_MINUTES * 60)
        ship.refresh_from_db()
        self.assertEqual((ship.status, ship.worker, ship.attempts), (Ship.RUNNING, "w1", 1))
        self.assertEqual(self.client.post("/runner/claim/", **AUTH).status_code, 204)  # nothing else queued

    def test_test_data_has_no_answers(self):
        make_key()
        data = self.client.get("/runner/data/hour-detective/test.csv", **AUTH).content.decode()
        self.assertEqual(data.splitlines()[0], "project_id,num_commits,lines_of_code,project_category")
        self.assertEqual(len(data.splitlines()), 101)  # the hidden rows only
        demo = self.client.get("/runner/data/hour-detective/demo.csv", **AUTH).content.decode()
        self.assertEqual(demo.splitlines()[0], data.splitlines()[0])
        self.assertEqual(sorted(line.split(",")[0] for line in demo.splitlines()[1:]), [f"p{i}" for i in range(500, 510)])
        self.assertEqual(self.client.get("/runner/data/hour-detective/demo.csv").status_code, 404)

    def test_good_predictions_are_scored(self):
        make_key()
        ship = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1)
        response = self.post_result({"id": ship.pk, "commit": "a" * 40, "seconds": 3.2, "predictions": predictions(),
                                     "demo_predictions": predictions(lambda i: 7.25, rows=DEMO), "log": "secret row 1"})
        self.assertEqual(response.json(), {"status": "scored"})
        ship.refresh_from_db()
        self.assertEqual(ship.status, Ship.SCORED)
        self.assertGreater(ship.public_score, 0)
        self.assertGreater(ship.private_score, 0)
        self.assertEqual(len(ship.demo), 10)
        self.assertEqual(set(ship.demo.values()), {7.25})  # from the demo run, never from the hidden run
        self.assertEqual(ship.commit, "a" * 40)
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "Can you beat this model?")
        self.assertContains(page, '"truth": 502.0')
        self.assertNotContains(page, "secret row 1")  # predict.py's output is staff only
        self.assertContains(page, f"{ship.public_score:.4f}")
        self.assertNotContains(page, f"{ship.private_score:.4f}")  # the final score waits for the close
        self.assertContains(page, "Lower is better.")

    def test_the_ship_page_follows_the_metric_direction(self):
        ship = make_ship(self.rsvp, status=Ship.SCORED, public_score=0.8)
        higher = dataclasses.replace(competition(), metric=catalog.Metric("Accuracy", True, 0.5, 0.9))
        with mock.patch.object(catalog, "get", return_value=higher):
            page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "Higher is better.")
        self.assertNotContains(page, "Lower is better.")

    def test_bad_predictions_fail_with_a_reason(self):
        make_key()
        ship = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1)
        self.post_result({"id": ship.pk, "predictions": predictions(drop=1), "demo_predictions": predictions(rows=DEMO)})
        ship.refresh_from_db()
        self.assertEqual((ship.status, ship.error_code), (Ship.FAILED, "bad_predictions"))
        self.assertIn("wrong number of rows", ship.error)  # no counts from the hidden run
        ship = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1)
        self.post_result({"id": ship.pk, "predictions": predictions(), "demo_predictions": predictions(rows=HIDDEN), "commit": "<b>x</b>"})
        ship.refresh_from_db()
        self.assertEqual((ship.status, ship.commit), (Ship.FAILED, ""))
        self.assertIn("On the 20 public projects: predictions.csv has 100 rows but needs 10", ship.error)  # counts are fine here

    def test_crash_detail_is_kept_only_when_it_has_the_safe_shape(self):
        make_key()
        for detail, shown in (("KeyError on line 12 of predict.py", "(KeyError on line 12 of predict.py)"),
                              ("p001 has 37 commits and 4,000 lines", None)):
            ship = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1)
            self.post_result({"id": ship.pk, "error": "crashed", "detail": detail})
            ship.refresh_from_db()
            self.assertEqual(ship.status, Ship.FAILED)
            if shown:
                self.assertIn(shown, ship.error)
            else:
                self.assertNotIn("p001", ship.error)

    def test_failures_show_only_to_the_owner(self):
        make_key()
        ship = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1)
        self.post_result({"id": ship.pk, "error": "install_failed", "install_log": "ERROR: No matching distribution for tensorflaw"})
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "This ship didn't run.")
        self.assertNotContains(self.client.get(f"/ships/{ship.pk}/"), "tensorflaw")
        self.sign_in()
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "pip couldn&#x27;t install")
        self.assertContains(page, "tensorflaw")

    def test_unknown_codes_and_our_failures(self):
        make_key()
        ship = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1)
        self.post_result({"id": ship.pk, "error": "runner_error"})
        ship.refresh_from_db()
        self.assertEqual(ship.status, Ship.QUEUED)  # back in the queue
        ship.status, ship.attempts = Ship.RUNNING, ships.MAX_ATTEMPTS
        ship.save()
        self.post_result({"id": ship.pk, "error": "<script>made up</script>"})
        ship.refresh_from_db()
        self.assertEqual((ship.status, ship.error_code), (Ship.FAILED, "runner_error"))
        self.assertEqual(self.post_result({"id": ship.pk}).status_code, 404)  # not running any more
        self.assertEqual(self.post_result({"id": "1 OR 1=1"}).status_code, 404)

    def test_stuck_ships_go_back_or_give_up(self):
        old = timezone.now() - timedelta(minutes=haggle.STUCK_MINUTES + 1)
        retry = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1, claimed_at=old)
        give_up = make_ship(self.rsvp, status=Ship.RUNNING, attempts=ships.MAX_ATTEMPTS, claimed_at=old)
        fresh = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1, claimed_at=timezone.now())
        ships.requeue_stuck()
        statuses = {s.pk: s.status for s in Ship.objects.all()}
        self.assertEqual(statuses, {retry.pk: Ship.QUEUED, give_up.pk: Ship.FAILED, fresh.pk: Ship.RUNNING})

    def test_screenshot_is_served_as_an_image_only(self):
        ship = make_ship(self.rsvp)
        response = self.client.get(f"/ships/{ship.pk}/screenshot/")
        self.assertEqual((response["Content-Type"], response.content), ("image/png", PNG))
        self.assertEqual(response["Content-Security-Policy"], "default-src 'none'")

    def test_repo_and_description_stay_with_the_owner_until_the_week_closes(self):
        ship = make_ship(self.rsvp, status=Ship.SCORED, public_score=0.7, repo_url="https://github.com/ada/secret-sauce",
                         description="Gradient boosting on commit gaps", changes="Added a lines-per-commit feature")
        hidden = ("secret-sauce", "Gradient boosting", "lines-per-commit", f"/ships/{ship.pk}/screenshot/")
        visitor = self.client.get(f"/ships/{ship.pk}/")
        for text in hidden:
            self.assertNotContains(visitor, text)
        self.assertContains(visitor, "The repo and description show here after")
        self.sign_in()
        mine = self.client.get(f"/ships/{ship.pk}/")
        for text in hidden:
            self.assertContains(mine, text)
        self.assertContains(mine, "Only you can see this until")
        self.client.logout()
        with mock.patch.object(haggle, "WEEK_1", week_over()):
            closed = self.client.get(f"/ships/{ship.pk}/")
        for text in hidden:
            self.assertContains(closed, text)
        self.assertNotContains(closed, "Only you can see this")

    # Boards ------------------------------------------------------------------------------------

    def test_board_shows_each_persons_best_ship_and_ties_go_earlier(self):
        bob = RSVP.objects.create(hackatime_connected_at=timezone.now(), display_name="Bob", email="b@example.com", name="Bob Builder", hca_id="ident!b", signed_in_at=timezone.now())
        make_ship(self.rsvp, status=Ship.SCORED, public_score=0.70, private_score=0.60)
        best = make_ship(self.rsvp, status=Ship.SCORED, public_score=0.65, private_score=0.75)
        make_ship(bob, status=Ship.SCORED, public_score=0.65, private_score=0.62)
        make_ship(bob, status=Ship.FAILED)
        entries = ships_board("public")
        self.assertEqual([(e.handle, e.score, e.entries) for e in entries], [("Ada", 0.65, 2), ("Bob", 0.65, 1)])
        self.assertEqual(entries[0].ship_id, best.pk)
        final = ships_board("private")  # the same best-live ships, ranked by their final scores
        self.assertEqual([(e.handle, e.score, e.delta) for e in final], [("Bob", 0.62, 1), ("Ada", 0.75, -1)])
        board = self.client.get("/competitions/hour-detective/leaderboard/")
        self.assertContains(board, f'href="/ships/{best.pk}/"')
        self.assertNotContains(board, "0.7500")


def ships_board(board):
    from .leaderboard import standings

    return standings(competition(), board)


class Keys(TestCase):
    def test_demo_rows_spread_over_hours_and_skip_hidden_ones(self):
        train = table([project(i, 1 + i) for i in range(200)])
        demo = scoring.read_demo(scoring.pick_demo(train, competition(), count=5, skip={"p000"}))
        self.assertEqual([r["project_id"] for r in demo], ["p001", "p051", "p100", "p149", "p199"])

    def test_practice_key_from_train_csv(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        train = table([project(i, 1 + i % 50) for i in range(300)])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "train.csv"
            path.write_text(train, encoding="utf-8")
            with self.assertRaisesMessage(Exception, "--practice puts public answers"):
                call_command("answer_key", "hour-detective", "--train", str(path), "--practice", "100")  # tests run with debug off
            call_command("answer_key", "hour-detective", "--train", str(path), "--practice", "100", "--not-live", stdout=io.StringIO())
        key = AnswerKey.objects.get()
        self.assertEqual((key.hidden_rows, key.demo_rows), (100, 20))
        hidden = set(scoring.read_answers(key.answers_csv()))
        self.assertFalse(hidden & {r["project_id"] for r in scoring.read_demo(key.demo_csv())})

    def test_admin_upload_form_builds_and_stores_a_key(self):
        from .admin import AnswerKeyAdmin, AnswerKeyForm

        train = table([project(i, 1 + i % 50) for i in range(300, 400)])
        files = {"hidden_file": SimpleUploadedFile("hidden.csv", HIDDEN.encode()), "train_file": SimpleUploadedFile("train.csv", train.encode())}
        form = AnswerKeyForm({"competition": "hour-detective"}, files)
        self.assertTrue(form.is_valid(), form.errors)
        key = form.save(commit=False)
        AnswerKeyAdmin(AnswerKey, None).save_model(None, key, form, change=False)
        key.refresh_from_db()
        self.assertEqual((key.hidden_rows, key.demo_rows), (100, 20))
        broken = AnswerKeyForm({"competition": "hour-detective"}, {"hidden_file": SimpleUploadedFile("h.csv", b"project_id\np1\n"),
                                                                    "train_file": SimpleUploadedFile("t.csv", train.encode())})
        self.assertFalse(broken.is_valid())
        self.assertIn("no hours_spent column", str(broken.errors))


@override_settings(RUNNER_TOKEN=TOKEN)
class ReviewFixes(TestCase):
    """Regression tests for the independent security review of 2026-11-22."""

    def setUp(self):
        self.week = mock.patch.object(haggle, "WEEK_1", week_around_now())
        self.week.start()
        self.addCleanup(self.week.stop)
        self.victim = RSVP.objects.create(email="victim@example.com", name="Vic Tim", hca_id="ident!v", signed_in_at=timezone.now())
        cache.clear()
        testing.offline(self)

    def test_typing_someones_email_does_not_make_you_them(self):
        from django.http import HttpResponseRedirect

        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=HttpResponseRedirect("/signin")):
            self.client.post("/rsvp/", {"email": "victim@example.com"})
        self.assertNotIn(identity.KEY, self.client.session)
        self.assertContains(self.client.get("/competitions/hour-detective/submit/"), "Join haggle to ship.")
        self.assertRedirects(self.client.get("/rsvp/done/"), "/#rsvp", fetch_redirect_response=False)

    def test_a_retry_runs_the_commit_the_first_attempt_cloned(self):
        make_key()
        ship = make_ship(self.victim, commit="b" * 40)
        job = self.client.post("/runner/claim/", **AUTH).json()
        self.assertEqual((job["commit"], job["demo_path"], job["test_path"]),
                         ("b" * 40, "/runner/data/hour-detective/demo.csv", "/runner/data/hour-detective/test.csv"))
        self.assertEqual(ship.pk, job["id"])

    def test_runner_errors_after_three_attempts_fail_the_ship(self):
        make_key()
        ship = make_ship(self.victim, status=Ship.RUNNING, attempts=ships.MAX_ATTEMPTS)
        self.client.post("/runner/result/", json.dumps({"id": ship.pk, "error": "runner_error"}), content_type="application/json", **AUTH)
        ship.refresh_from_db()
        self.assertEqual((ship.status, ship.error_code), (Ship.FAILED, "runner_error"))

    def test_sessions_from_before_the_key_change_are_signed_out(self):
        session = self.client.session
        session["rsvp"], session["me"] = self.victim.pk, {"name": "Vic", "number": 1}  # the old key, maybe planted
        session.save()
        page = self.client.get("/competitions/hour-detective/submit/")
        self.assertContains(page, "Join haggle to ship.")
        self.assertNotContains(page, "Log out")

    def test_a_typed_email_joins_a_sign_in_only_if_it_is_yours(self):
        from django.http import HttpResponseRedirect

        stranger = RSVP.objects.create(email="never@example.com")  # RSVPed, never signed in
        mallory = {"sub": "ident!m", "name": "Mal Lory", "email": "mal@example.com", "slack_id": ""}
        with mock.patch("rsvp.hackclub.redirect_to_signin", return_value=HttpResponseRedirect("/signin")):
            self.client.post("/rsvp/", {"email": "never@example.com"})
        with mock.patch("rsvp.hackclub.finish_signin", return_value=mallory):
            self.client.get("/auth/callback/?code=x&state=y")
        stranger.refresh_from_db()
        self.assertIsNone(stranger.hca_id)
        self.assertEqual(RSVP.objects.get(hca_id="ident!m").email, "mal@example.com")

    def test_hidden_run_errors_carry_no_counts_and_failures_clear_old_scores(self):
        make_key()
        ship = make_ship(self.victim, status=Ship.RUNNING, attempts=1)
        body = {"id": ship.pk, "predictions": predictions(drop=7), "demo_predictions": predictions(rows=DEMO), "log": "a\x00b"}
        self.client.post("/runner/result/", json.dumps(body), content_type="application/json", **AUTH)
        ship.refresh_from_db()
        self.assertEqual(ship.error, "On the hidden projects: predictions.csv has the wrong number of rows, one for every project in test.csv.")
        self.assertEqual(ship.log, "ab")
        ship.status, ship.attempts = Ship.RUNNING, 1
        ship.predictions, ship.public_score = gzip.compress(predictions().encode()), 0.5
        ship.save()
        self.client.post("/runner/result/", json.dumps({"id": ship.pk, "error": "crashed", "run": "hidden"}),
                         content_type="application/json", **AUTH)
        ship.refresh_from_db()
        self.assertEqual((ship.predictions, ship.public_score), (b"", None))
        self.assertTrue(ship.error.startswith("On the hidden projects: predict.py stopped with an error."))
        self.assertEqual(self.client.post("/runner/claim/", HTTP_AUTHORIZATION="Bearer töken").status_code, 404)

    def test_invite_only_shipping_on_test_servers(self):
        session = self.client.session
        session[identity.KEY], session["me"] = self.victim.pk, {"name": "Vic", "number": 1}
        session.save()
        with override_settings(SHIP_ONLY={"U0SOMEONE"}):
            self.assertContains(self.client.get("/competitions/hour-detective/submit/"), "Shipping is invite-only on this test site.")
        with override_settings(SHIP_ONLY={"victim@example.com"}):
            self.assertNotContains(self.client.get("/competitions/hour-detective/submit/"), "invite-only")


class RandomIds(TestCase):
    """Ship ids are random, so nobody can walk through ships by counting. Newest and oldest go by `created`."""

    def setUp(self):
        self.ada = RSVP.objects.create(email="ada@example.com", hca_id="ident!ada", signed_in_at=timezone.now())

    def test_a_new_ship_gets_a_random_10_digit_id(self):
        first, second = make_ship(self.ada), make_ship(self.ada)
        self.assertEqual([len(str(first.pk)), len(str(second.pk))], [10, 10])
        self.assertNotEqual(second.pk, first.pk + 1)

    def test_a_taken_id_is_drawn_again(self):
        taken = make_ship(self.ada)
        with mock.patch("competitions.models._ship_id", return_value=1_234_567_890):
            ship = make_ship(self.ada, id=taken.pk)
        self.assertEqual((ship.pk, Ship.objects.count()), (1_234_567_890, 2))

    def test_the_pages_work_and_the_next_number_is_nothing(self):
        ship = make_ship(self.ada, status=Ship.SCORED, public_score=0.5)
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "Ship #1")
        self.assertEqual(self.client.get(f"/ships/{ship.pk}/screenshot/").content, PNG)
        self.assertEqual(self.client.get(f"/ships/{ship.pk + 1}/").status_code, 404)

    def test_the_oldest_queued_ship_runs_first_whatever_its_id(self):
        make_key()
        older = make_ship(self.ada, id=9_999_999_999, created=timezone.now() - timedelta(minutes=5))
        make_ship(self.ada, id=1_000_000_000)
        self.assertEqual(ships.claim("worker").pk, older.pk)
