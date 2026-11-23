import re

from django import forms

from config import haggle

from .models import names

MAX_PROJECTS = 10

# The first bytes of the image types we accept. Checked instead of trusting the browser's content type,
# so nobody can upload HTML or SVG and have it served from our domain.
IMAGE_TYPES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))
NAME = re.compile(r"[\w .\-]{2,30}")


class ShipForm(forms.Form):
    repo_url = forms.URLField(max_length=200, assume_scheme="https")
    display_name = forms.CharField(max_length=30)
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), min_length=20, max_length=2000)
    screenshot = forms.FileField()
    hackatime_project = forms.CharField(max_length=300)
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

    def clean_hackatime_project(self):
        """One or more Hackatime projects: each one's hours count from its own last ship, so none twice."""
        picked = names(self.cleaned_data["hackatime_project"])
        if not picked:
            raise forms.ValidationError("Pick at least one Hackatime project.")
        if len(picked) > MAX_PROJECTS or any(len(name) > 100 for name in picked):
            raise forms.ValidationError(f"Up to {MAX_PROJECTS} projects, each name under 100 characters.")
        return ", ".join(picked)

    def clean_lapse(self):
        links = [line.strip() for line in self.cleaned_data["lapse"].splitlines() if line.strip()]
        if any(not link.startswith("https://") for link in links):
            raise forms.ValidationError("One https:// link per line.")
        return "\n".join(links)

