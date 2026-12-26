"""Count the class tags of .agents/reviews/*.md and the friction tags of .agents/log/*.md for the ratchet loop."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from check_review import ALLOWED_CLASSES, print_as_utf8, read_review

FRICTIONS = {
    "brief-ambiguous",
    "wrong-tier",
    "context-bloat",
    "tool-error",
    "gate-false-positive",
    "missing-ref",
    "skill-mismatch",
}
# Written by scripts/wsl_agent.sh, or by hand for a failure of the Windows sandbox (win-dpapi).
RUNNER_FRICTION_RE = re.compile(r"(?:codex|agy|win)-[a-z]+(?:-[a-z]+)*")
FRICTION_NAME = r"`?[a-z0-9]+(?:-[a-z0-9]+)+`?"
FRICTION_RE = re.compile(
    rf"^\s*(?:[-*]\s*)?\*{{0,2}}friction\*{{0,2}}\s*:\s*({FRICTION_NAME}(?:\s*,\s*{FRICTION_NAME})*)", re.I
)
REWORK_RE = re.compile(r"^\s*(?:[-*]\s*)?\*{0,2}(?:rework|retries)\*{0,2}\s*:\s*(\d+)\b", re.I)
EXP_ENTRY_RE = re.compile(r"^\s*-\s*(EXP-\d+)\b(.*)$")
CHECKED_RE = re.compile(r"\bchecked\s*:\s*(\d{4}-\d{2}-\d{2})\b")
STATUS_RE = re.compile(r"\bstatus\s*:\s*(open|pushed-down(?:\([^)]*\))?)\b", re.I)


def read_frictions(line: str) -> list[str]:
    """Return the names of a `friction: a-b, c-d` line; text after them is a comment."""
    match = FRICTION_RE.match(line)
    return [name.strip(" `").lower() for name in match[1].split(",")] if match else []


def is_known_friction(name: str) -> bool:
    return name in FRICTIONS or RUNNER_FRICTION_RE.fullmatch(name) is not None


def scan_reviews(reviews_dir: Path, threshold: int = 2) -> dict[str, Any]:
    if not reviews_dir.is_dir():
        raise FileNotFoundError(f"Reviews directory does not exist: {reviews_dir}")

    counts: dict[str, int] = defaultdict(int)
    high_counts: dict[str, int] = defaultdict(int)
    files_by_class: dict[str, list[str]] = defaultdict(list)
    failed_without_class: list[str] = []

    review_files = sorted(p for p in reviews_dir.glob("*.md") if p.is_file())
    for path in review_files:
        review = read_review(path.read_text(encoding="utf-8-sig"))
        for tag in review.tags:
            counts[tag.name] += 1
            high_counts[tag.name] += tag.is_high
            if path.name not in files_by_class[tag.name]:
                files_by_class[tag.name].append(path.name)
        if review.is_failed() and not review.tags:
            failed_without_class.append(path.name)

    classes = []
    for cls in sorted(counts):
        count = counts[cls]
        high = high_counts[cls]
        classes.append(
            {
                "class": cls,
                "known": cls in ALLOWED_CLASSES,
                "count": count,
                "high_severity": high,
                "reviews": files_by_class[cls],
                "pushdown_candidate": count >= threshold or high > 0,
            }
        )

    candidates = [entry for entry in classes if entry["pushdown_candidate"]]
    return {
        "reviews_scanned": len(review_files),
        "threshold": threshold,
        "classes": classes,
        "pushdown_candidates": candidates,
        "failed_without_class": failed_without_class,
    }


def scan_logs(logs_dir: Path, threshold: int = 2) -> dict[str, Any]:
    """Aggregate friction tags and rework counts across .agents/log/*.md."""
    if not logs_dir.is_dir():
        raise FileNotFoundError(f"Logs directory does not exist: {logs_dir}")

    counts: dict[str, int] = defaultdict(int)
    files_by_friction: dict[str, list[str]] = defaultdict(list)
    rework_tasks: list[dict[str, object]] = []
    total_rework_rounds = 0

    log_files = sorted(p for p in logs_dir.glob("*.md") if p.is_file())
    for path in log_files:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        task_rework = 0
        for line in lines:
            for slug in read_frictions(line):
                counts[slug] += 1
                if path.name not in files_by_friction[slug]:
                    files_by_friction[slug].append(path.name)
            r_match = REWORK_RE.match(line)
            if r_match:
                task_rework = max(task_rework, int(r_match.group(1)))
        if task_rework >= 1:
            total_rework_rounds += task_rework
            rework_tasks.append({"file": path.name, "rework": task_rework})

    frictions = [
        {
            "friction": slug,
            "known": is_known_friction(slug),
            "count": counts[slug],
            "logs": files_by_friction[slug],
            "pushdown_candidate": counts[slug] >= threshold,
        }
        for slug in sorted(counts)
    ]
    friction_candidates = [entry for entry in frictions if entry["pushdown_candidate"]]
    return {
        "logs_scanned": len(log_files),
        "threshold": threshold,
        "total_rework_rounds": total_rework_rounds,
        "rework_tasks": rework_tasks,
        "frictions": frictions,
        "friction_candidates": friction_candidates,
    }


def scan_experience(exp_path: Path, ttl_days: int = 30, today: date | None = None) -> dict[str, Any]:
    """Check published/experience.md entries and flag open items older than ttl_days."""
    if not exp_path.is_file():
        raise FileNotFoundError(f"Experience file does not exist: {exp_path}")

    ref_today = today or date.today()
    entries_scanned = 0
    open_count = 0
    pushed_down_count = 0
    stale_entries: list[dict[str, object]] = []

    for line in exp_path.read_text(encoding="utf-8-sig").splitlines():
        e_match = EXP_ENTRY_RE.match(line)
        if not e_match:
            continue
        entries_scanned += 1
        entry_id, rest = e_match.group(1), e_match.group(2)
        s_match = STATUS_RE.search(rest)
        status = s_match.group(1).lower() if s_match else "open"
        if status.startswith("pushed-down"):
            pushed_down_count += 1
            continue
        open_count += 1
        c_match = CHECKED_RE.search(rest)
        if not c_match:
            stale_entries.append({"id": entry_id, "checked": None, "reason": "missing checked date"})
            continue
        raw_date = c_match.group(1)
        try:  # boundary: parse
            checked_date = date.fromisoformat(raw_date)
        except ValueError:
            stale_entries.append({"id": entry_id, "checked": raw_date, "reason": "invalid checked date"})
            continue
        age_days = (ref_today - checked_date).days
        if age_days > ttl_days:
            stale_entries.append(
                {"id": entry_id, "checked": raw_date, "reason": f"older than {ttl_days}d ({age_days}d)"}
            )

    return {
        "file": exp_path.name,
        "ttl_days": ttl_days,
        "entries_scanned": entries_scanned,
        "open_count": open_count,
        "pushed_down_count": pushed_down_count,
        "stale_entries": stale_entries,
    }


def print_report(report: dict[str, Any]) -> None:
    print(f"Scanned {report['reviews_scanned']} review file(s) (threshold={report['threshold']}):")
    for entry in report["classes"]:
        counts = f"count={entry['count']}, high={entry['high_severity']}, reviews={','.join(entry['reviews'])}"
        print(f"  - {entry['class']}: {counts}{get_flags(entry)}")
    failed = report["failed_without_class"]
    if failed:
        print(f"  ! {len(failed)} failed review(s) without a readable class: tag: {','.join(failed)}")
    if "log_friction" in report:
        logs = report["log_friction"]
        print(f"Scanned {logs['logs_scanned']} log file(s) (rework_rounds={logs['total_rework_rounds']}):")
        for entry in logs["frictions"]:
            counts = f"count={entry['count']}, logs={','.join(entry['logs'])}"
            print(f"  - {entry['friction']}: {counts}{get_flags(entry)}")
    if "experience" in report:
        notes = report["experience"]
        counts = (
            f"open={notes['open_count']}, pushed_down={notes['pushed_down_count']}, stale={len(notes['stale_entries'])}"
        )
        print(f"Experience {notes['file']}: {notes['entries_scanned']} entries ({counts})")
        for item in notes["stale_entries"]:
            print(f"  - {item['id']} ({item['checked']}): {item['reason']}")


def get_flags(entry: dict[str, Any]) -> str:
    return (" [PUSHDOWN]" if entry["pushdown_candidate"] else "") + ("" if entry["known"] else " [UNKNOWN NAME]")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviews_dir", type=Path, help="Path to .agents/reviews directory.")
    parser.add_argument("--threshold", type=int, default=2, help="Occurrences before proposing pushdown.")
    parser.add_argument(
        "--logs", type=Path, default=None, help="Optional .agents/log directory for friction/rework scan."
    )
    parser.add_argument(
        "--experience", type=Path, default=None, help="Optional published/experience.md file for TTL check."
    )
    parser.add_argument(
        "--ttl-days", type=int, default=30, help="Staleness threshold in days for open experience entries."
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    try:  # boundary: io
        report = scan_reviews(args.reviews_dir, threshold=args.threshold)
        if args.logs is not None:
            report["log_friction"] = scan_logs(args.logs, threshold=args.threshold)
        if args.experience is not None:
            report["experience"] = scan_experience(args.experience, ttl_days=args.ttl_days)
    except (OSError, UnicodeError) as exc:
        if args.format == "json":
            print(json.dumps({"error": str(exc)}, ensure_ascii=True, indent=2))
        else:
            print(f"Error scanning reviews: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        print_report(report)
    return 0


if __name__ == "__main__":
    print_as_utf8()
    sys.exit(main())
