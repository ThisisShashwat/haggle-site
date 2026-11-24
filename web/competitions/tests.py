from unittest import mock

from django.core.cache import cache
from django.test import TestCase

from config import haggle

from .test_ships import week_around_now, week_over
from .views import _coins


class Shop(TestCase):
    def test_coins_round_up(self):
        self.assertEqual(_coins(399, 4.5), 89)
        self.assertEqual(_coins(180, 4.5), 40)

    def test_shop_page_shows_locked_black_market(self):
        response = self.client.get("/shop/")
        self.assertContains(response, "The black market")
        self.assertContains(response, "Ticket only")


class Prizes(TestCase):
    def test_home_shows_stickers_fee_podium_and_shop(self):
        response = self.client.get("/")
        for text in ("Code more. Win prizes.", "Ship 5+ hrs, get free stickers.", "are the fee", "The black market", "Black market ticket"):
            self.assertContains(response, text)

    def test_prizes_page_shows_fee_ladder_and_shop_without_roadmap(self):
        response = self.client.get("/prizes/")
        for text in ('id="leaderboard"', 'id="shop"', "First stop: 200 hrs.", "Coming soon",
                     "Your first 2 hrs each week are the fee", "every hour after the fee is 1 coin", "Spend your coins in the shop"):
            self.assertContains(response, text)
        for hidden in ("Roadmap", "#1 gets 2 tickets", "700 hrs", "1,000 hrs"):
            self.assertNotContains(response, hidden)


class Downloads(TestCase):
    def test_data_tab_links_the_public_release(self):
        response = self.client.get("/competitions/hour-detective/data/")
        release = "https://github.com/ThisisShashwat/haggle-data/releases/download/hour-detective/"
        self.assertContains(response, f'href="{release}train.csv"')
        self.assertNotContains(response, "starter")
        self.assertEqual(self.client.get("/competitions/hour-detective/starter.zip").status_code, 404)  # served from GitHub now


class Week1Pages(TestCase):
    def setUp(self):
        cache.clear()  # the participant count is cached for a minute; earlier tests may have filled it

    def test_leaderboard_shows_the_hours_target_and_rules(self):
        response = self.client.get("/competitions/hour-detective/leaderboard/")
        for text in ("Everyone's hours this week", "200 hrs together unlocks the first prize.", "Ties go to the earlier ship"):
            self.assertContains(response, text)

    def test_live_site_shows_no_made_up_players(self):
        """Tests run with DEBUG off, like the live site: no mock players, entries or hours."""
        board = self.client.get("/competitions/hour-detective/leaderboard/")
        self.assertContains(board, "No ships yet")
        self.assertNotContains(board, "<table")
        self.assertContains(board, '<p class="text-2xl font-bold tabular-nums">0 <span')
        self.assertContains(self.client.get("/competitions/hour-detective/"), '<div class="stat-value text-2xl">0</div>')

    def test_rules_and_ship_say_code(self):
        rules = self.client.get("/competitions/hour-detective/rules/")
        self.assertContains(rules, "Data we didn't give you")
        self.assertContains(rules, "Fraud")
        self.assertNotContains(rules, "ships list")
        self.assertContains(rules, "More than 60 minutes of coding without a commit")
        self.assertContains(rules, "Hackatime is required")
        self.assertContains(rules, "https://lapse.hackclub.com")
        self.assertContains(rules, "Your first ship each week needs at least 30 minutes on it")  # FIRST_SHIP_MINUTES
        self.assertContains(rules, "counts only with 2 hours across its ships that week")  # PROJECT_MIN_HOURS
        ship = self.client.get("/competitions/hour-detective/submit/")
        for text in ("What we run", "project_id,hours_spent", "Join haggle to ship.", "No playable URL to make", "Screenshot", "Hackatime project", "Lapse timelapses"):
            self.assertContains(ship, text)

    def test_hidden_podium_marks_leak_nothing(self):
        board = self.client.get("/competitions/hour-detective/leaderboard/").content.decode()
        for secret in ("700 hrs", "1,000 hrs", "Raspberry Pi 5", "2 tickets"):
            self.assertNotIn(secret, board)
        self.assertEqual(board.count("???"), 2)


class StarterAndGuides(TestCase):
    def test_guides_render_and_unknown_guides_404(self):
        self.assertContains(self.client.get("/guides/setup/"), "https://hackatime.hackclub.com/docs/editors/vs-code")
        self.assertContains(self.client.get("/guides/first-ship/"), "predict.py")
        self.assertEqual(self.client.get("/guides/host/").status_code, 404)  # retired: haggle makes every playable page
        self.assertEqual(self.client.get("/guides/nope/").status_code, 404)

    def test_week_1_is_tagged_beginner_friendly(self):
        self.assertContains(self.client.get("/competitions/hour-detective/"), "Beginner friendly")
        self.assertContains(self.client.get("/"), "Beginner friendly")


class Seo(TestCase):
    def test_home_has_share_preview_tags(self):
        html = self.client.get("/prizes/").content.decode()
        self.assertIn('<meta property="og:image" content="https://haggle.hackclub.com/static/share.png">', html)
        self.assertIn('<link rel="canonical" href="https://haggle.hackclub.com/prizes/">', html)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', html)

    def test_robots_points_to_sitemap_and_hides_private_paths(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response["Content-Type"], "text/plain")
        self.assertIn(b"Disallow: /admin/", response.content)
        self.assertIn(b"Sitemap: https://haggle.hackclub.com/sitemap.xml", response.content)

    def test_sitemap_lists_public_pages_only(self):
        xml = self.client.get("/sitemap.xml").content.decode()
        for path in ("/", "/prizes/", "/shop/", "/guides/", "/competitions/", "/competitions/hour-detective/"):
            self.assertIn(f"<loc>https://haggle.hackclub.com{path}</loc>", xml)
        self.assertNotIn("/admin/", xml)


class SidebarShipButton(TestCase):
    """A primary Ship button at the top of the sidebar, which is also the phone's menu drawer, linking to the open
    week's Ship tab; nothing when no week is open."""

    SHIP = '<a href="/competitions/hour-detective/submit/" class="btn btn-primary'

    def setUp(self):
        cache.clear()

    def drawer(self, url="/"):
        """The drawer's markup: the one place the sidebar is included."""
        page = self.client.get(url).content.decode()
        return page[page.index('<div class="drawer-side'):]

    def test_it_is_in_the_drawer_on_every_page_while_a_week_is_open(self):
        with mock.patch.object(haggle, "WEEK_1", week_around_now()):
            for url in ("/", "/prizes/", "/competitions/hour-detective/data/", "/guides/first-ship/"):
                with self.subTest(url):
                    drawer = self.drawer(url)
                    self.assertIn(self.SHIP, drawer)
                    self.assertLess(drawer.index(self.SHIP), drawer.index('href="/competitions/"'))  # above the menu

    def test_signed_out_visitors_get_it_too(self):
        with mock.patch.object(haggle, "WEEK_1", week_around_now()):
            drawer = self.drawer()
        self.assertRegex(drawer, r'(?s)data-track="ship-sidebar"><svg.*?</svg> Ship</a>')

    def test_no_button_when_no_week_is_open(self):
        for label, patches in (("over", {"WEEK_1": week_over()}), ("not launched", {"LAUNCHED": False})):
            with self.subTest(label), mock.patch.multiple(haggle, **patches):
                self.assertNotIn("/submit/", self.drawer())
