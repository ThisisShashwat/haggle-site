import io
import math
import zipfile

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render

from config import haggle
from rsvp.models import signed_up_count

from . import catalog, leaderboard


def _rsvp():
    return {"count": signed_up_count(), "goal": haggle.RSVP_GOAL}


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
        **_shops(),
    })


def guides(request):
    return render(request, "competitions/guides.html", {
        "nav": "guides",
        "ours": haggle.OUR_GUIDES,
        "resources": haggle.RESOURCES,
    })


def guide(request, slug):
    """One of our guides: its title from OUR_GUIDES, its text from content/guides/<slug>.md."""
    title = next((t for t, _, s in haggle.OUR_GUIDES if s == slug), None)
    if title is None:
        raise Http404("No such guide")
    body = (catalog.CONTENT_DIR / "guides" / f"{slug}.md").read_text(encoding="utf-8")
    return render(request, "competitions/guide.html", {"nav": "guides", "title": title, "body": body})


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
               "podium_unlock": haggle.PODIUM_UNLOCK_HOURS, "shipping_opens": haggle.SHIPPING_OPENS}
    if tab == "leaderboard":
        context |= _leaderboard_context(request, competition)
        context["target"] = _hours_target(leaderboard.community_hours(competition))
    return render(request, f"competitions/{tab}.html", context)


FIRST_MARK_AT = 20  # percent of the bar where the first mark sits, so the first goal looks close


def _mark_positions(count):
    """Where each podium mark sits on the bar: the first early, the rest evenly up to the end."""
    return [FIRST_MARK_AT + (100 - FIRST_MARK_AT) * i / max(count - 1, 1) for i in range(count)]


def _fill(hours, marks):
    """How full the bar is: straight lines between the marks, so the bar never shows a hidden mark's hours."""
    points = [(0, 0)] + marks
    for (h0, p0), (h1, p1) in zip(points, points[1:]):
        if hours < h1:
            return p0 + (p1 - p0) * (hours - h0) / (h1 - h0)
    return 100


def _hours_target(hours):
    """Everyone's hours this week against every podium mark. Hidden marks keep only their place on the bar."""
    positions = _mark_positions(len(haggle.PODIUM_LADDER))
    rungs = [{"shown": shown, "pct": round(pct), "unlocked": hours >= h,
              "hours": h if shown else None, "prize": prize if shown else None, "picture": picture if shown else None}
             for (h, prize, picture, shown), pct in zip(haggle.PODIUM_LADDER, positions)]
    shown = [r for r in rungs if r["shown"]]
    upcoming = next((r for r in shown if not r["unlocked"]), None)
    return {"hours": hours, "rungs": rungs, "next": upcoming, "to_go": upcoming and upcoming["hours"] - hours,
            "now": next((r for r in reversed(shown) if r["unlocked"]), None),
            "pct": round(_fill(hours, [(h, p) for (h, *_), p in zip(haggle.PODIUM_LADDER, positions)]))}


def starter_kit(request, slug):
    """The example repo as a zip: the code from assets/starter/<slug>/ plus the data files this server has."""
    competition = catalog.get(slug)
    folder = settings.BASE_DIR / "assets" / "starter" / slug
    if competition is None or not folder.is_dir():
        raise Http404("No starter kit")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as kit:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            kit.write(path, f"{slug}/{path.relative_to(folder).as_posix()}")
        for file in competition.files:
            if file.size is not None:
                kit.write(file.path, f"{slug}/{file.name}")
    return HttpResponse(buffer.getvalue(), content_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{slug}-starter.zip"'})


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
