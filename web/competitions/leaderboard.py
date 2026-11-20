"""Mock standings, seeded by slug so they never change. The backend replaces this with real scores."""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.utils import timezone

ADJECTIVES = "brave sleepy quiet feral tiny loud lucky salty cosmic polite rusty sneaky spicy turbo humble".split()
NOUNS = "tensor kernel gradient neuron pancake goblin otter compiler falcon raccoon lemur epoch walrus bagel logit".split()


@dataclass
class Entry:
    handle: str
    skill: float
    entries: int
    last_at: datetime
    score: float = 0
    rank: int = 0
    delta: int = 0


def boards(competition):
    return {"active": ["public"], "finished": ["private", "public"]}.get(competition.status, [])


def community_hours(competition):
    """Everyone's tracked hours this week; 0 until the week runs."""
    return 0 if competition.status == "upcoming" else random.Random(f"{competition.slug}:hours").randint(450, 650)


def standings(competition, board):
    rng = random.Random(competition.slug)
    players = _players(competition, rng)
    _rank(players, competition, random.Random(f"{competition.slug}:public"))
    if board == "private":
        public_rank = {p.handle: p.rank for p in players}
        _rank(players, competition, random.Random(f"{competition.slug}:private"))
        for p in players:
            p.delta = public_rank[p.handle] - p.rank
    return sorted(players, key=lambda p: p.rank)


def _players(competition, rng):
    handles = [f"{a}-{n}" for a in ADJECTIVES for n in NOUNS]
    rng.shuffle(handles)
    window = (min(timezone.now(), competition.closes_at) - competition.opens_at).total_seconds()
    return [
        Entry(h, rng.betavariate(2.2, 3.4), rng.randint(1, 20), competition.opens_at + timedelta(seconds=window * rng.random()))
        for h in handles[:competition.participants]
    ]


def _rank(players, competition, rng):
    m = competition.metric
    for p in players:
        p.score = m.baseline + (m.ceiling - m.baseline) * min(1, max(0, p.skill + rng.uniform(-0.03, 0.03)))
    players.sort(key=lambda p: p.score, reverse=m.higher_is_better)
    for i, p in enumerate(players, start=1):
        p.rank = i
