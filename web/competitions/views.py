from django.http import Http404
from django.shortcuts import render

from . import catalog, leaderboard

STATUSES = (
    ("active", "Live now", "Open for submissions", "bolt"),
    ("upcoming", "Coming up", "The rest of the season", "clock"),
    ("finished", "Finished", "Final standings", "trophy"),
)

WEEK = (
    ("Monday 00:00", "Data drops", "A new problem, a training set, and a test set with the labels removed."),
    ("All week", "Submit and climb", "Up to 5 submissions a day, each scored on the public 30 percent of the test set."),
    ("Sunday 23:59", "Submissions close", "Pick the two submissions you trust most for final judging."),
    ("Next Monday", "Final standings", "The private 70 percent decides the ranking. The top three get verified."),
)


def home(request):
    live = catalog.live()
    return render(request, "competitions/home.html", {
        "nav": "home",
        "live": live,
        "top": leaderboard.standings(live, "public")[:5] if live else [],
        "season": catalog.all_competitions(),
        "steps": WEEK,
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
        "groups": [(label, [c for c in found if c.status == key]) for key, label, *_ in STATUSES],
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
