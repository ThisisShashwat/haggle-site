from django.urls import path
from django.views.generic import TemplateView

from . import review_views, runner_api, ship_views, staff_ships, views

urlpatterns = [
    path("admin/ships/", staff_ships.ships, name="ships"),
    path("admin/reviews/", review_views.queue, name="reviews"),
    path("admin/reviews/projects/", review_views.all_projects, name="review_projects"),
    path("admin/reviews/export.csv", review_views.export, name="reviews_export"),
    path("admin/reviews/ship/<int:pk>/release/", review_views.release, name="review_release"),
    path("admin/reviews/ship/<int:pk>/reject/", review_views.reject, name="review_reject"),
    path("admin/reviews/<int:rsvp_id>/<slug:slug>/", review_views.review, name="review"),
    path("ships/<int:pk>/", ship_views.ship, name="ship"),
    path("ships/<int:pk>/screenshot/", ship_views.screenshot, name="ship_screenshot"),
    path("ships/<int:pk>/go/", ship_views.go, name="ship_go"),
    path("ships/<int:pk>/check/", ship_views.check_again, name="ship_check"),
    path("competitions/<slug:slug>/submit/", ship_views.submit, name="submit"),
    path("competitions/<slug:slug>/hackatime-projects/", ship_views.hackatime_projects, name="hackatime_projects"),
    path("ships/<int:pk>/try/", ship_views.try_ship, name="ship_try"),
    path("tries/<str:key>/", ship_views.trial_status, name="trial"),
    path("runner/claim/", runner_api.claim, name="runner_claim"),
    path("runner/trials/claim/", runner_api.trial_claim, name="runner_trial_claim"),
    path("runner/trials/result/", runner_api.trial_result, name="runner_trial_result"),
    path("runner/result/", runner_api.result, name="runner_result"),
    path("runner/data/<slug:slug>/test.csv", runner_api.test_data, name="runner_test_data"),
    path("runner/data/<slug:slug>/demo.csv", runner_api.demo_data, name="runner_demo_data"),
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
]

for tab in ("data", "leaderboard", "rules"):
    urlpatterns.append(path(f"competitions/<slug:slug>/{tab}/", views.detail, {"tab": tab}, name=tab))
