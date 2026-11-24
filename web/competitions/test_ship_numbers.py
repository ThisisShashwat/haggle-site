"""Each person's own ship numbers: #1 is their first shipped ship of the week, and the internal id only ever shows in
a URL (docs/17-runner.md, "Security model")."""

import importlib
from datetime import timedelta
from types import SimpleNamespace

from django.apps import apps
from django.test import TestCase, override_settings
from django.utils import timezone

from rsvp.models import RSVP

from . import catalog, issues, notify, preflight, ships, testing
from .models import Ship
from .test_preflight import URL, Pressing, Running
from .test_ships import TOKEN, make_ship

BACKFILL = importlib.import_module("competitions.migrations.0011_ship_number")
WEEK = catalog.get("hour-detective")
RANDOM_ID = 6_236_885_332


def person(email, name):
    return RSVP.objects.create(email=email, name=name, display_name=name.split()[0], hca_id=f"ident!{email}", hackatime_connected_at=timezone.now(), signed_in_at=timezone.now())


def draft_with(rsvp, **fields):
    return make_ship(rsvp, status=Ship.DRAFT, checked_at=timezone.now(), **fields)


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class Numbering(Pressing):
    def test_numbers_start_at_one_and_count_up_with_each_shipped_ship(self):
        fakes = testing.offline(self)
        first = self.ship()
        Ship.objects.filter(pk=first.pk).update(status=Ship.SCORED, public_score=0.7)  # scored, so the next one may go
        fakes["snapshot"].return_value = testing.snapshot(commit="c" * 40)
        second = self.ship()
        self.assertEqual([(s.status, s.number) for s in (first, second)], [(Ship.QUEUED, 1), (Ship.QUEUED, 2)])

    def test_a_draft_has_no_number_and_the_page_says_draft(self):
        testing.offline(self, snap=testing.snapshot(status="missing", commit="", tree=[], files={}))
        ship = self.ship()
        self.assertEqual((ship.status, ship.number), (Ship.DRAFT, None))
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, "Draft, ")
        self.assertNotContains(page, "Ship #")

    def test_a_held_ship_was_shipped_so_it_gets_a_number(self):
        suspicious = {"code": "suspicious_code", "by": "ai", "certain": True, "file": "predict.py", "line": 3, "kind": "mining"}
        held = draft_with(self.rsvp, findings=[suspicious])
        self.assertIsNone(preflight.go(held, WEEK))
        held.refresh_from_db()
        self.assertEqual((held.status, held.number), (Ship.HELD, 1))

    def test_a_ship_that_cannot_go_gets_no_number(self):
        blocked = draft_with(self.rsvp, findings=[{"code": "repo_missing", "by": "rule"}])
        self.assertTrue(preflight.go(blocked, WEEK))
        blocked.refresh_from_db()
        self.assertEqual((blocked.status, blocked.number), (Ship.DRAFT, None))

    def test_two_people_each_have_a_number_one(self):
        bo = person("b@example.com", "Bo Peep")
        mine, theirs = draft_with(self.rsvp), draft_with(bo)
        for ship in (mine, theirs):
            self.assertIsNone(preflight.go(ship, WEEK))
            ship.refresh_from_db()
        self.assertEqual([mine.number, theirs.number], [1, 1])

    def test_each_week_starts_again_at_one(self):
        for number in (1, 2):
            Ship.objects.create(competition="another-week", rsvp=self.rsvp, number=number, repo_url="https://github.com/a/b", description="x", screenshot=b"", screenshot_type="image/png")
        self.assertEqual(ships.next_number(self.rsvp, WEEK), 1)
        self.assertEqual(ships.next_number(self.rsvp, SimpleNamespace(slug="another-week")), 3)

    def test_a_ship_deleted_in_the_admin_never_makes_a_number_repeat(self):
        first, second = make_ship(self.rsvp, status=Ship.SCORED), make_ship(self.rsvp)
        first.delete()
        self.assertEqual((second.number, ships.next_number(self.rsvp, WEEK)), (2, 3))

    def test_same_commit_names_the_earlier_ship_by_its_number_not_its_id(self):
        testing.offline(self)
        make_ship(self.rsvp, status=Ship.SCORED, public_score=0.7)
        make_ship(self.rsvp, id=RANDOM_ID, status=Ship.SCORED, commit=testing.COMMIT, public_score=0.7)
        ship = self.ship()
        self.assertEqual(ship.status, Ship.DRAFT)
        page = self.client.get(f"/ships/{ship.pk}/")
        self.assertContains(page, f"Nothing changed since ship #2 (commit {testing.COMMIT[:7]})")
        self.assertNotContains(page, str(RANDOM_ID))


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class OnThePages(Pressing):
    def setUp(self):
        super().setUp()
        make_ship(self.rsvp, status=Ship.SCORED, public_score=0.5)
        make_ship(self.rsvp, status=Ship.SCORED, public_score=0.4)
        make_ship(self.rsvp, id=RANDOM_ID, status=Ship.SCORED, public_score=0.3)

    def test_the_ship_page_says_its_number_and_never_its_id(self):
        page = self.client.get(f"/ships/{RANDOM_ID}/")
        self.assertContains(page, "Ship #3")
        self.assertNotContains(page, f"#{RANDOM_ID}")
        self.assertNotContains(page, f"Ship {RANDOM_ID}")

    def test_your_ships_lists_numbers_and_links_by_id(self):
        page = self.client.get(URL)
        for number in (1, 2, 3):
            self.assertContains(page, f">#{number}</a>")
        self.assertContains(page, f'href="/ships/{RANDOM_ID}/" class="link font-bold">#3</a>')
        self.assertNotContains(page, f"#{RANDOM_ID}")

    def test_only_the_id_opens_a_ship(self):
        self.assertEqual(self.client.get(f"/ships/{RANDOM_ID}/").status_code, 200)
        for number in (1, 2, 3):
            self.assertEqual(self.client.get(f"/ships/{number}/").status_code, 404)


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class InSlack(Running):
    def test_the_dm_says_the_number_of_the_ship_and_of_the_best_one(self):
        best = make_ship(self.rsvp, id=RANDOM_ID, status=Ship.SCORED, public_score=0.0001)
        ship = self.run_ship(self.good())
        text = self.dm.call_args.args[1]
        self.assertIn("Your ship #2 for Hour Detective is scored", text)
        self.assertIn("Your best is still ship #1, #1 on the live board.", text)
        self.assertIn(f"/ships/{ship.pk}/|Play against your model>", text)
        self.assertNotIn(f"#{ship.pk}", text)
        self.assertNotIn(f"#{best.pk}", text)

    def test_a_new_best_says_its_own_number_and_rank(self):
        make_ship(self.rsvp, status=Ship.SCORED, public_score=10)
        ship = self.run_ship(self.good())
        text = self.dm.call_args.args[1]
        self.assertIn("Your ship #2 for Hour Detective is scored", text)
        self.assertIn("You're #1 on the live board.", text)
        self.assertNotIn("still", text)

    def test_a_failed_ship_dm_says_the_number(self):
        ship = self.run_ship({"error": "no_predict"})
        text = self.dm.call_args.args[1]
        self.assertIn("Your ship #1 for Hour Detective didn't run.", text)
        self.assertNotIn(f"#{ship.pk}", text)

    def test_the_staff_lines_say_the_number_next_to_the_name_and_link_by_id(self):
        shipped = make_ship(self.rsvp, id=RANDOM_ID)
        notify.shipped(shipped)
        line = self.staff.call_args.args[0]
        self.assertIn(f"/ships/{RANDOM_ID}/|ship #1> by `Ada Lovelace`", line)
        self.assertNotIn(f"#{RANDOM_ID}", line)

    def test_the_after_run_alert_starts_with_a_warning_emoji(self):
        ship = make_ship(self.rsvp, status=Ship.QUEUED)
        notify.finished(ship, [{"code": "lapse_not_theirs", "by": "rule"}])
        self.assertTrue(self.staff.call_args.args[0].startswith(":warning: Flagged: "))

    def test_a_held_ship_is_announced_with_its_number(self):
        held = make_ship(self.rsvp, id=RANDOM_ID, status=Ship.HELD)
        notify.shipped(held)
        line = self.staff.call_args.args[0]
        self.assertIn(f"/ships/{RANDOM_ID}/|ship #1> by `Ada Lovelace`", line)
        self.assertNotIn(f"#{RANDOM_ID}", line)


class Backfill(TestCase):
    """The migration's two functions, on the real models."""

    def setUp(self):
        self.start = timezone.now() - timedelta(hours=1)

    def old(self, rsvp, minutes, **fields):
        """A ship from before numbers existed, shipped `minutes` after the start."""
        return make_ship(rsvp, number=None, created=self.start + timedelta(minutes=minutes), **fields)

    def test_every_shipped_ship_is_numbered_by_created_then_id_for_its_person_and_week(self):
        ada, bo = person("a@example.com", "Ada Lovelace"), person("b@example.com", "Bo Peep")
        late = self.old(ada, 30, id=1_000_000_001)
        tied_high = self.old(ada, 10, id=1_000_000_009)
        tied_low = self.old(ada, 10, id=1_000_000_002)
        failed = self.old(ada, 20, status=Ship.FAILED)
        draft = self.old(ada, 40, status=Ship.DRAFT)
        elsewhere = self.old(ada, 5, competition="another-week")
        theirs = self.old(bo, 50)
        expected = {tied_low: 1, tied_high: 2, failed: 3, late: 4, draft: None, elsewhere: 1, theirs: 1}
        for _ in range(2):  # running it again changes nothing
            BACKFILL.number_ships(apps, None)
            self.assertEqual({ship: Ship.objects.get(pk=ship.pk).number for ship in expected}, expected)

    def test_a_blocked_drafts_same_commit_finding_gets_the_earlier_ships_number(self):
        ada = person("a@example.com", "Ada Lovelace")
        earlier = make_ship(ada, id=RANDOM_ID)
        old = {"code": "same_commit", "by": "rule", "ship": earlier.pk, "commit": "aaaaaaa"}
        draft = draft_with(ada, findings=[old, {"code": "no_predict", "by": "rule"}])
        BACKFILL.number_findings(apps, None)
        draft.refresh_from_db()
        self.assertEqual(draft.findings, [old | {"number": 1}, {"code": "no_predict", "by": "rule"}])
        self.assertNotIn(str(RANDOM_ID), issues.text(draft.findings[0]))
