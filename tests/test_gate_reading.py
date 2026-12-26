"""What the gate must see in a diff, whatever the file holds, is called, or the user's Git settings say."""

import sys
import unittest

from harness_support import GateTestCase

# Each directive is written in two parts, so that the gate can also be run on this file.
NOQA = "# no" + "qa"
CLEAN = "def add(a: int, b: int) -> int:\n    return a + b\n"
DIFF_LIKE = (
    'TEXT = """\n++ heading\n-- heading\n++ b/other.py\n-- a/other.py\n@@ -1 +1 @@\ndiff --git a/x.py b/x.py\n"""\n'
)


class SuppressionTests(GateTestCase):
    def check_files(self, bad: dict[str, tuple[str, int]], clean: dict[str, str]) -> None:
        """Commit every file at once and compare the reported lines with the expected ones."""
        for path, (text, _) in bad.items():
            self.write(path, text)
        for path, text in clean.items():
            self.write(path, text)
        self.commit()
        self.assertEqual(self.get_findings(), {(path, line, "GUARD001") for path, (_, line) in bad.items()})

    def test_lines_that_look_like_a_diff_header_hide_nothing(self):
        self.write("src/tail.py", "x = 1")  # no newline at the end: the diff then holds a line that counts for no side
        self.write("src/middle.py", "".join(f"x{n} = {n}\n" for n in range(1, 11)))
        self.write("src/legacy.py", f"import os  {NOQA}\nimport sys\n")
        self.base = self.commit()
        self.check_files(
            bad={
                "src/heading.py": (f'TEXT = """\n++ heading\n"""\nimport os  {NOQA}\n', 4),
                "src/all_shapes.py": (f"{DIFF_LIKE}import os  {NOQA}\n", 9),
                "src/separator.py": (f"NOTE = '\u2028'\nPAGE = '\x0c'\nimport os  {NOQA}\n", 3),
                "src/tail.py": (f"x = 1\nimport os  {NOQA}", 2),
                "src/middle.py": ("".join(f"x{n} = {n}\n" for n in range(1, 7)) + f"import os  {NOQA}\nx9 = 9\n", 7),
            },
            clean={"src/clean.py": DIFF_LIKE + CLEAN, "src/legacy.py": "import sys\n"},
        )

    def test_each_way_to_switch_a_python_check_off(self):
        # Tried with ruff 0.17.8 and basedpyright: each comment really hides a planted error.
        # The mypy and pylint comments come from their manuals.
        directives = (
            "# NO" + "QA",
            "# No" + "QA: F401",
            "# flake8: no" + "qa",
            "# ruff: no" + "qa: F401",
            "# ruff: dis" + "able[F401]",
            "# ruff: ign" + "ore[F401]",
            "# ruff: file-ign" + "ore[F401]",
            "# type: ign" + "ore[assignment]",
            "# pyright: ign" + "ore[reportAny]",
            "# pyright: ba" + "sic",
            "# pyright: strict, reportAny=fa" + "lse",
            "# pyright: reportAny=no" + "ne",
            "# mypy: ignore-er" + "rors",
            "# mypy: disable-error-co" + 'de="override"',
            "# pylint: dis" + "able=all",
            "# pylint: skip-fi" + "le",
        )
        self.check_files(
            bad={f"src/bad{n}.py": (f"import sys\nimport os  {text}\n", 2) for n, text in enumerate(directives)},
            clean={
                "src/clean1.py": "# pyright: strict\n"
                "# The type: a string. Ignore case. Not a question of quality.\n" + CLEAN,
                "src/clean2.py": "# mypy: disallow-any-generics\n# ruff: enable[F401]\n# pylint: enable=all\n" + CLEAN,
            },
        )

    def test_each_way_to_switch_an_eslint_rule_off(self):
        # Tried with eslint 10.15.0.
        self.check_files(
            bad={
                "src/quoted.js": ('/* eslint no-console: "o' + 'ff" */\nconsole.log(1);\n', 1),
                "src/number.mts": ("const a = 1;\n/* eslint eqeqeq: 2, no-console: " + "0 */\nconsole.log(a);\n", 2),
                "src/lines.jsx": ('const a = 1;\n/* eslint\n  eqeqeq: "error",\n  "no-console": ["o' + 'ff"]\n*/\n', 2),
            },
            clean={
                "src/stricter.js": '/* eslint eqeqeq: "error", max-depth: [2, 10] */\nexport const off = 0;\n',
                "src/prose.ts": "/* eslint reads this file: it is off the main path */\n/* the eslint rule: 0 warnings */\n",
            },
        )

    def test_file_names_are_read_exactly(self):
        text = f"import os  {NOQA}\n"
        self.write("src/my file.py", text)
        self.write("src/đo lường.py", text)
        self.git("add", "-A")
        blob = self.git("hash-object", "-w", "--stdin", input=text).stdout.strip()
        for path in ('src/we"ird.py', "src/tab\there.py"):  # Windows cannot create these files; a commit can hold them
            self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
        self.git("commit", "--quiet", "-m", "feat-1: names")
        names = ("src/my file.py", "src/đo lường.py", 'src/we"ird.py', "src/tab\there.py")
        self.assertEqual(self.get_findings(), {(name, 1, "GUARD001") for name in names})

    def test_one_more_rule_in_a_list_that_was_there(self):
        """The new line alone does not say that it switches something off."""
        rust = "#![allow(\n    dead_code,\n    unused\n)]\nfn add(\n    a: u8,\n) {}\n"
        script = '/* eslint\n  eqeqeq: "error",\n  curly: "o' + 'ff"\n*/\nconst a = 1;\n'
        for name in ("src/lib.rs", "src/less.rs", "src/below.rs"):
            self.write(name, rust)
        for name in ("src/list.js", "src/below.js"):
            self.write(name, script)
        self.base = self.commit()
        self.write("src/less.rs", rust.replace("    dead_code,\n", ""))
        self.write("src/below.rs", rust.replace("    a: u8,\n", "    a: u8,\n    b: u8,\n"))
        self.write("src/below.js", script + "const b = { c: 0 };\n")
        self.check_files(
            bad={
                "src/lib.rs": (rust.replace("    unused\n", "    unused,\n    clippy::all\n"), 3),
                "src/list.js": (script.replace("*/", '  "no-alert": "o' + 'ff"\n*/'), 4),
            },
            clean={},
        )

    def test_a_file_renamed_to_another_language_is_new(self):
        """These old lines mean nothing in Rust and switch the type check off in TypeScript."""
        comments = "// @ts-no" + "check\n" + "// one more line\n" * 20
        self.write("src/notes.rs", comments)
        self.write("web/old.js", comments)
        self.base = self.commit()
        self.git("mv", "src/notes.rs", "web/notes.ts")
        self.git("mv", "web/old.js", "web/new.ts")
        self.commit()
        self.assertEqual(self.get_findings(), {("web/notes.ts", 1, "GUARD001")})

    def test_a_file_that_git_calls_binary_is_still_read(self):
        self.write(".gitattributes", "*.py -diff\n*.ts binary\n")
        self.write("src/hidden.py", f"import os  {NOQA}\n")
        self.write("src/hidden.ts", "// @ts-ig" + "nore\nexport const n = 1;\n")
        self.write("src/null.pyi", f'NUL = "\0"\nimport os  {NOQA}\n')
        self.write("src/clean.py", CLEAN)
        self.commit()
        expected = {("src/hidden.py", 1, "GUARD001"), ("src/hidden.ts", 1, "GUARD001"), ("src/null.pyi", 2, "GUARD001")}
        self.assertEqual(self.get_findings(), expected)

    def test_personal_git_settings_change_nothing(self):
        for name, value in (
            ("diff.noprefix", "true"),
            ("diff.mnemonicPrefix", "true"),
            ("diff.dstPrefix", "new/"),
            ("color.ui", "always"),
            ("diff.interHunkContext", "50"),
            ("diff.renames", "false"),
            ("diff.relative", "true"),
        ):
            self.git("config", name, value)
        self.write("src/moved.py", "".join(f"x{n} = {n}\n" for n in range(20)) + f"import os  {NOQA}\n")
        self.write("src/edited.py", "".join(f"x{n} = {n}\n" for n in range(1, 9)))
        base = self.commit()
        self.git("mv", "src/moved.py", "src/new_name.py")
        self.write("src/edited.py", f"x1 = 0\nx2 = 2\nx3 = 3\nx4 = 4\nx5 = 5  {NOQA}\nx6 = 6\nx7 = 7\nx8 = 8\n")
        self.commit()
        self.assertEqual(self.get_findings(base=base), {("src/edited.py", 5, "GUARD001")})

    def test_a_renamed_text_file_counts_as_new_code(self):
        self.write("notes.txt", "x = 1\n" * 20 + f"import os  {NOQA}\n")
        base = self.commit()
        self.git("mv", "notes.txt", "notes.py")
        self.commit()
        self.assertEqual(self.get_findings(base=base), {("notes.py", 21, "GUARD001")})


class TryTests(GateTestCase):
    def test_suppress_needs_the_same_mark_as_try(self):
        body = "    pass\n"
        self.write("src/bad.py", "import contextlib\nwith contextlib.suppress(OSError):\n" + body)
        self.write(
            "src/bad_name.py", "from contextlib import suppress\nwith open('x') as f, suppress(OSError):\n" + body
        )
        self.write(
            "src/marked.py", "import contextlib\nwith contextlib.suppress(OSError):  # boundary: process\n" + body
        )
        self.write("src/other.py", "with capture.suppress():\n    pass\nwith open('x') as f:\n" + body)
        self.write("src/other_name.py", "from tools import mute as ignore\nwith ignore(OSError):\n" + body)
        self.write("src/short.py", "import contextlib as c\nwith c.suppress(OSError):\n" + body)
        self.write("src/renamed.py", "from contextlib import suppress as ignore\nwith ignore(OSError):\n" + body)
        self.write("src/star.py", "from contextlib import *\nquiet = suppress(OSError)\nwith quiet:\n" + body)
        self.write(
            "src/domain/calc.py", "import contextlib\nwith contextlib.suppress(OSError):  # boundary: io\n" + body
        )
        self.write(
            "lib/Domain/calc.py", "import contextlib\nwith contextlib.suppress(OSError):  # boundary: io\n" + body
        )
        self.commit()
        names = ("src/bad.py", "src/bad_name.py", "src/short.py", "src/renamed.py", "src/star.py")
        names += ("src/domain/calc.py", "lib/Domain/calc.py")
        self.assertEqual(self.get_findings("--check-try-boundary"), {(name, 2, "GUARD007") for name in names})

    def test_a_mark_inside_a_string_is_not_a_mark(self):
        line = "import contextlib\nwith contextlib.suppress(OSError): print({})\n"
        self.write("src/a.py", line.format("'# boundary: io'"))
        self.write("tests/test_a.py", line.format("'# allow-test-try: the process may be gone'"))
        self.commit()
        expected = {("src/a.py", 2, "GUARD007"), ("tests/test_a.py", 2, "GUARD006")}
        self.assertEqual(self.get_findings("--check-try-boundary", "--check-test-try"), expected)

    def test_a_test_may_clean_up_but_not_hide_errors(self):
        self.write("tests/test_cleanup.py", "def test_a():\n    try:\n        pass\n    finally:\n        pass\n")
        self.write("tests/test_hide.py", "def test_b():\n    try:\n        pass\n    except OSError:\n        pass\n")
        self.write("lab/Tests/hide.py", "def test_b():\n    try:\n        pass\n    except OSError:\n        pass\n")
        self.write("tests/test_star.py", "def test_c():\n    try:\n        pass\n    except* OSError:\n        pass\n")
        self.write("tests/test_suppress.py", "import contextlib\nwith contextlib.suppress(OSError):\n    pass\n")
        self.write(
            "tests/test_marked.py",
            "import contextlib\nwith contextlib.suppress(OSError):  # allow-test-try: the process may be gone\n    pass\n",
        )
        self.commit()
        self.assertEqual(
            self.get_findings("--check-test-try"),
            {
                ("tests/test_hide.py", 2, "GUARD006"),
                ("lab/Tests/hide.py", 2, "GUARD006"),
                ("tests/test_star.py", 2, "GUARD006"),
                ("tests/test_suppress.py", 2, "GUARD006"),
            },
        )

    def test_a_file_that_this_python_cannot_read(self):
        """`ruff format` writes `except A, B:` for Python 3.14, and Python 3.13 cannot read that."""
        broken = "a = 1\ndef f(:\n    pass\n"
        for name in ("src/new.py", "tests/test_new.py", "src/new.txt"):
            self.write(name, broken)
        self.commit()
        flags = ("--check-test-try", "--check-try-boundary")
        expected = {("src/new.py", 2, "GUARD007"), ("tests/test_new.py", 2, "GUARD006")}
        self.assertEqual(self.get_findings(*flags), expected)
        message = self.run_guard(*flags).stderr
        self.assertIn(f"Python {sys.version_info.major}.{sys.version_info.minor} cannot read this file", message)
        self.assertIn("run the gate with the Python of the project", message)

    def test_unusual_bytes_do_not_move_the_mark(self):
        marked = "try:  # boundary: io\n    pass\nexcept OSError:\n    pass\n"
        self.write("src/page.py", "import os\n\x0c\nPAGE = '\x0b'\n" + marked)
        self.write("src/bom.py", "\ufeffimport os\r\n" + marked.replace("\n", "\r\n"))  # as PowerShell 5 writes it
        self.write("src/return.py", "import os\r" + marked)  # Python counts a single carriage return as a new line
        self.commit()
        self.assertEqual(self.get_findings("--check-try-boundary"), set())


if __name__ == "__main__":
    unittest.main()
