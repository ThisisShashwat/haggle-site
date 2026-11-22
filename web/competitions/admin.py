import gzip

from django import forms
from django.contrib import admin, messages
from django.utils import timezone

from config import haggle

from . import catalog, scoring, ships
from .models import AnswerKey, Ship


class AnswerKeyForm(forms.ModelForm):
    """Upload the hidden rows (with their answers) and the demo rows (public projects from train.csv, answers
    included). Both files are checked; the public share of the hidden rows is drawn here at random."""

    competition = forms.ChoiceField(choices=lambda: [(c.slug, c.title) for c in catalog.all_competitions()])
    hidden_file = forms.FileField(help_text="The hidden rows as a CSV: every train.csv column, answers included.")
    demo_file = forms.FileField(help_text="10 to 30 public projects from train.csv for the playable pages "
                                          "(tools/runner/make_demo_rows.py picks them).")

    class Meta:
        model = AnswerKey
        fields = ["competition"]

    def clean(self):
        data = super().clean()
        competition = catalog.get(data.get("competition"))
        if competition and data.get("hidden_file") and data.get("demo_file"):
            try:
                self.built = scoring.build_key(data["hidden_file"].read().decode("utf-8-sig"),
                                               data["demo_file"].read().decode("utf-8-sig"), competition, haggle.PUBLIC_SHARE)
            except (scoring.Invalid, UnicodeDecodeError) as problem:
                raise forms.ValidationError(str(problem)) from None
        return data


@admin.register(AnswerKey)
class AnswerKeyAdmin(admin.ModelAdmin):
    """Never shows the answers or test.csv, only their size. Uploading again replaces both and rescoring is a separate action."""

    form = AnswerKeyForm
    list_display = ("competition", "hidden_rows", "demo_rows", "uploaded")
    readonly_fields = ("hidden_rows", "demo_rows", "uploaded")

    def get_fields(self, request, obj=None):
        return ["competition", "hidden_file", "demo_file", "hidden_rows", "demo_rows", "uploaded"]

    def save_model(self, request, obj, form, change):
        built = form.built
        obj.features, obj.answers, obj.demo = (gzip.compress(built[k].encode()) for k in ("features", "answers", "demo"))
        obj.hidden_rows, obj.demo_rows = built["hidden_rows"], built["demo_rows"]
        if change:
            obj.uploaded = timezone.now()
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
