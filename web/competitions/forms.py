import re
from functools import cached_property

from django import forms

from config import haggle

from . import images, lapse, lookups
from .models import names

MAX_PROJECTS = 10
MAX_LAPSE_LINKS = 20


SAVED = ("repo_url", "description", "hackatime_project", "lapse")  # on a re-ship, filled from the last ship
HACKATIME_DOWN = "We couldn't read your Hackatime projects. Try again in a minute."


class ShipForm(forms.Form):
    """The Ship tab's form. `last` is the person's own latest ship this week that isn't a draft: then the form starts
    from its values, its screenshot is reused unless a new one is chosen, and they say what they did since. `draft` is
    their own open draft (a press of Ship the checks stopped): its values go on top, so "Change the form" brings back
    what they typed, and its screenshot is the one reused. Every field is still posted and checked; only the reused
    screenshot comes from the server. `person` and `competition` say whose Hackatime projects may be picked."""

    repo_url = forms.URLField(max_length=200, assume_scheme="https")
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), min_length=20, max_length=2000,
                                  error_messages={"min_length": "Say what your model does, in at least 20 characters."})
    screenshot = forms.FileField(required=False)
    hackatime_project = forms.CharField(max_length=300, error_messages={"required": "Pick at least one Hackatime project."})
    lapse = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), max_length=2000, required=False)
    changes = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=2000, required=False)

    def __init__(self, *args, last=None, draft=None, person=None, competition=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.last, self.person, self.competition = last, person, competition
        self.kept = draft or last  # whose screenshot is used when none is chosen
        self.fields["screenshot"].required = self.kept is None
        self.fields["changes"].required = last is not None
        if last:
            self.initial = {name: getattr(last, name) for name in SAVED}
        if draft:
            self.initial |= {name: getattr(draft, name) for name in (*SAVED, "changes")}

    @cached_property
    def frozen(self):
        """Fields shown read-only, as last shipped: on a re-ship, each one still as saved and without an error. A kept
        screenshot shows as saved too, with Edit to choose another."""
        if self.last is None:
            return {"screenshot"} if self.kept and not self["screenshot"].errors else set()
        same = {name for name in SAVED if _same(self[name].value(), getattr(self.last, name)) and not self[name].errors}
        return same | ({"screenshot"} if not self["screenshot"].errors else set())

    def clean_repo_url(self):
        url = self.cleaned_data["repo_url"].strip().removesuffix("/").removesuffix(".git")
        if not re.fullmatch(haggle.SHIP_REPO_PATTERN, url):
            raise forms.ValidationError("Paste the link to your public GitHub repo, like https://github.com/you/hour-detective.")
        return url

    def clean_screenshot(self):
        """(bytes, content type) of a still PNG, JPEG or WebP no bigger than SCREENSHOT_MAX_MB, shrunk and re-encoded
        (images.py). None chosen: the one kept from their own draft or last ship, never anyone else's."""
        upload = self.cleaned_data["screenshot"]
        if not upload:
            return bytes(self.kept.screenshot), self.kept.screenshot_type
        if upload.size > haggle.SCREENSHOT_MAX_MB * 2**20:
            raise forms.ValidationError(f"Keep the screenshot under {haggle.SCREENSHOT_MAX_MB} MB.")
        try:
            return images.screenshot(upload.read())
        except images.Refused as refused:
            raise forms.ValidationError(str(refused)) from None

    def clean_hackatime_project(self):
        """One or more of the person's own Hackatime projects: each one's hours count from its own last ship, so none twice."""
        picked = names(self.cleaned_data["hackatime_project"])
        if not picked:
            raise forms.ValidationError("Pick at least one Hackatime project.")
        if len(picked) > MAX_PROJECTS or any(len(name) > 100 for name in picked):
            raise forms.ValidationError(f"Up to {MAX_PROJECTS} projects, each name under 100 characters.")
        return ", ".join(self._as_on_hackatime(picked))

    def _as_on_hackatime(self, picked):
        """The picked names in Hackatime's own spelling. Each must be one of the person's projects this week, read here
        with their own token, whatever the page sent. Hackatime is required to ship, so when it can't say, nothing goes."""
        if self.person is None:
            raise forms.ValidationError("Sign in first.")
        found = lookups.hackatime_projects(self.person, self.competition)
        if found is None:
            raise forms.ValidationError(HACKATIME_DOWN)
        theirs = {name.lower(): name for name, _ in found}
        unknown = [name for name in picked if name.lower() not in theirs]
        if unknown:
            raise forms.ValidationError(f"Not in your Hackatime this week: {', '.join(unknown)}. Pick from the list.")
        return [theirs[name.lower()] for name in picked]

    def clean_lapse(self):
        """Lapse timelapse links only (the checks read nothing else), each once, up to MAX_LAPSE_LINKS, and none that
        Lapse can't find. When Lapse is down they all go through: it's an optional backup."""
        links = list(dict.fromkeys(self.cleaned_data["lapse"].split()))
        if any(lapse.parse(link) is None for link in links):
            raise forms.ValidationError("Each link must be a Lapse timelapse, like https://lapse.hackclub.com/timelapse/...")
        if len(links) > MAX_LAPSE_LINKS:
            raise forms.ValidationError(f"Up to {MAX_LAPSE_LINKS} links.")
        found = lookups.timelapses([lapse.parse(link) for link in links])
        missing = [link for link, timelapse in zip(links, found) if timelapse.status == "not_found"]
        if missing:
            raise forms.ValidationError(f"Not found on Lapse: {' '.join(missing)}. A new timelapse shows up once Lapse has "
                                        "processed it. Remove the link or try again later.")
        return "\n".join(links)

    def clean_changes(self):
        """The week's first ship has nothing to compare with."""
        return self.cleaned_data["changes"] if self.last else ""


def _same(posted, saved):
    """A posted value is the saved one, whatever line endings the browser sent."""
    return str(posted or "").replace("\r\n", "\n").strip() == str(saved or "").strip()

