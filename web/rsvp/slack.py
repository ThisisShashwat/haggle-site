"""Slack bot calls: add someone to the program channels, and log each sign-up in a private channel.
Every call is skipped when SLACK_BOT_TOKEN is not set, so the site works without Slack in development."""

import logging

from django.conf import settings
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

log = logging.getLogger(__name__)


def ready():
    """The "add me" button can work: a bot token and at least one channel."""
    return bool(settings.SLACK_BOT_TOKEN and settings.SLACK_CHANNELS)


def way_in(rsvp):
    """How someone joins from a Join Slack button: "invite" (the bot adds them to the channels), "channel" (a link to
    #haggle, when the bot isn't set up) or "signup" (their Hack Club account has no Slack yet: join Slack first)."""
    if not rsvp.slack_id:
        return "signup"
    return "invite" if ready() else "channel"


def _client():
    return WebClient(token=settings.SLACK_BOT_TOKEN, timeout=5) if settings.SLACK_BOT_TOKEN else None


def _join(client, channel):
    """A bot can only invite people into channels it is in. Join public channels itself (needs channels:join);
    private channels need the bot added by hand, so a failure here is ignored."""
    try:
        client.conversations_join(channel=channel)
    except SlackApiError:
        pass


def invite(slack_id):
    """Add the user to every channel in SLACK_CHANNELS. Returns Slack's error codes; empty means it all worked."""
    client = _client()
    if not client:
        return ["slack_not_configured"]
    errors = []
    for channel in settings.SLACK_CHANNELS:
        try:
            _join(client, channel)
            client.conversations_invite(channel=channel, users=slack_id)
        except SlackApiError as error:
            if error.response["error"] != "already_in_channel":
                errors.append(error.response["error"])
        except Exception as error:  # Slack down or unreachable: the person gets the fallback links
            log.warning("Slack invite failed: %r", error)
            errors.append("slack_unreachable")
    return errors


def log_signup(rsvp, number):
    """Post the new sign-up's name and Slack id to the private log channel."""
    client = _client()
    if not (client and settings.SLACK_LOG_CHANNEL):
        return
    who = f"<@{rsvp.slack_id}> `{rsvp.slack_id}`" if rsvp.slack_id else "no Slack id"
    try:
        _join(client, settings.SLACK_LOG_CHANNEL)
        client.chat_postMessage(channel=settings.SLACK_LOG_CHANNEL, text=f"RSVP #{number}: {rsvp.name} ({who})")
    except Exception as error:  # never let Slack break someone's sign-up
        log.warning("Slack sign-up log failed: %r", error)



def dm(slack_id, text):
    """A direct message from the bot (needs im:write). Never raises: Slack being down must not break scoring."""
    _post(slack_id, text)


def post_staff(text):
    """A line in the private staff channel, SLACK_LOG_CHANNEL (#haggle-construction)."""
    if settings.SLACK_LOG_CHANNEL:
        _post(settings.SLACK_LOG_CHANNEL, text)


def escape(text):
    """Text from a participant, safe inside a Slack message: no links, mentions, line breaks or code fences of its own.
    Wrap it in backticks (see `code`) where formatting characters could matter."""
    flat = " ".join(str(text).split()).replace("`", "'")
    return flat.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def code(text):
    """Participant text as an inline code span: Slack shows it literally, no bold, links or emoji."""
    return f"`{escape(text)}`"


def _post(channel, text):
    client = _client()
    if not (client and channel):
        return
    try:
        client.chat_postMessage(channel=channel, text=text, unfurl_links=False, unfurl_media=False)
    except Exception as error:
        log.warning("Slack message failed: %r", error)
