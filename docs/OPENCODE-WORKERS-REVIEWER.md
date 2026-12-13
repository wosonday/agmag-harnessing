# OpenCode v2 Guide — Free Workers, Explore & Multi-Model Routing

OpenCode v2 runs the read-only `explore` and narrow `worker-fast` roles on **OpenCode Free** (`opencode/deepseek-v4.1-flash-free`) in task worktrees. The `auditor` uses scripts/CI for deterministic checks. Medium and strong implementation tasks route to **`agy` (effort `medium`)** and **Codex (`openai/gpt-6.1-sol`)**; independent review routes to **`agy` (`gemini-4-hydrogen-high` → `gemini-4-neon-high`)** with read-only **Codex** as the cross-family fallback. *(OpenCode Go is retired from default routing; keep Extra Usage / pay-as-you-go disabled on the OpenCode console, and run `agm quota forget opencode-go` once the subscription ends.)*

## 1. Installation & Windows 11 Gotchas (verified on v2.3.2)

1. Install v2 via:
   ```powershell
   npm install -g @opencode/cli
   opencode --version                 # must be 2.x (npm package "opencode-ai" is legacy v1)
   ```
   Verify in **both PowerShell and Git Bash** so you don't accidentally invoke a legacy v1 binary in `~/.opencode/bin`.
2. Enable auto-update: set `"update": "auto"` in `~/.config/opencode/opencode.json`.
3. **Fully quit OpenCode before upgrading:** the background `opencode serve --service` locks `.exe`, causing `npm i -g` / `opencode upgrade` to hang or delete the `opencode` command.
4. **v2 stores credentials in SQLite (`~/.local/share/opencode/opencode.db`), not `auth.json`:** check authenticated providers with `opencode auth list`, and switch between multiple stored credentials for a provider (such as two OpenAI accounts) with `opencode auth switch <provider> "<label>"`. Note that `auth list` does not mark which credential is currently active, and `auth switch` changes the machine-wide active credential in `opencode.db` rather than per-session ([Codex switching guide](CODEX-ENGINEERING.md#switching-openai-accounts-in-opencode-v242), [Windows runtime](WINDOWS-AGENT-RUNTIME.md#2-opencode-run-is-non-interactive)). `agm` opens `opencode.db` in `READ_ONLY` mode and reads only session/message tables—never `credential`/`account`.

---

## 2. Current Routing: OpenCode Free, Agy Medium, Codex and Scripts/CI

For the [four-role team](AGM-TEAM.md), OpenCode Free handles `explore` and narrow `worker-fast` leaf tasks with tests; medium and strong coding tasks route to **`agy` effort `medium`** (`gemini-4-hydrogen-medium` / `gemini-4-neon-medium`) and **Codex (`openai/gpt-6.1-sol`)**. Use scripts for deterministic work. Pin the full ID per run; this table is dispatch policy, not a change to machine-wide defaults.

<!-- harness:routing:start -->
| Role | Preferred source | Scope |
|---|---|---|
| `auditor` | `script/CI` | Lint/tests/build + diff/log checks; approved free/local LLM only for interpretation if needed; no code edits |
| `explore` | `opencode/deepseek-v4.1-flash-free` | Read-only caller lookup, log summaries and report drafts. Cite file:line or the relevant log entry. |
| `worker` | `opencode/deepseek-v4.1-flash-free` | Default OpenCode worker for small, specified leaf changes with lint/tests; route mid/strong work to Agy medium or Codex. |
| `worker-fast` | `opencode/deepseek-v4.1-flash-free` | Narrow leaf edits (SNC 0–1, C=0, 1–2 files) with automated tests and deterministic guardrails. |
| `worker-mid` | `gemini-4-hydrogen-medium` | Mid-tier 3–5 file tasks (`agy-gemini` `hydrogen-medium`, `agy-3p` `claude-sonnet-5-5-medium` on `win`/`wsl`, or Codex WSL); never downgrade mid tasks to Free. |
| `worker-strong` | `openai/gpt-6.1-sol` | Strong tier (`SNC 4–6` / `C = 2` / hotspot) on Codex WSL/Win, paired with `agy-gemini` (`hydrogen-medium` / `neon-medium`) and `agy-3p` (`claude-sonnet-5-5-medium` / `claude-opus-5-5-medium`) across `win`/`wsl`. |
| `reviewer` | `gemini-4-hydrogen-high` | Fresh independent `agy` WSL session (`agy-gemini@wsl` `hydrogen-high`/`neon-high`, or `agy-3p@wsl` `claude-sonnet-5-5-high`/`claude-opus-5-5-high` for cross-family review of Gemini/Codex code); read-only Codex (`codex exec -o <file>`) as fallback. |
<!-- harness:routing:end -->

**Reviewer order (with `agy-3p` cross-family pool):** default review runs on `agy` WSL (`agy-gemini@wsl` `gemini-4-hydrogen-high` for non-Gemini diffs; **`agy-3p@wsl` `claude-sonnet-5-5-high`** for Gemini-authored diffs or to utilize spare `agy-3p@wsl` quota), hard/high-risk cases on `gemini-4-neon-high` or **`agy-3p@wsl` `claude-opus-5-5-high`**, cross-environment `agy` Win on the same bucket/model before switching families, read-only **Codex** (`codex exec -o <file>`) next, and Claude Code Opus last ([agy guide §1.5](AGY-GEMINI-OPUS.md#15-reviewer-routing-agy-gemini--agy-3p-cross-family--codex--claude-code)). Do **not** use OpenCode Free as a code reviewer, and never let `agy-3p` review Claude-authored code.

NVIDIA stays off the critical path: see [NVIDIA-BACKGROUND.md](NVIDIA-BACKGROUND.md). It is neither a worker/reviewer nor a mandatory pre-review stage.

### Dispatch with OpenCode Free

Check the exact ID with `opencode models` and the [Console Free model list](https://opencode.ai/docs/zen/#free-models) before a batch: the offer is time-limited. `opencode/deepseek-v4.1-flash-free` is the Free endpoint; the ID without `-free` is pay-as-you-go (`opencode/deepseek-*` is excluded). Use only inputs approved for the selected provider.

From the task worktree, with scoped primary-capable agents already configured:

```powershell
$null | opencode run --agent explore --model opencode/deepseek-v4.1-flash-free "Read the scoped files in the brief. Identify callers with file:line and summarize the failed tests. Do not edit."
$null | opencode run --agent worker-fast --model opencode/deepseek-v4.1-flash-free "Implement only the approved leaf change in the brief; follow only skill_refs and record skills_applied and what you verified."
```

For `explore`, check citations and counts against the source; the draft goes to the report owner. For `worker-fast`, qualify on a disposable fixture first: verify the diff stays in scope, run the tests independently, and review the resulting change. Passing read-only work does not qualify an editor. Keep the normal Audit and independent Review on project work.

Stop the Free attempt on `429`, unavailable model, or unreliable tool use. Preserve partial edits and check the diff before handing off. Escalate to `agy` effort `medium` (`gemini-4-hydrogen-medium`) or Codex (`openai/gpt-6.1-sol`) within an approved allocation; otherwise mark the task blocked. Never drop the `-free` suffix or switch aliases to get around a limit. Record the model, elapsed time, verdict and rework cost through review.

**Windows pilot (2026-12-07, OpenCode 2.4.5):** On a synthetic fixture, Free `explore` identified the only caller at `labels.py:5` and the failed case at `run.log:2` (`ONE` expected, `MANY` actual). It also tried to read files outside the brief; scoped permissions held and the fixture stayed unchanged. In a fresh `worker-fast` session, the same model edited only one line for the singleton case. An independent diff check and runner verified both the function and its caller for counts −1, 0, 1 and 2. This qualifies that narrow edit, not multi-file work or a percentage of quota saved.

### Capability, Latency and Escalation

- Keep `tier: nhanh | vừa | mạnh` for template compatibility; record **interactive/background** requirements and deadlines separately. Slow does not mean weak.
- `worker-fast` (OpenCode Free): edit 1–2 leaf files → lint + typecheck/tests → log → commit in a disposable worktree. Unreliable tool calling disqualifies it from real code tasks.
- `worker-mid` / `worker-strong`: run on **Codex** (`openai/gpt-6.1-sol`) or **`agy` effort `medium`** (`gemini-4-hydrogen-medium` / `gemini-4-neon-medium` with `--mode accept-edits --sandbox`).
- Open a fresh Reviewer session with only task/diff/log/test evidence, not the worker's reasoning history. Keep model-family independence when Gemini or Codex authored the code.
- After two failed fixes, the CEO reassesses the brief and capability. Escalate to Codex or `agy` Neon/Opus within allocation, retaining the worktree.

### Retire OpenCode Go Cleanly (Sunset After 2026-12-22)

**Completed in `agent-tutorial` (2026-12-12):**
- Updated `scripts/harness_routing.py` and all operational docs to retire OpenCode Go from default routing (`explore`/`worker`/`worker-fast` → OpenCode Free; `worker-mid` → `agy` effort `medium` or Codex WSL; `worker-strong` → Codex + `agy` effort `medium`; `reviewer` → `agy` WSL → `agy` Win → read-only Codex → Claude Opus).
- Enforced Architect / CEO / Reviewer skill designation via Brief (`skills:` + `skill_refs:`, Reviewer `required_skills:`, worker `skills_applied:`), supporting both `agm mcp --role worker --skills <csv>` and headless `agm skills resolve` + default-deny `read` allowlist, checked by `templates/check_brief.py` and `templates/check_review.py`.
- Added `.gitattributes` (LF enforcement), normalized CRLF files, fixed `BOT-CEO.md` (`### 2.1.`), `CLAUDE-ARCHITECT-CEO.md` (`§4.1`), and `docs/README.md` (`AGM-TEAM.md` index row), and updated unit tests.

**Deferred machine, account & remote cleanup (run after 2026-12-22):**
1. **OpenCode Console / account:** Confirm the Go subscription is cancelled and Extra Usage / pay-as-you-go is **OFF** so a model typo cannot incur API charges; inspect `opencode auth list` and remove unused Go credentials if present.
2. **Verify Free endpoints:** Check active Free IDs with `opencode models | Select-String '-free$'` (PowerShell) and always pass `--model opencode/deepseek-v4.1-flash-free` explicitly to `opencode run`.
3. **Remove Go from `~/.agmag/providers.toml` and `agm.db`:** Remove `[providers."opencode-go"]`, any `[templates.*]` mapped to `provider = "opencode-go"`, and any Go references in `[workflow]`; then run `agm budget ls` → `agm budget rm <provider:opencode-go:...>` (if set) → `agm quota forget opencode-go` ([AGM guide §14.5](AGM-0.4.0-GUIDE.md#145-bản-0114)) and `agm daemon restart`.
4. **Sync local worker profiles/templates:** Update `.opencode/agent/worker-*.md` and `herdr-core` templates to pin `opencode/deepseek-v4.1-flash-free` for `worker-fast` with `agm mcp --role worker --skills <csv>` (or headless `read` allowlist on `skill_refs:`).
5. **Re-verify & sync remote:** Run `agm quota --refresh` for Claude, Codex, and `agy` across `win` and `wsl` ([budget policy](../AGENTS-TUTORIAL.md#311-điều-phối-kinh-phí-ai)), run Fast/Full Gate (`scripts/lint_harness.py` + `unittest`), and push any finalized updates to your remote repository after approval.

### Shared Context, Memory & Compact Ponytail for Workers

- **Strict assigned skills only (Architect / CEO / Reviewer → Brief):** workers use **only** the skills resolved in `skills:` and `skill_refs:` (see [Skill Routing](SKILL-ROUTING.md#41-pre-dispatch-index-resolution)). On `CHƯA ĐẠT`, the Reviewer may record `required_skills: <csv>` in `.agents/reviews/<ID>-<n>.md`, which the CEO/coordinator resolves into the Brief for the fix round. Record `skills_applied:` in `.agents/log/<ID>.md`. A mechanical task can select no workflow/domain skill; project checks still run.
- **Resolve, then dispatch:** record `phase`, `work_type`, comma-separated `skills`, resolved `skill_refs` (verified via `templates/check_brief.py` or `agm skills resolve`), and any addition reason in the brief. One workflow plus one domain is the default; do not reject a justified third skill or suppress final verification. A skill in a Codex plugin cache is not proof it is exposed to OpenCode. Report unresolved required skills or use an explicitly approved equivalent playbook.
- **Understand-Anything (`.ua/`):** Workers do **not** read the full `.ua/knowledge-graph.json` directly into context. Receive scoped file paths in `.agents/tasks/<ID>.md` (or use the read-only Understand-Anything MCP server when configured). Never edit `.ua/` from a worker worktree.
- **Review evidence:** at the reviewed SHA, trace code changes to callers/tests; for docs-only changes check links, examples or lint results instead. Record the evidence and anything the snapshot did not cover. A graph is optional.
- **Shared Memory permissions (`Write task logs, implementation findings`):** Workers write only to `.agents/log/<ID>.md` using the standardized short report format (never forward chat history; never touch `.agents/memory/published/`).
- **Compact Ponytail for Free/Lightweight Workers (no `ultra`):** Keep worker prompts short and scope-locked: (1) implement only the Task Brief and `files_allowed`, never expand or narrow CEO-approved scope; (2) read target files and reuse existing helpers instead of adding dead code, duplicate blocks, or speculative one-off wrappers; (3) limit `try/except` / `try/catch` strictly to core boundaries (external I/O/parsing, orchestrator fault isolation, OS/process/cleanup, UI edge)—never wrap pure logic or tests (use `pytest.raises`/`toThrow`) while preserving validation and security checks; (4) name functions in clear standard English following [Function Naming Conventions](ESLINT-CI-GUARDRAILS.md#22-function-naming-conventions-all-languages) (verb-first or `is`/`has`/`can`/`should` for booleans, language case convention, no cryptic abbreviations or generic `handleData`/`doWork`, no class/module repetition, accurate singular/plural, consistent project verbs); (5) report honestly what was run or skipped and list `skills_applied:`.
- **Lock down with ESLint & CI guardrails ([ESLINT-CI-GUARDRAILS.md](ESLINT-CI-GUARDRAILS.md)):** every `worker-fast` must pass `npx eslint . --max-warnings 0 --report-unused-disable-directives` (or `ruff` / `clippy -D warnings`) with `0 errors, 0 warnings` before committing, and is strictly forbidden from inserting `eslint-disable`, `@ts-ignore`, or unapproved `# noqa` / `# type: ignore` / `#[allow(...)]`.
- **Track tokens, not invoices:** use `agm cost --by source` for workload distribution and `agm quota --refresh` for subscription headroom. Use scripts/CI before calling a model for deterministic lint and test tasks.

---

## 3. Permissions & Lifecycle in `.opencode/agent/`

*(Standalone sessions need `mode: primary` or `all`; `mode: subagent` is only for OpenCode child sessions.)*

- **Strict per-role permissions, `agm mcp` scoping & skill locking:**
  - `worker-*` (**MCP mode, `agm >= 0.11.2`**): mount **`agm mcp --role worker --skills <csv>`** where `<csv>` matches the Brief's `skills:`. Role-filtered MCP exposes only `agm_send`, `agm_quota`, `agm_branch_get`, `agm-worker-protocol`, and the exact allowlisted skills (hiding `agm_spawn`, `agm_branch_update`, `agm_workflow_submit`, and all unassigned skills). **Never** attach unrestricted `agm mcp` without `--role worker --skills <csv>` to a worker profile.
  - `worker-*` (**headless `opencode run` mode without MCP**): start from `"*": deny`, allow `read` only on `files_allowed`, `.agents/tasks/<ID>.md`, `refs:`, and the exact `SKILL.md` paths resolved in `skill_refs:` (do **not** expose the entire shared skill directory or free-form skill discovery); restrict `edit` and `shell` to approved paths/commands, blocking out-of-role Git operations, `.agents/memory/published/`, `.ua/`, and secrets.
  - `auditor` / `reviewer`: forbidden from editing product source code. Start every read-only profile with `"*": deny` and explicit `read`/`glob`/`grep` allows: denying only `bash` and `execute` exposes plugin tools such as `browse_*` and the worktree tools ([verified lessons](WINDOWS-AGENT-RUNTIME.md#3-read-only-boundary-for-opencode-agents)). Only manager/review profiles (such as `reviewer`) may mount full `agm mcp` (`type: "local", command: ["agm", "mcp"]`).
- **Automatic rotation via `agm daemon`:**
  - Ordinary OpenCode workers retain the shared **`ctx_rotate` (example/default 70%)** fallback: `agm` requests a handoff in `.agents/log/<ID>.md` + commit, verifies a clean worktree, then replaces the old OpenCode session in the same worktree. A task explicitly using the **Codex High** profile follows the earlier [50% proactive request policy](CONTEXT-ROTATION.md), normally 40% for context-heavy work, by calling `agm rotate` on its own OpenCode terminal and using the existing worker handoff protocol. This does not authorize killing interactive Codex/Claude sessions or change all workers' thresholds.
- **Concurrency:** hard-capped by `[policy].max_workers` in `~/.agmag/providers.toml`.
- **NVIDIA background:** one task across all aliases is a manual CEO policy, not something `max_workers` enforces across every role.

## 4. Lint This Harness Collection

Run from the `agent-tutorial` root; no external packages required:

```powershell
python -B scripts/lint_harness.py
python -B -m unittest discover -s tests -v
```

See [HARNESS-LINT.md](HARNESS-LINT.md) for coverage and limitations. Lint checks structure, IDs and routing tables, not API qualification or prose semantics.
