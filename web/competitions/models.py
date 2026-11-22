"""Ships and the hidden answers they are scored against. A competition itself still lives in catalog.py;
rows here point at it by slug. The rules for moving a ship along live in ships.py, the maths in scoring.py."""

import gzip

from django.db import models
from django.utils import timezone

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
    QUEUED, RUNNING, SCORED, FAILED = "queued", "running", "scored", "failed"
    STATUSES = [(QUEUED, "Queued"), (RUNNING, "Running"), (SCORED, "Scored"), (FAILED, "Failed")]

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

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["competition", "status", "created"])]

    def __str__(self):
        return f"Ship {self.pk} by {self.rsvp} ({self.status})"

    @property
    def finished(self):
        return self.status in (self.SCORED, self.FAILED)

    @property
    def short_commit(self):
        return self.commit[:7]
