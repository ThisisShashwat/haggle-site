"""Lapse links on the Ship form: each row asks our server for the timelapse's real recorded minutes, and Ship refuses a
link Lapse can't find. When Lapse is down nothing is blocked: it's an optional backup."""

from django.core.cache import cache
from django.test import override_settings

from . import lapse, testing
from .models import Ship
from .test_preflight import URL, Pressing
from .test_ships import TOKEN

CHECK = "/lapse-check/"
LINK = "https://lapse.hackclub.com/timelapse/{}"
ANSWERS = {"mine": lapse.Timelapse("ok", "U0ADA", 750), "theirs": lapse.Timelapse("ok", "U0BO", 3600),
           "gone": lapse.Timelapse("not_found"), "down": lapse.Timelapse("unavailable")}


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class LapseCheck(Pressing):
    def setUp(self):
        super().setUp()
        self.fakes = testing.offline(self)
        self.fakes["timelapse"].side_effect = ANSWERS.get

    def check(self, name):
        return self.client.get(CHECK, {"link": LINK.format(name)})

    def test_a_row_shows_the_real_minutes_and_whose_it_is(self):
        self.assertEqual(self.check("mine").json(), {"status": "ok", "minutes": 12, "mine": True})
        self.assertEqual(self.check("theirs").json(), {"status": "ok", "minutes": 60, "mine": False})  # never their Slack id
        self.assertEqual(self.check("gone").json(), {"status": "not_found"})
        self.assertEqual(self.check("down").json(), {"status": "unavailable"})
        self.assertEqual(self.fakes["timelapse"].call_args.args, ("down",))  # the id we parsed, never the pasted link

    def test_only_lapse_links_and_only_signed_in(self):
        response = self.client.get(CHECK, {"link": "https://evil.example/timelapse/mine"})
        self.assertEqual((response.status_code, response.json()), (400, {"status": "invalid"}))
        self.assertFalse(self.fakes["timelapse"].called)
        self.client.logout()
        self.assertEqual(self.check("mine").status_code, 404)

    def test_it_is_rate_limited_per_person(self):
        codes = [self.check("mine").status_code for _ in range(61)]
        self.assertEqual((codes.count(200), codes[-1]), (60, 403))

    def test_ship_refuses_a_link_lapse_cannot_find_and_names_it(self):
        page = self.client.post(URL, self.form(lapse=f"{LINK.format('mine')}\n{LINK.format('gone')}"))
        self.assertContains(page, f"Not found on Lapse: {LINK.format('gone')}.")
        self.assertFalse(Ship.objects.exists())

    def test_found_links_ship_and_a_down_lapse_blocks_nothing(self):
        links = "\n".join(LINK.format(name) for name in ("mine", "theirs", "down"))
        self.assertEqual(self.ship(lapse=links).lapse, links)

    def test_the_row_and_the_form_ask_lapse_once(self):
        self.check("mine")
        self.ship(lapse=LINK.format("mine"))
        asked = [call.args[0] for call in self.fakes["timelapse"].call_args_list]
        self.assertEqual(asked.count("mine"), 2)  # the row and Ship share one answer; the checks after Ship ask again

    def test_the_page_has_the_rows_wording(self):
        page = self.client.get(URL)
        self.assertContains(page, f'data-check="{CHECK}"')
        self.assertContains(page, "Not found on Lapse. A new timelapse shows up once Lapse has processed it.")
        self.assertContains(page, "Lapse doesn't show this timelapse as yours.")


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class SavedLinkGone(Pressing):
    """Ada shipped with a timelapse that Lapse no longer finds (deleted, or failed processing)."""

    def test_the_re_ship_is_refused_until_the_link_is_removed(self):
        fakes = testing.offline(self, timelapse=ANSWERS["mine"])
        first = self.ship(lapse=LINK.format("mine"))
        Ship.objects.filter(pk=first.pk).update(status=Ship.SCORED)
        fakes["snapshot"].return_value = testing.snapshot(commit="c" * 40)
        fakes["timelapse"].return_value = ANSWERS["gone"]
        cache.clear()
        saved = {name: getattr(first, name) for name in ("repo_url", "description", "hackatime_project", "lapse")}
        self.assertContains(self.client.post(URL, saved | {"changes": "More features."}), "Not found on Lapse:")
        self.client.post(URL, saved | {"changes": "More features.", "lapse": ""})
        self.assertEqual(Ship.objects.count(), 2)
