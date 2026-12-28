"""Look through a push before it leaves. Git runs this from the pre-push hook.

For a public repository whose folder also holds internal files (docs/TWO-REPOSITORIES.md). A push stops here when what
is new in it holds a path outside the public parts, a private word, a key, a private address, a home folder, or a file
that cannot be searched. What is public and which words are private stands in check_push.toml beside this script; that
file must stay internal. Without it nothing leaves.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
import tomllib
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

# Keys and logins of the tools in this harness. `sk-` alone is not enough: scikit-learn has class="sk-container-id-1".
KEY = (
    r"\bgh[pousr]_\w{30}|\bgithub_pat_\w{30}|\bnvapi-[\w-]{20}|\bAIza[\w-]{35}|\beyJ[\w-]{10,}\.eyJ[\w-]{10}"
    r"|\bsk-(?:ant|proj|svcacct|admin|or)-[\w-]{20}|\bsk-[a-z0-9]{32}"
    r"|PRIVATE KEY-----|\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b"
)
# Names in examples, and accounts of machines that build or test. But `me.tran` is a person.
NOBODY = r"(?!(?i:me|u|you|(?:your|user)[\w.-]*|name|someone|public|runner\w*|ubuntu|vscode|node)(?![\w-]|\.\w))"
# The folder above the home folders, for Windows, WSL and Git Bash, and for Windows that looks into WSL; in any letter
# case. The same two lines stand in check_push.py, check_review.py and lint_harness.py.
DRIVE = r"(?:\b[a-z]:|/mnt/[a-z]|(?<![\w.-])/[a-z])[\\/]+users"
WSL = r"\bwsl(?:\$|\.localhost)[\\/]+[\w.-]+[\\/]+home"
# Of any person: with WSL, the account that pushes has another name than the one on Windows. macOS and Linux write the
# folder in one way, at the start of a path; /users/12 and app/home/a are web addresses.
HOME = (
    rf"(?:{DRIVE}|{WSL})[\\/]+{NOBODY}\w"
    rf"|(?<![\w.-])(?-i:/Users/+{NOBODY}\w|/home/+{NOBODY}\w[\w.-]*/)"
)
PERSON_RE = re.compile(r"^(?:author|committer|tagger) .*<(.+)>", re.MULTILINE)


@dataclass(frozen=True)
class Settings:
    public_parts: list[str]  # files and folders at the top of the repository; anything else stops the push
    internal_parts: list[str] = field(default_factory=list)  # folders below a public part that are internal
    private_words: list[str] = field(default_factory=list)  # regular expressions; upper and lower case are the same
    public_addresses: list[str] = field(default_factory=lambda: ["@users.noreply.github.com"])  # how these may end


def normalize(text: str) -> str:
    """Letters with accents can be written in two ways; return the shorter one."""
    return unicodedata.normalize("NFC", text)


def read_settings(path: Path) -> Settings:
    """Read the settings. A line that can match nothing lets through what it was written for, so it is an error."""
    settings = Settings(**tomllib.loads(normalize(path.read_text(encoding="utf-8-sig"))))
    for name, words in vars(settings).items():
        # Without brackets a text is a row of single letters, and every address ends with an empty text.
        if not isinstance(words, list) or not all(isinstance(word, str) and word.strip() for word in words):
            raise ValueError(f'{name} must be a list of words, such as ["docs", "src"]')
    for name in ("public_parts", "internal_parts"):
        for part in getattr(settings, name):
            folders = part.removeprefix("/").removesuffix("/").split("/")
            if any(folder in ("", ".", "..") or re.search(r"^\s|\s$|[\\*?\[]", folder) for folder in folders):
                raise ValueError(f"{name}: {part!r} is not a path as Git writes it, such as docs/plans")
    public = {part.strip("/").lower() for part in settings.public_parts}
    for part in settings.internal_parts:
        if part.strip("/").lower() in public:
            raise ValueError(f"internal_parts: {part!r} is a public part too")
    for ending in settings.public_addresses:
        if not re.fullmatch(r"@[\w-]+(?:\.[\w-]+)+", ending):
            raise ValueError(f"public_addresses: {ending!r} is not the end of an address, such as @example.org")
    for word in settings.private_words:
        if "\b" in word:
            raise ValueError(f"private_words: {word!r} holds a backspace; write it in single quotes")
        re.compile(word)
    return settings


def run_git(*args: str, data: bytes | None = None) -> bytes:
    command = ("git", "-c", "core.quotePath=false", *args)
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout


def decode(content: bytes) -> str:
    """PowerShell 5 writes UTF-16 with a mark at the start."""
    is_utf16 = content.startswith((b"\xff\xfe", b"\xfe\xff"))
    return content.decode("utf-16" if is_utf16 else "utf-8", errors="replace")


def read_new_objects(new: list[str]) -> Iterator[tuple[str, str, str]]:
    """Yield (kind, name to show, text) of every new commit, tag and file."""
    paths: dict[str, str] = {}
    for line in run_git("rev-list", "--objects", *new).decode().splitlines():
        sha, _, paths[sha] = line.partition(" ")
    content = io.BytesIO(run_git("cat-file", "--batch", data="\n".join(paths).encode()))
    while header := content.readline().split():
        name, kind, size = header[0].decode(), header[1].decode(), int(header[2])
        text = decode(content.read(size + 1)[:-1])
        if kind == "blob":
            yield kind, paths[name], text
        elif kind != "tree":
            subject = text.partition("\n\n")[2].partition("\n")[0]
            yield kind, f'{kind} "{subject}"', text


def get_part(name: str, settings: Settings) -> str:
    """Return the internal folder that a name is or lies in, or else the part at the top of the repository."""
    name = normalize(name)
    for folder in (part.strip("/") for part in settings.internal_parts):
        if f"{name}/".lower().startswith(f"{folder}/".lower()):
            return folder
    return name.partition("/")[0]


def find_problems(remote: str, updates: str, settings: Settings) -> list[str]:
    """Name everything in a push that must not become public.

    Git describes each branch or tag as "<name here> <id here> <name there> <id there>". An id of zeros means none:
    the branch is new there, or it goes away.
    """
    sent = [row for row in map(str.split, updates.splitlines()) if row[1].strip("0")]
    if not sent:
        return []
    here, refs, there = ([row[place] for row in sent] for place in (1, 2, 3))
    new = ["--ignore-missing", *here, "--not", f"--remotes={remote}", *there]
    # -c: of a merge only the files that differ from each side, not what a pull brought along.
    options = ("-c", "--name-only", "--format=", "-z", "--ignore-submodules=none")
    changes = run_git("log", *options, *new).decode()
    names = {name.strip("\n") for name in changes.split("\0")} - {""}
    objects = list(read_new_objects(new))

    headers = [text.partition("\n\n")[0] for kind, _, text in objects if kind != "blob"]
    people = {person for header in headers for person in PERSON_RE.findall(header)}
    people |= set(run_git("config", "--global", "--default=", "user.email").decode().split())
    # Shorter forms count for the account that pushes. A container may have no home folder and so no name.
    own_name = re.escape(Path.home().name)
    own_home = rf"(?<![\w.\\/-])(?:\\+Users\\+|(?-i:/home/+)){NOBODY}{own_name}\b|" if own_name else ""
    private = {f"private word {number}": word for number, word in enumerate(settings.private_words, 1)}
    private |= {
        "key": KEY,
        "home folder": own_home + HOME,
        "e-mail address": "|".join(
            re.escape(person) for person in people if not person.endswith(tuple(settings.public_addresses))
        ),
        "not a text file, so its content cannot be checked": "[\0\ufffd]",
    }
    texts = [*((name, name) for name in (*refs, *names)), *((name, text) for _, name, text in objects)]
    found = {
        f"{name}: {what}"
        for name, text in texts
        for what, word in private.items()
        if word and re.search(word, normalize(text), re.IGNORECASE)
    }
    parts = {get_part(name, settings) for name in names} - {part.strip("/") for part in settings.public_parts}
    return sorted(found | {f"{part}: not one of the public parts" for part in parts})


def main() -> int:
    remote, updates = sys.argv[1], sys.stdin.buffer.read().decode()
    path = Path(__file__).with_name("check_push.toml")
    try:  # boundary: process
        settings = read_settings(path)
        problems = find_problems(remote, updates, settings)
    except (OSError, ValueError, TypeError, re.error, subprocess.SubprocessError) as error:
        print(f"Nothing was pushed, because the check of {path.name} and of the new files did not work: {error}")
        return 1
    if problems:
        print("Nothing was pushed, because this may not become public:")
        for problem in problems:
            print(f"  {problem}")
        print("If all of it may be public: git push --no-verify")
    return 1 if problems else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows gives redirected output an encoding without Vietnamese letters
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
