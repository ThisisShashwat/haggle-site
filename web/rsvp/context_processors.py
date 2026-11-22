from config import haggle

from . import identity
from .views import is_admin


def admin(request):
    """Lets every template show admin-only links, such as the sidebar's Admin button."""
    return {"is_admin": is_admin(request)}


def signed_in(request):
    """The RSVP'd person on this browser, if any: {"name", "number"}. Read from the session, no extra query."""
    return {"me": request.session.get("me") if identity.known(request) else None}  # sessions from before the key change count as signed out


def links(request):
    return {"slack_channel_url": haggle.SLACK_CHANNEL_URL, "credits": haggle.CREDITS, "site_url": haggle.SITE_URL,
            "launched": haggle.LAUNCHED}
