from django.http import Http404
from django.shortcuts import redirect, render

from rsvp.models import RSVP

from . import catalog, leaderboard

# How a week works, shown under the hero: (label, icon, circle style).
STEPS = (
    ("Get the data", "download", "bg-hc-yellow text-base-content"),
    ("Build a detector", "code", "bg-hc-orange text-white"),
    ("Catch the fraudsters", "search", "bg-hc-red text-white"),
    ("Climb the leaderboard", "leader", "bg-hc-blue text-white"),
)

# Prize road: hours unlock a checkpoint, you pick 1 prize there. Prizes are not decided yet, so the site shows "?". See D26.
PRIZE_ROAD = (
    # (hours, card style)
    (5, "bg-hc-yellow text-base-content"),
    (15, "bg-hc-orange text-white"),
    (25, "bg-hc-blue text-white"),
    (45, "bg-hc-purple text-white"),
    (70, "bg-hc-red text-white"),
)

# Everyone who ships this many hours gets free stickers. A thank-you, not a road prize.
STICKER_HOURS = 5


def _road_path(stops):
    """SVG path for the prize map: an S-curve swinging between 25% and 75% of the width, 100 units per checkpoint."""
    d = "M50,0"
    for i in range(stops):
        x, y = (25, 75)[i % 2], 100 * i + 50
        d += f" C50,{y - 25} {x},{y - 25} {x},{y} C{x},{y + 25} 50,{y + 25} 50,{y + 50}"
    return d


ROAD_MAP = {"path": _road_path(len(PRIZE_ROAD)), "height": 100 * len(PRIZE_ROAD)}

# Top 3 each week. Prizes stay secret until launch, only teasers show. Listed in podium order: 2, 1, 3.
PODIUM = (
    (2, "Something big", "bg-hc-cyan text-white", "h-28"),
    (1, "Something crazy", "bg-hc-yellow text-base-content", "h-40"),
    (3, "Something big", "bg-hc-orange text-white", "h-20"),
)

# Placeholder signup goals: more RSVPs, bigger prizes.
STRETCH_GOALS = ((500, "We launch"), (1000, "Bigger grand prize"))

FAQ = (
    ("Who can join?", "Anyone 13 to 18. It's free."),
    ("Do I need to know ML?", "No. Every week has a starter notebook and guides."),
    ("What do I win?", f"Free stickers at {STICKER_HOURS}+ hrs. A prize at each checkpoint. Secret prizes for the top 3."),
    ("Teams?", "Solo only."),
    ("When does it start?", f"When {catalog.RSVP_GOAL} people RSVP. You'll get a Slack ping."),
)

OUR_GUIDES = (
    ("Your first submission", "bolt"),
    ("Using the starter notebook", "terminal"),
    ("Tracking hours with Hackatime", "clock"),
    ("Shipping your project", "github"),
)

# Verified 2026-10-29, see docs/05-research-notes.md.
KAGGLE_GUIDES = (
    ("Intro to Programming", "https://www.kaggle.com/learn/intro-to-programming", "bg-hc-yellow"),
    ("Python", "https://www.kaggle.com/learn/python", "bg-hc-orange"),
    ("Pandas", "https://www.kaggle.com/learn/pandas", "bg-hc-red"),
    ("Intro to Machine Learning", "https://www.kaggle.com/learn/intro-to-machine-learning", "bg-hc-green"),
    ("Intermediate Machine Learning", "https://www.kaggle.com/learn/intermediate-machine-learning", "bg-hc-cyan"),
    ("Intro to Deep Learning", "https://www.kaggle.com/learn/intro-to-deep-learning", "bg-hc-blue"),
    ("Computer Vision", "https://www.kaggle.com/learn/computer-vision", "bg-hc-purple"),
    ("Kaggle competition docs", "https://www.kaggle.com/docs/competitions", "bg-base-300"),
)


def _rsvp():
    count = RSVP.objects.filter(signed_in_at__isnull=False).count()
    return {"count": count, "goal": catalog.RSVP_GOAL, "launched": catalog.LAUNCHED}


def home(request):
    return render(request, "competitions/home.html", {
        "nav": "home",
        "rsvp": _rsvp(),
        "steps": STEPS,
        "weeks": catalog.all_competitions(),
        "prize_road": PRIZE_ROAD,
        "sticker_hours": STICKER_HOURS,
        "podium": PODIUM,
        "faq": FAQ,
    })


def prizes(request):
    return render(request, "competitions/prizes.html", {
        "nav": "prizes",
        "rsvp": _rsvp(),
        "prize_road": PRIZE_ROAD,
        "road_map": ROAD_MAP,
        "sticker_hours": STICKER_HOURS,
        "podium": PODIUM,
        "stretch_goals": STRETCH_GOALS,
    })


def guides(request):
    return render(request, "competitions/guides.html", {
        "nav": "guides",
        "ours": OUR_GUIDES,
        "kaggle": KAGGLE_GUIDES,
    })


def competition_list(request):
    return render(request, "competitions/list.html", {
        "nav": "competitions",
        "weeks": catalog.all_competitions(),
    })


def current_leaderboard(request):
    return redirect("leaderboard", slug=catalog.current().slug)


def detail(request, slug, tab="overview"):
    competition = catalog.get(slug)
    if competition is None:
        raise Http404("No such competition")
    nav = "leaderboard" if tab == "leaderboard" else "competitions"
    context = {"nav": nav, "competition": competition, "tab": tab, "daily_limit": catalog.DAILY_LIMIT}
    if tab == "leaderboard":
        context |= _leaderboard_context(request, competition)
    return render(request, f"competitions/{tab}.html", context)


def _leaderboard_context(request, competition):
    boards = leaderboard.boards(competition)
    board = request.GET.get("board")
    board = board if board in boards else next(iter(boards), None)
    player = request.GET.get("player", "").strip().lower()
    entries = leaderboard.standings(competition, board) if board else []
    return {
        "boards": boards,
        "board": board,
        "player": player,
        "entries": [e for e in entries if player in e.handle],
    }
