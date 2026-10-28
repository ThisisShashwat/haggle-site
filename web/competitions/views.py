from django.http import Http404
from django.shortcuts import render

from . import catalog, leaderboard

STATUSES = (("active", "Live"), ("upcoming", "Upcoming"), ("finished", "Finished"))

# Placeholder prize road (ship N weeks, unlock the prize). Real milestones are not decided yet.
PRIZE_ROAD = (
    (1, "Stickers"),
    (3, "Hoodie"),
    (6, "Raspberry Pi 5"),
    (10, "Jetson Orin Nano"),
)


def home(request):
    live = catalog.live()
    return render(request, "competitions/home.html", {
        "nav": "home",
        "live": live,
        "top": leaderboard.standings(live, "public")[:5] if live else [],
        "season": catalog.all_competitions(),
        "prize_road": PRIZE_ROAD,
    })


def competition_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    found = catalog.search(query, status)
    return render(request, "competitions/list.html", {
        "nav": "competitions",
        "query": query,
        "status": status,
        "statuses": STATUSES,
        "groups": [(label, [c for c in found if c.status == key]) for key, label in STATUSES],
        "found": found,
    })


def detail(request, slug, tab="overview"):
    competition = catalog.get(slug)
    if competition is None:
        raise Http404("No such competition")
    context = {"nav": "competitions", "competition": competition, "tab": tab, "daily_limit": catalog.DAILY_LIMIT}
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
