"""What the Ship form checks against: the person's own Hackatime projects this week, and the Lapse timelapses they
link. Each answer is cached a minute, so the browser's checks and the form's see the same thing and Hackatime and Lapse
are asked once. A failed answer is cached too, so "try again in a minute" means it."""

from concurrent.futures import ThreadPoolExecutor

from django.core.cache import cache
from django.utils import timezone

from rsvp import hackatime_link

from . import hackatime, lapse

SECONDS = 60


def hackatime_projects(person, competition):
    """[(name, seconds)] the person tracked since the week opened, most first, read with their own token (else their
    public stats); None when Hackatime didn't say."""
    return _cached(f"hackatime-projects:{person.pk}:{competition.slug}", lambda: hackatime.projects(
        person.slack_id, competition.opens_at, timezone.now(), hackatime_link.token_of(person)))


def timelapse(timelapse_id):
    """A lapse.Timelapse for an id that lapse.parse took out of a link."""
    return _cached(f"lapse:{timelapse_id}", lambda: lapse.timelapse(timelapse_id))


def timelapses(ids):
    """A lapse.Timelapse for each id, asked at once, so a slow Lapse costs one timeout, not one per link."""
    with ThreadPoolExecutor() as pool:
        return list(pool.map(timelapse, ids))


def _cached(key, ask):
    """Kept inside a dict, so an answer of None is cached like any other."""
    kept = cache.get(key)
    if kept is None:
        kept = {"answer": ask()}
        cache.set(key, kept, SECONDS)
    return kept["answer"]
