"""Which configuration changes the gate stops, and how one approved change is let through."""

import unittest

from harness_support import GateTestCase

PROJECT = """[project]
name = "x"
dependencies = ["numpy>=2"]
[tool.setuptools]
packages = ["x"]
[tool.uv]
managed = true
[tool.vercel]
entrypoint = "x.web:app"
[tool.ruff.lint]
select = ["F"]
[tool.basedpyright]
typeCheckingMode = "strict"
[tool.coverage.report]
fail_under = 90
"""
SETUP_CFG = (
    "[metadata]\nname = x\n[options]\npackages = x\n[flake8]\nmax-line-length = 100\n[tool:pytest]\naddopts = -q\n"
)


class ConfigTests(GateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("pyproject.toml", PROJECT)
        self.write("setup.cfg", SETUP_CFG)
        self.base = self.commit()

    def replace(self, path: str, old: str, new: str) -> None:
        text = (self.root / path).read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, old)
        self.write(path, text.replace(old, new))

    def get_messages(self, *args: str) -> list[str]:
        """Return the reported lines, without their common start."""
        lines = self.run_guard(*args).stderr.splitlines()
        return sorted(line.removeprefix("CI GATE ERROR: ") for line in lines if line.startswith("CI GATE ERROR: "))

    def test_every_tool_section_is_protected_except_packaging_and_deployment(self):
        self.replace("pyproject.toml", '"numpy>=2"', '"numpy>=2", "xarray"')
        self.replace("pyproject.toml", 'packages = ["x"]', 'packages = ["x", "y"]')
        self.replace("pyproject.toml", "managed = true", "managed = false")
        self.replace("pyproject.toml", "x.web:app", "x.asgi:app")
        self.replace("setup.cfg", "packages = x", "packages = x, y")
        self.commit()
        self.assertEqual(self.get_findings(), set())

        self.replace("pyproject.toml", '"strict"', '"off"')
        self.commit()
        messages = self.get_messages()
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("GUARD002", messages[0])
        self.assertIn("--allow-config-change pyproject.toml:tool.basedpyright", messages[0])

    def test_all_changed_sections_are_listed_at_once(self):
        self.replace("pyproject.toml", '"strict"', '"off"')
        self.replace("pyproject.toml", 'select = ["F"]', "select = []")
        self.replace("pyproject.toml", "fail_under = 90", "fail_under = 10")
        self.replace("setup.cfg", "max-line-length = 100", "max-line-length = 200")
        self.replace("setup.cfg", "addopts = -q", "addopts = -q --no-cov")
        self.commit()
        approvals = [message.rsplit("--allow-config-change ", 1)[-1] for message in self.get_messages()]
        self.assertEqual(
            approvals,
            [
                "pyproject.toml:tool.basedpyright",
                "pyproject.toml:tool.coverage",
                "pyproject.toml:tool.ruff",
                "setup.cfg:flake8",
                "setup.cfg:tool:pytest",
            ],
        )

    def test_an_approval_covers_only_the_part_it_names(self):
        self.replace("pyproject.toml", 'select = ["F"]', 'select = ["F", "E"]')
        self.write(".github/workflows/release.yml", "on: push\n")
        self.commit()
        workflow = (".github/workflows/release.yml", 1, "GUARD002")
        project = ("pyproject.toml", 1, "GUARD002")
        ruff = ("--allow-config-change", "pyproject.toml:tool.ruff")
        self.assertEqual(self.get_findings(), {workflow, project})
        self.assertEqual(self.get_findings(*ruff), {workflow})
        self.assertEqual(self.get_findings(*ruff, "--allow-config-change", workflow[0]), set())
        self.assertEqual(self.get_findings("--allow-config-change", "pyproject.toml"), {workflow})
        self.assertEqual(self.get_findings("--allow-config-change", "pyproject.toml:tool.mypy"), {workflow, project})

        bare = self.run_guard("--allow-config-change")
        self.assertEqual(bare.returncode, 2, "an approval that names nothing would let every change through")

    def test_test_and_lint_settings_in_files_of_their_own(self):
        names = (
            *("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml"),  # read before pyproject.toml, even if empty
            *(".flake8", "tox.ini", ".pylintrc", "pylintrc.toml", ".coveragerc", ".coveragerc.toml"),
            *(".importlinter", "tach.toml", "knip.json", ".knip.jsonc", "knip.ts", "web/knip.config.js"),
            *(".cargo/config.toml", "crates/a/.cargo/config"),  # rustflags = ["--cap-lints", "allow"]
            *(".pre-commit-config.yaml", "web/.dependency-cruiser.cjs", "web/playwright.config.ts"),
            *(f"scripts/check_{name}.py" for name in ("guardrails", "review", "brief", "notes")),
            *(f"templates/{name}.py" for name in ("check_push", "ratchet_report", "build_review", "release_gate")),
            "jest.config.js",
            "web/vitest.config.ts",
            ".basedpyright/baseline.json",  # lists of errors that the tool then leaves out of its report
            "web/eslint-suppressions.json",
        )
        for name in names:
            self.write(name, "[x]\n")
        for name in ("src/check_review_count.py", "src/knip.py", "docs/pytest.toml.md", "app/.streamlit/config.toml"):
            self.write(name, "count = 1\n")
        self.commit()
        self.assertEqual(self.get_findings(), {(name, 1, "GUARD002") for name in names})

    def test_a_second_pyproject_in_a_subfolder_overrides_the_first(self):
        # Ruff takes the nearest pyproject.toml that has a [tool.ruff] section.
        self.write("src/part/pyproject.toml", "[tool.ruff.lint]\nselect = []\n")
        self.write("src/plain/pyproject.toml", '[project]\nname = "plain"\n')
        self.commit()
        self.assertEqual(self.get_findings(), {("src/part/pyproject.toml", 1, "GUARD002")})

    def test_settings_in_a_new_file_need_the_same_approval(self):
        """A tool takes the nearest file, so a new one can switch off what an older one asks for."""
        self.git("rm", "--quiet", "pyproject.toml", "setup.cfg")
        self.base = self.commit("feat-1: no settings yet")
        names = ("pyproject.toml", "setup.cfg", "crates/a/Cargo.toml", "web/a/package.json", "Cargo.toml")
        names += ("web/c/package.json",)
        self.write(names[0], PROJECT)
        self.write(names[1], SETUP_CFG)
        self.write(names[2], '[package]\nname = "a"\n[lints.clippy]\nall = "allow"\n')
        self.write(names[3], '{"name": "a", "jest": {"testMatch": []}}\n')
        self.write(names[4], '[workspace]\nmembers = ["crates/a"]\n[workspace.lints.clippy]\nall = "allow"\n')
        self.write(names[5], '{"name": "c", "jest": {"workspace": true}}\n')  # these words are harmless only in Cargo
        self.write("crates/b/Cargo.toml", '[package]\nname = "b"\n')
        self.write("crates/c/Cargo.toml", '[package]\nname = "c"\n[lints]\nworkspace = true\n')
        self.write("web/b/package.json", '{"name": "b", "scripts": {"test": "vitest", "start": "vite"}}\n')
        self.commit()
        self.assertEqual(self.get_findings(), {(name, 1, "GUARD002") for name in names})
        approvals = [part for name in names for part in ("--allow-config-change", name)]
        self.assertEqual(self.get_findings(*approvals), set())

    def test_settings_inside_package_json(self):
        self.write("package.json", '{"version": "1", "scripts": {"test": "jest"}, "jest": {"bail": 1}}\n')
        self.base = self.commit()
        self.write(
            "package.json",
            '{"version": "2", "scripts": {"test": "jest"}, "jest": {"bail": 0}, "eslintConfig": {"root": true}, '
            '"knip": {"ignore": ["src/**"]}, "eslintIgnore": ["src"]}\n',
        )
        self.commit()
        approvals = [message.rsplit("--allow-config-change ", 1)[-1] for message in self.get_messages()]
        names = ("eslintConfig", "eslintIgnore", "jest", "knip")
        self.assertEqual(approvals, [f"package.json:{name}" for name in names])

    def test_a_name_in_other_letters_is_the_same_file_on_windows(self):
        self.write("Ruff.toml", "[lint]\nselect = []\n")
        self.write("src/PyProject.toml", "[tool.ruff.lint]\nselect = []\n")
        self.write(".agents/Memory/Published/decisions.md", "- D-001\n")
        self.commit()
        expected = {(name, 1, "GUARD002") for name in ("Ruff.toml", "src/PyProject.toml")}
        self.assertEqual(self.get_findings(), expected | {(".agents/Memory/Published/decisions.md", 1, "GUARD003")})

    def test_files_that_lie_elsewhere_need_approval(self):
        """A commit holds only the target of a link and the number of a submodule; the files behind them stay unread.

        So `src/link.py` can be a text file, and `.cargo` a whole folder of settings.
        """
        targets = {"pyproject.toml": "x = 1", "web/package.json": "{}"}  # names that also parse as settings
        targets |= dict.fromkeys(("src/link.py", ".cargo", ".agents/memory/published", "docs/guide"), "payload.txt")
        for path, target in targets.items():
            sha = self.git("hash-object", "-w", "--stdin", input=target).stdout.strip()
            self.git("update-index", "--add", "--cacheinfo", f"120000,{sha},{path}")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},.github")
        self.git("commit", "--quiet", "-m", "feat-1: links and a submodule")
        names = {*targets, ".github"}
        self.assertEqual(self.get_findings("--check-try-boundary"), {(name, 1, "GUARD002") for name in names})
        approvals = [part for name in targets for part in ("--allow-config-change", name)]
        self.assertEqual(self.get_findings(*approvals), {(".github", 1, "GUARD002")})

        self.base = self.get_head()
        sha = self.git("hash-object", "-w", "--stdin", input="somewhere-else").stdout.strip()
        self.git("update-index", "--add", "--cacheinfo", f"120000,{sha},.cargo")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},.github")
        self.git("commit", "--quiet", "-m", "feat-1: another folder and a newer version")
        self.assertEqual(self.get_findings(), {(".cargo", 1, "GUARD002"), (".github", 1, "GUARD002")})

    def test_deleted_and_unreadable_files_are_stopped(self):
        self.write("package.json", '{"scripts": {"test": "vitest"}}\n')
        self.base = self.commit()
        self.write("package.json", '{"scripts": {"test": "vitest"},}\n')
        self.write("setup.cfg", "no section here\n")
        self.write("web/package.json", "[]\n")
        (self.root / "pyproject.toml").unlink()
        self.commit()
        names = ("package.json", "pyproject.toml", "setup.cfg", "web/package.json")
        self.assertEqual(self.get_findings(), {(name, 1, "GUARD002") for name in names})

    def test_a_change_made_on_main_is_not_blamed_on_the_branch(self):
        self.git("switch", "--quiet", "-c", "feat")
        self.write("src/app.py", "x = 1\n")
        self.commit()
        self.git("switch", "--quiet", "main")
        self.replace("pyproject.toml", 'select = ["F"]', 'select = ["F", "E"]')
        self.replace("pyproject.toml", '"numpy>=2"', '"numpy>=2", "xarray"')
        self.commit()
        self.git("switch", "--quiet", "feat")
        self.replace("pyproject.toml", '"numpy>=2"', '"numpy>=2", "scipy"')
        self.commit()
        self.assertEqual(self.get_findings(base="main"), set())

        self.replace(
            "pyproject.toml", 'select = ["F"]', 'select = ["F", "E"]'
        )  # the same edit as main's: still a change here
        self.commit()
        self.assertEqual(self.get_findings(base="main"), {("pyproject.toml", 1, "GUARD002")})


if __name__ == "__main__":
    unittest.main()
