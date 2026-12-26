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
- `templates/` — Files that a target repo copies: the starter [AGENTS.md](templates/AGENTS.md) and the scripts listed in [step 3 below](#3-attach-the-harness-to-a-repository).
- `scripts/` — Guardrail, harness lint, Codex profiles, and WSL/Windows runtime wrappers: [check_guardrails.py](scripts/check_guardrails.py), [lint_harness.py](scripts/lint_harness.py), [codex_profiles.py](scripts/codex_profiles.py), [wsl_agent.sh](scripts/wsl_agent.sh), [agm_run.sh](scripts/agm_run.sh).
- `tests/` — Automated `unittest` suite with paired positive and negative fixtures for contracts, guardrails, and templates.
- `archive/superpowers/` — Archived historical design specs and rollout plans kept for reference only.

---

## Quick Start (Target Project Setup)

### 1. Prerequisites

- Python **3.11+**, Git **2.48+** on **both** Windows and WSL, and Git Bash on Windows. Ubuntu 24.04 ships Git 2.43, so check both sides:

```powershell
git --version
wsl -d Ubuntu-D --exec git --version
```

- A project whose Python is newer than the `python` on PATH runs these scripts with its own, for example `uv run python -B scripts/check_guardrails.py --base main`. An older Python cannot read newer syntax ([HI-107](docs/HARNESS-ISSUES.md#27-tìm-thêm-khi-một-model-khác-duyệt)).
- `agm` (`agmag` v0.12.0) and `hc` (`herdr-core`) for background orchestration and quota tracking (setup in [docs/AGM-0.4.0-GUIDE.md](docs/AGM-0.4.0-GUIDE.md)).

### 2. Ask the User First

These answers decide how the repository is set up. One project did not ask: it built 19 batches around a configuration file the user did not use, and needed three ways of publishing in four days ([HI-60, HI-61](docs/HARNESS-ISSUES.md#3-lỗi-trong-cách-làm-việc)).

| Ask | If nobody asks |
|---|---|
| Who commits, who merges and who pushes? | An agent publishes something the user wanted to publish personally |
| Is the repository public, or could it become public? | Internal files enter the history. Deleting them later does not help, because Git pushes history, not the folder |
| Which names may appear in commits: author, e-mail, co-author lines, other projects? | They cannot be taken back after a push |
| How will the result be used: Python API, command line, configuration file? Can I see one real input file? | Whole features are built, reviewed and thrown away |
| Which models work today on each lane? | `agm quota` can show 100% left on an account that refuses the model. Probe each lane with a one-line prompt |

Write the answers into the project's `AGENTS.md` and `decisions.md`, so that the next session does not ask again.

### 3. Attach the Harness to a Repository

1. Copy [templates/AGENTS.md](templates/AGENTS.md) to your target repository root as `AGENTS.md` (keep strictly `<= 80` lines) and fill in `<PROJECT_LINT_CMD>`, `<PROJECT_TYPECHECK_CMD>`, `<PROJECT_TEST_CMD>`, `<WHO_COMMITS>`, `<WHO_PUSHES>` and `<PUBLIC_OR_PRIVATE>`.
2. Copy the gate scripts into the project's `scripts/` folder, all of them together, because they import one another. They need only the standard library. Where these guides write `templates/<name>.py`, use `scripts/<name>.py` in the project. In Git Bash:

```bash
harness=/d/.harnessing/agent-tutorial
mkdir -p scripts
cp "$harness"/scripts/check_guardrails.py "$harness"/templates/{check_brief,check_review,check_notes,ratchet_report,build_review,release_gate}.py scripts/
```

| Script | What it does |
|---|---|
| [check_guardrails.py](scripts/check_guardrails.py) | Compares a branch with the base branch: scope, lint bypasses, settings, `try/except` |
| [check_brief.py](templates/check_brief.py), [check_review.py](templates/check_review.py) | Check one brief or one review |
| [check_notes.py](templates/check_notes.py) | Checks task logs and `HANDOFF.md` |
| [build_review.py](templates/build_review.py) | Builds the folder that a reviewer reads |
| [release_gate.py](templates/release_gate.py) | Runs every gate before a push; it never pushes |
| [ratchet_report.py](templates/ratchet_report.py) | Counts recurring findings |

3. Initialize the `.agents/` workspace folders:
   - `.agents/tasks/`, `.agents/log/`, `.agents/reviews/`, `.agents/reports/`
   - `.agents/memory/published/` (`decisions.md`, `invariants.md`, `gotchas.md`, optional `experience.md`), `.agents/memory/inbox/`, `.agents/memory/HANDOFF.md`
   - `BRANCHES.md` on `main` (when coordinating parallel branches with `agm branch`).
4. Add `.wt/` and `.agents/.runtime/` to your project `.gitignore`.
5. If Windows and WSL share worktrees and **both** have Git 2.48 or newer, run `git config worktree.useRelativePaths true` in the project. Never set it while one side is older: the first worktree then makes every Git command fail there, also in the main folder ([cause and cure](docs/WINDOWS-AGENT-RUNTIME.md#15-parallel-windows-and-wsl-lanes-win-and-wsl)).
6. **If the repository is or may become public**, set up [two repositories in one folder](docs/TWO-REPOSITORIES.md) before the first commit, with the hook that looks through each push. That page also lists what changes in the task loop below.

### 4. Standard Task Loop

1. **Quota & skill selection:** Run `agm quota --refresh` (and `agm quota --account wsl --refresh`), score SNC complexity and select skills per [docs/SKILL-ROUTING.md](docs/SKILL-ROUTING.md), and validate the Brief: `python -B scripts/check_brief.py .agents/tasks/<ID>.md`. Commit it on the base branch **before** you create the worktree. Then run `mkdir -p <worktree>/.agents/log`: Git carries no empty folder into a worktree, and Codex cannot create this one.
2. **Worktree implementation:** The worker edits only `files_allowed` using `skill_refs:` and appends summary, `skills_applied:`, test results, and optional `friction:` / `rework:` fields to `.agents/log/<ID>.md`. Commit the work with the prefix `<ID>:`; the next step stops when something is not committed.
3. **Deterministic Audit (Layers 1–6):** Run lint (`--max-warnings 0` / `-D warnings`), typecheck, tests, and diff/AST guardrails. The gate reads the brief as it was committed, never the copy in the worktree, which the worker can change:

```bash
python -B scripts/check_guardrails.py --base main --require-clean --brief .agents/tasks/<ID>.md --commit-prefix "<ID>:" --check-test-try --check-try-boundary
```

Red although the change is legitimate? See [the narrow ways through](docs/ESLINT-CI-GUARDRAILS.md#41-when-the-gate-is-red-but-the-change-is-legitimate).

4. **Independent Review (Layer 7):** Build the folder for the reviewer, a new one for each round, for example `.agents/.runtime/<ID>-<n>`. Write its `BRIEF.md`, and let a model of another family read it. Save what it answers in the main folder as `.agents/reviews/<ID>-<n>.md` ([sample](AGENTS-TUTORIAL.md#23-chuẩn-hóa-bàn-giao-không-forward-lịch-sử-hội-thoại)); at most 2 rounds may fail. Then check the review:

```bash
python -B scripts/build_review.py .agents/.runtime/<ID>-<n> --base main --head <branch> --also .agents/tasks/<ID>.md --also .agents/log/<ID>.md
python -B scripts/check_review.py .agents/reviews/<ID>-<n>.md --require-pass --head <branch>
```

`--head` refuses a review when code changed after it. Without `--require-pass` a valid review that says "fail" also exits `0`.

5. **Integration & memory publish:** Commit the review, merge the branch, and re-run the Audit on `main`. For the guardrails, pass the commit `main` had before the merge as `--base`, and leave out `--brief` and `--commit-prefix`: step 3 checked the scope, and a review that was committed on the branch would now be outside it. Then promote approved `.agents/memory/inbox/` items to `published/`, update `HANDOFF.md`, check it with `python -B scripts/check_notes.py .agents/log/<ID>.md .agents/memory/HANDOFF.md`, commit these notes, and clean up the worktree.
6. **Before a push:** Run every gate at once in the main folder, with one `--check` for each command of the project. The push is a command of its own, after the last line says `PASSED`:

```bash
python -B scripts/release_gate.py --check "<PROJECT_LINT_CMD>" --check "<PROJECT_TYPECHECK_CMD>" --check "<PROJECT_TEST_CMD>"
```

It compares with `origin/main`, finds commits that no passed review has seen, and names what it could not check. After step 5 that includes the published memory: look whether the coordinator wrote those files. For a config change that the user approved, add `-- --allow-config-change <part>` at the end.

**If the user pushes personally**, stop before the push.

**If the user also commits personally**, there is no branch: work in the main folder and leave everything uncommitted. These steps change:

| Step | Instead |
|---|---|
| 1 | Ask the user to commit the brief first, or keep it in the [second repository](docs/TWO-REPOSITORIES.md). The gate reads only a committed brief |
| 3 | Use [`--worktree`](docs/ESLINT-CI-GUARDRAILS.md#41-when-the-gate-is-red-but-the-change-is-legitimate) in place of `--require-clean` and `--commit-prefix`. The result line then names the work with a commit number |
| 4 | Pass that number as `--head` to both scripts. After each fix, run step 3 again and use the new number |
| 5 | Nothing to merge. Write the commit of `main` and that number into `HANDOFF.md`, propose the commit message, and wait until the user has committed |
| 6 | Run `release_gate.py` after the user's commit. The user pushes |

---

## Seven-Layer Verification & Downward Ratchet

- **Seven verification layers ([docs/VERIFICATION-LAYERS.md](docs/VERIFICATION-LAYERS.md)):** Only 2 judgment rules remain in Layer 7 (`RESIDUAL_BUDGET = 2`). Deterministic checks enforce lint-bypass & config tampering (`GUARD001`–`GUARD005`), test `try/except` bans (`GUARD006`), and `# boundary: io|parse|orchestration|process|ui` markers with a hard `domain/**` ban (`GUARD007`) via [scripts/check_guardrails.py](scripts/check_guardrails.py) and [docs/ESLINT-CI-GUARDRAILS.md](docs/ESLINT-CI-GUARDRAILS.md). Formal tools (**Bombadil**, **TLA+/TLC**, **Lean 4**) are strictly opt-in for high-risk state/math invariants.
- **Sprint Ratchet scan:** Aggregate review blockers, log friction/rework, and flag stale `experience.md` entries (30-day TTL):

```powershell
agm ratchet report .agents/reviews --threshold 2 --json
python -B templates/ratchet_report.py .agents/reviews --logs .agents/log --experience .agents/memory/published/experience.md
```

The Python report also reads a `class:` tag inside a line and names the failed reviews without one. `agm` 0.12.0 reads only tags at the start of a line, so an empty list from it may mean unread tags ([HI-54](docs/HARNESS-ISSUES.md#22-check_reviewpy-nhận-bản-duyệt-sai)).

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
| `secrets` | every Codex session (`default_permissions`) | read and write the workspace, except `.git`, `.agents`, `.codex` and `.aws`, which stay read-only (only `.agents/log/` can be written, if it exists); cannot read `auth.json`, `~/.ssh`, `gh` tokens, `.cdsapirc`, `AppData`… |
| `review` | `wsl_agent.sh` (`codex exec -p review`) | read-only, same secret files hidden |
| `learn`, `learn-setup` | learning `learn_ex.sh` | no Windows drive, only the working folder writable; `learn-setup` adds network and `~/.cache/uv` |

- Never combine a profile with `--sandbox`: with that flag Codex 0.177 falls back to the legacy mode, which reads everything.
- Secret paths that are symlinks are denied at their target, because bwrap cannot mask a symlink.
- The profiles cover only commands Codex runs; Codex itself still reads its own `auth.json`.
- Do not start Codex with `$HOME` itself as the working folder: the home folder holds symlinks to denied paths (`~/.aws`), and bwrap refuses a writable root that contains them. Use a project folder.
- After an update of this harness, run `status`; when it says `drift`, run `install` again.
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
| Public code with internal notes | [docs/TWO-REPOSITORIES.md](docs/TWO-REPOSITORIES.md) |
| Context rotation (`50%` / `55%`) | [docs/CONTEXT-ROTATION.md](docs/CONTEXT-ROTATION.md) |
| Known harness issues and fixes (Vietnamese) | [docs/HARNESS-ISSUES.md](docs/HARNESS-ISSUES.md) |
| Windows / WSL runtime lessons | [docs/WINDOWS-AGENT-RUNTIME.md](docs/WINDOWS-AGENT-RUNTIME.md) |
