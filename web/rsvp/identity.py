"""Who a browser is. Only a finished Hack Club sign-in writes it.

The session key was "rsvp" until 2026-11-22. Back then the home page's Join box also wrote it with the RSVP of
whatever email was typed, before any sign-in, so an old session may name someone else. The new key ignores every
session from before: people sign in once more.
"""

from .models import RSVP

KEY = "person"


def remember(session, rsvp):
    session[KEY] = rsvp.pk


def signed_in(request):
    """The signed-in RSVP of this browser, or None."""
    return RSVP.objects.filter(pk=request.session.get(KEY), signed_in_at__isnull=False).first()


def known(request):
    """True if this browser finished a sign-in under the current key (no database query)."""
    return KEY in request.session
