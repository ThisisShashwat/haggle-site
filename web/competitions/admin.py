from django import forms
from django.contrib import admin, messages

from . import catalog, keys, scoring, ships
from .models import AnswerKey, HoursClaim, Ship


class AnswerKeyForm(forms.ModelForm):
    """Upload the hidden rows (answers included) and train.csv, which the playable pages' demo projects come from.
    Both are checked; the public share of the hidden rows is drawn here at random."""

    competition = forms.ChoiceField(choices=lambda: [(c.slug, c.title) for c in catalog.all_competitions()])
    hidden_file = forms.FileField(help_text="The hidden rows as a CSV: every train.csv column, answers included.")
    train_file = forms.FileField(help_text="The public train.csv. 20 of its projects become the demo on every ship's page.")

    class Meta:
        model = AnswerKey
        fields = ["competition"]

    def clean(self):
        data = super().clean()
        competition = catalog.get(data.get("competition"))
        if competition and data.get("hidden_file") and data.get("train_file"):
            try:
                self.built = keys.build(competition, data["hidden_file"].read().decode("utf-8-sig"),
                                        data["train_file"].read().decode("utf-8-sig"))
            except (scoring.Invalid, UnicodeDecodeError) as problem:
                raise forms.ValidationError(str(problem)) from None
        return data


@admin.register(AnswerKey)
class AnswerKeyAdmin(admin.ModelAdmin):
    """Never shows the answers or test.csv, only their size. Uploading again replaces both; rescoring is a Ship action."""

    form = AnswerKeyForm
    list_display = ("competition", "hidden_rows", "demo_rows", "uploaded")
    readonly_fields = ("hidden_rows", "demo_rows", "uploaded")

    def get_fields(self, request, obj=None):
        return ["competition", "hidden_file", "train_file", "hidden_rows", "demo_rows", "uploaded"]

    def save_model(self, request, obj, form, change):
        keys.fill(obj, form.built)
        super().save_model(request, obj, form, change)


@admin.register(Ship)
class ShipAdmin(admin.ModelAdmin):
    list_display = ("pk", "rsvp", "competition", "status", "public_score", "private_score", "attempts", "created")
    list_filter = ("status", "competition", "error_code")
    search_fields = ("repo_url", "rsvp__name", "rsvp__display_name", "rsvp__email")
    exclude = ("screenshot", "predictions")
    readonly_fields = ("rsvp", "competition", "created", "status", "attempts", "worker", "claimed_at", "finished_at",
                       "seconds", "commit", "error_code", "error", "install_log", "log", "public_score", "private_score", "demo")
    actions = ["requeue", "rescore"]

    @admin.action(description="Run again (back in the queue)")
    def requeue(self, request, queryset):
        count = queryset.exclude(status=Ship.RUNNING).update(status=Ship.QUEUED, error_code="", error="", attempts=0)
        messages.info(request, f"{count} ships back in the queue.")

    @admin.action(description="Rescore stored predictions against the current hidden rows")
    def rescore(self, request, queryset):
        done = 0
        for ship in queryset.exclude(predictions=b""):
            ships.rescore(ship, catalog.get(ship.competition))
            done += 1
        messages.info(request, f"{done} ships rescored.")


@admin.register(HoursClaim)
class HoursClaimAdmin(admin.ModelAdmin):
    """For fixing a decision after the fact. Reviews happen at /admin/reviews/."""

    list_display = ("pk", "rsvp", "competition", "status", "hours", "tracked_hours", "approved_hours", "sent_at", "reviewed_at")
    list_filter = ("status", "competition")
    search_fields = ("rsvp__name", "rsvp__display_name", "rsvp__email", "rsvp__slack_id")
    readonly_fields = ("rsvp", "competition", "hackatime_projects", "lapse_links", "hours", "tracked_hours", "checks", "sent_at",
                       "reviewed_at", "reviewed_by")
