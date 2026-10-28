from django.http import Http404
from django.shortcuts import render

from . import catalog, leaderboard
from .forms import SubmissionForm
from .submission_check import check_submission, passed

STATUS_ORDER = ("active", "upcoming", "finished")
STATUS_FILTERS = (
    ("", "All", "Every round, past and future", "grid"),
    ("active", "Live now", "Open for submissions", "bolt"),
    ("upcoming", "Coming up", "The rest of the season", "clock"),
    ("finished", "Finished", "Final standings and winners", "trophy"),
)


def home(request):
    live = catalog.live()
    return render(request, "competitions/home.html", {
        "nav": "home",
        "live": live,
        "top": leaderboard.standings(live, "public")[:5] if live else [],
        "season": catalog.all_competitions(),
    })


def competition_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    found = catalog.search(query, status)
    groups = [(s, [c for c in found if c.status == s]) for s in STATUS_ORDER]
    return render(request, "competitions/list.html", {
        "nav": "competitions",
        "query": query,
        "status": status,
        "filters": STATUS_FILTERS,
        "groups": [(s, comps) for s, comps in groups if comps],
    })


def overview(request, slug):
    return _render_tab(request, slug, "overview")


def data(request, slug):
    competition = _get(slug)
    return _render_tab(request, slug, "data", preview=catalog.preview(competition))


def standings(request, slug):
    competition = _get(slug)
    boards = leaderboard.available_boards(competition)
    board = request.GET.get("board")
    board = board if board in boards else (boards[0] if boards else None)
    entries = leaderboard.standings(competition, board) if board else []
    return _render_tab(request, slug, "leaderboard", boards=boards, board=board, entries=entries)


def rules(request, slug):
    return _render_tab(request, slug, "rules")


def submit(request, slug):
    competition = _get(slug)
    form = SubmissionForm(request.POST or None, request.FILES or None)
    checks = None
    if request.method == "POST" and form.is_valid() and competition.status == "active":
        checks = check_submission(form.cleaned_data["file"], competition)
    return _render_tab(
        request, slug, "submit", form=form, checks=checks, ok=checks is not None and passed(checks),
    )


def _get(slug):
    competition = catalog.get(slug)
    if competition is None:
        raise Http404("No such competition")
    return competition


def _render_tab(request, slug, tab, **context):
    competition = _get(slug)
    return render(request, f"competitions/detail/{tab}.html", {
        "nav": "competitions",
        "competition": competition,
        "tab": tab,
        **context,
    })
