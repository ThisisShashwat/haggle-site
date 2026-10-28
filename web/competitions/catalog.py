"""Mock competitions, shaped like the future models. The backend replaces this module."""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from django.utils import timezone
from django.utils.timesince import timesince, timeuntil

CONTENT_DIR = Path(__file__).parent / "content"


@dataclass(frozen=True)
class Metric:
    name: str
    short: str
    higher_is_better: bool
    decimals: int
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
    cover: str
    tags: tuple[str, ...]
    metric: Metric
    id_column: str
    target_column: str
    prediction: str
    labels: tuple[str, ...]
    test_rows: int
    files: tuple[DataFile, ...]
    participants: int
    submissions: int
    opens_at: datetime
    closes_at: datetime
    daily_limit: int = 5
    public_share: float = 0.3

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
    def submission_columns(self):
        return (self.id_column, self.target_column)

    @property
    def overview(self):
        return _read(self.slug, "overview.md")

    @property
    def data_description(self):
        return _read(self.slug, "data.md")


def _read(slug, name):
    path = CONTENT_DIR / slug / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _week_start(offset):
    today = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=today.weekday()) + timedelta(weeks=offset)


def _window(offset):
    opens = _week_start(offset)
    return {"opens_at": opens, "closes_at": opens + timedelta(days=7, minutes=-1)}


def _starter(size):
    return DataFile("starter.ipynb", size, "Baseline notebook. Runs on Colab in about ten minutes.")


def _competitions():
    return (
        Competition(
            slug="digits-in-the-dark",
            round_label="Warm-up",
            title="Digits in the Dark",
            subtitle="Classify handwritten digits photographed in terrible light.",
            kind="Image classification",
            cover="digits",
            tags=("Computer vision", "Classification", "Beginner"),
            metric=Metric("Accuracy", "Accuracy", True, 4, 0.71, 0.993),
            id_column="id",
            target_column="label",
            prediction="label",
            labels=tuple("0123456789"),
            test_rows=10_000,
            files=(
                DataFile("train.zip", 14_870_112, "54,000 labelled 28 by 28 PNGs plus train.csv."),
                DataFile("test.zip", 2_811_904, "10,000 unlabelled PNGs."),
                DataFile("sample_submission.csv", 78_893, "A valid submission that predicts 0 for everything."),
                _starter(21_504),
            ),
            participants=214,
            submissions=1_873,
            **_window(-1),
        ),
        Competition(
            slug="hour-detective",
            round_label="Week 1",
            title="Hour Detective",
            subtitle="Some coding projects logged more hours than they worked. Find them.",
            kind="Tabular classification",
            cover="pulse",
            tags=("Tabular", "Imbalanced", "Synthetic data"),
            metric=Metric("PR-AUC on the padded class", "PR-AUC", True, 4, 0.18, 0.86),
            id_column="project_id",
            target_column="is_padded",
            prediction="probability",
            labels=(),
            test_rows=10_000,
            files=(
                DataFile("train.csv", 3_048_217, "40,000 projects with the is_padded label."),
                DataFile("test.csv", 711_530, "10,000 projects without labels."),
                DataFile("sample_submission.csv", 98_901, "A valid submission that predicts 0.5 for everything."),
                _starter(18_944),
            ),
            participants=137,
            submissions=642,
            **_window(0),
        ),
        Competition(
            slug="shape-shift",
            round_label="Week 2",
            title="Shape Shift",
            subtitle="Five shapes, clean training images, and a test set that plays dirty.",
            kind="Image classification",
            cover="shapes",
            tags=("Computer vision", "Distribution shift"),
            metric=Metric("Macro F1", "Macro F1", True, 4, 0.52, 0.97),
            id_column="id",
            target_column="shape",
            prediction="label",
            labels=("circle", "square", "triangle", "star", "hexagon"),
            test_rows=5_000,
            files=(),
            participants=0,
            submissions=0,
            **_window(1),
        ),
        Competition(
            slug="count-me-in",
            round_label="Week 3",
            title="Count Me In",
            subtitle="How many objects are in the picture? Off by one costs you.",
            kind="Counting",
            cover="dots",
            tags=("Computer vision", "Regression"),
            metric=Metric("Mean absolute error", "MAE", False, 3, 6.4, 0.41),
            id_column="id",
            target_column="count",
            prediction="number",
            labels=(),
            test_rows=4_000,
            files=(),
            participants=0,
            submissions=0,
            **_window(2),
        ),
        Competition(
            slug="boxed-in",
            round_label="Week 4",
            title="Boxed In",
            subtitle="Find the object and draw a box around it. Tight boxes win.",
            kind="Object localization",
            cover="boxes",
            tags=("Computer vision", "Localization"),
            metric=Metric("Mean IoU", "Mean IoU", True, 4, 0.31, 0.88),
            id_column="id",
            target_column="box",
            prediction="box",
            labels=(),
            test_rows=4_000,
            files=(),
            participants=0,
            submissions=0,
            **_window(3),
        ),
    )


def all_competitions():
    return _competitions()


def get(slug):
    return next((c for c in _competitions() if c.slug == slug), None)


def live():
    return next((c for c in _competitions() if c.status == "active"), None)


def search(query="", status=""):
    query = query.lower()
    return [
        c for c in _competitions()
        if (not status or c.status == status)
        and (not query or query in f"{c.title} {c.subtitle} {c.kind} {' '.join(c.tags)}".lower())
    ]


def preview(competition, rows=8):
    """First rows of train.csv, for the data explorer. Only the tabular round has one."""
    if competition.slug != "hour-detective":
        return None
    rng = random.Random(competition.slug)
    columns = ("project_id", "hours_logged", "active_days", "span_days", "sessions",
               "longest_session_h", "night_share", "commits", "lines_changed", "is_padded")
    table = []
    for i in range(1, rows + 1):
        padded = rng.random() < 0.15
        hours = round(rng.uniform(6, 60), 1)
        days = rng.randint(2, 18)
        commits = rng.randint(1, 9) if padded else rng.randint(12, 140)
        table.append((
            10_000 + i, hours, days, days + rng.randint(0, 20), rng.randint(days, days * 3),
            round(rng.uniform(4, 11) if padded else rng.uniform(1, 4.5), 1),
            round(rng.uniform(0.2, 0.6) if padded else rng.uniform(0, 0.15), 2),
            commits, commits * rng.randint(8, 60), int(padded),
        ))
    return {"columns": columns, "rows": table}
