from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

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
    path("auth/admin/", views.admin_signin, name="admin_signin"),
    path("auth/logout/", LogoutView.as_view(next_page="/"), name="logout"),
    path("admin/", views.dashboard_view, name="dashboard"),
    path("admin/visitors/<str:vid>/", views.visitor_view, name="visitor"),
]
