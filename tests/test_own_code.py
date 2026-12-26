"""The harness obeys its own gate, so a project that copies the scripts gets no findings for them."""

import shutil
import unittest

from harness_support import ROOT, GateTestCase, import_script


class OwnCodeTests(GateTestCase):
    def test_every_file_passes_as_if_it_were_new(self):
        self.git("rm", "--quiet", "-r", "scripts")
        base = self.commit("feat-1: no scripts yet")
        for folder in ("scripts", "templates", "tests"):
            shutil.copytree(ROOT / folder, self.root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        self.commit()
        findings = self.get_findings("--check-test-try", "--check-try-boundary", base=base)
        protected = {path for path, _, code in findings if code == "GUARD002"}
        self.assertEqual({finding for finding in findings if finding[2] != "GUARD002"}, set())
        self.assertTrue(protected, "the guard scripts themselves always need an approval")
        self.assertTrue(all(path.startswith(("scripts/", "templates/")) for path in protected), protected)

    def test_three_scripts_look_for_the_same_home_folders(self):
        """Projects copy these scripts one by one, so none of them can import the two lines from another."""
        scripts = [import_script(name) for name in ("check_push", "check_review", "lint_harness")]
        self.assertEqual(len({(script.DRIVE, script.WSL) for script in scripts}), 1)


if __name__ == "__main__":
    unittest.main()
