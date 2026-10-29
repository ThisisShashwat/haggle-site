from django.contrib import admin

from .models import RSVP, Event, Visitor


@admin.register(RSVP)
class RSVPAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "slack_id", "created", "signed_in_at", "slack_joined_at")
    search_fields = ("name", "email", "hca_email", "slack_id")


@admin.register(Visitor)
class VisitorAdmin(admin.ModelAdmin):
    list_display = ("id", "first_seen", "last_seen", "country", "device", "landing_path", "referrer")
    list_filter = ("country", "device")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("created", "name", "path", "visitor", "session")
    list_filter = ("name",)
