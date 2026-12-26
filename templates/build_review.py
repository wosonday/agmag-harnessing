"""Build the folder that a reviewer of another model family reads, and stop when something in it is missing.

    python -B scripts/build_review.py <new folder> --base main --head <ID> --also .agents/tasks/<ID>.md

`diff/` holds every change in parts short enough to read, `files/` the changed files as they are at the reviewed
commit, and VERSION.txt names that commit, each file with its size, and what is not there. Then write BRIEF.md.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from check_review import get_commit, print_as_utf8

MAX_PART = 30_000  # bytes; one reviewer could not open a file of 79 KB
CUTS = (rb"^(?=diff --git )", rb"^(?=@@ )", rb"^")  # the best places to cut a diff first
# `git diff-tree` follows no personal setting such as diff.relative or color.ui.
DIFF = ("-c", "core.quotePath=false", "diff-tree", "-r", "--no-renames", "--ignore-submodules=none")
WITHOUT_TEXT = {"000000": "deleted", "120000": "a symbolic link", "160000": "a submodule"}  # by the mode in Git


def read_git(*args: str) -> bytes:
    return subprocess.run(("git", *args), capture_output=True, check=True).stdout


def split_diff(diff: bytes, limit: int = MAX_PART, cuts: tuple[bytes, ...] = CUTS) -> list[bytes]:
    """Cut a diff into parts within the limit: between files, else between hunks, else between lines."""
    parts = [b""]
    for section in re.split(cuts[0], diff, flags=re.MULTILINE):
        pieces = split_diff(section, limit, cuts[1:]) if len(section) > limit and len(cuts) > 1 else [section]
        for piece in pieces:
            if parts[-1] and len(parts[-1]) + len(piece) > limit:
                parts.append(b"")
            parts[-1] += piece
    return parts


def read_file(head: str, name: str) -> tuple[bytes, str]:
    """Return a file, and where it comes from when the reviewed commit does not hold it.

    With two repositories in one folder the notes are not in that commit. In a worktree the log lies in the folder,
    and the brief only in .git/internal.
    """
    if not subprocess.run(("git", "cat-file", "-e", f"{head}:{name}"), capture_output=True).returncode:
        return read_git("cat-file", "blob", f"{head}:{name}"), ""
    if Path(name).is_file():
        return Path(name).read_bytes(), ", from the folder, because that commit does not hold it"
    common = read_git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip()
    command = ("git", f"--git-dir={common}/internal", "cat-file", "blob", f"HEAD:{name}")
    internal = subprocess.run(command, capture_output=True)
    if internal.returncode:
        raise ValueError(f"there is no file {name}, neither at {head[:7]} nor in this folder")
    return internal.stdout, ", from .git/internal, because that commit does not hold it"


def list_changes(start: str, head: str) -> dict[str, str]:
    """Map each changed file to its mode at the reviewed commit."""
    fields = read_git(*DIFF, "--raw", "-z", start, head).decode().split("\0")[:-1]
    return {name: entry.split()[1] for entry, name in zip(fields[::2], fields[1::2], strict=True)}


def read_name(header: bytes) -> str:
    """Return the file that a line `diff --git a/<file> b/<file>` names; both halves are the same length."""
    line = header.decode()
    second = line[(len(line) + len("diff --git ") + 1) // 2 :]
    return second.strip('"').removeprefix("b/")


def read_names(names: list[str]) -> list[str]:
    """Return the paths as Git writes them. One from outside would be written over its own file, not into the folder."""
    paths = [Path(name) for name in names]
    for path in paths:
        if path.anchor or ".." in path.parts:
            raise ValueError(f"{path.as_posix()} is not a path below this folder, such as src/caller.py")
    return [path.as_posix() for path in paths]


def build(folder: Path, base: str, head: str, also: list[str]) -> list[str]:
    """Write the folder and return the lines of VERSION.txt."""
    start = read_git("merge-base", base, head).decode().strip()
    changed = list_changes(start, head)
    if not changed:
        raise ValueError(f"nothing changed between {base} and {head[:7]}")
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} is not empty; give each round a new folder")

    contents, sources, left_out = {}, {}, []
    also = read_names(also)
    for name in dict.fromkeys([*changed, *also]):
        if kind := WITHOUT_TEXT.get(changed.get(name, "")):
            left_out.append(f"{name}: {kind}")
            continue
        content, sources[name] = read_file(head, name)
        if b"\0" in content:
            left_out.append(f"{name}: not a text file, {len(content)} bytes")
        elif content:
            contents[name] = content
        elif name in also:
            raise ValueError(f"{name} is empty")
        else:
            left_out.append(f"{name}: empty")
    parts = split_diff(read_git(*DIFF, "-p", start, head))

    lines = [f"base: {start}", f"Đối tượng: HEAD {head}", "", f"diff/, all changes in {len(parts)} parts"]
    last = ""
    for number, part in enumerate(parts, 1):
        path = folder / "diff" / f"{number:02}.diff"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(part)
        names = [read_name(header) for header in re.findall(rb"^diff --git .*", part, re.MULTILINE)]
        if not part.startswith(b"diff --git "):
            names.insert(0, f"{last} (goes on)")
        last = names[-1].removesuffix(" (goes on)")
        lines.append(f"  {path.name}: {len(part)} bytes, {', '.join(names)}")
    lines += ["", "files/, as they are at that commit"]
    for name, content in contents.items():
        path = folder / "files" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        lines.append(f"  {name}: {len(content)} bytes{sources[name]}")
    lines += ["", "changed, but not in files/", *(f"  {line}" for line in left_out or ["nothing"])]
    (folder / "VERSION.txt").write_text("\n".join([*lines, ""]), encoding="utf-8", newline="\n")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="A new folder, one for each round.")
    parser.add_argument("--base", required=True, help="Branch or commit that the work started from.")
    parser.add_argument("--head", default="HEAD", help="Commit to review (default: HEAD).")
    parser.add_argument("--also", action="append", default=[], metavar="FILE", help="The brief, callers, ...; repeat.")
    args = parser.parse_args(argv)
    head = get_commit(args.head)
    if not head:
        parser.error(f"Git knows no branch or commit {args.head!r} here.")
    folder = args.folder.absolute()
    try:  # boundary: io
        os.chdir(read_git("rev-parse", "--show-toplevel").decode().strip())
        lines = build(folder, args.base, head, args.also)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Error: {error} {(getattr(error, 'stderr', None) or b'').decode()}".strip(), file=sys.stderr)
        return 2
    print("\n".join(lines))
    print(f"\nWrite {(args.folder / 'BRIEF.md').as_posix()} next.")
    return 0


if __name__ == "__main__":
    print_as_utf8()
    sys.exit(main())
