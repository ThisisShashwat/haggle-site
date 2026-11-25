"""The haggle GitHub App (docs/22-private-repos.md): the key, tokens narrowed to one repo, reading a private repo, the
runner's clone token, making repos public at the close. requests.request is mocked, so outbound's own checks (https,
the host list, no redirects) run on every call."""

import base64
import json
import os
from datetime import UTC, datetime
from io import StringIO
from unittest import mock

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from config import haggle
from config import settings as config_settings
from rsvp.models import RSVP

from . import github, github_app, testing
from .models import Ship
from .test_github import BASE, HEAD, LINK, normal, repo_json
from .test_outside import Reply
from .test_preflight import URL, Pressing
from .test_ships import AUTH, TOKEN, make_key, make_ship, week_around_now, week_over

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
APP_SETTINGS = {"GITHUB_APP_ID": "12345", "GITHUB_APP_SLUG": "haggle-test", "GITHUB_APP_KEY": KEY}


def app():
    return override_settings(**APP_SETTINGS)


def stateless(mark):
    """An installation token in GitHub's format since 2026: ghs_<app id>_<JWT>, about 520 characters, dots and dashes."""
    return f"ghs_12345_eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.{mark * 400}.{'s-_9' * 20}"


INSTALL = "https://api.github.com/repos/ada/model/installation"
TOKENS = "https://api.github.com/app/installations/9/access_tokens"
REVOKE = "https://api.github.com/installation/token"
READ_TOKEN, ADMIN_TOKEN = stateless("r"), stateless("a")
OLD_TOKEN = "ghs_" + "o" * 36  # the format before 2026, still accepted


def ask(routes, function, *args, calls=None):
    """(function(*args), calls) while requests answers from routes, {"METHOD url": reply, or a function of the request's
    keyword arguments that gives one}. A page is looked up as "url?page=N"; any other request fails the test. Pass
    your own `calls` list to see the calls when the function raises."""
    calls = [] if calls is None else calls

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        page = (kwargs.get("params") or {}).get("page")
        reply = routes[f"{method} {url}?page={page}" if page else f"{method} {url}"]
        return reply(kwargs) if callable(reply) else reply

    with mock.patch("requests.request", side_effect=request):
        return function(*args), calls


def bearer(kwargs):
    return kwargs["headers"].get("Authorization", "").removeprefix("Bearer ")


def installed(selection="selected"):
    return {f"GET {INSTALL}": Reply(body={"id": 9, "repository_selection": selection})}


def minted(token):
    return {f"POST {TOKENS}": Reply(201, {"token": token, "expires_at": "2026-11-25T19:00:00Z"})}


class TheKey(SimpleTestCase):
    def load(self, value):
        with mock.patch.dict(os.environ, {"GITHUB_APP_KEY": value}):
            return config_settings._private_key("GITHUB_APP_KEY")

    def test_the_pem_or_its_base64_on_one_line(self):
        for value in (PEM.decode(), base64.b64encode(PEM).decode()):
            self.assertEqual(self.load(value).private_numbers(), KEY.private_numbers())

    def test_anything_else_stops_the_server_and_the_error_never_quotes_it(self):
        other = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        for value in ("not a key", base64.b64encode(b"junk").decode(), PEM.decode()[:200], other):
            with self.assertRaises(ImproperlyConfigured) as raised:
                self.load(value)
            self.assertNotIn(value[:40], str(raised.exception))
            self.assertIsNone(raised.exception.__cause__)  # nothing chained that could carry it either

    def test_unset_means_no_app(self):
        self.assertIsNone(self.load(""))
        self.assertFalse(github_app.configured())  # and no test ever runs with a real key from a .env
        self.assertEqual(github_app.install_url(), "")


@app()
class Tokens(SimpleTestCase):
    def test_a_read_token_covers_one_repo_and_only_reading(self):
        token, calls = ask(installed() | minted(READ_TOKEN), github_app.read_token, "ada/model")
        self.assertEqual(token, READ_TOKEN)
        self.assertEqual([(m, u) for m, u, _ in calls], [("GET", INSTALL), ("POST", TOKENS)])
        self.assertEqual(calls[1][2]["json"], {"repositories": ["model"], "permissions": {"contents": "read", "metadata": "read"}})
        for _, _, kwargs in calls:  # both asked as the app, with a short-lived token signed by its key
            claims = jwt.decode(bearer(kwargs), KEY.public_key(), algorithms=["RS256"])
            self.assertEqual(claims["iss"], "12345")
            self.assertLessEqual(claims["exp"] - claims["iat"], 600)

    def test_both_token_formats_are_taken_and_anything_else_is_dropped(self):
        for good in (READ_TOKEN, OLD_TOKEN):
            self.assertEqual(ask(installed() | minted(good), github_app.read_token, "ada/model")[0], good)
        for odd in ("not-a-github-token", "ghs_short", "ghp_" + "x" * 40, READ_TOKEN + "@evil.example", READ_TOKEN + "/x",
                    READ_TOKEN + ":x", READ_TOKEN + " x", READ_TOKEN + "\n", "ghs_" + "x" * 2001):
            self.assertIsNone(ask(installed() | minted(odd), github_app.read_token, "ada/model")[0], odd[:30])

    def test_an_app_given_all_their_repos_gets_no_token(self):
        token, calls = ask(installed("all"), github_app.read_token, "ada/model")
        self.assertIsNone(token)
        self.assertEqual(len(calls), 1)  # it never even asks for one

    def test_not_installed_and_github_not_answering_are_told_apart(self):
        self.assertIs(ask({f"GET {INSTALL}": Reply(404)}, github_app.installation, "ada/model")[0], False)
        self.assertIsNone(ask({f"GET {INSTALL}": Reply(502)}, github_app.installation, "ada/model")[0])
        self.assertIsNone(ask({f"GET {INSTALL}": Reply(404)}, github_app.read_token, "ada/model")[0])
        self.assertIs(ask({}, github_app.installation, "ada/..")[0], False)  # a name that climbs out of /repos/: no call at all

    @override_settings(GITHUB_APP_KEY=None)
    def test_without_the_key_nothing_is_asked(self):
        self.assertIs(ask({}, github_app.installation, "ada/model")[0], False)
        self.assertEqual(github_app.install_url(), "")


@app()
class MakingPublic(SimpleTestCase):
    def routes(self, **repo):
        return installed() | minted(ADMIN_TOKEN) | {f"GET {BASE}": Reply(body=repo_json(private=True, **repo)),
                                                    f"PATCH {BASE}": Reply(body=repo_json(private=False)), f"DELETE {REVOKE}": Reply(204)}

    def test_it_checks_the_id_then_one_change_with_an_admin_token_for_that_repo_then_revokes_it(self):
        result, calls = ask(self.routes(), github_app.make_public, "ada/model", 7)
        self.assertEqual(result, "public")
        self.assertEqual([(m, u) for m, u, _ in calls], [("GET", INSTALL), ("POST", TOKENS), ("GET", BASE), ("PATCH", BASE), ("DELETE", REVOKE)])
        self.assertEqual(calls[1][2]["json"], {"repositories": ["model"], "permissions": {"administration": "write", "metadata": "read"}})
        self.assertEqual((calls[3][2]["json"], bearer(calls[3][2]), bearer(calls[4][2])), ({"private": False}, ADMIN_TOKEN, ADMIN_TOKEN))

    def test_a_name_that_is_another_repo_now_is_never_changed(self):
        result, calls = ask(self.routes(id=99), github_app.make_public, "ada/model", 7)  # renamed, or deleted and made again
        self.assertEqual(result, "replaced")
        self.assertNotIn("PATCH", [m for m, _, _ in calls])
        self.assertEqual(calls[-1][0], "DELETE")

    def test_a_refused_change_is_unavailable_and_the_token_is_still_revoked(self):
        routes = self.routes() | {f"PATCH {BASE}": Reply(403, {"message": "no"})}
        result, calls = ask(routes, github_app.make_public, "ada/model", 7)
        self.assertEqual((result, calls[-1][0]), ("unavailable", "DELETE"))

    def test_a_repo_it_may_not_touch_is_never_touched(self):
        self.assertEqual(ask(installed("all"), github_app.make_public, "ada/model", 7), ("all_repos", mock.ANY))
        self.assertEqual(ask({f"GET {INSTALL}": Reply(404)}, github_app.make_public, "ada/model", 7)[0], "not_installed")
        self.assertEqual(ask({f"GET {INSTALL}": Reply(502)}, github_app.make_public, "ada/model", 7)[0], "unavailable")


@app()
class ReadingAPrivateRepo(SimpleTestCase):
    def routes(self):
        """normal() from test_github, except that GitHub shows the repo only to the app's read token."""
        hidden = {f"GET {url}": reply for url, reply in normal().items()}
        hidden[f"GET {BASE}"] = lambda kwargs: Reply(body=repo_json(private=True)) if bearer(kwargs) == READ_TOKEN else Reply(404)
        return hidden | installed() | minted(READ_TOKEN)

    def test_it_is_read_with_a_token_for_it_alone(self):
        snap, calls = ask(self.routes(), github.snapshot, LINK)
        self.assertEqual((snap.status, snap.private, snap.token, snap.commit), ("ok", True, READ_TOKEN, HEAD))
        self.assertIn("predict.py", snap.files)
        reads = [kwargs for _, url, kwargs in calls if url.startswith(BASE) and not url.endswith("/installation")]
        self.assertTrue(all(bearer(kwargs) == READ_TOKEN for kwargs in reads[1:]))  # every read after the first look

    def test_without_the_app_it_stays_missing_and_with_all_repos_it_is_refused(self):
        routes = self.routes() | {f"GET {INSTALL}": Reply(404)}
        self.assertEqual(ask(routes, github.snapshot, LINK)[0].status, "missing")
        self.assertEqual(ask(self.routes() | installed("all"), github.snapshot, LINK)[0].status, "app_all")
        self.assertEqual(ask(self.routes() | {f"GET {INSTALL}": Reply(502)}, github.snapshot, LINK)[0].status, "unavailable")

    def test_a_read_that_breaks_still_revokes_the_token(self):
        def breaks(kwargs):
            raise RuntimeError("something unexpected")
        routes = self.routes() | {f"GET {BASE}/git/trees/{HEAD}": breaks, f"DELETE {REVOKE}": Reply(204)}
        calls = []
        with self.assertRaises(RuntimeError):
            ask(routes, github.snapshot, LINK, calls=calls)
        method, url, kwargs = calls[-1]
        self.assertEqual((method, url, bearer(kwargs)), ("DELETE", REVOKE, READ_TOKEN))

    def test_seen_by_id_follows_the_repo_whatever_its_name(self):
        by_id = "https://api.github.com/repositories/7"
        for reply, seen in ((Reply(body=repo_json(full_name="ada/renamed")), (True, "ada/renamed")),
                            (Reply(body=repo_json(private=True)), (False, "")), (Reply(404), (False, "")), (Reply(502), (None, ""))):
            self.assertEqual(ask({f"GET {by_id}": reply}, github.seen_by_id, 7)[0], seen)

    def test_a_public_repo_never_asks_the_app(self):
        snap, calls = ask({f"GET {url}": reply for url, reply in normal().items()}, github.snapshot, LINK)
        self.assertEqual((snap.status, snap.private, snap.token), ("ok", False, ""))
        self.assertFalse(any("installation" in url for _, url, _ in calls))

    def test_is_public_is_as_anyone_sees_it(self):
        for reply, seen in ((Reply(body=repo_json()), True), (Reply(body=repo_json(private=True)), False), (Reply(404), False), (Reply(502), None)):
            self.assertIs(ask({f"GET {BASE}": reply}, github.is_public, "ada/model")[0], seen)
        self.assertIs(ask({}, github.is_public, "ada/..")[0], False)

    def test_the_later_counts_use_the_token(self):
        since = datetime(2026, 11, 20, tzinfo=UTC)
        _, calls = ask({f"GET {BASE}/commits": Reply(body=[{"sha": HEAD}])}, github.commits_since, "ada/model", HEAD, since, READ_TOKEN)
        self.assertEqual(bearer(calls[0][2]), READ_TOKEN)


class PreFlight(Pressing):
    def test_a_private_repo_ships_marked_private_and_its_token_is_revoked(self):
        testing.offline(self, snap=testing.snapshot(private=True, token=READ_TOKEN))
        with mock.patch.object(github_app, "revoke") as revoke:
            ship = self.ship()
        self.assertEqual((ship.status, ship.private), (Ship.QUEUED, True))
        revoke.assert_called_once_with(READ_TOKEN)

    def test_a_repo_it_cant_see_says_how_once_the_app_is_set_up(self):
        testing.offline(self, snap=testing.snapshot(status="missing", commit="", tree=[], files={}))
        with app():
            ship = self.ship()
            self.assertContains(self.client.get(URL), "https://github.com/apps/haggle-test/installations/new")
        self.assertEqual(self.codes(ship), ["repo_hidden"])
        self.assertContains(self.client.get(f"/ships/{ship.pk}/"), "install the haggle app on it first")
        self.assertNotContains(self.client.get(URL), "github.com/apps/")  # no app set up: no link

    def test_settings_has_the_app_card_only_once_the_app_is_set_up(self):
        self.assertNotContains(self.client.get("/settings/"), "haggle GitHub app")
        with app():
            page = self.client.get("/settings/")
        self.assertContains(page, "haggle GitHub app")
        self.assertContains(page, 'href="https://github.com/apps/haggle-test/installations/new"')  # Install
        self.assertContains(page, 'href="https://github.com/settings/installations"')  # Change repos

    def test_an_app_on_all_their_repos_is_a_blocker(self):
        testing.offline(self, snap=testing.snapshot(status="app_all", commit="", tree=[], files={}))
        self.assertEqual(self.codes(self.ship()), ["repo_app_all"])


@override_settings(RUNNER_TOKEN=TOKEN)
class RunnerToken(TestCase):
    def setUp(self):
        week = mock.patch.object(haggle, "WEEK_1", week_around_now())
        week.start()
        self.addCleanup(week.stop)
        self.rsvp = RSVP.objects.create(email="a@example.com", name="Ada", hca_id="ident!a")
        make_key()

    def test_only_a_private_ship_gets_a_read_token_for_its_repo(self):
        with mock.patch.object(github_app, "read_token", return_value=READ_TOKEN) as read_token:
            make_ship(self.rsvp, private=True, repo_url="https://github.com/ada/model")
            self.assertEqual(self.client.post("/runner/claim/", **AUTH).json()["token"], READ_TOKEN)
            read_token.assert_called_once_with("ada/model")
            make_ship(self.rsvp)
            self.assertEqual(self.client.post("/runner/claim/", **AUTH).json()["token"], "")
            self.assertEqual(read_token.call_count, 1)


@override_settings(RUNNER_TOKEN=TOKEN)
class PrivateCloneRetries(TestCase):
    def setUp(self):
        self.rsvp = RSVP.objects.create(email="a@example.com", name="Ada", hca_id="ident!a")
        make_key()

    def report(self, ship):
        body = {"id": ship.pk, "error": "clone_failed"}
        self.client.post("/runner/result/", json.dumps(body), content_type="application/json", **AUTH)
        ship.refresh_from_db()
        return ship.status, ship.error_code

    def test_a_private_clone_that_fails_goes_back_in_the_queue_until_the_last_try(self):
        flaky = make_ship(self.rsvp, private=True, status=Ship.RUNNING, attempts=1)
        self.assertEqual(self.report(flaky), (Ship.QUEUED, ""))  # GitHub may not have given a token: try again
        last = make_ship(self.rsvp, private=True, status=Ship.RUNNING, attempts=3)
        self.assertEqual(self.report(last), (Ship.FAILED, "clone_failed"))
        public = make_ship(self.rsvp, status=Ship.RUNNING, attempts=1)
        self.assertEqual(self.report(public), (Ship.FAILED, "clone_failed"))  # a public repo's link is just wrong


class MakeReposPublic(TestCase):
    """Ada shipped four repos with ids: two through the app, one public, and one public that she made private after
    shipping. And one whose id GitHub never gave (it was down at pre-flight)."""

    SEEN = {7: (False, ""), 8: (False, ""), 9: (True, "ada/open"), 10: (False, "")}  # as anyone sees them now, by id

    def setUp(self):
        self.rsvp = RSVP.objects.create(email="a@example.com", name="Ada", hca_id="ident!a")
        make_ship(self.rsvp, private=True, repo_id=7, repo_url="https://github.com/ada/model")
        make_ship(self.rsvp, private=True, repo_id=8, repo_url="https://github.com/ada/other")
        make_ship(self.rsvp, repo_id=9, repo_url="https://github.com/ada/open")
        make_ship(self.rsvp, repo_id=10, repo_url="https://github.com/ada/later")
        make_ship(self.rsvp, repo_id=None, repo_url="https://github.com/ada/unread")
        make_ship(self.rsvp, repo_id=11, repo_url="https://github.com/ada/draft", status=Ship.DRAFT)  # never counts
        for name, fake in (("seen_by_id", self.SEEN.__getitem__), ("is_public", {"ada/unread": False}.__getitem__)):
            patch = mock.patch.object(github, name, side_effect=fake)
            setattr(self, name, patch.start())
            self.addCleanup(patch.stop)
        pause = mock.patch("competitions.management.commands.make_repos_public.PAUSE", 0)
        pause.start()
        self.addCleanup(pause.stop)

    def run_it(self, *args, week=None):
        out = StringIO()
        with mock.patch.object(haggle, "WEEK_1", week or week_over()):
            call_command("make_repos_public", "hour-detective", *args, stdout=out)
        return out.getvalue()

    def flags(self):
        return {s.repo_id: s.private for s in Ship.objects.exclude(status=Ship.DRAFT)}

    def test_before_the_close_it_only_looks(self):
        with app(), mock.patch.object(github_app, "make_public") as make_public:
            with self.assertRaises(CommandError):
                self.run_it(week=week_around_now())
            listed = self.run_it("--dry-run", week=week_around_now())
        make_public.assert_not_called()
        self.assertIn("ada/model: not public: would be made public", listed)
        self.assertIn("ada/later: not public", listed)
        self.assertNotIn("ada/open", listed)
        self.assertIn("1 already public", listed)
        self.assertEqual(self.flags(), {7: True, 8: True, 9: False, 10: False, None: False})  # nothing changed

    def test_after_the_close_every_repo_not_public_goes_through_the_app_by_its_id_and_failures_stay_out_of_the_csv(self):
        answers = {("ada/model", 7): "public", ("ada/other", 8): "not_installed", ("ada/later", 10): "replaced"}
        with app(), mock.patch.object(github_app, "make_public", side_effect=lambda name, repo_id: answers[name, repo_id]) as make_public:
            out = self.run_it()
        self.assertEqual(sorted(c.args for c in make_public.call_args_list), [("ada/later", 10), ("ada/model", 7), ("ada/other", 8)])
        self.assertIn("ada/model: made public", out)
        self.assertIn("ada/other: STILL PRIVATE", out)
        self.assertIn("ada/later: STILL PRIVATE: that name is a different repo now", out)  # shipped public, private later: caught
        self.assertIn("ada/unread: STILL PRIVATE: we never read this repo's id", out)  # never flipped by name alone
        self.assertNotIn("ada/open", out)
        self.assertEqual(self.flags(), {7: False, 8: True, 9: False, 10: True, None: True})

    def test_when_github_cant_say_it_fails_closed(self):
        self.seen_by_id.side_effect = lambda repo_id: (None, "")
        with app(), mock.patch.object(github_app, "make_public") as make_public:
            out = self.run_it()
        make_public.assert_not_called()
        self.assertIn("ada/open: COULDN'T TELL", out)
        self.assertEqual(self.flags(), {7: True, 8: True, 9: True, 10: True, None: True})  # all out of the CSV until a rerun

    def test_it_needs_the_app(self):
        self.assertTrue(settings.GITHUB_APP_KEY is None)
        with self.assertRaises(CommandError):
            self.run_it()
