import secrets

from django.core.cache import cache
from django.db import models
from django.utils import timezone

from config import haggle

COUNT_KEY = "rsvp-count"


class Visitor(models.Model):
    """One browser, keyed by the random id in the `hv` cookie. Attributes are from the first visit."""

    id = models.CharField(primary_key=True, max_length=36)
    first_seen = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen = models.DateTimeField(default=timezone.now)
    landing_path = models.CharField(max_length=300, blank=True)
    referrer = models.CharField(max_length=300, blank=True)
    utm_source = models.CharField(max_length=100, blank=True)
    utm_medium = models.CharField(max_length=100, blank=True)
    utm_campaign = models.CharField(max_length=100, blank=True)
    timezone = models.CharField(max_length=64, blank=True)
    country = models.CharField(max_length=2, blank=True)
    language = models.CharField(max_length=35, blank=True)
    device = models.CharField(max_length=10, blank=True)
    browser = models.CharField(max_length=50, blank=True)
    browser_version = models.CharField(max_length=20, blank=True)
    os = models.CharField(max_length=50, blank=True)
    os_version = models.CharField(max_length=20, blank=True)
    device_model = models.CharField(max_length=60, blank=True)
    # Set when this browser signs in with Hack Club. One person can have many browsers. Anything about
    # people later (ships, hours) should join on this id, never on email: emails differ and change.
    hca_id = models.CharField(max_length=64, blank=True, db_index=True)
    screen = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.id


class Event(models.Model):
    """Anything a visitor did: page views, clicks, form steps, sign-in, Slack. Extra detail goes in `data`."""

    visitor = models.ForeignKey(Visitor, on_delete=models.CASCADE, related_name="events")
    session = models.CharField(max_length=36, db_index=True)
    name = models.CharField(max_length=40, db_index=True)
    path = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(default=timezone.now, db_index=True)
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.name} {self.path}"

    @property
    def details(self):
        return ", ".join(f"{key}: {value}" for key, value in self.data.items() if key != "pv")


class RSVP(models.Model):
    email = models.EmailField()
    visitor = models.ForeignKey(Visitor, null=True, blank=True, on_delete=models.SET_NULL)
    created = models.DateTimeField(default=timezone.now)
    # Filled in by Hack Club Auth. `hca_id` is the stable `sub`; no tokens are kept.
    hca_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    name = models.CharField(max_length=200, blank=True)
    hca_email = models.EmailField(blank=True)
    slack_id = models.CharField(max_length=32, blank=True)
    verification_status = models.CharField(max_length=40, blank=True)
    ysws_eligible = models.BooleanField(null=True)
    signed_in_at = models.DateTimeField(null=True, blank=True)
    slack_joined_at = models.DateTimeField(null=True, blank=True)
    slack_offered_at = models.DateTimeField(null=True, blank=True, help_text="When the one-time Join Slack pop-up was shown.")
    display_name = models.CharField(max_length=30, blank=True, help_text="Their name on the leaderboard, picked after connecting Hackatime.")
    # Filled in when they connect Hackatime (rsvp/hackatime_link.py). The token is encrypted with PII_KEY: any
    # Hackatime token can also read the person's Hackatime API key.
    hackatime_id = models.CharField(max_length=32, unique=True, null=True, blank=True)
    hackatime_token = models.TextField(blank=True, editable=False)
    hackatime_connected_at = models.DateTimeField(null=True, blank=True)
    hackatime_slack_id = models.CharField(max_length=32, blank=True, help_text="The Hackatime account's Slack id when it was connected.")
    # First and last name, birthday, address and GitHub username for Hack Club HQ, encrypted with PII_KEY
    # (rsvp/pii.py). Never shown, never in the admin, never exported by hand (docs/20-pii.md).
    pii = models.TextField(blank=True, editable=False)
    # With HCA_PII_SCOPES on, the Ship tab sends someone missing those details to Hack Club sign-in once; this stops a
    # loop for an account that simply has no address.
    pii_asked_at = models.DateTimeField(null=True, blank=True, help_text="When the Ship tab sent them to Hack Club sign-in for their address and birthday.")
    goal_hours = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Their weekly hours goal on the Ship tab; empty is GOAL_HOURS.")
    # Invites (docs/03-decisions.md, "Invites"): their link is /i/<invite_code>/, made the first time Settings shows it.
    # invited_by is set only on a first ever sign-in that came through someone's link, and never changes after.
    invite_code = models.CharField(max_length=16, unique=True, null=True, blank=True, editable=False)
    invited_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="invitees",
                                   help_text="Whose invite link they signed up through.")

    class Meta:
        verbose_name = "RSVP"

    def __str__(self):
        return self.name or self.email

    @property
    def goal(self):
        """The hours they want to ship each week: their own pick, else everyone's starting goal."""
        return self.goal_hours or haggle.GOAL_HOURS

    @property
    def board_name(self):
        """What the leaderboard shows: the name they picked, else their first name. Never the email."""
        return self.display_name or (self.name.split(" ")[0] if self.name else "Anonymous")

    def ensure_invite_code(self):
        """Their invite code, made and saved the first time it's needed. 48 random bits, so links can't be guessed."""
        if not self.invite_code:
            self.invite_code = secrets.token_urlsafe(6)
            self.save(update_fields=["invite_code"])
        return self.invite_code


def signed_up_count():
    """Signed-in RSVPs for the home page bar. Cached for a minute; a new sign-up clears it at once."""
    return cache.get_or_set(COUNT_KEY, lambda: RSVP.objects.filter(signed_in_at__isnull=False).count(), 60)
