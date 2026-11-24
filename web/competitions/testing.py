"""Fakes for tests that press Ship: GitHub, Hackatime and Lapse answer from here, never the network.
Not a test module itself (the name doesn't start with test)."""

import io
from datetime import datetime, timezone
from unittest import mock

from django.core.cache import cache
from PIL import Image

from . import github, hackatime, lapse

COMMIT, ROOT = "a" * 40, "b" * 40
PREDICT = b"""import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

train = pd.read_csv("train.csv")
test = pd.read_csv("test.csv")
features = [c for c in test.columns if c != "project_id"]
model = HistGradientBoostingRegressor().fit(train[features].select_dtypes("number"), train["hours_spent"])
pd.DataFrame({"project_id": test["project_id"], "hours_spent": model.predict(test[features].select_dtypes("number"))}).to_csv("predictions.csv", index=False)
"""
README = (b"# Hour Detective\n\nA gradient boosted model that guesses how many hours a project took from its git history and code size. "
          b"Install with pip install -r requirements.txt, then run python predict.py next to train.csv and test.csv. It writes predictions.csv.\n")


def image(kind="PNG", size=(4, 3), color="white", **options):
    """A real little image file, for uploads that are read with Pillow."""
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, kind, **options)
    return out.getvalue()


def snapshot(**changes):
    """A healthy public repo: a README, a requirements.txt and a predict.py that follows the contract."""
    files = {"predict.py": PREDICT, "README.md": README, "requirements.txt": b""}
    values = dict(
        status="ok", repo_id=101, full_name="ada/hour-detective", created_at=datetime.now(timezone.utc),
        size_kb=40, commit=COMMIT, root_commit=ROOT, total_commits=12,
        tree=[("predict.py", len(PREDICT)), ("README.md", len(README)), ("requirements.txt", 0)], files=files)
    return github.Snapshot(**(values | changes))


PROJECTS = ("hour-detective", "haggle", "school-site", "site")  # the Hackatime projects a fake person has this week


def offline(test, snap=None, seconds=3 * 3600, hackatime_status="ok", trust="green", commits=(4, 120), timelapse=None,
            projects=PROJECTS):
    """Patch every outside call for one test, and forget cached answers. Returns the mocks by name, so a test can
    change them. Lapse is down unless `timelapse` is given (every link gets that answer)."""
    cache.clear()
    fakes = {
        "snapshot": mock.patch.object(github, "snapshot", return_value=snap or snapshot()),
        "compare": mock.patch.object(github, "compare", return_value=commits),
        "commits_since": mock.patch.object(github, "commits_since", return_value=commits[0]),
        "stats": mock.patch.object(hackatime, "stats", return_value=hackatime.Stats(hackatime_status, seconds, trust)),
        "projects": mock.patch.object(hackatime, "projects", return_value=[(name, 3600.0) for name in projects]),
        "timelapse": mock.patch.object(lapse, "timelapse", return_value=timelapse or lapse.Timelapse("unavailable")),
    }
    started = {name: patch.start() for name, patch in fakes.items()}
    for patch in fakes.values():
        test.addCleanup(patch.stop)
    return started
