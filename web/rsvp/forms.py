import re

from django import forms

from competitions import ai
from config import haggle

from .models import RSVP

NAME = re.compile(r"[A-Za-z0-9 ._-]{2,30}")  # ASCII only: Unicode lookalikes could pass for a top player or staff


class NameForm(forms.Form):
    """The name the leaderboard shows. Asked once, right after Hackatime connects; changed on the settings page.
    `person` is who is picking it: a name someone else already uses (case aside) is refused."""

    display_name = forms.CharField(max_length=30)

    def __init__(self, *args, person=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.person = person

    def clean_display_name(self):
        name = " ".join(self.cleaned_data["display_name"].split())
        if not NAME.fullmatch(name):
            raise forms.ValidationError("2 to 30 letters, numbers, spaces, dots, dashes or underscores.")
        others = RSVP.objects.exclude(pk=self.person.pk) if self.person else RSVP.objects.all()
        if others.filter(display_name__iexact=name).exists():
            raise forms.ValidationError("Someone already has that name. Pick another.")
        if ai.inappropriate_name(name):  # last, so a typo or a taken name never waits on the AI
            raise forms.ValidationError("Pick a different name.")
        return name


class GoalForm(forms.Form):
    """A weekly hours goal: above the hours a project needs to count, so that mark always sits inside the bar."""

    hours = forms.IntegerField(min_value=haggle.PROJECT_MIN_HOURS + 1, max_value=haggle.GOAL_MAX_HOURS)
