from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("competitions/", views.competition_list, name="competitions"),
    path("competitions/<slug:slug>/", views.overview, name="overview"),
    path("competitions/<slug:slug>/data/", views.data, name="data"),
    path("competitions/<slug:slug>/leaderboard/", views.standings, name="leaderboard"),
    path("competitions/<slug:slug>/rules/", views.rules, name="rules"),
    path("competitions/<slug:slug>/submit/", views.submit, name="submit"),
]
