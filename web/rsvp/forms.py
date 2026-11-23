import re

from django import forms

NAME = re.compile(r"[\w .\-]{2,30}")


class NameForm(forms.Form):
    """The name the leaderboard shows. Asked once, right after Hackatime connects; changed on the settings page."""

    display_name = forms.CharField(max_length=30)

    def clean_display_name(self):
        name = " ".join(self.cleaned_data["display_name"].split())
        if not NAME.fullmatch(name):
            raise forms.ValidationError("2 to 30 letters, numbers, spaces, dots, dashes or underscores.")
        return name
