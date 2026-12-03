# blueberry

[English](README.md) | [简体中文](README.zh-CN.md) | [Quick Start](QUICKSTART.md) | [Examples](examples/README.md)

A private, lightweight, agent-first workflow kit for infrastructure development.
Reusable prompts, Markdown templates, explicit skills and a small coordination
helper—not an agent runtime, installer, scheduler or project-profile collection.

![blueberry architecture overview](assets/blueberry_v1.jpeg)

## Features

- **Cowork (default) & Solo modes:** Coordinate `Planner ↔ Executor (+ Reviewer)` across
  multiple sessions/harnesses, or opt into `Solo` mode when one session owns a task
  end-to-end on its own traceable board.
- **Model-tiered Cowork (quality, speed & cost balance):** Pair a high-reasoning model
  (high thinking effort) as **Planner**—co-designing plans with you, publishing
  executable tasks, and reviewing Executor state/evidence—with faster, lower-cost models
  (or low-thinking mode) as **Executors** for bounded slices, test loops, and benchmarks.
- **Seamless session resume & cross-harness handoff:** Because each task persists its
  current state, `Next` action, key decisions, tested revision, and evidence paths on
  disk, any fresh session—even on a different model or harness—can pick up immediately
  via `/task <id> <role|solo>` without re-explaining history.
- **Cross-harness, zero-daemon coordination (`coord.py`):** Share one plain-Markdown
  store across Pi, Antigravity, Codex CLI, and Claude Code with a stdlib Python CLI
  (`status`, `init-task`, `handoff`, `decide`, `compact-task`, `close-task`) providing
  atomic updates, board-size warnings, and exclusive GPU/port/workspace claims with
  advisory `--pid`/`--ttl` stale hints.
- **Clean task forking (`/fork-task`):** Branch verified baseline context and decisions
  into a new parallel or exploratory task while leaving the original task board and
  active claims untouched.
- **Explicit lifecycle & cleanup skills (`/task`, `/local-tests-cleaner`):** Bind any
  session to one task without loading unrelated boards, close tasks into durable
  `README.md` archives with evidence tables, and clean scratch explicitly while
  protecting registered baselines.

## Design philosophy

- **Low contextual aggressiveness:** Keep a tiny always-on router (≤110 words) and load
  only the selected task and active plan—never every board, role manual, or raw log into
  every request.
- **Human-in-the-loop at real gates:** Ask on ambiguity, scope/risk changes, ownership
  conflicts, destructive retirement, acceptance, and publication—not before routine steps.
- **Task isolation, shared coordination:** Roles belong to tasks (not global singleton
  positions) and stay harness-agnostic; across tasks, share only atomic claims,
  dependencies, and project pointers.
- **Readable evidence & small mechanisms:** Bottom-latest logs, clear pass/fail/exception
  records, and deterministic file-locking tools instead of daemons, databases, automatic
  job control, or silent rule rewrites.

Workflow evolution stays explicit: observed friction → proposed change → human approval →
explicit merge → validation. Do not infer permanent rules silently.

## Layout in an adopting project

```text
AGENTS.md                            # Shared router entry point (marked additive merge)
.agents/skills/<name>/SKILL.md       # Shared explicit skills (Pi + Antigravity + Codex)
COWORKERS.md                         # Small index and project pointers
.coworkers/
  WORKFLOW.md                        # On-demand workflow/user guide
  state/
    shared.md                        # Canonical reservations and protections
    tasks/<task_id>.md               # Current state, decisions, handoffs
    locks/                           # Persistent helper lock files, not job leases
  tasks/<task_id>/
    README.md                        # Durable task record and completion summary
    stages/NN_short_description.md   # Optional executable plans/findings
  tools/{coord.py,README.md}         # Local standard-library coordination helper
local_tests/<task_id>/<run_id>/      # Disposable output, not permanent knowledge
```

Adoption claims no existing project directory; records use their own namespace.
Preserve existing evidence paths instead of moving them for aesthetics.
Across worktrees, use one canonical coordination root; versioned records belong in
the task worktree, whose actual path is recorded in its state board.

## Supported harnesses

Pi, Antigravity and Codex share `AGENTS.md` and `.agents/skills/`; Claude Code shares
`AGENTS.md` when no `CLAUDE.md` exists (otherwise uses `.claude/rules/blueberry.md`) and
uses `.claude/skills/`. Full rules and lifecycle steps live in [INSTALL.md](INSTALL.md)
and [harness notes](toolkit/specific/agent-specific/README.md):

| Harness | Router entry point | Skills | Optional `/task` | Adapter |
|---|---|---|---|---|
| **Pi (`1.6.x`)** | `AGENTS.md` (marked merge) | `.agents/skills/<name>/` | `.pi/prompts/task.md` (`/task`) | [pi/README.md](toolkit/specific/agent-specific/pi/README.md) |
| **Antigravity (`1.5.x`)** | `AGENTS.md` (marked merge) | `.agents/skills/<name>/` | `.agents/skills/task/` (`/task`) | [antigravity/README.md](toolkit/specific/agent-specific/antigravity/README.md) |
| **Codex CLI** | `AGENTS.md` (marked merge) | `.agents/skills/<name>/` (`openai.yaml`) | `.agents/skills/task/` (`$task`) | [codex/README.md](toolkit/specific/agent-specific/codex/README.md) |
| **Claude Code (`v2.1.277+`)** | `AGENTS.md` or `.claude/rules/blueberry.md` | `.claude/skills/<name>/` | `.claude/skills/task/SKILL.md` (`/task`) | [claude-code/README.md](toolkit/specific/agent-specific/claude-code/README.md) |
| **Other harnesses** | Verify official docs first | Verify explicit discovery | Optional | [agent-specific/README.md](toolkit/specific/agent-specific/README.md) |

## User guide

New to `blueberry`? Follow the **[5-minute Quick Start](QUICKSTART.md)**, read the
[workflow guide](toolkit/general/WORKFLOW.md), or browse the
[populated multi-task examples](examples/README.md) (sample `COWORKERS.md`, `shared.md`
claims, multi-agent handoff log, and closed task `README.md`). Typical requests:

| Intent | Request / behavior |
|---|---|
| Start/join (cowork, default) | “Work on task `startup_latency` as Executor.” Confirm ambiguity/ownership. |
| Solo task (single session) | “Start solo task `fix_build` to …” or `/task fix_build solo` — one session end-to-end, still tracked on its board and `coord.py` claims. |
| Fork task | Use `/fork-task` or `coord.py fork-task` to branch context for a parallel planner or detour while keeping the origin task clean. |
| Unclear task | Agent offers relevant existing tasks, a proposed new task, or discussion-only. |
| Parallel work | Stay in current checkout by default; use a linked worktree when parallel edits collide; shared claims use one root. |
| Resume | Retain a clear session binding; refresh state or ask if uncertain. |
| Plan | Planner supplies steps, checks, scope, evidence and stop conditions without hidden context. |
| Execute/review | Update changed state and evidence; do not silently change acceptance. |
| Finish | Record outcome, reproduction, tests, evidence and keep/promote/delete/defer disposition. |
| Clean | Explicit task-scoped cleaner; project-wide only on a separate explicit request. |
| Publish | Preserve local history, prepare coherent reviewed commits, validate, then ask before push. |

Planner owns scope, design, core/complex implementation when appropriate, and acceptance
verdicts; Executor handles delegated bounded slices, test/benchmark runs, evidence and its
jobs; Reviewer is optional (especially useful when Planner wrote core code). Roles are
harness-agnostic—any agent or human may fill any role, and one session may fill several.
Several Executors need distinct work items. At meaningful request boundaries reconcile
state and next action; do not write no-op logs or rewrite the plan just because a message
ended.

The [coordination helper guide](toolkit/general/tools/README.md) covers revision-checked
updates, claims, contention and recovery. It is cooperative, local-POSIX coordination,
not a security boundary or a replacement for live availability checks.

## Give this prompt to your agent

```text
Read https://github.com/YouHengfei/blueberry/blob/main/INSTALL.md (or a local blueberry checkout if already cloned) and follow its Setup procedure.
Set up blueberry in the current project for the current agent harness (or specify pi / antigravity / codex / claude-code).
If the source, current project root, or target harness is missing or ambiguous, ask first; never guess or proceed.
Preserve existing instructions, boards, running work, reservations and evidence,
including unrelated harness resources in AGENTS.md, CLAUDE.md, .agents/, .pi/ and .claude/.
Ask before editing a Git-tracked AGENTS.md, CLAUDE.md or .gitignore, resolving conflicts, creating tasks or migrating.
Use local copies, not symlinks. Do not change global settings, run workloads/cleanup, or commit/push.
Validate, report created/preserved/skipped items, explain reload requirements, and include a short quick-start guide.
```

## Update an installation

Installed copies change only through the explicit [update procedure](INSTALL.md#update-procedure);
`git pull` never updates them.

```text
Read https://github.com/YouHengfei/blueberry/blob/main/INSTALL.md (or a local blueberry checkout if already cloned) and follow its Update procedure for
the current project and its installed harness(es).
If the source, project root, or harness is missing or ambiguous, or no installation exists, ask first.
Compare each installed asset with the source; propose an additive merge that preserves
local modifications, unrelated instructions and other harness resources (including
clean migration from legacy .pi/APPEND_SYSTEM.md or .pi/skills/ copies after approval).
Layout/board changes require the documented paused-writer migration; never mix a new
cleaner with an unmigrated live board. Do not run workloads, cleanup or commit/push.
Report applied, skipped and conflicting changes with required reload steps.
```

## Uninstall

Removal follows the [uninstall procedure](INSTALL.md#uninstall-procedure) and reverses
only installed assets; coordination data and evidence are project history.

```text
Read https://github.com/YouHengfei/blueberry/blob/main/INSTALL.md (or a local blueberry checkout if already cloned) and follow its Uninstall procedure to remove the
blueberry installation from the current project for the requested harness(es).
If the source, project root, or harness is missing or ambiguous, ask first; inventory installed pieces before deleting.
Remove only installed blueberry router blocks, skills, prompts, helper and workflow;
revert only blueberry-added ignore rules for deleted assets (keeping preserved state excluded). Restore anything ambiguous by asking.
Preserve COWORKERS.md, .coworkers/ records and state, local_tests and evidence by
default; deleting them requires explicit approval. Never stop jobs or delete evidence.
Validate and report removed, preserved and leftover items.
```

## Agent setup summary

Full step-by-step instructions, multi-harness coexistence rules, selective `info/exclude`
patterns and migration gates are in [INSTALL.md](INSTALL.md):

1. **Inspect:** verify the blueberry source, current project root and target harness
   adapter ([pi](toolkit/specific/agent-specific/pi/README.md),
   [antigravity](toolkit/specific/agent-specific/antigravity/README.md),
   [codex](toolkit/specific/agent-specific/codex/README.md),
   [claude-code](toolkit/specific/agent-specific/claude-code/README.md)); stop if an
   unmigrated board or active writer would be affected.
2. **Select and explain:** map generic assets ([toolkit/README.md](toolkit/README.md)),
   shared `AGENTS.md` + `.agents/skills/` (or `.claude/` for Claude Code), optional
   `/task` helper and one local POSIX coordination root across worktrees.
3. **Create or preserve:** copy regular files, merge `AGENTS.md` inside
   `<!-- blueberry:router:start -->` / `<!-- blueberry:router:end -->` markers (asking
   first if `AGENTS.md` is Git-tracked), record setup provenance in `COWORKERS.md`, add
   `/.coworkers/`, `/COWORKERS.md` and `/local_tests/` to a marked `.gitignore` block
   (without listing `.coworkers/` subdirs; ask first if `.gitignore` is tracked, with
   `info/exclude` as fallback), and selectively exclude local harness copies in
   `info/exclude` without blanket-ignoring `.agents/`, `.pi/` or `.claude/`.
4. **Verify and report:** verify links, skill frontmatter, `coord.py snapshot`, duplicate
   discovery, and `git check-ignore -v` (confirming `/.coworkers/` and local harness
   copies are ignored while tracked harness/project files stay unignored), then report
   changes and harness reload commands.

For publication, local-only task records must be absent from the entire published
history when not approved—not merely removed in its last commit (see
[WORKFLOW.md](toolkit/general/WORKFLOW.md)). The optional `package.json` exports only
general skills for Pi; it neither initializes `.coworkers/` nor authorizes upgrading a
legacy live installation.

## Validation and compatibility

Run isolated checks from this checkout:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

See the [test guide and context-footprint matrix](tests/README.md). Static prompt-size
checks and filesystem concurrency tests are not proof of an LLM's task selection. Pi
(`1.6.x`), Antigravity (`1.5.x`), Codex CLI and Claude Code (`v2.1.277+`) loading rules
are documented; Pi Tier A request assembly (`122 words` delta) and `pi-mock` Tier B
graders are verified offline, while live multi-model Tier B runs (`run_tier_b.py
--confirm-spend`) remain explicit opt-in validation.
