from django.http import Http404
from django.shortcuts import redirect, render

from . import catalog, leaderboard

# Placeholder prize road (ship N weeks, unlock the prize). Real milestones are not decided yet.
PRIZE_ROAD = (
    # (weeks shipped, total hours, prize, tile style, photo in assets/prizes/ or "")
    (1, 5, "Stickers", "bg-hc-yellow text-base-content lg:-rotate-2", "prizes/stickers.webp"),
    (2, 15, "Hoodie", "bg-hc-orange text-white lg:rotate-1", "prizes/hoodie.jpg"),
    (3, 30, "Raspberry Pi 5", "bg-hc-blue text-white lg:-rotate-1", "prizes/raspberry-pi-5.jpg"),
    (4, 60, "Jetson Orin Nano", "bg-hc-purple text-white lg:rotate-2", "prizes/jetson-orin-nano.jpg"),
)

# Placeholder signup goals: more RSVPs, bigger prizes.
STRETCH_GOALS = ((250, "Stickers for everyone"), (500, "We launch"), (1000, "Bigger grand prize"))

FAQ = (
    ("Who can join?", "Anyone 13 to 18. It's free."),
    ("Do I need to know ML?", "No. Every week has a starter notebook and guides."),
    ("What do I win?", "Prizes for shipping every week, extra for the top 3."),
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
    return {"count": catalog.RSVP_COUNT, "goal": catalog.RSVP_GOAL, "launched": catalog.LAUNCHED}


def home(request):
    return render(request, "competitions/home.html", {
        "nav": "home",
        "rsvp": _rsvp(),
        "weeks": catalog.all_competitions(),
        "prize_road": PRIZE_ROAD,
        "faq": FAQ,
    })


def prizes(request):
    return render(request, "competitions/prizes.html", {
        "nav": "prizes",
        "rsvp": _rsvp(),
        "prize_road": PRIZE_ROAD,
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
