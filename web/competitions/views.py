from django.http import Http404
from django.shortcuts import redirect, render

from . import catalog, leaderboard

# Prize road: hours unlock a stop, you pick one prize there. Placeholder items, see D26.
PRIZE_ROAD = (
    # (hours, card style, options as (name, photo in assets/prizes/))
    (7, "bg-hc-yellow text-base-content", (("Stickers", "prizes/stickers.webp"), ("Hoodie", "prizes/hoodie.jpg"))),
    (30, "bg-hc-orange text-white", (("AI Camera", "prizes/ai-camera.jpg"), ("AI HAT+", "prizes/ai-hat.jpg"))),
    (60, "bg-hc-blue text-white", (("Raspberry Pi 5", "prizes/raspberry-pi-5.jpg"), ("Raspberry Pi 500", "prizes/pi-500.jpg"))),
)

# Top 3 each week. Prizes stay secret until launch, only teasers show. Listed in podium order: 2, 1, 3.
PODIUM = (
    (2, "Something big", "bg-hc-cyan text-white", "h-28"),
    (1, "Something crazy", "bg-hc-yellow text-base-content", "h-40"),
    (3, "Something big", "bg-hc-orange text-white", "h-20"),
)

# Placeholder signup goals: more RSVPs, bigger prizes.
STRETCH_GOALS = ((250, "Stickers for everyone"), (500, "We launch"), (1000, "Bigger grand prize"))

FAQ = (
    ("Who can join?", "Anyone 13 to 18. It's free."),
    ("Do I need to know ML?", "No. Every week has a starter notebook and guides."),
    ("What do I win?", "A prize at every stop on the road. Secret prizes for the top 3."),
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
        "podium": PODIUM,
        "faq": FAQ,
    })


def prizes(request):
    return render(request, "competitions/prizes.html", {
        "nav": "prizes",
        "rsvp": _rsvp(),
        "prize_road": PRIZE_ROAD,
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
