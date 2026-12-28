"""The check before a push, with real pushes. "GitHub" is a folder here, never the real one."""

import functools
import shutil
import subprocess
import unicodedata
import unittest
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from harness_support import FAKE_KEYS, GIT_ENV, HOMES, NO_HOMES, NO_KEYS, ROOT, TIMEOUT, import_script, write_paths

TOOLS = ".agents/tools"
PUBLIC = "1+me@users.noreply.github.com"
PRIVATE = "me@home.example"
SETTINGS = r"""
public_parts = ["README.md", "docs/", "src"]
internal_parts = ["Docs/plans/", "/src/Notes"]
private_words = ['SƠN[\W_]{0,3}LÂM|sonlam', '(?-i:\bACME\b)']
"""
KEYS = {
    **FAKE_KEYS,
    "session": "0a1b2c3d-1234-4abc-8def-0123456789ab",
    "file": "-----BEGIN RSA PRIVATE " + "KEY-----",
}


def run_git(folder: Path, *args: str, email: str = PUBLIC, account: str = "thu") -> subprocess.CompletedProcess[str]:
    """Run Git as this account of the computer; who runs the tests makes no difference."""
    env = {**GIT_ENV, "GIT_CONFIG_GLOBAL": str(folder.parent / "gitconfig")}
    env |= {"GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_EMAIL": email}
    home = folder.parent / "home" / account if account else folder.anchor
    env |= dict.fromkeys(("HOME", "USERPROFILE"), str(home))
    command = ["git", "-c", "core.quotePath=false", "-c", "core.autocrlf=false", *args]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, encoding="utf-8", timeout=TIMEOUT)


@functools.cache
def build_pair() -> TemporaryDirectory[str]:
    """A repository with the hook, and a GitHub that holds its first commit, which has a private word in it."""
    folder = TemporaryDirectory(prefix="harness-push-", ignore_cleanup_errors=True)
    root = Path(folder.name)
    (root / "gitconfig").write_text(f"[user]\n\tname = Me\n\temail = {PRIVATE}\n", encoding="utf-8")
    work = root / "work"
    (work / TOOLS).mkdir(parents=True)
    (work / "docs").mkdir()
    (work / "README.md").write_text("read me\n", encoding="utf-8")
    (work / "docs/old.md").write_text("Sơn Lâm\n", encoding="utf-8")
    for command in (
        ("init", "--quiet", "--bare", "--initial-branch=main", "../github.git"),
        ("init", "--quiet", "--initial-branch=main", "--template="),
        ("remote", "add", "origin", "../github.git"),
        ("add", "README.md", "docs"),
        ("commit", "--quiet", "-m", "first, at Sơn Lâm"),
        ("push", "--quiet", "--set-upstream", "origin", "main"),
    ):
        done = run_git(work, *command)
        assert done.returncode == 0, done.stderr
    (work / ".git/info").mkdir(exist_ok=True)
    (work / ".git/info/exclude").write_text("/.agents/\n", encoding="utf-8")
    (work / ".git/hooks").mkdir(exist_ok=True)
    shutil.copy(ROOT / "templates/pre-push", work / ".git/hooks/pre-push")
    (work / ".git/hooks/pre-push").chmod(0o755)
    shutil.copy(ROOT / "templates/check_push.py", work / TOOLS)
    (work / TOOLS / "check_push.toml").write_text(SETTINGS, encoding="utf-8")
    return folder


class PushTests(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        temp = TemporaryDirectory(prefix="harness-push-", ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        shutil.copytree(build_pair().name, Path(temp.name) / "pair")
        self.work = Path(temp.name) / "pair/work"
        self.github = Path(temp.name) / "pair/github.git"

    def git(self, *args: str, folder: Path | None = None, **options: str) -> str:
        done = run_git(folder or self.work, *args, **options)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def commit(self, message: str, files: Mapping[str, str | bytes | None], folder: Path | None = None, **options: str):
        """Commit these files; None removes one."""
        for name, content in files.items():
            path = (folder or self.work) / name
            if content is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode() if isinstance(content, str) else content)
        self.git("add", "--all", folder=folder)
        self.git("commit", "--quiet", "-m", message, folder=folder, **options)

    def refuse(self, *args: str, folder: Path | None = None) -> set[str]:
        """Push, expect that GitHub stays as it is, and return the listed reasons."""
        before = self.git("for-each-ref", folder=self.github)
        done = run_git(folder or self.work, "push", *args)
        self.assertEqual(self.git("for-each-ref", folder=self.github), before, "something was pushed")
        self.assertNotEqual(done.returncode, 0)
        self.shown = done.stdout + done.stderr
        return {line.strip() for line in self.shown.splitlines() if line.startswith("  ")}

    def test_a_clean_push_goes_through(self):
        """GitHub holds a private word already; only what is new counts."""
        homes = "".join(write_paths(HOMES, "me", "You", "user.name", "your-name", "runner", "..."))
        homes += "".join(write_paths((*NO_HOMES, "/home/NAME"), "about", "12"))
        self.commit(
            "thêm số", {"docs/số.md": homes + NO_KEYS, "docs/old.md": "a guide\n", "src/a.py": "acme = 'sơn'\n"}
        )
        self.git("push")
        self.assertEqual(self.git("log", "-1", "--format=%s %ae", folder=self.github), f"thêm số {PUBLIC}\n")
        self.git("push")  # nothing new
        self.commit("more", {"src/b.py": "b = 1\n"})
        self.git("push", "../github.git", "main")  # the address instead of the name of the remote
        self.assertEqual(self.git("log", "-1", "--format=%s", folder=self.github), "more\n")
        # The machine of GitHub, an example, a word that web addresses hold too, and a container without a home folder.
        for account in ("runner", "me", "admin", ""):
            text = "".join(write_paths(NO_HOMES, account or "12"))
            self.commit(account or "none", {f"docs/{account}.md": f"{account}\n{homes}{text}"})  # as new text
            self.git("push", account=account)

    def test_what_came_from_github_does_not_count(self):
        other = self.work.parent / "other"
        self.git("clone", "--quiet", "github.git", "other", folder=self.work.parent)
        self.commit("on GitHub", {".github/ci.yml": "1\n", "src/ACME.py": "ACME\n"}, folder=other)
        self.git("push", "--quiet", folder=other)
        self.commit("here", {"src/b.py": "b = 1\n"})
        self.git("pull", "--quiet", "--no-rebase", "--no-edit")
        self.git("push")
        self.assertEqual(self.git("log", "-1", "--format=%p", folder=self.github).count(" "), 1, "not the merge")

    def test_each_private_thing_is_named(self):
        """One commit for each, and one push: the push names all of them."""
        decomposed = unicodedata.normalize("NFD", "sơn lâm")
        cases = (
            ("words", {"docs/a.md": "hot days at SonLam\n"}, "docs/a.md: private word 1"),
            ("ở Sơn Lâm\n\nmore", {"src/a.py": "1\n"}, 'commit "ở Sơn Lâm": private word 1'),
            ("rain\n\nfor ACME", {"src/b.py": "1\n"}, 'commit "rain": private word 2'),
            ("file name", {"src/ACME.py": "b = 1\n"}, "src/ACME.py: private word 2"),
            ("two lines", {"docs/b.md": "at Sơn\n# Lâm\n"}, "docs/b.md: private word 1"),
            ("PowerShell 5", {"docs/a.txt": "Sơn Lâm\n".encode("utf-16")}, "docs/a.txt: private word 1"),
            ("letters in two parts", {"docs/c.md": decomposed}, "docs/c.md: private word 1"),
            ("mail", {"src/c.py": f"m = '{PRIVATE}'\n"}, "src/c.py: e-mail address"),
            ("old Windows", {"docs/b.txt": "Yên\n".encode("cp1252")}, "docs/b.txt: not a text file, so"),
            ("no text", {"docs/a.nc": b"CDF\1\0\0"}, "docs/a.nc: not a text file, so"),
            ("new folder", {"data/rain.csv": "1\n"}, "data: not one of the public parts"),
            ("new file", {"số.csv": "1\n"}, "số.csv: not one of the public parts"),
            ("plan", {"docs/Plans": "a file, a link or a submodule\n"}, "Docs/plans: not one of the public parts"),
            ("note", {"src/notes/a.md": "1\n"}, "src/Notes: not one of the public parts"),
            *((name, {f"src/{name}.txt": key}, f"src/{name}.txt: key") for name, key in KEYS.items()),
        )
        for message, files, _ in cases:
            self.commit(message, files)
        found = {line.replace(" its content cannot be checked", "") for line in self.refuse()}
        self.assertEqual(found, {reason for _, _, reason in cases})

    def test_a_home_folder_is_found_in_every_form(self):
        """`me` alone is an example. Of the account that pushes, shorter forms are private too."""
        texts = write_paths(HOMES, "anna", "me.anna") + write_paths((r"%SystemDrive%\Users\NAME", "/home/NAME"), "thu")
        self.commit("homes", {f"docs/{number}.md": text for number, text in enumerate(texts)})
        self.assertEqual(self.refuse(), {f"docs/{number}.md: home folder" for number in range(len(texts))})

    def test_what_was_removed_again_still_counts(self):
        self.commit("with", {"docs/a.md": "ACME\n", "data/rain.csv": "1\n"})
        self.commit("without", {"docs/a.md": "a grid\n", "data/rain.csv": None})
        self.assertEqual(self.refuse(), {"docs/a.md: private word 2", "data: not one of the public parts"})

    def test_an_internal_part_that_was_added_by_force(self):
        self.git("add", "--force", ".agents")
        self.commit("tools", {})
        self.assertIn(".agents: not one of the public parts", self.refuse())

    def test_a_file_that_the_merge_itself_adds(self):
        self.git("switch", "--quiet", "--create", "side")
        self.commit("side", {"src/b.py": "b = 1\n"})
        self.git("switch", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "--no-commit", "side")
        self.commit("Merge side", {"data/rain.csv": "1\n"})
        self.assertEqual(self.refuse(), {"data: not one of the public parts"})

    def test_private_addresses(self):
        self.commit("mine", {"src/b.py": "b = 1\n"}, email=PRIVATE)
        self.commit("of another person", {"src/c.py": "c = 1\n"}, email="you@work.example")
        self.commit("of nobody", {"src/d.py": "d = 1\n"}, email="")
        self.git("tag", "--annotate", "v1", "-m", "first", email="third@work.example")
        names = ('commit "mine"', 'commit "of another person"', 'tag "first"')
        self.assertEqual(self.refuse("origin", "main", "v1"), {f"{name}: e-mail address" for name in names})

    def test_branches_and_tags(self):
        self.git("tag", "--annotate", "v1", "-m", "for ACME")
        self.assertEqual(self.refuse("origin", "v1"), {'tag "for ACME": private word 2'})
        self.git("switch", "--quiet", "--create", "side")
        self.commit("more", {"src/b.py": "b = 1\n"})
        self.git("push", "origin", "side")
        self.commit("again", {"src/c.py": "ACME\n"})
        self.assertEqual(self.refuse("origin", "main", "side"), {"src/c.py: private word 2"})
        self.assertEqual(self.refuse("origin", "main:refs/heads/ACME"), {"refs/heads/ACME: private word 2"})
        self.git("branch", "ACME", folder=self.github)
        self.git("push", "origin", "--delete", "side", "ACME")  # this is how such a name goes away
        self.assertEqual(self.git("branch", "--format=%(refname:short)", folder=self.github), "main\n")

    def test_a_submodule_that_git_is_told_not_to_mention(self):
        self.git("config", "diff.ignoreSubmodules", "all")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},customer")
        self.git("commit", "--quiet", "-m", "library")
        self.assertEqual(self.refuse(), {"customer: not one of the public parts"})

    def test_a_push_from_a_worktree(self):
        side = self.work.parent / "side"
        self.git("worktree", "add", "--quiet", "-b", "side", str(side))
        self.commit("more", {"src/b.py": "ACME\n"}, folder=side)
        self.assertEqual(self.refuse("origin", "side", folder=side), {"src/b.py: private word 2"})

    def test_the_way_out_is_named_and_works(self):
        self.commit("map", {"docs/map.png": b"\x89PNG\0"})
        self.refuse()
        self.assertIn("git push --no-verify", self.shown)
        self.git("push", "--no-verify")
        self.assertEqual(self.git("log", "-1", "--format=%s", folder=self.github), "map\n")

    def test_nothing_leaves_without_a_check_that_works(self):
        self.commit("more", {"src/b.py": "b = 1\n"})
        settings = self.work / TOOLS / "check_push.toml"
        for text, word in (
            (SETTINGS.replace("private_words", "private_word"), "private_word"),
            (SETTINGS.replace("public_parts", "# public_parts"), "public_parts"),
            (SETTINGS.replace("sonlam", "(sonlam"), "check_push.toml"),
            # Without brackets each letter would be an ending of its own, and an empty one is the end of every address.
            (SETTINGS + 'public_addresses = "@users.noreply.github.com"', "public_addresses"),
            (SETTINGS + 'public_addresses = ["@users.noreply.github.com", " "]', "public_addresses"),
            (SETTINGS.replace('["Docs/plans/", "/src/Notes"]', '"Docs/plans/"'), "internal_parts"),
            (SETTINGS.replace('"src"]', '"src", 1]'), "public_parts"),
            (SETTINGS + "[", "check_push.toml"),
            (None, "check_push.toml"),
        ):
            with self.subTest(word=word):
                settings.unlink() if text is None else settings.write_text(text, encoding="utf-8")
                self.refuse()
                self.assertIn(word, self.shown)
                self.assertNotIn("Traceback", self.shown)
        (self.work / TOOLS / "check_push.py").unlink()
        self.refuse()

    def test_a_setting_that_can_match_nothing_is_a_mistake(self):
        """It would let through what it was written for, and nobody would notice."""
        path = self.work / TOOLS / "check_push.toml"
        read = import_script("check_push").read_settings
        good = [
            "internal_parts = ['docs/plans', '/docs/plans/', 'docs/my plans', 'docs/.plans', 'src/a (1)']",
            "public_addresses = ['@users.noreply.github.com', '@example.org']",
            r"private_words = ['\bACME\b', 'a[*?]', '(?x) a  # b']",
        ]
        parts = (r"docs\plans", "./docs/plans", "docs/../plans", "docs//plans", " docs/plans", "docs/plans ", "/")
        parts += ("docs/plans/*", "docs/pla?s", "docs/[p]lans", "docs/", "SRC")  # the last two are public parts
        ends = (".com", "users.noreply.github.com", "me@example.org", "@", "@org", "@example.org ")
        bad = [f"internal_parts = ['{part}']" for part in parts] + [f"public_addresses = ['{end}']" for end in ends]
        bad += [r'private_words = ["\bACME\b"]']  # in double quotes, TOML reads \b as a backspace
        bad += ["internal_parts = 'notes'", "private_words = ['']"]
        for line in good + bad:
            path.write_text(f'public_parts = ["docs", "src", ".github"]\n{line}\n', encoding="utf-8")
            with self.subTest(line=line):
                if line in good:
                    read(path)
                else:
                    self.assertRaisesRegex(ValueError, line.partition(" ")[0], read, path)

    def test_accents_can_be_written_in_two_ways(self):
        folders = {"docs/Kế hoạch": "NFC", "docs/Dự toán": "NFD"}
        names = [unicodedata.normalize(form, f"{folder}/a.md") for folder, form in folders.items()]
        self.commit("plans", {name: f"{len(name)}: at Sơn Lâm\n" for name in names})
        expected = {f"{folder}: not one of the public parts" for folder in folders}
        expected |= {f"{name}: private word 1" for name in names}
        for form in ("NFC", "NFD"):
            settings = unicodedata.normalize(form, SETTINGS.replace('"Docs/plans/"', '", "'.join(folders).join('""')))
            (self.work / TOOLS / "check_push.toml").write_text(settings, encoding="utf-8")
            with self.subTest(settings=form):
                self.assertEqual(self.refuse(), expected)

    def test_the_sample_settings_can_be_read(self):
        check_push = import_script("check_push")
        settings = check_push.read_settings(ROOT / "templates/check_push.toml")
        self.assertIn("README.md", settings.public_parts)
        self.assertEqual(settings.public_addresses, ["@users.noreply.github.com"])


class HookTests(unittest.TestCase):
    def test_the_hook_can_run_on_linux(self):
        text = (ROOT / "templates/pre-push").read_bytes()
        self.assertTrue(text.startswith(b"#!/bin/sh\n"))
        self.assertNotIn(b"\r", text)


if __name__ == "__main__":
    unittest.main()
