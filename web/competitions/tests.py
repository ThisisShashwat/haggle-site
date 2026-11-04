from django.test import TestCase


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
        for path in ("/", "/prizes/", "/guides/", "/competitions/", "/privacy/", "/competitions/hour-detective/"):
            self.assertIn(f"<loc>https://haggle.hackclub.com{path}</loc>", xml)
        self.assertNotIn("/admin/", xml)
