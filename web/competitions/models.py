"""Ships, the hidden answers they are scored against, and hours claims. A competition itself still lives in catalog.py;
rows here point at it by slug. The rules for moving a ship along live in ships.py, the maths in scoring.py, the
rules for hours claims in hours.py."""

import gzip
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from config import haggle
from rsvp.models import RSVP


class AnswerKey(models.Model):
    """The hidden rows of one week. Only the runner ever sees the features (as test.csv); the answers and the
    public/final split never leave this table. Demo rows are public projects from train.csv that every ship guesses
    in a separate run, before the hidden rows reach it, for its playable page."""

    competition = models.CharField(max_length=50, unique=True)
    features = models.BinaryField()  # gzip of the hidden test.csv: rows shuffled, label columns removed
    demo_features = models.BinaryField(default=b"")  # gzip of the demo test.csv, same columns
    answers = models.BinaryField()  # gzip CSV: id, target, public (hidden rows only)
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
        return gzip.decompress(bytes(self.features))

    def demo_features_csv(self):
        return gzip.decompress(bytes(self.demo_features))

    def answers_csv(self):
        return gzip.decompress(bytes(self.answers)).decode()

    def demo_csv(self):
        return gzip.decompress(bytes(self.demo)).decode()


class Ship(models.Model):
    """One press of Ship. It starts as a draft while the pre-flight checks run (docs/19-ship-checks.md), then is
    queued, or held for a person when the AI is certain the code is malicious (the owner still sees "queued")."""

    DRAFT, HELD = "draft", "held"
    QUEUED, RUNNING, SCORED, FAILED = "queued", "running", "scored", "failed"
    STATUSES = [(DRAFT, "Draft"), (HELD, "Held"), (QUEUED, "Queued"), (RUNNING, "Running"), (SCORED, "Scored"), (FAILED, "Failed")]
    IN_FLIGHT = (HELD, QUEUED, RUNNING)  # one at a time per person

    competition = models.CharField(max_length=50, db_index=True)
    rsvp = models.ForeignKey(RSVP, on_delete=models.CASCADE, related_name="ships")
    created = models.DateTimeField(default=timezone.now, db_index=True)
    repo_url = models.URLField(max_length=200)
    description = models.TextField(max_length=2000)
    screenshot = models.BinaryField()
    screenshot_type = models.CharField(max_length=20)
    hackatime_project = models.CharField(max_length=100)
    lapse = models.TextField(max_length=2000, blank=True)

    status = models.CharField(max_length=10, choices=STATUSES, default=QUEUED, db_index=True)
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
    root_commit = models.CharField(max_length=40, blank=True, db_index=True)  # the first commit: links copies of one history
    predict_sha = models.CharField(max_length=64, blank=True, db_index=True)  # sha256 of predict.py at `commit`
    findings = models.JSONField(default=list, blank=True)  # [{"code", "by", ...}], codes from issues.py
    ai_status = models.CharField(max_length=10, blank=True)  # ok, failed or off; "" before any AI call
    checked_at = models.DateTimeField(null=True, blank=True)
    hackatime_seconds = models.PositiveIntegerField(null=True, blank=True)  # on its Hackatime project since the project's last ship
    commits_since = models.PositiveIntegerField(null=True, blank=True)  # since the project's last ship (or in the week, for its first)
    lines_changed = models.PositiveIntegerField(null=True, blank=True)  # since the project's last ship
    notified_at = models.DateTimeField(null=True, blank=True)  # when the owner got the Slack DM about the result

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["competition", "status", "created"])]

    def __str__(self):
        return f"Ship {self.pk} by {self.rsvp} ({self.status})"

    @property
    def finished(self):
        return self.status in (self.SCORED, self.FAILED)

    @property
    def shown_status(self):
        """What the owner and the public see: a held ship looks queued."""
        return self.QUEUED if self.status == self.HELD else self.status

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


class HoursClaim(models.Model):
    """The hours one person claims for one week, the automatic checks on it, and what staff decided.
    One claim per person per week; they can change and resend it until staff decide."""

    PENDING, APPROVED, CHANGES, REJECTED = "pending", "approved", "changes", "rejected"
    STATUSES = [(PENDING, "In review"), (APPROVED, "Approved"), (CHANGES, "Changes requested"), (REJECTED, "Rejected")]
    EDITABLE = (PENDING, CHANGES)
    LEVELS = ("ok", "unknown", "warn", "fail")  # a check's levels, best to worst. Unknown: we couldn't check

    competition = models.CharField(max_length=50, db_index=True)
    rsvp = models.ForeignKey(RSVP, on_delete=models.CASCADE, related_name="hours_claims")
    hackatime_projects = models.JSONField(default=list)
    lapse_links = models.JSONField(default=list, blank=True)
    hours = models.DecimalField(max_digits=5, decimal_places=2, help_text="The hours they claim.")
    tracked_hours = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True,
                                        help_text="Hackatime's total for their projects in the week. Empty: Hackatime couldn't be checked.")
    checks = models.JSONField(default=list, blank=True, help_text="The automatic checks: name, level and detail each.")
    sent_at = models.DateTimeField(default=timezone.now, help_text="When it was last sent for review.")

    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING, db_index=True)
    approved_hours = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    reviewer_note = models.TextField(blank=True, help_text="The person reads this.")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-sent_at"]
        constraints = [models.UniqueConstraint(fields=["rsvp", "competition"], name="one_hours_claim_per_week")]

    def __str__(self):
        return f"{self.rsvp} hours for {self.competition} ({self.status})"

    @property
    def editable(self):
        return self.status in self.EDITABLE

    @property
    def worst(self):
        """The worst level among the checks, "" when none ran."""
        return max((c["level"] for c in self.checks), key=self.LEVELS.index, default="")

    @property
    def flags(self):
        return [c for c in self.checks if c["level"] != "ok"]

    @property
    def coins(self):
        """Approved hours minus the weekly fee, never below 0. None until approved."""
        if self.status != self.APPROVED or self.approved_hours is None:
            return None
        return max(self.approved_hours - haggle.WEEKLY_FEE_HOURS, 0)


def hours_text(value):
    """Hours as a sentence shows them: 7.5, 10, 6.25."""
    return f"{Decimal(value).normalize():f}"
