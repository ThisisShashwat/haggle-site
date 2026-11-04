from django.conf import settings
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path
from django.views.generic import RedirectView, TemplateView

from competitions.sitemaps import Pages

urlpatterns = [
    path("robots.txt", TemplateView.as_view(template_name="robots.txt", content_type="text/plain")),
    path("sitemap.xml", sitemap, {"sitemaps": {"pages": Pages}}),
    # Django's own admin holds the raw tables. Its login goes through Hack Club sign-in too.
    path("admin/db/login/", RedirectView.as_view(pattern_name="admin_signin")),
    path("admin/db/", admin.site.urls),
    path("", include("rsvp.urls")),
    path("", include("competitions.urls")),
]

if settings.DEBUG:
    urlpatterns.append(path("__reload__/", include("django_browser_reload.urls")))
