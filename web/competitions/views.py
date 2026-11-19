import math

from django.http import Http404
from django.shortcuts import redirect, render

from config import haggle
from rsvp.models import signed_up_count

from . import catalog, leaderboard


def _road_path(stops):
    """SVG path for the prize map: an S-curve swinging between 25% and 75% of the width, 100 units per checkpoint."""
    d = "M50,0"
    for i in range(stops):
        x, y = (25, 75)[i % 2], 100 * i + 50
        d += f" C50,{y - 25} {x},{y - 25} {x},{y} C{x},{y + 25} 50,{y + 25} 50,{y + 50}"
    return d


ROAD_MAP = {"path": _road_path(len(haggle.PRIZE_ROAD)), "height": 100 * len(haggle.PRIZE_ROAD)}


def _rsvp():
    return {"count": signed_up_count(), "goal": haggle.RSVP_GOAL, "launched": haggle.LAUNCHED}


def home(request):
    return render(request, "competitions/home.html", {
        "nav": "home",
        "rsvp": _rsvp(),
        "steps": haggle.STEPS,
        "weeks": catalog.all_competitions(),
        "prize_road": haggle.PRIZE_ROAD,
        "sticker_hours": haggle.STICKER_HOURS,
        "podium": haggle.PODIUM,
        "faq": haggle.FAQ,
    })


def prizes(request):
    return render(request, "competitions/prizes.html", {
        "nav": "prizes",
        "rsvp": _rsvp(),
        "prize_road": haggle.PRIZE_ROAD,
        "road_map": ROAD_MAP,
        "sticker_hours": haggle.STICKER_HOURS,
        "podium": haggle.PODIUM,
        "stretch_goals": haggle.STRETCH_GOALS,
    })


def _coins(dollars, coin_value):
    """Rounded up, so a coin never buys more than it is worth."""
    return math.ceil(dollars / coin_value)


BLACK_MARKET_LOOKS = ("current", "taped", "shutter", "list", "quiet")  # draft: compare looks with ?look=, drop once one is picked


def shop(request):
    look = request.GET.get("look")
    return render(request, "competitions/shop.html", {
        "nav": "shop",
        "launched": haggle.LAUNCHED,
        "shop": [(name, _coins(usd, haggle.COIN_VALUE), photo) for name, usd, photo in haggle.SHOP],
        "black_market": [
            (name, usd and _coins(usd, haggle.COIN_VALUE), usd and _coins(usd, haggle.BLACK_MARKET_COIN_VALUE), photo)
            for name, usd, photo in haggle.BLACK_MARKET
        ],
        "discount": int(haggle.BLACK_MARKET_COIN_VALUE / haggle.COIN_VALUE),
        "looks": BLACK_MARKET_LOOKS,
        "look": look if look in BLACK_MARKET_LOOKS else BLACK_MARKET_LOOKS[0],
    })


def guides(request):
    return render(request, "competitions/guides.html", {
        "nav": "guides",
        "ours": haggle.OUR_GUIDES,
        "kaggle": haggle.KAGGLE_GUIDES,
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
    context = {"nav": nav, "competition": competition, "tab": tab, "daily_limit": haggle.SUBMISSIONS_PER_DAY}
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
