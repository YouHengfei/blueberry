# RFC 0001: Modular `coord_lib` Refactor and Dual-Surface Single-Project Panel

- **Status:** Accepted — Ready for Stage 1 Implementation
- **Base Release:** `v0.1.0` (`97db25c9aa1b69de22ca0b46cf1defce33ebebf3`)
- **Feature Branch:** `feat/v0.2-modular-coord-and-panel`
- **Date:** 2026-12-12

---

## 1. Motivation & Positioning

Blueberry is built for **one developer orchestrating multiple model-tiered agents** (`Planner ↔ Executor (+ Reviewer)` or `Solo`) across **multiple parallel tasks and harnesses** (Pi, Antigravity, Codex CLI, Claude Code) with minimal always-on context (`<=110` words) and plain-Markdown state in `.coworkers/`.

`v0.1.0` hardened Blueberry's coordination protocol (`coord.py` CAS `--expected`, terminal-state guards, serialized `close-task`/`claim`, scoped `status --task <id>`, `status --attention`, `check --links`, and `install-diff`). Two architectural needs now stand out:

1. **Maintainability of `coord.py`:** `toolkit/general/tools/coord.py` has grown to `2,089` lines in a single file mixing storage, Markdown parsing, templates, claims, task lifecycle, migration/audit, and CLI formatting. Modularizing it by domain makes the core easier to maintain, test, and extend.
2. **Ergonomic visual & SSH cockpit for parallel tasks:** Managing multiple active and closed task boards, auditing local Git diffs before committing, browsing repository code, and inspecting `runs/` logs across a Linux server (over SSH from Mac) and mobile (iPhone) is smoother with an optional UI—provided it stays lightweight, zero-DB, and never bloats Blueberry's zero-daemon core.

---

## 2. Non-Negotiable Invariants

All work under this RFC preserves Blueberry's core guarantees:

1. **Zero-daemon Layer 0 Core:** `AGENTS.md` (`<=110` words), `.coworkers/*.md`, and stdlib Python 3.10+ `coord.py` remain 100% functional without any server, database, Node.js runtime, or network access.
2. **Markdown + `coord.py` as Sole Source of Truth (SSOT):** Every UI surface is a stateless lens. All state mutations (`handoff`, `decide`, `close-task`, `claim`, `release`) go exclusively through `coord.py` with advisory `flock` and CAS `--expected` guards.
3. **Word budgets & test contracts intact:** All static footprint limits in [tests/test_assets.py](../../tests/test_assets.py) (`project.md <= 110`, `WORKFLOW.md <= 550`, `tools/README.md <= 400`, etc.) remain green.
4. **Root `package.json` untouched:** Root [package.json](../../package.json) stays dependency-free and script-free (exporting only `pi.skills`). Any Web Panel lives under its own isolated `panel/package.json`.
5. **Adopting projects stay zero-Node:** Adopting repositories never receive Node/Next.js files inside `.coworkers/`. The Web Panel is an optional standalone companion.
6. **Explicit human gates & clean-room design:** No silent push, auto-cleanup, auto-expiry, or destructive defaults. All designs and implementations are original clean-room work.

---

## 3. Stage 1 — Modular Refactor of `coord.py` → Thin Entrypoint + `coord_lib/`

### 3.1 Target Layout

Keep `toolkit/general/tools/coord.py` as a **thin, stable CLI entrypoint (~35 lines)** so all existing skills, `AGENTS.md`, `INSTALL.md`, tests, and user commands (`python3 .coworkers/tools/coord.py ...`) work with zero breaking changes. Move implementation into a pure-stdlib sibling package `toolkit/general/tools/coord_lib/`:

```text
toolkit/general/tools/
  coord.py                  # Thin CLI entrypoint + backward-compatible re-exports
  README.md                 # Concise CLI guide (<=400 words)
  coord_lib/
    __init__.py             # Public facade re-exports (Store, CoordinationError, etc.)
    errors.py               # CoordinationError, constants, exit codes, regexes
    validation.py           # IDs, session/resource grammar, overlaps, sanitization, resolve_root
    markdown.py             # Section bounds, field/table edits, router extraction, code-fence stripping
    templates.py            # Board/README/tasks-index renderers & _board_warnings
    claims.py               # Claim parse/render, PID/TTL stale hints, claim/annotate/release
    store.py                # POSIX storage kernel: target, safe_path, read, lock, replace, snapshot/update
    tasks.py                # status, task_status, init_task, fork_task, record_entry, compact_task, close_task
    audit.py                # migrate_layout, check, _check_task_links, install_diff
    formatters.py           # Text formatters for status, task_status, check, install_diff
    cli.py                  # argparse wiring & JSON/text output dispatch
```

### 3.2 Compatibility & Install Contract

- **`importlib.util.spec_from_file_location` parity:** Both `tests/test_coord.py` and `tests/test_assets.py` load `coord.py` dynamically by file path. `coord.py` inserts `str(Path(__file__).resolve().parent)` into `sys.path` if absent before importing `coord_lib`, and re-exports `Store`, `CoordinationError`, `SHARED`, `TASKS_INDEX`, `parse_claims`, `render_claims`, `check_task`, `check_session`, `resource`, `overlaps`, `revision`, `resolve_root`, `main`, etc.
- **Local-copy install & `install-diff` parity:** Copying `.coworkers/tools/` copies `coord.py`, `README.md`, and `coord_lib/*.py` as plain readable files. `audit.py`'s `install_diff` auto-discovers `toolkit/general/tools/coord_lib/*.py` in `default_pairs` so upgrades from single-file `v0.1.0` installs cleanly report missing `coord_lib` modules.
- **Docs:** Update [INSTALL.md](../../INSTALL.md) and [toolkit/README.md](../../toolkit/README.md) within existing word budgets.

### 3.3 Stage 1 Acceptance Criteria

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` passes all `77` existing tests plus new tests verifying `spec_from_file_location` import parity, `shutil.copytree` portability, and `install-diff` tracking of `coord_lib/*.py`.
- Zero changes to CLI subcommand syntax, JSON output schemas, or exit codes (`0`, `2`, `3`, `4`).

---

## 4. Stage 2 — Dual-Surface Single-Project Multi-Task UI (Option A)

**Stage 2 v1 Scope:** Target **one project root (`--root`)** and display/switch across **all existing task boards** in that project (active + closed) and their linked Git worktrees. Multi-repo aggregation is deferred to Stage 3C.

### 4.1 Surface A — In-Terminal SSH TUI (`coord_lib/tui.py` → `coord.py ui`)

Designed for working directly inside a Linux SSH / `tmux` session from macOS with **zero browser, zero port forwarding, and zero Node.js requirement**:

- **Runtime:** Pure Python 3.10+ stdlib `curses` (no external dependencies).
- **Capabilities:**
  - Multi-task board list (active + closed toggle) & **Attention** filter (`blocked`, `review`, `[STALE?]` claims).
  - Task detail pane: `state.md` summary/handoffs, `README.md`, active `stages/NN_*.md`, and active claims.
  - Built-in local `git diff` pager (main checkout or task worktree) and `runs/` log tailing.
  - Safe CAS-guarded quick actions (`handoff` note, `decide`, state move, copy/print pickup prompt) routed through `coord_lib`.

### 4.2 Surface B — Standalone `npm`-Installable Next.js Web Panel (`panel/`)

Designed for a clean, ergonomic desktop (Mac browser / "Add to Dock") and mobile (**iPhone Safari PWA** "Add to Home Screen") cockpit with **zero database** and **future `npm` install without cloning source**:

- **Toolchain & Packaging (`panel/package.json`):**
  - `npm` + Next.js (App Router, `output: "standalone"`) + TypeScript + Tailwind CSS.
  - Minimal dependencies: `shiki` (code & diff syntax highlighting), `react-markdown` + `remark-gfm` (task docs/stages), `lucide-react` (icons).
  - **Zero native C++ addons (`node-gyp`-free)** so `npx` / `npm install -g` installs cleanly across Linux and macOS without native compilation.
  - Thin CLI entrypoint (`panel/bin/blueberry-panel.mjs`) launching the prebuilt standalone server against `--root <path>` (`--port`, `--bind`, `--token`, `--readonly`).
  - **Headless Linux SSH startup banner:** Prints a ready-to-copy `ssh -L <port>:127.0.0.1:<port> <host>` command for Mac browser access, and when `--bind` + `--token` are set (e.g. Tailscale IP), prints a terminal ASCII QR code for iPhone Safari PWA pairing.
- **Zero-DB API Route Handlers (`panel/src/app/api/`):**
  - `coord-bridge.ts`: Calls `<root>/.coworkers/tools/coord.py` (with `--root`, `--format json`, CAS `--expected` → HTTP `409` on stale revision).
  - `git-bridge.ts`: Runs `git` (`status --porcelain=v1 -z`, `diff`, `diff --cached`, `log`, `show`, `worktree list --porcelain`, `git grep` — no `rg` dependency) strictly on the project root or its linked worktrees.
  - `fs-guard.ts`: `realpath`-confined reads rejecting symlink escapes, `.git/` internals, binary files, and files `>1 MiB`; `.gitignore`-aware with a toggle for `.coworkers/`.
  - Live refresh: SSE `/api/events` & `/api/runs/tail` with GPFS/NFS-safe mtime polling fallback.
  - Endpoints: `GET /api/overview`, `GET /api/tasks/[id]`, `POST /api/tasks/[id]/action`, `GET /api/git/diff`, `GET /api/code/{tree,file,search}`, `GET /api/runs/tail`, `GET /api/events`.
- **Clean 4-View UI + 4-Tab Task Cockpit (Responsive Desktop Rail / iPhone Bottom Bar):**
  - **Top-level views:** `Attention` (quiet inbox: `blocked`, `review`, `[STALE?]`), `Tasks` (Kanban / List across all active + closed task boards), `Code` (read-only tree + `Cmd+P` fuzzy finder + `git grep` search + Shiki viewer), `Claims` (active locks + release).
  - **Task Cockpit tabs:**
    1. `Overview` — State/Mode/Stage/Owner/Worktree strip, `Next` & Blocker banner, 1-click Copy Pickup Prompt, rendered `stages/*.md` & `README.md`, Decisions & Handoffs timeline, CAS-safe Action Bar (`Handoff`, `Decide`, `Move State`, `Close` with link-check gate).
    2. `Diff` — Worktree/scope selector (`Unstaged`, `Staged`, `Commits`), collapsible file list, Shiki split/unified diff (auto-unified on iPhone), plus **"Quote lines → Handoff"** shortcut (`path:L42-L58`).
    3. `Code` — Read-only syntax-highlighted file viewer scoped to the task's worktree with line numbers, Git status markers, and line-quote shortcut.
    4. `Runs & Logs` — `runs/<run_id>/` file browser + live SSE log tailing + `check --links` status.

### 4.3 Security & Trust Boundaries

- **Loopback by default:** Bind `127.0.0.1` only unless `--bind` is explicitly passed.
- **Remote / Tailscale auth:** Remote binds require a bearer token / pairing cookie (`--token` or auto-generated high-entropy token) plus `Origin` check on mutating routes.
- **Least privilege:** Support `--readonly` mode; confine every file read/write via `realpath` inside registered repo/worktree roots; **zero arbitrary shell execution in v1**.

---

## 5. Stage 3 — Deferred Follow-Up Roadmap

- **Stage 3A (CLI Power Tools in `coord_lib/`):** `coord.py worktree`, `coord.py exec` (structured `runs/<id>/run.json` + failure taxonomy + git revision pin), `Blocked by task:` DAG, `coord.py doctor`, Quick Action prompt macros.
- **Stage 3B (Attention Push & Async Watchers):** Transition hooks (`.coworkers/hooks/on_transition.*`) with templates for Bark (iOS push), ntfy, Feishu, Telegram, macOS + one-shot `watch-job --pid` / `watch-pr`.
- **Stage 3C (Panel v1.5 / v2):** Optional in-browser Markdown editor (`stages/*.md` / `README.md`), opt-in `--enable-tmux` universal harness live view & mid-run steering (`agy`/`pi`/`claude`/`codex`), and multi-repo switcher (`~/.blueberry/repos.json`).

---

## 6. Explicit Anti-Bloat Guardrails ("Do NOT Build")

- No PostgreSQL, Redis, Docker Compose, Helm, or Yjs collab servers.
- No native Expo/Xcode iOS app (avoids 7-day free Apple ID re-signing) or Electron desktop wrapper.
- No 31-CLI headless subprocess driver matrix or ACP/MCP config rewriting treadmill.
- No multi-tenant RBAC, workspaces/orgs, guest permissions, billing, or telemetry.
- No squad-leader "delegate and stop" (preserve Blueberry's hands-on Planner core-code + skeptical audit model).
- No hidden Git refs or hook-bypassing auto-commits; no silent claim auto-expiry or auto-cleanup; no `AGENTS.md` growth past `110` words.

---

## 7. Implementation Status Tracker

| Milestone | Scope | Status |
|---|---|---|
| `v0.1.0` Release | Annotated tag at `97db25c9aa1b` on `main` (`77/77` tests green) | Published (tag + GitHub Release) |
| `RFC 0001` | `docs/rfcs/0001-modular-coord-and-panel.md` on `feat/v0.2-modular-coord-and-panel` | Published on `feat/v0.2-modular-coord-and-panel` |
| **Stage 1** | Refactor `coord.py` → thin entrypoint + `coord_lib/` + `install-diff` & tests | Implemented & verified on `feat/v0.2-modular-coord-and-panel` |
| **Stage 2A** | In-terminal SSH TUI (`coord_lib/tui.py` → `coord.py ui`) | Planned |
| **Stage 2B** | Standalone `npm`-installable Next.js Web Panel (`panel/`) | Planned |
| **Stage 3** | CLI power tools (`worktree`/`exec`/`doctor`), push hooks, `tmux` steering, multi-repo | Deferred |
