from django import forms

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class SubmissionForm(forms.Form):
    file = forms.FileField()
    note = forms.CharField(max_length=200, required=False)

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if not upload.name.lower().endswith(".csv"):
            raise forms.ValidationError("Upload a .csv file.")
        if upload.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError("Keep it under 10 MB.")
        return upload
