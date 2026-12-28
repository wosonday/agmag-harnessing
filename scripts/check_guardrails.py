"""Deterministic multi-language diff, config, scope, and test-AST guardrail checker."""

from __future__ import annotations

import argparse
import ast
import configparser
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tokenize
import tomllib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

GIT_TIMEOUT = 120  # seconds; only stops a hung command

TS_JS_EXTS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}
PY_EXTS = {".py", ".pyi"}
RS_EXTS = {".rs"}

# An inline `/* eslint rule: "off" */` works like eslint-disable.
TS_JS_BYPASS = re.compile(r"eslint-disable|@ts-ignore|@ts-nocheck|/\*\s*eslint\s[^*]*:\s*\[?\s*[\"']?(?:off|0)\b")
# Ruff and flake8 read the word noqa in upper case too.
PY_BYPASS = re.compile(
    r"#[ \t]*(?:(?:(?:ruff|flake8):[ \t]*)?noqa|ruff:[ \t]*(?:disable|ignore|file-ignore)|type:[ \t]*ignore|"
    r"pyright:.*?(?:\b(?:ignore|basic|standard)|=[ \t]*(?:false|none|information|warning))|"
    r"mypy:[ \t]*(?:ignore-errors|disable-error-code)|pylint:[ \t]*(?:disable|skip-file))\b",
    re.IGNORECASE,
)
RUST_BYPASS = re.compile(r"#!?\[\s*(?:cfg_attr\s*\([^]]*\b)?(?:allow|expect)\s*\([^)]*")
# `let _ = name;` (also `&name`, `&mut name`, `r#name`) exists only to silence an unused-binding warning;
# discarding a call's result is fine.
RUST_UNDERSCORE_BINDING = re.compile(
    r"^[ \t]*let\s+_\s*=\s*(?:&\s*(?:mut\s+)?)?(?:r#)?[A-Za-z_][A-Za-z0-9_]*\s*;", re.MULTILINE
)
BYPASSES = (
    (TS_JS_EXTS, TS_JS_BYPASS, "Added TS/JS lint or type suppression directive."),
    (PY_EXTS, PY_BYPASS, "Added Python lint or type suppression comment."),
    (RS_EXTS, RUST_BYPASS, "Added Rust lint suppression attribute (#[allow] or #[expect], also inside cfg_attr)."),
    (
        RS_EXTS,
        RUST_UNDERSCORE_BINDING,
        "Added `let _ = <name>;` that only silences an unused binding: delete the unused "
        "variable, or rename it `_name` where it must exist (e.g. a trait parameter).",
    ),
)

# Files that hold only settings of a check. Many of them count before pyproject.toml, pytest.toml even when it is empty.
STATIC_CONFIG_NAMES = (
    r"(?:eslint|jest|vitest|playwright|knip)\.config\.[^/]+|\.eslintrc[^/]*|\.eslintignore|eslint-suppressions\.json",
    r"tsconfig(?:\.[^/]+)?\.json|\.?knip\.(?:jsonc?|[jt]s)|\.dependency-cruiser\.[^/]+",
    r"\.?ruff\.toml|\.flake8|\.?pylintrc(?:\.toml)?|\.?mypy\.ini|pyrightconfig\.json|\.basedpyright/baseline\.json",
    r"\.?pytest\.(?:ini|toml)|tox\.ini|\.coveragerc(?:\.toml)?|\.importlinter|tach\.toml",
    r"\.?(?:clippy|rustfmt)\.toml|\.cargo/config(?:\.toml)?",
    r"\.github/workflows/[^/]+\.ya?ml|\.pre-commit-config\.ya?ml",
    r"(?:scripts|templates)/check_(?:guardrails|review|brief|notes|push)\.py",
    r"(?:scripts|templates)/(?:ratchet_report|build_review|release_gate)\.py",
)
# Windows opens Ruff.toml as ruff.toml, so upper and lower case are the same in every name.
STATIC_CONFIG_RE = re.compile(rf"(?:^|/)(?:{'|'.join(STATIC_CONFIG_NAMES)})$", re.IGNORECASE)
# Every other [tool.*] table can weaken a check; an unknown tool is stopped until the user approves it.
PACKAGING_TOOLS = {"uv", "poetry", "pdm", "hatch", "flit", "setuptools", "setuptools_scm", "maturin", "cibuildwheel"}
DEPLOYMENT_TOOLS = {"vercel"}
PACKAGING_SECTIONS = ("metadata", "options", "build", "bdist", "sdist", "egg_info", "install", "develop", "aliases")

PROTECTED_PREFIXES = (".agents/memory/published/", ".ua/")
# The reviewer writes here. When the user makes the commits, these notes lie in the same folder as the work.
REVIEWER_FOLDERS = (".agents/reviews/", ".agents/memory/inbox/")
TEST_FILE_RE = re.compile(r"(?:^|/)tests?/.*\.py$|(?:^|/)(?:test_.*|.*_test)\.py$", re.IGNORECASE)
DOMAIN_FILE_RE = re.compile(r"(?:^|/)domain/.*\.py$", re.IGNORECASE)
TRY_BOUNDARY_RE = re.compile(r"#\s*boundary:\s*(io|parse|orchestration|process|ui)\b")
HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
BRIEF_PATH_RE = re.compile(r"^\.agents/tasks/[^/]+\.md$")
ABSOLUTE_PATH_RE = re.compile(r"^(?:[A-Za-z]:|/)")

VERIFY_SCRIPT_EXACT = {"lint", "typecheck", "check", "test", "verify", "ci"}
VERIFY_SCRIPT_PREFIXES = ("lint:", "test:", "check:", "verify:", "typecheck:")


@dataclass(frozen=True, order=True)
class Finding:
    path: str
    line: int
    code: str
    message: str


@dataclass
class ChangedFile:
    path: str
    lines: list[str] = field(default_factory=list)
    added: set[int] = field(default_factory=set)  # line numbers


@dataclass(frozen=True)
class Scope:
    allowed: frozenset[str]
    source: str


@dataclass(frozen=True)
class Report:
    base: str
    head: str
    changed_files: int
    uncommitted: int
    scope: str | None
    findings: list[Finding]


class GateError(RuntimeError):
    """The check cannot run, so there is no result to trust."""


def call_git(
    repo: Path, *args: str, env: dict[str, str] | None = None, data: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        input=data,
        env={**os.environ, **(env or {})},
        capture_output=True,
        check=False,
        timeout=GIT_TIMEOUT,
    )


def run_git(repo: Path, *args: str, env: dict[str, str] | None = None, data: bytes | None = None) -> bytes:
    """Run git and return its output; a failed command stops the whole check."""
    result = call_git(repo, *args, env=env, data=data)
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise GateError(stderr or f"git {args[0]} exited with {result.returncode}")
    return result.stdout


def resolve_commit(repo: Path, flag: str, name: str) -> str:
    result = call_git(repo, "rev-parse", "--verify", f"{name}^{{commit}}")
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise GateError(f"{flag} {name!r} is not a commit of this repository: {stderr}")
    return result.stdout.decode().strip()


def get_start(repo: Path, args: argparse.Namespace, base: str, head: str) -> str:
    """Return the commit to compare with: the common commit of base and head, or base itself for a push range."""
    start = base
    if args.range_mode == "three-dot":
        result = call_git(repo, "merge-base", base, head)
        if result.returncode != 0:
            raise GateError(
                f"--base {args.base!r} and the checked commit have no common commit "
                "(a shallow clone needs its full history)."
            )
        start = result.stdout.decode().strip()
    if start == head:
        raise GateError(
            f"Nothing to compare: {head[:7]} is already part of --base {args.base!r}. After a merge, "
            "pass the commit that main had before the merge; for uncommitted work, add --worktree."
        )
    return start


def commit_worktree(repo: Path) -> str:
    """Store the files of the folder, without the notes of the reviewer, as a commit that no branch points to."""
    head_tree = run_git(repo, "rev-parse", "HEAD^{tree}").strip()
    notes = [f":(top){folder}" for folder in REVIEWER_FOLDERS]
    with TemporaryDirectory(prefix="guardrails-") as folder:
        index = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        run_git(repo, "read-tree", "HEAD", env=index)
        # What was added with --force is a part of the next commit, although Git ignores it. Only these entries come
        # from the real index: a copy of it could hold flags that hide a change.
        ignored = ("--cached", "--ignored", "--exclude-standard", ":/")
        forced = run_git(repo, "ls-files", "-z", "--stage", "--full-name", *ignored)
        run_git(repo, "update-index", "-z", "--index-info", env=index, data=forced)
        run_git(repo, "add", "--all", ":/", env=index)
        # `git add` with :(exclude) stops when Git ignores .agents/, as it does with two repositories in one folder.
        run_git(repo, "reset", "--quiet", "HEAD", "--", *notes, env=index)
        tree = run_git(repo, "write-tree", env=index).strip()
    if tree == head_tree:
        return resolve_commit(repo, "--head", "HEAD")
    identity = ("-c", "user.name=guardrails", "-c", "user.email=guardrails@localhost")
    date = run_git(repo, "log", "-1", "--no-show-signature", "--format=%aI").decode().strip()
    dates = {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}  # the same files then get the same number
    commit = run_git(repo, *identity, "commit-tree", tree.decode(), "-p", "HEAD", "-m", "uncommitted work", env=dates)
    return commit.decode().strip()


def list_uncommitted(repo: Path, folders: Iterable[str] = ("",)) -> list[str]:
    """Return the uncommitted paths in these folders, whatever the user's own `git status` settings are."""
    command = ("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none", "--")
    paths = (f":(top){folder}" for folder in folders)
    raw = run_git(repo, "--no-optional-locks", "-c", "core.quotepath=false", *command, *paths)
    return [line[3:] for line in raw.decode("utf-8", errors="replace").splitlines()]


def list_changes(repo: Path, start: str, head: str) -> dict[str, str]:
    """Return {path: status letter of Git}, with L for a symbolic link or a submodule: their files lie elsewhere.

    A rename counts as one deleted and one added path, so both are checked.
    """
    options = ("-r", "-z", "--raw", "--no-renames", "--ignore-submodules=none")
    raw = run_git(repo, "diff-tree", *options, start, head)
    fields = raw.decode("utf-8", errors="surrogateescape").split("\0")[:-1]
    changes: dict[str, str] = {}
    for entry, path in zip(fields[::2], fields[1::2], strict=True):
        _, new_mode, _, _, status = entry.split()
        changes[path] = "L" if new_mode in ("120000", "160000") else status
    return changes


def read_file(repo: Path, commit: str, path: str) -> str:
    return run_git(repo, "show", f"{commit}:{path}").decode("utf-8-sig", errors="replace")


def read_patch_path(header: str) -> str:
    """Return the file name in a '+++ ' line; git puts a tab after a name with spaces and quotes unusual names."""
    name = header.removeprefix("+++ ").removesuffix("\t")
    if name.startswith('"'):
        name = ast.literal_eval("b" + name).decode("utf-8", errors="surrogateescape")
    return name.removeprefix("b/")


def read_changed_files(repo: Path, start: str, head: str) -> list[ChangedFile]:
    """Return the changed files in a checked language, each as a whole and with its added lines marked.

    A whole file, because a rule can be switched off by one more name in a list that is there already. The counts in
    '@@ -a,b +c,d @@' tell content from headers, so a file may hold any text. `diff-tree` ignores the user's diff
    settings, and `--text` reads files that .gitattributes or a NUL byte mark as binary. Each language is read alone:
    a file renamed to another language is new, because its old lines may switch off a check only there.
    """
    options = ("-r", "-p", "--unified=100000000", "--text", "--find-renames", "--no-ext-diff", "--no-textconv")
    command = ("-c", "core.quotepath=true", "diff-tree", *options, start, head, "--")
    languages = (TS_JS_EXTS, PY_EXTS, RS_EXTS)
    raw = b"".join(run_git(repo, *command, *(f":(top,icase)*{ext}" for ext in language)) for language in languages)
    files: list[ChangedFile] = []
    path = ""
    old = new = 0  # lines of each side that are still to come
    for line in raw.decode("utf-8", errors="replace").split("\n"):
        if old or new:
            if line.startswith("\\"):
                continue  # "\ No newline at end of file" counts for no side
            old -= not line.startswith("+")
            if not line.startswith("-"):
                new -= 1
                files[-1].lines.append(line[1:])
                if line.startswith("+"):
                    files[-1].added.add(len(files[-1].lines))
        elif line.startswith("+++ "):
            path = read_patch_path(line)
        elif hunk := HUNK_RE.match(line):
            old, new = (int(number or 1) for number in hunk.groups())
            files.append(ChangedFile(path))
    return files


def check_bypasses(repo: Path, start: str, head: str) -> list[Finding]:
    """Find the comments and attributes that switch a check off and hold an added line."""
    findings: list[Finding] = []
    for file in read_changed_files(repo, start, head):
        text = "\n".join(file.lines)
        for extensions, pattern, message in BYPASSES:
            if Path(file.path).suffix.lower() in extensions:
                for match in pattern.finditer(text):
                    first = text.count("\n", 0, match.start()) + 1
                    added = file.added.intersection(range(first, first + match[0].count("\n") + 1))
                    if added:
                        findings.append(Finding(file.path, min(added), "GUARD001", message))
    return findings


def is_verify_script_key(name: str) -> bool:
    return name in VERIFY_SCRIPT_EXACT or name.startswith(VERIFY_SCRIPT_PREFIXES)


def get_table(data: object, key: str) -> dict[str, object]:
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def read_package_json(text: str) -> dict[str, object]:
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("the root is not a JSON object")
    scripts = {
        f"scripts.{key}": value for key, value in get_table(data, "scripts").items() if is_verify_script_key(key)
    }
    return scripts | {key: data[key] for key in ("eslintConfig", "eslintIgnore", "jest", "knip") if key in data}


def read_pyproject_toml(text: str) -> dict[str, object]:
    tools = get_table(tomllib.loads(text), "tool")
    return {f"tool.{name}": value for name, value in tools.items() if name not in PACKAGING_TOOLS | DEPLOYMENT_TOOLS}


def read_cargo_toml(text: str) -> dict[str, object]:
    data = tomllib.loads(text)
    return {"lints": data.get("lints"), "workspace.lints": get_table(data, "workspace").get("lints")}


def read_setup_cfg(text: str) -> dict[str, object]:
    parser = configparser.RawConfigParser()
    parser.read_string(text)
    return {name: dict(parser[name]) for name in parser.sections() if not name.startswith(PACKAGING_SECTIONS)}


# Files that mix ordinary settings with settings of a check: only the sections these functions return are protected.
SECTION_READERS: dict[str, Callable[[str], dict[str, object]]] = {
    "package.json": read_package_json,
    "pyproject.toml": read_pyproject_toml,
    "cargo.toml": read_cargo_toml,
    "setup.cfg": read_setup_cfg,
}


def is_harmless_when_new(section: str, value: object) -> bool:
    """Tell whether a new file loosens nothing here: a package has scripts of its own, a crate may take shared lints."""
    return section.startswith("scripts.") or (section == "lints" and value == {"workspace": True})


def list_section_changes(repo: Path, start: str, head: str, path: str, status: str) -> Iterator[tuple[str, str]]:
    """Yield (changed part, what happened) for a file of SECTION_READERS."""
    name = Path(path).name
    read_sections = SECTION_READERS[name.lower()]
    if status == "D":
        yield path, f"Removed or moved {name}"
        return
    try:  # boundary: parse
        new = read_sections(read_file(repo, head, path))
        old = {} if status == "A" else read_sections(read_file(repo, start, path))
    except (ValueError, configparser.Error) as exc:
        yield path, f"Cannot read {name} ({str(exc).splitlines()[0]})"
        return
    for section in sorted(old.keys() | new.keys()):
        if status == "A" and is_harmless_when_new(section, new[section]):
            continue
        if old.get(section) != new.get(section):
            yield f"{path}:{section}", f"Changed {section} in {name}"


def check_configs(repo: Path, start: str, head: str, changes: dict[str, str], approved: set[str]) -> list[Finding]:
    """Stop each change to a lint, type, test or CI setting that the user has not approved by name.

    A link or a submodule can bring such settings, or code, that nothing here reads.
    """
    findings: list[Finding] = []
    for path, status in changes.items():
        if status == "L":
            parts = [(path, "A symbolic link or a submodule: nothing here reads the files behind it")]
        elif STATIC_CONFIG_RE.search(path):
            parts = [(path, "Changed a lint, type, test or CI setting")]
        elif Path(path).name.lower() in SECTION_READERS:
            parts = list(list_section_changes(repo, start, head, path, status))
        else:
            continue
        for part, event in parts:
            if path not in approved and part not in approved:
                hint = f"Only after the user approves this change: --allow-config-change {shlex.quote(part)}"
                findings.append(Finding(path, 1, "GUARD002", f"{event}. {hint}"))
    return findings


def check_protected_paths(changes: dict[str, str]) -> list[Finding]:
    message = (
        "Only the coordinator changes .agents/memory/published/ and .ua/ "
        "(for the coordinator's own branch: --allow-protected-paths)."
    )
    return [Finding(path, 1, "GUARD003", message) for path in changes if path.lower().startswith(PROTECTED_PREFIXES)]


def normalize_rel(raw: str) -> str:
    value = raw.strip().replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    return value


def read_committed_brief(repo: Path, base: str, path: str) -> tuple[str, str]:
    """Return the brief and where it was found. A copy in the working folder never counts: the worker can edit it."""
    result = call_git(repo, "show", f"{base}:{path}")
    if result.returncode == 0:
        return result.stdout.decode("utf-8-sig", errors="replace"), f"{path} at {base[:7]}"
    common = run_git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip()
    internal = Path(common) / "internal"
    if internal.is_dir():
        result = call_git(repo, f"--git-dir={internal}", "show", f"HEAD:{path}")
        if result.returncode == 0:
            return result.stdout.decode("utf-8-sig", errors="replace"), f"{path} at HEAD of the internal repository"
    places = f"--base {base[:7]} or in .git/internal" if internal.is_dir() else f"--base {base[:7]}"
    raise GateError(
        f"{path} is not committed at {places}. Commit the brief there before the branch is created; "
        "a copy in the working folder does not count."
    )


def load_scope(repo: Path, base: str, args: argparse.Namespace) -> Scope | None:
    """Read the allowed paths from the committed task brief, or from a list typed on the command line."""
    if args.brief is None and args.files_allowed is None:
        return None
    items = {normalize_rel(item) for item in (args.brief or args.files_allowed).split(",")} - {""}
    if any(ABSOLUTE_PATH_RE.match(item) for item in items):
        raise GateError("Use paths inside the repository, for a brief: --brief .agents/tasks/<ID>.md")
    if args.brief is None and not (len(items) == 1 and BRIEF_PATH_RE.match(min(items))):
        return Scope(frozenset(items), "--files-allowed")
    brief = normalize_rel(args.brief or args.files_allowed)
    text, source = read_committed_brief(repo, base, brief)
    files: set[str] = set()
    for line in text.splitlines():
        key, _, value = line.strip().partition(":")
        if key == "files_allowed":
            files |= {normalize_rel(item) for item in value.split(",")} - {""}
    if not files:
        raise GateError(f"{source} names no file in files_allowed.")
    files = {name for name in files if name.lower() != "none"}  # `none`: the task writes only its log
    return Scope(frozenset({*files, f".agents/log/{Path(brief).name}"}), source)


def check_scope(changes: dict[str, str], scope: Scope, reviews: set[str]) -> list[Finding]:
    """Stop each path that the brief does not name, except the notes of the reviewer that were named here."""
    if others := sorted(path for path in reviews if not path.startswith(REVIEWER_FOLDERS)):
        raise GateError(f"--allow-review is only for {' and '.join(REVIEWER_FOLDERS)}, not for {', '.join(others)}")
    findings: list[Finding] = []
    for path in changes.keys() - scope.allowed - reviews:
        message = f"Changed path is outside files_allowed ({scope.source})."
        if path.startswith(REVIEWER_FOLDERS):
            message += f" Only if the reviewer wrote it: --allow-review {shlex.quote(path)}"
        findings.append(Finding(path, 1, "GUARD004", message))
    return findings


def check_commit_prefix(repo: Path, base: str, head: str, prefix: str) -> list[Finding]:
    """Check the subject of each commit of the branch; git writes the subject of a merge commit itself."""
    raw = run_git(repo, "log", "--no-merges", "--no-show-signature", "--format=%H %s", f"{base}..{head}")
    findings: list[Finding] = []
    for line in raw.decode("utf-8", errors="replace").split("\n")[:-1]:
        sha, _, subject = line.partition(" ")
        if not subject.startswith(prefix):
            message = f"Commit {sha[:12]} subject does not start with required prefix '{prefix}'."
            findings.append(Finding(".git", 1, "GUARD005", message))
    return findings


def list_suppress_names(tree: ast.Module) -> set[str]:
    """Return how this file writes contextlib.suppress, whatever name it was imported under."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {f"{item.asname or item.name}.suppress" for item in node.names if item.name == "contextlib"}
        elif isinstance(node, ast.ImportFrom) and node.module == "contextlib":
            names |= {item.asname or "suppress" for item in node.names if item.name in ("suppress", "*")}
    return names


def list_error_traps(tree: ast.Module) -> Iterator[tuple[int, str]]:
    """Yield (line, kind) of whatever stops an exception. A `try` with only `finally` lets it through."""
    suppress_names = list_suppress_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Try, ast.TryStar)) and node.handlers:
            yield node.lineno, "try/except"
        elif suppress_names and isinstance(node, ast.Call) and ast.unparse(node.func) in suppress_names:
            yield node.lineno, "contextlib.suppress"


def read_comments(text: str) -> dict[int, str]:
    """Return {line number: comment}, so that a mark in a string does not count. A lone carriage return ends a line."""
    tokens = tokenize.generate_tokens(io.StringIO(text, newline=None).readline)
    return {token.start[0]: token.string for token in tokens if token.type == tokenize.COMMENT}


def get_trap_problem(path: str, comment: str, kind: str) -> str | None:
    """Return why this statement is not allowed at this place, or None when it is."""
    if TEST_FILE_RE.search(path):
        if "# allow-test-try:" in comment:
            return None
        return f"{kind} hides errors in a test; use pytest.raises/assertRaises, or add '# allow-test-try: <reason>'."
    if DOMAIN_FILE_RE.search(path):
        return (
            f"{kind} is forbidden in pure domain/** modules; "
            "handle errors at an io/parse/orchestration/process/ui boundary."
        )
    if TRY_BOUNDARY_RE.search(comment):
        return None
    return f"{kind} requires '# boundary: io|parse|orchestration|process|ui' on the same line."


def check_error_traps(repo: Path, head: str, changes: dict[str, str], args: argparse.Namespace) -> list[Finding]:
    """Find try/except and contextlib.suppress in changed tests (GUARD006) and other Python files (GUARD007)."""
    findings: list[Finding] = []
    for path, status in changes.items():
        is_test = bool(TEST_FILE_RE.search(path))
        is_wanted = args.check_test_try if is_test else args.check_try_boundary
        if status in ("D", "L") or not is_wanted or Path(path).suffix.lower() not in PY_EXTS:
            continue
        code = "GUARD006" if is_test else "GUARD007"
        text = read_file(repo, head, path)
        try:  # boundary: parse
            tree = ast.parse(text, filename=path)
        except SyntaxError as exc:
            message = (
                f"Python {sys.version_info.major}.{sys.version_info.minor} cannot read this file: {exc.msg}. "
                "If its syntax is newer, run the gate with the Python of the project."
            )
            findings.append(Finding(path, exc.lineno or 1, code, message))
            continue
        comments = read_comments(text)
        for number, kind in list_error_traps(tree):
            problem = get_trap_problem(path, comments.get(number, ""), kind)
            if problem is not None:
                findings.append(Finding(path, number, code, problem))
    return findings


def run_checks(args: argparse.Namespace) -> Report:
    repo = args.repo.resolve()
    base = resolve_commit(repo, "--base", args.base)
    last_commit = resolve_commit(repo, "--head", args.head or "HEAD")
    head = commit_worktree(repo) if args.worktree else last_commit
    uncommitted: list[str] = []
    if args.worktree:
        uncommitted = list_uncommitted(repo, REVIEWER_FOLDERS)
    elif args.require_clean or args.head in (None, "HEAD"):
        uncommitted = list_uncommitted(repo)
    if args.require_clean and uncommitted:
        names = ", ".join(uncommitted[:5]) + (", ..." if len(uncommitted) > 5 else "")
        raise GateError(f"--require-clean: {format_count(len(uncommitted), 'uncommitted change')}: {names}")
    start = get_start(repo, args, base, head)
    changes = list_changes(repo, start, head)
    scope = load_scope(repo, base, args)

    findings = check_bypasses(repo, start, head)
    findings += check_configs(repo, start, head, changes, {normalize_rel(part) for part in args.allow_config_change})
    if not args.allow_protected_paths:
        findings += check_protected_paths(changes)
    if scope is not None:
        findings += check_scope(changes, scope, {normalize_rel(path) for path in args.allow_review})
    if args.commit_prefix is not None:
        findings += check_commit_prefix(repo, base, last_commit, args.commit_prefix)
    findings += check_error_traps(repo, head, changes, args)
    return Report(start, head, len(changes), len(uncommitted), scope and scope.source, sorted(set(findings)))


def read_value(text: str) -> str:
    """Read a value of the command line. An unset shell variable must not switch a check off."""
    if not text.strip():
        raise argparse.ArgumentTypeError("the value is empty; is a shell variable not set?")
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="Exit code 0: no violation. 1: violations. 2: the check could not run."
    )
    parser.add_argument("--base", type=read_value, required=True, help="Commit or branch to compare with.")
    parser.add_argument("--head", type=read_value, help="Commit or branch to check (default: HEAD).")
    parser.add_argument("--worktree", action="store_true", help="Check the files of the folder, committed or not.")
    parser.add_argument("--require-clean", action="store_true", help="Stop when the folder has uncommitted changes.")
    parser.add_argument(
        "--range-mode",
        choices=("three-dot", "two-dot"),
        default="three-dot",
        help="Use base...head (PR merge-base) or base..head (push range).",
    )
    parser.add_argument("--repo", type=Path, default=Path("."), help="Repository path.")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--brief",
        type=read_value,
        help="Task brief, .agents/tasks/<ID>.md, read as committed at --base or in .git/internal.",
    )
    scope.add_argument(
        "--files-allowed", type=read_value, help="Comma-separated allowed paths, for work without a brief."
    )
    parser.add_argument("--commit-prefix", type=read_value, help="Required commit subject prefix.")
    parser.add_argument(
        "--allow-config-change",
        action="append",
        default=[],
        metavar="PART",
        help="One change that the user approved, as GUARD002 names it: a path, or path:section. Repeat for more.",
    )
    parser.add_argument(
        "--allow-review",
        action="append",
        default=[],
        metavar="FILE",
        help="A review or proposal on the branch that the reviewer wrote, as GUARD004 names it. Repeat for more.",
    )
    parser.add_argument("--allow-protected-paths", action="store_true")
    parser.add_argument("--check-test-try", action="store_true")
    parser.add_argument("--check-try-boundary", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def format_count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def print_report(report: Report, *, is_worktree: bool) -> None:
    for item in report.findings:
        print(f"CI GATE ERROR: {item.path}:{item.line}: {item.code} {item.message}", file=sys.stderr)
    compared = f"{format_count(report.changed_files, 'changed file')}, {report.base[:7]}..{report.head[:7]}"
    scope = f"; scope: {report.scope}" if report.scope else ""
    print(f"Guardrail check: {format_count(len(report.findings), 'violation')} ({compared}{scope}).")
    if report.uncommitted:
        left_out = format_count(report.uncommitted, "uncommitted change")
        if is_worktree:
            print(f"Not checked: {left_out} in {' and '.join(REVIEWER_FOLDERS)}, where the reviewer writes.")
        else:
            print(f"Not checked: {left_out}. Add --worktree to check the files of the folder as they are.")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.worktree and (args.head or args.require_clean):
        parser.error("--worktree already says what to check; leave out --head and --require-clean")
    try:  # boundary: process
        report = run_checks(args)
    except (GateError, OSError, ValueError, subprocess.SubprocessError) as exc:
        if args.format == "json":
            print(json.dumps({"error": str(exc), "findings": []}, ensure_ascii=True, indent=2))
        else:
            print(f"CI GATE ERROR: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(asdict(report), ensure_ascii=True, indent=2))
    else:
        print_report(report, is_worktree=args.worktree)
    return 1 if report.findings else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
