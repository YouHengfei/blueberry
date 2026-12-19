---
name: update-blueberry
description: Usage: /update-blueberry [source_path_or_url]. Audit and update an existing Blueberry installation safely using the upstream update procedure.
disable-model-invocation: true
---

# Update Blueberry

Use only when explicitly invoked to audit and update an existing Blueberry installation
in the current repository. This skill is a thin delegator that always reads the
**upstream** update procedure so older copies never run stale migration rules.

## Procedure

1. **Confirm installation and source (ask first):**
   - Resolve `<target-repository>` (Git top-level or canonical root) and verify an
     existing installation (`COWORKERS.md` / `.coworkers/`). If absent, stop and ask
     whether the user wants first-time Setup instead.
   - Resolve `<blueberry-checkout>` from the argument, `COWORKERS.md` Setup provenance
     (`Source:`), or `.coworkers/install-manifest.json`. If source, root, or installed
     harness(es) is missing or ambiguous, stop and ask.
   - If `<blueberry-checkout>` is a local Git repo, inspect `HEAD`, branch, and dirty
     status; **ask** before running `git pull` (never mutate it silently).

2. **Read upstream procedure and audit read-only first:**
   - Read upstream `<blueberry-checkout>/INSTALL.md` (`## Update procedure`) and follow
     its compatibility, merge, transfer, and `blue-ui` rules verbatim.
   - Run read-only audits using the **upstream** helper before changing any files:
     ```bash
     python3 <blueberry-checkout>/toolkit/general/tools/coord.py --root <canonical-root> check --links --format text
     python3 <blueberry-checkout>/toolkit/general/tools/coord.py --root <canonical-root> install-diff --source <blueberry-checkout> --format text
     ```

3. **Apply approved updates with safety gates:**
   - Propose additive merges for `upstream_only`, `local_only`, `both_modified`, and
     `missing_local` assets (`coord_lib/`, newly added skills, and self-updating
     `update-blueberry`), preserving unrelated instructions and harness configs.
   - **No mixed-version state:** On incompatible layouts, active board schema/order
     mismatches, or index/archive drift, require an approved **paused-writer window**
     (zero active claims/writers) + backup before lossless transfer; if declined or
     writers cannot pause, abort and leave existing assets untouched.
   - Ask before editing Git-tracked `AGENTS.md`, `CLAUDE.md`, or `.gitignore`, or running
     user-global `blue-ui` commands (`--install`/`--sync`/`--init-config`/`--checkhealth`).
     Never run workloads, cleanup, or `git commit`/`git push`.

4. **Refresh manifest, recheck, and report:**
   - Run `coord.py install-diff --source <blueberry-checkout> --write-manifest`, update
     `COWORKERS.md` provenance, and run `coord.py check --links --format text` (`Check: OK`),
     `coord.py status --all --format json`, `git check-ignore -v`, and `git worktree list`
     (flagging linked worktrees needing local router/skill refreshes).
   - Report applied, transferred, skipped, and conflicting items, `blue-ui` status, and
     harness reload steps (advise a fresh session if router or skills changed).
