"""The answer key, predictions and RMSLE, as plain Python on CSV text. No pandas, so the web server stays small.

Every error is an Invalid with a sentence for the person who has to fix it. None quotes a value from the hidden
rows or says which rows are public.
"""

import csv
import io
import math
import random

from django.template.defaultfilters import pluralize

MAX_PREDICTION_BYTES = 2 * 2**20


class Invalid(ValueError):
    """Something wrong with an upload or a predictions file, worded for whoever has to fix it."""


def build_key(hidden_text, demo_text, competition, public_share, rng=None, previous=None):
    """Check the two staff uploads and return what AnswerKey stores, as text: features (the hidden test.csv, rows
    shuffled, label columns gone), demo_features (the demo test.csv, same columns), answers (id, target, public)
    and demo (the demo rows as given). The two test.csv files go to separate runs of predict.py, so the demo guesses
    anyone can see on a ship's page are made before any hidden row is in reach.

    The public part is drawn with system randomness and never kept anywhere else. `previous` ({id: is_public} of
    the key being replaced) keeps every surviving row in its old part, so a corrected upload plus a rescore can't
    reveal which rows are final."""
    rng = rng or random.SystemRandom()
    id_col, target = competition.id_column, competition.target_column
    hidden_header, hidden = _table(hidden_text, "The hidden file", (id_col, target))
    demo_header, demo = _table(demo_text, "The demo file", (id_col, target))
    feature_header = [c for c in hidden_header if c not in competition.label_columns]
    missing = [c for c in feature_header if c not in demo_header]
    if missing:
        raise Invalid(f"The demo file lacks columns the hidden file has: {', '.join(missing[:5])}.")
    ids = [row[id_col] for row in hidden + demo]
    if len(set(ids)) != len(ids) or "" in ids:
        raise Invalid(f"Every {id_col} must be filled in and appear once across both files.")
    for row in hidden + demo:
        if _hours(row[target]) is None:
            raise Invalid(f"Every {target} must be a number of 0 or more.")

    public = _public_part([r[id_col] for r in hidden], public_share, rng, previous or {})
    if not 0 < len(public) < len(hidden):
        raise Invalid("The hidden rows must split into a public and a final part with at least one row each.")
    features = [[row[c] for c in feature_header] for row in hidden]
    rng.shuffle(features)
    return {
        "features": _csv([feature_header] + features),
        "demo_features": _csv([feature_header] + [[row[c] for c in feature_header] for row in demo]),
        "answers": _csv([["id", "target", "public"]] + [[r[id_col], r[target], int(r[id_col] in public)] for r in hidden]),
        "demo": _csv([demo_header] + [[row[c] for c in demo_header] for row in demo]),
        "hidden_rows": len(hidden),
        "demo_rows": len(demo),
    }


def _public_part(ids, share, rng, previous):
    """The ids behind the live board: rows of the replaced key keep their part, new rows fill up to `share` percent."""
    kept = {i for i in ids if previous.get(i)}
    new = sorted(i for i in ids if i not in previous)
    room = max(0, min(len(new), round(len(ids) * share / 100) - len(kept)))
    return kept | set(rng.sample(new, room))


def pick_demo(train_text, competition, count=20, skip=()):
    """`count` public projects from train.csv for the playable pages, as CSV text: evenly spread from the fewest
    hours to the most, only projects with some code, none of the ids in `skip`."""
    header, rows = _table(train_text, "train.csv", (competition.id_column, competition.target_column))
    rows = sorted((r for r in rows if r[competition.id_column] not in skip and _hours(r[competition.target_column]) is not None
                   and (_hours(r.get("lines_of_code", "1")) or 0) > 0), key=lambda r: float(r[competition.target_column]))
    if len(rows) < count:
        raise Invalid(f"train.csv has fewer than {count} usable projects for the demo.")
    picked = [rows[round(i * (len(rows) - 1) / (count - 1))] for i in range(count)]
    return _csv([header] + [[row[c] for c in header] for row in picked])


def read_answers(text):
    """{id: (target, is_public)} from the stored answers."""
    return {row["id"]: (float(row["target"]), row["public"] == "1") for row in csv.DictReader(io.StringIO(text))}


def read_demo(text):
    return list(csv.DictReader(io.StringIO(text)))


def read_predictions(data, expected_ids, id_column, target_column, exact=True):
    """{id: hours} from a ship's predictions.csv (bytes), checked against the ids in test.csv. With exact=False the
    errors give no counts: a predictions file written with the hidden rows in reach must not carry numbers back."""
    if len(data) > MAX_PREDICTION_BYTES:
        raise Invalid(f"predictions.csv is bigger than {MAX_PREDICTION_BYTES // 2**20} MB. It should hold only {id_column} and {target_column}.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Invalid("predictions.csv is not UTF-8 text.") from None
    header, rows = _table(text, "predictions.csv", (id_column, target_column))
    if sorted(header) != sorted([id_column, target_column]):  # never echo the header: predict.py wrote it, and it could carry hidden rows
        raise Invalid(f"predictions.csv must have exactly two columns, {id_column} and {target_column}."
                      + (f" It has {len(header)}." if exact else ""))
    if len(rows) != len(expected_ids):
        raise Invalid((f"predictions.csv has {len(rows)} row{pluralize(len(rows))} but needs {len(expected_ids)}" if exact else
                       "predictions.csv has the wrong number of rows") + ", one for every project in test.csv.")
    guesses = {row[id_column]: _hours(row[target_column]) for row in rows}
    if set(guesses) != set(expected_ids):
        raise Invalid(f"The {id_column} values in predictions.csv don't match test.csv. Copy them from test.csv, one row each.")
    if any(g is None for g in guesses.values()):
        raise Invalid(f"Every {target_column} must be a number of 0 or more. Some are empty, text, negative, NaN or infinite.")
    return guesses


def rmsle(pairs):
    """Root mean squared log error of (guess, truth) pairs: how many times off a guess is, on average."""
    return math.sqrt(sum((math.log1p(g) - math.log1p(t)) ** 2 for g, t in pairs) / len(pairs))


def score(guesses, answers):
    """(public score, final score) of a ship's guesses."""
    parts = {True: [], False: []}
    for project, (truth, public) in answers.items():
        parts[public].append((guesses[project], truth))
    return rmsle(parts[True]), rmsle(parts[False])


def _table(text, what, required):
    """(header, rows as dicts) of a CSV that must contain the `required` columns, every row the header's length."""
    try:
        rows = [row for row in csv.reader(io.StringIO(text)) if row]
    except csv.Error:
        raise Invalid(f"{what} could not be read as a CSV.") from None
    if not rows:
        raise Invalid(f"{what} is empty. It needs a header row and one row per project.")
    header = [name.strip() for name in rows[0]]
    for column in required:
        if column not in header:
            raise Invalid(f"{what} has no {column} column.")
    if len(set(header)) != len(header):
        raise Invalid(f"{what} has the same column name twice.")
    if any(len(row) != len(header) for row in rows[1:]):
        raise Invalid(f"Some rows in {what} have a different number of values than the header row.")
    return header, [{name: value.strip() for name, value in zip(header, row)} for row in rows[1:]]


def _hours(value):
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _csv(rows):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue()
