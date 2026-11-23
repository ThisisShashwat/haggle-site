"""Connecting a person's Hackatime account (OAuth, scopes profile and read), so their hours can be read even when
their public stats are off. Only an account with the person's own Slack id may be connected, and one Hackatime
account to one person: otherwise anyone could claim a friend's hours. The access token is stored encrypted with
PII_KEY (rsvp/pii.py), because any Hackatime token can also read the person's Hackatime API key, which can send coding
time; without PII_KEY it isn't stored. Hackatime's GitHub username goes into the person's encrypted PII, for HQ."""

from authlib.integrations.django_client import OAuth, OAuthError
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from . import pii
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


@sensitive_variables("token", "me")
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


@sensitive_variables("me", "access_token")
def link(rsvp, me, access_token):
    """Store the link after checking it is the person's own account."""
    hackatime_id, slack_id = str(me.get("id") or ""), str(me.get("slack_id") or "")
    if not hackatime_id:
        raise Refused("Hackatime didn't say which account that is. Try again.")
    if not rsvp.slack_id:  # with no Slack id to compare, any account could be claimed, a friend's or one to squat
        raise Refused("Link Slack to your Hack Club account first, then sign in here again and connect Hackatime.")
    if slack_id != rsvp.slack_id:
        raise Refused("That Hackatime account belongs to a different Slack account than yours.")
    if RSVP.objects.filter(hackatime_id=hackatime_id).exclude(pk=rsvp.pk).exists():
        raise Refused("That Hackatime account is already connected to someone else.")
    rsvp.hackatime_id, rsvp.hackatime_token, rsvp.hackatime_connected_at = hackatime_id, pii.seal(access_token), timezone.now()
    rsvp.hackatime_slack_id = slack_id
    if "github_username" in me:
        pii.write(rsvp, {"github_username": str(me["github_username"] or "").strip()})
    rsvp.save(update_fields=["hackatime_id", "hackatime_token", "hackatime_connected_at", "hackatime_slack_id", "pii"])


def token_of(rsvp):
    """The person's Hackatime access token, or None when there is none, no PII_KEY key reads it, or their Slack id
    is no longer the one the Hackatime account had when it was connected. Tokens stored before PII_KEY (sealed with
    a key from SECRET_KEY), or before the Slack id was kept, read as None: the person connects again."""
    if not rsvp.slack_id or rsvp.hackatime_slack_id != rsvp.slack_id:
        return None
    return pii.unseal(rsvp.hackatime_token)
