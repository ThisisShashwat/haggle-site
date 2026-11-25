"""The weekly review: ships grouped into projects, the queue, staff decisions, held ships, the CSV for HQ and the staff
pages. All data is synthetic."""

import csv
import io
import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from django.utils.html import escape

from config import haggle
from rsvp import dashboard
from rsvp.models import RSVP

from . import catalog, issues, leaderboard, projects, reviews, ships, staff_ships, telescreen, ysws
from .models import Ship, WeekReview
from .test_ships import PNG, week_around_now

SLUG = "hour-detective"
BASE = timezone.now() - timedelta(hours=10)


def person(n, **fields):
    return RSVP.objects.create(**{"email": f"p{n}@example.com", "name": f"Person {n}", "hca_id": f"ident!p{n}", "slack_id": f"U0P{n}",
                                  "signed_in_at": timezone.now(), "ysws_eligible": True, "verification_status": "verified"} | fields)


def ship(rsvp, minutes=0, **fields):
    """A ship made `minutes` after the test's start. Scored by default, with a live score of 0.8."""
    if fields.setdefault("status", Ship.SCORED) == Ship.SCORED:
        fields.setdefault("public_score", 0.8)
    if fields["status"] != Ship.DRAFT and "number" not in fields:
        fields["number"] = ships.next_number(rsvp, catalog.get(SLUG))
    return Ship.objects.create(**{
        "competition": SLUG, "rsvp": rsvp, "created": BASE + timedelta(minutes=minutes), "repo_url": "https://github.com/a/b",
        "description": "x" * 30, "screenshot": PNG, "screenshot_type": "image/png", "hackatime_project": "hd"} | fields)


def finding(code, **values):
    return {"code": code, "by": "rule"} | values


class Week(TestCase):
    """Week 1 running now, and two people. A test that reaches another site fails."""

    def setUp(self):
        self.enterContext(mock.patch.object(haggle, "WEEK_1", week_around_now()))
        self.enterContext(mock.patch("requests.request", side_effect=AssertionError("a test tried to reach another site")))
        self.week = catalog.get(SLUG)
        self.ada, self.bo = person(1, name="Ada Lovelace"), person(2, name="Bo Peep")

    def keys(self, rsvp):
        return [p.key for p in projects.for_person(rsvp, self.week)]



class PodiumBar(Week):
    """Everyone's hours on the podium bar move as people ship, and settle on approved hours after review."""

    def test_tracked_hours_add_up_and_held_ships_and_drafts_don_t_count(self):
        ship(self.ada, hackatime_seconds=3 * 3600)
        ship(self.ada, 5, status=Ship.FAILED, hackatime_seconds=3600)
        ship(self.bo, hackatime_seconds=2 * 3600, status=Ship.QUEUED)
        ship(self.bo, 6, status=Ship.HELD, hackatime_seconds=50 * 3600)
        ship(self.bo, 7, status=Ship.DRAFT, hackatime_seconds=50 * 3600)
        self.assertEqual(leaderboard.community_hours(self.week), 6)

    def test_a_reviewed_week_counts_its_approved_hours_instead(self):
        ship(self.ada, hackatime_seconds=10 * 3600)
        ship(self.bo, hackatime_seconds=4 * 3600)
        WeekReview.objects.create(competition=SLUG, rsvp=self.ada, status=WeekReview.APPROVED, project_hours={"1": "6.5"})
        WeekReview.objects.create(competition=SLUG, rsvp=self.bo, status=WeekReview.REJECTED, project_hours={})
        self.assertEqual(leaderboard.community_hours(self.week), 6)

class Grouping(Week):
    def test_ships_of_one_repo_id_are_one_project_even_after_a_rename(self):
        ship(self.ada, 0, repo_id=7, repo_url="https://github.com/ada/old-name")
        ship(self.ada, 5, repo_id=7, repo_url="https://github.com/ada/new-name")
        (project,) = projects.for_person(self.ada, self.week)
        self.assertEqual((project.key, len(project.rows), project.repo_url), ("7", 2, "https://github.com/ada/new-name"))

    def test_two_repo_ids_are_two_projects_newest_first(self):
        ship(self.ada, 0, repo_id=7)
        ship(self.ada, 5, repo_id=8)
        ship(self.ada, 9, repo_id=7)
        self.assertEqual(self.keys(self.ada), ["7", "8"])

    def test_no_repo_id_falls_back_to_the_link_ignoring_case(self):
        ship(self.ada, 0, repo_url="https://github.com/Ada/Model")
        ship(self.ada, 5, repo_url="https://github.com/ada/model")
        ship(self.ada, 9, repo_url="https://github.com/ada/other")
        by_key = {p.key: len(p.rows) for p in projects.for_person(self.ada, self.week)}
        self.assertEqual(by_key, {"url:https://github.com/ada/model": 2, "url:https://github.com/ada/other": 1})

    def test_drafts_and_other_weeks_and_other_people_are_left_out(self):
        ship(self.ada, 0, repo_id=7)
        ship(self.ada, 5, repo_id=8, status=Ship.DRAFT)
        ship(self.ada, 9, repo_id=9, competition="another-week")
        ship(self.bo, 9, repo_id=10)
        self.assertEqual(self.keys(self.ada), ["7"])
        self.assertEqual([p.rsvp for p in projects.week_people(self.week)], [self.ada, self.bo])
        Ship.objects.filter(rsvp=self.bo).update(status=Ship.DRAFT)
        self.assertEqual([p.rsvp for p in projects.week_people(self.week)], [self.ada])


class Timeline(Week):
    def test_gaps_and_score_changes_within_a_project(self):
        a = ship(self.ada, 0, repo_id=7, public_score=0.90)
        failed = ship(self.ada, 30, repo_id=7, status=Ship.FAILED)
        b = ship(self.ada, 45, repo_id=7, public_score=0.70)
        c = ship(self.ada, 200, repo_id=7, public_score=0.75)
        ship(self.ada, 20, repo_id=8, public_score=0.5)  # another project does not count
        (project,) = [p for p in projects.for_person(self.ada, self.week) if p.key == "7"]
        rows = project.rows
        self.assertEqual([r.ship for r in rows], [a, failed, b, c])
        self.assertEqual([r.gap for r in rows], [None, timedelta(minutes=30), timedelta(minutes=15), timedelta(minutes=155)])
        self.assertEqual([rows[0].score_change, rows[1].score_change], [None, None])  # the first, and a failed ship has no score
        self.assertAlmostEqual(rows[2].score_change, -0.20)  # compared with a, skipping the failed ship
        self.assertAlmostEqual(rows[3].score_change, 0.05)

    def test_best_is_the_lowest_rmsle_and_ties_go_to_the_earlier_ship(self):
        ship(self.ada, 0, repo_id=7, public_score=0.70)
        ship(self.ada, 5, repo_id=7, public_score=0.60)
        ship(self.ada, 9, repo_id=7, public_score=0.60)
        ship(self.ada, 12, repo_id=7, status=Ship.FAILED)
        (project,) = projects.for_person(self.ada, self.week)
        self.assertEqual((project.best.public_score, project.best.created), (0.60, BASE + timedelta(minutes=5)))
        Ship.objects.all().delete()
        ship(self.ada, 0, repo_id=7, status=Ship.QUEUED)
        self.assertIsNone(projects.for_person(self.ada, self.week)[0].best)

    def test_hours_and_commits_add_up_what_is_known(self):
        ship(self.ada, 0, repo_id=7, hackatime_seconds=5400, commits_since=3, lines_changed=10)  # 1.5 hours
        ship(self.ada, 5, repo_id=7, hackatime_seconds=1200, commits_since=None)  # 0.33 hours, rounded
        ship(self.ada, 9, repo_id=7, hackatime_seconds=None, commits_since=4)
        (project,) = projects.for_person(self.ada, self.week)
        self.assertEqual([r.hours for r in project.rows], [Decimal("1.50"), Decimal("0.33"), None])
        self.assertEqual((project.hours, project.commits), (Decimal("1.83"), 7))

    def test_flags_carry_their_ship_and_same_as_lists_the_other_repos(self):
        a = ship(self.ada, 0, repo_id=7, findings=[finding("same_repo_other", others=[self.bo.pk]), finding("repo_missing"), finding("readme_thin")])
        b = ship(self.ada, 5, repo_id=7, findings=[finding("one_commit"), finding("same_code_own", repo="https://github.com/ada/twin")])
        ship(self.ada, 9, repo_id=7, findings=[finding("same_code_own", repo="https://github.com/ada/twin")])
        (project,) = projects.for_person(self.ada, self.week)
        self.assertEqual([(f["code"], f["ship"]) for f in project.flags], [("same_repo_other", a.pk), ("one_commit", b.pk)])
        self.assertEqual(project.flags[0]["others"], [self.bo.pk])
        self.assertEqual(project.same_as, ["https://github.com/ada/twin"])


class Queue(Week):
    def test_people_come_in_review_order_with_their_numbers(self):
        names = ["Ann", "Bo", "Cy", "Di", "Ed", "Fay", "Gus", "Hal"]
        people = {name: person(10 + i, name=name) for i, name in enumerate(names)}
        ship(people["Ann"], 0, repo_id=1)
        ship(people["Bo"], 0, repo_id=2, findings=[finding("same_repo_other", others=[1])])  # an alert, which is also a flag
        ship(people["Cy"], 0, repo_id=3, findings=[finding("one_commit")])  # a flag
        ship(people["Di"], 0, repo_id=4, status=Ship.HELD)
        ship(people["Ed"], 0, repo_id=5, findings=[finding("data_file", name="a.csv", kb=3), finding("repo_before_week", date="Nov 1")])
        ship(people["Fay"], 0, repo_id=6, status=Ship.HELD)
        ship(people["Gus"], 0, repo_id=7)
        ship(people["Hal"], 0, repo_id=8, findings=[finding("from_template", template="a/b")])  # information only: not a flag
        reviews.decide(people["Ann"], self.week, None, "approved", {}, "")
        reviews.decide(people["Fay"], self.week, None, "changes", {}, "Fix it")
        self.assertEqual([p.rsvp.name for p in projects.week_people(self.week)], ["Di", "Fay", "Bo", "Ed", "Cy", "Gus", "Hal", "Ann"])
        by_name = {p.rsvp.name: p for p in projects.week_people(self.week)}
        self.assertEqual((by_name["Bo"].alerts, by_name["Bo"].flags, by_name["Ed"].alerts, by_name["Ed"].flags), (1, 1, 0, 2))
        self.assertEqual((by_name["Di"].held, by_name["Gus"].held, by_name["Hal"].flags), (1, 0, 0))
        self.assertEqual((by_name["Ann"].review.status, by_name["Gus"].review), ("approved", None))

    def test_a_persons_numbers(self):
        ship(self.ada, 0, repo_id=7, public_score=0.9, hackatime_seconds=3600)
        ship(self.ada, 5, repo_id=7, public_score=0.7, hackatime_seconds=1800)
        ship(self.ada, 9, repo_id=8, public_score=0.8, hackatime_seconds=7200)
        ship(self.ada, 12, repo_id=8, status=Ship.FAILED)
        (ada,) = projects.week_people(self.week)
        self.assertEqual((ada.projects, ada.ships, ada.hours, ada.best_score), (2, 4, Decimal("3.50"), 0.7))
        Ship.objects.update(status=Ship.QUEUED)
        self.assertIsNone(projects.week_people(self.week)[0].best_score)


class Deciding(Week):
    def setUp(self):
        super().setUp()
        ship(self.ada, 0, repo_id=7, hackatime_seconds=3 * 3600)
        ship(self.ada, 5, repo_id=8, hackatime_seconds=2 * 3600)
        self.boss = User.objects.create(username="boss", is_staff=True)

    def decide(self, status="approved", hours=None, note=""):
        return reviews.decide(self.ada, self.week, self.boss, status, {"7": "6.5", "8": "2"} if hours is None else hours, note)

    def test_a_decision_is_saved_with_normalized_hours(self):
        review = self.decide(hours={"7": "6.50", "8": " 2.00 "}, note="  Nice  ")
        review.refresh_from_db()
        self.assertEqual((review.status, review.project_hours, review.note), ("approved", {"7": "6.5", "8": "2"}, "Nice"))
        self.assertEqual((review.reviewed_by, review.competition, review.rsvp), (self.boss, SLUG, self.ada))
        self.assertEqual((review.total_hours, review.coins), (Decimal("8.5"), Decimal("6.5")))

    def test_deciding_again_replaces_the_decision(self):
        self.decide(note="")
        self.decide(status="changes", hours={"7": "1"}, note="Add commits")
        review = WeekReview.objects.get()
        self.assertEqual((review.status, review.project_hours, review.note), ("changes", {"7": "1"}, "Add commits"))

    def test_hours_can_be_zero_or_the_whole_week(self):
        week_hours = int((self.week.closes_at - self.week.opens_at).total_seconds() // 3600)
        self.assertEqual(self.decide(hours={"7": "0", "8": str(week_hours)}).project_hours, {"7": "0", "8": str(week_hours)})

    def test_bad_hours_are_refused_and_nothing_is_saved(self):
        week_hours = int((self.week.closes_at - self.week.opens_at).total_seconds() // 3600)
        for bad in ("-1", "-0", "", "seven", "nan", "inf", "1e1000", "2.555", str(week_hours + 1), "99999"):
            with self.subTest(bad), self.assertRaises(reviews.Refused):
                self.decide(hours={"7": bad})
        self.assertFalse(WeekReview.objects.exists())

    def test_a_project_that_is_not_theirs_is_refused(self):
        ship(self.bo, 0, repo_id=99)
        with self.assertRaises(reviews.Refused):
            self.decide(hours={"7": "1", "99": "1"})  # Bo's project
        with self.assertRaises(reviews.Refused):
            self.decide(hours={"nope": "1"})
        ship(self.ada, 9, repo_id=50, status=Ship.DRAFT)
        with self.assertRaises(reviews.Refused):
            self.decide(hours={"50": "1"})  # only a draft
        self.assertFalse(WeekReview.objects.exists())

    def test_changes_and_reject_need_a_note_and_approve_does_not(self):
        for status in ("changes", "rejected"):
            for note in ("", "  \n "):
                with self.subTest(status, note=note), self.assertRaises(reviews.Refused):
                    self.decide(status=status, note=note)
        self.assertEqual(self.decide(status="rejected", note="Not your work").status, "rejected")
        self.assertEqual(self.decide(status="approved").status, "approved")

    def test_an_unknown_status_is_refused(self):
        for status in ("", "approve", "pending", "maybe"):
            with self.subTest(status), self.assertRaises(reviews.Refused):
                self.decide(status=status, note="x")

    def test_missing_projects_are_simply_not_approved(self):
        self.assertEqual(self.decide(hours={"7": "3"}).project_hours, {"7": "3"})

    def test_a_project_under_2_hours_in_all_its_ships_gets_no_hours(self):
        ship(self.ada, 7, repo_id=9, hackatime_seconds=3600, repo_url="https://github.com/ada/short")
        ship(self.ada, 8, repo_id=9, hackatime_seconds=3599, repo_url="https://github.com/ada/short")  # 1 second short of 2 h
        ship(self.ada, 9, repo_id=10)  # Hackatime never read: 0 h
        with self.assertRaisesMessage(reviews.Refused, "ada/short has 1.99 h this week. A project needs 2 h to count, so it gets no hours."):
            self.decide(hours={"7": "3", "9": "1.5"})
        for status, note in (("approved", ""), ("changes", "More commits")):
            with self.subTest(status), self.assertRaises(reviews.Refused):
                self.decide(status=status, hours={"10": "0.25"}, note=note)
        self.assertFalse(WeekReview.objects.exists())
        self.assertEqual(self.decide(hours={"7": "3", "9": "0", "10": "0"}).project_hours, {"7": "3", "9": "0", "10": "0"})

    def test_2_hours_across_a_projects_ships_counts(self):
        ship(self.ada, 7, repo_id=9, hackatime_seconds=3600)
        ship(self.ada, 8, repo_id=9, hackatime_seconds=1800, status=Ship.FAILED)
        ship(self.ada, 9, repo_id=9, hackatime_seconds=1800)
        ship(self.ada, 10, repo_id=9, hackatime_seconds=9 * 3600, status=Ship.DRAFT)  # a draft never counts
        (project,) = [p for p in projects.for_person(self.ada, self.week) if p.key == "9"]
        self.assertEqual((project.seconds, project.counts), (2 * 3600, True))
        self.assertEqual(self.decide(hours={"9": "2"}).project_hours, {"9": "2"})


class Held(Week):
    def test_release_queues_a_held_ship_once(self):
        held = ship(self.ada, status=Ship.HELD)
        self.assertTrue(reviews.release(held))
        self.assertFalse(reviews.release(held))  # a double click
        held.refresh_from_db()
        self.assertEqual(held.status, Ship.QUEUED)

    def test_reject_fails_a_held_ship_once_and_tells_the_owner(self):
        held = ship(self.ada, status=Ship.HELD)
        self.assertTrue(reviews.reject_held(held))
        self.assertFalse(reviews.reject_held(held))
        self.assertFalse(reviews.release(held))  # too late to release
        held.refresh_from_db()
        self.assertEqual((held.status, held.error_code, held.error), (Ship.FAILED, "held_rejected", "A person looked at this ship and didn't run it. Ask in #haggle-help."))
        self.assertIsNotNone(held.finished_at)

    def test_only_held_ships_move(self):
        for status in (Ship.DRAFT, Ship.QUEUED, Ship.RUNNING, Ship.SCORED, Ship.FAILED):
            other = ship(self.ada, status=status)
            with self.subTest(status):
                self.assertFalse(reviews.release(other))
                self.assertFalse(reviews.reject_held(other))
                other.refresh_from_db()
                self.assertEqual(other.status, status)

    def test_a_ship_released_after_a_rejection_stays_failed(self):
        held = ship(self.ada, status=Ship.HELD)
        stale = Ship.objects.get(pk=held.pk)  # a second tab, still showing it held
        reviews.reject_held(held)
        self.assertFalse(reviews.release(stale))
        self.assertEqual(Ship.objects.get(pk=held.pk).status, Ship.FAILED)


HEADER = list(ysws.COLUMNS)


class Export(Week):
    """Ada: project 7 (two ships, the first scored better) and project 8, approved at 5 and 0 hours."""

    def setUp(self):
        super().setUp()
        self.first = ship(self.ada, 0, repo_id=7, repo_url="https://github.com/ada/model", public_score=0.60, description="first words",
                          hackatime_project="hd-main", lapse="https://lapse.hackclub.com/timelapse/a")
        self.last = ship(self.ada, 5, repo_id=7, repo_url="https://github.com/ada/model", public_score=0.70, description="last words",
                         hackatime_project="hd-main", lapse="https://lapse.hackclub.com/timelapse/a\nhttps://lapse.hackclub.com/timelapse/b",
                         hackatime_seconds=2 * 3600)
        ship(self.ada, 9, repo_id=7, repo_url="https://github.com/ada/model", status=Ship.DRAFT, description="draft words")
        self.second = ship(self.ada, 12, repo_id=8, repo_url="https://github.com/ada/second", public_score=0.9, description="other project",
                           hackatime_seconds=2 * 3600)
        self.boss = User.objects.create(username="boss", is_staff=True)

    def approve(self, rsvp=None, hours=None, status="approved", note="Well done"):
        return reviews.decide(rsvp or self.ada, self.week, self.boss, status, {"7": "5", "8": "0"} if hours is None else hours, note)

    def table(self, competition=None):
        return list(csv.reader(io.StringIO(ysws.text(ysws.rows(competition or self.week)))))

    def test_one_row_per_approved_project_with_hours_above_zero(self):
        self.approve()
        table = self.table()
        self.assertEqual(table[0], HEADER)
        self.assertEqual(len(table), 2)  # project 8 has no hours
        row = dict(zip(HEADER, table[1]))
        opened, shipped = self.week.opens_at, self.last.created
        self.assertEqual(row, {
            "Code URL": "https://github.com/ada/model",
            "Playable URL": f"{haggle.SITE_URL}/ships/{self.first.pk}/",  # its best scored ship, not the latest
            "Description": "last words",  # the latest ship that isn't a draft
            "Screenshot": f"{haggle.SITE_URL}/ships/{self.last.pk}/screenshot/",  # the latest's too
            "GitHub Username": "ada", "First Name": "Ada", "Last Name": "Lovelace", "Email": "p1@example.com", "Slack ID": "U0P1",
            # no address or birthday columns: never exportable by hand (Shashwat, 2026-11-24)
            "Optional - Override Hours Spent": "5.00",
            "Optional - Override Hours Spent Justification": "Ships: 2. Hackatime hours: 2. Approved hours: 5. Well done",
            "Justification - Hackatime Project Name(s) + Date Range(s)":
                f"hd-main {opened.month}/{opened.day}/{opened.year}-{shipped.month}/{shipped.day}/{shipped.year}",
            "Justification - Submitter Hackatime ID": "",  # Hackatime isn't connected
            "Justification - Lapse Links": "https://lapse.hackclub.com/timelapse/a https://lapse.hackclub.com/timelapse/b",
        })

    def test_each_project_is_its_own_row(self):
        self.approve(hours={"7": "5", "8": "2.5"})
        table = self.table()
        self.assertEqual([r[0] for r in table[1:]], ["https://github.com/ada/model", "https://github.com/ada/second"])
        self.assertEqual([dict(zip(HEADER, r))["Optional - Override Hours Spent"] for r in table[1:]], ["5.00", "2.50"])
        self.assertEqual(table[2][1], f"{haggle.SITE_URL}/ships/{self.second.pk}/")

    def test_a_repo_still_private_is_left_out_until_it_is_made_public(self):
        Ship.objects.filter(pk=self.last.pk).update(private=True)  # its latest ship read it through the haggle app
        self.approve(hours={"7": "5", "8": "2.5"})
        self.assertEqual([r[0] for r in self.table()[1:]], ["https://github.com/ada/second"])
        Ship.objects.filter(repo_id=7).update(private=False)  # what make_repos_public does once GitHub says it's public
        self.assertEqual([r[0] for r in self.table()[1:]], ["https://github.com/ada/model", "https://github.com/ada/second"])

    def test_only_approved_reviews_of_that_week_count(self):
        self.approve(status="changes")
        self.assertEqual(len(self.table()), 1)  # the header only
        self.approve(status="rejected")
        self.assertEqual(len(self.table()), 1)
        ship(self.bo, 0, repo_id=30, hackatime_seconds=2 * 3600)
        reviews.decide(self.bo, self.week, self.boss, "approved", {"30": "3"}, "")
        WeekReview.objects.filter(rsvp=self.bo).update(competition="another-week")
        self.assertEqual(len(self.table()), 1)

    def test_a_project_under_2_hours_is_never_exported_even_if_approved_before_the_rule(self):
        ship(self.bo, 0, repo_id=30, status=Ship.QUEUED)
        # decide gives no hours to a project without 2 known hours; a review saved before that rule still could
        WeekReview.objects.create(competition=SLUG, rsvp=self.bo, status=WeekReview.APPROVED, project_hours={"30": "3"})
        self.assertEqual(len(self.table()), 1)  # the header only

    def test_a_project_without_a_scored_ship_has_no_playable_url(self):
        ship(self.bo, 0, repo_id=30, status=Ship.QUEUED, hackatime_seconds=3 * 3600)
        WeekReview.objects.create(competition=SLUG, rsvp=self.bo, status=WeekReview.APPROVED, project_hours={"30": "3"})
        row = dict(zip(HEADER, self.table()[1]))
        self.assertEqual(row["Playable URL"], "")

    def test_a_cell_that_could_run_as_a_formula_gets_a_quote(self):
        Ship.objects.filter(pk=self.last.pk).update(description='=HYPERLINK("http://evil.example","x")')
        Ship.objects.filter(rsvp=self.ada).update(hackatime_project="@SUM(1)")
        RSVP.objects.filter(pk=self.ada.pk).update(name="+Ada Lovelace", hca_email="=cmd@example.com")
        self.approve()
        row = dict(zip(HEADER, self.table()[1]))
        self.assertEqual(row["Description"], '\'=HYPERLINK("http://evil.example","x")')
        self.assertTrue(row["Justification - Hackatime Project Name(s) + Date Range(s)"].startswith("'@SUM(1)"))
        self.assertEqual((row["First Name"], row["Email"]), ("'+Ada", "'=cmd@example.com"))

    def test_a_stale_project_key_is_skipped(self):
        self.approve()
        WeekReview.objects.update(project_hours={"7": "5", "gone": "4"})
        self.assertEqual(len(self.table()), 2)


@override_settings(DASHBOARD_ADMINS={"U0ADMIN"})
class Pages(Week):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create(username="boss", first_name="Seba", is_staff=True)
        self.staff = self.sign_in(self.boss)
        self.queue_url = f"/admin/reviews/?week={SLUG}"
        self.page_url = f"/admin/reviews/{self.ada.pk}/{SLUG}/"

    def sign_in(self, user, ids=("U0ADMIN",), **kwargs):
        client = Client(**kwargs)
        client.force_login(user)
        session = client.session
        session["admin_ids"] = list(ids)
        session.save()
        return client

    def html(self, url, client=None):
        response = (client or self.staff).get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.content.decode()

    def story(self):
        """Ada with a held ship and two projects whose ships carry findings of every level, and Bo, who shares a repo."""
        self.a1 = ship(self.ada, 0, repo_id=7, commit="a" * 40, findings=[finding("repo_missing"), finding("lfs_files"), finding("readme_thin")],
                       hackatime_seconds=3600, commits_since=2)
        self.a2 = ship(self.ada, 135, repo_id=7, commit="b" * 40, public_score=0.7, lines_changed=42, hackatime_seconds=1800,
                       findings=[finding("same_repo_other", others=[self.bo.pk]), finding("one_commit"), finding("same_predict_other"),
                                 finding("same_code_own", repo="https://github.com/ada/twin"), finding("fork", parent="<b>evil</b>/repo")])
        self.a3 = ship(self.ada, 140, repo_id=8, repo_url="https://github.com/ada/second", status=Ship.HELD, findings=[finding("suspicious_code", file="predict.py", line=3, kind="mining")])
        self.b1 = ship(self.bo, 0, repo_id=7, repo_url="https://github.com/ada/model")


TABS = ["/admin/metrics/", *[f"/admin/metrics/{view}/" for view in dashboard.VIEWS if view != "overview"],
        "/admin/reviews/", "/admin/reviews/projects/", "/admin/ships/", "/admin/people/"]


class Gates(Pages):
    def urls(self):
        held = ship(self.ada, status=Ship.HELD)
        return [("get", self.queue_url), ("get", self.page_url), ("get", f"/admin/reviews/export.csv?week={SLUG}"),
                ("post", f"/admin/reviews/ship/{held.pk}/release/"), ("post", f"/admin/reviews/ship/{held.pk}/reject/"), ("post", self.page_url),
                *[("get", url) for url in ["/admin/", "/admin/visitors/nobody/", *TABS]]], held

    def test_strangers_are_sent_to_sign_in_and_change_nothing(self):
        urls, held = self.urls()
        ids = {"anonymous": None, "participant": User.objects.create(username="p"), "not staff": User.objects.create(username="n")}
        for who, user in ids.items():
            client = Client() if user is None else self.sign_in(user)
            for method, url in urls:
                with self.subTest(who, url=url):
                    response = getattr(client, method)(url, {"status": "approved"} if method == "post" else {})
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response["Location"].startswith("/auth/admin/"), response["Location"])
        held.refresh_from_db()
        self.assertEqual(held.status, Ship.HELD)
        self.assertFalse(WeekReview.objects.exists())

    def test_staff_who_left_the_allowlist_are_locked_out_at_once(self):
        urls, held = self.urls()
        out = self.sign_in(User.objects.create(username="gone", is_staff=True), ids=("U0OLD",))
        for method, url in urls:
            with self.subTest(url=url):
                self.assertEqual(getattr(out, method)(url).status_code, 302)
        self.assertEqual(Ship.objects.get(pk=held.pk).status, Ship.HELD)

    def test_staff_get_the_pages(self):
        ship(self.ada, repo_id=7)
        for url in (self.queue_url, "/admin/reviews/", self.page_url, *TABS):
            self.assertEqual(self.staff.get(url).status_code, 200, url)
        self.assertEqual(self.staff.post(f"/admin/reviews/export.csv?week={SLUG}").status_code, 200)  # POST only (test_pii)

    def test_the_admin_root_sends_staff_to_the_metrics(self):
        self.assertRedirects(self.staff.get("/admin/"), "/admin/metrics/")

    def test_the_held_buttons_only_take_post_and_need_the_csrf_token(self):
        held = ship(self.ada, status=Ship.HELD)
        for name in ("release", "reject"):
            self.assertEqual(self.staff.get(f"/admin/reviews/ship/{held.pk}/{name}/").status_code, 405)
        strict = self.sign_in(self.boss, enforce_csrf_checks=True)
        self.assertEqual(strict.post(f"/admin/reviews/ship/{held.pk}/release/").status_code, 403)
        self.assertEqual(strict.post(self.page_url, {"status": "approved"}).status_code, 403)
        self.assertEqual(Ship.objects.get(pk=held.pk).status, Ship.HELD)

    def test_the_admin_shell_links_here(self):
        self.assertIn('href="/admin/reviews/"', self.html("/admin/metrics/"))


class Shell(Pages):
    def active(self, url):
        """The labels of the tabs lit on a page, top level first."""
        return re.findall(r'class="tab shrink-0 tab-active[^"]*">([^<]+)<', self.html(url))

    def test_every_tab_links_to_the_others_and_lights_its_own(self):
        ship(self.ada, repo_id=7)
        for url, lit in (("/admin/metrics/", ["Metrics", "Overview"]), ("/admin/metrics/traffic/", ["Metrics", "Traffic"]),
                         ("/admin/reviews/", ["Reviews", "Queue"]), ("/admin/reviews/projects/", ["Reviews", "Projects"]),
                         (self.page_url, ["Reviews"]), ("/admin/ships/", ["Ships"]), ("/admin/people/", ["People"])):
            with self.subTest(url):
                self.assertEqual(self.active(url), lit)
                html = self.html(url)
                for target in ("/admin/metrics/", "/admin/reviews/", "/admin/ships/", "/admin/people/", "/admin/db/"):
                    self.assertIn(f'href="{target}"', html)

    def test_the_range_stays_on_every_metrics_tab(self):
        html = self.html("/admin/metrics/audience/?days=7")
        self.assertIn('href="/admin/metrics/traffic/?days=7"', html)
        self.assertIn('href="/admin/metrics/?days=7"', html)  # the overview
        self.assertEqual(self.active("/admin/metrics/audience/?days=7"), ["Metrics", "Audience"])
        self.assertEqual(html.count("?days=7"), len(dashboard.VIEWS) + 1)  # each sub-tab, and the 7 days button itself

    def test_an_unknown_metrics_page_is_a_404(self):
        self.assertEqual(self.staff.get("/admin/metrics/nothing/").status_code, 404)

    def test_the_week_stays_on_the_reviews_tabs(self):
        html = self.html(self.queue_url)
        self.assertIn(f'href="/admin/reviews/projects/?week={SLUG}"', html)
        self.assertIn(f'href="/admin/reviews/?week={SLUG}"', html)


class QueuePage(Pages):
    def test_the_queue_lists_held_ships_and_people(self):
        self.story()
        html = self.html(self.queue_url)
        self.assertIn("Held for a person", html)
        self.assertIn("Suspicious code (predict.py, line 3): mines cryptocurrency or burns resources on purpose.", html)
        self.assertIn(f'action="/admin/reviews/ship/{self.a3.pk}/release/"', html)
        self.assertIn(f'action="/admin/reviews/ship/{self.a3.pk}/reject/"', html)
        self.assertIn('href="https://github.com/ada/second"', html)
        self.assertIn(f'href="/ships/{self.a3.pk}/"', html)
        self.assertIn(f'href="{self.page_url}"', html)
        self.assertIn(f'href="/admin/reviews/{self.bo.pk}/{SLUG}/"', html)
        self.assertLess(html.index("Ada Lovelace"), html.index("Bo Peep"))  # Ada has the held ship
        self.assertIn(f'action="/admin/reviews/export.csv?week={SLUG}"', html)

    def test_the_week_defaults_to_the_live_one_and_an_unknown_week_is_a_404(self):
        ship(self.ada)
        self.assertIn("Ada Lovelace", self.html("/admin/reviews/"))
        self.assertEqual(self.staff.get("/admin/reviews/?week=no-such-week").status_code, 404)
        self.assertEqual(self.staff.post("/admin/reviews/export.csv?week=no-such-week").status_code, 404)

    def test_the_default_week_is_the_most_recent_when_none_is_live(self):
        ship(self.ada)
        with mock.patch.object(haggle, "WEEK_1", ("2020-01-01 00:00", "2020-01-08 00:00")):
            self.assertIn("Ada Lovelace", self.html("/admin/reviews/"))

    def test_an_empty_week_says_so(self):
        self.assertIn("Nobody has shipped this week.", self.html(self.queue_url))
        self.assertNotIn("Held for a person", self.html(self.queue_url))

    def test_a_reviewed_person_shows_their_decision(self):
        ship(self.ada, repo_id=7)
        reviews.decide(self.ada, self.week, self.boss, "rejected", {}, "No")
        self.assertIn("Rejected", self.html(self.queue_url))

    def test_the_held_buttons_do_their_job_and_a_second_click_is_harmless(self):
        held = ship(self.ada, status=Ship.HELD)
        other = ship(self.bo, status=Ship.HELD)
        release = f"/admin/reviews/ship/{held.pk}/release/"
        response = self.staff.post(release, follow=True)
        self.assertContains(response, f"Released ship #{held.number} by {self.ada}.")
        self.assertEqual(response.redirect_chain[-1][0], self.queue_url)
        self.assertContains(self.staff.post(release, follow=True), "isn&#x27;t held any more")
        self.assertContains(self.staff.post(f"/admin/reviews/ship/{other.pk}/reject/", follow=True), f"Rejected ship #{other.number} by {self.bo}.")
        self.assertEqual((Ship.objects.get(pk=held.pk).status, Ship.objects.get(pk=other.pk).status), (Ship.QUEUED, Ship.FAILED))
        self.assertEqual(self.staff.post("/admin/reviews/ship/99999/release/").status_code, 404)


class ProjectsPage(Pages):
    def test_every_project_of_the_week_with_its_flags_and_its_owner(self):
        self.story()
        html = self.html("/admin/reviews/projects/")
        self.assertIn("3, held first", html)
        # the project with a held ship first, then the one with the most flags, then the rest
        self.assertLess(html.index('href="https://github.com/ada/second"'), html.index('href="https://github.com/a/b"'))
        self.assertLess(html.index('href="https://github.com/a/b"'), html.index('href="https://github.com/ada/model"'))
        for text in (issues.text(finding("one_commit")), issues.text(finding("same_predict_other")), "Looks like the same code as",
                     issues.text(finding("suspicious_code", file="predict.py", line=3, kind="mining"))):
            self.assertIn(escape(text), html)
        self.assertIn(f'href="/admin/reviews/{self.ada.pk}/{SLUG}/"', html)
        self.assertIn(f'href="/admin/reviews/{self.bo.pk}/{SLUG}/"', html)
        self.assertIn("<details", html)  # the ships sit behind a toggle
        self.assertIn(f'href="/ships/{self.a2.pk}/"', html)
        self.assertEqual(html.count("Not reviewed"), 3)

    def test_a_held_ship_has_its_buttons_on_top_and_they_come_back_here(self):
        held = ship(self.ada, status=Ship.HELD, repo_id=7)
        html = self.html("/admin/reviews/projects/")
        self.assertIn(f'action="/admin/reviews/ship/{held.pk}/release/"', html)
        self.assertIn(f'action="/admin/reviews/ship/{held.pk}/reject/"', html)
        self.assertIn('name="next" value="/admin/reviews/projects/"', html)
        self.assertLess(html.index("hasn't run"), html.index("<details"))

    def test_a_reviewed_owner_shows_their_decision(self):
        ship(self.ada, repo_id=7)
        reviews.decide(self.ada, self.week, self.boss, "changes", {}, "Fix it")
        self.assertIn("Changes requested", self.html("/admin/reviews/projects/"))

    def test_an_empty_week_says_so_and_an_unknown_week_is_a_404(self):
        self.assertIn("Nobody has shipped this week.", self.html("/admin/reviews/projects/"))
        self.assertEqual(self.staff.get("/admin/reviews/projects/?week=no-such-week").status_code, 404)

    def test_other_weeks_and_drafts_are_left_out(self):
        ship(self.ada, repo_id=7, repo_url="https://github.com/ada/this-week")
        ship(self.ada, repo_id=8, repo_url="https://github.com/ada/draft", status=Ship.DRAFT)
        ship(self.ada, repo_id=9, repo_url="https://github.com/ada/last-week", competition="another-week")
        html = self.html("/admin/reviews/projects/")
        self.assertIn("ada/this-week", html)
        self.assertNotIn("ada/draft", html)
        self.assertNotIn("ada/last-week", html)

    def test_participant_text_is_escaped(self):
        ship(self.ada, repo_id=7, findings=[finding("fork", parent="<b>evil</b>/repo")])
        self.assertNotIn("<b>evil</b>", self.html("/admin/reviews/projects/"))


class ShipsTab(Pages):
    def test_every_ship_newest_first_with_status_score_flags_and_links(self):
        flagged = ship(self.ada, 0, repo_id=7, findings=[finding("same_predict_other")])
        failed = ship(self.bo, 5, status=Ship.FAILED, error_code="timeout", repo_id=8, repo_url="https://github.com/bo/model")
        draft = ship(self.ada, 9, status=Ship.DRAFT, repo_id=9)
        html = self.html("/admin/ships/")
        self.assertLess(html.index(f'href="/ships/{failed.pk}/"'), html.index(f'href="/ships/{flagged.pk}/"'))
        self.assertNotIn(f'/ships/{draft.pk}/', html)
        self.assertIn("2 ships", html)
        self.assertIn("timeout", html)
        self.assertIn("0.8000", html)
        self.assertIn(escape(issues.text(finding("same_predict_other"))), html)
        self.assertIn(f'href="/admin/reviews/{self.ada.pk}/{SLUG}/"', html)
        self.assertIn(f'href="/admin/reviews/{self.bo.pk}/{SLUG}/"', html)
        self.assertIn(f'href="/admin/db/competitions/ship/{flagged.pk}/change/"', html)

    def test_a_held_ship_has_its_buttons(self):
        held = ship(self.ada, status=Ship.HELD)
        self.assertIn(f'action="/admin/reviews/ship/{held.pk}/release/"', self.html("/admin/ships/"))

    def test_the_status_filter_keeps_only_that_status(self):
        scored, failed = ship(self.ada, 0, repo_id=7), ship(self.bo, 5, status=Ship.FAILED, repo_id=8)
        draft = ship(self.ada, 9, status=Ship.DRAFT, repo_id=9)
        html = self.html("/admin/ships/?status=failed")
        self.assertIn(f'href="/ships/{failed.pk}/"', html)
        self.assertNotIn(f'href="/ships/{scored.pk}/"', html)
        self.assertIn(f'href="/ships/{scored.pk}/"', self.html("/admin/ships/?status=nonsense"))  # an unknown status is no filter
        self.assertNotIn(f'/ships/{draft.pk}/', self.html("/admin/ships/?status=draft"))  # drafts can't be asked for

    def test_it_pages_and_keeps_the_filter(self):
        ships = [ship(self.ada, n, repo_id=7) for n in range(5)]
        with mock.patch.object(staff_ships, "PER_PAGE", 2):
            first = self.html("/admin/ships/?status=scored")
            last = self.html("/admin/ships/?status=scored&page=3")
        self.assertIn(f'href="/ships/{ships[4].pk}/"', first)
        self.assertNotIn(f'href="/ships/{ships[0].pk}/"', first)
        self.assertIn("Page 1 of 3", first)
        self.assertIn("status=scored&amp;page=2", first)
        self.assertIn(f'href="/ships/{ships[0].pk}/"', last)
        self.assertNotIn(">Older<", last)

    def test_other_weeks_are_left_out_and_an_unknown_week_is_a_404(self):
        mine = ship(self.ada, repo_id=7)
        other = ship(self.ada, repo_id=8, competition="another-week")
        html = self.html("/admin/ships/")
        self.assertIn(f'href="/ships/{mine.pk}/"', html)
        self.assertNotIn(f'href="/ships/{other.pk}/"', html)
        self.assertEqual(self.staff.get("/admin/ships/?week=no-such-week").status_code, 404)

    def test_an_empty_week_says_so(self):
        self.assertIn("No ships.", self.html("/admin/ships/"))


class PersonPage(Pages):
    def test_it_shows_the_person_their_projects_and_every_ship(self):
        self.story()
        RSVP.objects.filter(pk=self.ada.pk).update(slack_id="U0ADA", verification_status="verified", ysws_eligible=False)
        html = self.html(self.page_url)
        self.assertIn('href="https://hackclub.slack.com/team/U0ADA"', html)
        self.assertIn("Hack Club: verified", html)
        self.assertIn("not eligible", html)
        self.assertIn("2 projects · 3 ships · 1.5 h · 2 commits", html)
        # project 8 holds the newest ship, so it comes first; both link to their repo
        self.assertLess(html.index('href="https://github.com/ada/second"'), html.index('href="https://github.com/a/b"'))
        for ship_ in (self.a1, self.a2, self.a3):
            self.assertIn(f'href="/ships/{ship_.pk}/"', html)
            self.assertIn(f'href="/admin/db/competitions/ship/{ship_.pk}/change/"', html)
        self.assertNotIn(f'/ships/{self.b1.pk}/', html)  # Bo's ship of the same repo is Bo's
        self.assertIn("2h 15m", html)
        self.assertIn("first", html)

    def test_commit_and_diff_links_lines_hours_and_score_change(self):
        self.story()
        html = self.html(self.page_url)
        self.assertIn(f'href="https://github.com/a/b/commit/{"a" * 40}"', html)
        self.assertIn(f'href="https://github.com/a/b/commit/{"b" * 40}"', html)
        self.assertIn(f'href="https://github.com/a/b/compare/{"a" * 40}...{"b" * 40}"', html)
        self.assertEqual(html.count("/compare/"), 1)  # the first ship has nothing to compare with; the held one has no commit
        self.assertIn("42 lines", html)
        self.assertIn('tabular-nums">1<span', html)  # an hour for the first ship, its Hackatime project under it
        self.assertIn('tabular-nums">0.5<span', html)
        self.assertIn("-0.1000", html)
        self.assertIn("text-success", html)  # lower RMSLE is better
        self.assertIn("held", html)

    def test_a_worse_score_is_red(self):
        ship(self.ada, 0, repo_id=7, public_score=0.6)
        ship(self.ada, 5, repo_id=7, public_score=0.7)
        html = self.html(self.page_url)
        self.assertIn("+0.1000", html)
        self.assertIn("text-error", html)
        self.assertNotIn("text-success", html)

    def test_findings_of_every_level_show_with_their_badge_and_links(self):
        self.story()
        html = self.html(self.page_url)
        for badge in ("Blocker", "Fix", "Tip", "Staff", "Info"):
            self.assertIn(f">{badge}</span>", html, badge)
        self.assertIn("No public repo at that link.", html)  # block, shown to the person
        self.assertIn("Git LFS", html)  # fix
        self.assertIn("Your README doesn&#x27;t say how to run your project.", html)  # tip
        self.assertIn("Another person shipped this same repo.", html)  # staff, with a link to that person's page
        self.assertIn(f'href="/admin/reviews/{self.bo.pk}/{SLUG}/"', html)
        self.assertIn("Bo Peep", html)
        self.assertIn("Your repo has only one commit.", html)  # a tip that staff also count as a flag
        self.assertIn("Same predict.py, byte for byte", html)
        self.assertIn("Looks like the same code as", html)  # the information, as "same as"
        self.assertIn('href="https://github.com/ada/twin"', html)
        self.assertIn("Suspicious code (predict.py, line 3)", html)

    def test_text_participants_control_is_escaped(self):
        RSVP.objects.filter(pk=self.ada.pk).update(name="<script>alert(1)</script>", display_name="<i>x</i>", email="<b>e</b>@example.com")
        ship(self.ada, 0, repo_id=7, repo_url="https://github.com/a/b", findings=[finding("fork", parent="<img src=x onerror=alert(1)>")], hackatime_project="<u>")
        html = self.html(self.page_url)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("<i>x</i>", html)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        queue = self.html(self.queue_url)
        self.assertNotIn("<script>alert(1)</script>", queue)

    def test_the_form_starts_with_each_counting_projects_hours_then_the_saved_decision(self):
        ship(self.ada, 0, repo_id=7, hackatime_seconds=5400)
        ship(self.ada, 5, repo_id=7, hackatime_seconds=3600)  # 2.5 h across its ships
        ship(self.ada, 9, repo_id=8, hackatime_seconds=2 * 3600)
        ship(self.ada, 12, repo_id=9, hackatime_seconds=3600, repo_url="https://github.com/ada/short")
        html = self.html(self.page_url)
        self.assertIn('name="hours:7" value="2.5"', html)
        self.assertIn('name="hours:8" value="2"', html)
        self.assertNotIn('name="hours:9"', html)  # under 2 h: shown, nothing to approve
        self.assertIn("1 of 2 h, doesn't count", html)
        self.assertEqual(html.count("Under 2 h, doesn't count"), 1)
        self.assertIn("1 ship · 1 of 2 h ·", html)
        self.assertIn("2 ships · 2.5 h ·", html)
        self.assertIn('value="approved" class="radio radio-sm" checked', html)
        self.assertIn("Not reviewed yet", html)
        reviews.decide(self.ada, self.week, self.boss, "changes", {"7": "1", "8": "0.25"}, "Commit more")
        html = self.html(self.page_url)
        self.assertIn('name="hours:7" value="1"', html)
        self.assertIn('name="hours:8" value="0.25"', html)
        self.assertIn('value="changes" class="radio radio-sm" checked', html)
        self.assertIn("Commit more", html)
        self.assertIn("Changes requested", html)
        self.assertIn("by Seba", html)

    def test_a_link_style_project_key_works_in_the_form(self):
        ship(self.ada, 0, repo_url="https://github.com/Ada/Model", hackatime_seconds=2 * 3600)
        self.assertIn('name="hours:url:https://github.com/ada/model"', self.html(self.page_url))
        response = self.staff.post(self.page_url, {"status": "approved", "note": "", "hours:url:https://github.com/ada/model": "2"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(WeekReview.objects.get().project_hours, {"url:https://github.com/ada/model": "2"})

    def test_ids_that_do_not_match_are_404s(self):
        ship(self.ada, repo_id=7)
        ship(self.bo, repo_id=8, status=Ship.DRAFT)  # only a draft: nothing to review
        for url in (f"/admin/reviews/99999/{SLUG}/", f"/admin/reviews/{self.ada.pk}/no-such-week/", f"/admin/reviews/{self.bo.pk}/{SLUG}/",
                    f"/admin/reviews/{self.ada.pk}/another-week/"):
            self.assertEqual(self.staff.get(url).status_code, 404, url)
            self.assertEqual(self.staff.post(url, {"status": "approved"}).status_code, 404, url)
        self.assertFalse(WeekReview.objects.exists())

    def test_a_person_with_a_ship_in_another_week_only_has_no_page_here(self):
        ship(self.ada, competition="another-week")
        self.assertEqual(self.staff.get(self.page_url).status_code, 404)


class Back(Pages):
    def test_release_and_reject_return_to_the_page_they_were_pressed_on(self):
        a, b = ship(self.ada, status=Ship.HELD), ship(self.bo, status=Ship.HELD)
        here = f"/admin/reviews/projects/?week={SLUG}"
        self.assertRedirects(self.staff.post(f"/admin/reviews/ship/{a.pk}/release/", {"next": here}), here)
        self.assertRedirects(self.staff.post(f"/admin/reviews/ship/{b.pk}/reject/", {"next": "/admin/ships/"}), "/admin/ships/")

    def test_a_next_that_leaves_the_site_is_ignored(self):
        held = ship(self.ada, status=Ship.HELD)
        for bad in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
            Ship.objects.filter(pk=held.pk).update(status=Ship.HELD)
            with self.subTest(bad):
                response = self.staff.post(f"/admin/reviews/ship/{held.pk}/release/", {"next": bad})
                self.assertRedirects(response, self.queue_url)


class Saving(Pages):
    def setUp(self):
        super().setUp()
        ship(self.ada, 0, repo_id=7, hackatime_seconds=2 * 3600)
        ship(self.ada, 5, repo_id=8)  # under 2 h: may only get 0
        ship(self.bo, 0, repo_id=9, hackatime_seconds=2 * 3600)
        self.cy = person(3, name="Cy")
        ship(self.cy, 0, repo_id=10, hackatime_seconds=2 * 3600)

    def post(self, rsvp=None, hours=None, **data):
        """Ada's form by default, with her two projects' hours."""
        url = f"/admin/reviews/{(rsvp or self.ada).pk}/{SLUG}/"
        hours = {"7": "1", "8": "0"} if hours is None else hours
        return self.staff.post(url, {"status": "approved", "note": ""} | {f"hours:{key}": value for key, value in hours.items()} | data, follow=True)

    def test_saving_goes_to_the_next_person_nobody_reviewed(self):
        response = self.post()
        self.assertEqual(response.redirect_chain[-1][0], f"/admin/reviews/{self.bo.pk}/{SLUG}/")  # people sort by name: Ada, Bo, Cy
        self.assertContains(response, "Saved Ada Lovelace.")
        review = WeekReview.objects.get()
        self.assertEqual((review.rsvp, review.status, review.project_hours, review.reviewed_by.username), (self.ada, "approved", {"7": "1", "8": "0"}, "boss"))

    def test_the_last_one_goes_back_to_the_queue(self):
        self.post(self.bo, hours={"9": "1"})
        self.post(self.cy, hours={"10": "1"})
        response = self.post()
        self.assertEqual(response.redirect_chain[-1][0], self.queue_url)
        self.assertEqual(WeekReview.objects.count(), 3)

    def test_a_person_reviewed_again_is_saved_over(self):
        self.post(note="")
        self.post(status="rejected", note="Not yours")
        self.assertEqual(WeekReview.objects.filter(rsvp=self.ada).get().status, "rejected")

    def test_a_refusal_shows_the_message_and_keeps_what_was_typed(self):
        response = self.post(status="changes", note="")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain, [])
        self.assertContains(response, "Write a note so they know what to do.")
        self.assertContains(response, 'name="hours:7" value="1"')
        self.assertContains(response, 'value="changes" class="radio radio-sm" checked')
        response = self.post(hours={"7": "-3", "8": "0"}, note="words &amp; more")
        self.assertContains(response, "Hours go from 0 to")
        self.assertContains(response, 'value="-3"')
        self.assertContains(response, "words &amp;amp; more")
        self.assertFalse(WeekReview.objects.exists())

    def test_hours_for_a_project_under_2_hours_are_refused_on_the_page(self):
        response = self.post(hours={"7": "1", "8": "1"})
        self.assertContains(response, "a/b has 0 h this week. A project needs 2 h to count, so it gets no hours.")
        self.assertFalse(WeekReview.objects.exists())

    def test_a_project_that_is_not_theirs_is_refused_on_the_page(self):
        response = self.post(hours={"7": "1", "9": "1"})  # 9 is Bo's repo id
        self.assertContains(response, "That isn&#x27;t one of their projects this week.")
        self.assertFalse(WeekReview.objects.exists())


class ShipNumbers(Pages):
    """Staff read each person's own ship numbers next to their names; only the links hold the internal ids."""

    def test_every_staff_page_shows_numbers_and_links_by_id(self):
        self.story()
        ships = [self.a1, self.a2, self.a3, self.b1]
        self.assertEqual([s.number for s in ships], [1, 2, 3, 1])  # Bo's ship is his own #1
        for url in (self.queue_url, f"/admin/reviews/projects/?week={SLUG}", f"/admin/ships/?week={SLUG}", self.page_url):
            html = self.html(url)
            for s in ships:
                if f'href="/ships/{s.pk}/"' in html:
                    self.assertIn(f">#{s.number}</a>", html, url)
                self.assertNotIn(f"#{s.pk}", html, url)
            self.assertIn(f'href="/ships/{self.a3.pk}/"', html, url)

    def test_the_flags_of_a_project_name_their_ships_by_number(self):
        self.story()
        self.assertIn(f'<a href="/ships/{self.a2.pk}/" class="link">#2</a>', self.html(self.page_url))

    def test_a_held_ship_is_announced_by_number_in_its_owners_row(self):
        self.story()
        html = self.html(f"/admin/reviews/projects/?week={SLUG}")
        self.assertIn(f"""Ship <a href="/ships/{self.a3.pk}/" class="link font-bold">#3</a> hasn't run""", html)


LAPSE = "https://lapse.hackclub.com/timelapse/"
TELESCREEN = "https://telescreen.hackclub.com/workbench/"


class Telescreen(Pages):
    """Staff open a person's Hackatime account and each Lapse timelapse of their ships in Telescreen, in a new tab."""

    def test_the_links_are_built_from_the_ids_and_escaped(self):
        self.assertEqual(telescreen.hackatime("4242"), f"{TELESCREEN}hackatime/overview?u=4242")
        self.assertEqual(telescreen.timelapse("4242", "Ab_-9"), f"{TELESCREEN}lapse?u=4242&t=Ab_-9")
        self.assertEqual(telescreen.hackatime('1&x="<b>'), f"{TELESCREEN}hackatime/overview?u=1%26x%3D%22%3Cb%3E")
        self.assertEqual((telescreen.hackatime(None), telescreen.timelapse("", "Ab")), ("", ""))

    def test_the_person_page_has_their_hackatime_and_each_timelapse_once(self):
        RSVP.objects.filter(pk=self.ada.pk).update(hackatime_id="4242")
        ship(self.ada, 0, lapse=f"{LAPSE}one\n{LAPSE}two?share=1#t")
        ship(self.ada, 5, lapse=f"{LAPSE}two\n{LAPSE}three")
        ship(self.bo, 0, lapse=f"{LAPSE}bos")
        html = self.html(self.page_url)
        self.assertIn(f'<a href="{TELESCREEN}hackatime/overview?u=4242" target="_blank" rel="noopener noreferrer" class="btn btn-xs">Telescreen</a>', html)
        self.assertIn("3 timelapses on their ships", html)
        for found in ("one", "two", "three"):
            self.assertEqual(html.count(f'href="{LAPSE}{found}"'), 1, found)
            self.assertIn(f'href="{TELESCREEN}lapse?u=4242&amp;t={found}" target="_blank"', html)
        self.assertLess(html.index(f"{LAPSE}one"), html.index(f"{LAPSE}two"))
        self.assertIn("ships #1, #2", html)  # "two" was on both ships
        self.assertNotIn("share=1", html)
        self.assertNotIn("bos", html)

    def test_without_hackatime_the_lapse_links_stay_and_telescreen_goes(self):
        ship(self.ada, lapse=f"{LAPSE}one")
        html = self.html(self.page_url)
        self.assertIn("Hackatime: not connected", html)
        self.assertIn(f'href="{LAPSE}one"', html)
        self.assertNotIn("telescreen", html)

    def test_no_timelapses_says_so(self):
        ship(self.ada)
        self.assertIn("no timelapses on their ships", self.html(self.page_url))

    def test_the_queue_projects_and_ships_tabs_link_each_person_with_hackatime(self):
        RSVP.objects.filter(pk=self.ada.pk).update(hackatime_id="4242")
        ship(self.ada)
        ship(self.bo)
        for url in (self.queue_url, f"/admin/reviews/projects/?week={SLUG}", "/admin/ships/"):
            html = self.html(url)
            self.assertEqual(html.count(f'href="{TELESCREEN}hackatime/overview?u=4242"'), 1, url)
            self.assertEqual(html.count(TELESCREEN), 1, url)  # Bo has no Hackatime id


class Cleanup(TestCase):
    def test_the_claim_system_is_gone(self):
        from django.apps import apps
        self.assertRaises(LookupError, apps.get_model, "competitions", "HoursClaim")
        response = self.client.get("/competitions/hour-detective/")
        self.assertNotIn("/hours/", response.content.decode())
        self.assertEqual(self.client.get("/competitions/hour-detective/hours/").status_code, 404)
        rules = self.client.get("/competitions/hour-detective/rules/").content.decode()
        self.assertIn("Your hours come from Hackatime automatically each time you ship.", rules)
        self.assertIn("Once the week closes and every ship is in, a person reviews your projects.", rules)
