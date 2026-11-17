from django.test import TestCase

from .views import BLACK_MARKET_LOOKS, _coins


class Shop(TestCase):
    def test_coins_round_up(self):
        self.assertEqual(_coins(399, 4.5), 89)
        self.assertEqual(_coins(180, 4.5), 40)

    def test_shop_page_shows_locked_black_market(self):
        response = self.client.get("/shop/")
        self.assertContains(response, "The black market")
        self.assertContains(response, "Ticket only")

    def test_every_draft_look_renders(self):
        for look in BLACK_MARKET_LOOKS + ("not-a-look",):
            self.assertContains(self.client.get(f"/shop/?look={look}"), 'data-section="black-market"')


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
