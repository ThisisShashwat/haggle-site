"""The Hackatime picker: only the person's own projects this week can be shipped, checked on the server with their own
token whatever the page sent, in Hackatime's spelling, and nothing ships when Hackatime can't say."""

from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils.html import escape

from rsvp import hackatime_link

from . import catalog, testing
from .forms import HACKATIME_DOWN
from .models import Ship
from .test_preflight import URL, Pressing
from .test_ships import TOKEN

PICKER = "/competitions/hour-detective/hackatime-projects/"


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class Picker(Pressing):
    def test_a_name_that_is_not_one_of_their_projects_is_refused(self):
        testing.offline(self)
        page = self.client.post(URL, self.form(hackatime_project="hour-detective, sad"))
        self.assertContains(page, "Not in your Hackatime this week: sad. Pick from the list.")
        self.assertFalse(Ship.objects.exists())

    def test_names_match_case_aside_and_keep_hackatime_s_spelling(self):
        testing.offline(self, projects=("Hour-Detective", "site"))
        self.assertEqual(self.ship(hackatime_project="hour-detective, SITE").hackatime_project, "Hour-Detective, site")

    def test_the_list_is_read_with_their_own_token(self):
        fakes = testing.offline(self)
        with mock.patch.object(hackatime_link, "token_of", return_value="their-token"):
            self.ship()
        slack_id, start, _, token = fakes["projects"].call_args.args
        self.assertEqual((slack_id, start, token), ("U0ADA", catalog.get("hour-detective").opens_at, "their-token"))

    def test_nothing_ships_when_hackatime_cannot_say(self):
        fakes = testing.offline(self)
        fakes["projects"].return_value = None
        self.assertContains(self.client.post(URL, self.form()), escape(HACKATIME_DOWN))
        self.assertFalse(Ship.objects.exists())

    def test_the_picker_and_the_form_share_one_answer(self):
        fakes = testing.offline(self)
        self.assertEqual(self.client.get(PICKER).json()["projects"][0], {"name": "hour-detective", "hours": 1.0})
        self.ship()
        self.assertEqual(fakes["projects"].call_count, 1)

    def test_no_time_this_week_is_an_empty_list_not_a_failure(self):
        testing.offline(self, projects=())
        self.assertEqual(self.client.get(PICKER).json(), {"projects": []})
        self.assertContains(self.client.post(URL, self.form()), "Not in your Hackatime this week: hour-detective.")

    def test_the_page_says_why_there_is_nothing_to_pick(self):
        page = self.client.get(URL)
        self.assertContains(page, "Reload the page in a minute.")  # Hackatime didn't answer
        self.assertContains(page, "No Hackatime time this week yet.")
        self.assertContains(page, "None of your Hackatime projects this week match.")

    def test_signed_out_nothing_is_asked(self):
        fakes = testing.offline(self)
        self.client.logout()
        self.assertContains(self.client.post(URL, self.form()), "Join haggle to ship.")
        self.assertFalse(fakes["projects"].called)


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class SavedProjectGone(Pressing):
    """Ada shipped "haggle, site" this week; Hackatime no longer lists "site" (renamed or deleted there)."""

    def setUp(self):
        super().setUp()
        self.fakes = testing.offline(self)
        first = self.ship(hackatime_project="haggle, site")
        Ship.objects.filter(pk=first.pk).update(status=Ship.SCORED)
        self.fakes["projects"].return_value = [("haggle", 3600.0)]
        self.fakes["snapshot"].return_value = testing.snapshot(commit="c" * 40)
        self.saved = {name: getattr(first, name) for name in ("repo_url", "description", "hackatime_project", "lapse")}
        cache.clear()  # the first ship's answer, still listing "site"

    def test_the_re_ship_is_refused_and_the_picker_opens_to_fix_it(self):
        page = self.client.post(URL, self.saved | {"changes": "More features."}).content.decode()
        self.assertIn("Not in your Hackatime this week: site. Pick from the list.", page)
        self.assertEqual(page.count("data-edit>Edit</button>"), 3)  # the projects are open, the rest stay frozen
        self.assertEqual(Ship.objects.count(), 1)
        self.client.post(URL, self.saved | {"changes": "More features.", "hackatime_project": "haggle"})
        self.assertEqual(Ship.objects.count(), 2)
