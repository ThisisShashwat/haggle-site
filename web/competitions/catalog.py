"""Mock competitions, shaped like the future models. The backend replaces this module."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from django.utils import timezone
from django.utils.timesince import timesince, timeuntil

CONTENT_DIR = Path(__file__).parent / "content"
DAILY_LIMIT = 5

# Pilot state. Before launch the site only collects RSVPs; rounds unlock when the goal is hit.
LAUNCHED = False
RSVP_COUNT = 212
RSVP_GOAL = 500


@dataclass(frozen=True)
class Metric:
    name: str
    higher_is_better: bool
    baseline: float
    ceiling: float


@dataclass(frozen=True)
class DataFile:
    name: str
    size: int
    about: str


@dataclass(frozen=True)
class Competition:
    slug: str
    round_label: str
    title: str
    subtitle: str
    kind: str
    tags: tuple[str, ...]
    metric: Metric
    id_column: str
    target_column: str
    test_rows: int
    opens_at: datetime
    closes_at: datetime
    files: tuple[DataFile, ...] = ()
    participants: int = 0
    submissions: int = 0

    @property
    def status(self):
        if not LAUNCHED:
            return "upcoming"
        now = timezone.now()
        if now < self.opens_at:
            return "upcoming"
        return "active" if now < self.closes_at else "finished"

    @property
    def deadline_label(self):
        if not LAUNCHED:
            return "Starts at launch"
        if self.status == "upcoming":
            return f"Opens in {timeuntil(self.opens_at, depth=1)}"
        if self.status == "active":
            return f"{timeuntil(self.closes_at, depth=1)} to go"
        return f"Ended {timesince(self.closes_at, depth=1)} ago"

    @property
    def cover(self):
        return f"covers/{self.slug}.svg"

    @property
    def overview(self):
        return _read(self.slug, "overview.md")

    @property
    def data_description(self):
        return _read(self.slug, "data.md")


def _read(slug, name):
    path = CONTENT_DIR / slug / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _week(offset):
    """Opening and closing time of the round `offset` weeks from this one (Monday to Sunday, UTC)."""
    today = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    opens = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
    return {"opens_at": opens, "closes_at": opens + timedelta(days=7, minutes=-1)}


STARTER = DataFile("starter.ipynb", 19_456, "Starter notebook")


def all_competitions():
    return (
        Competition(
            slug="hour-detective", round_label="Week 1", title="Hour Detective",
            subtitle="Some coding projects logged more hours than they worked. Find them.",
            kind="Tabular classification", tags=("Tabular", "Imbalanced", "Synthetic data"),
            metric=Metric("PR-AUC", True, 0.18, 0.86),
            id_column="project_id", target_column="is_padded", test_rows=10_000,
            files=(
                DataFile("train.csv", 3_048_217, "40,000 labelled rows"),
                DataFile("test.csv", 711_530, "10,000 rows, no labels"),
                DataFile("sample_submission.csv", 98_901, "Example submission"),
                STARTER,
            ),
            participants=137, submissions=642, **_week(0),
        ),
        Competition(
            slug="shape-shift", round_label="Week 2", title="Shape Shift",
            subtitle="Five shapes, clean training images, and a test set that plays dirty.",
            kind="Image classification", tags=("Computer vision", "Distribution shift"),
            metric=Metric("Macro F1", True, 0.52, 0.97),
            id_column="id", target_column="shape", test_rows=5_000, **_week(1),
        ),
    )


def get(slug):
    return next((c for c in all_competitions() if c.slug == slug), None)


def live():
    return next((c for c in all_competitions() if c.status == "active"), None)


def current():
    """The round the Leaderboard link points at: the live one, else the first."""
    return live() or all_competitions()[0]
