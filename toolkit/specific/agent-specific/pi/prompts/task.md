---
description: Select a task and mode/role (planner|executor|reviewer|solo) for this conversation without loading other task plans
argument-hint: "[task_id] [role|solo]"
---

Requested task: ${1:-unspecified}
Requested mode/role: ${2:-unspecified}

Run `python3 .coworkers/tools/coord.py status --format text` (using the canonical root in
`COWORKERS.md` if running from a linked worktree without local tools) to inspect active
tasks, `Next` owners and active claims without reading all task boards. Read `COWORKERS.md`
if project context or canonical root pointers are needed. Bind only this conversation to
the requested task and a verified mode/role/session identity (`cowork` roles `planner` /
`executor` / `reviewer` are default; `solo` lets one session own the task end-to-end on
its board). On selection, read only `.coworkers/tasks/<task_id>/state.md` and the active
stage plan (`stages/NN_*.md`)—read specific `runs/` outputs, prior stages, `README.md`,
`history.md` or `shared/` entries on demand when needed, never bulk-loading all task boards
or scratch trees. Do not create a global current-task file, claim another owner's role, or
start a workload merely to select it. If the task/role is ambiguous, offer relevant
existing tasks, a proposed snake_case new task (cowork default, or solo), or
discussion-only; ask before ambiguous creation/joining. Missing or legacy layout requires
approved setup/migration, not a silent reset. Report the selected task, mode/role, `Next`
action, relevant active claims and unresolved ownership; do not read all task boards.
