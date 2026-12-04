# Task-local workflow

Read on demand for create/close, claims, publishing or rule changes—not every turn.
Paths are workspace-relative unless `COWORKERS.md` names another canonical root.

## 1. Tasks and selective loading

- **Select:** Explicit task wins; else keep this session's task. If unclear, offer
  matching tasks, a `snake_case` ID (≤64 chars), or discussion-only; never infer from
  latest activity or global files.
- **Load selectively:** Read `tasks/<id>/state.md` and active `stages/NN_*.md` on entry;
  read specific `runs/`, prior stages, `README.md`, `history.md` or `shared/` files on
  demand—never bulk-scan tasks, stages or `runs/`.
- **Create / fork:** After approval, run `coord.py init-task`; use `coord.py fork-task` /
  `/fork-task` for parallel tracks/detours (origin untouched). Bind task + role + session
  ID; reconfirm after ambiguous resume/compaction.

## 2. Roles, plans and acceptance

- **Modes & states:** `cowork` (default: Planner/Executor/Reviewer) or `solo` (one session
  owns a task end-to-end, logs milestones, labels self-checks, uses claims; escalate anytime).
  States: `ready`, `running`, `blocked`, `review`, `done`, `cancelled`; single `Next` owner;
  harness-agnostic, task-scoped roles.
- **Planner:** Owns scope, design, core/complex implementation when appropriate, and an
  executable plan (revision, prerequisites, steps, scope, checks, evidence, stop/cleanup)
  with no hidden context. Small/solo tasks need no stage file.
- **Acceptance gate:** Before marking a coding task `ready`, Planner supplies an
  existing test command or new tests for critical behavior and negative cases
  (prerequisites + expected results) and confirms they fail for the intended reason on
  the broken baseline where practical (else notes the limit). Exploration uses a
  bounded experiment and required evidence.
- **Executor / Reviewer:** Executor owns delegated slices, test/benchmark runs,
  regressions and its jobs/`runs/`; must not weaken acceptance checks without Planner
  approval. Stop/replan on invalidating findings. Planner reviews diff, tests and
  evidence—Passing tests alone do not establish acceptance. Reviewer is optional (ideal
  for core code).

## 3. Writing, deliverables and records

- **Layout:** `COWORKERS.md` (active index), `.coworkers/shared/{README.md,scripts/,baselines/}`,
  `.coworkers/tasks/README.md` (guide + closed archive),
  `.coworkers/tasks/<id>/{README.md,state.md,history.md,stages/NN_*.md,runs/<run_id>/}`,
  `.coworkers/.locks/`; ignored via `/.coworkers/`. Never rename IDs or copy stage plans
  into `state.md`.
- **Path parity:** Keep stage plans, notes and reviews in `stages/NN_*.md`—never only in
  `runs/`. Every deliverable/trace path cited in terminal output must appear verbatim in
  `stages/NN_*.md` and `tasks/<id>/README.md` on stage acceptance.
- **History:** Bottom is latest (`YYYY-MM-DD HH:MM`). Append decisions/handoffs/registries;
  update snapshots in place. Never re-sort, invent times or rewrite verdicts. Reconcile at
  boundaries; skip no-op handoffs.

## 4. Parallel work and claims

- **Stay in the current checkout by default** for single-goal work. Add a linked worktree
  only on edit conflict or user request (confirm path; editable `.venv` not isolated;
  remove at closure). Share one canonical root.
- Scope ≠ ownership: map namespaces in `shared/README.md`, check occupancy, claim via
  `coord.py` (`--pid`/`--ttl` stale hints), release when stopped. Promote reusable
  scripts/baselines to `shared/{scripts,baselines}/` and register in `shared/README.md`.
  Never kill jobs or steal claims.

## 5. Git, closure and gates

- **Local-first Git:** Checkpoint locally; commit before evidence runs or save patch +
  env. Never commit secrets or `.coworkers/` scratch. Before push: freeze writers, keep
  backup refs, prepare reviewed commits, validate, ask user.
- **Closure & cleanup:** Before `done`/`cancelled`, reconcile `tasks/<id>/README.md`,
  release claims/jobs, and run `close-task` (archives in `tasks/README.md`). Cleanup is
  explicit (`/task-cleaner`; project-wide needs approval); archive excess via
  `compact-task` (>15 handoffs / >20 decisions, keep constraints); registries are never FIFO.
- **Human gates:** Ask on ambiguity, scope/acceptance/ownership conflicts, destructive
  cleanup, acceptance, push. Rule edits: proposal → approval → merge → check.
