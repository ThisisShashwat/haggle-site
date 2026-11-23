"""Standings from scored ships (each person's best live ship), and everyone's hours for the podium bar."""

from dataclasses import dataclass
from datetime import datetime

from django.db.models import Sum

from .models import Ship, WeekReview


@dataclass
class Entry:
    handle: str
    ship_id: int
    entries: int
    last_at: datetime
    score: float = 0
    rank: int = 0
    delta: int = 0


def boards(competition):
    return {"active": ["public"], "finished": ["private", "public"]}.get(competition.status, [])


def community_hours(competition):
    """Everyone's hours this week, for the podium bar. It moves as people ship: Hackatime's hours on every ship (each
    counts the time since that project's last ship, so they add up; held ships don't count). Once a person's week is
    reviewed, the hours staff approved replace theirs, and a rejected week counts 0."""
    if competition.status == "upcoming":
        return 0
    decided = {r.rsvp_id: r for r in WeekReview.objects.filter(competition=competition.slug, status__in=(WeekReview.APPROVED, WeekReview.REJECTED))}
    tracked = (Ship.objects.filter(competition=competition.slug, status__in=(Ship.QUEUED, Ship.RUNNING, Ship.SCORED, Ship.FAILED))
               .exclude(rsvp_id__in=decided).aggregate(seconds=Sum("hackatime_seconds"))["seconds"] or 0)
    approved = sum(r.total_hours for r in decided.values() if r.status == WeekReview.APPROVED)
    return int(tracked / 3600 + float(approved))


def standings(competition, board):
    """One row per person: their best ship on the live (public) score, ties to the earlier ship. The final board
    ranks that same ship by its final score, as the rules say."""
    best, counts, last = {}, {}, {}
    for ship in Ship.objects.filter(competition=competition.slug, status=Ship.SCORED).select_related("rsvp").order_by("created"):
        person = ship.rsvp_id
        counts[person] = counts.get(person, 0) + 1
        last[person] = ship.created
        if person not in best or _better(ship.public_score, best[person].public_score, competition):
            best[person] = ship
    entries = [Entry(s.rsvp.board_name, s.pk, counts[p], last[p], s.public_score) for p, s in best.items()]
    shipped_at = {s.pk: s.created for s in best.values()}
    _rank(entries, competition, shipped_at)
    if board == "private":
        public_rank = {e.ship_id: e.rank for e in entries}
        finals = {s.pk: s.private_score for s in best.values()}
        for e in entries:
            e.score = finals[e.ship_id]
        _rank(entries, competition, shipped_at)
        for e in entries:
            e.delta = public_rank[e.ship_id] - e.rank
    return entries


def best_ship(competition, rsvp):
    """This person's best scored ship this week, the one the board ranks them by (ties to the earlier), or None."""
    best = None
    scored = Ship.objects.filter(competition=competition.slug, rsvp=rsvp, status=Ship.SCORED)
    for ship in scored.defer("screenshot", "predictions", "log").order_by("created"):
        if best is None or _better(ship.public_score, best.public_score, competition):
            best = ship
    return best


def _better(a, b, competition):
    return a > b if competition.metric.higher_is_better else a < b


def _rank(entries, competition, shipped_at):
    sign = -1 if competition.metric.higher_is_better else 1
    entries.sort(key=lambda e: (sign * e.score, shipped_at[e.ship_id]))
    for i, e in enumerate(entries, start=1):
        e.rank = i
