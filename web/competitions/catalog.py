"""Mock competitions, shaped like the future models. The backend replaces this module."""

from dataclasses import dataclass
from datetime import datetime
from datetime import timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from django.utils.timesince import timesince, timeuntil

from config import haggle
from rsvp.models import signed_up_count

CONTENT_DIR = Path(__file__).parent / "content"


@dataclass(frozen=True)
class Metric:
    name: str
    higher_is_better: bool
    baseline: float
    ceiling: float


@dataclass(frozen=True)
class DataFile:
    """A public download, hosted as a release asset in haggle.DATA_REPO (see _release)."""
    name: str
    about: str
    url: str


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
    participants: int = 0  # people who joined haggle (signed-in sign-ups)
    submissions: int = 0
    beginner: bool = False  # shows a "Beginner friendly" tag
    label_columns: tuple[str, ...] = ()  # columns train.csv has and test.csv lacks: the target and its variants
    demo_columns: tuple[tuple[str, str], ...] = ()  # (column, label) the playable page shows for each demo project

    @property
    def status(self):
        if not haggle.LAUNCHED:
            return "upcoming"
        now = timezone.now()
        if now < self.opens_at:
            return "upcoming"
        return "active" if now < self.closes_at else "finished"

    @property
    def deadline_label(self):
        if not haggle.LAUNCHED:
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


def _dates(span):
    """("2026-11-20 00:00", "2026-11-29 23:59") in UTC, as the round's opening and closing times."""
    opens, closes = (datetime.fromisoformat(t).replace(tzinfo=dt_timezone.utc) for t in span)
    return {"opens_at": opens, "closes_at": closes}


def _release(slug, asset):
    """A file in the data repo's release tagged with the competition's slug."""
    return f"{haggle.DATA_REPO}/releases/download/{slug}/{asset}"


def _made_up(number):
    """Local previews show made-up players and entries; the live site shows the real count (0 until the backend counts)."""
    return number if settings.DEBUG else 0


def all_competitions():
    return (
        Competition(
            slug="hour-detective", round_label="Week 1", title="Hour Detective",
            subtitle="Some projects claim more hours than they took. Predict how long a project really took.",
            kind="Tabular regression", tags=("Tabular", "Regression"),
            metric=Metric("RMSLE", False, 0.97, 0.60),  # median guess 0.967, plain boosting 0.669 (2026-11-20)
            id_column="project_id", target_column="hours_spent", test_rows=500,
            label_columns=("hours_spent", "log_hours", "hours_bucket"),
            demo_columns=(("project_category", "Kind"), ("primary_language", "Language"), ("num_commits", "Commits"),
                          ("active_commit_days", "Days with commits"), ("lines_of_code", "Lines of code"),
                          ("num_source_files", "Source files"), ("readme_word_count", "README words"),
                          ("url_is_live", "Demo link works")),
            files=(DataFile("train.csv", "4,500 real projects and their hours", _release("hour-detective", "train.csv")),),
            participants=137 if settings.DEBUG else signed_up_count(), submissions=_made_up(642), beginner=True, **_dates(haggle.WEEK_1),
        ),
    )


def get(slug):
    return next((c for c in all_competitions() if c.slug == slug), None)


def live():
    return next((c for c in all_competitions() if c.status == "active"), None)


def current():
    """The round the Leaderboard link points at: the live one, else the first."""
    return live() or all_competitions()[0]
