"""Deterministic mock standings. The backend replaces this with real scored submissions."""

import random
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from django.utils import timezone

ADJECTIVES = (
    "brave", "sleepy", "quiet", "feral", "tiny", "loud", "lucky", "salty", "cosmic", "polite",
    "rusty", "sneaky", "spicy", "stubborn", "wobbly", "electric", "midnight", "pixel", "turbo", "humble",
)
NOUNS = (
    "tensor", "kernel", "gradient", "neuron", "pancake", "goblin", "otter", "compiler", "falcon",
    "raccoon", "lemur", "dropout", "epoch", "matrix", "walrus", "bagel", "sparrow", "logit", "badger",
)


@dataclass(frozen=True)
class Entry:
    rank: int
    handle: str
    score: float
    entries: int
    last_at: datetime
    delta: int | None = None


@dataclass(frozen=True)
class _Player:
    handle: str
    skill: float
    entries: int
    last_at: datetime


def available_boards(competition):
    return {"active": ("public",), "finished": ("private", "public")}.get(competition.status, ())


def standings(competition, board):
    rng = random.Random(competition.slug)
    players = _players(competition, rng)
    public = _ranked(players, competition, rng.random)
    if board == "public":
        return public
    public_rank = {e.handle: e.rank for e in public}
    private = _ranked(players, competition, random.Random(f"{competition.slug}:private").random)
    return [_with_delta(e, public_rank[e.handle]) for e in private]


def _players(competition, rng):
    handles = _handles(rng, competition.participants)
    end = min(timezone.now(), competition.closes_at)
    window = max((end - competition.opens_at).total_seconds(), 1)
    days = max(window / 86_400, 1)
    return [
        _Player(
            handle=h,
            skill=rng.betavariate(2.2, 3.4),
            entries=rng.randint(1, max(1, int(days * competition.daily_limit * rng.random()))),
            last_at=competition.opens_at + timedelta(seconds=window * rng.random() ** 0.4),
        )
        for h in handles
    ]


def _handles(rng, count):
    pairs = [f"{a}-{n}" for a in ADJECTIVES for n in NOUNS]
    rng.shuffle(pairs)
    return pairs[:count]


def _ranked(players, competition, noise):
    metric = competition.metric
    span = metric.ceiling - metric.baseline
    scored = [(p, metric.baseline + span * min(1, max(0, p.skill + (noise() - 0.5) * 0.06))) for p in players]
    scored.sort(key=lambda ps: ps[1], reverse=metric.higher_is_better)
    return [
        Entry(rank=i, handle=p.handle, score=round(s, metric.decimals), entries=p.entries, last_at=p.last_at)
        for i, (p, s) in enumerate(scored, start=1)
    ]


def _with_delta(entry, public_rank):
    return replace(entry, delta=public_rank - entry.rank)
