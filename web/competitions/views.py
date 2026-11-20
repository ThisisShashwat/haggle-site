import math

from django.http import FileResponse, Http404
from django.shortcuts import redirect, render

from config import haggle
from rsvp.models import signed_up_count

from . import catalog, leaderboard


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
    }


def _prize_kinds():
    """What Home and Prizes both show: stickers, the weekly fee, the podium and the shop."""
    return {
        "sticker_hours": haggle.STICKER_HOURS,
        "fee_hours": haggle.WEEKLY_FEE_HOURS,
        "podium": haggle.PODIUM,
        "podium_ladder": haggle.PODIUM_LADDER,
        "podium_unlock": haggle.PODIUM_UNLOCK_HOURS,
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
               "daily_limit": haggle.SUBMISSIONS_PER_DAY, "fee_hours": haggle.WEEKLY_FEE_HOURS,
               "podium_unlock": haggle.PODIUM_UNLOCK_HOURS}
    if tab == "leaderboard":
        context |= _leaderboard_context(request, competition)
        context["target"] = _hours_target(leaderboard.community_hours(competition))
    return render(request, f"competitions/{tab}.html", context)


def _hours_target(hours):
    """Everyone's hours this week against the shown podium marks; hidden marks are only counted, never described."""
    shown = [rung for rung in haggle.PODIUM_LADDER if rung[3]]
    top = shown[-1][0]
    rungs = [{"hours": h, "prize": prize, "picture": picture, "pct": round(100 * h / top), "unlocked": hours >= h}
             for h, prize, picture, _ in shown]
    upcoming = next((r for r in rungs if not r["unlocked"]), None)
    now = next((r for r in reversed(rungs) if r["unlocked"]), None)
    return {"hours": hours, "pct": min(100, round(100 * hours / top)), "rungs": rungs,
            "hidden": len(haggle.PODIUM_LADDER) - len(shown), "now": now, "next": upcoming,
            "to_go": upcoming and upcoming["hours"] - hours}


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
