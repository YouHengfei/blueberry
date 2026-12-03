# Task-local workflow

Read on demand for task create/close, shared claims, publishing or rule changes—not every
turn. Paths are workspace-relative unless `COWORKERS.md` names another canonical root.

## 1. Tasks and sessions

- **Select:** Explicit task wins; else keep this session's task. If unclear, offer
  matching tasks, a `snake_case` ID (≤64 chars), or discussion-only; never infer from
  latest activity or a global file.
- **Create / fork:** After approval, run `coord.py init-task` (or board + README + index);
  use `coord.py fork-task` / `/fork-task` for parallel planning/detours (origin untouched).
- **Sessions:** Bind task + role + session ID; use fresh sessions for unrelated work;
  reconfirm after ambiguous resume/compaction.

## 2. Roles, plans and acceptance

- **Modes & states:** `cowork` (default: Planner/Executor/Reviewer) or `solo` (one session
  owns a task end-to-end on its board, logs milestones, labels self-checks, uses claims;
  escalate anytime). States: `ready`, `running`, `blocked`, `review`, `done`, `cancelled`;
  single `Next` owner; harness-agnostic, task-scoped roles.
- **Planner:** Owns scope, design, core/complex implementation when appropriate, and an
  executable plan (revision, prerequisites, steps, scope, checks, evidence, stop/cleanup)
  with no hidden context. Small/solo tasks need no stage file.
- **Acceptance gate:** Before marking a coding task `ready`, Planner supplies an
  existing test command or new tests for critical behavior and negative cases
  (prerequisites + expected results) and confirms they fail for the intended reason on
  the broken baseline where practical (else notes the limit). Exploration uses a
  bounded experiment and required evidence.
- **Executor / Reviewer:** Executor owns delegated slices, test/benchmark runs,
  regressions and its jobs/scratch; must not weaken acceptance checks without Planner
  approval. Stop/replan on invalidating findings. Planner reviews diff, tests and
  evidence—Passing tests alone do not establish acceptance. Reviewer is optional (ideal
  for core code).

## 3. Writing and records

- **Layout:** `COWORKERS.md` (index), `.coworkers/state/{shared.md,tasks/<id>.md}`
  (mutable), `.coworkers/tasks/<id>/{README.md,stages/NN_*.md}` (durable),
  `local_tests/<id>/<run_id>/` (scratch); ignored via `.gitignore`. Never rename IDs or
  copy stage plans into boards; link raw logs.
- **History:** Bottom is latest (`YYYY-MM-DD HH:MM`). Append decisions/handoffs/index/
  registries; update snapshots in place. Never re-sort, invent times, or rewrite verdicts
  (append corrections). Reconcile changes at boundaries; skip no-op handoffs.

## 4. Parallel work and claims

- **Stay in the current checkout by default** for single-goal work. Add a linked worktree
  only on edit conflict or user request (confirm path; editable `.venv` not isolated;
  remove at closure). Share one canonical root; keep records in its worktree.
- Scope ≠ ownership: map namespaces in `shared.md`, check occupancy, claim via `coord.py`
  (`--pid`/`--ttl` add stale hints), release when stopped. Hold scratch claims while
  producing, registering dependencies, or cleaning. Never kill jobs or steal claims (stale
  release needs owner/user approval + evidence). Coordinate record/stage edits via single
  writer or file claim.

## 5. Git, closure and gates

- **Local-first Git:** Checkpoint locally; commit before evidence runs or save patch +
  env. Never commit secrets, `.coworkers/` or scratch. Before push: freeze writers, keep
  backup refs, prepare reviewed commits, validate, ask user.
- **Closure & cleanup:** Before `done`/`cancelled`, record acceptance, `README.md`,
  released claims/jobs, and keep/promote/delete/defer disposition (mark removed items).
  On long runs, add periodic refactor/consolidation stages (or `close-task` + `fork-task`
  every 3–5 stages). Cleanup is explicit (`local-tests-cleaner`; project-wide needs
  approval); archive excess via `compact-task` (>15 handoffs / >20 decisions, keep
  constraints); registries are never FIFO.
- **Human gates:** Ask on ambiguity, scope/acceptance/ownership conflicts, destructive
  cleanup, acceptance, push. Rule edits: proposal → approval → merge → check.
