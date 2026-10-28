"""Format checks for a predictions CSV. Scoring itself lives elsewhere and is not built yet."""

import csv
import io
from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    label: str
    passed: bool
    detail: str = ""


def check_submission(upload, competition):
    try:
        text = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return [Check("File is UTF-8 text", False, "This doesn't look like a CSV file.")]
    rows = [row for row in csv.reader(io.StringIO(text)) if row]
    if not rows:
        return [Check("File has a header row", False, "The file is empty.")]
    header, body = rows[0], rows[1:]
    return [
        _check_header(header, competition),
        _check_row_count(body, competition),
        _check_ids(body, competition),
        _check_predictions(body, competition),
    ]


def passed(checks):
    return all(c.passed for c in checks)


def _check_header(header, competition):
    expected = list(competition.submission_columns)
    got = [h.strip() for h in header]
    detail = "" if got == expected else f"Expected {', '.join(expected)} but found {', '.join(got) or 'nothing'}."
    return Check(f"Columns are {', '.join(expected)}", got == expected, detail)


def _check_row_count(body, competition):
    expected = competition.test_rows
    detail = "" if len(body) == expected else f"Found {len(body):,} rows."
    return Check(f"Exactly {expected:,} rows", len(body) == expected, detail)


def _check_ids(body, competition):
    expected = {str(i) for i in range(1, competition.test_rows + 1)}
    ids = [row[0].strip() for row in body]
    duplicates = len(ids) - len(set(ids))
    if duplicates:
        return Check("Every test id appears once", False, f"{duplicates:,} ids are repeated.")
    missing = len(expected - set(ids))
    detail = f"{missing:,} test ids are missing or unknown." if missing else ""
    return Check("Every test id appears once", not missing, detail)


def _check_predictions(body, competition):
    bad = [row for row in body if len(row) < 2 or not _valid_prediction(row[1].strip(), competition)]
    detail = f"{len(bad):,} rows have an invalid {competition.target_column}, first one is id {bad[0][0]}." if bad else ""
    return Check(_prediction_rule(competition), not bad, detail)


def _prediction_rule(competition):
    if competition.prediction == "label":
        return f"{competition.target_column} is one of {', '.join(competition.labels)}"
    if competition.prediction == "probability":
        return f"{competition.target_column} is a probability between 0 and 1"
    if competition.prediction == "box":
        return f"{competition.target_column} is four numbers: x, y, width, height"
    return f"{competition.target_column} is a number"


def _valid_prediction(value, competition):
    if competition.prediction == "label":
        return value in competition.labels
    try:
        numbers = [float(v) for v in value.split()]
    except ValueError:
        return False
    if competition.prediction == "box":
        return len(numbers) == 4 and all(n >= 0 for n in numbers)
    if len(numbers) != 1:
        return False
    return 0 <= numbers[0] <= 1 if competition.prediction == "probability" else numbers[0] >= 0
