# COWORKERS — project entry point (Example)

An index, not a global current task.
- Coordination root: `/workspace/demo-serving-engine` (shared across worktrees)
- Workflow: `.coworkers/WORKFLOW.md` (read on demand for create/close/claim/publish)
- Helper: `.coworkers/tools/coord.py` (usage: `.coworkers/tools/README.md`)
- Shared claims/protections: `.coworkers/state/shared.md`

## Project context

- Authoritative docs: `README.md`, `CONTRIBUTING.md`, `docs/architecture.md`
- Checks: `pytest -q tests/unit/` (CPU); `pytest -q tests/gpu/ --device 0` (GPU)
- Resource namespaces: see `.coworkers/state/shared.md` (`host/gpu_node_1/*`, `workspace/main/*`)
- Local constraints: stay in main checkout for single-goal work; no secrets in logs or Git.

## Roles

- **Planner** — scope, design, core code when appropriate, executable plan, acceptance checks before handoff; reviews and accepts or replans.
- **Executor** — delegated bounded slices, test/benchmark runs and verification in scope; owns its jobs and scratch.
- **Reviewer (optional)** — independent audit of risky diffs, core code or disputed evidence.

Roles are harness-agnostic and attach to tasks; one session may fill several. Task state
lives at `.coworkers/state/tasks/<task_id>.md`; durable records live at `.coworkers/tasks/<task_id>/`.

## Active task index

| Added | Task ID | Purpose | State board |
|---|---|---|---|
| 2026-11-28 | startup_latency | Cut cold-start model load latency below 12s | `.coworkers/state/tasks/startup_latency.md` |
| 2026-11-28 | kv_cache_leak | Reproduce and isolate 30m soak memory growth | `.coworkers/state/tasks/kv_cache_leak.md` |

Append on creation; remove closed tasks only after durable records are linked and closure
is agreed. Live status and participants belong only in the task board.

## Setup provenance

- Source checkout/revision, installed harness(es), installed asset paths: `blueberry @ 19a5dff`; harnesses: `antigravity`, `codex`, `claude-code`, `pi`; assets: `AGENTS.md`, `COWORKERS.md`, `.coworkers/{WORKFLOW.md,state/shared.md,tools/}`, `.agents/skills/{local-tests-cleaner,task}/`, `.claude/{rules/blueberry.md,skills/}`, `.pi/prompts/task.md`.
- Existing installations: preserve first; migration requires a paused-writer window.
