from django.contrib import admin, messages

from . import pii
from .models import RSVP, Event, Visitor
from .views import is_admin

# Django's own admin (/admin/db/) uses the same rule as the dashboard: Hack Club sign-in plus the allowlist.
admin.site.has_permission = is_admin


@admin.register(RSVP)
class RSVPAdmin(admin.ModelAdmin):
    """The encrypted PII and the Hackatime token are not editable fields, so no page here shows them (rsvp/pii.py)."""

    list_display = ("name", "email", "slack_id", "created", "signed_in_at", "slack_joined_at")
    search_fields = ("name", "email", "hca_email", "slack_id", "hca_id")
    actions = ["forget_pii"]

    @admin.action(description="Delete their encrypted details for HQ (birthday, address, names, GitHub username, Hackatime token)")
    def forget_pii(self, request, queryset):
        """For a deletion request (docs/20-pii.md). The account itself stays; deleting the RSVP removes everything. With
        HCA_PII_SCOPES on, they can't ship again until they sign in again."""
        messages.info(request, f"Deleted the personal data of {pii.forget(queryset)} people.")


@admin.register(Visitor)
class VisitorAdmin(admin.ModelAdmin):
    list_display = ("id", "hca_id", "first_seen", "last_seen", "country", "device", "landing_path", "referrer")
    list_filter = ("country", "device")
    search_fields = ("id", "hca_id")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("created", "name", "path", "visitor", "session")
    list_filter = ("name",)
