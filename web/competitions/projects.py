"""A person's week as staff read it: their ships grouped into projects (one GitHub repo each, docs/19-ship-checks.md),
each project's timeline, and the people with something to review. Pure reads: nothing here writes. Drafts (ships
still in pre-flight) never count."""

from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal

from config import haggle
from rsvp.models import RSVP

from . import issues
from .models import Ship, WeekReview

CENT = Decimal("0.01")


@dataclass
class ShipRow:
    ship: Ship
    gap: timedelta | None  # since the previous ship of the same project
    score_change: float | None  # live score minus the previous scored ship's, in this project
    hours: Decimal | None  # Hackatime time since the project's last ship


@dataclass
class Project:
    owner: RSVP
    key: str  # Ship.project_key
    repo_url: str  # the latest ship's
    rows: list[ShipRow]  # oldest first
    commits: int  # sum of the known commits
    best: Ship | None  # the best scored ship
    flags: list  # staff flags of every ship, each with its ship's id under "ship" and number under "number"
    same_as: list[str]  # repo links of this person's other projects that share its code

    @property
    def held(self):
        return sum(row.ship.status == Ship.HELD for row in self.rows)

    @property
    def seconds(self):
        """Hackatime's time across the project's ships this week, where it was read."""
        return sum(row.ship.hackatime_seconds or 0 for row in self.rows)

    @property
    def hours(self):
        """The known hours, never rounded up, so a project just under the minimum never shows as having it."""
        return (Decimal(self.seconds) / 3600).quantize(CENT, ROUND_DOWN)

    @property
    def counts(self):
        """A project counts at review only with PROJECT_MIN_HOURS on Hackatime across its ships that week."""
        return self.seconds >= haggle.PROJECT_MIN_HOURS * 3600

    @property
    def alerts(self):
        return sum(len(issues.alerts(row.ship.findings)) for row in self.rows)

    @property
    def private(self):
        """Still private when last seen: staff can't open it on GitHub, and it can't go to Unified until
        make_repos_public has made it public (docs/22-private-repos.md)."""
        return self.rows[-1].ship.private


@dataclass
class Person:
    rsvp: RSVP
    projects: int
    ships: int
    hours: Decimal
    best_score: float | None
    flags: int
    alerts: int
    held: int
    review: WeekReview | None


def for_person(rsvp, competition):
    """This person's projects of the week, the one with the newest ship first."""
    return _group(shipped(competition).filter(rsvp=rsvp), competition)


def shipped(competition):
    """Every ship of the week that got past pre-flight, oldest first, without its heavy columns."""
    ships = Ship.objects.filter(competition=competition.slug).exclude(status=Ship.DRAFT).select_related("rsvp")
    return ships.defer("screenshot", "predictions", "log", "demo_log", "predict_py").order_by("created", "pk")


def week_people(competition):
    """Everyone who shipped this week, in the order staff should meet them: held ships, then no review yet, then the
    most alerts, then the most flags, then name."""
    reviews = {r.rsvp_id: r for r in WeekReview.objects.filter(competition=competition.slug)}
    people = [_person(rsvp, _group(ships, competition), reviews.get(rsvp.pk), competition) for rsvp, ships in _by_person(competition).items()]
    return sorted(people, key=lambda p: (p.held == 0, p.review is not None, -p.alerts, -p.flags, str(p.rsvp).lower()))


def week_projects(competition):
    """Every project of the week: those with a held ship first, then the most alerts, then the most flags, then the
    newest ship."""
    found = [project for ships in _by_person(competition).values() for project in _group(ships, competition)]
    return sorted(found, key=lambda p: (p.held == 0, -p.alerts, -len(p.flags), -p.rows[-1].ship.created.timestamp()))


def _by_person(competition):
    by_person = {}
    for ship in shipped(competition):
        by_person.setdefault(ship.rsvp, []).append(ship)
    return by_person


def _group(ships, competition):
    """Ships, oldest first, as projects. A project is a repo: two ships of one repo id share a timeline."""
    by_key = {}
    for ship in ships:
        by_key.setdefault(ship.project_key, []).append(ship)
    projects = [_project(key, group, competition) for key, group in by_key.items()]
    return sorted(projects, key=lambda p: (p.rows[-1].ship.created, p.rows[-1].ship.pk), reverse=True)


def _project(key, ships, competition):
    rows = _rows(ships)
    return Project(
        owner=ships[-1].rsvp, key=key, repo_url=ships[-1].repo_url, rows=rows,
        commits=sum(r.ship.commits_since or 0 for r in rows),
        best=_pick(competition)((r.ship for r in rows if _scored(r.ship)), key=lambda s: s.public_score, default=None),
        flags=[{**flag, "ship": ship.pk, "number": ship.number} for ship in ships for flag in issues.staff_flags(ship.findings)],
        same_as=list(dict.fromkeys(f["repo"] for ship in ships for f in ship.findings if f["code"] == "same_code_own" and f.get("repo"))),
    )


def _rows(ships):
    rows, previous, scored = [], None, None
    for ship in ships:
        gap = ship.created - previous.created if previous else None
        change = ship.public_score - scored.public_score if scored and _scored(ship) else None
        rows.append(ShipRow(ship, gap, change, _hours(ship)))
        previous = ship
        scored = ship if _scored(ship) else scored
    return rows


def _scored(ship):
    return ship.status == Ship.SCORED and ship.public_score is not None


def _hours(ship):
    return None if ship.hackatime_seconds is None else (Decimal(ship.hackatime_seconds) / 3600).quantize(CENT)


def _pick(competition):
    """max or min, whichever finds the best score. Both keep the first of a tie, and the ships come oldest first, so
    ties go to the earlier ship, like the leaderboard."""
    return max if competition.metric.higher_is_better else min


def _person(rsvp, projects, review, competition):
    return Person(
        rsvp=rsvp, projects=len(projects), ships=sum(len(p.rows) for p in projects), hours=sum((p.hours for p in projects), Decimal(0)),
        best_score=_pick(competition)((p.best.public_score for p in projects if p.best), default=None),
        flags=sum(len(p.flags) for p in projects), alerts=sum(p.alerts for p in projects), held=sum(p.held for p in projects),
        review=review,
    )
