import math

from django.http import FileResponse, Http404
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


ROAD_MAP = {"path": _road_path(len(haggle.ROADMAP)), "height": 100 * len(haggle.ROADMAP)}


def _rsvp():
    return {"count": signed_up_count(), "goal": haggle.RSVP_GOAL, "launched": haggle.LAUNCHED}


def _coins(dollars, coin_value):
    """Rounded up, so a coin never buys more than it is worth."""
    return math.ceil(dollars / coin_value)


def _shops():
    """Both shops in coins: (name, coins, photo) and the black market's (name, shop coins, black market coins, photo)."""
    return {
        "shop": [(name, _coins(usd, haggle.COIN_VALUE), photo) for name, usd, photo in haggle.SHOP],
        "black_market": [
            (name, usd and _coins(usd, haggle.COIN_VALUE), usd and _coins(usd, haggle.BLACK_MARKET_COIN_VALUE), photo)
            for name, usd, photo in haggle.BLACK_MARKET
        ],
        "discount": int(haggle.BLACK_MARKET_COIN_VALUE / haggle.COIN_VALUE),
        "ticket_hours": next(hours for hours, _, picture, _ in haggle.ROADMAP if picture == "ticket"),
    }


def _prize_kinds():
    """What Home and Prizes both show: the leaderboard, the roadmap and the shop."""
    return {
        "podium": haggle.PODIUM,
        "podium_ladder": haggle.PODIUM_LADDER,
        "roadmap": haggle.ROADMAP,
        "road_map": ROAD_MAP,
        "free_hours": haggle.FREE_HOURS_PER_WEEK,
        **_shops(),
    }


def home(request):
    return render(request, "competitions/home.html", {
        "nav": "home",
        "rsvp": _rsvp(),
        "steps": haggle.STEPS,
        "weeks": catalog.all_competitions(),
        "faq": haggle.FAQ,
        **_prize_kinds(),
    })


def prizes(request):
    return render(request, "competitions/prizes.html", {
        "nav": "prizes",
        "rsvp": _rsvp(),
        **_prize_kinds(),
    })


def shop(request):
    return render(request, "competitions/shop.html", {
        "nav": "shop",
        "launched": haggle.LAUNCHED,
        **_shops(),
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
    context = {"nav": nav, "competition": competition, "tab": tab,
               "daily_limit": haggle.SUBMISSIONS_PER_DAY, "free_hours": haggle.FREE_HOURS_PER_WEEK}
    if tab == "leaderboard":
        context |= _leaderboard_context(request, competition)
        context["target"] = _hours_target(leaderboard.community_hours(competition))
    return render(request, f"competitions/{tab}.html", context)


def _hours_target(hours):
    """Everyone's hours this week against the podium ladder: what #2 and #3 win now, and what is next."""
    top = haggle.PODIUM_LADDER[-1][0]
    rungs = [{"hours": h, "prize": prize, "photo": photo, "extra": extra, "pct": round(100 * h / top), "unlocked": hours >= h}
             for h, prize, photo, extra in haggle.PODIUM_LADDER]
    upcoming = next((r for r in rungs if not r["unlocked"]), None)
    now = next((r for r in reversed(rungs) if r["unlocked"]), None)
    return {"hours": hours, "pct": min(100, round(100 * hours / top)), "rungs": rungs,
            "now": now, "next": upcoming, "to_go": upcoming and upcoming["hours"] - hours}


def download(request, slug, name):
    """Serve one of the competition's public files; only names listed in the catalog, only if present."""
    competition = catalog.get(slug)
    file = next((f for f in competition.files if f.name == name and f.size is not None), None) if competition else None
    if file is None:
        raise Http404("No such file")
    return FileResponse(file.path.open("rb"), as_attachment=True, filename=file.name)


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
