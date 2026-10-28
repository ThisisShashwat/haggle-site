from django.http import Http404
from django.shortcuts import redirect, render

from . import catalog, leaderboard

# Draft reward model (D20): points = approved hours x rank multiplier. Numbers are placeholders.
MULTIPLIERS = (("1x", "Everyone"), ("1.5x", "Top 25%"), ("2x", "Top 3"))
MILESTONES = ((2, "Stickers"), (10, "Hack Club hoodie"), (20, "Raspberry Pi 5"), (62, "Jetson Orin Nano"))

SECTIONS = (
    ("competitions", "Competitions", "This season's rounds", "trophy"),
    ("current_leaderboard", "Leaderboard", "Opens at launch", "leader"),
    ("prizes", "Prizes", "Hours x rank", "badge-award"),
    ("guides", "Guides", "New to ML? Start here", "docs"),
)

# Placeholder signup goals: more RSVPs, bigger prizes.
STRETCH_GOALS = ((250, "Stickers for everyone"), (500, "We launch"), (1000, "Bigger grand prize"))

FAQ = (
    ("Who can join?", "Anyone 13 to 18. It's free."),
    ("Do I need to know ML?", "No. Every week has a starter notebook and guides."),
    ("What do I win?", "Points for every hour, multiplied by your rank. Prizes at milestones."),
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
        "sections": SECTIONS,
        "faq": FAQ,
    })


def prizes(request):
    return render(request, "competitions/prizes.html", {
        "nav": "prizes",
        "rsvp": _rsvp(),
        "multipliers": MULTIPLIERS,
        "milestones": MILESTONES,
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
