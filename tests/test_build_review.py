"""The folder for a reviewer: every change is in it, nothing in it is empty by accident, no part is too long to read."""

import sys
import unittest
from pathlib import Path

from harness_support import ROOT, GitFixtureMixin, import_script, run, run_git

build_review = import_script("build_review")


class BuildReviewTests(GitFixtureMixin, unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self.init_git_fixture()
        self.write("src/a.py", "".join(f"a{n} = {n}\n" for n in range(60)))
        self.write("src/old.py", "old = 1\n")
        self.write("src/caller.py", "import a\n")
        self.git("add", "-A")
        self.base = self.commit("t-1: before")
        self.out = self.root.parent / "review"

    def build(self, *args: str, base: str = "main") -> tuple[int, str]:
        script = str(ROOT / "templates/build_review.py")
        result = run(sys.executable, "-B", script, str(self.out), "--base", base, *args, cwd=self.root)
        return result.returncode, result.stdout + result.stderr

    def change_everything(self) -> str:
        self.git("switch", "--quiet", "-c", "t-1")
        text = (self.root / "src/a.py").read_text(encoding="utf-8")
        self.write("src/a.py", text.replace("a1 = 1\n", "a1 = 'một'\n").replace("a50 = 50\n", ""))
        self.write("docs/số liệu.md", "# Số liệu\n")
        self.write("src/big.py", "".join(f"value_{n} = '{'x' * 60}'\n" for n in range(1200)))
        self.write("src/__init__.py", "")
        (self.root / "src/map.png").write_bytes(b"\x89PNG\0\1")
        (self.root / "src/old.py").unlink()
        return self.commit("t-1: change")

    def test_every_change_is_in_the_folder(self):
        head = self.change_everything()
        self.write(".agents/tasks/t-1.md", "task_id: t-1\n")  # an internal note that Git does not hold here
        code, output = self.build("--also", "src/caller.py", "--also", ".agents/tasks/t-1.md")
        self.assertEqual(code, 0, output)

        parts = sorted((self.out / "diff").iterdir())
        self.assertGreater(len(parts), 2)
        self.assertLessEqual(max(part.stat().st_size for part in parts), 30_000)
        whole = run("git", "-c", "core.quotePath=false", "diff", "--no-renames", "main", head, cwd=self.root).stdout
        self.assertEqual("".join(part.read_text(encoding="utf-8") for part in parts), whole)

        files = self.out / "files"
        names = {path.relative_to(files).as_posix() for path in files.rglob("*") if path.is_file()}
        copied = {"src/a.py", "src/big.py", "src/caller.py", "docs/số liệu.md", ".agents/tasks/t-1.md"}
        self.assertEqual(names, copied)
        for name in copied:
            self.assertEqual((self.out / "files" / name).read_bytes(), (self.root / name).read_bytes(), name)

        version = (self.out / "VERSION.txt").read_text(encoding="utf-8")
        self.assertIn(f"Đối tượng: HEAD {head}", version)
        self.assertIn(self.base, version)
        for line in ("src/old.py: deleted", "src/map.png: not a text file, 6 bytes", "src/__init__.py: empty"):
            self.assertIn(line, version)
        self.assertIn(f"01.diff: {parts[0].stat().st_size} bytes, docs/số liệu.md, src/__init__.py, src/a.py", version)
        for part in parts[1:-1]:
            self.assertIn(f"{part.name}: {part.stat().st_size} bytes, src/big.py (goes on)\n", version)
        self.assertRegex(version, rf"{parts[-1].name}: \d+ bytes, src/big.py \(goes on\), src/map.png, src/old.py\n")

    def test_what_cannot_be_reviewed_stops_it(self):
        code, output = self.build()
        self.assertEqual((code, self.out.exists()), (2, False), output)
        self.assertIn("nothing changed", output)

        self.change_everything()
        self.write("empty.txt", "")
        for args, word in (
            (("--also", "src/no_such.py"), "src/no_such.py"),
            (("--also", "empty.txt"), "empty.txt"),
            (("--also", "src/__init__.py"), "src/__init__.py"),
            (("--also", (self.root / "src/caller.py").as_posix()), "src/caller.py"),
            (("--also", "../repo/src/caller.py"), "../repo/src/caller.py"),
            (("--head", "no-such-branch"), "no-such-branch"),
        ):
            with self.subTest(args=args):
                code, output = self.build(*args)
                self.assertEqual((code, self.out.exists()), (2, False), output)
                self.assertIn(word, output)

        self.out.mkdir()
        (self.out / "BRIEF.md").write_text("from the last round\n", encoding="utf-8")
        code, output = self.build()
        self.assertEqual(code, 2, "files of another round would mix with these")
        self.assertEqual([path.name for path in self.out.iterdir()], ["BRIEF.md"])

    def test_a_file_beside_the_change_is_the_one_of_the_reviewed_commit(self):
        self.change_everything()
        self.write("src/caller.py", "edited later, not committed\n")
        code, output = self.build("--also", str(Path("src/caller.py")))  # with a backslash on Windows
        self.assertEqual(code, 0, output)
        self.assertEqual((self.out / "files/src/caller.py").read_text(encoding="utf-8"), "import a\n")

    def test_what_has_no_text_of_its_own_is_named(self):
        self.git("switch", "--quiet", "-c", "t-1")
        self.write(".gitmodules", '[submodule "lib"]\n\tpath = lib\n\turl = ./lib\n\tignore = all\n')
        self.write("src/a b/c.py", "c = 1\n")
        self.commit("t-1: change")
        target = self.git("hash-object", "-w", "--stdin", input="a.py").stdout.strip()
        for entry in (f"160000,{self.base},lib", f"120000,{target},src/link.py"):
            self.git("update-index", "--add", "--cacheinfo", entry)
        self.git("commit", "--quiet", "-m", "t-1: submodule and link")
        code, output = self.build()
        self.assertEqual(code, 0, output)
        version = (self.out / "VERSION.txt").read_text(encoding="utf-8")
        self.assertRegex(version, r"01.diff: \d+ bytes, .gitmodules, lib, src/a b/c.py, src/link.py\n")
        for line in ("lib: a submodule", "src/link.py: a symbolic link", "src/a b/c.py: 6 bytes"):
            self.assertIn(f"\n  {line}\n", version)

    def test_from_a_folder_below_the_root(self):
        self.change_everything()
        self.write(".agents/tasks/t-1.md", "task_id: t-1\n")
        self.git("config", "diff.relative", "true")
        self.root /= "src"
        self.out = Path("../../review")
        code, output = self.build("--also", ".agents/tasks/t-1.md")
        self.assertEqual(code, 0, output)
        self.assertIn("docs/số liệu.md", (self.root / self.out / "VERSION.txt").read_text(encoding="utf-8"))

    def test_the_notes_of_two_repositories(self):
        """In a worktree of a public repository lies only the log; the brief is committed in .git/internal."""
        brief, log = ".agents/tasks/t-1.md", ".agents/log/t-1.md"
        self.write(".git/info/exclude", ".agents/\n")
        self.write(brief, "task_id: t-1\n")
        internal = ("--git-dir=" + str(self.root / ".git/internal"), "--work-tree=" + str(self.root))
        run_git(self.root, "init", "--quiet", "--bare", str(self.root / ".git/internal"))
        run_git(self.root, *internal, "add", "--force", brief)
        run_git(self.root, *internal, "commit", "--quiet", "-m", "t-1: brief")
        self.write(brief, "task_id: t-1, edited later\n")
        self.git("worktree", "add", "--quiet", "-b", "t-1", "../wt")

        self.root = self.root.parent / "wt"
        self.write("src/caller.py", "import a, b\n")
        self.commit("t-1: change")
        self.write(log, "# t-1\n")
        code, output = self.build("--also", brief, "--also", log)
        self.assertEqual(code, 0, output)
        self.assertEqual((self.out / "files" / brief).read_text(encoding="utf-8"), "task_id: t-1\n")
        self.assertEqual((self.out / "files" / log).read_text(encoding="utf-8"), "# t-1\n")
        version = (self.out / "VERSION.txt").read_text(encoding="utf-8")
        self.assertRegex(version, rf"(?m)^  {brief}: \d+ bytes, from .git/internal,")
        self.assertRegex(version, rf"(?m)^  {log}: \d+ bytes, from the folder,")
        self.assertRegex(version, r"(?m)^  src/caller.py: \d+ bytes$")
        self.out = self.out.with_name("review-2")
        code, output = self.build("--also", ".agents/tasks/t-2.md")
        self.assertEqual(code, 2, output)
        self.assertIn(".agents/tasks/t-2.md", output)

    def test_only_the_changes_of_the_branch_count(self):
        head = self.change_everything()
        self.git("switch", "--quiet", "main")
        self.write("src/later.py", "later = 1\n")
        self.commit("t-2: on main, after the branch began")
        code, output = self.build("--head", head)
        self.assertEqual(code, 0, output)
        self.assertNotIn("later.py", (self.out / "VERSION.txt").read_text(encoding="utf-8"))


class SplitTests(unittest.TestCase):
    def test_the_name_in_a_diff_header(self):
        for header, name in (
            (b"diff --git a/x b/y.py b/x b/y.py", "x b/y.py"),
            (b'diff --git "a/we\\"ird.py" "b/we\\"ird.py"', 'we\\"ird.py'),  # Git quotes such a name
            ("diff --git a/số.py b/số.py".encode(), "số.py"),
        ):
            self.assertEqual(build_review.read_name(header), name)

    def test_a_cut_comes_between_files_then_hunks_then_lines(self):
        line = b"+" + b"x" * 99 + b"\n"
        first = b"diff --git a/a b/a\n@@ -1 +1,20 @@\n" + line * 20
        second = b"diff --git a/b b/b\n@@ -1 +1,20 @@\n" + line * 20 + b"@@ -90 +110,20 @@\n" + line * 20
        third = b"diff --git a/c b/c\n@@ -1 +1,50 @@\n" + line * 50
        whole = first + second + third
        parts = build_review.split_diff(whole, limit=3000)
        self.assertEqual(b"".join(parts), whole)
        self.assertEqual(parts[0], first)
        self.assertTrue(parts[2].startswith(b"@@ -90 "), parts[2][:30])
        self.assertTrue(all(len(part) <= 3000 for part in parts))
        self.assertTrue(all(part.endswith(b"\n") for part in parts))
        self.assertEqual(build_review.split_diff(whole, limit=len(whole)), [whole])


if __name__ == "__main__":
    unittest.main()
