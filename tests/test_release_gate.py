"""The release gate passes only when every step passed, says what it did not check, and never pushes."""

import functools
import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from harness_support import ROOT, GitFixtureMixin, build_template, import_script, run, run_git

CHECK = "git --version"
BRIEF = """task_id: t-1
owner: worker-fast
tier: nhanh
snc: 0/0/0
phase: mechanical
work_type: mechanical
ponytail: compact
skills:
skill_refs: none
files_allowed: src/a.py
goal: Add a.
out_of_scope: Everything else.
verify: python src/a.py
"""
REVIEW = "# t-1-1\n\nsha: {}\nverdict: PASS\n"
HANDOFF = "# Handoff\n\n2026-12-26: main = {}.\n"
HOOK = '#!/bin/sh\necho "$@" > .git/hook-got.txt\ncat >> .git/hook-got.txt\nexit {}\n'
STEPS = {"remote", "guardrails", "pre-push", "reviews", "notes", CHECK}


@functools.cache
def build_release() -> TemporaryDirectory[str]:
    """One reviewed task that is ready to be pushed. "GitHub" is the folder github.git, never the real one."""
    folder = TemporaryDirectory(prefix="harness-release-", ignore_cleanup_errors=True)
    root = Path(folder.name) / "repo"
    shutil.copytree(build_template().name, root)
    run_git(Path(folder.name), "init", "--quiet", "--bare", "--initial-branch=main", "github.git")
    run_git(root, "remote", "add", "origin", "../github.git")
    run_git(root, "push", "--quiet", "origin", "main")
    for name, text in ((".agents/tasks/t-1.md", BRIEF), ("src/a.py", "a = 1\n")):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="")
        run_git(root, "add", "-A")
        run_git(root, "commit", "--quiet", "-m", f"t-1: {name}")
    head = run_git(root, "rev-parse", "HEAD").stdout.strip()
    for name, text in (
        (".agents/reviews/t-1-1.md", REVIEW.format(head)),
        (".agents/log/t-1.md", "# t-1\n\nskills_applied: none\n"),
        (".agents/memory/HANDOFF.md", HANDOFF.format(head)),
    ):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="")
    run_git(root, "add", "-A")
    run_git(root, "commit", "--quiet", "-m", "t-1: review, log and handoff")
    hook = root / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(HOOK.format(0), encoding="utf-8", newline="")
    hook.chmod(0o755)
    return folder


class ReleaseGateTests(GitFixtureMixin, unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self.start()

    def start(self) -> None:
        """Give the test a fresh copy, so that one test can try several defects."""
        self.temp = TemporaryDirectory(prefix="harness-guard-", ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        shutil.copytree(build_release().name, Path(self.temp.name) / "both")
        self.root = Path(self.temp.name) / "both/repo"
        self.github = self.root.parent / "github.git"

    def write_and_commit(self, name: str, text: str, message: str = "t-1: more") -> str:
        self.write(name, text)
        return self.commit(message)

    def release(self, *args: str, check: str = CHECK) -> tuple[int, dict[str, str], str]:
        """Return the exit code, the outcome of each step, and the whole output; the last line is the last of stdout."""
        before = run_git(self.github, "for-each-ref").stdout
        script = str(ROOT / "templates/release_gate.py")
        result = run(sys.executable, "-B", script, "--check", check, *args, cwd=self.root)
        self.assertEqual(run_git(self.github, "for-each-ref").stdout, before, "the gate must never push")
        output = result.stderr + result.stdout
        steps = {}
        for line in output.splitlines():
            for outcome in ("PASS", "FAIL", "NOT CHECKED"):
                if line.startswith(outcome + " "):
                    steps[line.removeprefix(outcome + " ").partition(": ")[0]] = outcome
        return result.returncode, steps, output

    def assert_only(self, failing: str, word: str, *args: str) -> None:
        """Exactly this step fails, the output says why, and the last line tells it again."""
        code, steps, output = self.release(*args)
        self.assertEqual(steps, {name: "FAIL" if name == failing else "PASS" for name in STEPS}, output)
        self.assertEqual(code, 1, output)
        self.assertIn(word, output)
        self.assertRegex(output.splitlines()[-1], rf"^Release gate: FAILED at \w{{7}}: {failing}\. Do not push\.$")

    def test_a_reviewed_task_passes(self):
        head = self.get_head()
        code, steps, output = self.release()
        self.assertEqual(steps, dict.fromkeys(STEPS, "PASS"), output)
        self.assertEqual(code, 0)
        self.assertEqual(output.splitlines()[-1], f"Release gate: PASSED at {head[:7]}.")
        base = self.git("rev-parse", "origin/main").stdout.strip()
        got = (self.root / ".git/hook-got.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(got, ["origin ../github.git", f"refs/heads/main {head} refs/heads/main {base}"])
        (self.root / "src").joinpath("deep").mkdir()
        self.root /= "src/deep"
        self.assertEqual(self.release()[0], 0, "from a folder below the root")

    def test_what_was_not_committed(self):
        self.write("src/b.py", "b = 1\n")
        self.assert_only("guardrails", "uncommitted")

    def test_a_hook_that_refuses(self):
        self.write(".git/hooks/pre-push", HOOK.format(1))
        self.assert_only("pre-push", "exit code 1")

    def test_notes_that_break_a_rule(self):
        for name, text, word in (
            (".agents/tasks/t-1.md", BRIEF.replace("tier: nhanh", "tier: mạnh"), "t-1.md"),
            (".agents/log/t-1.md", "friction: made-up-name\n", "made-up-name"),
            (".agents/memory/HANDOFF.md", "2026-12-26: all is well\n", "HANDOFF.md"),
        ):
            with self.subTest(name=name):
                self.start()
                self.write_and_commit(name, text)
                self.assert_only("notes", word)
        self.git("rm", "--quiet", ".agents/memory/HANDOFF.md")
        self.commit("t-1: no handoff")
        self.assert_only("notes", "there is no .agents/memory/HANDOFF.md")

    def test_a_review_that_does_not_count(self):
        passed = REVIEW.format(self.git("rev-parse", "HEAD~1").stdout.strip())
        blocker = "- Blocker: `src/a.py:1` is wrong.\n"
        for name, text, word in (
            ("t-1-2.md", passed.replace("PASS", "CHƯA ĐẠT") + blocker + "  class: spec\n", "CHƯA ĐẠT"),
            ("t-1-1.md", passed + blocker, "class"),
        ):
            with self.subTest(name=name):
                self.start()
                self.write_and_commit(f".agents/reviews/{name}", text)
                self.assert_only("reviews", word)

    def test_a_check_that_fails(self):
        for check, word in (
            ("git no-such-command", "exit code 1"),
            ("no-such-program --all", "no-such-program"),
            ("git no-such-command | tail -3", "exit code 1"),
        ):
            with self.subTest(check=check):
                code, steps, output = self.release(check=check)
                self.assertEqual(code, 1, output)
                self.assertEqual({name for name, outcome in steps.items() if outcome != "PASS"}, {check})
                self.assertIn(word, output)
        code, _, output = self.release(check="git log 'one quote")
        self.assertEqual((code, output.splitlines()[-1]), (2, "Release gate: FAILED before the end. Do not push."))
        self.assertIn("No closing quotation", output)
        result = run(sys.executable, "-B", str(ROOT / "templates/release_gate.py"), cwd=self.root)
        self.assertEqual(result.returncode, 2, "a gate that ran no test must not pass")
        self.assertIn("--check", result.stderr)

    def test_a_script_that_was_not_copied(self):
        tools = self.root.parent / "tools"
        tools.mkdir()
        for name in ("release_gate", "check_brief", "check_notes", "check_review", "ratchet_report"):
            shutil.copy(ROOT / f"templates/{name}.py", tools)
        result = run(sys.executable, "-B", str(tools / "release_gate.py"), "--check", CHECK, cwd=self.root)
        self.assertIn("FAIL guardrails", result.stdout, result.stderr)
        self.assertRegex(result.stdout.splitlines()[-1], r"FAILED at \w{7}: guardrails\. Do not push\.$")
        self.assertEqual(result.returncode, 1)
        self.assertIn("check_guardrails.py", result.stderr)

    def test_github_moved(self):
        other = self.root.parent / "other"
        run_git(self.root.parent, "clone", "--quiet", "github.git", "other")
        (other / "new.txt").write_text("1\n", encoding="utf-8")
        run_git(other, "add", "-A")
        run_git(other, "commit", "--quiet", "-m", "from another computer")
        run_git(other, "push", "--quiet", "origin", "main")
        self.assert_only("remote", "git fetch")
        self.git("fetch", "--quiet")
        code, steps, output = self.release()
        self.assertEqual((code, steps["remote"]), (1, "FAIL"), output)
        self.assertIn("missing here", output)

    def test_github_does_not_answer(self):
        self.git("remote", "set-url", "origin", "../no-such-folder")
        code, steps, output = self.release()
        self.assertEqual((code, steps["remote"]), (1, "FAIL"), output)

    def test_code_that_no_review_has_seen(self):
        head = self.write_and_commit("src/số liệu.py", "a = 2\n", "t-1: sửa thêm")
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(head), "t-1: handoff")
        self.assert_only("reviews", f"{head[:7]} t-1: sửa thêm")
        self.assertEqual(self.release("--allow-unreviewed", head[:9])[0], 0)
        self.assert_only("reviews", "1234567", "--allow-unreviewed", "1234567", "--allow-unreviewed", head[:9])
        self.assert_only("reviews", f"{head[:7]} t-1: sửa thêm", "--allow-unreviewed", "")  # an empty variable
        newer = self.write_and_commit("src/b.py", "b = 1\n", "t-1: one more")
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(newer), "t-1: handoff")
        self.assert_only("reviews", f"{newer[:7]} t-1: one more", "--allow-unreviewed", head)
        self.write_and_commit(".agents/reviews/t-1-2.md", REVIEW.format(newer))
        self.assertEqual(self.release()[0], 0, "the second round saw both")

    def test_the_branch_table_and_the_code_map_need_no_review(self):
        """The coordinator writes them after each merge; one project has 150 commits of the branch table alone."""
        self.write_and_commit("BRANCHES.md", "| t-1 | merged |\n", "record the merge")
        self.write_and_commit(".ua/graph.json", "{}\n", "refresh the map")
        code, steps, output = self.release()
        self.assertEqual((code, steps["reviews"], steps["notes"]), (0, "PASS", "PASS"), output)
        self.assertIn(".ua/graph.json", output)
        self.assertRegex(output.splitlines()[-1], r"PASSED at \w{7}, but not checked: published memory\.$")
        head = self.write_and_commit("docs/BRANCHES.md", "# Branches\n", "t-1: a page of the project")
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(head), "t-1: handoff")
        self.assertIn(f"{head[:7]} t-1: a page of the project: no passed review", self.release()[2])

    def test_a_task_that_was_pushed_before(self):
        """Nobody can change what GitHub already has, so its reviews do not count any more."""
        old = self.write_and_commit("src/a.py", "a = 2\n")
        self.write_and_commit(".agents/reviews/t-1-2.md", REVIEW.format(old).replace("PASS", "FAIL"))
        self.git("push", "--quiet", "origin", "main")
        new = self.write_and_commit("src/b.py", "b = 1\n", "t-2: b")
        self.write(".agents/reviews/t-2-1.md", REVIEW.format(new))
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(new), "t-2: notes")
        code, _, output = self.release()
        self.assertEqual(code, 0, output)

    def test_a_submodule_that_git_is_told_not_to_mention(self):
        (self.root / "lib").mkdir()  # a submodule that nobody fetched is an empty folder
        self.write(".gitmodules", '[submodule "lib"]\n\tpath = lib\n\turl = ./lib\n\tignore = all\n')
        head = self.commit("t-1: modules")
        self.write(".agents/reviews/t-1-2.md", REVIEW.format(head))
        self.commit("t-1: review")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{head},lib")
        self.git("commit", "--quiet", "-m", "t-1: newer library")
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(self.get_head()), "t-1: handoff")
        self.assert_only("reviews", "t-1: newer library", "--", "--allow-config-change", "lib")

    def test_code_that_changed_in_a_merge(self):
        self.git("switch", "--quiet", "-c", "t-2", "origin/main")
        head = self.write_and_commit("src/c.py", "c = 1\n", "t-2: c")
        self.git("switch", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "--no-commit", "t-2")
        self.write(".agents/reviews/t-2-1.md", REVIEW.format(head))
        clean = self.commit("Merge t-2")
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(clean), "t-2: handoff")
        code, steps, output = self.release()
        self.assertEqual((code, steps["reviews"]), (0, "PASS"), output)
        self.assertIn("not checked: .agents/tasks/t-2.md, .agents/log/t-2.md.", output.splitlines()[-1])

        self.git("reset", "--quiet", "--hard", f"{clean}~1")
        self.git("merge", "--quiet", "--no-ff", "--no-commit", "t-2")
        self.write(".agents/reviews/t-2-1.md", REVIEW.format(head))
        by_hand = self.write_and_commit("src/c.py", "c = 2\n", "Merge t-2 with a change")
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(by_hand), "t-2: handoff")
        code, steps, output = self.release()
        self.assertEqual((code, steps["reviews"]), (1, "FAIL"), output)
        self.assertIn(f"{by_hand[:7]} Merge t-2 with a change", output)

    def test_the_user_commits_what_was_reviewed_as_a_loose_commit(self):
        self.write("src/a.py", "a = 2\n")
        self.git("add", "-A")
        tree = self.git("write-tree").stdout.strip()
        loose = self.git("commit-tree", "-p", "HEAD", "-m", "for the reviewer", tree).stdout.strip()
        head = self.commit("t-1: committed by the user")
        self.write(".agents/reviews/t-1-2.md", REVIEW.format(loose))
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(head), "t-1: notes")
        code, _, output = self.release()
        self.assertEqual(code, 0, output)

    def test_an_approved_change_of_settings(self):
        self.write("ruff.toml", "line-length = 100\n")
        head = self.commit("t-1: settings")
        self.write(".agents/reviews/t-1-2.md", REVIEW.format(head))
        self.write_and_commit(".agents/memory/HANDOFF.md", HANDOFF.format(head), "t-1: notes")
        self.assert_only("guardrails", "--allow-config-change")
        code, _, output = self.release("--", "--allow-config-change", "ruff.toml")
        self.assertEqual(code, 0, output)

    def test_memory_that_was_published(self):
        """Publishing belongs to the normal work of the coordinator, who runs this gate; a worker must not do it."""
        name = ".agents/memory/Published/decisions.md"  # Windows opens it as published/decisions.md
        self.write_and_commit(name, "- D-001: metres\n", "t-1: memory")
        code, steps, output = self.release()
        self.assertEqual(code, 0, output)
        self.assertEqual({step for step, outcome in steps.items() if outcome != "PASS"}, {"published memory"})
        self.assertIn(name, output)
        self.assertRegex(output.splitlines()[-1], r"PASSED at \w{7}, but not checked: published memory\.$")

    def test_what_is_not_there_is_named(self):
        self.git("rm", "--quiet", "-r", ".agents")
        self.commit("t-1: no notes")
        (self.root / ".git/hooks/pre-push").unlink()
        code, steps, output = self.release("--base", self.git("rev-parse", "origin/main").stdout.strip())
        self.assertEqual(code, 0, output)
        missing = ["remote", "pre-push", "reviews", "notes"]
        self.assertEqual([name for name, outcome in steps.items() if outcome == "NOT CHECKED"], missing)
        self.assertRegex(output.splitlines()[-1], rf"PASSED at \w{{7}}, but not checked: {', '.join(missing)}\.$")


class CommandTests(unittest.TestCase):
    def test_a_command_is_split_the_same_way_on_every_system(self):
        split_command = import_script("release_gate").split_command
        self.assertEqual(split_command(r".venv\Scripts\pytest.exe -q"), [r".venv\Scripts\pytest.exe", "-q"])
        self.assertEqual(split_command("uv run 'a b' \"c d\" # e"), ["uv", "run", "a b", "c d", "#", "e"])


if __name__ == "__main__":
    unittest.main()
