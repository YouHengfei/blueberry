"""Layout migration, cross-file consistency check, link lint, and 3-way install-diff."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .claims import parse_claims
from .errors import (
    ACTIVE_STATES,
    DECISION_WARN_LIMIT,
    HANDOFF_WARN_LIMIT,
    LEGACY_SHARED,
    MODES,
    NUMBERED_STAGE,
    SHARED,
    TASK,
    TASKS_INDEX,
    TERMINAL_STATES,
    CoordinationError,
)
from .markdown import (
    _extract_router_block,
    _extract_section_bullets,
    _parse_task_fields,
    _section_has_table_task,
    _strip_learned_block,
    _strip_markdown_code,
)
from .tasks import _resolve_stage_file
from .validation import check_task, task_board_rel


class AuditMixin:
    def migrate_layout(self, apply=False, move_local_tests=False):
        """Migrate v2 (.coworkers/state/*, optional local_tests/*) to task-centric v3 layout."""
        if self.read("COWORKERS.md") is None:
            raise CoordinationError("COWORKERS.md missing; run approved setup first")
        legacy_shared_path = self.safe_path(LEGACY_SHARED)
        moved_shared = False
        if legacy_shared_path.exists():
            legacy_shared_text = legacy_shared_path.read_text(encoding="utf-8")
            active_claims = parse_claims(legacy_shared_text)
            if active_claims:
                raise CoordinationError(
                    f"legacy {LEGACY_SHARED} holds {len(active_claims)} active claim(s); pause writers and release first",
                    3,
                )
            existing_v3_shared = self.read(SHARED)
            if existing_v3_shared is not None and existing_v3_shared.decode("utf-8") != legacy_shared_text:
                raise CoordinationError(f"both {LEGACY_SHARED} and {SHARED} exist with differing contents")
            moved_shared = True

        legacy_tasks_dir = self.root / ".coworkers/state/tasks"
        moved_boards = []
        if legacy_tasks_dir.exists():
            if legacy_tasks_dir.is_symlink() or not legacy_tasks_dir.is_dir():
                raise CoordinationError("unsafe legacy .coworkers/state/tasks path")
            for entry in sorted(legacy_tasks_dir.iterdir()):
                if entry.is_symlink() or entry.suffix != ".md":
                    raise CoordinationError(f"unexpected entry in legacy tasks dir: {entry.name}")
                task = check_task(entry.stem)
                legacy_rel = f".coworkers/state/tasks/{entry.name}"
                self.safe_path(legacy_rel)
                dest_rel = task_board_rel(task)
                existing_dest = self.read(dest_rel)
                rewritten = (
                    entry.read_text(encoding="utf-8")
                    .replace(LEGACY_SHARED, SHARED)
                    .replace("in `shared.md`", f"in `{SHARED}`")
                    .replace("(`shared.md`)", f"(`{SHARED}`)")
                )
                if existing_dest is not None and existing_dest.decode("utf-8") != rewritten:
                    raise CoordinationError(f"both {legacy_rel} and {dest_rel} exist with differing contents")
                moved_boards.append({"task": task, "from": legacy_rel, "to": dest_rel})

        moved_runs = []
        local_tests_dir = self.root / "local_tests"
        if move_local_tests and local_tests_dir.exists():
            if local_tests_dir.is_symlink() or not local_tests_dir.is_dir():
                raise CoordinationError("unsafe local_tests directory")
            for task_entry in sorted(local_tests_dir.iterdir()):
                if task_entry.is_symlink() or not task_entry.is_dir():
                    raise CoordinationError(f"non-task or symlink entry in local_tests/: {task_entry.name}; move manually")
                task = check_task(task_entry.name)
                for run_entry in sorted(task_entry.iterdir()):
                    if run_entry.is_symlink():
                        raise CoordinationError(f"symlink inside local_tests/{task}: {run_entry.name}")
                    dest_rel = f".coworkers/tasks/{task}/runs/{run_entry.name}"
                    dest_path = self.safe_path(dest_rel, create_parents=apply) if apply else (self.root / dest_rel)
                    if dest_path.exists():
                        raise CoordinationError(f"destination already exists: {dest_rel}")
                    moved_runs.append({"task": task, "from": f"local_tests/{task}/{run_entry.name}", "to": dest_rel})

        coworkers_before = self.read("COWORKERS.md").decode("utf-8")
        coworkers_after = (
            coworkers_before
            .replace("Layout: task-scoped v2.", "Layout: task-centric v3.")
            .replace(".coworkers/state/shared.md", SHARED)
            .replace(".coworkers/state/tasks/<task_id>.md", ".coworkers/tasks/<task_id>/state.md")
            .replace(".coworkers/state/tasks/<id>.md", ".coworkers/tasks/<id>/state.md")
        )
        coworkers_after = re.sub(
            r"\.coworkers/state/tasks/([a-z][a-z0-9]*(?:_[a-z0-9]+)*)\.md",
            r".coworkers/tasks/\1/state.md",
            coworkers_after,
        )
        updated_coworkers = coworkers_after != coworkers_before
        tasks_index_needed = self.read(TASKS_INDEX) is None

        if apply:
            if moved_shared:
                text = legacy_shared_path.read_text(encoding="utf-8")
                with self.lock(SHARED):
                    if self.read(SHARED) is None:
                        self.replace(SHARED, text.encode("utf-8"))
                legacy_shared_path.unlink()
            for item in moved_boards:
                src_path = self.safe_path(item["from"])
                src_text = (
                    src_path.read_text(encoding="utf-8")
                    .replace(LEGACY_SHARED, SHARED)
                    .replace("in `shared.md`", f"in `{SHARED}`")
                    .replace("(`shared.md`)", f"(`{SHARED}`)")
                )
                with self.lock(item["to"]):
                    if self.read(item["to"]) is None:
                        self.replace(item["to"], src_text.encode("utf-8"))
                self._ensure_task_dirs(item["task"])
                src_path.unlink()
            if tasks_index_needed:
                self._ensure_tasks_index()
            if updated_coworkers:
                with self.lock("COWORKERS.md"):
                    self.replace("COWORKERS.md", coworkers_after.encode("utf-8"))
            for item in moved_runs:
                src_run = self.root / item["from"]
                dst_run = self.root / item["to"]
                dst_run.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                shutil.move(str(src_run), str(dst_run))
            if move_local_tests and local_tests_dir.exists():
                for task_entry in sorted(local_tests_dir.iterdir()):
                    if task_entry.is_dir() and not any(task_entry.iterdir()):
                        task_entry.rmdir()
                if not any(local_tests_dir.iterdir()):
                    local_tests_dir.rmdir()
            legacy_locks = self.root / ".coworkers/state/locks"
            if legacy_locks.exists() and not legacy_locks.is_symlink() and legacy_locks.is_dir():
                for lk in list(legacy_locks.glob("*.lock")):
                    if not lk.is_symlink():
                        lk.unlink()
                if not any(legacy_locks.iterdir()):
                    legacy_locks.rmdir()
            for legacy_dir in (legacy_tasks_dir, self.root / ".coworkers/state"):
                if legacy_dir.exists() and not legacy_dir.is_symlink() and legacy_dir.is_dir():
                    if not any(legacy_dir.iterdir()):
                        legacy_dir.rmdir()

        return {
            "applied": apply,
            "moved_shared": moved_shared,
            "moved_boards": moved_boards,
            "moved_runs": moved_runs,
            "tasks_index_created": tasks_index_needed,
            "updated_coworkers": updated_coworkers,
        }

    def check(self, task=None, check_links=False):
        """Read-only cross-file consistency check for one task or the whole coordination root."""
        issues = []
        warnings = []
        if task is not None:
            check_task(task)

        coworkers_text = None
        cw_raw = self.read("COWORKERS.md")
        if cw_raw is None:
            warnings.append("COWORKERS.md missing")
        else:
            coworkers_text = cw_raw.decode()
            if ".coworkers/state/" in coworkers_text:
                issues.append("COWORKERS.md still references legacy .coworkers/state/ paths; migrate to v3 layout")

        legacy_state_dir = self.root / ".coworkers/state"
        if task is None:
            if legacy_state_dir.exists():
                issues.append(
                    "legacy v2 layout detected at .coworkers/state/; run approved 'coord.py migrate-layout --dry-run' and '--apply'"
                )
        elif (self.root / LEGACY_SHARED).exists() or (self.root / f".coworkers/state/tasks/{task}.md").exists():
            issues.append(
                f"{task}: legacy v2 layout detected under .coworkers/state/; run approved 'coord.py migrate-layout --dry-run' and '--apply'"
            )

        archive_text = None
        idx_raw = self.read(TASKS_INDEX)
        if idx_raw is not None:
            archive_text = idx_raw.decode()

        claims = []
        try:
            shared_raw = self.read(SHARED)
            if shared_raw is None:
                warnings.append(f"{SHARED} missing")
            else:
                claims = parse_claims(shared_raw.decode())
        except (CoordinationError, UnicodeDecodeError, OSError) as exc:
            issues.append(f"malformed {SHARED}: {exc}")

        if task is not None:
            task_names = [task]
        else:
            task_names = []
            tasks_dir = self.root / ".coworkers/tasks"
            if tasks_dir.exists() and not tasks_dir.is_symlink() and tasks_dir.is_dir():
                for entry in sorted(tasks_dir.iterdir()):
                    if entry.is_symlink() or not entry.is_dir():
                        continue
                    if TASK.fullmatch(entry.name) and len(entry.name) <= 64 and (entry / "state.md").exists():
                        task_names.append(entry.name)

        ts_prefix_re = re.compile(r"^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2})\b")
        link_issues = []
        for tid in task_names:
            rel = task_board_rel(tid)
            try:
                raw = self.read(rel)
            except (CoordinationError, UnicodeDecodeError, OSError) as exc:
                issues.append(f"{tid}: unreadable state.md ({exc})")
                continue
            if raw is None:
                issues.append(f"{tid}: missing {rel}")
                continue
            text = raw.decode()
            lines = text.splitlines()
            fields = _parse_task_fields(text)
            state_low = fields.get("State", "").strip().lower()
            stage_val = fields.get("Stage", "").strip("` ")
            task_claims = [c for c in claims if c["task"] == tid]

            if state_low in TERMINAL_STATES:
                if coworkers_text is not None and _section_has_table_task(coworkers_text, "## Active task index", tid):
                    issues.append(f"{tid}: closed ({state_low}) but still listed in COWORKERS.md Active task index")
                if archive_text is None or not _section_has_table_task(archive_text, "## Closed task archive", tid):
                    issues.append(f"{tid}: closed ({state_low}) but missing from {TASKS_INDEX} Closed task archive")
                if task_claims:
                    issues.append(f"{tid}: closed ({state_low}) but still holds {len(task_claims)} active claim(s)")
            else:
                if coworkers_text is not None and not _section_has_table_task(coworkers_text, "## Active task index", tid):
                    issues.append(f"{tid}: active ({state_low or '?'}) but missing from COWORKERS.md Active task index")

                headings = {line.strip() for line in lines if line.startswith("## ")}
                for req_heading in ("## Current state", "## Decisions", "## Handoffs"):
                    if req_heading not in headings:
                        issues.append(f"{tid}: missing required section '{req_heading}' in {rel}")

                for req_field in ("Goal", "Mode", "State", "Stage", "Workspace", "Records"):
                    if not fields.get(req_field, "").strip():
                        issues.append(f"{tid}: missing required v3 field '{req_field}' in {rel}")

                mode_low = fields.get("Mode", "").strip().lower()
                if mode_low and mode_low not in MODES:
                    issues.append(f"{tid}: invalid Mode '{fields.get('Mode', '')}' in {rel} (expected cowork or solo)")
                if state_low and state_low not in ACTIVE_STATES:
                    issues.append(
                        f"{tid}: invalid active State '{fields.get('State', '')}' in {rel} (expected {', '.join(ACTIVE_STATES)})"
                    )
                structural_lines = []
                cur_sec = None
                for line in lines:
                    if line.startswith("## "):
                        cur_sec = line.strip()
                        continue
                    if cur_sec in (None, "## Current state", "## Scope and acceptance"):
                        structural_lines.append(line)
                if any(".coworkers/state/" in line for line in structural_lines):
                    issues.append(f"{tid}: {rel} still references legacy .coworkers/state/ paths")

                for sec_heading in ("## Decisions", "## Handoffs"):
                    prev_ts = None
                    for bullet in _extract_section_bullets(text, sec_heading):
                        m_ts = ts_prefix_re.match(bullet)
                        if not m_ts:
                            continue
                        cur_ts = m_ts.group(1)
                        if prev_ts is not None and prev_ts > cur_ts:
                            issues.append(
                                f"{tid}: {sec_heading} is not in bottom-latest chronological order ({prev_ts} before {cur_ts}); reorder chronologically without dropping entries"
                            )
                            break
                        prev_ts = cur_ts

                readme_path = self.root / f".coworkers/tasks/{tid}/README.md"
                if not (readme_path.exists() and not readme_path.is_symlink() and readme_path.is_file()):
                    warnings.append(f"{tid}: missing task overview .coworkers/tasks/{tid}/README.md")

                if stage_val and stage_val.lower() != "single_stage" and NUMBERED_STAGE.fullmatch(stage_val):
                    resolved_rel, _, resolved_exists = _resolve_stage_file(self.root, tid, stage_val)
                    if resolved_rel and not resolved_exists:
                        warnings.append(f"{tid}: missing active stage plan {resolved_rel}")

                handoffs = len(_extract_section_bullets(text, "## Handoffs"))
                decisions = len(_extract_section_bullets(text, "## Decisions"))
                if handoffs > HANDOFF_WARN_LIMIT:
                    warnings.append(
                        f"{tid}: {handoffs} handoffs (>{HANDOFF_WARN_LIMIT}); consider 'coord.py compact-task --task {tid}'"
                    )
                if decisions > DECISION_WARN_LIMIT:
                    warnings.append(
                        f"{tid}: {decisions} decisions (>{DECISION_WARN_LIMIT}); consider 'coord.py compact-task --task {tid}'"
                    )
                if stage_val and stage_val.lower() != "single_stage" and decisions == 0:
                    warnings.append(
                        f"{tid}: multi-stage task ({stage_val}) has 0 Decisions; consider 'coord.py decide' for durable design/scope choices"
                    )
                drift_warn = self._check_board_drift(tid, rel, fields.get("Workspace", ""))
                if drift_warn:
                    warnings.append(drift_warn)

                task_dir = self.root / f".coworkers/tasks/{tid}"
                if task_dir.is_dir() and not task_dir.is_symlink():
                    extra_items = []
                    for entry in sorted(task_dir.iterdir(), key=lambda p: p.name):
                        name = entry.name
                        if name.startswith(".") or name == "__pycache__":
                            continue
                        if entry.is_dir() and not entry.is_symlink():
                            if name not in ("stages", "assets", "runs"):
                                extra_items.append(f"{name}/")
                        elif entry.is_file() and not entry.is_symlink():
                            if name not in ("README.md", "state.md", "history.md"):
                                extra_items.append(name)
                    if extra_items:
                        warnings.append(
                            f"{tid}: non-standard task-root items ({', '.join(extra_items)}); "
                            f"consider moving durable outputs into .coworkers/tasks/{tid}/assets/ and updating links"
                        )

            if check_links:
                link_issues.extend(self._check_task_links(tid))

        issues.extend(link_issues)
        return {
            "root": str(self.root),
            "task": task,
            "ok": not issues,
            "checked_tasks": len(task_names),
            "issues": issues,
            "warnings": warnings,
        }

    def _resolve_drift_workspace(self, raw_workspace):
        raw = (raw_workspace or "").strip().strip("`")
        raw = re.sub(r"\s+\([^)]*\)$", "", raw).strip()
        if not raw or raw in ("(current workspace)", "-"):
            return self.root
        cand = Path(raw).expanduser()
        if not cand.is_absolute():
            cand = (self.root / cand).resolve()
        else:
            cand = cand.resolve()
        if cand.is_dir() and (cand / ".git").exists():
            return cand
        return self.root

    def _check_board_drift(self, tid, board_rel, raw_workspace):
        """Advisory check: warn if tracked workspace code changed >2s after state.md mtime."""
        try:
            state_mtime = (self.root / board_rel).stat().st_mtime
        except OSError:
            return None
        ws = self._resolve_drift_workspace(raw_workspace)
        try:
            inside = subprocess.run(
                ["git", "-C", str(ws), "rev-parse", "--is-inside-work-tree"],
                capture_output=True, text=True, timeout=3,
            )
            if inside.returncode != 0 or inside.stdout.strip() != "true":
                return None

            drifted = False
            st = subprocess.run(
                ["git", "-C", str(ws), "status", "--porcelain"],
                capture_output=True, text=True, timeout=3,
            )
            if st.returncode == 0 and st.stdout:
                for line in st.stdout.splitlines():
                    if len(line) < 4:
                        continue
                    rel = line[3:].strip().strip('"')
                    if " -> " in rel:
                        rel = rel.split(" -> ", 1)[1].strip().strip('"')
                    if not rel or rel == "COWORKERS.md" or rel.startswith(".coworkers/"):
                        continue
                    fpath = ws / rel
                    try:
                        if fpath.exists() and fpath.stat().st_mtime > state_mtime + 2.0:
                            drifted = True
                            break
                    except OSError:
                        continue

            if not drifted:
                lg = subprocess.run(
                    ["git", "-C", str(ws), "log", "-1", "--format=%ct"],
                    capture_output=True, text=True, timeout=3,
                )
                if lg.returncode == 0 and lg.stdout.strip().isdigit():
                    if float(lg.stdout.strip()) > state_mtime + 2.0:
                        drifted = True

            if drifted:
                return f"{tid}: workspace code changed after state.md was updated (board drift); consider 'coord.py handoff'"
        except (OSError, subprocess.SubprocessError):
            return None
        return None

    def _check_task_links(self, task):
        problems = []
        task_dir = self.root / f".coworkers/tasks/{task}"
        readme_path = task_dir / "README.md"
        removed_paths = set()
        if readme_path.is_file() and not readme_path.is_symlink():
            for line in readme_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lstrip().startswith("|") and "removed" in line.lower():
                    for cell_val in line.split("|"):
                        cleaned = cell_val.strip().strip("` ")
                        if cleaned:
                            removed_paths.add(cleaned)
        doc_files = []
        if readme_path.is_file() and not readme_path.is_symlink():
            doc_files.append(readme_path)
        stages_dir = task_dir / "stages"
        if stages_dir.is_dir() and not stages_dir.is_symlink():
            for p in sorted(stages_dir.glob("*.md")):
                if p.is_file() and not p.is_symlink():
                    doc_files.append(p)
        for doc in doc_files:
            rel_doc = doc.relative_to(self.root).as_posix()
            stripped = _strip_markdown_code(doc.read_text(encoding="utf-8", errors="replace"))
            for match in re.finditer(r"\[[^\]\n]+\]\(([^)\n]+)\)", stripped):
                target = match.group(1).strip()
                if not target or target.startswith(("http://", "https://", "mailto:", "#")) or "<" in target:
                    continue
                target_no_anchor = target.split("#", 1)[0]
                if not target_no_anchor:
                    continue
                if target_no_anchor.startswith("file:///tmp/") or target_no_anchor.startswith("/tmp/"):
                    problems.append(f"{rel_doc}: ephemeral /tmp link '{target}'")
                    continue
                if target_no_anchor.startswith("file://"):
                    resolved = Path(target_no_anchor[len("file://"):])
                elif target_no_anchor.startswith("/"):
                    resolved = Path(target_no_anchor)
                else:
                    cand_rel = (doc.parent / target_no_anchor).resolve()
                    cand_root = (self.root / target_no_anchor).resolve()
                    resolved = cand_rel if cand_rel.exists() else cand_root
                if not resolved.exists():
                    try:
                        repo_rel = resolved.relative_to(self.root).as_posix()
                    except ValueError:
                        repo_rel = target_no_anchor
                    if target_no_anchor in removed_paths or repo_rel in removed_paths:
                        continue
                    problems.append(f"{rel_doc}: broken local link '{target}'")
        return problems

    def install_diff(self, source_root, manifest_rel=".coworkers/install-manifest.json", write_manifest=False):
        """Read-only 3-way drift audit comparing installed assets, optional base manifest, and Blueberry source.

        When write_manifest=True, atomically writes/refreshes manifest_rel (inside .coworkers/)
        using the upstream SHA-256 of currently installed managed files as the 3-way merge base.
        """
        src = Path(source_root).expanduser().resolve()
        if not src.is_dir():
            raise CoordinationError(f"source directory not found: {source_root}")

        manifest_path = self.root / manifest_rel
        manifest = None
        if manifest_path.exists():
            if manifest_path.is_symlink() or not manifest_path.is_file():
                raise CoordinationError(f"unsafe manifest path: {manifest_rel}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        default_pairs = [
            ("AGENTS.md", "toolkit/general/system-prompts/project.md", "blueberry:router"),
            (".agents/rules/blueberry.md", "toolkit/general/system-prompts/project.md", "yaml_frontmatter"),
            (".pi/APPEND_SYSTEM.md", "toolkit/general/system-prompts/project.md", "blueberry:router"),
            (".claude/rules/blueberry.md", "toolkit/general/system-prompts/project.md", "blueberry:router"),
            (".coworkers/WORKFLOW.md", "toolkit/general/WORKFLOW.md", None),
            (".coworkers/tools/coord.py", "toolkit/general/tools/coord.py", None),
            (".coworkers/tools/README.md", "toolkit/general/tools/README.md", None),
            (".agents/skills/task-cleaner/SKILL.md", "toolkit/general/skills/task-cleaner/SKILL.md", None),
            (".agents/skills/fork-task/SKILL.md", "toolkit/general/skills/fork-task/SKILL.md", None),
            (".agents/skills/update-blueberry/SKILL.md", "toolkit/general/skills/update-blueberry/SKILL.md", None),
            (".agents/skills/learn-from-target/SKILL.md", "toolkit/general/skills/learn-from-target/SKILL.md", None),
            (".agents/skills/dream-reflect/SKILL.md", "toolkit/general/skills/dream-reflect/SKILL.md", None),
            (".agents/skills/task/SKILL.md", "toolkit/specific/agent-specific/antigravity/skills/task/SKILL.md", None),
            (".pi/prompts/task.md", "toolkit/specific/agent-specific/pi/prompts/task.md", None),
            (".claude/skills/task-cleaner/SKILL.md", "toolkit/general/skills/task-cleaner/SKILL.md", None),
            (".claude/skills/fork-task/SKILL.md", "toolkit/general/skills/fork-task/SKILL.md", None),
            (".claude/skills/update-blueberry/SKILL.md", "toolkit/general/skills/update-blueberry/SKILL.md", None),
            (".claude/skills/learn-from-target/SKILL.md", "toolkit/general/skills/learn-from-target/SKILL.md", None),
            (".claude/skills/dream-reflect/SKILL.md", "toolkit/general/skills/dream-reflect/SKILL.md", None),
            (".claude/skills/task/SKILL.md", "toolkit/specific/agent-specific/antigravity/skills/task/SKILL.md", None),
        ]

        def _strip_yaml_frontmatter(text):
            if text.startswith("---\n"):
                end_idx = text.find("\n---", 4)
                if end_idx != -1:
                    rest = text[end_idx + 4 :]
                    if rest.startswith("\n"):
                        rest = rest[1:]
                    return rest.strip() + "\n"
            return text.strip() + "\n"

        def _hash_bytes(data):
            return hashlib.sha256(data).hexdigest()

        def _has_preexisting_router_context(text):
            start_tag = "<!-- blueberry:router:start -->"
            end_tag = "<!-- blueberry:router:end -->"
            s_idx = text.find(start_tag)
            e_idx = text.find(end_tag)
            if s_idx != -1 and e_idx != -1 and e_idx > s_idx:
                outside = (text[:s_idx] + text[e_idx + len(end_tag) :]).strip()
                return bool(outside)
            return False

        def _compute_shas(local_rel, src_rel, marker):
            local_path = self.root / local_rel
            up_path = (src / src_rel) if src_rel else None
            up_sha = None
            if up_path is not None and up_path.is_file():
                up_bytes = up_path.read_bytes()
                if marker in ("blueberry:router", "yaml_frontmatter"):
                    up_bytes = (up_bytes.decode("utf-8").strip() + "\n").encode("utf-8")
                up_sha = _hash_bytes(up_bytes)
            if not local_path.exists():
                return None, up_sha
            raw_local = local_path.read_bytes()
            if marker == "blueberry:router":
                decoded = raw_local.decode("utf-8")
                extracted = _extract_router_block(decoded)
                if extracted is not None:
                    local_sha = _hash_bytes(extracted.encode("utf-8"))
                elif local_rel == ".claude/rules/blueberry.md":
                    local_sha = _hash_bytes((_strip_learned_block(decoded).strip() + "\n").encode("utf-8"))
                else:
                    local_sha = _hash_bytes(raw_local)
            elif marker == "yaml_frontmatter":
                decoded = raw_local.decode("utf-8")
                stripped = _strip_yaml_frontmatter(decoded)
                extracted = _extract_router_block(stripped)
                cleaned = extracted if extracted is not None else (_strip_learned_block(stripped).strip() + "\n")
                local_sha = _hash_bytes(cleaned.encode("utf-8"))
            else:
                local_sha = _hash_bytes(raw_local)
            return local_sha, up_sha

        coord_lib_src = src / "toolkit/general/tools/coord_lib"
        coord_lib_pairs = []
        if coord_lib_src.is_dir() and not coord_lib_src.is_symlink():
            for mod in sorted(coord_lib_src.glob("*.py")):
                if mod.is_file() and not mod.is_symlink():
                    coord_lib_pairs.append((
                        f".coworkers/tools/coord_lib/{mod.name}",
                        f"toolkit/general/tools/coord_lib/{mod.name}",
                        None,
                    ))

        general_skills_src = src / "toolkit/general/skills"
        general_skill_names = []
        if general_skills_src.is_dir() and not general_skills_src.is_symlink():
            for sdir in sorted(general_skills_src.iterdir()):
                if sdir.is_dir() and not sdir.is_symlink():
                    sfile = sdir / "SKILL.md"
                    if sfile.is_file() and not sfile.is_symlink():
                        general_skill_names.append(sdir.name)
        dynamic_skill_pairs = []
        seen_default_paths = {p[0] for p in default_pairs}
        for prefix in (".agents/skills", ".claude/skills"):
            for sname in general_skill_names:
                lrel = f"{prefix}/{sname}/SKILL.md"
                if lrel not in seen_default_paths:
                    dynamic_skill_pairs.append((lrel, f"toolkit/general/skills/{sname}/SKILL.md", None))

        manifest_written = False
        if write_manifest:
            rel_parts = Path(manifest_rel).parts
            if Path(manifest_rel).is_absolute() or not rel_parts or rel_parts[0] != ".coworkers" or any(p in (".", "..") for p in rel_parts):
                raise CoordinationError("manifest path for --write-manifest must be a safe relative path under .coworkers/")
            dest_manifest = self.safe_path(manifest_rel, create_parents=True)
            prev_files = manifest.get("files", {}) if (manifest is not None and isinstance(manifest.get("files"), dict)) else {}

            discovered = {}
            for local_rel, src_rel, marker in (*default_pairs, *dynamic_skill_pairs, *coord_lib_pairs):
                cand = self.root / local_rel
                if not cand.exists() or cand.is_symlink() or not cand.is_file():
                    continue
                if local_rel in ("AGENTS.md", ".pi/APPEND_SYSTEM.md"):
                    raw_txt = cand.read_text(encoding="utf-8", errors="replace")
                    if _extract_router_block(raw_txt) is None and "# Task-local collaboration" not in raw_txt:
                        continue
                discovered[local_rel] = (src_rel, marker)
            for local_rel, meta in prev_files.items():
                if local_rel in discovered or not isinstance(meta, dict):
                    continue
                cand = self.root / local_rel
                if cand.exists() and not cand.is_symlink() and cand.is_file():
                    discovered[local_rel] = (meta.get("source"), meta.get("marker_block"))

            new_files = {}
            for local_rel in sorted(discovered):
                src_rel, marker = discovered[local_rel]
                local_sha, up_sha = _compute_shas(local_rel, src_rel, marker)
                base_sha = up_sha if up_sha is not None else local_sha
                prev_meta = prev_files.get(local_rel) if isinstance(prev_files.get(local_rel), dict) else {}
                if "pre_existed" in prev_meta:
                    pre_existed = bool(prev_meta["pre_existed"])
                elif local_rel in ("AGENTS.md", ".pi/APPEND_SYSTEM.md"):
                    pre_existed = _has_preexisting_router_context((self.root / local_rel).read_text(encoding="utf-8", errors="replace"))
                else:
                    pre_existed = False
                entry_meta = {"source": src_rel, "sha256": base_sha, "pre_existed": pre_existed}
                if marker:
                    entry_meta["marker_block"] = marker
                new_files[local_rel] = entry_meta

            src_rev = None
            if (src / ".git").exists():
                rev_proc = subprocess.run(
                    ["git", "-C", str(src), "rev-parse", "HEAD"],
                    capture_output=True, text=True, timeout=3, check=False,
                )
                if rev_proc.returncode == 0 and rev_proc.stdout.strip():
                    src_rev = rev_proc.stdout.strip()

            manifest = {
                "schema_version": 1,
                "source_root": str(src),
                "source_revision": src_rev,
                "files": new_files,
            }
            payload = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            fd, tmp_name = tempfile.mkstemp(prefix=".manifest-", dir=dest_manifest.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    os.fchmod(stream.fileno(), 0o600)
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(tmp_name, dest_manifest)
                dir_fd = os.open(dest_manifest.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            finally:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            manifest_written = True

        entries = []
        if manifest is not None and isinstance(manifest.get("files"), dict):
            manifest_files = manifest["files"]
            for local_rel, meta in sorted(manifest_files.items()):
                entries.append((local_rel, meta.get("source"), meta.get("sha256"), meta.get("marker_block")))
            if ".coworkers/tools/coord.py" in manifest_files:
                for local_rel, src_rel, marker in coord_lib_pairs:
                    if local_rel not in manifest_files:
                        entries.append((local_rel, src_rel, None, marker))
            entry_paths = {e[0] for e in entries}
            for prefix in (".agents/skills", ".claude/skills"):
                if any(p.startswith(f"{prefix}/") for p in entry_paths):
                    for sname in general_skill_names:
                        lrel = f"{prefix}/{sname}/SKILL.md"
                        if lrel not in entry_paths:
                            entries.append((lrel, f"toolkit/general/skills/{sname}/SKILL.md", None, None))
                            entry_paths.add(lrel)
        else:
            for local_rel, src_rel, marker in (*default_pairs, *dynamic_skill_pairs):
                cand = self.root / local_rel
                if not cand.exists():
                    continue
                if local_rel in ("AGENTS.md", ".pi/APPEND_SYSTEM.md") and cand.is_file():
                    raw_txt = cand.read_text(encoding="utf-8", errors="replace")
                    if _extract_router_block(raw_txt) is None and "# Task-local collaboration" not in raw_txt:
                        continue
                entries.append((local_rel, src_rel, None, marker))
            if (self.root / ".coworkers/tools/coord.py").exists():
                for local_rel, src_rel, marker in coord_lib_pairs:
                    entries.append((local_rel, src_rel, None, marker))
            entry_paths = {e[0] for e in entries}
            for prefix in (".agents/skills", ".claude/skills"):
                if any(p.startswith(f"{prefix}/") for p in entry_paths):
                    for sname in general_skill_names:
                        lrel = f"{prefix}/{sname}/SKILL.md"
                        if lrel not in entry_paths:
                            entries.append((lrel, f"toolkit/general/skills/{sname}/SKILL.md", None, None))
                            entry_paths.add(lrel)

        results = []
        local_paths_for_ignore = []
        for local_rel, src_rel, base_sha, marker in entries:
            local_sha, up_sha = _compute_shas(local_rel, src_rel, marker)
            if local_sha is None:
                results.append({"path": local_rel, "source": src_rel, "status": "missing_local", "base_sha256": base_sha, "upstream_sha256": up_sha})
                continue
            local_paths_for_ignore.append(local_rel)

            if base_sha is None:
                status = "unchanged" if (up_sha is not None and local_sha == up_sha) else "unmanaged_no_base"
            elif up_sha is None:
                status = "missing_upstream"
            elif local_sha == base_sha and up_sha == base_sha:
                status = "unchanged"
            elif local_sha == base_sha and up_sha != base_sha:
                status = "upstream_only"
            elif local_sha != base_sha and up_sha == base_sha:
                status = "local_only"
            elif local_sha == up_sha:
                status = "unchanged"
            else:
                status = "both_modified"

            results.append({
                "path": local_rel,
                "source": src_rel,
                "status": status,
                "base_sha256": base_sha,
                "local_sha256": local_sha,
                "upstream_sha256": up_sha,
            })

        unignored = []
        if (self.root / ".git").exists():
            for rel in local_paths_for_ignore:
                if rel == "AGENTS.md":
                    continue
                proc = subprocess.run(
                    ["git", "-C", str(self.root), "check-ignore", "-q", rel],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                )
                if proc.returncode != 0:
                    unignored.append(rel)

        out = {
            "root": str(self.root),
            "source": str(src),
            "manifest_found": manifest is not None,
            "files": results,
            "unignored_local_assets": unignored,
        }
        if manifest_written:
            out["manifest_written"] = True
            out["manifest_path"] = manifest_rel
        return out
