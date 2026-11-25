"""Ships, the hidden answers they are scored against, and staff's weekly review of a person. A competition itself still
lives in catalog.py; rows here point at it by slug. The rules for moving a ship along live in ships.py, the maths in
scoring.py, the staff's side of the weekly review in reviews.py."""

import gzip
import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from config import haggle
from rsvp.models import RSVP

from . import sealed


class AnswerKey(models.Model):
    """The hidden rows of one week. Only the runner ever sees the features (as test.csv); the answers and the
    public/final split never leave this table. Both are stored encrypted under HIDDEN_ROWS_KEY (sealed.py). Demo rows
    are public projects from train.csv that every ship guesses in a separate run, before the hidden rows reach it, for
    its playable page."""

    competition = models.CharField(max_length=50, unique=True)
    features = models.BinaryField()  # sealed gzip of the hidden test.csv: rows shuffled, label columns removed
    demo_features = models.BinaryField(default=b"")  # gzip of the demo test.csv, same columns
    answers = models.BinaryField()  # sealed gzip CSV: id, target, public (hidden rows only)
    demo = models.BinaryField()  # gzip CSV: the demo rows with every column, their real target included
    hidden_rows = models.PositiveIntegerField()
    demo_rows = models.PositiveIntegerField()
    uploaded = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Hidden rows of {self.competition}"

    @property
    def version(self):
        """Changes whenever the key is uploaded again, so runners know to fetch a fresh test.csv."""
        return self.uploaded.strftime("%Y%m%d%H%M%S")

    def features_csv(self):
        return gzip.decompress(sealed.unlock(self.features))

    def demo_features_csv(self):
        return gzip.decompress(bytes(self.demo_features))

    def answers_csv(self):
        return gzip.decompress(sealed.unlock(self.answers)).decode()

    def demo_csv(self):
        return gzip.decompress(bytes(self.demo)).decode()


def _ship_id():
    """A random 10-digit id, so ship pages can't be found by counting."""
    return 10**9 + secrets.randbelow(9 * 10**9)


class Ship(models.Model):
    """One press of Ship. It starts as a draft while the pre-flight checks run (docs/19-ship-checks.md), then is
    queued, or held for a person when the AI is certain the code is malicious (the owner still sees "queued").
    Its id is random and only ever appears in a URL: people read `number`, each person's own count from 1 for each
    week. Newest and oldest go by `created`, never by id."""

    DRAFT, HELD = "draft", "held"
    QUEUED, RUNNING, SCORED, FAILED = "queued", "running", "scored", "failed"
    STATUSES = [(DRAFT, "Draft"), (HELD, "Held"), (QUEUED, "Queued"), (RUNNING, "Running"), (SCORED, "Scored"), (FAILED, "Failed")]
    IN_FLIGHT = (HELD, QUEUED, RUNNING)  # one at a time per person

    id = models.BigIntegerField(primary_key=True, default=_ship_id, editable=False)
    competition = models.CharField(max_length=50, db_index=True)
    rsvp = models.ForeignKey(RSVP, on_delete=models.CASCADE, related_name="ships")
    created = models.DateTimeField(default=timezone.now, db_index=True)
    number = models.PositiveIntegerField(null=True, blank=True)  # the owner's nth shipped ship of the week (#1 first); a draft has none
    repo_url = models.URLField(max_length=200)
    description = models.TextField(max_length=2000)
    screenshot = models.BinaryField()
    screenshot_type = models.CharField(max_length=20)
    hackatime_project = models.CharField(max_length=300)  # one or more Hackatime project names, ", " between them
    lapse = models.TextField(max_length=2000, blank=True)
    changes = models.TextField(max_length=2000, blank=True)  # what they did since their last ship this week; "" on the week's first

    status =models.CharField(max_length=10, choices=STATUSES, default=QUEUED, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)  # how many times a runner picked it up
    worker = models.CharField(max_length=60, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    seconds = models.FloatField(null=True, blank=True)  # how long predict.py ran
    commit = models.CharField(max_length=40, blank=True)  # the commit we ran

    error_code = models.CharField(max_length=30, blank=True)
    error = models.TextField(blank=True)  # shown to the person who shipped
    install_log = models.TextField(blank=True)  # the end of the clone and pip output: no hidden data, shown to them
    log = models.TextField(blank=True)  # the end of predict.py's output: staff only, it could print hidden rows

    predictions = models.BinaryField(blank=True, default=b"")  # gzip of predictions.csv as the runner returned it
    public_score = models.FloatField(null=True, blank=True)
    private_score = models.FloatField(null=True, blank=True, help_text="The final score. Shown only after the week closes.")
    demo = models.JSONField(default=dict, blank=True)  # project_id -> predicted hours, for the playable page
    demo_log = models.TextField(blank=True)  # the end of the demo run's output: it never had hidden rows, so the owner sees it

    # Pre-flight (docs/19-ship-checks.md). The project is the GitHub repo: its id survives renames.
    repo_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    # Read through the haggle GitHub App because it was private, and not seen public since: make_repos_public must make
    # it public after the close, and the staff CSV leaves it out until then (docs/22-private-repos.md).
    private = models.BooleanField(default=False)
    root_commit = models.CharField(max_length=40, blank=True, db_index=True)  # the first commit: links copies of one history
    predict_sha = models.CharField(max_length=64, blank=True, db_index=True)  # sha256 of predict.py at `commit`
    predict_py = models.TextField(blank=True)  # predict.py at `commit`, first 30,000 characters: for the AI after a failed run, and staff
    findings = models.JSONField(default=list, blank=True)  # [{"code", "by", ...}], codes from issues.py
    ai_status = models.CharField(max_length=10, blank=True)  # ok, failed or off; "" before any AI call
    checked_at = models.DateTimeField(null=True, blank=True)
    hackatime_seconds = models.PositiveIntegerField(null=True, blank=True)  # on its Hackatime project since the project's last ship
    commits_since = models.PositiveIntegerField(null=True, blank=True)  # since the project's last ship (or in the week, for its first)
    lines_changed = models.PositiveIntegerField(null=True, blank=True)  # since the project's last ship
    notified_at = models.DateTimeField(null=True, blank=True)  # when the owner got the Slack DM about the result
    # A Vercel snapshot of this ship's installed code, made for live predictions from a VM that never held data.
    # Only a project's latest scored ship keeps one (trials.py).
    snapshot_id = models.CharField(max_length=64, blank=True, editable=False)

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["competition", "status", "created"])]

    def __str__(self):
        return f"Ship {self.pk} by {self.rsvp} ({self.status})"

    def save(self, *args, **kwargs):
        while self._state.adding and Ship.objects.filter(pk=self.pk).exists():
            self.pk = _ship_id()  # taken (each ship has a 1 in 9 billion chance): draw again
        super().save(*args, **kwargs)

    @property
    def finished(self):
        return self.status in (self.SCORED, self.FAILED)

    @property
    def shown_status(self):
        """What the owner and the public see: a held ship looks queued."""
        return self.QUEUED if self.status == self.HELD else self.status

    @property
    def hackatime_projects(self):
        return names(self.hackatime_project)

    @property
    def tracked_hours(self):
        """Hackatime's hours for this ship, to a tenth, or None when Hackatime didn't say."""
        return None if self.hackatime_seconds is None else (Decimal(self.hackatime_seconds) / 3600).quantize(Decimal("0.1"))

    @property
    def short_commit(self):
        return self.commit[:7]

    @property
    def project_key(self):
        """Which project this ship belongs to: its GitHub repo id, or the lowercased link when GitHub didn't say."""
        return str(self.repo_id) if self.repo_id else f"url:{self.repo_url.lower()}"


class WeekReview(models.Model):
    """Staff's one decision on one person's week (D25: one review per person per week), made after the week from
    their ships. Hours are approved per project, because each project is its own YSWS submission. No row: not
    reviewed yet."""

    APPROVED, CHANGES, REJECTED = "approved", "changes", "rejected"
    STATUSES = [(APPROVED, "Approved"), (CHANGES, "Changes requested"), (REJECTED, "Rejected")]

    competition = models.CharField(max_length=50, db_index=True)
    rsvp = models.ForeignKey(RSVP, on_delete=models.CASCADE, related_name="week_reviews")
    status = models.CharField(max_length=10, choices=STATUSES)
    project_hours = models.JSONField(default=dict, blank=True, help_text='Approved hours per project: {"<project key>": "6.5"}.')
    note = models.TextField(blank=True, help_text="The person reads this.")
    reviewed_at = models.DateTimeField(default=timezone.now)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-reviewed_at"]
        constraints = [models.UniqueConstraint(fields=["rsvp", "competition"], name="one_review_per_week")]

    def __str__(self):
        return f"{self.rsvp} week {self.competition} ({self.status})"

    @property
    def total_hours(self):
        return sum((Decimal(h) for h in self.project_hours.values()), Decimal(0))

    @property
    def coins(self):
        """Approved hours minus the weekly fee, never below 0. None unless approved."""
        return max(self.total_hours - haggle.WEEKLY_FEE_HOURS, 0) if self.status == self.APPROVED else None


def _trial_key():
    return secrets.token_urlsafe(16)


class Trial(models.Model):
    """A visitor's own rows run through a ship's predict.py on a fresh machine with no network (trials.py)."""

    QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"

    ship = models.ForeignKey(Ship, on_delete=models.CASCADE, related_name="trials")
    rsvp = models.ForeignKey(RSVP, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")  # who, if signed in: for the limits
    key = models.CharField(max_length=32, unique=True, default=_trial_key)  # in the status URL, so tries can't be listed
    rows = models.TextField()  # the visitor's test.csv, checked and capped
    status = models.CharField(max_length=10, default=QUEUED)
    guesses = models.JSONField(default=list)  # [[project id, hours], ...] in the visitor's order
    error = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(default=timezone.now, db_index=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Trial {self.pk} of ship {self.ship_id} ({self.status})"

def names(text):
    """Hackatime project names from the comma-separated field, without blanks or repeats (case aside)."""
    seen = {}
    for name in (part.strip() for part in text.split(",")):
        if name and name.lower() not in seen:
            seen[name.lower()] = name
    return list(seen.values())


def hours_text(value):
    """Hours as a sentence shows them: 7.5, 10, 6.25."""
    return f"{Decimal(value).normalize():f}"
