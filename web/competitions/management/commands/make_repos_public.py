"""After a week closes: make sure every repo shipped that week is public, because Unified needs public code
(docs/22-private-repos.md). Each repo is looked up by its id, as anyone sees it, so a rename doesn't fool it; one that
isn't public is made public through the haggle GitHub App, after checking that its name still belongs to that id. That
also catches a repo shipped public and made private (or deleted) later. Safe to run again.

    manage.py make_repos_public hour-detective --dry-run   (only looks: works any time)
    manage.py make_repos_public hour-detective             (only after the week has closed)

Anything that doesn't end up public, including a repo GitHub said nothing about, leaves the week's ships of it marked
private, so the staff CSV leaves it out (it fails closed). Only repos that aren't public are listed, then a count.
"""

import time

from django.core.management.base import BaseCommand, CommandError

from competitions import catalog, github, github_app
from competitions.models import Ship

PAUSE = 1  # seconds between changes on GitHub: its rate-limit guidance asks for at least one
SAYS = {
    "public": "made public",
    "not_installed": "STILL PRIVATE: the haggle app isn't installed on it (or it was deleted)",
    "all_repos": "STILL PRIVATE: the app was given all their repos, so it isn't touched",
    "replaced": "STILL PRIVATE: that name is a different repo now (renamed, or deleted and made again), so it isn't touched. Check it by hand",
    "no_id": "STILL PRIVATE: we never read this repo's id, so it isn't touched. Check it by hand",
    "unavailable": "STILL PRIVATE: GitHub didn't answer or refused (or the repo was renamed). Run this again, then check it by hand",
    "unknown": "COULDN'T TELL: GitHub didn't answer. Run this again",
    "dry_run": "not public: would be made public",
}
COUNTED = {"already_public": "already public", "public": "made public", "dry_run": "would be made public", "unknown": "couldn't tell"}


class Command(BaseCommand):
    help = "Make every repo shipped this week public, through the haggle GitHub App where needed."

    def add_arguments(self, parser):
        parser.add_argument("competition")
        parser.add_argument("--dry-run", action="store_true", help="Only look: change nothing on GitHub or here.")

    def handle(self, competition, dry_run, **options):
        week = catalog.get(competition)
        if week is None:
            raise CommandError(f"No week called {competition!r}.")
        if not dry_run and week.status != "finished":
            raise CommandError("The week hasn't closed. Nothing was changed. --dry-run only looks.")
        if not dry_run and not github_app.configured():
            raise CommandError("GITHUB_APP_ID and GITHUB_APP_KEY aren't set here.")
        counts = {}
        for key, (repo_id, name) in week_repos(week.slug).items():
            result = settle(week.slug, key, repo_id, name, dry_run)
            counts[result] = counts.get(result, 0) + 1
            if result != "already_public":
                self.stdout.write(f"{name or key}: {SAYS[result]}")
        self.stdout.write(", ".join(f"{count} {COUNTED.get(result, 'still private')}" for result, count in counts.items()) or "No ships this week.")


def week_repos(slug):
    """{project key: (repo id or None, "owner/name" from its newest ship)} for every repo shipped this week (drafts
    never count)."""
    found = {}
    for ship in Ship.objects.filter(competition=slug).exclude(status=Ship.DRAFT).only("repo_id", "repo_url").order_by("created"):
        found[ship.project_key] = (ship.repo_id, github.repo_name(ship.repo_url))
    return found


def settle(slug, key, repo_id, name, dry_run):
    """One repo: "already_public", "public" (made so now), "dry_run", or why it isn't public."""
    public = github.seen_by_id(repo_id)[0] if repo_id else github.is_public(name) if name else False
    if dry_run:
        return "already_public" if public else "unknown" if public is None else "dry_run"
    if public:
        result = "already_public"
    elif public is None:
        result = "unknown"
    elif not (repo_id and name):
        result = "no_id"  # never flip a repo by its name alone
    else:
        result = github_app.make_public(name, repo_id)
        time.sleep(PAUSE)
    _mark(slug, key, private=result not in ("already_public", "public"))
    return result


def _mark(slug, key, private):
    ships = Ship.objects.filter(competition=slug)
    ships = ships.filter(repo_id=int(key)) if key.isdigit() else ships.filter(repo_id=None, repo_url__iexact=key.removeprefix("url:"))
    ships.update(private=private)
