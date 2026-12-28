"""How reviews and task logs are read: tags, Blockers, verdicts, private data, and the ratchet numbers."""

import io
import json
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from harness_support import HOMES, NO_HOMES, ROOT, GitFixtureMixin, import_script, run, write_paths

check_review = import_script("check_review")
ratchet_report = import_script("ratchet_report")

SHA = "1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b"
PASS = f"sha: {SHA}\nverdict: PASS\n"
FAIL = f"sha: {SHA}\nverdict: FAIL\n"


def get_errors(text: str, **options: object) -> list[str]:
    return check_review.validate_review_text(text, expected_sha=SHA, round_num=1, **options)


def scan(kind: str, *texts: str) -> dict:
    """Write each text as one review or log file and return the ratchet report."""
    with TemporaryDirectory(prefix="harness-ratchet-") as folder:
        for number, text in enumerate(texts, 1):
            (Path(folder) / f"t{number}-1.md").write_text(text, encoding="utf-8-sig")  # as PowerShell 5 writes it
        return getattr(ratchet_report, f"scan_{kind}")(Path(folder), threshold=2)


def count_classes(*texts: str) -> dict[str, tuple[int, int]]:
    return {entry["class"]: (entry["count"], entry["high_severity"]) for entry in scan("reviews", *texts)["classes"]}


class TagTests(unittest.TestCase):
    def test_tags_are_read_anywhere_in_a_finding(self):
        for text, expected in (
            ("class: spec\n", {"spec": (1, 0)}),
            ("- **class**: `spec`\n  severity: high\n", {"spec": (1, 1)}),
            ("- **class:** spec\n  **severity:** high\n", {"spec": (1, 1)}),
            ("- `src/a.py:3`, class: `spec`. Sai.\n", {"spec": (1, 0)}),
            ("- `class: scope` — [src/a.rs:4-9](src/a.rs)\n", {"scope": (1, 0)}),
            ("1. src/a.py:3 (and src/b.py:7), class: `spec`, severity: high.\n", {"spec": (1, 1)}),
            ("- `src/a.py:3`, severity: critical, class: security\n", {"security": (1, 1)}),
            ("- `src/a.py:3` has no `class:` tag, class: `other`.\n", {"other": (1, 0)}),
            ("## Blocker\n\n- `run` reads the file twice, class: `resource-bound`.\n", {"resource-bound": (1, 0)}),
            ("- `src/a.py:3`, class: `spec`.\n- `src/b.py:4`, class: `spec`.\n", {"spec": (2, 0)}),
        ):
            with self.subTest(text=text):
                self.assertEqual(count_classes(text), expected)

    def test_the_word_class_in_prose_is_not_a_tag(self):
        for text in (
            "Every Blocker needs a class: tag.\n",
            "Thẻ class: của bản trước viết sai.\n",
            "- `src/a.py:3`: the `class:` tag is missing.\n",
            "- `src/a.py:3`: `class Reader:` has no docstring.\n",
            "- `src/a.py:3`: subclass: spec\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(count_classes(text), {})

    def test_failed_reviews_without_a_readable_tag_are_named(self):
        tagged = FAIL + "- Blocker: x\n  class: spec\n"
        report = scan("reviews", tagged, FAIL + "Major: wrong unit\n", PASS, "# Prompt for reviewers\n")
        self.assertEqual(report["failed_without_class"], ["t2-1.md"])
        with TemporaryDirectory(prefix="harness-ratchet-") as folder:
            (Path(folder) / "a-1.md").write_text(FAIL + "Major: wrong unit\n", encoding="utf-8")
            output = io.StringIO()
            with patch("sys.stdout", output):
                self.assertEqual(ratchet_report.main([folder]), 0)
        self.assertRegex(output.getvalue(), r"1 failed review\(s\) without a readable class: tag: a-1\.md")


class BlockerTests(unittest.TestCase):
    def get_untagged_lines(self, text: str) -> list[int]:
        """Return the lines, counted in `text`, of the Blockers that the script finds without a class."""
        lines = [
            int(number) for error in get_errors(FAIL + text) for number in re.findall(r"line (\d+) has no class", error)
        ]
        return [number - FAIL.count("\n") for number in lines]

    def test_what_counts_as_a_blocker(self):
        for text, expected in (
            ("- Blocker: `src/a.py:3` wrong.\n", [1]),
            ("- **Blocker 2** — wrong.\n", [1]),
            ("- Blocker 2 – 3 rows are lost.\n", [1]),
            ("## Blockers\n- New blocker in the reader.\n- Không có Blocker nào được gắn thẻ trong báo cáo.\n", [2, 3]),
            ("1. [Blocker] wrong.\n", [1]),
            ("## Blocker\n\n- a\n  - detail\n  more\n- b\n", [3, 6]),
            ("## Blockers\n- No test covers the error branch.\n- Không có kiểm thử cho nhánh lỗi.\n", [2, 3]),
            ("## Blockers\n- 0-based index.\n- 0.5 mm is ignored.\n- None-default units are lost.\n", [2, 3, 4]),
            ("## Blocker\n\nThe window is one day short.\nIt then loses the last day.\n", [3]),
            ("## Blocker\n\nBoth cases use a dry year:\n\n- a\n- b\n", [5, 6]),
            ("### Blocker 1: wrong unit\n- Fix: divide.\n#### Seen in\n- b\n### Blocker 2: wrong day\n", [1, 5]),
            ("## Blocker\n\nTwo things:\n\n### 1. Wrong unit\n- Fix: divide.\n### 2. Wrong day\n", [5, 7]),
            ("## Blocker\n### 1. Wrong unit\n- Fix: divide.\n### 2. Wrong day\n## Major\n- c\n", [2, 4]),
            ("## Blocker\n- a\n## Major\n- b\n- c\n", [2]),
            ("## Blocker\n\nThe window is short.\n\n## Major\n- Blocker: b\n", [3, 6]),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.get_untagged_lines(text), expected)

    def test_no_blocker_is_not_a_blocker(self):
        for text in (
            "## Blocker\n\nKhông có.\n",
            "## Blocker\n\nKhông có. Toàn bộ nhánh theo đúng SPEC và\ncác quy tắc.\n\n- Đã chạy lại 3 ca.\n",
            "## Blockers\n\n- None.\n",
            "## Blockers\n- None. All six old ones are fixed.\n",
            "## Blockers\n- None found.\n",
            "### Blocker\nNo blockers found.\n",
            "## Blocker\n- Không có (0).\n",
            "## Blocker: không có\n",
            "- Blocker: không có\n",
            "- **Blocker**: none\n",
            "## Previous blockers\n- a\n- b\n",
            "- Blocker `old` of the last round is fixed.\n",
            "- 0 blockers\n",
            "- **Blockers 1–2 (both waits skip the check).** This is the agreed behaviour.\n",
            "## Blockers\n\nKhông có Blocker mới (ngoài 2 lỗi đã biết).\n",
            "## Blockers\n- No new blockers.\n",
            "- Blocker-level risk: low.\n",
            "## Blocker\n## Major\n- a\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(get_errors(PASS + text), [])
                self.assertEqual(self.get_untagged_lines(text), [])

    def test_each_blocker_needs_its_own_tag(self):
        tagged = "- `src/b.py:4`, class: `spec`.\n"
        self.assertEqual(self.get_untagged_lines("## Blocker\n- a\n" + tagged + "## Major\n" + tagged * 3), [2])
        self.assertEqual(self.get_untagged_lines("- Blocker: a\n\nLater: `src/b.py:4`, class: spec\n"), [1])
        for text in (
            "## Blocker\n- a\n- class: spec\n- severity: high\n",
            "## Blocker\n- a\n  Fix: b.\n\n  class: spec\n",
            "### Blocker 1: a\n- Fix: b.\n- class: spec\n",
            "## Blocker\n\nThe window is short, class: `spec`.\n\n- Fix: add a day.\n",
            "## Blocker\n\nThe window is short, class: `spec`.\n\n### Fix\n\nAdd a day.\n",
            "- Blocker: a, class: `spec`\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(get_errors(FAIL + text), [])

    def test_a_guess_is_not_a_blocker(self):
        text = FAIL + "- Blocker: a\n  class: spec\n  evidence: {}\n"
        self.assertTrue(get_errors(text.format("suspected")))
        self.assertTrue(get_errors(text.replace("evidence:", "**evidence:**").format("suspected")))
        for word in ("reproduced", "traced (from the option to the write)", "ran the suite twice"):
            self.assertEqual(get_errors(text.format(word)), [])
        self.assertEqual(get_errors(FAIL + "- Major: b\n  class: spec\n  evidence: suspected\n"), [])


class VerdictTests(unittest.TestCase):
    def test_a_verdict_that_nobody_chose(self):
        finding = "- `src/a.py:3`, class: `spec`.\n"
        for verdict in (
            "PASS | FAIL",
            "ĐẠT | CHƯA ĐẠT | CONFLICT",
            "PASS/FAIL",
            "FAIL or PASS",
            "**ĐẠT** hoặc CHƯA ĐẠT",
            "`PASS` | `FAIL`",
        ):
            with self.subTest(verdict=verdict):
                self.assertTrue(get_errors(f"sha: {SHA}\nverdict: {verdict}\n{finding}"))
        for verdict in ("PASS", "ĐẠT", "**PASS** (all tests pass)", "PASS: no FAIL left", "`ĐẠT`"):
            with self.subTest(verdict=verdict):
                self.assertEqual(get_errors(f"sha: {SHA}\nverdict: {verdict}\n{finding}", require_pass=True), [])
                bold = f"**sha:** {SHA}\n**verdict:** {verdict}\n{finding}"
                self.assertEqual(get_errors(bold, require_pass=True), [])
        self.assertEqual(get_errors(f"sha: {SHA}\nverdict: FAIL, 12 tests pass and 1 does not\n{finding}"), [])

    def test_two_verdicts_that_disagree(self):
        self.assertTrue(get_errors(PASS + "\nverdict: FAIL\n- `src/a.py:3`, class: `spec`.\n"))
        self.assertEqual(get_errors(PASS + "\nVerdict: ĐẠT\n"), [])

    def test_the_verdict_must_agree_with_the_findings(self):
        blocker = "- Blocker: a\n  class: spec\n"
        self.assertTrue(get_errors(PASS + blocker))
        self.assertEqual(get_errors(FAIL + blocker), [])
        self.assertTrue(get_errors(FAIL + "Major: wrong unit\n"), "nothing here can be counted by the ratchet")
        self.assertEqual(get_errors(FAIL + "- Major: `src/a.py:3`, class: `data-contract`.\n"), [])
        self.assertEqual(get_errors(f"sha: {SHA}\nverdict: CONFLICT\n"), [])

    def test_the_whole_sha_is_compared(self):
        def check(reviewed: str, expected: str) -> bool:
            return check_review.validate_review_text(f"sha: {reviewed}\nverdict: PASS\n", expected_sha=expected) == []

        self.assertTrue(check(SHA, SHA))
        self.assertTrue(check(SHA[:7], SHA))
        self.assertTrue(check(SHA.upper(), SHA[:9]))
        self.assertTrue(check(f"{'f' * 40} (base), HEAD {SHA[:12]}, main {'e' * 7}", SHA))
        self.assertFalse(check(SHA[:7] + "0" * 33, SHA), "only the first seven characters are the same")
        self.assertFalse(check(SHA[:7] + "0", SHA))

    def test_private_data_is_reported_without_being_repeated(self):
        user = "some" + "one"
        for text in (
            f"See [a.py](file:///D:/work/a.py) of {user}\n",
            *write_paths(HOMES, user),
            f"Session 0f8fad5b-d9cb-469f-a165-70867728950e of {user}\n",
        ):
            with self.subTest(text=text):
                errors = get_errors(PASS + "\n" + text)
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("line 4", errors[0])
                self.assertNotIn(user, errors[0])
        clean = "".join(write_paths((*NO_HOMES, "/home/NAME"), user) + write_paths(HOMES, "..."))
        clean += "`~/a.md`, `C:\\Users\\<name>\\x`, `$HOME/x`\n"
        self.assertEqual(get_errors(PASS + clean), [])

    def test_new_names_for_calculation_errors(self):
        for name in ("numeric-precision", "data-contract", "stale-cache", "resource-bound"):
            self.assertEqual(get_errors(FAIL + f"- `src/a.py:3`, class: `{name}`.\n"), [])
        self.assertTrue(get_errors(FAIL + "- `src/a.py:3`, class: `float-tolerance`.\n"))

    def test_the_documented_sample_is_valid(self):
        page = (ROOT / "AGENTS-TUTORIAL.md").read_text(encoding="utf-8")
        samples = [block for block in re.findall(r"```text\n(.*?)```", page, re.S) if "verdict:" in block]
        self.assertEqual(len(samples), 1)
        sha = re.search(r"HEAD ([0-9a-f]+)", samples[0])[1]
        self.assertEqual(check_review.validate_review_text(samples[0], expected_sha=sha, round_num=1), [])
        self.assertTrue(count_classes(samples[0]))


class ReviewedCodeTests(GitFixtureMixin, unittest.TestCase):
    """`--head`: the reviewed commit holds the same code as the one that is about to be merged or pushed."""

    def test_a_change_of_code_after_the_review_needs_a_new_review(self):
        self.init_git_fixture()
        review = ".agents/reviews/t-1-1.md"

        def check(head: str = "HEAD") -> tuple[int, str]:
            script = str(ROOT / "templates" / "check_review.py")
            result = run(sys.executable, "-B", script, review, "--require-pass", "--head", head, cwd=self.root)
            return result.returncode, result.stdout + result.stderr

        self.write(review, f"sha: {self.base[:9]}\nverdict: PASS\n")
        self.commit("t-1: the review is itself a commit")
        self.assertEqual(check(), (0, "Review check: valid.\n"))
        self.write("BRANCHES.md", "| t-1 | merged |\n")
        self.write(".ua/graph.json", "{}\n")
        self.commit("notes of the coordinator")
        self.assertEqual(check(), (0, "Review check: valid.\n"))
        self.write("docs/BRANCHES.md", "# Branches\n")
        self.commit("t-1: a page of the project")
        self.assertEqual(check()[0], 1)
        self.write("src/a.py", "x = 1\n")
        head = self.commit("t-1: one more fix")
        code, output = check()
        self.assertEqual(code, 1)
        self.assertIn(f"The code at HEAD is not the code that was reviewed. Review {head[:7]}.\n", output)
        self.write(review, f"sha: {head}\nverdict: CHƯA ĐẠT\n")
        self.assertIn("'CHƯA ĐẠT', expected ĐẠT/PASS", check()[1])
        self.write(review, f"sha: {self.base[:9]}\nverdict: PASS\n")
        self.assertEqual(check(self.base)[0], 0)
        self.assertEqual(check("no-such-branch")[0], 2)
        self.write(review, f"sha: {'1' * 40}\nverdict: PASS\n")
        self.assertEqual(check()[0], 1, "a commit that Git does not know")
        loose = self.git("commit-tree", "-p", self.base, "-m", "for the reviewer", f"{head}^{{tree}}").stdout.strip()
        self.write(review, f"sha: {loose}\nverdict: PASS\n")
        self.assertEqual(check()[0], 0, "the user committed the reviewed files personally, so the SHA is another one")


class FrictionTests(unittest.TestCase):
    def test_lists_and_text_after_the_name(self):
        report = scan(
            "logs",
            "friction: tool-error, missing-ref\nrework: 1 (a wrong column name)\n",
            "- friction: tool-error (see the refused `cat` above, twice)\n",
            "- friction: codex-usage-limit exit=1 model=m brief=t-1.md ts=2026-12-26T00:00:00Z\n",
            "- friction: tool-error, see above\n- friction: made-up-name\n- friction: win-dpapi\n",
        )
        counts = {entry["friction"]: (entry["count"], entry["known"]) for entry in report["frictions"]}
        self.assertEqual(
            counts,
            {
                "tool-error": (3, True),
                "missing-ref": (1, True),
                "codex-usage-limit": (1, True),
                "win-dpapi": (1, True),
                "made-up-name": (1, False),
            },
        )
        self.assertEqual(report["total_rework_rounds"], 1)

    def test_json_and_text_reports_come_from_the_same_numbers(self):
        with TemporaryDirectory(prefix="harness-ratchet-") as folder:
            for name, text in (
                ("reviews", FAIL + "- `a.py:3`, class: `spec`, severity: high.\n"),
                ("log", "friction: a-b\n"),
            ):
                (Path(folder) / name).mkdir()
                (Path(folder) / name / "t-1.md").write_text(text, encoding="utf-8")
            arguments = [f"{folder}/reviews", "--logs", f"{folder}/log"]
            texts = []
            for extra in ([], ["--format", "json"]):
                output = io.StringIO()
                with patch("sys.stdout", output):
                    self.assertEqual(ratchet_report.main(arguments + extra), 0)
                texts.append(output.getvalue())
        self.assertIn("spec: count=1, high=1, reviews=t-1.md [PUSHDOWN]", texts[0])
        self.assertIn("a-b: count=1, logs=t-1.md [UNKNOWN NAME]", texts[0])
        self.assertEqual(json.loads(texts[1])["classes"][0]["high_severity"], 1)


if __name__ == "__main__":
    unittest.main()
