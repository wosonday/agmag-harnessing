# agmag-harnessing

A multi-agent software engineering **harness** for **Windows + WSL (`Ubuntu-D`)**, built around **`agm` (`agmag` v0.12.0)** and **`hc` (`herdr-core`)**. It coordinates parallel AI coding agents in isolated Git worktrees, enforces 0-token deterministic gates before spending review tokens, keeps quota and context rotation under tight control, and continuously hardens itself through a **Downward Ratchet**.

---

## Core Principles

1. **Minimal context, no chat-history forwarding:** Agents preload only a lean root starter (`<= 80` lines), the Task Brief, assigned `skill_refs:`, and source code at the target commit SHA.
2. **0-token deterministic gates first (Layers 1–6):** Lint, typechecks, tests, and `scripts/check_guardrails.py` run before any Reviewer sees the diff. Machine-catchable failures bounce straight back to the worker.
3. **Independent cross-family review (Layer 7):** No agent reviews its own code or code from the same model family; every Blocker carries a standardized `class:` tag.
4. **Quota and context-rotation discipline:** Track rolling plan quotas via `agm quota --refresh`, keep pay-as-you-go disabled, and proactively rotate coordinator sessions at `50%` context.
5. **Downward Ratchet:** Recurring defects or execution friction (`>= 2` occurrences) are pushed down from Layer 7 prose into deterministic scripts, lints, or tests (Layers 1–6), and retired prose is deleted.

---

## Three Operating Modes

| Mode | When to Use | Entry Docs |
|---|---|---|
| **Default — 4-Role Team (Windows + Ubuntu-D)** | Standard single-stream projects: user-selected **Opus** or **`agy` Orchestrator** coordinates; `win` integrates/verifies, `wsl`/`win` implement (`gpt-6.3-astra` & `agy` `medium`), independent cross-family review, Free-Only `explore`/leaf edits | [AGENTS-TUTORIAL.md](AGENTS-TUTORIAL.md) (VI), [docs/AGM-TEAM.md](docs/AGM-TEAM.md) (VI) |
| **Direct Mode** | Small or learning projects without multi-agent orchestration, keeping all deterministic Layers 1–6 gates intact | [docs/DIRECT-MODE.md](docs/DIRECT-MODE.md) |
| **Multi-Lane (`BOT-CEO`)** | Large projects with multiple parallel business lanes, each run by an independent coordinator and merged sequentially via one `copilot-git` session | [BOT-CEO.md](BOT-CEO.md) (VI), [docs/COPILOT-GIT.md](docs/COPILOT-GIT.md) |

---

## Repository Layout

- [AGENTS-TUTORIAL.md](AGENTS-TUTORIAL.md) — Root rulebook, shared `.agents/memory/` permissions, and release gates (Vietnamese).
- [BOT-CEO.md](BOT-CEO.md) — Multi-lane scaling rules and `BRANCHES.md` protocol (Vietnamese).
- [HERDR-CORE-BOT.md](HERDR-CORE-BOT.md) — `hc` + `agm` infrastructure, `providers.toml`, agent templates, and `dispatch.sh` (Vietnamese).
- `docs/` — Per-tool, routing, and verification guides (index in [docs/README.md](docs/README.md)).
- `templates/` — Starter files for target repos: [AGENTS.md](templates/AGENTS.md), [check_brief.py](templates/check_brief.py), [check_review.py](templates/check_review.py), [ratchet_report.py](templates/ratchet_report.py).
- `scripts/` — Guardrail, harness lint, and WSL/Windows runtime wrappers: [check_guardrails.py](scripts/check_guardrails.py), [lint_harness.py](scripts/lint_harness.py), [wsl_agent.sh](scripts/wsl_agent.sh), [agm_run.sh](scripts/agm_run.sh).
- `tests/` — Automated `unittest` suite with paired positive and negative fixtures for contracts, guardrails, and templates.
- `archive/superpowers/` — Archived historical design specs and rollout plans kept for reference only.

---

## Quick Start (Target Project Setup)

### 1. Prerequisites

- Python **3.11+**, Git **2.48+** (set `git config worktree.useRelativePaths true` when sharing worktrees across Windows and WSL), and Git Bash on Windows.
- `agm` (`agmag` v0.12.0) and `hc` (`herdr-core`) for background orchestration and quota tracking (setup in [docs/AGM-0.4.0-GUIDE.md](docs/AGM-0.4.0-GUIDE.md)).

### 2. Attach the Harness to a Repository

1. Copy [templates/AGENTS.md](templates/AGENTS.md) to your target repository root as `AGENTS.md` (keep strictly `<= 80` lines) and fill in `<PROJECT_LINT_CMD>`, `<PROJECT_TYPECHECK_CMD>`, and `<PROJECT_TEST_CMD>`.
2. Initialize the `.agents/` workspace folders:
   - `.agents/tasks/`, `.agents/log/`, `.agents/reviews/`, `.agents/reports/`
   - `.agents/memory/published/` (`decisions.md`, `invariants.md`, `gotchas.md`, optional `experience.md`), `.agents/memory/inbox/`, `.agents/memory/HANDOFF.md`
   - `BRANCHES.md` on `main` (when coordinating parallel branches with `agm branch`).
3. Add `.wt/` and `.agents/.runtime/` to your project `.gitignore`.

### 3. Standard Task Loop

1. **Quota & skill selection:** Run `agm quota --refresh` (and `agm quota --account wsl --refresh`), score SNC complexity and select skills per [docs/SKILL-ROUTING.md](docs/SKILL-ROUTING.md), and validate the Brief with [templates/check_brief.py](templates/check_brief.py).
2. **Worktree implementation:** The worker edits only `files_allowed` using `skill_refs:` and appends summary, `skills_applied:`, test results, and optional `friction:` / `rework:` fields to `.agents/log/<ID>.md`.
3. **Deterministic Audit (Layers 1–6):** Run lint (`--max-warnings 0` / `-D warnings`), typecheck, tests, and diff/AST guardrails:

```powershell
python -B scripts/check_guardrails.py --base main --head HEAD --files-allowed .agents/tasks/<ID>.md --commit-prefix "<ID>:" --check-test-try --check-try-boundary
```

4. **Independent Review (Layer 7):** A cross-family reviewer inspects the diff at the exact SHA, writes `.agents/reviews/<ID>-<n>.md` (max 2 `CHƯA ĐẠT` / fail rounds), and is validated via [templates/check_review.py](templates/check_review.py) or `agm` `require_verdict`.
5. **Integration & memory publish:** Merge the reviewed `head` SHA, re-run Audit, promote approved `.agents/memory/inbox/` items to `published/`, and clean up the worktree.

---

## Seven-Layer Verification & Downward Ratchet

- **Seven verification layers ([docs/VERIFICATION-LAYERS.md](docs/VERIFICATION-LAYERS.md)):** Only 2 judgment rules remain in Layer 7 (`RESIDUAL_BUDGET = 2`). Deterministic checks enforce lint-bypass & config tampering (`GUARD001`–`GUARD005`), test `try/except` bans (`GUARD006`), and `# boundary: io|parse|orchestration|process|ui` markers with a hard `domain/**` ban (`GUARD007`) via [scripts/check_guardrails.py](scripts/check_guardrails.py) and [docs/ESLINT-CI-GUARDRAILS.md](docs/ESLINT-CI-GUARDRAILS.md). Formal tools (**Bombadil**, **TLA+/TLC**, **Lean 4**) are strictly opt-in for high-risk state/math invariants.
- **Sprint Ratchet scan:** Aggregate review blockers, log friction/rework, and flag stale `experience.md` entries (30-day TTL):

```powershell
agm ratchet report .agents/reviews --threshold 2 --json
python -B templates/ratchet_report.py .agents/reviews --logs .agents/log --experience .agents/memory/published/experience.md
```

Any Layer 7 skill or prompt edit must pass a **Contrastive Mini-Eval** (before/after replay on 2–3 real failing cases) and respect the **Prompt/Context Budget Cap** (no uncompensated prompt bloat).

---

## Codex Permission Profiles (WSL)

`scripts/codex_profiles.py` keeps Codex away from secrets in every project (spec: `specs/2026-12-15-codex-permission-profiles-design.md`). Run it inside WSL:

```bash
python3 scripts/codex_profiles.py install    # backs up ~/.codex/config.toml, then adds the managed profiles
python3 scripts/codex_profiles.py status     # installed same | drift | missing
python3 scripts/codex_profiles.py check      # probes all four profiles through `codex sandbox -P`
python3 scripts/codex_profiles.py uninstall  # removes exactly what install added
```

| Profile | Used by | Shell commands Codex runs |
|---|---|---|
| `secrets` | every Codex session (`default_permissions`) | read and write the workspace as before; cannot read `auth.json`, `~/.ssh`, `gh` tokens, `.cdsapirc`, `AppData`… |
| `review` | `wsl_agent.sh` (`codex exec -p review`) | read-only, same secret files hidden |
| `learn`, `learn-setup` | learning `learn_ex.sh` | no Windows drive, only the working folder writable; `learn-setup` adds network and `~/.cache/uv` |

- Never combine a profile with `--sandbox`: with that flag Codex 0.177 falls back to the legacy mode, which reads everything.
- Secret paths that are symlinks are denied at their target, because bwrap cannot mask a symlink.
- The profiles cover only commands Codex runs; Codex itself still reads its own `auth.json`.
- Do not start Codex with `$HOME` itself as the working folder: the home folder holds symlinks to denied paths (`~/.aws`), and bwrap refuses a writable root that contains them. Use a project folder.
- `status` compares the parsed profiles, so a `[permissions.<name>.*]` table added anywhere counts as drift. Damaged markers make install and uninstall stop without writing.

## Verifying This Harness

Run from the repository root after editing docs, contracts, or scripts:

```powershell
# Fast Gate (Python 3.11+ only, offline, no API keys)
python -B scripts/lint_harness.py

# Full Gate (includes real Git + Bash guardrail fixture tests; on Windows also WSL Ubuntu-D)
$env:HARNESS_REQUIRE_TOOLS="1"
python -B -m unittest discover -s tests -v
```

See [docs/HARNESS-LINT.md](docs/HARNESS-LINT.md) for lint codes and test coverage.

---

## Quick Documentation Map

| Topic | Guide |
|---|---|
| 4-role Windows + WSL workflow | [docs/AGM-TEAM.md](docs/AGM-TEAM.md) |
| Model & tool guide index | [docs/README.md](docs/README.md) |
| `agm` v0.12.0 setup & CLI reference | [docs/AGM-0.4.0-GUIDE.md](docs/AGM-0.4.0-GUIDE.md) |
| Skill matrix & Task Brief format | [docs/SKILL-ROUTING.md](docs/SKILL-ROUTING.md) |
| Context rotation (`50%` / `55%`) | [docs/CONTEXT-ROTATION.md](docs/CONTEXT-ROTATION.md) |
| Windows / WSL runtime lessons | [docs/WINDOWS-AGENT-RUNTIME.md](docs/WINDOWS-AGENT-RUNTIME.md) |
