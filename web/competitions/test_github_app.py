"""The haggle GitHub App (docs/22-private-repos.md): the key, tokens narrowed to one repo, reading a private repo, the
runner's clone token, making repos public at the close. requests.request is mocked, so outbound's own checks (https,
the host list, no redirects) run on every call."""

import base64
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
INSTALL = "https://api.github.com/repos/ada/model/installation"
TOKENS = "https://api.github.com/app/installations/9/access_tokens"
REVOKE = "https://api.github.com/installation/token"
READ_TOKEN, ADMIN_TOKEN = "ghs_" + "r" * 36, "ghs_" + "a" * 36


def ask(routes, function, *args):
    """(function(*args), calls) while requests answers from routes, {"METHOD url": reply, or a function of the request's
    keyword arguments that gives one}. A page is looked up as "url?page=N"; any other request fails the test."""
    calls = []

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
        self.assertEqual(calls[1][2]["json"], {"repositories": ["model"], "permissions": {"contents": "read"}})
        for _, _, kwargs in calls:  # both asked as the app, with a short-lived token signed by its key
            claims = jwt.decode(bearer(kwargs), KEY.public_key(), algorithms=["RS256"])
            self.assertEqual(claims["iss"], "12345")
            self.assertLessEqual(claims["exp"] - claims["iat"], 600)

    def test_an_app_given_all_their_repos_gets_no_token(self):
        token, calls = ask(installed("all"), github_app.read_token, "ada/model")
        self.assertIsNone(token)
        self.assertEqual(len(calls), 1)  # it never even asks for one

    def test_not_installed_or_an_odd_answer_gets_none(self):
        self.assertIsNone(ask({f"GET {INSTALL}": Reply(404)}, github_app.read_token, "ada/model")[0])
        self.assertIsNone(ask(installed() | minted("not-a-github-token"), github_app.read_token, "ada/model")[0])
        self.assertIsNone(ask({}, github_app.read_token, "ada/..")[0])  # a name that climbs out of /repos/: no call at all

    @override_settings(GITHUB_APP_KEY=None)
    def test_without_the_key_nothing_is_asked(self):
        self.assertIsNone(ask({}, github_app.installation, "ada/model")[0])
        self.assertEqual(github_app.install_url(), "")


@app()
class MakingPublic(SimpleTestCase):
    def test_one_call_with_an_admin_token_for_that_repo_then_it_is_revoked(self):
        routes = installed() | minted(ADMIN_TOKEN) | {f"PATCH {BASE}": Reply(body=repo_json(private=False)), f"DELETE {REVOKE}": Reply(204)}
        result, calls = ask(routes, github_app.make_public, "ada/model")
        self.assertEqual(result, "public")
        self.assertEqual([(m, u) for m, u, _ in calls], [("GET", INSTALL), ("POST", TOKENS), ("PATCH", BASE), ("DELETE", REVOKE)])
        self.assertEqual(calls[1][2]["json"], {"repositories": ["model"], "permissions": {"administration": "write"}})
        self.assertEqual((calls[2][2]["json"], bearer(calls[2][2]), bearer(calls[3][2])), ({"private": False}, ADMIN_TOKEN, ADMIN_TOKEN))

    def test_a_refused_change_is_unavailable_and_the_token_is_still_revoked(self):
        routes = installed() | minted(ADMIN_TOKEN) | {f"PATCH {BASE}": Reply(403, {"message": "no"}), f"DELETE {REVOKE}": Reply(204)}
        result, calls = ask(routes, github_app.make_public, "ada/model")
        self.assertEqual((result, calls[-1][0]), ("unavailable", "DELETE"))

    def test_a_repo_it_may_not_touch_is_never_touched(self):
        self.assertEqual(ask(installed("all"), github_app.make_public, "ada/model"), ("all_repos", mock.ANY))
        self.assertEqual(ask({f"GET {INSTALL}": Reply(404)}, github_app.make_public, "ada/model")[0], "not_installed")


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


class MakeReposPublic(TestCase):
    """Ada shipped four repos: two through the app, one public, and one public that she made private after shipping."""

    SEEN = {"ada/model": False, "ada/other": False, "ada/open": True, "ada/later": False}  # as anyone sees them now

    def setUp(self):
        self.rsvp = RSVP.objects.create(email="a@example.com", name="Ada", hca_id="ident!a")
        make_ship(self.rsvp, private=True, repo_id=7, repo_url="https://github.com/ada/model")
        make_ship(self.rsvp, private=True, repo_id=8, repo_url="https://github.com/ada/other")
        make_ship(self.rsvp, repo_id=9, repo_url="https://github.com/ada/open")
        make_ship(self.rsvp, repo_id=10, repo_url="https://github.com/ada/later")
        make_ship(self.rsvp, repo_id=11, repo_url="https://github.com/ada/draft", status=Ship.DRAFT)  # never counts
        seen = mock.patch.object(github, "is_public", side_effect=self.SEEN.__getitem__)
        self.seen = seen.start()
        self.addCleanup(seen.stop)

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
        self.assertEqual(self.flags(), {7: True, 8: True, 9: False, 10: False})  # nothing changed

    def test_after_the_close_every_repo_not_public_goes_through_the_app_and_failures_stay_out_of_the_csv(self):
        answers = {"ada/model": "public", "ada/other": "not_installed", "ada/later": "not_installed"}
        with app(), mock.patch.object(github_app, "make_public", side_effect=answers.get) as make_public:
            out = self.run_it()
        self.assertEqual(sorted(c.args[0] for c in make_public.call_args_list), ["ada/later", "ada/model", "ada/other"])
        self.assertIn("ada/model: made public", out)
        self.assertIn("ada/other: STILL PRIVATE", out)
        self.assertIn("ada/later: STILL PRIVATE", out)  # shipped public, made private later: caught too
        self.assertNotIn("ada/open", out)
        self.assertEqual(self.flags(), {7: False, 8: True, 9: False, 10: True})

    def test_when_github_cant_say_nothing_is_changed(self):
        self.seen.side_effect = lambda name: None
        with app(), mock.patch.object(github_app, "make_public") as make_public:
            out = self.run_it()
        make_public.assert_not_called()
        self.assertIn("ada/open: COULDN'T TELL", out)
        self.assertEqual(self.flags(), {7: True, 8: True, 9: False, 10: False})

    def test_it_needs_the_app(self):
        self.assertTrue(settings.GITHUB_APP_KEY is None)
        with self.assertRaises(CommandError):
            self.run_it()
