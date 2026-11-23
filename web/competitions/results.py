"""Findings after a run (docs/19-ship-checks.md, "After the run"): why it failed, in plain rules first and the AI
second, or what staff should know about a score. A crash on the hidden rows is never explained beyond a fixed
sentence: that run had the hidden rows, so neither its output nor the AI goes near it."""

from config import haggle

from . import ai, rules
from .models import Ship

EXPLAINED = ("install_failed", "crashed", "timeout", "no_predictions", "bad_predictions")


def after_run(ship, report, competition):
    if ship.status == Ship.FAILED:
        return _failure(ship, report, competition)
    if ship.status == Ship.SCORED:
        return _scored(ship, competition)
    return []


def _failure(ship, report, competition):
    code = ship.error_code
    if code == "crashed" and report.get("run") == "hidden":
        return [_f("crash_hidden_only")]
    found = []
    if code == "install_failed":
        found = rules.pip_findings(ship.install_log)
    elif code == "crashed":
        found = rules.crash_findings(str(report.get("detail", "")))
    found = [{**f, "by": "rule"} for f in found]
    if not found and code in EXPLAINED:
        install_log = ship.install_log if code == "install_failed" else ""
        _, found = ai.explain(competition, ship.predict_py, ship.demo_log, install_log, code, ship.findings)
    if not found and code == "crashed":
        found = [_f("crash_unknown")]
    return found


def _scored(ship, competition):
    found = []
    metric = competition.metric
    if (ship.public_score < metric.baseline) if metric.higher_is_better else (ship.public_score > metric.baseline):
        found.append(_f("worse_than_guess"))
    jump = _jump(ship, competition)
    if jump:
        found.append(jump)
    others = _same_guesses(ship, competition)
    if others:
        found.append(_f("same_guesses_other", others=others))
    return found


def _jump(ship, competition):
    """A much better live score with almost no code changed since this project's last scored ship."""
    if not ship.repo_id or ship.lines_changed is None or ship.lines_changed >= haggle.BIG_JUMP_LINES:
        return None
    previous = (Ship.objects.filter(rsvp=ship.rsvp, competition=competition.slug, repo_id=ship.repo_id, status=Ship.SCORED,
                                    created__lt=ship.created).order_by("-created").only("public_score").first())
    if previous is None:
        return None
    gain = previous.public_score - ship.public_score
    gain = -gain if competition.metric.higher_is_better else gain
    return _f("big_jump", gain=f"{gain:.4f}", lines=ship.lines_changed) if gain > haggle.BIG_JUMP else None


def _same_guesses(ship, competition):
    if not ship.demo:
        return []
    scored = Ship.objects.filter(competition=competition.slug, status=Ship.SCORED).exclude(rsvp=ship.rsvp)
    return sorted({person for person, demo in scored.values_list("rsvp_id", "demo") if demo == ship.demo})


def _f(code, **values):
    return {"code": code, "by": "rule", **values}
