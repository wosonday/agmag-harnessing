"""Shared by the test files: the import path of the harness scripts, and a throwaway Git repository."""

from __future__ import annotations

import functools
import importlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
CHECK_GUARDRAILS = ROOT / "scripts" / "check_guardrails.py"
GIT = shutil.which("git")
REQUIRE_TOOLS = os.environ.get("HARNESS_REQUIRE_TOOLS") == "1"
TIMEOUT = 120  # only stops a hung command; on a busy computer one git command can take many seconds
# Settings of the person who runs the tests. The encoding ones hide a script that cannot print Vietnamese on Windows.
LEFT_OUT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG", "GIT_CONFIG_COUNT")
LEFT_OUT += ("PYTHONIOENCODING", "PYTHONUTF8")
GIT_ENV = {
    **{name: value for name, value in os.environ.items() if name not in LEFT_OUT},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Harness Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "Harness Fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
}
FAKE_KEYS = {
    "github": "ghp_" + "a1" * 18,
    "github_fine": "github_pat_" + "a1" * 20,
    "claude": "sk-ant-api03-" + "a1" * 14,
    "claude_login": "sk-ant-oat01-" + "a1" * 14,  # what Claude Code keeps after a login
    "codex_login": "eyJ" + "a1" * 10 + ".eyJ" + "a1" * 10 + ".a1",  # a signed token, as Codex keeps them
    "openai": "sk-proj-" + "a1" * 14,
    "openrouter": "sk-or-v1-" + "a1" * 14,
    "other_tools": "sk-" + "a1" * 20,
    "google": "AIza" + "a" * 35,
    "nvidia": "nvapi-" + "a1" * 14,
}
# Looks like a key, but is a name in the web page of a scikit-learn model, a placeholder, or a word.
NO_KEYS = "sk-toggleable__label-arrow sk-ant-<your key> sk-ant-... ask-anthropic-about-the-price-of-tokens eyJ.eyJ"
# The home folder of the account NAME as each system writes it. Three searches must know every form: check_push.py,
# check_review.py and SEC002 of the lint. Windows ignores upper and lower case; macOS and Linux do not.
HOMES = (
    r"C:\Users\NAME\x",
    r"C:\\Users\\NAME",  # in a program
    "c:/users/NAME/x",
    "/mnt/c/Users/NAME/x",  # WSL
    "/mnt/d/users/NAME",
    "/c/Users/NAME/x",  # Git Bash
    "/C/users/NAME",
    r"\\wsl.localhost\Ubuntu\home\NAME",  # WSL, seen from Windows
    r"\\WSL$\Ubuntu\home\NAME\x",
    "//wsl.localhost/Ubuntu/home/NAME/x",
    "/Users/NAME/x",  # macOS
    "/home/NAME/x",
    "/home//NAME/x",
)
# Web addresses, and folders of a project.
NO_HOMES = (
    "GET /users/NAME/x",
    "app/home/NAME/x.tsx",
    r"'app\\home\\NAME\\x.tsx'",
    r"'src\\Users\\NAME\\x.cs'",
    "https://x.vn/home/NAME/x",
    "https://x.vn/c/users/NAME",
)


def write_paths(forms: tuple[str, ...], *names: str) -> list[str]:
    """Return a short text for each of these forms with each of these names."""
    return [f"see {form.replace('NAME', name)}.\n" for name in names for form in forms]


def import_script(name: str) -> ModuleType:
    """Import a script of scripts/ or templates/ by its name, without an import statement below other code."""
    for folder in ("templates", "scripts"):
        path = str(ROOT / folder)
        if path not in sys.path:
            sys.path.insert(0, path)
    return importlib.import_module(name)


def run(*command: str, cwd: Path, **options: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=cwd, env=GIT_ENV, capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT, **options
    )


def run_git(cwd: Path, *args: str, **options: object) -> subprocess.CompletedProcess[str]:
    settings = ("core.hooksPath=" + os.devnull, "commit.gpgsign=false", "core.autocrlf=false", "core.protectNTFS=false")
    result = run(GIT, *(part for setting in settings for part in ("-c", setting)), *args, cwd=cwd, **options)
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {result.stderr}")
    return result


@functools.cache
def build_template() -> TemporaryDirectory[str]:
    """Create the first repository once per test process; a copy of the folder is much faster than new git commands."""
    folder = TemporaryDirectory(prefix="harness-template-")
    root = Path(folder.name)
    run_git(root, "init", "--quiet", "--initial-branch=main", "--template=")
    (root / "README.txt").write_text("fixture\n", encoding="utf-8")
    (root / "scripts").mkdir()
    shutil.copyfile(CHECK_GUARDRAILS, root / "scripts" / "check_guardrails.py")
    run_git(root, "add", "-A")
    run_git(root, "commit", "--quiet", "-m", "feat-1: fixture")
    return folder


class GitFixtureMixin:
    """Gives a test case its own repository: `self.root`, with `self.base` as the only commit of `main`."""

    env = GIT_ENV

    def init_git_fixture(self) -> None:
        if not GIT:
            if REQUIRE_TOOLS:
                self.fail("HARNESS_REQUIRE_TOOLS=1 requires Git on PATH")
            self.skipTest("Git is needed to run guardrail fixtures")
        self.temp = TemporaryDirectory(prefix="harness-guard-", ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        shutil.copytree(build_template().name, self.root)
        self.base = self.get_head()

    def git(self, *args: str, **options: object) -> subprocess.CompletedProcess[str]:
        return run_git(self.root, *args, **options)

    def get_head(self) -> str:
        return self.git("rev-parse", "HEAD").stdout.strip()

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")

    def commit(self, message: str = "feat-1: fixture") -> str:
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", message)
        return self.get_head()


class GateTestCase(GitFixtureMixin, unittest.TestCase):
    """A repository per test, and the gate run on it as a separate program."""

    maxDiff = None

    def setUp(self) -> None:
        self.init_git_fixture()

    def run_guard(self, *extra_args: str, base: str | None = None) -> subprocess.CompletedProcess[str]:
        return run(
            sys.executable,
            "-B",
            str(CHECK_GUARDRAILS),
            "--repo",
            str(self.root),
            "--base",
            base or self.base,
            *extra_args,
            cwd=self.root,
        )

    def get_findings(self, *extra_args: str, base: str | None = None) -> set[tuple[str, int, str]]:
        """Run the gate and return (path, line, code) of each finding; the exit code must agree with them."""
        result = self.run_guard(*extra_args, "--format", "json", base=base)
        self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
        findings = {(item["path"], item["line"], item["code"]) for item in json.loads(result.stdout)["findings"]}
        self.assertEqual(result.returncode, 1 if findings else 0)
        return findings
