"""Which two states the gate compares, and which copy of the task brief it believes."""

import json
import unittest

from harness_support import GateTestCase, run_git

BRIEF = ".agents/tasks/t-1.md"
LOG = ".agents/log/t-1.md"
NOQA = "# no" + "qa"


def make_brief(*files: str) -> str:
    return f"# Task\nfiles_allowed: {', '.join(files)}\n"


class ComparedStatesTests(GateTestCase):
    def test_nothing_to_compare_is_an_error(self):
        same = self.run_guard(base="main")
        self.assertEqual(same.returncode, 2, same.stdout)
        self.assertIn("Nothing to compare", same.stderr)
        self.assertIn("before the merge", same.stderr)

        self.git("switch", "--quiet", "-c", "feat")
        self.write("src/app.py", "x = 1\n")
        self.commit()
        first = self.run_guard(base="main")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.git("switch", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "-m", "Merge feat", "feat")
        merged = self.run_guard("--head", "feat", base="main")
        self.assertEqual(merged.returncode, 2, "the branch is already part of main, so its diff is empty")
        self.assertEqual(self.run_guard(base=self.base).returncode, 0)

    def test_the_result_names_what_was_compared(self):
        self.write("src/app.py", "x = 1\n")
        self.write("src/more.py", "y = 1\n")
        head = self.commit()
        result = self.run_guard()
        self.assertTrue(result.stdout.startswith("Guardrail check: 0 violations"), result.stdout)
        self.assertIn(f"{self.base[:7]}..{head[:7]}", result.stdout)
        self.assertIn("2 changed files", result.stdout)
        report = json.loads(self.run_guard("--format", "json").stdout)
        self.assertEqual((report["base"], report["head"], report["changed_files"]), (self.base, head, 2))

    def test_a_wrong_name_is_named(self):
        self.write("src/app.py", "x = 1\n")
        self.commit()
        for args, base, name in ((("--head", "feat-typo"), "main", "feat-typo"), ((), "mian", "mian")):
            result = self.run_guard(*args, base=base)
            self.assertEqual(result.returncode, 2)
            self.assertIn(repr(name), result.stderr)
            report = json.loads(self.run_guard(*args, "--format", "json", base=base).stdout)
            self.assertIn(repr(name), report["error"])
        self.git("switch", "--quiet", "--orphan", "other")
        self.write("src/app.py", "x = 1\n")
        self.commit()
        unrelated = self.run_guard(base="main")
        self.assertEqual(unrelated.returncode, 2)
        self.assertIn("no common commit", unrelated.stderr)

    def test_an_empty_shell_variable_does_not_switch_a_check_off(self):
        self.write("src/app.py", "x = 1\n")
        self.commit("no prefix")
        for flag in ("--base", "--head", "--brief", "--files-allowed", "--commit-prefix"):
            for value in ("", " "):
                with self.subTest(flag=flag, value=value):
                    result = self.run_guard(flag, value)
                    self.assertEqual(result.returncode, 2, result.stdout)
                    self.assertIn(f"argument {flag}: ", result.stderr)

    def test_uncommitted_work_is_mentioned_refused_or_checked(self):
        self.write("src/app.py", "x = 1\n")
        head = self.commit()
        clean = self.run_guard("--require-clean")
        self.assertEqual((clean.returncode, "Not checked" in clean.stdout), (0, False), clean.stderr)

        self.git("config", "status.showUntrackedFiles", "no")  # a personal setting that hides new files
        self.write("src/new.py", f"import os  {NOQA}\n")
        plain = self.run_guard()
        self.assertEqual(plain.returncode, 0)
        self.assertIn("Not checked: 1 uncommitted change.", plain.stdout)
        refused = self.run_guard("--require-clean")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("src/new.py", refused.stderr)

        self.write("src/app.py", f"import sys  {NOQA}\n")
        self.git("add", "src/app.py")
        before = (self.git("status", "--porcelain", "-uall").stdout, self.git("ls-files", "--stage").stdout)
        expected = {("src/app.py", 1, "GUARD001"), ("src/new.py", 1, "GUARD001")}
        self.assertEqual(self.get_findings("--worktree", "--commit-prefix", "feat-1:"), expected)
        self.assertEqual(self.get_findings("--worktree", base=head), expected)
        after = (self.git("status", "--porcelain", "-uall").stdout, self.git("ls-files", "--stage").stdout)
        self.assertEqual(before, after)
        self.assertEqual(self.get_head(), head)

        self.git("commit", "--quiet", "-m", "more", "src/app.py")
        self.write("src/app.py", f"import re  {NOQA}\n")
        for flag in ("assume-unchanged", "skip-worktree"):  # Git is told not to look at the file
            self.git("update-index", f"--{flag}", "src/app.py")
            self.assertEqual(self.get_findings("--worktree", base="HEAD"), expected, flag)
            self.git("update-index", f"--no-{flag}", "src/app.py")

        self.write("src/new.py", "y = 1\n")
        self.write("src/app.py", "x = 2\n")
        self.assertEqual(self.get_findings("--worktree"), set())

    def test_worktree_without_changes_is_the_same_as_head(self):
        self.assertEqual(self.run_guard("--worktree", base="main").returncode, 2)
        self.write("src/app.py", "x = 1\n")
        head = self.commit()
        self.assertEqual(json.loads(self.run_guard("--worktree", "--format", "json").stdout)["head"], head)
        self.assertEqual(self.run_guard("--worktree", "--head", "main").returncode, 2)
        self.assertEqual(self.run_guard("--worktree", "--require-clean").returncode, 2)

    def test_the_same_files_have_the_same_number(self):
        """So a second run shows whether the folder still holds what the reviewer read."""
        self.git("commit", "--quiet", "--amend", "--no-edit", "--date=2001-02-03T04:05:06Z")
        self.write("src/app.py", "x = 1\n")
        number = json.loads(self.run_guard("--worktree", "--format", "json", base="main").stdout)["head"]
        self.assertEqual(self.git("show", "-s", "--format=%at %ct", number).stdout.strip(), "981173106 981173106")

    def test_merge_commits_need_no_prefix(self):
        self.git("switch", "--quiet", "-c", "feat")
        self.write("src/app.py", "x = 1\n")
        self.commit("feat-1: work")
        self.git("switch", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "-m", "Merge branch 'feat'", "feat")
        self.assertEqual(self.get_findings("--commit-prefix", "feat-1:"), set())
        self.write("src/app.py", "x = 2\n")
        self.commit("quick fix")
        self.assertEqual(self.get_findings("--commit-prefix", "feat-1:"), {(".git", 1, "GUARD005")})


class BriefTests(GateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(BRIEF, make_brief("src/a.py"))
        self.base = self.commit("t-1: brief")
        self.git("switch", "--quiet", "-c", "feat")
        self.write("src/a.py", "x = 1\n")
        self.write(LOG, "# log\n")

    def check_scope(self, *outside: str, flag: str = "--brief") -> None:
        self.assertEqual(self.get_findings(flag, BRIEF, base="main"), {(path, 1, "GUARD004") for path in outside})

    def test_the_brief_as_assigned_decides(self):
        self.commit("t-1: work")
        self.check_scope()
        self.check_scope(flag="--files-allowed")  # the way older documents call it

        self.write("src/other.py", "y = 1\n")
        self.commit("t-1: one file too many")
        self.write(BRIEF, make_brief("src/a.py", "src/other.py", BRIEF))
        self.check_scope("src/other.py")
        self.check_scope("src/other.py", flag="--files-allowed")
        self.commit("t-1: brief widened by the worker")
        self.check_scope("src/other.py", BRIEF)
        self.assertIn(f"{BRIEF} at {self.base[:7]}", self.run_guard("--brief", BRIEF, base="main").stderr)

        self.git("switch", "--quiet", "main")  # the coordinator widens it where the task was assigned
        self.write(BRIEF, make_brief("src/a.py", "src/other.py", BRIEF))
        self.commit("t-1: wider brief")
        self.git("switch", "--quiet", "feat")
        self.check_scope()

    def test_the_log_has_the_name_of_the_brief(self):
        """Many real briefs have no `task_id:`; the gate then refused the log that every worker has to write."""
        self.write(".agents/log/t-2.md", "# log of another task\n")
        self.commit("t-1: work")
        self.check_scope(".agents/log/t-2.md")

    def test_a_brief_that_was_never_committed_is_an_error(self):
        self.commit("t-1: work")
        self.write(".agents/tasks/t-2.md", make_brief("src/a.py", LOG))
        for flag in ("--brief", "--files-allowed"):
            result = self.run_guard(flag, ".agents/tasks/t-2.md", base="main")
            self.assertEqual(result.returncode, 2)
            self.assertIn(".agents/tasks/t-2.md is not committed", result.stderr)
        self.commit("t-2: brief committed on the branch only")
        self.assertEqual(self.run_guard("--brief", ".agents/tasks/t-2.md", base="main").returncode, 2)

    def test_a_list_typed_by_hand(self):
        self.write("README.md", "# Title\n")
        self.commit("t-1: work")
        self.assertEqual(self.get_findings("--files-allowed", f"./src/a.py, {LOG},README.md"), set())
        self.assertEqual(
            self.get_findings("--files-allowed", "README.md"), {("src/a.py", 1, "GUARD004"), (LOG, 1, "GUARD004")}
        )
        absolute = str(self.root / BRIEF)
        for args in (
            ("--files-allowed", absolute),
            ("--brief", absolute),
            ("--brief", BRIEF, "--files-allowed", "src/a.py"),
        ):
            self.assertEqual(self.run_guard(*args).returncode, 2, args)

    def test_a_brief_without_files_allows_nothing_and_says_so(self):
        self.commit("t-1: work")
        self.git("switch", "--quiet", "main")
        self.write(BRIEF, "# Task\ntask_id: t-1\n")
        self.commit("t-1: brief without files")
        result = self.run_guard("--brief", BRIEF, "--head", "feat", base="main")
        self.assertEqual(result.returncode, 2)
        self.assertIn("files_allowed", result.stderr)

    def test_a_brief_for_a_task_that_writes_only_its_log(self):
        self.git("switch", "--quiet", "main")
        self.write(BRIEF, make_brief("None"))
        self.commit("t-1: brief of a survey")
        self.git("switch", "--quiet", "-c", "survey")
        self.write(".agents/log/t-1.md", "# t-1\n")
        self.commit("t-1: log")
        self.assertEqual(self.get_findings("--brief", BRIEF, base="main"), set())
        self.write("None", "not the name of a file\n")
        self.commit("t-1: a file")
        self.assertEqual(self.get_findings("--brief", BRIEF, base="main"), {("None", 1, "GUARD004")})

    def test_the_brief_of_a_second_repository(self):
        """Two repositories in one folder: the public one has no .agents/, the internal one lives in .git/internal."""
        internal = ("--git-dir=" + str(self.root / ".git" / "internal"), "--work-tree=" + str(self.root))
        self.git("switch", "--quiet", "main")
        self.git("rm", "--quiet", "-r", ".agents")
        self.write(".git/info/exclude", ".agents/\n")
        self.commit("no internal files")
        self.git("switch", "--quiet", "-c", "public-feat")
        self.write(BRIEF, make_brief("src/a.py"))
        run_git(self.root, "init", "--quiet", "--bare", str(self.root / ".git" / "internal"))
        run_git(self.root, *internal, "add", "--force", BRIEF)
        self.write("src/a.py", "x = 2\n")
        self.commit("t-1: work")
        unborn = self.run_guard("--brief", BRIEF, base="main")
        self.assertEqual(unborn.returncode, 2, "nothing is committed in the internal repository yet")
        run_git(self.root, *internal, "commit", "--quiet", "-m", "t-1: brief")

        self.write(BRIEF, make_brief("src/a.py", "src/other.py"))
        self.check_scope()
        self.write("src/other.py", "y = 1\n")
        self.commit("t-1: one file too many")
        self.check_scope("src/other.py")
        self.assertIn("internal repository", self.run_guard("--brief", BRIEF, base="main").stderr)

        # The user commits personally. Git ignores all of .agents/, and with it the review of the last round.
        self.write(".agents/reviews/t-1-1.md", "verdict: FAIL\n")
        self.write("src/third.py", "z = 1\n")
        expected = {("src/other.py", 1, "GUARD004"), ("src/third.py", 1, "GUARD004")}
        self.assertEqual(self.get_findings("--worktree", "--brief", BRIEF, base="main"), expected)

        # Added with --force, an internal file is a part of the next commit. One that is gone again is not.
        published, gone, folder = ".agents/memory/published/số 1.md", ".agents/log/gone.md", ".agents/log/folder"
        for name in (published, gone, folder):
            self.write(name, "- D-001\n")
        self.git("add", "--force", published, gone, folder)
        for name in (gone, folder):
            (self.root / name).unlink()
        self.write(f"{folder}/a.md", "a folder took the place of the file\n")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.get_head()},.agents/sub")
        (self.root / ".agents/sub").mkdir()
        expected |= {(published, 1, "GUARD003"), (published, 1, "GUARD004")}
        expected |= {(".agents/sub", 1, "GUARD002"), (".agents/sub", 1, "GUARD004")}
        for flags in ((), ("--repo", str(self.root / "src"))):
            with self.subTest(flags=flags):
                self.assertEqual(self.get_findings("--worktree", "--brief", BRIEF, *flags, base="main"), expected)
        self.git("rm", "--quiet", "--cached", published, gone, folder, ".agents/sub")

        tree = self.root / "wt"  # a linked worktree shares the internal repository of the main folder
        self.git("worktree", "add", "--quiet", str(tree), "public-feat~1", "--detach")
        result = self.run_guard("--repo", str(tree), "--brief", BRIEF, base="main")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_what_the_reviewer_wrote_is_not_the_work(self):
        """The user commits personally: after a failed round the review lies in the same folder as the work."""
        self.write(".agents/reviews/t-1-1.md", "verdict: FAIL\n")
        self.write(".agents/memory/inbox/t-1-agy.md", "# Proposal\n")
        result = self.run_guard("--worktree", "--brief", BRIEF, base="main")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 changed files", result.stdout)
        left_out = "Not checked: 2 uncommitted changes in .agents/reviews/ and .agents/memory/inbox/"
        self.assertIn(left_out, result.stdout)

        published = ".agents/memory/published/decisions.md"
        self.write(published, "- D-001\n")
        self.write(BRIEF, make_brief("src/a.py", published))
        expected = {(published, 1, "GUARD003"), (published, 1, "GUARD004"), (BRIEF, 1, "GUARD004")}
        self.assertEqual(self.get_findings("--worktree", "--brief", BRIEF, base="main"), expected)

        self.commit("t-1: a worker who adds a review")
        review = (".agents/reviews/t-1-1.md", 1, "GUARD004")
        self.assertIn(review, self.get_findings("--brief", BRIEF, base="main"))
        self.assertIn(review, self.get_findings("--worktree", "--brief", BRIEF, base="main"))

    def test_the_review_of_the_last_round(self):
        """`agm` wants the review committed on the branch, so in round 2 it is a part of the change."""
        review, proposal, code = ".agents/reviews/t-1-1.md", ".agents/memory/inbox/t-1-agy.md", "src/other.py"
        for name in (review, proposal, code):
            self.write(name, "x = 1\n")
        self.commit("t-1: review")
        result = self.run_guard("--brief", BRIEF, base="main")
        self.assertIn(f"--allow-review {review}\n", result.stderr)
        self.assertIn(f"--allow-review {proposal}\n", result.stderr)
        self.assertNotIn(f"--allow-review {code}", result.stderr)

        known = ("--brief", BRIEF, "--allow-review", review)
        self.assertEqual(self.get_findings(*known, base="main"), {(proposal, 1, "GUARD004"), (code, 1, "GUARD004")})
        self.assertEqual(self.get_findings(*known, "--allow-review", proposal, base="main"), {(code, 1, "GUARD004")})
        refused = self.run_guard(*known, "--allow-review", code, base="main")
        self.assertEqual(refused.returncode, 2)
        self.assertIn(code, refused.stderr)

    def test_a_submodule_cannot_hide_from_the_scope(self):
        self.write(".gitmodules", '[submodule "lib"]\n\tpath = lib\n\turl = ./lib\n\tignore = all\n')
        self.commit("t-1: work")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},lib")
        self.git("commit", "--quiet", "-m", "t-1: submodule")
        expected = {(".gitmodules", 1, "GUARD004"), ("lib", 1, "GUARD004")}
        self.assertEqual(self.get_findings("--brief", BRIEF, "--allow-config-change", "lib", base="main"), expected)
        refused = self.run_guard("--require-clean", base="main")
        self.assertEqual(refused.returncode, 2, "its folder is gone, which `git status` alone would not say")
        self.assertIn(" lib", refused.stderr)


if __name__ == "__main__":
    unittest.main()
