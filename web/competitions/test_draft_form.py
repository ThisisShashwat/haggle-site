"""Change the form: after the checks stop a press of Ship, the Ship tab starts from what the person typed (their own open
draft), screenshot included, instead of empty."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from rsvp.models import RSVP

from . import testing
from .models import Ship
from .test_preflight import URL, Pressing
from .test_ships import TOKEN, make_ship

MISSING = {"status": "missing", "commit": "", "tree": [], "files": {}}  # GitHub can't find the repo: a blocker
LINK = "https://lapse.hackclub.com/timelapse/S5Uj6jtG25LR"


@override_settings(RUNNER_TOKEN=TOKEN, AI_API_KEY="")
class ChangeTheForm(Pressing):
    def blocked(self, **changes):
        testing.offline(self, snap=testing.snapshot(**MISSING))
        draft = self.ship(**changes)
        self.assertEqual(draft.status, Ship.DRAFT)
        return draft

    def test_the_form_comes_back_as_typed_with_the_screenshot_kept(self):
        draft = self.blocked(repo_url="https://github.com/ada/typo-repo", lapse=LINK)
        page = self.client.get(URL).content.decode()
        self.assertIn('value="https://github.com/ada/typo-repo"', page)
        self.assertIn("A gradient boosted model on log hours", page)
        self.assertIn('name="hackatime_project" value="hour-detective"', page)
        self.assertIn(f"data-lapse-value>{LINK}</textarea>", page)
        self.assertIn(f'src="/ships/{draft.pk}/screenshot/"', page)  # shown as saved, with Edit to choose another
        self.assertNotRegex(page, r'name="screenshot"[^>]*required')

    def test_fixing_one_field_ships_without_choosing_the_screenshot_again(self):
        draft = self.blocked(repo_url="https://github.com/ada/typo-repo")
        kept = bytes(draft.screenshot)
        testing.offline(self)
        data = self.form(repo_url="https://github.com/ada/hour-detective")
        del data["screenshot"]
        self.client.post(URL, data)
        ship = Ship.objects.get(rsvp=self.rsvp)
        self.assertEqual((ship.pk, ship.status, ship.repo_url), (draft.pk, Ship.QUEUED, "https://github.com/ada/hour-detective"))
        self.assertEqual(bytes(ship.screenshot), kept)

    def test_on_a_re_ship_the_draft_wins_over_the_last_ship(self):
        make_ship(self.rsvp, status=Ship.SCORED, public_score=0.7, description="The first model, a plain median of hours.",
                  hackatime_project="hour-detective")
        self.blocked(description="The second model: gradient boosting on log hours with target encoding.",
                     changes="Swapped the median for gradient boosting.")
        page = self.client.get(URL).content.decode()
        self.assertIn("gradient boosting on log hours with target encoding", page)
        self.assertIn(">Swapped the median for gradient boosting.</textarea>", page)

    def test_someone_else_s_draft_is_never_used(self):
        bo = RSVP.objects.create(email="b@example.com", name="Bo", hca_id="ident!b", slack_id="U0BO", display_name="Bo",
                                 hackatime_connected_at=timezone.now())
        theirs = make_ship(bo, status=Ship.DRAFT, repo_url="https://github.com/bo/secret-repo", checked_at=timezone.now())
        page = self.client.get(URL).content.decode()
        self.assertNotIn("bo/secret-repo", page)
        self.assertNotIn(f"/ships/{theirs.pk}/screenshot/", page)
        self.assertRegex(page, r'name="screenshot"[^>]*required')

    def test_a_new_screenshot_replaces_the_kept_one(self):
        draft = self.blocked()
        testing.offline(self)
        self.client.post(URL, self.form(screenshot=SimpleUploadedFile("new.png", testing.image("PNG", color="red"), "image/png")))
        self.assertNotEqual(bytes(Ship.objects.get(pk=draft.pk).screenshot), bytes(draft.screenshot))
