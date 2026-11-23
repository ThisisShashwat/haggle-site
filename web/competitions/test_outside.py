"""The calls to Hackatime, Lapse and GitHub. Nothing here touches the network: requests is mocked.
Ported from the season branch, adapted to what the hours checks still use."""

from datetime import UTC, datetime
from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings

from . import github, hackatime, lapse, outbound

START, END = datetime(2026, 11, 20, tzinfo=UTC), datetime(2026, 11, 29, 23, 59, tzinfo=UTC)


class Reply:
    """Just enough of requests.Response."""

    def __init__(self, status=200, body=None, last_page=None):
        self.status_code, self.body = status, body
        self.links = {"last": {"url": f"https://api.github.com/repositories/1/commits?per_page=1&page={last_page}"}} if last_page else {}

    def json(self):
        if self.body is None:
            raise ValueError("not json")
        return self.body


def answer(*replies):
    """Patch requests.request to answer with these replies in order; a failure is an exception to raise."""
    return mock.patch("requests.request", side_effect=list(replies))


class Outbound(SimpleTestCase):
    def test_only_the_known_hosts_over_https_are_ever_called(self):
        with answer(Reply()) as call:
            for url in ("https://evil.example/x", "http://api.github.com/x", "https://api.github.com@evil.example/x",
                        "https://api.github.com:8443/x", "https://api.github.com.evil.example/x", "ftp://api.github.com/x",
                        "https://auth.hackclub.com/api/external/check"):
                with self.subTest(url), self.assertRaises(ValueError):
                    outbound.get(url)
            call.assert_not_called()

    def test_short_timeout_and_no_redirects(self):
        with answer(Reply()) as call:
            outbound.get("https://api.github.com/repos/a/b", params={"x": 1})
        call.assert_called_once_with("GET", "https://api.github.com/repos/a/b", timeout=outbound.TIMEOUT, allow_redirects=False, params={"x": 1})
        self.assertLessEqual(outbound.TIMEOUT, 5)

    def test_a_network_failure_is_unreachable(self):
        with answer(requests.ConnectionError("down")), self.assertRaises(outbound.Unreachable):
            outbound.get("https://api.github.com/x")

    def test_a_body_that_is_not_json_is_none(self):
        self.assertIsNone(outbound.json_of(Reply(body=None)))


class HackatimeToken(SimpleTestCase):
    """With the person's own token (they connected Hackatime): their hours even when public stats are off."""

    def test_each_project_s_window_is_asked_with_start_and_end_and_trust_comes_from_me(self):
        replies = [Reply(body={"projects": [{"name": "haggle", "total_seconds": 3600}]}),
                   Reply(body={"projects": [{"name": "site", "total_seconds": 1800}]}),
                   Reply(body={"id": 7, "trust_factor": {"trust_level": "green"}})]
        with answer(*replies) as call:
            stats = hackatime.total("U0ADA", {"haggle": START, "site": END}, END, token="tok")
        self.assertEqual((stats.status, stats.seconds, stats.trust), ("ok", 5400, "green"))
        (method, url), kwargs = call.call_args_list[0]
        self.assertEqual(url, "https://hackatime.hackclub.com/api/v1/authenticated/projects")
        self.assertEqual(kwargs["params"], {"start": "2026-11-20T00:00:00Z", "end": "2026-11-29T23:59:00Z", "projects": "haggle"})
        self.assertEqual(kwargs["headers"], {"Authorization": "Bearer tok"})

    def test_only_the_asked_for_project_counts_whatever_else_comes_back(self):
        """An answer that ignored the projects filter must not add every other project's hours."""
        everything = {"projects": [{"name": "Haggle", "total_seconds": 3600}, {"name": "other-game", "total_seconds": 90000}]}
        with answer(Reply(body=everything), Reply(body={"id": 7})):
            stats = hackatime.total("U0ADA", {"haggle": START}, END, token="tok")
        self.assertEqual((stats.status, stats.seconds), ("ok", 3600))

    def test_a_token_that_fails_falls_back_to_the_public_stats(self):
        with answer(Reply(401), Reply(body={"total_seconds": 7200})) as call:
            stats = hackatime.total("U0ADA", {"haggle": START}, END, token="revoked")
        self.assertEqual((stats.status, stats.seconds), ("ok", 7200))
        self.assertIn("/users/U0ADA/stats", call.call_args_list[1].args[1])

    def test_the_picker_lists_projects_from_the_token_most_first(self):
        body = {"projects": [{"name": "a", "total_seconds": 60}, {"name": "b", "total_seconds": 600}, {"name": "x", "total_seconds": True}]}
        with answer(Reply(body=body)):
            self.assertEqual(hackatime.projects("", START, END, token="tok"), [("b", 600.0), ("a", 60.0)])


class Hackatime(SimpleTestCase):
    def ask(self, *replies, projects=("haggle",)):
        with answer(*replies) as call:
            return hackatime.stats("U0ADA", START, END, list(projects)), call

    def test_the_summary_shape_gives_seconds_and_trust(self):
        body = {"data": {"total_seconds": 7200, "projects": [{"name": "haggle", "total_seconds": 5000}]},
                "trust_factor": {"trust_level": "green", "trust_value": 2}}
        stats, _ = self.ask(Reply(body=body))
        self.assertEqual((stats.status, stats.seconds, stats.trust), ("ok", 7200, "green"))

    def test_the_bare_shape_gives_seconds_and_no_trust(self):
        stats, _ = self.ask(Reply(body={"total_seconds": 3600}))
        self.assertEqual((stats.status, stats.seconds, stats.trust), ("ok", 3600, ""))

    def test_the_request_asks_for_the_window_and_the_named_projects(self):
        _, call = self.ask(Reply(body={"data": {"total_seconds": 1}}), projects=["a", "b c"])
        (method, url), kwargs = call.call_args
        self.assertEqual((method, url), ("GET", "https://hackatime.hackclub.com/api/v1/users/U0ADA/stats"))
        self.assertEqual(kwargs["params"], {"features": "projects", "start_date": "2026-11-20T00:00:00Z",
                                            "end_date": "2026-11-29T23:59:00Z", "filter_by_project": "a,b c"})

    def test_a_slack_id_cannot_change_the_path(self):
        with answer(Reply(body={"total_seconds": 1})) as call:
            hackatime.stats("U/../admin?x=1", START, END, ["p"])
        self.assertEqual(call.call_args.args[1], "https://hackatime.hackclub.com/api/v1/users/U%2F..%2Fadmin%3Fx%3D1/stats")

    def test_private_unknown_down_and_unreadable_answers(self):
        for reply, status in ((Reply(403), "private"), (Reply(404), "not_found"), (Reply(500), "unavailable"), (Reply(200), "unavailable"),
                              (Reply(302), "unavailable"), (Reply(body=["x"]), "unavailable"),
                              (Reply(body={"data": {"total_seconds": "7"}}), "unavailable"),
                              (Reply(body={"data": {"total_seconds": True}}), "unavailable"),
                              (Reply(body={"data": {"total_seconds": -1}}), "unavailable"), (Reply(body={"data": {}}), "unavailable"),
                              (requests.Timeout("slow"), "unavailable")):
            with self.subTest(status=status, reply=reply):
                self.assertEqual(self.ask(reply)[0].status, status)

    def test_an_odd_trust_level_is_ignored(self):
        stats, _ = self.ask(Reply(body={"data": {"total_seconds": 5}, "trust_factor": {"trust_level": 4}}))
        self.assertEqual((stats.status, stats.trust), ("ok", ""))


class Lapse(SimpleTestCase):
    def test_ids_come_out_of_lapse_links_only(self):
        for text, expected in (("https://lapse.hackclub.com/timelapse/abc-123_X", "abc-123_X"), ("  https://lapse.hackclub.com/timelapse/abc/  ", "abc"),
                               ("https://lapse.hackclub.com/timelapse/abc?ref=1#t", "abc"),
                               ("https://lapse.hackclub.com.evil.example/timelapse/abc", None), ("http://lapse.hackclub.com/timelapse/abc", None),
                               ("https://evil.example/timelapse/abc", None), ("https://lapse.hackclub.com/timelapse/", None),
                               ("https://lapse.hackclub.com/timelapse/a/b", None), ("abc", None), ("", None),
                               ("https://lapse.hackclub.com/timelapse/" + "a" * 65, None)):
            with self.subTest(text=text):
                self.assertEqual(lapse.parse(text), expected)

    def ask(self, reply):
        with answer(reply) as call:
            result = lapse.timelapse("abc")
        return result, call

    def test_a_found_timelapse_gives_owner_and_length(self):
        body = {"ok": True, "data": {"timelapse": {"id": "abc", "createdAt": 1_700_000_000_000, "duration": 1800, "visibility": "PUBLIC",
                                                    "owner": {"slackId": "U0ADA", "handle": "ada"}}}}
        result, call = self.ask(Reply(body=body))
        self.assertEqual((result.status, result.owner, result.seconds), ("ok", "U0ADA", 1800))
        self.assertEqual((call.call_args.args[1], call.call_args.kwargs["params"]), (lapse.URL, {"id": "abc"}))

    def test_not_found_is_a_200_with_ok_false(self):
        self.assertEqual(self.ask(Reply(200, {"ok": False, "error": "NOT_FOUND", "message": "x"}))[0].status, "not_found")

    def test_a_timelapse_that_failed_processing_does_not_count(self):
        body = {"ok": True, "data": {"timelapse": {"visibility": "FAILED_PROCESSING", "owner": {"slackId": "U0ADA"}, "duration": 5}}}
        self.assertEqual(self.ask(Reply(body=body))[0].status, "not_found")

    def test_other_errors_and_junk_are_unavailable(self):
        for reply in (Reply(200, {"ok": False, "error": "ERROR"}), Reply(500), Reply(200, [1]), Reply(200, {"ok": True}),
                      Reply(200, {"ok": True, "data": {"timelapse": 3}}), requests.ConnectionError("down")):
            with self.subTest(reply=reply):
                self.assertEqual(self.ask(reply)[0].status, "unavailable")

    def test_a_missing_owner_or_length_is_blank_not_an_error(self):
        result, _ = self.ask(Reply(body={"ok": True, "data": {"timelapse": {"visibility": "PUBLIC", "duration": "long"}}}))
        self.assertEqual((result.status, result.owner, result.seconds), ("ok", "", 0))


REPO = "https://github.com/ada/model"


class GitHub(SimpleTestCase):
    def facts(self, *replies, repo=REPO):
        with answer(*replies) as call:
            return github.repo_facts(repo, START, END), call

    def test_a_public_repo_with_commits_and_a_readme(self):
        facts, call = self.facts(Reply(body={"private": False}), Reply(body=[{"sha": "x"}], last_page=12), Reply())
        self.assertEqual(facts, {"public": True, "empty": False, "commits": 12, "readme": True})
        urls = [(c.args[0], c.args[1]) for c in call.call_args_list]
        self.assertEqual(urls, [("GET", "https://api.github.com/repos/ada/model"), ("GET", "https://api.github.com/repos/ada/model/commits"),
                                ("HEAD", "https://api.github.com/repos/ada/model/readme")])
        self.assertEqual(call.call_args_list[1].kwargs["params"], {"since": "2026-11-20T00:00:00Z", "until": "2026-11-29T23:59:00Z", "per_page": 1})

    def test_one_commit_has_no_last_page_and_zero_commits_is_zero(self):
        self.assertEqual(self.facts(Reply(body={"private": False}), Reply(body=[{"sha": "x"}]), Reply(404))[0],
                         {"public": True, "empty": False, "commits": 1, "readme": False})
        self.assertEqual(self.facts(Reply(body={"private": False}), Reply(body=[]), Reply())[0]["commits"], 0)

    def test_a_repo_that_is_missing_or_private_stops_after_one_call(self):
        for reply in (Reply(404), Reply(body={"private": True})):
            with self.subTest(reply=reply.status_code):
                facts, call = self.facts(reply)
                self.assertEqual(facts, {"public": False, "empty": None, "commits": None, "readme": None})
                self.assertEqual(call.call_count, 1)

    def test_an_empty_repo(self):
        facts, _ = self.facts(Reply(body={"private": False}), Reply(409, {"message": "Git Repository is empty."}), Reply(404))
        self.assertEqual((facts["empty"], facts["commits"], facts["readme"]), (True, 0, False))

    def test_github_not_answering_is_unknown_not_a_verdict(self):
        unknown = {"public": None, "empty": None, "commits": None, "readme": None}
        for reply in (Reply(403), Reply(429), Reply(500), Reply(301), requests.Timeout("slow"), Reply(body=[])):
            with self.subTest(reply=reply):
                self.assertEqual(self.facts(reply)[0], unknown)
        facts, _ = self.facts(Reply(body={"private": False}), requests.Timeout("slow"), Reply(403))
        self.assertEqual(facts, {"public": True, "empty": None, "commits": None, "readme": None})

    def test_only_github_repo_links_are_looked_up(self):
        with answer() as call:
            for repo in ("https://evil.example/ada/model", "https://github.com/ada", "https://github.com/ada/model/tree/main", "ada/model",
                         "https://github.com/../user", "https://github.com/ada/.."):
                self.assertEqual(github.repo_facts(repo, START, END)["public"], None)
        call.assert_not_called()

    def test_the_token_is_sent_only_when_one_is_set(self):
        with override_settings(GITHUB_TOKEN=""):
            _, call = self.facts(Reply(404))
        self.assertNotIn("Authorization", call.call_args.kwargs["headers"])
        with override_settings(GITHUB_TOKEN="ghp_test"):
            _, call = self.facts(Reply(404))
        self.assertEqual(call.call_args.kwargs["headers"]["Authorization"], "Bearer ghp_test")
