"""`wsl_agent.sh codex-impl`: headless Codex that may write the project, with the known `codex exec` traps closed
(docs/CODEX-ENGINEERING.md §8). A fake `codex` on PATH records how it was called."""

import functools
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from harness_support import REQUIRE_TOOLS, ROOT, import_script

SCRIPT = ROOT / "scripts/wsl_agent.sh"
NATIVE = sys.platform.startswith("linux")
MARKER = "Khuyến nghị: xong"
APP_ERROR = "2026-12-16T12:15:21.050383Z ERROR codex_app_server::bespoke_event_handling: client approval request failed"
TOOL_ERROR = (r'2026-12-16T12:15:21.052677Z ERROR codex_core::tools::router: error=exec_command failed: '
              r'CreateProcess { message: "Rejected(\"approval request failed\")" }')
USAGE_LIMIT = "ERROR: You've hit your usage limit. Upgrade to Pro or try again later."
MODEL_REFUSED = "ERROR: The 'model-x' model is not supported when using Codex with a ChatGPT account."
TOOL_DENIED = ('jetski: no output produced — a tool required the "command" permission that headless mode cannot '
               "prompt for, so it was auto-denied.")

FAKE_CODEX = r"""#!/bin/bash
# Record argv one per line, and where stdin points, then write the final report given by -o.
log="$FAKE_LOG"; : > "$log"
for a in "$@"; do printf '%s\n' "$a" >> "$log"; done
printf 'stdin=%s\n' "$(readlink /proc/self/fd/0)" >> "$log"
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2;; *) shift;; esac; done
[ -n "${FAKE_STDERR:-}" ] && echo "$FAKE_STDERR" >&2
printf '%s\n%s\n' "$(printf 'report line %.0s' {1..30})" "${FAKE_REPORT_END-Khuyến nghị: xong}" > "$out"
exit "${FAKE_EXIT:-0}"
"""
FAKE_AGY = r"""#!/bin/bash
[ -n "${FAKE_STDERR:-}" ] && echo "$FAKE_STDERR" >&2
[ -n "${FAKE_REPORT_END-x}" ] && printf '%s\n%s\n' "$(printf 'report line %.0s' {1..30})" "Khuyến nghị: xong"
exit "${FAKE_EXIT:-0}"
"""


def wsl(*args: str, timeout: int = 120, cwd: Path | None = None) -> subprocess.CompletedProcess:
    prefix = [] if NATIVE else ["wsl", "-d", "Ubuntu-D", "--exec"]
    return subprocess.run([*prefix, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd)


def lin(path: Path) -> str:
    if NATIVE:
        return str(path)
    return wsl("wslpath", "-u", str(path)).stdout.strip()


@functools.cache
def runner_ready() -> bool:
    """Linux runs the script natively. On Windows wsl.exe alone is not enough: it can be installed with no
    distribution (a CI runner, say), and then every `wsl -d Ubuntu-D` call exits 127 instead of skipping."""
    if NATIVE:
        return True
    if shutil.which("wsl") is None:
        return False
    return subprocess.run(["wsl", "-d", "Ubuntu-D", "--exec", "true"], capture_output=True,
                          timeout=60).returncode == 0


class CodexImplCase(unittest.TestCase):
    """Fixture only: a workdir, a brief, a fake codex and a runner. Holds no tests."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not runner_ready():
            if REQUIRE_TOOLS:
                raise cls.failureException("HARNESS_REQUIRE_TOOLS=1 requires Linux or WSL Ubuntu-D")
            raise unittest.SkipTest("needs Linux or WSL Ubuntu-D")

    def setUp(self):
        self.tmp = TemporaryDirectory(ignore_cleanup_errors=True)  # WSL may close it late
        root = Path(self.tmp.name)
        self.work, self.extra, self.bin = root / "work", root / "specs", root / "bin"
        for d in (self.work, self.extra, self.bin):
            d.mkdir()
        self.brief = self.extra / "brief.md"
        self.brief.write_text("do it\n", encoding="utf-8")
        self.report = root / "out" / "report.md"
        self.argv_log = root / "argv.txt"
        (self.bin / "codex").write_bytes(FAKE_CODEX.encode())
        (self.bin / "agy").write_bytes(FAKE_AGY.encode())

    def tearDown(self):
        self.tmp.cleanup()

    def run_impl(self, *args: str, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess:
        extra_env = [f"{k}={v}" for k, v in env.items()]
        # WSL_AGENT_CODEX points at the fake: the script puts ~/.local/bin (the real codex) first on PATH.
        fake = f"{lin(self.bin)}/codex"
        cmd = f'chmod +x "{fake}" && exec bash "$0" "$@"'
        return wsl("env", f"FAKE_LOG={lin(self.argv_log)}", f"WSL_AGENT_CODEX={fake}", "AGM_TASK=", *extra_env,
                   "bash", "-c", cmd, lin(SCRIPT), "codex-impl", *args, cwd=cwd)

    def argv(self) -> list[str]:
        return self.argv_log.read_text(encoding="utf-8").splitlines()


class CodexImplTests(CodexImplCase):
    def test_impl_passes_workdir_add_dirs_and_closed_stdin(self):
        done = self.run_impl(str(self.work), str(self.brief), str(self.report), "model-x", str(self.extra))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        argv = self.argv()
        self.assertEqual(argv[0], "exec")
        self.assertEqual(argv[argv.index("-C") + 1], lin(self.work))
        self.assertEqual(argv[argv.index("--add-dir") + 1], lin(self.extra))
        self.assertEqual(argv[argv.index("-m") + 1], "model-x")
        self.assertIn("--skip-git-repo-check", argv)
        self.assertIn(lin(self.brief), " ".join(argv))
        self.assertIn("stdin=/dev/null", argv)
        self.assertIn(MARKER, self.report.read_text(encoding="utf-8"))

    def test_impl_never_uses_profile_or_sandbox_flags(self):
        # The default permission profile (`secrets`) applies; `-p` or `--sandbox` would replace or weaken it.
        done = self.run_impl(str(self.work), str(self.brief), str(self.report))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        argv = self.argv()
        for flag in ("-p", "--profile", "--sandbox", "-s", "--dangerously-bypass-approvals-and-sandbox"):
            self.assertNotIn(flag, argv)
        self.assertNotIn("-m", argv)

    def test_impl_refuses_home_as_workdir(self):
        home = wsl("bash", "-c", "printf %s \"$HOME\"").stdout.strip()
        done = self.run_impl(home, str(self.brief), str(self.report))
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("HOME", done.stderr)
        self.assertFalse(self.argv_log.exists())

    def test_impl_refuses_missing_brief(self):
        done = self.run_impl(str(self.work), str(self.extra / "nope.md"), str(self.report))
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertFalse(self.argv_log.exists())

    def test_impl_ignores_approval_text_in_cat_output(self):
        log = ("exec\n/bin/bash -lc 'cat report.md' in /work\n succeeded in 3ms:\n"
               "ERROR: approval request failed\n" + APP_ERROR + "\n" + TOOL_ERROR)
        done = self.run_impl(str(self.work), str(self.brief), str(self.report),
                             FAKE_STDERR=log)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("codex-impl: OK", done.stdout)
        self.assertNotIn("INCOMPLETE", done.stdout)

    def test_impl_detects_rejection_after_cat_and_new_block(self):
        for idx, header in enumerate(("user", "exec", "codex", "thinking", "tokens used", "file update",
                                      "apply patch", "apply_patch", "patch: completed", "web search: query",
                                      "tool server.action({})")):
            with self.subTest(header=header):
                report = Path(self.tmp.name) / f"out-{idx}" / "report.md"
                log = ("exec\n/bin/bash -lc 'cat report.md' in /work\n succeeded in 3ms:\n"
                       f"nội dung\n{header}\n{APP_ERROR}")
                done = self.run_impl(str(self.work), str(self.brief), str(report), FAKE_STDERR=log)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn("INCOMPLETE", done.stdout)
                self.assertNotIn("codex-impl: OK", done.stdout)

    def test_impl_rejected_approval_is_incomplete_even_on_exit_zero(self):
        for idx, error in enumerate((APP_ERROR, " exited 1:\n" + TOOL_ERROR)):
            with self.subTest(error=error):
                report = Path(self.tmp.name) / f"rej-{idx}" / "report.md"
                log = "exec\n/bin/bash -lc 'make test' in /work\n" + error
                done = self.run_impl(str(self.work), str(self.brief), str(report), FAKE_STDERR=log)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn("INCOMPLETE", done.stdout)
                self.assertNotIn("codex-impl: OK", done.stdout)
                self.assertIn("--add-dir", done.stdout)

    def test_impl_strips_openai_prefix_from_model(self):
        done = self.run_impl(str(self.work), str(self.brief), str(self.report), "openai/gpt-6.3-astra")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        argv = self.argv()
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-6.3-astra")

    def test_impl_refuses_preexisting_output_file(self):
        self.report.parent.mkdir(parents=True, exist_ok=True)
        self.report.write_text("stale verdict\nKhuyến nghị: ok\n", encoding="utf-8")
        done = self.run_impl(str(self.work), str(self.brief), str(self.report))
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("already exists", done.stderr)
        self.assertFalse(self.argv_log.exists())

    def test_impl_agm_finish_records_failed_on_incomplete(self):
        agm_log = Path(self.tmp.name) / "agm.txt"
        fake_agm = self.bin / "agm.exe"
        fake_agm.write_bytes(
            (
                "#!/bin/bash\n"
                'printf "%s\\n" "$*" >> "$FAKE_AGM_LOG"\n'
                'if [ "$1" = "run" ] && [ "$2" = "start" ]; then echo \'{"id":42}\'; fi\n'
            ).encode()
        )
        done = wsl(
            "env", f"FAKE_LOG={lin(self.argv_log)}", f"FAKE_AGM_LOG={lin(agm_log)}",
            f"WSL_AGENT_CODEX={lin(self.bin)}/codex", f"AGM_EXE={lin(fake_agm)}", "AGM_TASK=t-1",
            f"FAKE_STDERR={APP_ERROR}",
            "bash", "-c", f'chmod +x "{lin(self.bin)}/codex" "{lin(fake_agm)}" && exec bash "$0" "$@"',
            lin(SCRIPT), "codex-impl", str(self.work), str(self.brief), str(self.report),
        )
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertNotIn("codex-impl: OK", done.stdout)
        lines = agm_log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(any("--status failed --reason exit --exit 1 42" in line for line in lines), lines)

    def test_impl_fails_without_final_recommendation(self):
        done = self.run_impl(str(self.work), str(self.brief), str(self.report), FAKE_REPORT_END="")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)

    def test_impl_names_a_refused_model(self):
        done = self.run_impl(str(self.work), str(self.brief), str(self.report), FAKE_EXIT="1", FAKE_STDERR=MODEL_REFUSED)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("model refused", done.stdout)

    def test_impl_reports_codex_exit_code(self):
        done = self.run_impl(str(self.work), str(self.brief), str(self.report), FAKE_EXIT="7")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("exit=7", done.stdout)


class CodexImplFrictionTests(CodexImplCase):
    """A failed run appends one `friction:` line so templates/ratchet_report.py --logs can count recurring runtime
    failures (Downward Ratchet). Destination, first match wins: WSL_AGENT_TASK_LOG; the log of the task (AGM_TASK, or
    `task_id:` of the brief) in <workdir>/.agents/log, or in ../log beside a brief of .agents/tasks; else
    <report dir>/friction.log. Never creates folders in the workdir (it may be a public repository)."""

    LINE_RE = r"^- friction: {slug} exit={exit} model={model} brief=brief\.md ts=\d{{4}}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"

    def setUp(self):
        super().setUp()
        self.task_log = self.work / ".agents" / "log" / "t-1.md"
        self.task_log.parent.mkdir(parents=True)

    def run_task(self, report: Path, *extra: str, task: str = "t-1", **env: str) -> subprocess.CompletedProcess:
        # AGM_EXE points nowhere so agm_run.sh never records a real run.
        return self.run_impl(str(self.work), str(self.brief), str(report), *extra, AGM_TASK=task,
                             AGM_EXE="/nonexistent/agm.exe", **env)

    @staticmethod
    def frictions(path: Path) -> list[str]:
        if not path.exists():
            return []
        return [line for line in path.read_text(encoding="utf-8").splitlines() if "friction:" in line]

    def test_each_failed_outcome_records_its_slug(self):
        cases = {
            "codex-approval-rejected": ("0", {"FAKE_STDERR": APP_ERROR}),
            "codex-timeout": ("124", {"FAKE_EXIT": "124"}),
            "codex-usage-limit": ("1", {"FAKE_EXIT": "1", "FAKE_STDERR": USAGE_LIMIT}),
            "codex-model-refused": ("1", {"FAKE_EXIT": "1", "FAKE_STDERR": MODEL_REFUSED}),
            "codex-exit-nonzero": ("7", {"FAKE_EXIT": "7"}),
            "codex-no-verdict": ("0", {"FAKE_REPORT_END": ""}),
        }
        for idx, (slug, (code, env)) in enumerate(cases.items()):
            with self.subTest(slug=slug):
                self.task_log.write_text("# t-1\n", encoding="utf-8")
                done = self.run_task(Path(self.tmp.name) / f"fr-{idx}" / "report.md", "model-x", **env)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                lines = self.frictions(self.task_log)
                self.assertEqual(len(lines), 1, lines)
                self.assertRegex(lines[0], self.LINE_RE.format(slug=slug, exit=code, model="model-x"))

    def test_friction_line_omits_raw_output(self):
        self.task_log.write_text("# t-1\n", encoding="utf-8")
        self.run_task(self.report, FAKE_EXIT="7", FAKE_STDERR="token=SECRET123 /home/u/.codex/auth.json")
        text = self.task_log.read_text(encoding="utf-8")
        self.assertNotIn("SECRET123", text)
        self.assertRegex(self.frictions(self.task_log)[0],
                         self.LINE_RE.format(slug="codex-exit-nonzero", exit="7", model="default"))

    def test_success_records_no_friction(self):
        self.task_log.write_text("# t-1\n", encoding="utf-8")
        done = self.run_task(self.report)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.task_log.read_text(encoding="utf-8"), "# t-1\n")
        self.assertFalse((self.report.parent / "friction.log").exists())

    def test_friction_appends_and_keeps_existing_log(self):
        self.task_log.write_text("# t-1\n- skills_applied: none\n", encoding="utf-8")
        self.run_task(self.report, FAKE_EXIT="7")
        text = self.task_log.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# t-1\n- skills_applied: none\n"), text)
        self.assertEqual(len(self.frictions(self.task_log)), 1)

    def test_explicit_task_log_wins_over_agents_log(self):
        # str(target) is a Windows path when the suite runs on Windows: the script must convert it.
        for idx, form in enumerate((lin, str)):
            with self.subTest(form=form.__name__):
                target = Path(self.tmp.name) / f"elsewhere-{idx}" / "frictions.md"
                target.parent.mkdir()
                self.run_task(Path(self.tmp.name) / f"ex-{idx}" / "report.md", FAKE_EXIT="7",
                              WSL_AGENT_TASK_LOG=form(target))
                self.assertEqual(len(self.frictions(target)), 1)
                self.assertFalse(self.task_log.exists())

    def test_usage_limit_needs_nonzero_exit_and_loses_to_timeout(self):
        cases = (("codex-timeout", {"FAKE_EXIT": "124", "FAKE_STDERR": USAGE_LIMIT}),
                 ("codex-approval-rejected", {"FAKE_STDERR": USAGE_LIMIT + "\n" + APP_ERROR}))
        for idx, (slug, env) in enumerate(cases):
            with self.subTest(slug=slug):
                self.task_log.write_text("# t-1\n", encoding="utf-8")
                self.run_task(Path(self.tmp.name) / f"ul-{idx}" / "report.md", **env)
                self.assertRegex(self.frictions(self.task_log)[0], rf"^- friction: {slug} ")
        self.task_log.write_text("# t-1\n", encoding="utf-8")
        done = self.run_task(Path(self.tmp.name) / "ul-ok" / "report.md", FAKE_STDERR=USAGE_LIMIT)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.frictions(self.task_log), [])

    def test_usage_limit_text_in_earlier_output_is_not_a_usage_limit(self):
        # Codex printed a file holding the phrase, worked on, then failed for another reason.
        log = "exec\ncat notes.md\n succeeded in 3ms:\n" + USAGE_LIMIT + "\n" + "\n".join(
            f"codex\nstep {n}" for n in range(10))
        self.run_task(self.report, FAKE_EXIT="7", FAKE_STDERR=log)
        self.assertRegex(self.frictions(self.task_log)[0], r"^- friction: codex-exit-nonzero ")

    def test_unwritable_destination_warns_and_still_fails_the_run(self):
        done = self.run_task(self.report, FAKE_EXIT="7",
                             WSL_AGENT_TASK_LOG=lin(Path(self.tmp.name) / "missing" / "log.md"))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("cannot record friction codex-exit-nonzero", done.stderr)

    def test_recorded_model_drops_openai_prefix(self):
        self.run_task(self.report, "openai/model-x", FAKE_EXIT="7")
        self.assertRegex(self.frictions(self.task_log)[0],
                         self.LINE_RE.format(slug="codex-exit-nonzero", exit="7", model="model-x"))

    def test_log_without_final_newline_still_gets_its_own_line(self):
        self.task_log.write_text("# t-1\n- skills_applied: none", encoding="utf-8")
        self.run_task(self.report, FAKE_EXIT="7")
        lines = self.task_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[1], "- skills_applied: none")
        self.assertRegex(lines[2], r"^- friction: codex-exit-nonzero ")

    def test_existing_agents_log_wins_over_report_dir(self):
        self.run_task(self.report, FAKE_EXIT="7")
        self.assertEqual(len(self.frictions(self.task_log)), 1)
        self.assertFalse((self.report.parent / "friction.log").exists())

    def test_report_dir_fallback_without_task_or_agents_log(self):
        for idx, (task, drop_agents) in enumerate((("", False), ("t-1", True))):
            with self.subTest(task=task, drop_agents=drop_agents):
                if drop_agents:
                    shutil.rmtree(self.work / ".agents")
                report = Path(self.tmp.name) / f"fb-{idx}" / "report.md"
                done = self.run_task(report, task=task, FAKE_EXIT="7")
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertEqual(len(self.frictions(report.parent / "friction.log")), 1)
                self.assertFalse(self.task_log.exists())
        # The workdir gains no folder: it may be a public repository.
        self.assertFalse((self.work / ".agents").exists())

    def test_the_task_id_of_the_brief_names_the_log(self):
        self.brief.write_bytes(b"\xef\xbb\xbftask_id: t-9\r\nowner: worker\r\n")  # as PowerShell 5 writes it
        done = self.run_task(self.report, task="", FAKE_EXIT="7")
        log = self.task_log.with_name("t-9.md")
        self.assertEqual(len(self.frictions(log)), 1, done.stdout + done.stderr)
        self.assertIn(f"recorded codex-exit-nonzero in {lin(self.work)}/.agents/log/t-9.md", done.stdout)

    def test_the_log_beside_the_brief_is_used_when_the_workdir_has_none(self):
        shutil.rmtree(self.work / ".agents")
        project = Path(self.tmp.name) / "project" / ".agents"
        for name in ("tasks", "log"):
            (project / name).mkdir(parents=True)
        self.brief = project / "tasks" / "t-9.md"
        for idx, text in enumerate(("task_id: t-9\n", "# A brief without the field has the name of its task\n"), 1):
            self.brief.write_text(text, encoding="utf-8")
            self.run_task(self.report.with_name(f"report-{idx}.md"), task="", FAKE_EXIT="7")
            self.assertEqual(len(self.frictions(project / "log" / "t-9.md")), idx, text)
        self.assertFalse((self.work / ".agents").exists())

    def test_relative_paths_count_from_where_the_script_was_started(self):
        """Codex runs in the workdir, so a relative name of the brief would mean another file there, or none."""
        project = Path(self.tmp.name) / "project"
        for name in (".agents/tasks", ".agents/log", "wt"):
            (project / name).mkdir(parents=True)
        (project / ".agents/tasks/t-9.md").write_text("# A brief\n", encoding="utf-8")
        done = self.run_impl("wt", ".agents/tasks/t-9.md", "out/report.md", cwd=project,
                             AGM_EXE="/nonexistent/agm.exe", FAKE_EXIT="7")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        argv, here = self.argv(), lin(project)
        self.assertEqual(argv[argv.index("-C") + 1], f"{here}/wt")
        self.assertEqual(argv[argv.index("-o") + 1], f"{here}/out/report.md", "Codex may count from its workdir")
        self.assertIn(f"Read {here}/.agents/tasks/t-9.md and", " ".join(argv))
        self.assertTrue((project / "out/report.md").is_file())
        self.assertEqual(len(self.frictions(project / ".agents/log/t-9.md")), 1, done.stdout)

    def test_an_empty_shell_variable_is_not_the_folder_where_the_caller_stands(self):
        """Codex may write in the workdir and in each extra folder, so none of them may come from a mistake."""
        here = self.work.parent
        (here / "BRIEF.md").write_text("read it\n", encoding="utf-8")
        work, brief, report = str(self.work), str(self.brief), str(self.report)
        for args in (("", brief, report), (work, "", report), (work, brief, ""), (work, brief, report, "", "")):
            with self.subTest(args=[Path(arg).name for arg in args]):
                done = self.run_impl(*args, cwd=here)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("empty path", done.stderr)
        fake = f"{lin(self.bin)}/codex"
        for mode, *args in (
            ("codex", "", "out.md", "model-x"), ("codex", ".", "", "model-x"),
            ("agy", "", "out.md", "model-x"), ("agy", ".", "", "model-x"),
            ("pair", "", ".", "out", "model-x"), ("pair", ".", "", "out", "model-x"), ("pair", ".", ".", "", "model-x"),
        ):
            with self.subTest(mode=mode, args=args):
                done = wsl("env", f"FAKE_LOG={lin(self.argv_log)}", f"WSL_AGENT_CODEX={fake}", f"WSL_AGENT_AGY={fake}",
                           "bash", lin(SCRIPT), mode, *args, cwd=here)
                self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("empty path", done.stderr)
                self.assertFalse(self.argv_log.exists(), "nothing was started")

    def test_a_task_id_cannot_leave_the_log_folder(self):
        self.brief.write_text("task_id: ../../outside\n", encoding="utf-8")
        self.run_task(self.report, task="", FAKE_EXIT="7")
        self.assertEqual(len(self.frictions(self.report.parent / "friction.log")), 1)
        self.assertEqual(list(Path(self.tmp.name).rglob("outside*")), [])

    def test_ratchet_report_counts_recorded_friction(self):
        for idx in range(2):
            self.run_task(Path(self.tmp.name) / f"rr-{idx}" / "report.md", FAKE_STDERR=APP_ERROR)
        result = import_script("ratchet_report").scan_logs(self.task_log.parent, threshold=2)
        self.assertEqual([(f["friction"], f["count"]) for f in result["frictions"]],
                         [("codex-approval-rejected", 2)])
        self.assertEqual(len(result["friction_candidates"]), 1)


class ReaderFrictionTests(CodexImplCase):
    """The read-only modes `codex` and `agy` name the reason of a failed run, and say where they wrote it down."""

    def run_reader(self, mode: str, out: Path, *, brief: str = "", cwd: Path | None = None,
                   **env: str) -> subprocess.CompletedProcess:
        (self.extra / "BRIEF.md").write_text("read it\n", encoding="utf-8")
        folder = lin(self.bin)
        cmd = f'chmod +x "{folder}/codex" "{folder}/agy" && exec bash "$0" "$@"'
        fakes = (f"FAKE_LOG={lin(self.argv_log)}", f"WSL_AGENT_CODEX={folder}/codex", f"WSL_AGENT_AGY={folder}/agy")
        return wsl("env", *fakes, "AGM_TASK=", *(f"{name}={value}" for name, value in env.items()),
                   "bash", "-c", cmd, lin(SCRIPT), mode, brief or str(self.extra), str(out), "model-x", cwd=cwd)

    def test_each_failed_reading_records_its_reason(self):
        limit = {"FAKE_EXIT": "1", "FAKE_STDERR": USAGE_LIMIT}
        refused = {"FAKE_EXIT": "1", "FAKE_STDERR": MODEL_REFUSED}
        denied = {"FAKE_REPORT_END": "", "FAKE_STDERR": TOOL_DENIED}
        for mode, slug, env, words in (
            ("codex", "codex-usage-limit", limit, "usage limit"),
            ("codex", "codex-model-refused", refused, "model refused"),
            ("codex", "codex-no-verdict", {"FAKE_REPORT_END": ""}, "unusable verdict"),
            ("agy", "agy-tool-denied", denied, "a tool was denied"),
            ("agy", "agy-timeout", {"FAKE_EXIT": "124"}, "timeout"),
            ("agy", "agy-exit-nonzero", {"FAKE_EXIT": "3"}, "exit=3"),
        ):
            with self.subTest(slug=slug):
                folder = Path(self.tmp.name) / slug
                done = self.run_reader(mode, folder / "out.md", **env)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn(words, done.stdout)
                self.assertIn(f"recorded {slug} in {lin(folder)}/friction.log", done.stdout)
                line = (folder / "friction.log").read_text(encoding="utf-8")
                self.assertRegex(line, rf"^- friction: {slug} exit=\d+ model=model-x brief=specs/BRIEF\.md ts=\S+Z\n$")

    def test_relative_paths_count_from_where_the_script_was_started(self):
        for mode in ("codex", "agy"):
            with self.subTest(mode=mode):
                done = self.run_reader(mode, Path(f"out/{mode}.md"), brief="specs", cwd=self.extra.parent)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn(MARKER, (self.extra.parent / f"out/{mode}.md").read_text(encoding="utf-8"))
        argv = self.argv()
        self.assertEqual(argv[argv.index("-o") + 1], f"{lin(self.extra.parent)}/out/codex.md")
        written = {path.name.lower() for path in self.extra.iterdir()} - {"brief.md"}
        self.assertEqual(written, set(), "nothing goes into the folder of the brief")

    @unittest.skipIf(NATIVE, "Windows sees the files of WSL under such names")
    def test_a_wsl_folder_as_windows_names_it(self):
        for number, server in enumerate(("wsl.localhost", "wsl$")):
            with self.subTest(server=server):
                folder = rf"\\{server}\Ubuntu-D" + lin(self.extra.parent).replace("/", "\\")
                done = self.run_reader("agy", Path(rf"{folder}\out\{number}.md"), brief=rf"{folder}\specs")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertTrue((self.extra.parent / f"out/{number}.md").is_file())

    def test_a_usable_reading_records_nothing(self):
        for mode in ("codex", "agy"):
            with self.subTest(mode=mode):
                out = Path(self.tmp.name) / f"ok-{mode}" / "out.md"
                done = self.run_reader(mode, out, FAKE_STDERR=TOOL_DENIED)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn(f"{mode}: OK", done.stdout)
                self.assertFalse((out.parent / "friction.log").exists())


class AgmRunTests(CodexImplCase):
    def test_agm_is_found_on_path_and_its_absence_is_no_error(self):
        (self.bin / "agm.exe").write_bytes(b"#!/bin/bash\n")
        folder = lin(self.bin)
        script = lin(ROOT / "scripts/agm_run.sh")
        shown = wsl("env", "-u", "AGM_EXE", f"PATH={folder}:/usr/bin:/bin", "bash", "-c",
                    f'set -eu; chmod +x "{folder}/agm.exe"; source "{script}"; printf %s "$AGM_EXE"')
        self.assertEqual((shown.returncode, shown.stdout), (0, f"{folder}/agm.exe"), shown.stderr)
        absent = wsl("env", "-u", "AGM_EXE", "PATH=/usr/bin:/bin", "bash", "-c",
                     f'set -eu; source "{script}"; AGM_TASK=t-1; agm_start codex m title /tmp; printf "[%s]" "$AGM_EXE"')
        self.assertEqual((absent.returncode, absent.stdout), (0, "[]"), absent.stderr)


if __name__ == "__main__":
    unittest.main()
