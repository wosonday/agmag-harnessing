"""Fail-closed, dependency-free lint for the agent-tutorial document collection."""

import argparse
import io
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from harness_markdown import Document, Issue, check_links, parse_document
from harness_routing import SECRET, check_contracts, check_model_ids

IGNORED = {
    ".git",
    ".wt",
    ".agents",
    ".obsidian",
    ".opencode",
    ".ua",
    ".venv",
    ".venv-windows",
    ".pytest_cache",
    ".ruff_cache",
    "outputs",
    "dist",
    "target",
    "node_modules",
    "__pycache__",
}
REQUIRED = {
    "AGENTS-TUTORIAL.md", "BOT-CEO.md", "HERDR-CORE-BOT.md",
    # Root rule documents stay Vietnamese; docs/ holds English guides plus Vietnamese AGM guides.
    "docs/README.md", "docs/HARNESS-LINT.md", "docs/VERIFICATION-LAYERS.md",
}
TEMPLATE_REQUIRED_REFS = (
    "AGENTS-TUTORIAL.md",
    "VERIFICATION-LAYERS.md",
    "ESLINT-CI-GUARDRAILS.md",
    "decisions.md",
    "invariants.md",
    "gotchas.md",
)


# The folder above the home folders, for Windows, WSL and Git Bash, and for Windows that looks into WSL; in any letter
# case. The same two lines stand in check_push.py, check_review.py and lint_harness.py.
DRIVE = r"(?:\b[a-z]:|/mnt/[a-z]|(?<![\w.-])/[a-z])[\\/]+users"
WSL = r"\bwsl(?:\$|\.localhost)[\\/]+[\w.-]+[\\/]+home"
ACCOUNT = r"(\w[\w-]*(?:\.\w[\w-]*)*)"  # `me.tran` is one name; the last dot of "C:/Users/me." ends a sentence
HOME_FOLDER = re.compile(
    rf"(?:(?i:{DRIVE}|{WSL})|(?<![\w.\\/-])[\\/]+Users)[\\/]+{ACCOUNT}"
    rf"|(?<![\w.~-])/home/+{ACCOUNT}"
)
EXAMPLE_NAMES = {"me", "u", "you", "user", "name", "someone"}


@dataclass
class Report:
    documents: int
    issues: list[Issue]


def check_home_folders(path: str, text: str) -> list[Issue]:
    """Find the home folder of a real person. The name is not repeated in the message."""
    message = "Home folder of a person; use $HOME, ~, a PATH lookup, or an example name such as C:/Users/me."
    return [
        Issue(path, number, "SEC002", message)
        for number, line in enumerate(text.splitlines(), 1)
        if any((windows or linux).lower() not in EXAMPLE_NAMES for windows, linux in HOME_FOLDER.findall(line))
    ]


def read_text(path: Path) -> str | None:
    """Return the text of a file, or None when it is not UTF-8 text."""
    content = path.read_bytes()
    try:  # boundary: parse
        return None if b"\0" in content else content.decode("utf-8")
    except UnicodeDecodeError:
        return None


def load_documents(root: Path) -> tuple[dict[str, Document], list[Issue]]:
    """Parse every Markdown file. The other text files are only searched for home folders."""
    documents: dict[str, Document] = {}
    issues: list[Issue] = []

    def on_error(error: OSError) -> None:
        issues.append(Issue(str(error.filename), 1, "IO001", "Cannot traverse document directory."))

    for directory, folders, files in os.walk(root, onerror=on_error, followlinks=False):
        for folder in folders:
            path = Path(directory) / folder
            if folder not in IGNORED and path.is_symlink():
                issues.append(Issue(path.relative_to(root).as_posix(), 1, "IO002", "Symlinked directory is not linted."))
        folders[:] = sorted(
            folder for folder in folders
            if folder not in IGNORED and not (Path(directory) / folder).is_symlink()
        )
        for filename in sorted(files):
            path = Path(directory) / filename
            relative = path.relative_to(root).as_posix()
            is_document = path.suffix.lower() == ".md"
            if path.is_symlink():
                if is_document:
                    issues.append(Issue(relative, 1, "IO002", "Symlinked Markdown is not linted."))
                continue
            try:  # boundary: io
                text = path.read_text(encoding="utf-8") if is_document else read_text(path)
            except (OSError, UnicodeError):
                issues.append(Issue(relative, 1, "IO003", "Cannot read document as UTF-8."))
                continue
            if text is None:
                continue
            issues += check_home_folders(relative, text)
            if is_document:
                documents[relative] = parse_document(relative, text)
    return documents, issues


def check_templates(root: Path) -> list[Issue]:
    template = root / "templates" / "AGENTS.md"
    if not template.is_file():
        return [Issue("templates/AGENTS.md", 1, "TPL001", "Starter template templates/AGENTS.md is missing.")]
    try:  # boundary: io
        text = template.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return [Issue("templates/AGENTS.md", 1, "TPL001", "Cannot read starter template as UTF-8.")]
    issues: list[Issue] = []
    line_count = len(text.splitlines())
    if line_count > 80:
        issues.append(
            Issue("templates/AGENTS.md", 1, "TPL001", f"Starter template has {line_count} lines (max 80).")
        )
    missing = [ref for ref in TEMPLATE_REQUIRED_REFS if ref not in text]
    if missing:
        issues.append(
            Issue(
                "templates/AGENTS.md",
                1,
                "TPL001",
                f"Starter template missing required reference(s): {', '.join(missing)}.",
            )
        )
    return issues


def lint(root: Path) -> Report:
    root = root.resolve()
    if not root.is_dir():
        return Report(0, [Issue(".", 1, "IO004", "Document root is not a directory.")])
    documents, issues = load_documents(root)
    for missing in sorted(REQUIRED - documents.keys()):
        issues.append(Issue(missing, 1, "IO005", "Required harness document missing/unreadable."))
    for doc in documents.values():
        check_model_ids(doc)
        try:  # boundary: io
            check_links(root, doc, documents)
        except (OSError, ValueError):
            doc.error(1, "IO006", "Cannot fully validate local links.")
    issues.extend(check_contracts(documents, root=root))
    issues.extend(check_templates(root))
    for doc in documents.values():
        issues.extend(doc.issues)
    redacted = [
        Issue(SECRET.sub("<redacted>", issue.path), issue.line, issue.code, SECRET.sub("<redacted>", issue.message))
        for issue in issues
    ]
    return Report(len(documents), sorted(redacted))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    report = lint(args.root)
    if args.format == "json":
        print(json.dumps(asdict(report), ensure_ascii=True, indent=2))
    else:
        for issue in report.issues:
            print(f"{issue.path}:{issue.line}: {issue.code} {issue.message}")
        print(f"Harness lint: {report.documents} documents, {len(report.issues)} errors.")
    return 1 if report.issues else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows gives redirected output an encoding without Vietnamese letters
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
