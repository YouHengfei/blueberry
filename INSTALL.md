# Unified installation and lifecycle

Agent-executable procedure for installing, updating and removing blueberry in an
adopting repository across supported coding harnesses. There is no installer script:
deployment uses explicit local copies and human-reviewed merges. See [README.md](README.md)
for copy-paste prompts and [toolkit/README.md](toolkit/README.md) for the generic asset map.

## Core contract

- **Ask first on ambiguity:** if `<blueberry-checkout>`, `<target-repository>` or the
  intended harness (`pi`, `antigravity`, `codex`, `claude-code`, multiple, or another
  harness) is missing or ambiguous, stop and ask. Never install into blueberry itself
  unless explicitly requested.
- **Local copies only:** copy regular files; never create symlinks or follow symlink
  parents/destinations when writing. Installed copies never auto-update on `git pull`.
- **Preserve-first:** inspect existing project instructions, boards, `.coworkers/`,
  `.agents/`, `.pi/`, `.claude/`, running work, reservations and evidence before changing
  anything. Unrelated harness settings, extensions, hooks, MCP configs, skills and prompts
  remain untouched; report collisions instead of removing or overriding them.
- **No side-effect execution:** never change user-global configuration (`~/.pi/`,
  `~/.gemini/`, `~/.codex/`, `~/.claude/`), edit Git-tracked `AGENTS.md`, `CLAUDE.md` or
  `.gitignore` without explicit user approval, start/stop jobs, run cleanup, migrate a
  live board silently, or commit/push during setup, update or uninstall. Reading or
  installing a skill never authorizes invoking it.
- **Response language:** reply (including confirmation questions, reports and quick-start
  guidance) in the language explicitly requested by the user's prompt—or, if unspecified,
  match the language the prompt is written in—while keeping file paths, CLI commands, and
  harness/skill identifiers verbatim.

## Harness and asset matrix

Pi, Antigravity and Codex share `AGENTS.md` + `.agents/skills/` by default; Claude Code
shares `AGENTS.md` when no `CLAUDE.md` exists (otherwise uses `.claude/rules/blueberry.md`)
and uses `.claude/skills/`. All harnesses share one `COWORKERS.md` + `.coworkers/` root:

| Harness | Adapter | Router (`project.md`) | Zero-tracked-diff fallback | General skills | Optional `/task` | Reload & check |
|---|---|---|---|---|---|---|
| **Pi (`1.6.x`)** | [pi/README.md](toolkit/specific/agent-specific/pi/README.md) | `AGENTS.md` (marked merge; check `AGENTS.override.md`) | `.pi/APPEND_SYSTEM.md` (check `<agent-dir>` first) | `.agents/skills/<name>/` (needs `/trust` / `--approve`) | [prompts/task.md](toolkit/specific/agent-specific/pi/prompts/task.md) → `.pi/prompts/task.md` (`/task`) | `/reload`; inspect diagnostics & `/skill:<name>` |
| **Antigravity (`1.5.x`)** | [antigravity/README.md](toolkit/specific/agent-specific/antigravity/README.md) | `AGENTS.md` (marked merge, no frontmatter) | `.agents/rules/blueberry.md` (`trigger: always_on`) | `.agents/skills/<name>/` (check CLI `~/.gemini/antigravity-cli/skills/`) | [skills/task/](toolkit/specific/agent-specific/antigravity/skills/task/SKILL.md) → `.agents/skills/task/` (`/task`) | `/skills reload` & `/skills` (`agy`) or **Customizations** |
| **Codex CLI** | [codex/README.md](toolkit/specific/agent-specific/codex/README.md) | `AGENTS.md` (marked merge; `AGENTS.override.md` shadows it) | Warn: `AGENTS.override.md` replaces `AGENTS.md`; ask first | `.agents/skills/<name>/` (include `agents/openai.yaml`) | [skills/task/](toolkit/specific/agent-specific/antigravity/skills/task/SKILL.md) → `.agents/skills/task/` (`$task`) | Fresh session; `/status` & `/skills` |
| **Claude Code (`v2.1.277+`)** | [claude-code/README.md](toolkit/specific/agent-specific/claude-code/README.md) | `AGENTS.md` (only if no `CLAUDE.md` / `CLAUDE.local.md`), else `.claude/rules/blueberry.md` | `.claude/rules/blueberry.md` (never `CLAUDE.local.md`) | `.claude/skills/<name>/` (ignores `.agents/`) | [skills/task/SKILL.md](toolkit/specific/agent-specific/antigravity/skills/task/SKILL.md) → `.claude/skills/task/SKILL.md` (`/task`) | Fresh session; `/doctor prompt-audit` |
| **Other** | [agent-specific/](toolkit/specific/agent-specific/README.md) | Verify official docs first | Verified untracked rule path | Verified skill dir | Optional | Per official docs |

### Marked router block in `AGENTS.md`

Wrap [toolkit/general/system-prompts/project.md](toolkit/general/system-prompts/project.md)
in HTML comment markers (plain Markdown, **no** YAML frontmatter) so updates and
uninstalls can locate blueberry's section without disturbing project rules:

```markdown
<!-- blueberry:router:start -->
<exact contents of toolkit/general/system-prompts/project.md>
<!-- blueberry:router:end -->
```

## Multi-harness coexistence

When a repository uses several harnesses (`pi`, `antigravity`, `codex`, `claude-code`):

1. **One coordination store:** share one `COWORKERS.md` and `.coworkers/` canonical root.
   Roles are harness-agnostic—any harness may act as Planner, Executor or Reviewer.
2. **One router load per harness:** keep the marked router block in `AGENTS.md` once when
   all active harnesses read it. Never install both `AGENTS.md` and a fallback for the
   same harness (`.pi/APPEND_SYSTEM.md`, `.agents/rules/blueberry.md`, or
   `.claude/rules/blueberry.md`). If `CLAUDE.md` exists, add `.claude/rules/blueberry.md`
   for Claude Code without duplicating into `AGENTS.md`.
3. **Shared vs. Claude skills:** install general skills once in `.agents/skills/<name>/`
   (including `agents/openai.yaml`) for Pi + Antigravity + Codex (never duplicate into
   `.pi/skills/`); copy separately to `.claude/skills/<name>/` only when Claude Code is
   installed (since Claude Code ignores `.agents/`).
4. **Non-colliding `/task` helpers:** `.pi/prompts/task.md` (`/task` in Pi),
   `.agents/skills/task/` (`/task` in Antigravity, `$task` in Codex, `/skill:task` in Pi
   with zero startup overhead), and `.claude/skills/task/SKILL.md` (`/task` in Claude Code)
   coexist cleanly.

## Linked worktrees

Git's common `.git/info/exclude` is shared across linked worktrees and `coord.py`
automatically resolves the canonical main repo root via `--git-common-dir`, **but local
git-excluded files in the main checkout do not appear inside a newly created `task/<id>`
worktree**. When launching an agent directly inside a linked worktree:

1. **Never create a second `.coworkers/shared/` or task board copy** in the worktree; run
   `<main-repo>/.coworkers/tools/coord.py` (or copy `.coworkers/tools/` locally—its
   auto-root still targets `<main-repo>`).
2. **Copy only the local router/skills needed for that worktree's harness** (regular local
   copies, e.g. `.agents/rules/blueberry.md`, `.pi/APPEND_SYSTEM.md`,
   `.claude/rules/blueberry.md`, and selected skills; already ignored by the shared
   `info/exclude` block).
3. **Optional pointer `COWORKERS.md`:** if agents start in the worktree, place a tiny
   local pointer `COWORKERS.md` naming the canonical `<main-repo>` root and workspace
   record path—never an independent active task index. Use `coord.py status --task <id> --format text`
   to print canonical board/stage paths directly from inside a linked worktree.
4. **Shared Git stash hazard:** linked worktrees share `refs/stash` and `.git/config`. Avoid
   `git stash` / `git stash pop` across concurrent worktrees (prefer local commits or
   `git stash create` + `git stash apply <sha>`).

## Setup procedure

### 1. Inspect

Resolve real canonical paths for `<blueberry-checkout>` and `<target-repository>` (Git
top-level where available) and show both. Confirm the target harness(es) and read the
matching [adapter notes](toolkit/specific/agent-specific/README.md). Inspect existing
`AGENTS.override.md`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.agents/`, `.pi/`,
`COWORKERS.md`, `.coworkers/`, Git tracking/ignore status and global skill/rule paths
for collisions.

If a legacy single-board or v2 `.coworkers/state/` workflow or active writer would be
affected, **stop** and propose [legacy board migration](#legacy-board-migration) first.
Never pair `/task-cleaner` or the v3 router with an unmigrated live board.

### 2. Select and explain

Using [toolkit/README.md](toolkit/README.md) and the selected adapter(s), list every file
to create, merge or preserve:

- Generic workflow assets: `COWORKERS.md`, `.coworkers/WORKFLOW.md`,
  `.coworkers/shared/README.md`, `.coworkers/tasks/README.md`, and
  `.coworkers/tools/{coord.py,coord_lib/,README.md}`.
- Router destination: `AGENTS.md` by default. If `AGENTS.md` is already Git-tracked,
  **ask the user explicitly** before modifying it (since `info/exclude` cannot hide edits
  to tracked files), offering either the marked additive merge in `AGENTS.md` or the
  harness's untracked zero-tracked-diff fallback.
- Selected explicit skills (`task-cleaner`, `fork-task`) in
  `.agents/skills/<name>/` (or `.claude/skills/<name>/` for Claude Code) and, if wanted,
  the harness's optional `/task` helper.
- Canonical coordination root on a local POSIX filesystem across participating worktrees
  (see [coordination helper limits](toolkit/general/tools/README.md)); never promise
  network/distributed filesystem locking guarantees.

### 3. Create or preserve

- Identical existing assets need no write. Existing boards remain byte-for-byte unchanged
  during ordinary or repeat setup.
- When creating or merging `AGENTS.md`, preserve every existing line in order and insert
  or update only the `<!-- blueberry:router:start -->` ... `<!-- blueberry:router:end -->`
  block (ask before reordering or removing anything). If using `.agents/rules/blueberry.md`
  as an approved Antigravity fallback, prepend required `trigger: always_on` YAML frontmatter.
- Copy absent approved templates (`COWORKERS.md`, `.coworkers/shared/README.md`,
  `.coworkers/tasks/README.md`), [WORKFLOW.md](toolkit/general/WORKFLOW.md) and
  `.coworkers/tools/`. Populate only verified root, doc, check and namespace pointers;
  never invent owners, claims or tasks. Record setup provenance in `COWORKERS.md`: source
  checkout/revision, installed harness(es), and exact installed asset paths.
- Create `.coworkers/tasks/<task_id>/{state.md,README.md}` only when the user explicitly
  authorizes starting a specific task (`coord.py init-task`); use `coord.py` for
  subsequent coordination writes.
- Configure Git ignore rules for local-only coordination and harness assets:
  - **Project `.gitignore` (whole `/.coworkers/` + `COWORKERS.md`):** preserve existing
    lines and add missing rules inside a `# blueberry:ignore:start` ...
    `# blueberry:ignore:end` block: `/.coworkers/` and `/COWORKERS.md` (because per-task
    `runs/` and `shared/` harnesses live inside `/.coworkers/`, no separate `/local_tests/`
    rule is needed unless preserving legacy outputs). Ignore the entire `/.coworkers/`
    directory—do not list individual `.coworkers/` subdirectories. If `.gitignore` is
    already Git-tracked, **ask the user explicitly** before modifying it—offering
    `.git/info/exclude` (still using whole `/.coworkers/`) as the fallback when zero
    tracked diff is preferred.
  - **Local harness exclusions (`info/exclude`):** resolve
    `git -C <target-repository> rev-parse --path-format=absolute --git-path info/exclude`
    (resolving any relative fallback against `<target-repository>`, never against
    `<blueberry-checkout>`; works in both regular checkouts and linked worktrees—verify no
    symlink on the exclude file or parent before creating). Preserve existing lines and
    append missing rules inside a `# blueberry:exclude:start` ... `# blueberry:exclude:end`
    block for untracked local-only harness assets: `/AGENTS.md` (only when newly created
    for local-only use), `/.agents/skills/task-cleaner/`,
    `/.agents/skills/fork-task/`, `/.agents/skills/task/`, `/.pi/prompts/task.md`,
    `/.claude/skills/task-cleaner/`, `/.claude/skills/fork-task/`,
    `/.claude/skills/task/`, or an approved fallback router (`/.pi/APPEND_SYSTEM.md`,
    `/.agents/rules/blueberry.md`, `/.claude/rules/blueberry.md`)—plus `/.coworkers/` and
    `/COWORKERS.md` here if the user chose the zero-tracked-diff fallback instead of
    `.gitignore`.
  - **Never blanket-ignore `.agents/`, `.pi/` or `.claude/`:** harness directories may
    hold tracked team configs. Report broader existing ignore rules or tracked
    coordination files as conflicts; never run `git rm`. Without Git, report that
    exclusion/versioning is unavailable without initializing a repository.

### 4. Verify and report

- Confirm regular files (no symlinks), valid Markdown links, canonical coordination root,
  matching lowercase-hyphen skill names/frontmatter, and absence of duplicate routers or
  duplicate skill names across `.agents/`, `.pi/` and global directories.
- Run `python3 <target-repository>/.coworkers/tools/coord.py --root <canonical-root> snapshot COWORKERS.md`
  and `snapshot .coworkers/shared/README.md` to verify real-directory ancestry and valid
  claims-table formatting.
- Run `git check-ignore -v` to confirm `/.coworkers/` (including `.coworkers/tasks/` and
  `runs/`), `COWORKERS.md`, and local harness copies are ignored while pre-existing
  tracked `.agents/`, `.claude/`, or project files remain unignored. Confirm any edit to
  tracked `.gitignore` or `AGENTS.md` matches the approved marked block only.
- Review `git status` and diffs: no unrelated edits, global settings changes, job actions,
  artifact deletions or commits. Report created, merged, preserved and skipped items,
  any unresolved conflicts, and exact reload steps (`/reload` in Pi; `/skills reload` and
  `/skills` in `agy` CLI or **Customizations** in Antigravity App/IDE). Do not claim
  interactive harness behavior that was not exercised.
- **Post-install quick-start (first-time setup only):** finish your Setup reply with a
  short, skimmable quick-start card (~15 lines, zero ongoing prompt cost, following the
  [Response language](#core-contract) rule—e.g. Simplified Chinese when prompted in
  Chinese) covering:
  - **Core concepts:** `Task` (one folder `.coworkers/tasks/<id>/` co-locating `state.md`
    live board, `README.md` overview/deliverables, optional `stages/`, and `runs/`
    scratch); `Cowork` (default: `Planner` + `Executor` + optional `Reviewer`) vs `Solo`
    (opt-in single-session ownership); `Shared` (`.coworkers/shared/` for `coord.py`
    exclusive claims plus reusable `scripts/` and `baselines/`).
  - **Starter actions:** inspect active work (`/task` or `python3 .coworkers/tools/coord.py status --format text`);
    start a `cowork` task (*"Start task `<id>` as Planner to …"*, then `/task <id> executor`
    in a second session); start a `solo` task (*"Start solo task `<id>` to …"* or
    `/task <id> solo`); branch or clean (`/fork-task` for a parallel track with origin
    untouched; `/task-cleaner` for explicit `runs/` cleanup and board compaction).
  - **Start fresh:** advise the user to open a **new session** for actual project work
    (clean context without setup noise, and guarantees the newly installed router/skills
    are loaded cleanly).
  - **Full reference:** point to `.coworkers/WORKFLOW.md` (read on demand).

## Update procedure

Installed copies change only through this explicit comparison and merge flow:

1. **Inspect provenance and layout:** resolve `<blueberry-checkout>` and
   `<target-repository>`, read `COWORKERS.md` setup provenance and inspect installed
   generic and harness paths (including legacy Pi `.pi/APPEND_SYSTEM.md`, `.pi/skills/`,
   v2 `.coworkers/state/`, and superseded `local-tests-cleaner` skill directories). If no
   installation exists or a legacy/v2 live board requires migration first, stop and ask.
   Never deploy `/task-cleaner` or the v3 router onto an unmigrated board layout.
2. **Compare and classify:** run `python3 .coworkers/tools/coord.py install-diff --source <blueberry-checkout> --format text`
   (which uses optional `.coworkers/install-manifest.json` base hashes when present and
   compares only the marked `AGENTS.md` router block) to classify each installed blueberry
   asset against source:
   - *Identical (`unchanged`):* keep unchanged.
   - *Clean source update (`upstream_only` — unmodified local copy or marked router block):* propose update.
   - *Local modifications (`local_only` / `both_modified`), legacy Pi path migration, or `local-tests-cleaner` → `task-cleaner`
     rename:* propose an additive merge (removing superseded `.pi/` or `local-tests-cleaner`
     copies only after approval so nothing loads twice).
3. **Apply and record:** if upgrading from v2 during an approved paused-writer window,
   copy updated `.coworkers/tools/`, verify `coord.py migrate-layout --dry-run`,
   and run `coord.py migrate-layout --apply` (keep existing `local_tests/` paths in place
   by default unless `--move-local-tests` is explicitly approved). Preserve `COWORKERS.md`
   index entries, boards/claims, task records and unrelated harness files; update
   `Setup provenance` with the new source revision and asset list (and optional
   `.coworkers/install-manifest.json` recording per-file base SHA-256 and `pre_existed`
   flags for byte-exact uninstall); refresh `.gitignore` / `info/exclude` entries.
4. **Verify and report:** run the verification checks from [Step 4](#4-verify-and-report)
   and report applied, skipped and conflicting items with required reload commands (and
   advise starting a fresh session if the router or skills changed). Skip repeating the
   full first-time quick-start card; briefly note only newly added commands or skills
   (for example `/task-cleaner`, `/fork-task`, `solo` mode, or `migrate-layout`).

## Uninstall procedure

Removal reverses only blueberry-installed assets; coordination history and evidence belong
to the project:

1. **Inventory first:** list blueberry-installed files, marked `AGENTS.md` router block,
   `# blueberry:ignore:start` ... `# blueberry:ignore:end` rules in `.gitignore`, and
   `# blueberry:exclude:start` ... `# blueberry:exclude:end` rules in `info/exclude` from
   provenance and adapter locations (`.agents/skills/{task-cleaner,local-tests-cleaner,fork-task,task}`,
   `.claude/skills/{task-cleaner,local-tests-cleaner,fork-task,task}`, `.pi/prompts/task.md`,
   approved fallback router files, `.coworkers/{WORKFLOW.md,tools/}`). Ask before touching
   anything without clear blueberry provenance or with local edits.
2. **Remove only installed pieces:** delete approved blueberry skill/prompt/helper/workflow
   copies; strip only the marked blueberry block from `AGENTS.md` (deleting `AGENTS.md`
   only if it is untracked and becomes empty). In `.gitignore` / `info/exclude`, remove
   blueberry-added lines for deleted assets while keeping ignore entries for still-present
   preserved untracked paths (`/.coworkers/`, `/COWORKERS.md`, legacy `/local_tests/`, or a
   retained local-only `/AGENTS.md`) so preserved state and `.lock` files do not surface
   as untracked noise unless the user asks to expose or delete them. Leave unrelated
   `.agents/`, `.pi/` and `.claude/` files untouched.
3. **Preserve project history by default:** keep `COWORKERS.md`, `.coworkers/shared/`,
   `.coworkers/tasks/` (including `state.md`, `README.md`, `stages/`, and `runs/`), legacy
   `local_tests/` and all evidence unless the user separately and explicitly approves
   deleting specific coordination/scratch paths. Never stop running jobs or release active
   claims silently.
4. **Verify and report:** check `git status` and diffs, confirm preserved boards/records
   and any approved `.gitignore` state are intact, and report removed, preserved and
   leftover items plus harness reload steps.

## Legacy board migration

Migrating an older single-board or v2 `.coworkers/state/` installation into task-centric
v3 `.coworkers/tasks/<id>/` workspaces is a separate, human-approved operation—never a
silent side effect:

1. Agree a paused-writer window (confirm zero active claims and no running producer/cleaner
   touching changing paths); if work cannot pause, defer migration and keep existing
   installed assets untouched.
2. For v2 → v3 upgrades, inspect `python3 .coworkers/tools/coord.py migrate-layout --dry-run`
   first, then apply `coord.py migrate-layout --apply` after approval (preserve existing
   `local_tests/` paths unless `--move-local-tests` is explicitly requested). For older
   single-board layouts, save a backup outside scratch and split shared claims and task
   state without losing attribution, constraints, timestamps or evidence paths.
3. Convert any legacy newest-first history into bottom-latest order once (never fabricate
   timestamps).
4. Merge updated prompts and `/task-cleaner` together, verify links and `info/exclude`,
   and reload/rebind participating sessions before resuming writers.
