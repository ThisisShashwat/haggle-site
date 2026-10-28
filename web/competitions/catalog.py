"""Mock competitions, shaped like the future models. The backend replaces this module."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from django.utils import timezone
from django.utils.timesince import timesince, timeuntil

CONTENT_DIR = Path(__file__).parent / "content"
DAILY_LIMIT = 5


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
        now = timezone.now()
        if now < self.opens_at:
            return "upcoming"
        return "active" if now < self.closes_at else "finished"

    @property
    def deadline_label(self):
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


STARTER = DataFile("starter.ipynb", 19_456, "Baseline notebook. Runs on Colab in about ten minutes.")


def all_competitions():
    return (
        Competition(
            slug="digits-in-the-dark", round_label="Warm-up", title="Digits in the Dark",
            subtitle="Classify handwritten digits photographed in terrible light.",
            kind="Image classification", tags=("Computer vision", "Classification", "Beginner"),
            metric=Metric("Accuracy", True, 0.71, 0.993),
            id_column="id", target_column="label", test_rows=10_000,
            files=(
                DataFile("train.zip", 14_870_112, "54,000 labelled 28 by 28 PNGs plus train.csv."),
                DataFile("test.zip", 2_811_904, "10,000 unlabelled PNGs."),
                DataFile("sample_submission.csv", 78_893, "A valid submission that predicts 0 for everything."),
                STARTER,
            ),
            participants=214, submissions=1_873, **_week(-1),
        ),
        Competition(
            slug="hour-detective", round_label="Week 1", title="Hour Detective",
            subtitle="Some coding projects logged more hours than they worked. Find them.",
            kind="Tabular classification", tags=("Tabular", "Imbalanced", "Synthetic data"),
            metric=Metric("PR-AUC", True, 0.18, 0.86),
            id_column="project_id", target_column="is_padded", test_rows=10_000,
            files=(
                DataFile("train.csv", 3_048_217, "40,000 projects with the is_padded label."),
                DataFile("test.csv", 711_530, "10,000 projects without labels."),
                DataFile("sample_submission.csv", 98_901, "A valid submission that predicts 0.5 for everything."),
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
        Competition(
            slug="count-me-in", round_label="Week 3", title="Count Me In",
            subtitle="How many objects are in the picture? Off by one costs you.",
            kind="Counting", tags=("Computer vision", "Regression"),
            metric=Metric("MAE", False, 6.4, 0.41),
            id_column="id", target_column="count", test_rows=4_000, **_week(2),
        ),
        Competition(
            slug="boxed-in", round_label="Week 4", title="Boxed In",
            subtitle="Find the object and draw a box around it. Tight boxes win.",
            kind="Object localization", tags=("Computer vision", "Localization"),
            metric=Metric("Mean IoU", True, 0.31, 0.88),
            id_column="id", target_column="box", test_rows=4_000, **_week(3),
        ),
    )


def get(slug):
    return next((c for c in all_competitions() if c.slug == slug), None)


def live():
    return next((c for c in all_competitions() if c.status == "active"), None)


def search(query="", status=""):
    query = query.lower()
    return [
        c for c in all_competitions()
        if (not status or c.status == status)
        and (not query or query in f"{c.title} {c.subtitle} {c.kind} {' '.join(c.tags)}".lower())
    ]
