"""Slack messages about ships (docs/19-ship-checks.md). The person gets a DM when their ship is scored or fails, so
nobody has to wait on the page. Staff get a line in #haggle-construction for every ship as it enters the queue
(with any alerts on it), for a held ship, and for alerts the run raised. Messages are our own words and numbers; anything from a participant is escaped for Slack, and
nothing about hidden rows ever goes out."""

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from config import haggle
from rsvp import slack

from . import catalog, issues, leaderboard
from .models import Ship


def shipped(ship):
    """When a ship enters the queue: one line for staff about every ship, with any alerts its checks raised on the
    same line. A held ship gets its own alert instead."""
    if ship.status == Ship.HELD:
        slack.post_staff(f"{_test()}:rotating_light: Held for a person: {_who(ship)}. {_texts(_held(ship))} "
                         f"They see it as queued. <{_url(reverse('reviews'))}|Release or reject>")
        return
    hours = f", {ship.tracked_hours} h on Hackatime" if ship.tracked_hours is not None else ""
    text = f"{_test()}:ship: Shipped: {_who(ship)}, {slack.code(ship.repo_url.removeprefix('https://github.com/'))}{hours}."
    alerts = issues.alerts(ship.findings)
    if alerts:
        text += f" Flagged: {_texts(alerts)} <{_url(reverse('reviews'))}|Reviews>"
    slack.post_staff(text)


def finished(ship, new_findings):
    """After the run: one DM to the owner, and staff alerts for anything new."""
    if ship.notified_at is None and ship.finished and ship.rsvp.slack_id:
        slack.dm(ship.rsvp.slack_id, _result(ship))
        Ship.objects.filter(pk=ship.pk).update(notified_at=timezone.now())
    if issues.alerts(new_findings):
        _alert(ship, issues.alerts(new_findings))


def exported(user, competition, rows):
    """Every download of the CSV for HQ, in the staff channel: if a staff account is ever taken over, the others see it.
    Only who, which week and how many rows; never what is in it."""
    slack.post_staff(f"{_test()}:inbox_tray: {slack.code(user.first_name or user.username)} downloaded the CSV for HQ of "
                     f"{competition.title}: {rows} rows with names, birthdays and addresses.")


def _result(ship):
    competition = catalog.get(ship.competition)
    link = f"<{_url(reverse('ship', args=[ship.pk]))}|"
    if ship.status == Ship.FAILED:
        return f"Your ship #{ship.pk} for {competition.title} didn't run. {slack.escape(ship.error)} {link}See what to fix>"
    text = (f"Your ship #{ship.pk} for {competition.title} is scored: {ship.public_score:.4f} live "
            f"{competition.metric.name} ({'higher' if competition.metric.higher_is_better else 'lower'} is better).")
    best = leaderboard.best_ship(competition, ship.rsvp)
    entry = best and next((e for e in leaderboard.standings(competition, "public") if e.ship_id == best.pk), None)
    if entry and entry.ship_id == ship.pk:
        text += f" You're #{entry.rank} on the live board."
    elif entry:
        text += f" Your best is still ship #{entry.ship_id}, #{entry.rank} on the live board."
    return f"{text} Coins come once a person reviews your projects after the week closes. {link}Play against your model>"


def _alert(ship, findings):
    slack.post_staff(f"{_test()}Flagged: {_who(ship)}. {_texts(findings)} <{_url(reverse('reviews'))}|Reviews>")


def _held(ship):
    return [f for f in ship.findings if f["code"] == "suspicious_code" and f.get("certain")]


def _who(ship):
    return f"<{_url(reverse('ship', args=[ship.pk]))}|ship #{ship.pk}> by {slack.code(ship.rsvp.name or ship.rsvp.board_name)}"


def _texts(findings):
    """Each finding's sentence as a code span: it may carry a file name or path from the participant's repo."""
    return " ".join(slack.code(issues.text(f)) for f in findings)


def _url(path):
    return (settings.SERVER_URL or haggle.SITE_URL) + path


def _test():
    """Staff alerts from a test server say so: they share the staff channel with the live site."""
    return "[test server] " if settings.SERVER_URL and settings.SERVER_URL != haggle.SITE_URL else ""
