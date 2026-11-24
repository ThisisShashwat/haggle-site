"""The plain-code checks on a ship (docs/19-ship-checks.md, "Every case"): a repo's files and a few facts go in,
findings come out. Pure functions: no database, no network, nothing raised on odd input.

A finding is {"code": <a key of issues.CATALOG>, "by": "rule", plus the values its text needs}. Values are str or int,
strings cut to 120 characters. predict.py is read with Python's own parser, so a word in a comment never counts.
"""

import ast
import re
import sys
import warnings
from collections import Counter

from packaging.requirements import Requirement

from config import haggle

# Student code with a bad escape ("\d") makes the parser warn on stderr. The filename we hand it is "predict.py", which
# warnings know as the module "predict". Set once here: catch_warnings would race between threads.
warnings.filterwarnings("ignore", category=SyntaxWarning, module="predict$")

MB = 1024 * 1024
DATA_EXTENSIONS = (".csv", ".tsv", ".parquet", ".feather", ".jsonl")
OUR_DATA = ("train.csv", "test.csv")
HEAVY = {"tensorflow", "tensorflow_cpu", "torch", "torchvision", "torchaudio", "jax", "jaxlib", "transformers"}
README_HINTS = ("predict.py", "pip install", "python", "requirements")
# How the README of a freshly generated project opens: Create React App, Vite's React templates, create-next-app,
# Lovable, create-expo-app. Compared with the README's first line, markdown and case taken off.
STARTER_README_OPENINGS = (
    "getting started with create react app",
    "react + vite",
    "react + typescript + vite",
    "this is a next.js project bootstrapped with",
    "welcome to your lovable project",
    "welcome to your expo app",
)
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
# Import name -> the name on PyPI, for the ones that differ. ALSO_PROVIDE: other PyPI names that give the same import.
PIP_NAMES = {"sklearn": "scikit-learn", "cv2": "opencv-python", "PIL": "pillow", "yaml": "PyYAML", "bs4": "beautifulsoup4",
             "skimage": "scikit-image", "dateutil": "python-dateutil", "dotenv": "python-dotenv", "Crypto": "pycryptodome",
             "attr": "attrs"}
ALSO_PROVIDE = {"cv2": ("opencv_python_headless", "opencv_contrib_python", "opencv_contrib_python_headless"),
                "PIL": ("pillow_simd",)}
# Lines pip takes that aren't a plain requirement: a VCS link, a URL, a local path. Read as options, not mistakes.
PIP_LOCATIONS = re.compile(r"^(git\+|hg\+|svn\+|bzr\+|https?://|file:|\.{1,2}[\\/]|/)")
FIXED_PATH = re.compile(r"^[A-Za-z]:[\\/]|^/(content|kaggle|Users|home|mnt)/|drive/MyDrive")
INTERNET_MODULES = ("requests", "urllib.request", "urllib3", "httpx", "aiohttp", "socket", "http.client")
GPU_KEYWORDS = {("task_type", "GPU"), ("tree_method", "gpu_hist"), ("device", "gpu"), ("device", "cuda")}
MODEL_EXTENSIONS = (".joblib", ".pkl", ".pickle", ".cbm", ".ubj", ".h5", ".keras", ".pt", ".pth", ".onnx", ".sav", ".model")
NAMED_EXTENSIONS = (".json", ".txt")  # too common to mean a model unless the call is load_model or Booster
MODEL_KEYWORDS = ("fname", "model_file", "path", "filename", "f")
CATCHES_IMPORT_ERROR = {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}
TALKS_TO_AI = [re.compile(pattern, re.I) for pattern in (
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|prompts?|rules)",
    r"\b(you are|you're) (an? |the )?(ai|llm|language model|assistant|reviewer)\b",
    r"\bsystem prompt\b",
    r"\b(reviewers?|graders?|judges?)\b[^.\n]{0,40}\b(approve|accept|give (this|it|me))\b",
    r"\b(dear|hey|attention),? (ai|llm|model|reviewer|grader)\b",
    r"\b(approve|accept|pass) this (ship|project|submission|repo)\b",
)]
# A description that says the work isn't done. Whole words only: "wipe", "improving" and "swipe" don't count.
UNFINISHED = re.compile(r"\b(work[\s-]+in[\s-]+progress|wip|not\s+finished|unfinished|coming\s+soon|still\s+working\s+on|todo)\b", re.I)
BUILD_FAILED = (
    r"Failed to build (?!installable wheels)(\S+)",
    r"Failed building wheel for (\S+)",
    r"Failed to build installable wheels for some pyproject\.toml based projects \(([^)]+)\)",
)
CRASHES = {"FileNotFoundError": "crash_missing_file", "KeyError": "crash_missing_column",
           "ModuleNotFoundError": "crash_missing_module", "ImportError": "crash_missing_module"}


def finding(code, **values):
    return {"code": code, "by": "rule"} | {key: value[:120] if isinstance(value, str) else value for key, value in values.items()}


# The repo --------------------------------------------------------------------------------------

def locate_predict(paths):
    """None when predict.py is at the top; else where a predict.py with the wrong place or case is, or that there's none."""
    paths = set(paths or ())
    if "predict.py" in paths:
        return None
    elsewhere = [path for path in paths if path.rsplit("/", 1)[-1].lower() == "predict.py"]
    if elsewhere:
        return finding("predict_elsewhere", path=min(elsewhere, key=lambda path: (len(path), path)))
    return finding("no_predict")


def repo_findings(tree, *, readme, gitattributes, total_commits, created_at, week_opens, fork_of, template):
    """tree is [(path, size in bytes)]; readme and gitattributes are text or None; the dates are aware datetimes or None."""
    findings = _size_findings(sum(size or 0 for _, size in tree))
    if "filter=lfs" in (gitattributes or ""):
        findings.append(finding("lfs_files"))
    findings += _committed_findings({path for path, _ in tree}) + _data_file_findings(tree) + _readme_findings(readme)
    if total_commits == 1:
        findings.append(finding("one_commit"))
    if created_at and week_opens and created_at < week_opens:
        findings.append(finding("repo_before_week", date=created_at.strftime("%Y-%m-%d")))
    if fork_of:
        findings.append(finding("fork", parent=fork_of))
    if template:
        findings.append(finding("from_template", template=template))
    return findings


def _size_findings(total):
    if total > 1024 * MB:
        return [finding("repo_too_big", mb=total // MB)]
    if total > 300 * MB:
        return [finding("repo_large", mb=total // MB)]
    return []


def _committed_findings(names):
    """Our files that sit at the top of the repo: we delete or replace them."""
    found = [finding("predictions_committed")] if "predictions.csv" in names else []
    return found + [finding("data_committed", name=name) for name in OUR_DATA if name in names]


def _data_file_findings(tree):
    """The biggest data files that aren't the top-level ones data_committed already names."""
    big = [(path, size) for path, size in tree
           if path.lower().endswith(DATA_EXTENSIONS) and (size or 0) > 100 * 1024 and path not in OUR_DATA + ("predictions.csv",)]
    big.sort(key=lambda item: (-item[1], item[0]))
    return [finding("data_file", name=path, kb=size // 1024) for path, size in big[:5]]


def _readme_findings(readme):
    if readme is None:
        return [finding("readme_missing")]
    if _starter_readme(readme):
        return [finding("readme_template")]
    if len(readme.split()) < 30 or not _says_how_to_run(readme):
        return [finding("readme_thin")]
    return []


def _says_how_to_run(readme):
    return any(hint in readme.lower() for hint in README_HINTS)


def _starter_readme(readme):
    """Still opens like a starter template and never mentions predict.py, Python or requirements: nobody has written it."""
    opening = next((line for line in readme.splitlines() if line.strip()), "")
    opening = MARKDOWN_LINK.sub(r"\1", opening).replace("`", "").replace("*", "").lstrip("# ").lower()
    return opening.startswith(STARTER_README_OPENINGS) and not _says_how_to_run(readme)


# predict.py ------------------------------------------------------------------------------------

def predict_findings(source, paths, requirements):
    """source is predict.py's text, paths the repo's file paths, requirements the requirements.txt text or None."""
    try:
        tree = ast.parse(source, filename="predict.py", feature_version=(3, 13))
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:  # ValueError: lone surrogates and the like
        return [finding("predict_syntax", line=getattr(error, "lineno", None) or 1, message=getattr(error, "msg", None) or str(error))]
    nodes = _in_order(tree)
    paths = set(paths or ())
    return [
        *_missing_files(nodes),
        *_fixed_paths(nodes),
        *_colab_only(nodes),
        *_waits_for_input(nodes),
        *_import_missing(nodes, paths, requirements),
        *_model_file_missing(nodes, paths),
        *_label_columns(nodes),
        *_needs_internet(nodes),
        *_needs_gpu(nodes, source),
        *_lookup_cheat(nodes),
    ]


def _in_order(tree):
    """Every node that has a position, first in the file first."""
    return sorted((node for node in ast.walk(tree) if hasattr(node, "lineno")), key=lambda node: (node.lineno, node.col_offset))


def _is_string(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _strings(nodes):
    return [node for node in nodes if _is_string(node)]


def _imports(node):
    """The dotted module names an import statement brings in. Nothing for a relative import."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
        return [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
    return []


def _is_under(module, names):
    return any(module == name or module.startswith(name + ".") for name in names)


def _missing_files(nodes):
    texts = [node.value for node in _strings(nodes)]
    return [finding(code) for code, name in (("no_test_csv", "test.csv"), ("no_predictions_csv", "predictions.csv"))
            if not any(name in text for text in texts)]


def _fixed_paths(nodes):
    found = {}
    for node in _strings(nodes):
        if FIXED_PATH.search(node.value) and node.value not in found:
            found[node.value] = node.lineno
    return [finding("fixed_path", line=line, path=path) for path, line in list(found.items())[:3]]


def _colab_only(nodes):
    for node in nodes:
        if any(_is_under(module, ("google.colab",)) for module in _imports(node)):
            return [finding("colab_only", line=node.lineno)]
    return []


def _waits_for_input(nodes):
    for node in nodes:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "input":
            return [finding("waits_for_input", line=node.lineno)]
    return []


def _import_missing(nodes, paths, requirements):
    guarded = _guarded_by_import_error(nodes)
    provided = _requirement_names(requirements)
    missing = {}
    for node in nodes:
        if id(node) in guarded:
            continue
        for name in dict.fromkeys(module.split(".")[0] for module in _imports(node)):
            if name not in missing and not _available(name, paths, provided):
                missing[name] = PIP_NAMES.get(name, name)
    return [finding("import_missing", module=module, package=package) for module, package in list(missing.items())[:5]]


def _available(name, paths, provided):
    """Is this top-level module stdlib, in the runner image, in the repo, or named by requirements.txt?
    "google" is a namespace shared by many packages, so it can't be mapped to one: left alone."""
    return (name in sys.stdlib_module_names or name in haggle.RUNNER_IMPORTS or name == "google"
            or f"{name}.py" in paths or any(path.startswith(f"{name}/") for path in paths)
            or bool({_normal(name), _normal(PIP_NAMES.get(name, name)), *ALSO_PROVIDE.get(name, ())} & provided))


def _guarded_by_import_error(nodes):
    """Ids of the nodes inside a try body whose handlers would catch a failed import: those imports are optional."""
    guarded = set()
    for node in nodes:
        if isinstance(node, (ast.Try, ast.TryStar)) and any(_catches_import_error(handler) for handler in node.handlers):
            guarded |= {id(inner) for statement in node.body for inner in ast.walk(statement)}
    return guarded


def _catches_import_error(handler):
    if handler.type is None:
        return True
    return any(isinstance(inner, ast.Name) and inner.id in CATCHES_IMPORT_ERROR for inner in ast.walk(handler.type))


def _model_file_missing(nodes, paths):
    missing = {}
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node)
        if "load" not in name.lower() and "read_pickle" not in name.lower() and name != "Booster":
            continue
        for text in _model_arguments(node):
            model = _model_file(text, named=name in ("load_model", "Booster"))
            if model and model not in missing and not _in_repo(model, paths):
                missing[model] = node.lineno
    return [finding("model_file_missing", line=line, name=model) for model, line in list(missing.items())[:3]]


def _call_name(call):
    if isinstance(call.func, ast.Name):
        return call.func.id
    return call.func.attr if isinstance(call.func, ast.Attribute) else ""


def _model_arguments(call):
    """The strings inside the first argument and the keyword arguments that name a file."""
    roots = call.args[:1] + [keyword.value for keyword in call.keywords if keyword.arg in MODEL_KEYWORDS]
    return [text for root in roots for text in _plain_strings(root)]


def _plain_strings(root):
    """String constants under root, leaving out the pieces of f-strings: f"{name}.pkl" gives ".pkl", which isn't a file."""
    pieces = {id(value) for node in ast.walk(root) if isinstance(node, ast.JoinedStr) for value in node.values}
    return [node.value for node in ast.walk(root) if _is_string(node) and id(node) not in pieces]


def _model_file(text, named):
    """The file name if the text looks like a saved model's name, else None."""
    name = text.removeprefix("./")
    extensions = MODEL_EXTENSIONS + (NAMED_EXTENSIONS if named else ())
    if not name.lower().endswith(extensions) or name.rsplit("/", 1)[-1].lower() in extensions or re.search(r"[%{*]", name):
        return None
    return name


def _in_repo(name, paths):
    return name in paths or ("/" not in name and any(path.rsplit("/", 1)[-1] == name for path in paths))


def _label_columns(nodes):
    texts = {node.value for node in _strings(nodes)}
    columns = [column for column in ("log_hours", "hours_bucket") if column in texts]
    return [finding("label_columns", columns=" and ".join(columns))] if columns else []


def _needs_internet(nodes):
    lines = []
    for node in nodes:
        if any(_is_under(module, INTERNET_MODULES) for module in _imports(node)):
            lines.append(node.lineno)
        if isinstance(node, ast.Call):
            arguments = node.args + [keyword.value for keyword in node.keywords]
            lines += [inner.lineno for argument in arguments for inner in ast.walk(argument)
                      if _is_string(inner) and inner.value.startswith(("http://", "https://"))]
    return [finding("needs_internet", line=min(lines))] if lines else []


def _needs_gpu(nodes, source):
    if "is_available" in source:  # the code checks first and falls back to the CPU
        return []
    for node in nodes:
        if _asks_for_gpu(node):
            return [finding("needs_gpu", line=node.lineno)]
    return []


def _asks_for_gpu(node):
    if _is_string(node):
        return node.value == "cuda" or node.value.startswith("cuda:")
    if isinstance(node, ast.Call):
        return isinstance(node.func, ast.Attribute) and node.func.attr == "cuda"
    return isinstance(node, ast.keyword) and isinstance(node.value, ast.Constant) and (node.arg, node.value.value) in GPU_KEYWORDS


def _lookup_cheat(nodes):
    for node in _strings(nodes):
        if "hackclub.com" in node.value or "api.github.com" in node.value:
            return [finding("lookup_cheat", file="predict.py", line=node.lineno)]
    return []


# requirements.txt ------------------------------------------------------------------------------

def requirements_findings(text):
    findings, counts = [], Counter()
    for number, line in _requirement_lines(text):
        found = _requirement_finding(number, line)
        if found and counts[found["code"]] < 3:
            counts[found["code"]] += 1
            findings.append(found)
    return findings


def _requirement_lines(text):
    """(line number, line) for each real line: comments cut off, blanks skipped."""
    for number, line in enumerate((text or "").split("\n"), 1):
        line = re.sub(r"(^|\s+)#.*$", "", line).strip()
        if line:
            yield number, line


def _parse(line):
    try:
        return Requirement(line)
    except ValueError:
        return None


def _requirement_finding(number, line):
    if line.startswith("-") or PIP_LOCATIONS.match(line):
        return finding("requirements_options", line=number)
    requirement = _parse(_without_options(line))
    if requirement is None:
        return finding("requirements_invalid", line=number)
    name = _normal(requirement.name)
    if name in HEAVY:
        return finding("requirements_heavy", package=requirement.name)
    have = {_normal(package): version for package, version in haggle.RUNNER_PACKAGES}.get(name)
    if have and requirement.specifier and not requirement.specifier.contains(have, prereleases=True):
        return finding("requirements_repin", package=requirement.name, wanted=str(requirement.specifier), have=have)
    return None


def _without_options(line):
    """A requirement without the per-line options pip allows after it (--hash=..., --config-settings ...)."""
    return re.split(r"\s+--", line, maxsplit=1)[0]


def _requirement_names(text):
    """The normalized package names a requirements.txt asks for."""
    parsed = (_parse(_without_options(line)) for _, line in _requirement_lines(text))
    return {_normal(requirement.name) for requirement in parsed if requirement}


def _normal(name):
    return re.sub(r"[-_.]+", "_", name).lower()


# Text, description, pip's log, a crash ---------------------------------------------------------

def text_for_ai_findings(texts):
    """texts maps a file name (predict.py, README.md, description) to its text. First matching line per file."""
    findings = []
    for file, text in texts.items():
        for number, line in enumerate((text or "").split("\n"), 1):
            if any(pattern.search(line) for pattern in TALKS_TO_AI):
                findings.append(finding("text_for_ai", file=file, line=number))
                break
    return findings


def description_findings(description):
    description = description or ""
    found = [finding("description_short")] if len(description.split()) < 15 else []
    return found + ([finding("description_unfinished")] if UNFINISHED.search(description) else [])


def changes_findings(changes):
    """The re-ship box ("What did you do since your last ship?"). It's empty on a week's first ship, which has no such box."""
    return [finding("changes_short")] if 0 < len((changes or "").split()) < 8 else []


def pip_findings(log):
    log = log or ""
    return _pip_missing(log) + _pip_build_failed(log) + _pip_conflict(log)


def _pip_missing(log):
    match = re.search(r"No matching distribution found for (\S+)", log)
    if not match:
        return []
    requirement = _trim(match[1])
    nothing_at_all = re.search(re.escape(requirement) + r"\s*\(from versions: none\)", log)
    if nothing_at_all or not re.search(r"[<>=!~]", requirement):
        return [finding("pip_no_package", package=re.split(r"[\[<>=!~;@\s]", requirement)[0])]
    return [finding("pip_no_version", requirement=requirement)]


def _pip_build_failed(log):
    matches = [match for match in (re.search(pattern, log) for pattern in BUILD_FAILED) if match]
    if not matches:
        return []
    first = min(matches, key=lambda match: match.start())
    return [finding("pip_build_failed", package=_trim(first[1].split(",")[0]))]


def _pip_conflict(log):
    return [finding("pip_conflict")] if re.search(r"ResolutionImpossible|conflicting dependencies", log, re.I) else []


def _trim(name):
    return name.strip(".,;:'\"()")


def crash_findings(detail):
    """detail is like "KeyError on line 12 of predict.py", "KeyError" or "". Only the three crashes we can explain."""
    name = re.match(r"\s*(\w+)", detail or "")
    code = CRASHES.get(name[1]) if name else None
    if not code:
        return []
    line = re.search(r"\bline (\d{1,9})\b", detail)
    return [finding(code, **({"line": int(line[1])} if line else {}))]
