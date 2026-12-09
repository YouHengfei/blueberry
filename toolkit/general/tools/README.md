# Coordination helper (`coord.py`)

Python 3.10+ stdlib CLI for atomic board updates, task lifecycle and exclusive resource
claims on local POSIX filesystems (no daemon, network-FS guarantee, or process control).
Copy to `.coworkers/tools/`.

## Rules and limits

- `--root` defaults to the Git common repo root (works from linked worktrees); pass
  `--root` outside Git. No symlinks, hardlinks, or cross-device subtrees.
- Allowed state targets: `COWORKERS.md`, `.coworkers/shared/README.md`,
  `.coworkers/tasks/README.md`, `.coworkers/tasks/<task_id>/state.md` (≤2 MiB UTF-8).
- Short advisory locks only during writes (never while running jobs). Generic `update`
  on `shared/README.md` cannot edit claims; malformed claims fail closed.
- IDs: `task` snake_case ≤64 chars; `session` `[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}`;
  resources slash-separated namespaces (parent/child conflict); table cells ≤512 chars
  (no `|`); `handoff`/`decide` `--msg` single-line ≤1024 chars.

## Commands

```bash
# Cross-task dashboard (active tasks by default, --all includes closed; flags [STALE?])
python3 .coworkers/tools/coord.py status --format text [--all]

# Create or fork tasks (--mode cowork|solo; fork keeps origin untouched)
python3 .coworkers/tools/coord.py init-task --task <id> --goal '<summary>' [--mode cowork|solo] --planner <role/session>
python3 .coworkers/tools/coord.py fork-task --from <src> --task <new> --goal '<summary>' [--mode cowork|solo] --planner <role/session> [--context '<brief>'] [--copy-decisions]

# Atomic append handoff/decision (warns on size or missing stages/README on stage advance)
python3 .coworkers/tools/coord.py handoff --task <id> --by <role/session> --state review --next '<owner — action>' --msg '<outcome>' --print-prompt
python3 .coworkers/tools/coord.py decide  --task <id> --by <role/session> --msg '<decision; rationale; evidence>'

# Archive excess handoffs to history.md; close task into tasks/README.md archive
python3 .coworkers/tools/coord.py compact-task --task <id> [--keep-handoffs 15]
python3 .coworkers/tools/coord.py close-task --task <id> --by <role/session> --verdict '<accepted summary>' --disposition '<keep/delete>'

# Low-level snapshot, CAS update, and paused-writer v2->v3 migration
python3 .coworkers/tools/coord.py snapshot .coworkers/tasks/<id>/state.md
python3 .coworkers/tools/coord.py update <target> --expected <sha256|missing> < proposed.md
python3 .coworkers/tools/coord.py migrate-layout [--dry-run | --apply] [--move-local-tests]

# Exclusive claims (optional --pid / --ttl stale hints) & release
python3 .coworkers/tools/coord.py claim    --task <id> --session <session> --resource <ns1> [--pid <n>] [--ttl <min>] --job '<summary>'
python3 .coworkers/tools/coord.py annotate --task <id> --session <session> --claim <claim-id> [--pid <n>] [--ttl <min>] --job '<summary>'
python3 .coworkers/tools/coord.py release  --task <id> --session <session> --claim <claim-id>
```

## Exit codes and recovery

- **0** success (JSON stdout) · **2** invalid input/state/I/O · **3** stale revision,
  ownership mismatch, active claims, or resource conflict · **4** busy lock (`--timeout 0..30`).
- On exit 3 or I/O failure: `snapshot` afresh and merge—never replay an old body.
- Never unlink `.coworkers/.locks/*.lock`. OS locks clear on crash; claim rows stay.
  Stale release needs owner/user approval + evidence. Clean `.coord-*` only when paused.
