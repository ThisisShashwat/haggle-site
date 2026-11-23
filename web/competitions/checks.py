"""The automatic checks on an hours claim. `collect` asks Hackatime, GitHub and Lapse for the facts, all at once;
`run` turns them into results, one {"name", "level", "detail"} each, level ok, warn, fail or unknown. Unknown means
we couldn't check (a site was down, no Slack id): never a pass, never a rejection. Checks decide nothing, a person
reviews every claim. The participant sees the same results, so a detail never names anyone else; the people a
check points at go in "people", which only staff pages show."""

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal

from django.db.models.functions import Lower

from . import github, hackatime, lapse
from .models import HoursClaim, Ship, hours_text

OK, UNKNOWN, WARN, FAIL = HoursClaim.LEVELS
NO_HACKATIME = {
    "private": "Hackatime stats are private. Turn on public stats in Hackatime's settings, then send again.",
    "not_found": "Hackatime has no account for this Slack id.",
    "unavailable": "Hackatime didn't answer.",
}


@dataclass
class Facts:
    stats: hackatime.Stats | None  # None: no Slack id, so Hackatime couldn't be asked
    repo: dict
    lapses: list  # a lapse.Timelapse per link, or None for a link that isn't a Lapse link we can read


def collect(rsvp, competition, ship, projects, links):
    """Ask Hackatime, GitHub and Lapse at once, so a slow site costs one timeout, not several."""
    window = (competition.opens_at, competition.closes_at)
    with ThreadPoolExecutor() as pool:
        stats = pool.submit(hackatime.stats, rsvp.slack_id, *window, projects) if rsvp.slack_id else None
        repo = pool.submit(github.repo_facts, ship.repo_url, *window)
        lapses = [pool.submit(lapse.timelapse, found) if (found := lapse.parse(link)) else None for link in links]
        return Facts(stats and stats.result(), repo.result(), [future and future.result() for future in lapses])


def tracked_hours(stats):
    """Hackatime's total in hours, or None when it couldn't say."""
    return Decimal(str(round(stats.seconds / 3600, 2))) if stats and stats.status == "ok" else None


def run(rsvp, competition, ship, hours, facts):
    return [
        beats_a_plain_guess(competition, ship),
        hackatime_hours(hours, facts.stats),
        hackatime_trust(facts.stats),
        eligible(rsvp),
        lapse_owned(facts.lapses, rsvp.slack_id),
        repo_public(facts.repo),
        commits(facts.repo, hours),
        readme(facts.repo),
        not_shared(rsvp, competition, ship),
    ]


def _check(name, level, detail, people=()):
    result = {"name": name, "level": level, "detail": detail}
    return result | {"people": sorted(people)} if people else result


def beats_a_plain_guess(competition, ship):
    metric = competition.metric
    better = ship.public_score > metric.baseline if metric.higher_is_better else ship.public_score < metric.baseline
    return _check("Beats a plain guess", OK if better else WARN,
                  f"Best live {metric.name} {ship.public_score:.4f}. Guessing the same number for everything scores about {metric.baseline:g}.")


def hackatime_hours(hours, stats):
    name = "Hackatime hours"
    if stats is None:
        return _check(name, UNKNOWN, "No Slack id on this account, so Hackatime couldn't be asked.")
    if stats.status != "ok":
        return _check(name, UNKNOWN, NO_HACKATIME[stats.status])
    tracked = tracked_hours(stats)
    if hours <= tracked:
        return _check(name, OK, f"Hackatime counted {hours_text(tracked)} hours in these projects this week.")
    return _check(name, WARN, f"{hours_text(hours)} hours claimed, Hackatime counted {hours_text(tracked)} in these projects this week.")


def hackatime_trust(stats):
    name = "Hackatime trust"
    if stats is None or stats.status != "ok" or not stats.trust:
        return _check(name, UNKNOWN, "Hackatime didn't say.")
    if stats.trust == "red":
        return _check(name, FAIL, "Hackatime has flagged this account.")
    if stats.trust == "yellow":
        return _check(name, WARN, "Trust level yellow.")
    # blue is Hackatime's level for everyone not rated yet, so it is not a mark against them
    return _check(name, OK if stats.trust in ("green", "blue") else UNKNOWN, f"Trust level {stats.trust}.")


def eligible(rsvp):
    """From what Hack Club Auth said at their last sign-in; signing in again refreshes it."""
    name = "Verified and eligible"
    if rsvp.ysws_eligible:
        return _check(name, OK, "Hack Club says verified and eligible.")
    if rsvp.verification_status == "pending":
        return _check(name, WARN, "Verification is pending. Sign in again once it's done.")
    if rsvp.ysws_eligible is False:
        return _check(name, FAIL, f"Hack Club says not eligible (verification: {rsvp.verification_status or 'none'}). Sign in again if that changed.")
    return _check(name, UNKNOWN, "Hack Club didn't say at sign-in.")


def lapse_owned(timelapses, slack_id):
    name = "Lapse timelapses"
    if not timelapses:
        return _check(name, OK, "None added. They're an optional backup.")
    if not slack_id:
        return _check(name, UNKNOWN, "No Slack id on this account, so the links couldn't be matched.")
    mine = [t for t in timelapses if t and t.status == "ok" and t.owner == slack_id]
    if mine:
        minutes = round(sum(t.seconds for t in mine) / 60)
        return _check(name, OK, f"{len(mine)} of {len(timelapses)} links are this account's, {minutes} minutes in all.")
    if any(t is None or t.status == "unavailable" for t in timelapses):
        return _check(name, UNKNOWN, "Couldn't read every link from Lapse.")
    return _check(name, FAIL, f"None of the {len(timelapses)} links is a timelapse of this account.")


def repo_public(repo):
    if repo["public"] is None:
        return _check("Repo is public", UNKNOWN, "GitHub didn't say.")
    return _check("Repo is public", OK if repo["public"] else FAIL, "Public." if repo["public"] else "No public repo at that link.")


def commits(repo, hours):
    """Commits in the week against the 60 minute rule. Only a count, so it can't see how they were spread."""
    name, count = "Commits", repo["commits"]
    if count is None:
        return _check(name, UNKNOWN, "GitHub didn't say.")
    if repo["empty"]:
        return _check(name, FAIL, "The repo is empty.")
    if not count:
        return _check(name, FAIL, "No commits this week.")
    if count < math.floor(hours):
        return _check(name, WARN, f"{count} commits this week for {hours_text(hours)} hours. The rules ask for one at least every 60 minutes of coding.")
    return _check(name, OK, f"{count} commits this week.")


def readme(repo):
    if repo["readme"] is None:
        return _check("README", UNKNOWN, "GitHub didn't say.")
    return _check("README", OK if repo["readme"] else WARN, "Has one." if repo["readme"] else "No README.")


def not_shared(rsvp, competition, ship):
    """Another person this week with one of the same repos, or a model that made exactly the same demo guesses."""
    name = "Not shared"
    week = Ship.objects.filter(competition=competition.slug)
    repos = {url.lower() for url in week.filter(rsvp=rsvp).values_list("repo_url", flat=True)}
    others = week.exclude(rsvp=rsvp)
    same_repo = set(others.annotate(lower=Lower("repo_url")).filter(lower__in=repos).values_list("rsvp_id", flat=True))
    if same_repo:
        return _check(name, FAIL, "Someone else shipped the same repo this week.", same_repo)
    same_guesses = {person for person, demo in others.filter(status=Ship.SCORED).values_list("rsvp_id", "demo") if ship.demo and demo == ship.demo}
    if same_guesses:
        return _check(name, WARN, "Someone else's model made exactly the same guesses.", same_guesses)
    return _check(name, OK, "Nobody else shipped this repo or these guesses.")
