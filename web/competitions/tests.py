from django.test import TestCase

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
    def test_home_shows_the_three_kinds(self):
        response = self.client.get("/")
        for text in ("Three ways to win", "Shop", "Leaderboard", "Roadmap", "The black market", "Black market ticket"):
            self.assertContains(response, text)

    def test_prizes_page_shows_ladder_roadmap_and_shop(self):
        response = self.client.get("/prizes/")
        for text in ('id="leaderboard"', 'id="roadmap"', 'id="shop"', "#1 gets 2 tickets", "150 hrs", "after your first 2 each week"):
            self.assertContains(response, text)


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
