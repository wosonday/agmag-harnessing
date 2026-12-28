"""Validate .agents/reviews/<ID>-<n>.md: verdict, SHA, one class per Blocker, private data, and round limits."""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_CLASSES = {
    "try-except-scope",
    "try-except-in-tests",
    "silent-catch-or-bare-except",
    "dead-code-and-unused",
    "redundant-abstraction",
    "function-naming-intent",
    "function-naming-consistency",
    "lint-bypass-directives",
    "spec",
    "security",
    "scope",
    "concurrency",
    "numeric-precision",
    "data-contract",
    "stale-cache",
    "resource-bound",
    "other",
}

# The start of a line, before a key such as `verdict:`; a list mark and bold are allowed.
START = r"^\s*(?:[-*]\s*)?\*{0,2}"
# Between a key and its value: `key: x`, `**key**: x`, `**key:** x`, `key: **x**`, "key: `x`".
IS = r"[*\s]*:[*\s]*`?"
VERDICT = r"(?:CHƯA ĐẠT|ĐẠT|CONFLICT|PASS|FAIL)"
VERDICT_RE = re.compile(rf"{START}verdict{IS}({VERDICT})\b(.*)", re.I)
OTHER_CHOICE_RE = re.compile(rf"^\W*?(?:[|/,]|\bor\b|\bhoặc\b)\W*{VERDICT}\b", re.I)
SHA_LINE_RE = re.compile(rf"{START}(?:sha|đối tượng)\*{{0,2}}\s*:(.*)", re.I)
SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b", re.I)
REQUIRED_SKILLS_RE = re.compile(rf"{START}required_skills\*{{0,2}}\s*:", re.I)

CLASS = rf"class{IS}([a-z0-9][a-z0-9-]*)`?(?!\w)"
CLASS_RE = re.compile(rf"(?<![\w-]){CLASS}", re.I)
CLASS_AT_START_RE = re.compile(rf"{START}`?{CLASS}", re.I)
FILE_LINE_RE = re.compile(r"[\w-]\.[a-z]\w*`?(?::|#L)\d+", re.I)
HIGH_SEVERITY_RE = re.compile(rf"(?<![\w-])severity{IS}(?:high|critical)\b", re.I)
SUSPECTED_RE = re.compile(rf"(?<![\w-])evidence{IS}suspected\b", re.I)

HEADING_RE = re.compile(r"^\s*(#{1,6})\s*(.*)$")
ITEM_RE = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$")
ATTRIBUTE_RE = re.compile(r"^[*`]*(?:class|severity|evidence)[*`]*\s*:", re.I)
BLOCKER_RE = re.compile(r"^[*\[]*blockers?\b(.*)$", re.I)
# What makes "Blocker" a title of its own: `Blocker: x`, `**Blocker 2** — x`, `[Blocker] x`; not `Blockers 1–2`.
BLOCKER_TITLE_RE = re.compile(r"^[\s*]*(?:#?[\d.]+)?\**(?:\s*(?:[\]:]|[—–](?!\d))|\s+-\s)[\]:*\s]*(.*)$")
NOTHING_RE = re.compile(
    r"^\W*(?:none|n/a|(?:no|0)(?: new)? blockers?|không (?:có|còn))"
    r"(?:\s+(?:found|identified|remaining|left|blockers?|nào|mới|lỗi(?: chặn)?))*"
    r"\s*(?:$|[.,:;!](?:\s|$)|[(—–]|-\s)",
    re.I,
)
# The folder above the home folders, for Windows, WSL and Git Bash, and for Windows that looks into WSL; in any letter
# case. The same two lines stand in check_push.py, check_review.py and lint_harness.py.
DRIVE = r"(?:\b[a-z]:|/mnt/[a-z]|(?<![\w.-])/[a-z])[\\/]+users"
WSL = r"\bwsl(?:\$|\.localhost)[\\/]+[\w.-]+[\\/]+home"
PRIVATE_RES = (
    ("a file:/// link", re.compile(r"file:///", re.I)),
    (
        "a home folder path",
        re.compile(rf"(?i:{DRIVE}|{WSL})[\\/]+\w|(?<![\w.-])(?:/Users/+\w|/home/+\w[\w.-]*/)"),
    ),
    ("a session or account ID (UUID)", re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)),
)
ROUND_NAME_RE = re.compile(r"-(\d+)\.md$", re.I)
GIT_TIMEOUT = 120  # seconds; only stops a hung command
# What the coordinator and the reviewer write. Nobody reviews it, so a change of it needs no new review.
NOTES = (".agents", ".ua", "BRANCHES.md")

PASS_VERDICTS = {"ĐẠT", "PASS"}
FAIL_VERDICTS = {"CHƯA ĐẠT", "FAIL"}


@dataclass
class Tag:
    line: int
    name: str
    is_high: bool = False


@dataclass
class Blocker:
    line: int
    has_class: bool = False
    is_suspected: bool = False


@dataclass
class Review:
    verdicts: list[tuple[int, str]] = field(default_factory=list)
    unfilled_verdicts: list[int] = field(default_factory=list)
    shas: list[str] = field(default_factory=list)
    tags: list[Tag] = field(default_factory=list)
    blockers: list[Blocker] = field(default_factory=list)
    has_skill_block: bool = False

    def is_failed(self) -> bool:
        return bool(self.verdicts) and self.verdicts[0][1] in FAIL_VERDICTS


class BlockerFinder:
    """Goes through a review line by line, collects its Blockers and tells which one each line belongs to.

    A Blocker is an item `- Blocker: ...`, a heading with a title of its own (`### Blocker 1: ...`), or each item,
    sub-heading or lone paragraph under a plain `## Blocker` heading. Text that only says "none" is not a Blocker.
    """

    def __init__(self) -> None:
        self.found: list[Blocker] = []
        self.current: Blocker | None = None
        self.section = 0  # level of the open `## Blocker` heading; 0 outside such a section
        self.heading = 0  # level of the heading that opened `current`; 0 when a list item or a paragraph did
        self.indent = 0  # of the list item that opened `current`
        self.is_empty = False  # nothing was read yet under `## Blocker`
        self.is_intro = False  # `current` is a paragraph; the list or sub-headings below it hold the real Blockers
        self.is_after_blank = False

    def open_blocker(self, line: int, text: str, *, heading: int = 0, indent: int = 0) -> None:
        if self.is_intro:
            self.found.pop()
        self.heading, self.indent, self.is_empty, self.is_intro = heading, indent, False, False
        self.current = None if NOTHING_RE.match(text) else Blocker(line)
        if self.current:
            self.found.append(self.current)

    def read_heading(self, line: int, level: int, text: str) -> None:
        if self.heading and level > self.heading:
            return  # a part of the Blocker above
        if self.section and level > self.section:
            if not (self.is_intro and self.current and self.current.has_class):
                self.open_blocker(line, text, heading=level)
            return
        self.current, self.heading, self.section, self.is_empty, self.is_intro = None, 0, 0, False, False
        blocker = BLOCKER_RE.match(text) if level > 1 else None
        title = BLOCKER_TITLE_RE.match(blocker[1]) if blocker else None
        if title and title[1]:
            self.open_blocker(line, title[1], heading=level)
        elif blocker:
            self.section, self.is_empty = level, True

    def read_item(self, line: int, indent: int, text: str) -> None:
        if self.current:
            is_detail = ATTRIBUTE_RE.match(text) or (self.current.has_class if self.is_intro else indent > self.indent)
            if self.heading or is_detail:
                return
        if self.heading:
            return
        blocker = BLOCKER_RE.match(text)
        title = BLOCKER_TITLE_RE.match(blocker[1]) if blocker else None
        if title or self.section:
            self.open_blocker(line, title[1] if title else text, indent=indent)
        else:
            self.current = None

    def read_paragraph(self, line: int, indent: int, text: str) -> None:
        if self.is_empty:
            self.open_blocker(line, text)
            self.is_intro = self.current is not None
            if self.current is None:
                self.section = 0  # the section says "none"; the text below only explains it
        elif self.is_after_blank and not self.heading and not self.is_intro and indent <= self.indent:
            self.current = None

    def read(self, line: int, text: str) -> Blocker | None:
        """Take the next line and return the Blocker it belongs to."""
        if text.strip():
            if heading := HEADING_RE.match(text):
                self.read_heading(line, len(heading[1]), heading[2])
            elif item := ITEM_RE.match(text):
                self.read_item(line, len(item[1]), item[2])
            else:
                self.read_paragraph(line, len(text) - len(text.lstrip()), text)
        self.is_after_blank = not text.strip()
        return self.current


def read_review(text: str) -> Review:
    """Collect what the checks and the ratchet report need. A tag counts anywhere in a finding, not in other prose."""
    finder = BlockerFinder()
    review = Review(blockers=finder.found)
    last_tag: Tag | None = None
    lines = text.split("\n")
    for number, line in enumerate(lines, 1):
        blocker = finder.read(number, line)
        if match := VERDICT_RE.match(line):
            review.verdicts.append((number, match[1].upper()))
            if OTHER_CHOICE_RE.match(match[2]):
                review.unfilled_verdicts.append(number)
        if match := SHA_LINE_RE.match(line):
            review.shas += [sha.lower() for sha in SHA_RE.findall(match[1])]
        if REQUIRED_SKILLS_RE.match(line) and number < len(lines) and re.match(r"^\s+-\s+\S", lines[number]):
            review.has_skill_block = True

        is_finding = blocker or FILE_LINE_RE.search(line) or CLASS_AT_START_RE.match(line)
        tags = [Tag(number, name.lower()) for name in CLASS_RE.findall(line)] if is_finding else []
        review.tags += tags
        if tags or not line.strip():
            last_tag = tags[-1] if tags else None
        if last_tag and HIGH_SEVERITY_RE.search(line):
            last_tag.is_high = True
        if blocker:
            blocker.has_class |= bool(tags)
            blocker.is_suspected |= bool(SUSPECTED_RE.search(line))
    return review


def print_as_utf8() -> None:
    """Windows gives a program whose output is redirected an encoding without Vietnamese letters."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def run_git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ("git", *args), capture_output=True, text=True, encoding="utf-8", timeout=GIT_TIMEOUT, check=False
    )


def get_commit(name: str) -> str:
    """Return the full SHA of a commit or branch, or an empty text when Git does not know it."""
    return run_git("rev-parse", "--verify", "--quiet", f"{name}^{{commit}}").stdout.strip()


def has_same_code(first: str, second: str) -> bool:
    """Tell whether two commits hold the same files, apart from NOTES. An unknown commit has the code of no other."""
    paths = (":/", *(f":(exclude,top){name}" for name in NOTES))
    return not run_git("diff-tree", "-r", "--quiet", "--ignore-submodules=none", first, second, "--", *paths).returncode


def list_private_data(text: str) -> list[tuple[int, str]]:
    """Return (line, kind) of each local path or ID that must not be published. Never return the text itself."""
    return [
        (number, kind)
        for number, line in enumerate(text.split("\n"), 1)
        for kind, pattern in PRIVATE_RES
        if pattern.search(line)
    ]


def infer_round(path: Path, explicit_round: int | None) -> int | None:
    if explicit_round is not None:
        return explicit_round
    match = ROUND_NAME_RE.search(path.name)
    return int(match.group(1)) if match else None


def check_verdict(review: Review, *, require_pass: bool) -> list[str]:
    if not review.verdicts:
        return ["Missing 'verdict: ĐẠT | CHƯA ĐẠT | CONFLICT | PASS | FAIL'."]
    errors = [
        f"The verdict on line {line} still lists the choices; keep only one." for line in review.unfilled_verdicts
    ]
    outcomes = {(word in PASS_VERDICTS, word in FAIL_VERDICTS) for _, word in review.verdicts}
    if len(outcomes) > 1:
        lines = ", ".join(str(line) for line, _ in review.verdicts)
        errors.append(f"The verdicts on lines {lines} disagree; keep only one.")
    verdict = review.verdicts[0][1]
    if require_pass and verdict not in PASS_VERDICTS:
        errors.append(f"Verdict is '{verdict}', expected ĐẠT/PASS.")
    if verdict in PASS_VERDICTS:
        errors += [f"Verdict is '{verdict}', but line {blocker.line} lists a Blocker." for blocker in review.blockers]
    if review.is_failed() and not review.tags:
        errors.append(
            f"Verdict is '{verdict}', but no finding has a class: tag, so the ratchet report cannot count it."
        )
    return errors


def check_sha(shas: list[str], expected_sha: str | None) -> list[str]:
    if not shas:
        return ["Missing 7-40 hex SHA on 'sha:' or 'Đối tượng: HEAD <sha>' line."]
    expected = (expected_sha or "").strip().lower()
    if expected and not any(sha.startswith(expected) or expected.startswith(sha) for sha in shas):
        return [f"Reviewed SHA {shas} does not match expected SHA '{expected}'."]
    return []


def validate_review_text(
    text: str,
    *,
    expected_sha: str | None = None,
    round_num: int | None = None,
    require_pass: bool = False,
) -> list[str]:
    review = read_review(text)
    errors = check_verdict(review, require_pass=require_pass) + check_sha(review.shas, expected_sha)
    for tag in review.tags:
        if tag.name not in ALLOWED_CLASSES:
            errors.append(f"Invalid class '{tag.name}' on line {tag.line}; allowed: {sorted(ALLOWED_CLASSES)}.")
    for blocker in review.blockers:
        if not blocker.has_class:
            errors.append(f"The Blocker on line {blocker.line} has no class: tag.")
        if blocker.is_suspected:
            errors.append(
                f"The Blocker on line {blocker.line} is only suspected; reproduce or trace it, or ask a question."
            )
    errors += [f"Private data on line {line}: {kind}. Remove it." for line, kind in list_private_data(text)]
    if review.has_skill_block:
        errors.append("required_skills: must be a single-line CSV list, not a YAML block list.")
    if round_num is not None and round_num > 2 and review.is_failed():
        errors.append(f"Round {round_num} failed; max 2 failed rounds reached — escalate to the coordinator.")
    return errors


def read_value(text: str) -> str:
    """Read a value of the command line. An unset shell variable must not switch a check off."""
    if not text.strip():
        raise argparse.ArgumentTypeError("the value is empty; is a shell variable not set?")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path, help="Path to .agents/reviews/<ID>-<n>.md")
    parser.add_argument("--expected-sha", type=read_value, help="Expected reviewed commit SHA.")
    parser.add_argument(
        "--head",
        type=read_value,
        help=f"Commit to merge or push: only {', '.join(NOTES)} may have changed since the review.",
    )
    parser.add_argument("--round", type=int, default=None, help="Override inferred review round.")
    parser.add_argument("--require-pass", action="store_true", help="Fail unless verdict is ĐẠT/PASS.")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    try:  # boundary: io
        text = args.review.read_text(encoding="utf-8-sig")
        head = get_commit(args.head) if args.head else ""
        is_other_code = head and not any(has_same_code(sha, head) for sha in read_review(text).shas)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        if args.format == "json":
            print(json.dumps({"valid": False, "errors": [str(exc)]}, ensure_ascii=True, indent=2))
        else:
            print(f"Error reading review: {exc}", file=sys.stderr)
        return 2
    if args.head and not head:
        parser.error(f"Git knows no branch or commit {args.head!r} here.")

    round_num = infer_round(args.review, args.round)
    errors = validate_review_text(
        text,
        expected_sha=args.expected_sha,
        round_num=round_num,
        require_pass=args.require_pass,
    )
    if is_other_code:
        errors.append(f"The code at {args.head} is not the code that was reviewed. Review {head[:7]}.")
    if args.format == "json":
        print(json.dumps({"valid": not errors, "errors": errors}, ensure_ascii=True, indent=2))
    else:
        for err in errors:
            print(f"REVIEW ERROR: {err}", file=sys.stderr)
        if not errors:
            print("Review check: valid.")
    return 1 if errors else 0


if __name__ == "__main__":
    print_as_utf8()
    sys.exit(main())
