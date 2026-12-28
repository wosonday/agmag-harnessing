# Project Agent Instructions (Starter Template)

Copy to a target repository root as `AGENTS.md` (keep `<= 80` lines).

## Runtime Context (Preload) vs Reference Manuals (On-Demand)

- **Worker / Reviewer runtime budget (`< 3k` tok overhead):** Preload **only** this `AGENTS.md`, `.agents/tasks/<ID>.md`, the exact `SKILL.md` files resolved in `skill_refs:` (enforced by `agm mcp --role worker --skills <csv>` or headless `read` allowlist), target `files_allowed`, and items cited in `refs:`. Record `skills_applied:` in `.agents/log/<ID>.md`.
- **OSS-first for unfamiliar features (`N = 2`):** Before such a feature, the Coordinator/Architect compares 2–3 established GitHub open-source implementations (design, trade-offs, license) and records the chosen approach in `.agents/decisions/<ID>.md` or Brief `refs:`; workers stay scope-locked and do not browse GitHub.
- **On-demand reference manuals (DO NOT preload in worker/reviewer turns):** `AGENTS-TUTORIAL.md` (global rules), `docs/VERIFICATION-LAYERS.md` (7 layers, ratchet, TLA+ playbook), `docs/ESLINT-CI-GUARDRAILS.md` (lint specs), and `docs/SKILL-ROUTING.md` (skill matrix). Consult only when writing briefs or configs, or to resolve a rule.
- **Project memory (CEO-published only):** `.agents/memory/published/decisions.md`, `.agents/memory/published/invariants.md`, `.agents/memory/published/gotchas.md`, optional `experience.md` (`EXP-xxx`, 30d TTL); session handoff (`<= 30` lines): `.agents/memory/HANDOFF.md`.
- **Task log (`.agents/log/<ID>.md`):** keep `<= 300` words; optionally record `friction:` (`brief-ambiguous|wrong-tier|context-bloat|tool-error|gate-false-positive|missing-ref|skill-mismatch`) and `rework: <n>` when retries occur.

## Coordination (`agm` + `hc`) & Permissions

- Send short signals only (`1-3` lines, no chat history): `agm send <target> --type <KIND> --task <ID> "<summary; see file>"`.
- Escalate user decisions via `agm send user --type QUESTION --task <ID> "<question>"`.
- **Publishing:** `<WHO_COMMITS>` commits, `<WHO_PUSHES>` pushes this `<PUBLIC_OR_PRIVATE>` repository. If public: `docs/TWO-REPOSITORIES.md`.
- Update `BRANCHES.md` **only** via `agm branch set` / `agm_branch_update` (never manual lock `mkdir`).
- **Write boundaries:** workers edit only `files_allowed` + `.agents/log/<ID>.md`. Only the active designated Coordinator / CEO (user-selected Opus or `agy` Orchestrator, Claude CEO, or Codex Win when designated) may edit `.agents/memory/published/` or `.ua/`. Quota shifts never transfer publishing rights.
- **Never** run `agm kill` on Claude Code or Codex sessions (user-only TTY confirmation).
- **Ponytail:** CEO `off`/`lite`; Codex & `agy` implementation/review `full`; workers compact inline rules; **never `ultra` by default**.

## Deterministic Gates & Residual Judgment

- **Run before reporting done:** `<PROJECT_LINT_CMD>`, `<PROJECT_TYPECHECK_CMD>`, `<PROJECT_TEST_CMD>`, and `python -B scripts/check_guardrails.py --base main --brief .agents/tasks/<ID>.md` (Python: also `--check-test-try --check-try-boundary`; uncommitted work: also `--worktree`). Gate failures (`file:line`) are authoritative; **never** suppress lint/type/test checks or edit lint/CI configs on feature branches (the gate enforces this).
- **Coordinator:** run `scripts/check_brief.py`, then commit the brief on the base branch before the worktree exists; run `scripts/check_review.py` on each review; before a push, `python -B scripts/release_gate.py --check "<PROJECT_LINT_CMD>" --check "<PROJECT_TYPECHECK_CMD>" --check "<PROJECT_TEST_CMD>"`.
- **Boundary `try/except` (`try/catch`) & naming (Layer 7):** Limit `try/except` to I/O, external parsing, orchestrator isolation, OS/process cleanup, and UI edges marked `# boundary: io|parse|orchestration|process|ui` (forbidden in `domain/**` and tests); use English verb-first semantic names (`get`, `create`, `calculate`, `validate`, `is`/`has`/`can`/`should`) and reuse existing helpers over speculative wrappers.
- **Opt-in advanced verification (rules in `docs/VERIFICATION-LAYERS.md` §6):** **Bombadil** for stateful Web/TUI, **TLA+** for event order, retries, queues and locks, **Lean 4** for unbounded math or accounting proofs. Skip all three for simple CRUD/static UI.
