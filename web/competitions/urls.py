from django.urls import path
from django.views.generic import TemplateView

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("prizes/", views.prizes, name="prizes"),
    path("shop/", views.shop, name="shop"),
    path("guides/", views.guides, name="guides"),
    path("guides/<slug:slug>/", views.guide, name="guide"),
    path("privacy/", TemplateView.as_view(template_name="competitions/privacy.html"), name="privacy"),
    path("credits/", TemplateView.as_view(template_name="competitions/credits.html"), name="credits"),
    path("leaderboard/", views.current_leaderboard, name="current_leaderboard"),
    path("competitions/", views.competition_list, name="competitions"),
    path("competitions/<slug:slug>/", views.detail, name="overview"),
    path("competitions/<slug:slug>/data/<str:name>", views.download, name="download"),
    path("competitions/<slug:slug>/starter.zip", views.starter_kit, name="starter_kit"),
]

for tab in ("data", "leaderboard", "rules", "submit"):
    urlpatterns.append(path(f"competitions/<slug:slug>/{tab}/", views.detail, {"tab": tab}, name=tab))
