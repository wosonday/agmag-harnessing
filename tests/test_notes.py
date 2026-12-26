"""Task logs and HANDOFF.md: names of friction, rounds of rework, and a handoff that matches the code of main."""

import sys
import unittest

from harness_support import ROOT, GitFixtureMixin, import_script, run

check_notes = import_script("check_notes")
HANDOFF = ".agents/memory/HANDOFF.md"


class LogTests(unittest.TestCase):
    def test_names_of_friction(self):
        for line in (
            "friction: tool-error",
            "- **friction**: `tool-error`, `missing-ref` (both on WSL)",
            "- friction: codex-usage-limit exit=1 model=default brief=t-1.md ts=2026-12-26T00:00:00Z",
            "- friction: agy-tool-denied exit=0 model=m brief=t-1.md ts=2026-12-26T00:00:00Z",
            "friction: none",
            "friction: không có",
            "friction:",
            "There was some friction: the tool was slow.",
        ):
            with self.subTest(line=line):
                self.assertEqual(check_notes.check_log(f"# t-1\n\n{line}\n"), [])
        for line, word in (
            ("friction: tool-error, made-up-name", "made-up-name"),
            ("- friction: slow machine", "friction"),
            ("- friction: codex:timeout", "friction"),
        ):
            with self.subTest(line=line):
                errors = check_notes.check_log(f"# t-1\n\n{line}\n")
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("line 3", errors[0])
                self.assertIn(word, errors[0])

    def test_rounds_of_rework_need_a_number(self):
        for heading in ("## Rework round 2", "### Commands and results (rework round)"):
            errors = check_notes.check_log(f"# t-1\n\n{heading}\n- done\n")
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("line 3", errors[0])
            self.assertEqual(check_notes.check_log(f"# t-1\nrework: 2 (wrong unit)\n\n{heading}\n- done\n"), [])
        self.assertEqual(len(check_notes.check_log("## Rework 1\n\n## Rework 2\n")), 1, "one number answers for both")
        self.assertEqual(check_notes.check_log("# t-1\n\n- Files changed in this rework: `a.py`\n"), [])


class HandoffTests(GitFixtureMixin, unittest.TestCase):
    def setUp(self):
        self.init_git_fixture()

    def check(self, *arguments: str) -> tuple[int, str]:
        script = ROOT / "templates" / "check_notes.py"
        result = run(sys.executable, "-B", str(script), *(arguments or (HANDOFF,)), cwd=self.root)
        return result.returncode, result.stdout + result.stderr

    def test_the_handoff_names_the_state_of_main(self):
        text = "# Handoff\n\n2026-12-26: `main` = {}. Next: t-2.\n"
        for sha in (self.base, self.base[:7], self.base[:12].upper()):
            self.write(HANDOFF, text.format(sha))
            self.assertEqual(self.check(), (0, "Notes check: valid.\n"), sha)

        self.commit("notes: the handoff is itself a commit")
        self.assertEqual(self.check()[0], 0, "only .agents/ changed since that commit")

        self.write("src/a.py", "x = 1\n")
        head = self.commit()
        code, output = self.check()
        self.assertEqual(code, 1)
        self.assertIn(head[:7], output)
        self.assertEqual(self.check(HANDOFF, "--main", self.base)[0], 0, "another branch or commit can be named")

    def test_a_handoff_that_helps_nobody(self):
        line = f"2026-12-26: main = {self.base}\n"
        for name, text, word in (
            ("too long", line + "- more\n" * 30, "31 lines"),
            ("no date", f"main = {self.base}\n", "date"),
            ("no commit", "2026-12-26: all is well\n", "main"),
            ("unknown commit", "2026-12-26: main = 1234567, 20261226\n", "main"),
        ):
            with self.subTest(name=name):
                self.write(HANDOFF, text)
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn(word, output)
        self.write(HANDOFF, line + "- more\n" * 29)
        self.assertEqual(self.check()[0], 0)

    def test_a_missing_file_is_an_error(self):
        code, output = self.check()
        self.assertEqual(code, 2, output)
        self.assertIn("HANDOFF.md", output)

    def test_a_wrong_branch_name_is_an_error(self):
        self.write(HANDOFF, f"2026-12-26: main = {self.base}\n")
        code, output = self.check(HANDOFF, "--main", "trunk")
        self.assertEqual(code, 2, output)
        self.assertIn("trunk", output)

    def test_logs_and_the_handoff_in_one_call(self):
        self.write(HANDOFF, f"2026-12-26: main = {self.base}\n")
        self.write(".agents/log/số-1.md", "friction: made-up-name\n")
        code, output = self.check(HANDOFF, ".agents/log/số-1.md")
        self.assertEqual(code, 1)
        self.assertRegex(output, r"số-1\.md: line 1: .*made-up-name")


if __name__ == "__main__":
    unittest.main()
