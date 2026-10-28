from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("prizes/", views.prizes, name="prizes"),
    path("guides/", views.guides, name="guides"),
    path("leaderboard/", views.current_leaderboard, name="current_leaderboard"),
    path("competitions/", views.competition_list, name="competitions"),
    path("competitions/<slug:slug>/", views.detail, name="overview"),
]

for tab in ("data", "leaderboard", "rules", "submit"):
    urlpatterns.append(path(f"competitions/<slug:slug>/{tab}/", views.detail, {"tab": tab}, name=tab))
