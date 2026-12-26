"""Check the notes that the next session relies on: task logs (.agents/log/<ID>.md) and .agents/memory/HANDOFF.md."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

from check_review import NOTHING_RE, SHA_RE, START, get_commit, has_same_code, print_as_utf8
from ratchet_report import FRICTIONS, REWORK_RE, is_known_friction, read_frictions

FRICTION_LINE_RE = re.compile(rf"{START}friction\*{{0,2}}\s*:\s*(\S.*)$", re.I)
REWORK_HEADING_RE = re.compile(r"^\s*#{1,6}\s.*\brework", re.I)
DATE_RE = re.compile(r"\b20\d\d-\d\d-\d\d\b")
MAX_HANDOFF_LINES = 30


def check_log(text: str) -> list[str]:
    errors = []
    lines = text.splitlines()
    rework_headings = [number for number, line in enumerate(lines, 1) if REWORK_HEADING_RE.match(line)]
    if rework_headings and not any(REWORK_RE.match(line) for line in lines):
        errors.append(f"line {rework_headings[0]}: the heading speaks of rework; add a line 'rework: <rounds>'.")
    for number, line in enumerate(lines, 1):
        friction = FRICTION_LINE_RE.match(line)
        if friction and not NOTHING_RE.match(friction[1]):
            unknown = [name for name in read_frictions(line) if not is_known_friction(name)]
            if unknown or not read_frictions(line):
                found = ", ".join(unknown) or "no name that can be counted"
                errors.append(f"line {number}: friction: {found}; allowed: {', '.join(sorted(FRICTIONS))}.")
    return errors


def check_handoff(text: str, main: str) -> list[str]:
    errors = []
    length = len(text.splitlines())
    if length > MAX_HANDOFF_LINES:
        errors.append(f"{length} lines; keep it at {MAX_HANDOFF_LINES} or fewer.")
    if not DATE_RE.search(text):
        errors.append("no date (YYYY-MM-DD).")
    if not any(has_same_code(sha, main) for sha in SHA_RE.findall(text)):
        errors.append(f"main is at {main[:7]}, and no commit named here has the same code. Update the handoff.")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notes", nargs="+", type=Path, help="Task logs, and HANDOFF.md, which is known by its name.")
    parser.add_argument("--main", default="main", help="Branch that HANDOFF.md describes.")
    args = parser.parse_args(argv)

    errors = []
    try:  # boundary: io
        for path in args.notes:
            text = path.read_text(encoding="utf-8-sig")
            if path.name != "HANDOFF.md":
                found = check_log(text)
            elif commit := get_commit(args.main):
                found = check_handoff(text, commit)
            else:
                print(f"Error: Git knows no branch or commit {args.main!r} here.", file=sys.stderr)
                return 2
            errors += [f"{path}: {error}" for error in found]
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        print(f"Error reading the notes: {exc}", file=sys.stderr)
        return 2

    for error in errors:
        print(f"NOTES ERROR: {error}", file=sys.stderr)
    if not errors:
        print("Notes check: valid.")
    return 1 if errors else 0


if __name__ == "__main__":
    print_as_utf8()
    sys.exit(main())
