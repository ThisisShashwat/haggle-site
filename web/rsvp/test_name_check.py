"""The name form asks the AI last (competitions/ai.py inappropriate_name): only a clear yes blocks, and the ASCII and
uniqueness checks come first and never wait on it."""

from unittest import mock

import requests
from django.test import TestCase, override_settings
from django.utils import timezone

from competitions import ai

from . import forms
from .models import RSVP


def _form(name, person=None):
    form = forms.NameForm({"display_name": name}, person=person)
    form.is_valid()
    return form


class Wording(TestCase):
    def test_a_blocked_name_gets_a_short_error_that_blames_no_one(self):
        with mock.patch.object(forms.ai, "inappropriate_name", return_value=True) as asked:
            form = _form("Zorblax")
        asked.assert_called_once_with("Zorblax")
        self.assertEqual(form.errors, {"display_name": ["Pick a different name."]})

    def test_an_accepted_name_is_saved_whitespace_tidied(self):
        with mock.patch.object(forms.ai, "inappropriate_name", return_value=False) as asked:
            form = _form("  Zorblax   Q ")
        asked.assert_called_once_with("Zorblax Q")
        self.assertEqual(form.cleaned_data["display_name"], "Zorblax Q")

    def test_the_ascii_and_taken_name_errors_come_first_and_never_ask(self):
        RSVP.objects.create(email="top@example.com", hca_id="ident!top", display_name="Grace Hopper")
        with mock.patch.object(forms.ai, "inappropriate_name") as asked:
            for name, problem in (("<b>ada</b>", "2 to 30 letters"), ("Аda", "2 to 30 letters"), ("a", "2 to 30 letters"),
                                  ("grace  HOPPER", "Someone already has that name")):  # "Аda" starts with a Cyrillic A
                with self.subTest(name=name):
                    self.assertIn(problem, _form(name).errors["display_name"][0])
        asked.assert_not_called()

    @override_settings(AI_API_KEY="test-key", AI_BASE_URL="https://ai.example/proxy/v1", AI_FALLBACK_KEYS={})
    def test_when_the_ai_is_down_the_name_is_fine(self):
        with mock.patch.object(ai.requests, "post", side_effect=requests.Timeout("slow")) as post:
            self.assertTrue(_form("Zorblax").is_valid())
        post.assert_called_once()


class Pages(TestCase):
    def setUp(self):
        self.me = RSVP.objects.create(email="ada@example.com", name="Ada Lovelace", hca_id="ident!abc123", signed_in_at=timezone.now(), display_name="Ada")
        session = self.client.session
        session["person"], session["me"] = self.me.pk, {"name": "Ada", "number": 1}
        session.save()

    def test_settings_and_the_name_step_keep_the_old_name_when_blocked(self):
        for url in ("/settings/", "/name/?next=/competitions/"):
            with self.subTest(url=url), mock.patch.object(forms.ai, "inappropriate_name", return_value=True):
                self.assertContains(self.client.post(url, {"display_name": "Zorblax"}), "Pick a different name.")
                self.me.refresh_from_db()
                self.assertEqual(self.me.display_name, "Ada")

    def test_settings_saves_an_accepted_name(self):
        with mock.patch.object(forms.ai, "inappropriate_name", return_value=False):
            self.assertRedirects(self.client.post("/settings/", {"display_name": "Zorblax"}), "/settings/", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "Zorblax")
