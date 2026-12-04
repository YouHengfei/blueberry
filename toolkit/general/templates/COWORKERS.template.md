# COWORKERS — project entry point

An index, not a global current task.
- Coordination root: (verified real absolute path; shared across worktrees)
- Workflow: `.coworkers/WORKFLOW.md` (read on demand for create/close/claim/publish)
- Helper: `.coworkers/tools/coord.py` (usage: `.coworkers/tools/README.md`)
- Shared claims, scripts & baselines: `.coworkers/shared/README.md`
- Task workspaces & closed archive: `.coworkers/tasks/README.md`

## Project context

- Authoritative docs: (verified paths; project rules stay in their owning docs)
- Checks: (verified commands/runbook; listing a check does not mean it passed)
- Shared harnesses & namespaces: (see `.coworkers/shared/README.md`)
- Local constraints: (exceptions or pointers; no secrets)

## Roles

- **Planner** — scope, design, core code when appropriate, executable plan, acceptance checks before handoff; reviews and accepts or replans.
- **Executor** — delegated bounded slices, test/benchmark runs and verification in scope; owns its jobs and `runs/`.
- **Reviewer (optional)** — independent audit of risky diffs, core code or disputed evidence.
- **Solo (opt-in)** — single session owns a task end-to-end on its board (cowork is default).

Roles are harness-agnostic; each task lives under `.coworkers/tasks/<task_id>/{README.md,state.md,stages/,runs/}`.

## Active task index

| Added | Task ID | Purpose | State board |
|---|---|---|---|

Append on creation; `close-task` moves closed tasks to `.coworkers/tasks/README.md`.
Live status and participants belong only in `state.md`.

## Setup provenance

- Source checkout/revision, installed harness(es), installed asset paths: (record at setup)
- Existing installations: preserve first; migration requires a paused-writer window.
