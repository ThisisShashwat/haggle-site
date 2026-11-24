from django.contrib.auth.views import LogoutView
from django.urls import path

from . import staff_views, views

urlpatterns = [
    path("t/", views.beacon, name="beacon"),
    path("join/", views.join, name="join"),
    path("rsvp/", views.submit, name="rsvp"),
    path("rsvp/done/", views.done, name="rsvp_done"),
    path("rsvp/slack/", views.join_slack, name="rsvp_slack"),
    path("auth/callback/", views.callback, name="signin_callback"),
    path("hackatime/connect/", views.hackatime_connect, name="hackatime_connect"),
    path("hackatime/callback/", views.hackatime_callback, name="hackatime_callback"),
    path("name/", views.pick_name, name="pick_name"),
    path("settings/", views.settings_page, name="settings"),
    path("i/<slug:code>/", views.invite, name="invite"),
    path("goal/", views.set_goal, name="set_goal"),
    path("auth/admin/", views.admin_signin, name="admin_signin"),
    path("auth/logout/", LogoutView.as_view(next_page="/"), name="logout"),
    path("admin/", staff_views.home, name="dashboard"),
    path("admin/metrics/", staff_views.metrics, name="metrics"),
    path("admin/metrics/<slug:view>/", staff_views.metrics, name="metrics_view"),
    path("admin/people/", staff_views.people, name="people"),
    path("admin/visitors/<str:vid>/", staff_views.journey, name="visitor"),
]
