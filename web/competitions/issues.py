"""Every problem a ship can have, written once (docs/19-ship-checks.md, "Every case"). Plain rules (rules.py), the
AI (ai.py) and the run's result (ships.py) only ever name a code from here; the words people read live here.

A finding is a dict: {"code": <a key of CATALOG>, "by": "rule" | "ai", plus the values its text needs}. AI findings
carry only "file" and "line" (and "kind" for suspicious code), never words of the model's own.

Levels: block (can't ship, nothing is queued), fix (very likely fails or is rejected), tip (might be a problem),
staff and info (only staff ever see these). `flag` marks a person-visible issue that staff also count as a flag;
`alert` posts it to the staff Slack channel.
"""

from dataclasses import dataclass

from django.template.defaultfilters import pluralize

from config import haggle

BLOCK, FIX, TIP, STAFF, INFO = "block", "fix", "tip", "staff", "info"
LEVELS = (BLOCK, FIX, TIP, STAFF, INFO)  # worst first
PERSON_LEVELS = (BLOCK, FIX, TIP)


@dataclass(frozen=True)
class Issue:
    level: str
    text: str
    flag: bool = False  # a person-visible issue that staff also count as a flag
    alert: bool = False  # post to the staff Slack channel when found


PY = haggle.RUNNER_PYTHON

CATALOG = {
    # The repo, read at the pinned commit
    "repo_missing": Issue(BLOCK, "No public repo at that link. Is it private, or is the link misspelled?"),
    # the same, once private repos can ship through the haggle GitHub App (docs/22-private-repos.md)
    "repo_hidden": Issue(BLOCK, "We can't see a repo at that link. Check the link. If it's private, install the haggle app on it first: the link is under the repo box."),
    "repo_app_all": Issue(BLOCK, "The haggle app can see all your repos. In GitHub's settings, give it only the repo you're shipping."),
    "repo_empty": Issue(BLOCK, "Your repo has no commits yet. Push your code first."),
    "github_down": Issue(TIP, "We couldn't reach GitHub to check your repo, so these checks are incomplete. We'll still run it."),
    "no_predict": Issue(BLOCK, "There's no predict.py at the top of your repo."),
    "predict_elsewhere": Issue(BLOCK, "predict.py must sit at the top of your repo, named exactly predict.py. We found {path}."),
    "predict_syntax": Issue(BLOCK, "predict.py has a syntax error on line {line}: {message}."),
    "same_commit": Issue(BLOCK, "Nothing changed since ship #{number} (commit {commit}). Commit and push your changes first."),
    "repo_too_big": Issue(BLOCK, "Your repo is {mb} MB. We can run up to 1 GB, installed packages included."),
    "repo_large": Issue(TIP, "Your repo is {mb} MB. Big repos are slow to copy, and the limit is 1 GB with packages."),
    "lfs_files": Issue(FIX, "Your repo uses Git LFS, and LFS files aren't downloaded when we run it. Commit the model normally (under 100 MB) or train it in predict.py."),
    "predictions_committed": Issue(TIP, "predictions.csv is in your repo. We delete it before running, so you don't need it there."),
    "data_committed": Issue(TIP, "{name} is in your repo. We put our own train.csv and test.csv next to predict.py, so yours gets replaced."),
    "readme_missing": Issue(TIP, "There's no README. Hack Club needs one that says what your project is and how to run it.", flag=True),
    "readme_thin": Issue(TIP, "Your README doesn't say how to run your project. Add the steps."),
    "readme_template": Issue(FIX, "Your README is still the starter template. Say what your model does and how to run it."),
    "one_commit": Issue(TIP, "Your repo has only one commit. Hack Club wants to see your history, not one upload.", flag=True),

    # predict.py and requirements.txt
    "no_test_csv": Issue(FIX, "predict.py never mentions test.csv. It must read test.csv from its own folder."),
    "no_predictions_csv": Issue(FIX, "predict.py never mentions predictions.csv. It must write predictions.csv next to itself."),
    "wrong_output": Issue(FIX, "predictions.csv must have exactly two columns, project_id and hours_spent (predict.py, line {line})."),
    "fixed_path": Issue(FIX, "Line {line} of predict.py uses {path}, which won't exist on our machine. Use the files next to predict.py."),
    "colab_only": Issue(FIX, "Line {line} of predict.py uses google.colab, which only works inside Colab."),
    "waits_for_input": Issue(FIX, "Line {line} of predict.py calls input(), but nobody is there to type."),
    "import_missing": Issue(FIX, "predict.py imports {module}, which isn't installed. Add {package} to requirements.txt."),
    "model_file_missing": Issue(FIX, "Line {line} of predict.py loads {name}, which isn't in your repo. Commit it, and check your .gitignore."),
    "label_columns": Issue(TIP, "predict.py mentions {columns}. test.csv doesn't have them, so make sure they aren't among your features."),
    "label_features": Issue(FIX, "predict.py uses a label column (log_hours, hours_bucket or hours_spent) as a feature (line {line}). test.csv doesn't have them, so it will crash."),
    "log_not_reversed": Issue(FIX, "Your model learns log hours, but predict.py doesn't turn its guesses back into hours with np.expm1 or np.exp (line {line}). Your score will be far off."),
    "unseen_categories": Issue(TIP, "Text columns are encoded in a way that crashes on a value training never saw (line {line}). The hidden projects have some."),
    "missing_values": Issue(TIP, "Your model can't take empty cells, and test.csv has them (line {line}). Fill them first."),
    "trains_in_predict": Issue(TIP, f"predict.py trains its model on every run (line {{line}}). It runs twice, up to {haggle.RUN_MINUTES} minutes each: save the trained model instead."),
    "needs_internet": Issue(TIP, "Line {line} of predict.py reaches the internet, and there's none while it runs."),
    "needs_gpu": Issue(TIP, "Line {line} of predict.py asks for a GPU. We only have CPUs."),
    "requirements_invalid": Issue(FIX, "Line {line} of requirements.txt isn't something pip understands."),
    "requirements_options": Issue(TIP, "Line {line} of requirements.txt is a pip option. It may not work here."),
    "requirements_heavy": Issue(TIP, f"{{package}} is a big download, and installs stop after {haggle.INSTALL_MINUTES} minutes."),
    "requirements_repin": Issue(TIP, "You pin {package} {wanted}; we have {have} installed. That's fine, but a saved model only loads in the version that saved it."),

    # The person and their hours
    "hackatime_private": Issue(FIX, "Your Hackatime stats are private, so we can't count your hours. Turn on public stats in Hackatime's settings."),
    "hackatime_no_project": Issue(FIX, "Hackatime has no time on a project called {project}. Check the name."),
    "hackatime_unknown": Issue(TIP, "Hackatime didn't answer, so we'll check your hours later."),
    "hackatime_no_slack": Issue(TIP, "Your Hack Club account has no Slack id, so we can't read your Hackatime hours."),
    "first_ship_short": Issue(BLOCK, f"Hackatime has {{minutes}} min on {{projects}} this week. Your first ship of the week needs at least {haggle.FIRST_SHIP_MINUTES} min. Ships after it don't."),
    "few_commits": Issue(TIP, "{hours} hours since your last ship and {commits}. The rules ask for a commit at least every 60 minutes of coding.", flag=True),
    "not_eligible": Issue(TIP, "Hack Club says you aren't verified or eligible yet. Sign in again once that's done.", flag=True),

    # The description and the screenshot
    "description_short": Issue(TIP, "Say what your model does and what you tried, in at least 15 words."),
    "description_unfinished": Issue(TIP, "Your description says it's unfinished. Describe what your model does now; you can ship again later."),
    "changes_short": Issue(TIP, "Say what you built or tried and what took the time."),
    "description_unrelated": Issue(TIP, "Your description doesn't seem to be about this project.", flag=True),
    "screenshot_unrelated": Issue(TIP, "Your screenshot doesn't seem to show this project. Show your notebook, a chart or your results.", flag=True),
    "screenshot_private": Issue(FIX, "Your screenshot may show a password, a token, an email or other private details, and ship pages are public. Crop or replace it."),
    "unrelated_repo": Issue(FIX, "This repo doesn't look like a model for this week's task.", flag=True),

    # Only staff see these
    "data_file": Issue(STAFF, "Carries a data file, {name} ({kb} KB). Check it isn't a table of real Hack Club projects."),
    "repo_before_week": Issue(STAFF, "Repo created {date}, before the week opened."),
    "fork": Issue(STAFF, "Fork of {parent}."),
    "fork_of_participant": Issue(STAFF, "Fork of {parent}, a repo another person shipped this week.", alert=True),
    "from_template": Issue(INFO, "Made from the template {template}."),
    "no_new_time": Issue(STAFF, "No new Hackatime time on this project since its last ship."),
    "hackatime_flagged": Issue(STAFF, "Hackatime has flagged this account (trust level red).", alert=True),
    "hackatime_yellow": Issue(STAFF, "Hackatime trust level yellow."),
    "lapse_not_theirs": Issue(STAFF, "A Lapse link isn't a timelapse of this person's.", alert=True),
    "lapse_minutes": Issue(INFO, "Lapse: {minutes} minutes in {count} of this person's timelapses."),
    "same_repo_other": Issue(STAFF, "Another person shipped this same repo.", alert=True),
    "same_root_other": Issue(STAFF, "Shares its first commit with another person's repo.", alert=True),
    "same_predict_other": Issue(STAFF, "Same predict.py, byte for byte, as another person's ship.", alert=True),
    "same_code_own": Issue(INFO, "Looks like the same code as this person's other project, {repo}."),
    "text_for_ai": Issue(STAFF, "Text that talks to an AI or a reviewer ({file}, line {line}).", alert=True),
    "suspicious_code": Issue(STAFF, "Suspicious code ({file}, line {line}): {kind}.", alert=True),
    "lookup_cheat": Issue(STAFF, "Looks up real Hack Club projects ({file}, line {line}). Against the rules.", alert=True),
    "not_a_model": Issue(STAFF, "The output doesn't seem to come from a model (one number for everything, or random)."),

    # After the run
    "pip_no_package": Issue(FIX, "{package} isn't on PyPI under that name."),
    "pip_no_version": Issue(FIX, f"There's no {{requirement}} for Python {PY}. Loosen the pin."),
    "pip_build_failed": Issue(FIX, f"{{package}} needs a compiler to install. Pick a version with a ready-made wheel for Python {PY}, or drop it."),
    "pip_conflict": Issue(FIX, "Two lines in requirements.txt can't both be met."),
    "crash_missing_file": Issue(FIX, "predict.py tried to open a file that isn't there. Commit it, or fix the path."),
    "crash_missing_column": Issue(FIX, "predict.py used a column that isn't in test.csv. test.csv has no log_hours, hours_bucket or hours_spent."),
    "crash_missing_module": Issue(FIX, "predict.py imports a package that isn't installed. Add it to requirements.txt."),
    "crash_hidden_only": Issue(FIX, "It worked on the 20 public projects but crashed on the hidden ones. Usual causes: a value training never saw, empty cells, or a column with a new type. We can't say more: that run had the hidden rows."),
    "crash_unknown": Issue(TIP, "We couldn't tell why it crashed. Read the output of the run on the 20 public projects below."),
    "worse_than_guess": Issue(TIP, "This scores worse than guessing the same number for every project.", flag=True),
    "big_jump": Issue(STAFF, "Live score improved by {gain} with only {lines} lines changed since the last ship.", alert=True),
    "same_guesses_other": Issue(STAFF, "Exactly the same demo guesses as another person's model.", alert=True),
}

# What the AI may say. Before a run it reads the repo, the description and the screenshot; after a failed run it
# reads the demo run's output and the pip log. Anything else it names is dropped.
AI_REVIEW_CODES = (
    "wrong_output", "label_features", "log_not_reversed", "unseen_categories", "missing_values", "trains_in_predict",
    "readme_thin", "description_unrelated", "screenshot_unrelated", "screenshot_private", "unrelated_repo",
    "text_for_ai", "suspicious_code", "lookup_cheat", "not_a_model",
)
AI_EXPLAIN_CODES = (  # never codes whose sentence needs a value only a rule can fill (a path, a package name)
    "crash_missing_file", "crash_missing_column", "crash_missing_module", "label_features",
    "unseen_categories", "missing_values", "wrong_output", "trains_in_predict", "pip_conflict",
)
# Kinds of suspicious code the AI may name. Only these, said with certainty, hold a ship for a person.
SUSPICIOUS_KINDS = {
    "obfuscated": "obfuscated or encoded code that gets run",
    "secrets": "reads environment variables, keys or files outside its folder",
    "network": "tries to reach the network or other machines",
    "escape": "probes or tries to break out of the sandbox",
    "mining": "mines cryptocurrency or burns resources on purpose",
    "destructive": "deletes or damages files it didn't create",
}


def issue(finding):
    return CATALOG[finding["code"]]


def text(finding):
    """The sentence for a finding, its blanks filled from the finding ("" for any it lacks)."""
    values = {key: value for key, value in finding.items() if key not in ("code", "by")}
    if finding["code"] == "suspicious_code":
        values["kind"] = SUSPICIOUS_KINDS.get(finding.get("kind"), "unclear")
    if finding["code"] == "few_commits":
        values["commits"] = f"{finding['commits']} commit{pluralize(finding['commits'])}"
    return issue(finding).text.format_map(_Blank(values))


def for_person(findings):
    """What the person who shipped sees, worst first."""
    return sorted((f for f in findings if issue(f).level in PERSON_LEVELS), key=lambda f: LEVELS.index(issue(f).level))


def staff_flags(findings):
    """What counts as a flag on the review page: staff-only issues plus person-visible ones marked as flags."""
    return [f for f in findings if issue(f).level == STAFF or issue(f).flag]


def alerts(findings):
    return [f for f in findings if issue(f).alert]


def blocked(findings):
    return any(issue(f).level == BLOCK for f in findings)


def worst(findings, levels=PERSON_LEVELS):
    """The worst of the given levels among the findings, or ""."""
    found = {issue(f).level for f in findings} & set(levels)
    return min(found, key=LEVELS.index) if found else ""


class _Blank(dict):
    def __missing__(self, key):
        return ""
