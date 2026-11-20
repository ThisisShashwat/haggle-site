import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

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
    """Uses a made-up file in a temp folder, never the real data."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "hour-detective").mkdir()
        (Path(folder.name) / "hour-detective" / "train.csv").write_text("project_id,hours_spent")
        (Path(folder.name) / "hour-detective" / "secret.csv").write_text("hidden")
        override = override_settings(PUBLIC_DATA_DIR=Path(folder.name))
        override.enable()
        self.addCleanup(override.disable)

    def test_listed_file_downloads(self):
        response = self.client.get("/competitions/hour-detective/data/train.csv")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="train.csv"')
        self.assertEqual(b"".join(response.streaming_content), b"project_id,hours_spent")

    def test_unlisted_or_missing_files_404(self):
        for name in ("secret.csv", "starter.ipynb", "..%2Fhour-detective%2Ftrain.csv"):
            self.assertEqual(self.client.get(f"/competitions/hour-detective/data/{name}").status_code, 404)

    def test_data_tab_links_present_files_only(self):
        response = self.client.get("/competitions/hour-detective/data/")
        self.assertContains(response, 'href="/competitions/hour-detective/data/train.csv"')
        self.assertNotContains(response, 'href="/competitions/hour-detective/data/secret.csv"')
        self.assertContains(response, 'href="/competitions/hour-detective/starter.zip"')


class Week1Pages(TestCase):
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
        self.assertContains(rules, "Data about Hack Club projects")
        self.assertContains(rules, "More than 60 minutes of coding without a commit")
        self.assertContains(rules, "Hackatime is required")
        self.assertContains(rules, "https://lapse.hackclub.com")
        ship = self.client.get("/competitions/hour-detective/submit/")
        for text in ("What we run", "project_id,hours_spent", "Shipping opens Monday 23 Nov.", "Playable URL", "Screenshot", "Hackatime project", "Lapse timelapses"):
            self.assertContains(ship, text)

    def test_hidden_podium_marks_leak_nothing(self):
        board = self.client.get("/competitions/hour-detective/leaderboard/").content.decode()
        for secret in ("700 hrs", "1,000 hrs", "Raspberry Pi 5", "2 tickets"):
            self.assertNotIn(secret, board)
        self.assertEqual(board.count("???"), 2)


class StarterAndGuides(TestCase):
    def test_starter_kit_zip_has_the_code_and_the_data_this_server_has(self):
        import io
        import zipfile

        def names():
            response = self.client.get("/competitions/hour-detective/starter.zip")
            return zipfile.ZipFile(io.BytesIO(response.content)).namelist()

        with tempfile.TemporaryDirectory() as folder, override_settings(PUBLIC_DATA_DIR=Path(folder)):
            without_data = names()
            (Path(folder) / "hour-detective").mkdir()
            (Path(folder) / "hour-detective" / "train.csv").write_text("project_id,hours_spent")  # made up, never real data
            with_data = names()
        for name in ("predict.py", "starter.ipynb", "requirements.txt", "README.md", ".gitignore"):
            self.assertIn(f"hour-detective/{name}", without_data)
        self.assertNotIn("hour-detective/train.csv", without_data)
        self.assertIn("hour-detective/train.csv", with_data)
        self.assertEqual(self.client.get("/competitions/nope/starter.zip").status_code, 404)

    def test_guides_render_and_unknown_guides_404(self):
        self.assertContains(self.client.get("/guides/setup/"), "https://hackatime.hackclub.com/docs/editors/vs-code")
        self.assertContains(self.client.get("/guides/first-ship/"), "predict.py")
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
        for path in ("/", "/prizes/", "/shop/", "/guides/", "/competitions/", "/privacy/", "/competitions/hour-detective/"):
            self.assertIn(f"<loc>https://haggle.hackclub.com{path}</loc>", xml)
        self.assertNotIn("/admin/", xml)
