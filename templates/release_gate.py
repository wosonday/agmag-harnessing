"""Run every gate before a push, and say PASSED only when all of them passed. This script never pushes.

    python -B scripts/release_gate.py --check "uv run ruff check ." --check "uv run pytest -q"

Run it in the main folder, on the commit that will be pushed; give each check of the project with its own --check.
A check runs without a shell: a pipe such as `| tail -3` would return the exit code of `tail`. Options for
check_guardrails.py, for a change the user approved, come last, after `--`.

A commit counts as reviewed when it is in the history of a commit that a passed review names. So a commit made on the
main branch by hand counts too, once a branch that started after it was reviewed.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from check_brief import validate_brief_text
from check_notes import check_handoff, check_log
from check_review import (
    NOTES,
    get_commit,
    has_same_code,
    infer_round,
    print_as_utf8,
    read_review,
    run_git,
    validate_review_text,
)

HERE = Path(__file__).resolve().parent
AGENTS = Path(".agents")
MEMORY = (":(icase).agents/memory/published", ":(icase).ua")  # check_guardrails.py keeps workers out of these
REVIEW_NAME_RE = re.compile(r"(.+)-(\d+)\.md", re.I)


@dataclass
class Report:
    """Prints the outcome of each step at once, and keeps the names for the last line."""

    failed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def add(self, name: str, problems: list[str]) -> None:
        if problems:
            self.failed.append(name)
        print(f"FAIL {name}: {len(problems)} found" if problems else f"PASS {name}")
        for problem in problems:
            print(f"  - {problem}")

    def skip(self, name: str, reason: str) -> None:
        self.skipped.append(name)
        print(f"NOT CHECKED {name}: {reason}")

    def finish(self, head: str) -> int:
        if self.failed:
            print(f"Release gate: FAILED at {head[:7]}: {', '.join(self.failed)}. Do not push.")
            return 1
        rest = f", but not checked: {', '.join(self.skipped)}" if self.skipped else ""
        print(f"Release gate: PASSED at {head[:7]}{rest}.")
        return 0


def read_git(*args: str) -> str:
    result = run_git(*args)
    result.check_returncode()
    return result.stdout


def split_command(command: str) -> list[str]:
    """Cut a command at the spaces outside quotes. A backslash stays, because Windows paths hold it."""
    words = shlex.shlex(command, posix=True)
    words.whitespace_split, words.escape, words.commenters = True, "", ""
    return list(words)


def run_program(command: list[str]) -> list[str]:
    """Run a program that prints straight to the terminal; return what is wrong."""
    program = shutil.which(command[0]) if command else None
    if not program:
        return [f"there is no program {command[:1]}"]
    print(f"$ {shlex.join(command)}", flush=True)
    code = subprocess.run([program, *command[1:]], check=False).returncode
    return [f"exit code {code}; see its output above"] if code else []


def check_remote(base: str) -> list[str]:
    remote, _, branch = base.partition("/")
    answer = run_git("ls-remote", "--exit-code", remote, f"refs/heads/{branch}")
    if answer.returncode:
        return [f"{remote} does not answer, or has no branch {branch}. {answer.stderr.strip()}"]
    there = answer.stdout.split()[0]
    if there != get_commit(base):
        return [f"{base} is at {there[:7]} now: run git fetch, and look at the new commits first"]
    if run_git("merge-base", "--is-ancestor", there, "HEAD").returncode:
        return [f"{base} has commits that are missing here"]
    return []


def check_hook(base: str, head: str) -> list[str]:
    """Run the pre-push hook the way `git push` would, without a push."""
    remote, _, branch = base.partition("/")
    url = read_git("remote", "get-url", "--push", remote).strip()
    with TemporaryDirectory() as folder:
        updates = Path(folder) / "updates"
        updates.write_text(f"refs/heads/{branch} {head} refs/heads/{branch} {get_commit(base)}\n", encoding="utf-8")
        return run_program(["git", "hook", "run", f"--to-stdin={updates}", "pre-push", "--", remote, url])


def list_code_commits(*revisions: str) -> dict[str, str]:
    """Map each commit that changes more than NOTES to its subject. Of a merge, only changes by hand count."""
    options = ("--remerge-diff", "--name-only", "--ignore-submodules=none", "-z", "--format=%x01%H %s")
    log = read_git("log", *options, *revisions)
    commits = {}
    for entry in log.split("\1")[1:]:
        title, *names = entry.split("\0")
        if any(name and name.partition("/")[0] not in NOTES for name in map(str.strip, names)):
            sha, _, subject = title.partition(" ")
            commits[sha] = subject
    return commits


def list_newest_reviews() -> dict[str, Path]:
    """Map each task to its last round, because an older round that passed says nothing about later code."""
    rounds: dict[str, dict[int, Path]] = {}
    for path in (AGENTS / "reviews").glob("*.md"):
        if match := REVIEW_NAME_RE.fullmatch(path.name):
            rounds.setdefault(match[1], {})[int(match[2])] = path
    return {task: paths[max(paths)] for task, paths in rounds.items()}


def check_reviews(base: str, approved: list[str]) -> tuple[list[str], list[str]]:
    """Return what is wrong, and the tasks whose reviews belong to this push."""
    pushed = read_git("rev-list", f"{base}..HEAD").split()
    waiting = list_code_commits(f"{base}..HEAD")
    reviews = {
        task: (path, path.read_text(encoding="utf-8-sig")) for task, path in sorted(list_newest_reviews().items())
    }
    named = {task: read_review(text).shas for task, (_, text) in reviews.items()}
    # Reviewed, but not in this history: the user committed the same files again personally, or squashed a branch.
    others = ("--no-walk", "--ignore-missing", *(sha for shas in named.values() for sha in shas), "--not", "HEAD")
    loose = read_git("rev-list", *others).split()

    problems, tasks, seen = [], [], []
    for task, (path, text) in reviews.items():
        shas = tuple(named[task])
        copies = [sha for sha in loose if sha.startswith(shas)]
        commits = [sha for sha in pushed if sha.startswith(shas)]
        commits += [sha for sha in waiting if any(has_same_code(copy, sha) for copy in copies)]
        if not commits:
            continue
        tasks.append(task)
        seen += commits
        errors = validate_review_text(text, round_num=infer_round(path, None), require_pass=True)
        problems += [f"{path.name}: {error}" for error in errors]

    late = list_code_commits(f"{base}..HEAD", "--not", *seen)
    for name in approved:
        matches = [sha for sha in late if sha.startswith(name.lower())]
        if len(name) >= 7 and len(matches) == 1:
            del late[matches[0]]
        else:
            problems.append(f"--allow-unreviewed {name!r}: not 7 or more digits of one commit that waits for review")
    problems += [f"{sha[:7]} {subject}: no passed review has seen this commit" for sha, subject in late.items()]
    return problems, tasks


def check_notes(report: Report, tasks: list[str], head: str) -> None:
    """Check the briefs and logs of the tasks, and the handoff."""
    problems = []
    for task in tasks:
        for folder, check in (("tasks", validate_brief_text), ("log", check_log)):
            path = AGENTS / folder / f"{task}.md"
            if path.is_file():
                problems += [f"{path.as_posix()}: {error}" for error in check(path.read_text(encoding="utf-8-sig"))]
            else:
                report.skip(path.as_posix(), "there is no such file")
    handoff = AGENTS / "memory/HANDOFF.md"
    if handoff.is_file():
        problems += [f"HANDOFF.md: {error}" for error in check_handoff(handoff.read_text(encoding="utf-8-sig"), head)]
    else:
        problems.append(f"there is no {handoff.as_posix()}")
    report.add("notes", problems)


def run_steps(args: argparse.Namespace, report: Report, head: str) -> None:
    remote = args.base.partition("/")[0]
    has_remote = remote in read_git("remote").split() and args.base != remote
    if has_remote:
        report.add("remote", check_remote(args.base))
    else:
        report.skip("remote", f"{args.base} is not a branch of a remote")

    gate = HERE / "check_guardrails.py"
    if not gate.is_file():
        gate = HERE.parent / "scripts/check_guardrails.py"  # in the harness itself, templates/ and scripts/ are apart
    options = ["--base", args.base, "--require-clean", "--check-test-try", "--check-try-boundary"]
    options += ["--allow-protected-paths", *args.gate_options]  # publishing memory is the work of who runs this
    report.add("guardrails", run_program([sys.executable, "-B", str(gate), *options]))
    names = read_git("-c", "core.quotePath=false", "diff", "--name-only", f"{args.base}...HEAD", "--", *MEMORY)
    if memory := names.splitlines():
        report.skip("published memory", f"make sure that the coordinator wrote {', '.join(memory[:5])}")

    hook = Path(read_git("rev-parse", "--git-path", "hooks/pre-push").strip())
    if has_remote and hook.is_file():
        report.add("pre-push", check_hook(args.base, head))
    else:
        report.skip("pre-push", "no hook or no remote, so nothing looked for private data")

    tasks: list[str] = []
    if (AGENTS / "reviews").is_dir():
        problems, tasks = check_reviews(args.base, args.allow_unreviewed)
        report.add("reviews", problems)
    else:
        report.skip("reviews", "there is no .agents/reviews here")
    if AGENTS.is_dir():
        check_notes(report, tasks, head)
    else:
        report.skip("notes", "there is no .agents here")

    for command in args.check:
        report.add(command, run_program(split_command(command)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="origin/main", help="What the remote holds already (default: origin/main).")
    parser.add_argument(
        "--check", action="append", required=True, metavar="COMMAND", help="One check of the project; repeat."
    )
    parser.add_argument(
        "--allow-unreviewed",
        action="append",
        default=[],
        metavar="COMMIT",
        help="A commit that the user approved without a review; repeat.",
    )
    parser.add_argument("gate_options", nargs="*", metavar="-- OPTIONS", help="For check_guardrails.py.")
    args = parser.parse_args(argv)

    os.environ["GIT_TERMINAL_PROMPT"] = "0"  # a missing password is a failure, not a question
    report = Report()
    try:  # boundary: process
        os.chdir(read_git("rev-parse", "--show-toplevel").strip())
        head = get_commit("HEAD")
        run_steps(args, report, head)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"{error} {getattr(error, 'stderr', None) or ''}".strip())
        print("Release gate: FAILED before the end. Do not push.")
        return 2
    return report.finish(head)


if __name__ == "__main__":
    print_as_utf8()
    sys.exit(main())
