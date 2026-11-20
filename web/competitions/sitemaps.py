from urllib.parse import urlsplit

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from config import haggle

from . import catalog


class Pages(Sitemap):
    """The public pages search engines should know about. Admin, sign-in and RSVP steps stay out."""

    protocol = urlsplit(haggle.SITE_URL).scheme

    def get_domain(self, site=None):
        return urlsplit(haggle.SITE_URL).netloc  # same host as the canonical links, whatever host was asked

    def items(self):
        guides = [f"guide:{slug}" for _, _, slug in haggle.OUR_GUIDES if slug]
        return ["home", "prizes", "shop", "guides", "competitions", "privacy"] + guides + [c.slug for c in catalog.all_competitions()]

    def location(self, item):
        if item.startswith("guide:"):
            return reverse("guide", args=[item.removeprefix("guide:")])
        return reverse("overview", args=[item]) if catalog.get(item) else reverse(item)
