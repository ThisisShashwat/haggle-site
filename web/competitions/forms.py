import re

from django import forms

from config import haggle

# The first bytes of the image types we accept. Checked instead of trusting the browser's content type,
# so nobody can upload HTML or SVG and have it served from our domain.
IMAGE_TYPES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))
NAME = re.compile(r"[\w .\-]{2,30}")


class ShipForm(forms.Form):
    repo_url = forms.URLField(max_length=200, assume_scheme="https")
    display_name = forms.CharField(max_length=30)
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), min_length=20, max_length=2000)
    screenshot = forms.FileField()
    hackatime_project = forms.CharField(max_length=100)
    lapse = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), max_length=2000, required=False)

    def clean_repo_url(self):
        url = self.cleaned_data["repo_url"].strip().removesuffix("/").removesuffix(".git")
        if not re.fullmatch(haggle.SHIP_REPO_PATTERN, url):
            raise forms.ValidationError("Paste the link to your public GitHub repo, like https://github.com/you/hour-detective.")
        return url

    def clean_display_name(self):
        name = " ".join(self.cleaned_data["display_name"].split())
        if not NAME.fullmatch(name):
            raise forms.ValidationError("2 to 30 letters, numbers, spaces, dots, dashes or underscores.")
        return name

    def clean_screenshot(self):
        """(bytes, content type) of a PNG, JPEG or WebP no bigger than SCREENSHOT_MAX_MB."""
        upload = self.cleaned_data["screenshot"]
        if upload.size > haggle.SCREENSHOT_MAX_MB * 2**20:
            raise forms.ValidationError(f"Keep the screenshot under {haggle.SCREENSHOT_MAX_MB} MB.")
        data = upload.read()
        kind = next((k for magic, k in IMAGE_TYPES if data.startswith(magic)), None)
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind = "image/webp"
        if kind is None:
            raise forms.ValidationError("The screenshot must be a PNG, JPEG or WebP image.")
        return data, kind

    def clean_lapse(self):
        links = [line.strip() for line in self.cleaned_data["lapse"].splitlines() if line.strip()]
        if any(not link.startswith("https://") for link in links):
            raise forms.ValidationError("One https:// link per line.")
        return "\n".join(links)


class HoursForm(forms.Form):
    """One week's hours claim. Hackatime splits project names on commas, so a name can't hold one."""

    projects = forms.CharField(max_length=1000)
    hours = forms.DecimalField(max_digits=5, decimal_places=2)
    lapse = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), max_length=2000, required=False)

    def __init__(self, *args, competition, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_hours = int((competition.closes_at - competition.opens_at).total_seconds() // 3600)  # the whole week, awake or not

    def clean_projects(self):
        names = list(dict.fromkeys(name.strip() for name in re.split(r"[,\n]", self.cleaned_data["projects"]) if name.strip()))
        if not names:
            raise forms.ValidationError("Name at least one Hackatime project.")
        if len(names) > haggle.MAX_HACKATIME_PROJECTS or any(len(name) > 100 for name in names):
            raise forms.ValidationError(f"Up to {haggle.MAX_HACKATIME_PROJECTS} projects, each up to 100 characters.")
        return names

    def clean_hours(self):
        hours = self.cleaned_data["hours"]
        if not haggle.MIN_CLAIM_HOURS <= hours <= self.max_hours:
            raise forms.ValidationError(f"Between {haggle.MIN_CLAIM_HOURS} and {self.max_hours} hours.")
        return hours

    def clean_lapse(self):
        links = list(dict.fromkeys(self.cleaned_data["lapse"].split()))
        if any(not link.startswith("https://") or len(link) > 300 for link in links):
            raise forms.ValidationError("One https:// link per line.")
        if len(links) > haggle.MAX_LAPSE_LINKS:
            raise forms.ValidationError(f"Up to {haggle.MAX_LAPSE_LINKS} links.")
        return links
