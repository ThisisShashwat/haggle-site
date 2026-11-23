"""Connecting a person's Hackatime account (OAuth, scopes profile and read), so their hours can be read even when
their public stats are off. Only an account with the person's own Slack id may be connected, and one Hackatime
account to one person: otherwise anyone could claim a friend's hours. The access token is stored encrypted, because
any Hackatime token can also read the person's Hackatime API key, which can send coding time."""

import base64
import hashlib

from authlib.integrations.django_client import OAuth, OAuthError
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .models import RSVP

BASE = "https://hackatime.hackclub.com"

oauth = OAuth()
oauth.register(  # client id and secret come from AUTHLIB_OAUTH_CLIENTS in settings
    "hackatime",
    authorize_url=f"{BASE}/oauth/authorize",
    access_token_url=f"{BASE}/oauth/token",
    api_base_url=f"{BASE}/api/v1/",
    client_kwargs={"scope": "profile read"},
)


class Refused(Exception):
    """Why a Hackatime account wasn't connected, in words for the person."""


def redirect_to_hackatime(request):
    return oauth.hackatime.authorize_redirect(request, request.build_absolute_uri(reverse("hackatime_callback")))


def finish(request, rsvp):
    """Exchange the code, read who the Hackatime account is, and store the link on `rsvp`."""
    if "error" in request.GET:
        raise Refused("Hackatime wasn't connected.")
    try:
        token = oauth.hackatime.authorize_access_token(request)
        me = oauth.hackatime.get("authenticated/me", token=token).json()
    except (OAuthError, ValueError) as error:
        raise Refused("Hackatime didn't finish connecting. Try again.") from error
    link(rsvp, me, token["access_token"])


def link(rsvp, me, access_token):
    """Store the link after checking it is the person's own account."""
    hackatime_id, slack_id = str(me.get("id") or ""), me.get("slack_id") or ""
    if not hackatime_id:
        raise Refused("Hackatime didn't say which account that is. Try again.")
    if rsvp.slack_id and slack_id != rsvp.slack_id:
        raise Refused("That Hackatime account belongs to a different Slack account than yours.")
    if RSVP.objects.filter(hackatime_id=hackatime_id).exclude(pk=rsvp.pk).exists():
        raise Refused("That Hackatime account is already connected to someone else.")
    rsvp.hackatime_id, rsvp.hackatime_token, rsvp.hackatime_connected_at = hackatime_id, _cipher().encrypt(access_token.encode()).decode(), timezone.now()
    rsvp.save(update_fields=["hackatime_id", "hackatime_token", "hackatime_connected_at"])


def token_of(rsvp):
    """The person's Hackatime access token, or None when there is none or it can't be read (a new SECRET_KEY)."""
    if not rsvp.hackatime_token:
        return None
    try:
        return _cipher().decrypt(rsvp.hackatime_token.encode()).decode()
    except InvalidToken:
        return None


def _cipher():
    """A key of its own, derived from SECRET_KEY: rotating that key only means people connect again."""
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"hackatime-token|{settings.SECRET_KEY}".encode()).digest()))
