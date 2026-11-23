"""Reading a repo at one pinned commit: snapshot, compare and commits_since. Nothing here touches the network:
requests.request is mocked, so outbound.get's own checks (https, the host list, no redirects) run on every call."""

from datetime import UTC, datetime, timedelta, timezone
from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings

from . import github
from .test_outside import Reply

LINK, BASE = "https://github.com/ada/model", "https://api.github.com/repos/ada/model"
HEAD, ROOT, ONE, TWO = "a" * 40, "b" * 40, "1" * 40, "2" * 40
MOVED = "https://api.github.com/repositories/42"


class File(Reply):
    """A raw file answer, streamed like requests does."""

    def __init__(self, data, status=200):
        super().__init__(status)
        self.data, self.sent, self.closed = data, 0, False

    def iter_content(self, size):
        for start in range(0, len(self.data), size):
            self.sent += size
            yield self.data[start:start + size]

    def close(self):
        self.closed = True


class Dropped(File):
    """A file whose connection drops after the first bytes."""

    def iter_content(self, size):
        yield self.data
        raise requests.ConnectionError("dropped")


def ask(routes, function, *args):
    """(function(*args), calls) while requests answers from routes, {url: reply or exception to raise}. A request with a
    page is looked up as "url?page=N". A url that isn't in routes fails the test. Each call is (method, url, kwargs)."""
    calls = []

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        page = (kwargs.get("params") or {}).get("page")
        reply = routes[f"{url}?page={page}" if page else url]
        if isinstance(reply, Exception):
            raise reply
        return reply

    with mock.patch("requests.request", side_effect=request):
        return function(*args), calls


def repo_json(**changes):
    return {"id": 7, "full_name": "ada/model", "private": False, "fork": False, "default_branch": "main", "size": 1234,
            "created_at": "2026-11-20T10:00:00Z", "template_repository": None, **changes}


def blob(path, size=10):
    return {"path": path, "type": "blob", "size": size}


def tree_json(*entries, truncated=False):
    return {"sha": "t" * 40, "truncated": truncated, "tree": list(entries)}


def with_links(reply, **links):
    reply.links = {rel: {"url": url} for rel, url in links.items()}
    return reply


TREE = tree_json(blob("predict.py", 120), blob("requirements.txt", 30), blob(".gitignore", 5), blob("ReadMe.MD", 400),
                 blob("train.csv", 9000), blob("notes.txt", 5), blob("src/predict.py", 99), blob("docs/README.md", 77),
                 blob("readme/intro.md", 12), {"path": "src", "type": "tree"}, {"path": "docs", "type": "tree"})  # readme/ is a folder, not a README


def normal():
    """A repo with three commits and a few files, every answer it takes to read it."""
    return {
        BASE: Reply(body=repo_json()),
        BASE + "/commits": Reply(body=[{"sha": HEAD}], last_page=3),
        BASE + "/commits?page=3": Reply(body=[{"sha": ROOT}]),
        f"{BASE}/git/trees/{HEAD}": Reply(body=TREE),
        BASE + "/contents/predict.py": File(b"print('predict')"),
        BASE + "/contents/requirements.txt": File(b"scikit-learn\n"),
        BASE + "/contents/.gitignore": File(b"*.pyc\n"),
        BASE + "/contents/ReadMe.MD": File(b"# Model\n"),
    }


def read(routes, repo=LINK):
    return ask(routes, github.snapshot, repo)


class ReadingARepo(SimpleTestCase):
    def test_a_normal_repo(self):
        snap, _ = read(normal())
        self.assertEqual((snap.status, snap.repo_id, snap.full_name, snap.size_kb), ("ok", 7, "ada/model", 1234))
        self.assertEqual((snap.fork_of, snap.template), ("", ""))
        self.assertEqual(snap.created_at, datetime(2026, 11, 20, 10, tzinfo=UTC))
        self.assertEqual((snap.commit, snap.root_commit, snap.total_commits), (HEAD, ROOT, 3))

    def test_the_tree_is_every_file_with_its_size_and_no_folders(self):
        snap, _ = read(normal())
        self.assertEqual(snap.tree, [("predict.py", 120), ("requirements.txt", 30), (".gitignore", 5), ("ReadMe.MD", 400),
                                     ("train.csv", 9000), ("notes.txt", 5), ("src/predict.py", 99), ("docs/README.md", 77),
                                     ("readme/intro.md", 12)])
        self.assertFalse(snap.tree_truncated)

    def test_a_truncated_tree_says_so(self):
        routes = normal() | {f"{BASE}/git/trees/{HEAD}": Reply(body=tree_json(blob("predict.py"), truncated=True))}
        snap, _ = read(routes)
        self.assertEqual((snap.status, snap.tree, snap.tree_truncated), ("ok", [("predict.py", 10)], True))

    def test_the_files_read_are_the_top_level_ones_that_matter_and_a_readme_in_any_case(self):
        snap, calls = read(normal())
        self.assertEqual(snap.files, {"predict.py": b"print('predict')", "requirements.txt": b"scikit-learn\n",
                                      ".gitignore": b"*.pyc\n", "ReadMe.MD": b"# Model\n"})
        self.assertEqual(snap.cut, set())
        asked = sorted(url for _, url, _ in calls if "/contents/" in url)
        self.assertEqual(asked, sorted(BASE + "/contents/" + name for name in snap.files))  # not train.csv, notes.txt, subfolders, .gitattributes

    def test_every_call_goes_to_the_one_repo_pinned_to_the_head(self):
        routes = normal()
        _, calls = read(routes)
        by_hand = [(method, url, kwargs.get("params")) for method, url, kwargs in calls[:4]]
        self.assertEqual(by_hand, [("GET", BASE, None), ("GET", BASE + "/commits", {"sha": "main", "per_page": 1}),
                                   ("GET", BASE + "/commits", {"sha": HEAD, "per_page": 1, "page": 3}),
                                   ("GET", f"{BASE}/git/trees/{HEAD}", {"recursive": 1})])
        self.assertTrue(all(url.startswith(BASE) for _, url, _ in calls))
        for _, url, kwargs in calls[4:]:
            self.assertEqual(kwargs["params"], {"ref": HEAD})
            self.assertEqual(kwargs["headers"]["Accept"], "application/vnd.github.raw")
            self.assertTrue(kwargs["stream"])
        self.assertTrue(all(reply.closed for reply in routes.values() if isinstance(reply, File)))

    def test_the_default_branch_is_whatever_github_says(self):
        routes = normal() | {BASE: Reply(body=repo_json(default_branch="trunk"))}
        _, calls = read(routes)
        self.assertEqual(calls[1][2]["params"]["sha"], "trunk")

    def test_a_fork_and_a_template(self):
        body = repo_json(fork=True, parent={"full_name": "bob/model"}, template_repository={"full_name": "hackclub/starter"})
        snap, _ = read(normal() | {BASE: Reply(body=body)})
        self.assertEqual((snap.fork_of, snap.template), ("bob/model", "hackclub/starter"))

    def test_created_at_is_converted_to_utc(self):
        snap, _ = read(normal() | {BASE: Reply(body=repo_json(created_at="2026-11-20T15:30:00+05:30"))})
        self.assertEqual(snap.created_at, datetime(2026, 11, 20, 10, tzinfo=UTC))
        self.assertEqual(snap.created_at.utcoffset(), timedelta(0))

    def test_one_commit_has_no_last_page_and_is_its_own_root(self):
        routes = normal() | {BASE + "/commits": Reply(body=[{"sha": HEAD}])}
        del routes[BASE + "/commits?page=3"]
        snap, calls = read(routes)
        self.assertEqual((snap.status, snap.commit, snap.root_commit, snap.total_commits), ("ok", HEAD, HEAD, 1))
        self.assertFalse([call for call in calls if "page" in (call[2].get("params") or {})])

    def test_a_file_over_the_limit_is_cut_and_not_read_to_the_end(self):
        big, exact = File(b"x" * (github.MAX_FILE_BYTES * 20)), File(b"y" * github.MAX_FILE_BYTES)
        snap, _ = read(normal() | {BASE + "/contents/predict.py": big, BASE + "/contents/requirements.txt": exact})
        self.assertEqual(snap.files["predict.py"], b"x" * github.MAX_FILE_BYTES)
        self.assertEqual(snap.files["requirements.txt"], b"y" * github.MAX_FILE_BYTES)
        self.assertEqual(snap.cut, {"predict.py"})
        self.assertLess(big.sent, len(big.data) // 4)
        self.assertTrue(big.closed and exact.closed)

    def test_a_file_that_cannot_be_fetched_is_left_out(self):
        routes = normal() | {BASE + "/contents/predict.py": File(b"", 404), BASE + "/contents/requirements.txt": requests.Timeout("slow"),
                             BASE + "/contents/.gitignore": Dropped(b"half")}
        snap, _ = read(routes)
        self.assertEqual((snap.status, snap.files, snap.cut), ("ok", {"ReadMe.MD": b"# Model\n"}, set()))
        self.assertTrue(routes[BASE + "/contents/predict.py"].closed and routes[BASE + "/contents/.gitignore"].closed)

    def test_a_repo_with_nothing_to_read_reads_nothing(self):
        snap, calls = read(normal() | {f"{BASE}/git/trees/{HEAD}": Reply(body=tree_json(blob("train.csv"), blob("src/predict.py")))})
        self.assertEqual((snap.status, snap.files, snap.cut), ("ok", {}, set()))
        self.assertFalse([call for call in calls if "/contents/" in call[1]])

    def test_only_the_first_few_readmes_are_read_in_name_order(self):
        names = [f"readme{n}.txt" for n in range(9)]
        routes = normal() | {f"{BASE}/git/trees/{HEAD}": Reply(body=tree_json(*map(blob, names)))}
        routes |= {BASE + "/contents/" + name: File(name.encode()) for name in names}
        snap, _ = read(routes)
        self.assertEqual(sorted(snap.files), names[:github.MAX_READMES])

    def test_a_file_name_cannot_change_the_address(self):
        name = "README #1?.md"
        routes = normal() | {f"{BASE}/git/trees/{HEAD}": Reply(body=tree_json(blob(name))),
                             BASE + "/contents/README%20%231%3F.md": File(b"odd")}
        snap, _ = read(routes)
        self.assertEqual(snap.files, {name: b"odd"})

    def test_the_token_goes_on_every_call_only_when_one_is_set(self):
        for token, authorization in (("", None), ("ghp_test", "Bearer ghp_test")):
            with self.subTest(token=token), override_settings(GITHUB_TOKEN=token):
                _, calls = read(normal())
                for _, _, kwargs in calls:
                    self.assertEqual(kwargs["headers"].get("Authorization"), authorization)


class WhenTheRepoCannotBeRead(SimpleTestCase):
    def test_a_missing_or_private_repo_is_missing_after_one_call(self):
        for reply in (Reply(404), Reply(body=repo_json(private=True))):
            with self.subTest(status=reply.status_code):
                snap, calls = read({BASE: reply})
                self.assertEqual((snap.status, snap.repo_id, len(calls)), ("missing", None, 1))

    def test_a_link_that_is_not_a_repo_link_is_missing_and_asks_nothing(self):
        for repo in ("https://evil.example/ada/model", "https://github.com/ada", "https://github.com/ada/model/tree/main", "ada/model",
                     "https://github.com/../user", "https://github.com/ada/..", "https://github.com/./x", "https://github.com/ada/model/",
                     "http://github.com/ada/model", ""):
            with self.subTest(repo=repo):
                snap, calls = read({}, repo)
                self.assertEqual((snap.status, calls), ("missing", []))

    def test_a_renamed_repo_is_followed_once_and_the_new_name_is_used_from_then_on(self):
        new = "https://api.github.com/repos/ada/new-name"
        routes = {url.replace("ada/model", "ada/new-name"): reply for url, reply in normal().items()}
        del routes[new]  # the repo itself is only reachable through the old link
        routes |= {BASE: Reply(301, {"url": MOVED}), MOVED: Reply(body=repo_json(full_name="ada/new-name"))}
        snap, calls = read(routes)
        self.assertEqual((snap.status, snap.full_name, snap.repo_id), ("ok", "ada/new-name", 7))
        self.assertEqual([url for _, url, _ in calls[:2]], [BASE, MOVED])
        self.assertTrue(all(url.startswith(new + "/") for _, url, _ in calls[2:]))

    def test_a_rename_is_followed_only_to_a_repository_address_and_only_once(self):
        for reply, followed in ((Reply(301, {"url": MOVED}), 1), (Reply(301, {"url": "https://hackatime.hackclub.com/api"}), 0),
                                (Reply(301, {"url": "https://api.github.com/repos/other/x"}), 0), (Reply(301, {"url": "http://api.github.com/repositories/1"}), 0),
                                (Reply(301, {"url": ["x"]}), 0), (Reply(301, ["x"]), 0), (Reply(301), 0)):
            with self.subTest(body=reply.body):
                routes = {BASE: reply, MOVED: Reply(301, {"url": MOVED})}
                snap, calls = read(routes)
                self.assertEqual((snap.status, len(calls)), ("unavailable", 1 + followed))

    def test_a_rename_to_a_missing_or_private_repo_is_missing(self):
        for reply in (Reply(404), Reply(body=repo_json(private=True))):
            with self.subTest(status=reply.status_code):
                self.assertEqual(read({BASE: Reply(301, {"url": MOVED}), MOVED: reply})[0].status, "missing")

    def test_github_not_answering_or_answering_something_unreadable_is_unavailable(self):
        def without(key):
            return {k: v for k, v in repo_json().items() if k != key}
        for reply in (requests.ConnectionError("down"), requests.Timeout("slow"), Reply(403), Reply(429), Reply(500), Reply(302), Reply(200),
                      Reply(body=[]), Reply(body="repo"), Reply(body=without("id")), Reply(body=without("private")), Reply(body=without("fork")),
                      Reply(body=without("size")), Reply(body=without("default_branch")), Reply(body=without("created_at")),
                      Reply(body=repo_json(created_at="yesterday")), Reply(body=repo_json(created_at=None)),
                      Reply(body=repo_json(fork=True, parent=["x"])), Reply(body=repo_json(template_repository=["x"]))):
            with self.subTest(reply=reply):
                snap, calls = read({BASE: reply})
                self.assertEqual((snap.status, snap.repo_id, len(calls)), ("unavailable", None, 1))

    def test_a_repo_name_from_github_must_be_a_plain_owner_and_name(self):
        for name in ("ada/mo del", "../x", "ada/..", "ada", "ada/model/x", "ada/model?x=1", "ada/modél", "", None, 7, "ada/model\n"):
            with self.subTest(name=name):
                snap, calls = read({BASE: Reply(body=repo_json(full_name=name))})
                self.assertEqual((snap.status, len(calls)), ("unavailable", 1))

    def test_an_empty_repo_is_empty_but_keeps_its_facts(self):
        snap, calls = read({BASE: Reply(body=repo_json()), BASE + "/commits": Reply(409, {"message": "Git Repository is empty."})})
        self.assertEqual((snap.status, snap.repo_id, snap.full_name, snap.commit, snap.total_commits), ("empty", 7, "ada/model", "", None))
        self.assertEqual(len(calls), 2)

    def test_a_failure_after_the_repo_call_is_unavailable_but_keeps_the_repo_id(self):
        head_only = {BASE: Reply(body=repo_json())}
        for commits in (requests.Timeout("slow"), Reply(403), Reply(500), Reply(404), Reply(200), Reply(body=[]), Reply(body={"sha": HEAD}),
                        Reply(body=[{"sha": "A" * 40}]), Reply(body=[{"sha": "a" * 39}]), Reply(body=[{"sha": HEAD + "\n"}]),
                        Reply(body=[{"sha": 7}]), Reply(body=[{}]), Reply(body=["x"]),
                        with_links(Reply(body=[{"sha": HEAD}]), next="https://api.github.com/repositories/1/commits?per_page=1&page=2")):
            with self.subTest(commits=commits):
                snap, calls = read(head_only | {BASE + "/commits": commits})
                self.assertEqual((snap.status, snap.repo_id, snap.full_name, snap.root_commit, snap.files), ("unavailable", 7, "ada/model", "", {}))
                self.assertEqual(len(calls), 2)

    def test_a_failed_root_lookup_keeps_the_head_but_not_a_made_up_root(self):
        for oldest in (requests.Timeout("slow"), Reply(404), Reply(body=[]), Reply(body=[{"sha": "nope"}])):
            with self.subTest(oldest=oldest):
                snap, calls = read(normal() | {BASE + "/commits?page=3": oldest})
                self.assertEqual((snap.status, snap.repo_id, snap.commit, snap.total_commits, snap.root_commit), ("unavailable", 7, HEAD, 3, ""))
                self.assertEqual(len(calls), 3)

    def test_a_failed_tree_call_keeps_the_commits_and_reads_no_files(self):
        for tree in (requests.Timeout("slow"), Reply(403), Reply(404), Reply(500), Reply(200), Reply(body=[]), Reply(body={"tree": []}),
                     Reply(body={"truncated": False}), Reply(body={"truncated": False, "tree": [{"type": "blob", "size": 1}]}),
                     Reply(body={"truncated": False, "tree": ["x"]})):
            with self.subTest(tree=tree):
                snap, calls = read(normal() | {f"{BASE}/git/trees/{HEAD}": tree})
                self.assertEqual((snap.status, snap.repo_id, snap.commit, snap.root_commit, snap.total_commits), ("unavailable", 7, HEAD, ROOT, 3))
                self.assertEqual((snap.tree, snap.files), ([], {}))
                self.assertEqual(len(calls), 4)


class Comparing(SimpleTestCase):
    def compare(self, reply):
        return ask({f"{BASE}/compare/{ONE}...{TWO}": reply}, github.compare, "ada/model", ONE, TWO)[0]

    def test_the_commit_count_and_the_lines_changed_in_every_file(self):
        self.assertEqual(self.compare(Reply(body={"ahead_by": 3, "files": [{"changes": 10}, {"changes": 5}]})), (3, 15))
        self.assertEqual(self.compare(Reply(body={"ahead_by": 0, "files": []})), (0, 0))

    def test_github_not_saying_is_none_and_none(self):
        for reply in (Reply(404), Reply(403), Reply(500), Reply(200), requests.Timeout("slow"), Reply(body=[]), Reply(body={"files": []}),
                      Reply(body={"ahead_by": 1}), Reply(body={"ahead_by": 1, "files": 3}), Reply(body={"ahead_by": 1, "files": [{}]}),
                      Reply(body={"ahead_by": 1, "files": [{"changes": "7"}]})):
            with self.subTest(reply=reply):
                self.assertEqual(self.compare(reply), (None, None))

    def test_a_sha_that_is_not_40_lowercase_hex_or_a_bad_name_asks_nothing(self):
        for name, base, head in (("ada/model", "main", TWO), ("ada/model", ONE, "a...b"), ("ada/model", "A" * 40, TWO),
                                 ("ada/model", ONE, "2" * 41), ("ada/model", ONE + "\n", TWO), ("ada/model", "../etc", TWO),
                                 ("ada/model", None, TWO), ("ada/model", ONE, 7), ("ada", ONE, TWO), ("../x", ONE, TWO),
                                 ("ada/..", ONE, TWO), ("ada/mo del", ONE, TWO), (None, ONE, TWO)):
            with self.subTest(name=name, base=base, head=head):
                self.assertEqual(ask({}, github.compare, name, base, head), ((None, None), []))


class CommitsSince(SimpleTestCase):
    SINCE = datetime(2026, 11, 20, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))

    def count(self, reply, commit=HEAD):
        return ask({BASE + "/commits": reply}, github.commits_since, "ada/model", commit, self.SINCE)

    def test_the_count_is_the_last_page_and_the_time_is_sent_in_utc(self):
        count, calls = self.count(Reply(body=[{"sha": "x"}], last_page=9))
        self.assertEqual(count, 9)
        self.assertEqual(calls[0][2]["params"], {"sha": HEAD, "since": "2026-11-20T00:00:00Z", "per_page": 1})

    def test_one_commit_and_none(self):
        self.assertEqual(self.count(Reply(body=[{"sha": "x"}]))[0], 1)
        self.assertEqual(self.count(Reply(body=[]))[0], 0)

    def test_a_later_page_with_no_last_page_is_not_a_count(self):
        reply = with_links(Reply(body=[{"sha": "x"}]), next="https://api.github.com/repositories/1/commits?per_page=1&page=2")
        self.assertIsNone(self.count(reply)[0])

    def test_github_not_saying_is_none(self):
        for reply in (Reply(404), Reply(409), Reply(403), Reply(500), Reply(200), requests.Timeout("slow"), Reply(body={"sha": "x"}), Reply(body="x")):
            with self.subTest(reply=reply):
                self.assertIsNone(self.count(reply)[0])

    def test_a_bad_sha_or_name_asks_nothing(self):
        for name, commit in (("ada/model", "main"), ("ada/model", "A" * 40), ("ada/model", HEAD + "\n"), ("ada/model", HEAD[:39]),
                             ("ada/model", None), ("ada/model", "../x"), ("../x", HEAD), ("ada", HEAD), (None, HEAD)):
            with self.subTest(name=name, commit=commit):
                self.assertEqual(ask({}, github.commits_since, name, commit, self.SINCE), (None, []))
