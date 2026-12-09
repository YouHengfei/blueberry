#!/usr/bin/env python3
"""Cooperative Markdown coordination on local POSIX filesystems; stdlib only."""

import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid

try:
    import fcntl
except ImportError:
    fcntl = None

MAX_BYTES = 2 * 1024 * 1024
SHARED = ".coworkers/shared/README.md"
TASKS_INDEX = ".coworkers/tasks/README.md"
LOCKS_DIR = ".coworkers/.locks"
LEGACY_SHARED = ".coworkers/state/shared.md"
START = "<!-- blueberry:claims:start -->"
END = "<!-- blueberry:claims:end -->"
HEADER = "| Claim | Task | Session | Resources | Since | Job |"
SEPARATOR = "|---|---|---|---|---|---|"
TASK = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z")
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
COMPONENT = re.compile(r"[A-Za-z0-9_.:-]+\Z")
STATES = ("ready", "running", "blocked", "review", "done", "cancelled")
MODES = ("cowork", "solo")
HANDOFF_WARN_LIMIT = 15
DECISION_WARN_LIMIT = 20
BOARD_WARN_BYTES = 16 * 1024
PID_PATTERN = re.compile(r"\bpid\s*[=:\s]\s*(\d+)\b", re.IGNORECASE)
TTL_PATTERN = re.compile(r"\bttl\s*[=:\s]\s*(\d+)\s*m\b", re.IGNORECASE)


class CoordinationError(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def check_task(value):
    if len(value) > 64 or not TASK.fullmatch(value):
        raise CoordinationError("task must be snake_case, start with a letter, and be <=64 characters")
    return value


def check_session(value):
    if not SESSION.fullmatch(value):
        raise CoordinationError("invalid session identity")
    return value


def task_board_rel(task):
    check_task(task)
    return f".coworkers/tasks/{task}/state.md"


def task_record_rel(task):
    check_task(task)
    return f".coworkers/tasks/{task}/README.md"


def task_history_rel(task):
    check_task(task)
    return f".coworkers/tasks/{task}/history.md"


def cell(value):
    if not value or len(value) > 512 or value != value.strip():
        raise CoordinationError("empty, padded or oversized table cell")
    if "|" in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise CoordinationError("table cells cannot contain pipes or control characters")
    return value


def entry_text(value, label="message", max_len=1024):
    if not value or value != value.strip():
        raise CoordinationError(f"{label} must be non-empty single-line text without leading/trailing whitespace")
    if len(value) > max_len:
        raise CoordinationError(f"{label} exceeds {max_len} characters (got {len(value)}); keep board entries concise and link stage docs for detail")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise CoordinationError(f"{label} cannot contain newlines or control characters")
    return value


def resource(value):
    cell(value)
    parts = value.split("/")
    if len(parts) < 2 or any(p in ("", ".", "..") or not COMPONENT.fullmatch(p) for p in parts):
        raise CoordinationError("resource must be a canonical slash-separated namespace, without dot segments")
    return value


def overlaps(left, right):
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


def revision(content):
    return "missing" if content is None else hashlib.sha256(content).hexdigest()


def resolve_root(explicit_root=None, cwd=None):
    """Return explicit canonical root or auto-detect main Git repo root via git-common-dir."""
    if explicit_root is not None:
        return Path(explicit_root)
    base = Path(cwd) if cwd is not None else Path.cwd()
    try:
        proc = subprocess.run(
            ["git", "-C", str(base), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
    except OSError as exc:
        raise CoordinationError("git unavailable; pass --root explicitly") from exc
    if proc.returncode != 0:
        raise CoordinationError("not inside a Git worktree; pass --root explicitly")
    common = Path(proc.stdout.strip())
    if common.name != ".git":
        raise CoordinationError("cannot infer workspace root from bare Git common dir; pass --root explicitly")
    return common.parent.resolve()


def parse_claims(text):
    if text.count(START) != 1 or text.count(END) != 1:
        raise CoordinationError("shared board needs exactly one claims block; no automatic migration")
    start, end = text.index(START) + len(START), text.index(END)
    if end < start:
        raise CoordinationError("reversed claims markers")
    lines = text[start:end].strip().splitlines()
    if lines[:2] != [HEADER, SEPARATOR]:
        raise CoordinationError("invalid claims table header")
    claims, seen, occupied = [], set(), []
    for line in lines[2:]:
        if not line.startswith("|") or not line.endswith("|"):
            raise CoordinationError("invalid claims row")
        fields = [p.strip() for p in line[1:-1].split("|")]
        if len(fields) != 6:
            raise CoordinationError("claims rows need six cells")
        claim_id, task, session, resources, since, job = map(cell, fields)
        if not re.fullmatch(r"[0-9a-f]{32}", claim_id) or claim_id in seen:
            raise CoordinationError("invalid or duplicate claim ID")
        check_task(task)
        check_session(session)
        try:
            datetime.strptime(since, "%Y-%m-%d %H:%M")
        except ValueError as exc:
            raise CoordinationError("invalid claim timestamp") from exc
        items = [resource(item) for item in resources.split(", ")]
        for item in items:
            if any(overlaps(item, previous) for previous in occupied):
                raise CoordinationError("existing claims contain overlapping resources; resolve with owners")
            occupied.append(item)
        seen.add(claim_id)
        claims.append(dict(zip(("claim", "task", "session", "resources", "since", "job"),
                               (claim_id, task, session, items, since, job))))
    return claims


def render_claims(text, claims):
    rows = [HEADER, SEPARATOR]
    for claim in claims:
        rows.append("| " + " | ".join((claim["claim"], claim["task"], claim["session"],
                                       ", ".join(claim["resources"]), claim["since"], claim["job"])) + " |")
    before, remainder = text.split(START)
    _, after = remainder.split(END)
    return before + START + "\n" + "\n".join(rows) + "\n" + END + after


def _section_bounds(lines, heading):
    start = next((i for i, line in enumerate(lines) if line.strip() == heading), None)
    if start is None:
        raise CoordinationError(f"missing required section: {heading}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return start, end


def _parse_task_fields(text):
    fields = {}
    for line in text.splitlines():
        if line.startswith("## ") and fields:
            break
        if not line.startswith("- ") or ":" not in line:
            continue
        raw_key, raw_val = line[2:].split(":", 1)
        key_s = raw_key.strip()
        val = raw_val.strip()
        if key_s.startswith("**") and not key_s.endswith("**") and val.startswith("**"):
            val = val[2:].lstrip()
        key = key_s.strip("*_` ")
        if not key:
            continue
        if key in ("State", "Status") and len(val) >= 2 and val.startswith("`") and val.endswith("`"):
            val = val[1:-1].strip()
        fields[key] = val
    if "State" not in fields and "Status" in fields:
        fields["State"] = fields["Status"]
    if "Goal" not in fields and "Purpose" in fields:
        fields["Goal"] = fields["Purpose"]
    return fields


def _update_section_field(lines, start, end, label, value):
    prefix = f"- {label}:"
    for idx in range(start + 1, end):
        if lines[idx].startswith(prefix):
            if value == "":
                del lines[idx]
                return end - 1
            lines[idx] = f"{prefix} {value}"
            return end
    if value == "":
        return end
    insert_at = end
    while insert_at > start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, f"{prefix} {value}")
    return end + 1


def _append_section_line(lines, heading, entry):
    start, end = _section_bounds(lines, heading)
    insert_at = end
    while insert_at > start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, entry)
    return lines


def _append_table_row(text, heading, row, missing_msg):
    lines = text.splitlines()
    start, end = _section_bounds(lines, heading)
    sep = next((i for i in range(start + 1, end) if lines[i].strip().startswith("|---")), None)
    if sep is None:
        raise CoordinationError(missing_msg)
    insert_at = sep + 1
    while insert_at < end and lines[insert_at].lstrip().startswith("|"):
        insert_at += 1
    lines.insert(insert_at, row)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def _append_index_row(text, row):
    return _append_table_row(text, "## Active task index", row, "missing Active task index table in COWORKERS.md")


def _append_archive_row(text, row):
    return _append_table_row(text, "## Closed task archive", row, "missing Closed task archive table in tasks/README.md")


def _remove_index_row(text, task):
    lines = text.splitlines()
    start, end = _section_bounds(lines, "## Active task index")
    removed = False
    kept = []
    for idx, line in enumerate(lines):
        if start < idx < end and line.lstrip().startswith("|") and f"| {task} |" in line:
            removed = True
            continue
        kept.append(line)
    return "\n".join(kept) + ("\n" if text.endswith("\n") else ""), removed


def _extract_section_bullets(text, heading):
    lines = text.splitlines()
    try:
        start, end = _section_bounds(lines, heading)
    except CoordinationError:
        return []
    return [line for line in lines[start + 1 : end] if line.startswith("- ")]


def _format_job(job, pid=None, ttl=None):
    parts = []
    if pid is not None:
        if not isinstance(pid, int) or isinstance(pid, bool) or pid < 1:
            raise CoordinationError("--pid must be a positive integer")
        parts.append(f"pid={pid}")
    if ttl is not None:
        if not isinstance(ttl, int) or isinstance(ttl, bool) or not 1 <= ttl <= 43200:
            raise CoordinationError("--ttl must be an integer between 1 and 43200 minutes")
        parts.append(f"ttl={ttl}m")
    text = (job or "").strip()
    if parts:
        if text and text != "-":
            parts.append(text)
        formatted = "; ".join(parts)
    else:
        formatted = text or "-"
    return cell(formatted)


def _pid_alive_local(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


def _claim_stale_hints(claim, now=None):
    hints = []
    job = claim.get("job", "")
    pid_match = PID_PATTERN.search(job)
    if pid_match:
        pid = int(pid_match.group(1))
        if pid >= 1 and not _pid_alive_local(pid):
            hints.append(f"pid {pid} not running (local host)")
    ttl_match = TTL_PATTERN.search(job)
    if ttl_match:
        ttl_minutes = int(ttl_match.group(1))
        try:
            since_dt = datetime.strptime(claim.get("since", ""), "%Y-%m-%d %H:%M")
            ref_now = now if now is not None else datetime.now()
            age_minutes = int((ref_now - since_dt).total_seconds() // 60)
            if age_minutes > ttl_minutes:
                hints.append(f"age {age_minutes}m > ttl {ttl_minutes}m")
        except ValueError:
            pass
    return hints


def _board_warnings(task, text, byte_len, root=None, kind=None, prev_stage=None, new_stage=None, prev_board_mtime=None):
    warnings = []
    handoffs = len(_extract_section_bullets(text, "## Handoffs"))
    decisions = len(_extract_section_bullets(text, "## Decisions"))
    if handoffs > HANDOFF_WARN_LIMIT:
        warnings.append(
            f"handoffs={handoffs} (>{HANDOFF_WARN_LIMIT}); consider 'coord.py compact-task --task {task}', '/fork-task', or 'close-task'"
        )
    if decisions > DECISION_WARN_LIMIT:
        warnings.append(
            f"decisions={decisions} (>{DECISION_WARN_LIMIT}); review with '/task-cleaner' (preserve binding constraints)"
        )
    if byte_len > BOARD_WARN_BYTES:
        warnings.append(
            f"board size {byte_len}B (>{BOARD_WARN_BYTES}B); consider compacting or closing/forking task '{task}'"
        )
    if root is not None and kind == "handoff":
        active_stage = (new_stage or _parse_task_fields(text).get("Stage", "")).strip("` ")
        if active_stage and active_stage.lower() != "single_stage":
            stages_dir = root / f".coworkers/tasks/{task}/stages"
            has_stage_md = (
                stages_dir.exists() and not stages_dir.is_symlink() and stages_dir.is_dir()
                and any(p.suffix == ".md" and not p.is_symlink() and p.is_file() for p in stages_dir.iterdir())
            )
            if not has_stage_md:
                warnings.append(
                    f"multi-stage task '{task}' (stage={active_stage}) has no file in .coworkers/tasks/{task}/stages/; record stage plans/notes in stages/NN_<slug>.md"
                )
        if new_stage and prev_stage and new_stage != prev_stage:
            readme_path = root / task_record_rel(task)
            if (
                readme_path.exists() and not readme_path.is_symlink() and readme_path.is_file()
                and prev_board_mtime is not None and readme_path.stat().st_mtime < prev_board_mtime
            ):
                warnings.append(
                    f"stage advanced ({prev_stage} -> {new_stage}) while {task_record_rel(task)} predates previous state.md; reconcile stage validation/deliverables in README.md"
                )
    return warnings


def _render_tasks_index():
    return (
        "# Task workspaces\n\n"
        "Each task directory `.coworkers/tasks/<task_id>/` keeps its operational and durable files together:\n\n"
        "- `README.md` — human overview, progressive stage validation, and verbatim key deliverable paths\n"
        "- `state.md` — live `coord.py` board: current status, `Next` owner, binding decisions, and newest handoffs\n"
        "- `stages/NN_<slug>.md` — optional stage plan, execution notes, review verdict, and stage deliverables\n"
        "- `runs/<run_id>/` — per-run scripts, configs, raw logs, traces, and scratch outputs (cleaned by `/task-cleaner`)\n"
        "- `history.md` — archived older handoffs created on demand by `coord.py compact-task`\n\n"
        "Active tasks are listed in `COWORKERS.md`. Closed tasks are archived below by `coord.py close-task`.\n\n"
        "## Closed task archive\n\n"
        "| Closed | Task ID | Outcome | Lineage | Summary / verdict | Record |\n"
        "|---|---|---|---|---|---|\n"
    )


def _render_task_board(task, goal, planner, workspace, mode="cowork", forked_from=None, context=None, copied_decisions=()):
    if mode not in MODES:
        raise CoordinationError(f"mode must be one of: {', '.join(MODES)}")
    fork_line = f"- Forked from: {forked_from}\n" if forked_from else ""
    deps_line = (
        f"- Dependencies: forked from `{forked_from}` (origin board unchanged; register cross-task uses in `{SHARED}`)\n\n"
        if forked_from
        else f"- Dependencies: (register cross-task uses in `{SHARED}`)\n\n"
    )
    decision_lines = list(copied_decisions)
    if forked_from and context:
        decision_lines.append(f"- {datetime.now().strftime('%Y-%m-%d %H:%M')} {planner} — forked from `{forked_from}`: {context}")
    decisions_body = ("\n".join(decision_lines) + "\n\n") if decision_lines else "\n"
    if mode == "solo":
        role_block = (
            f"- Owner: {planner}\n"
            f"- Next: {planner} — execute and log milestones\n"
        )
        check_line = "- Acceptance check: (plan/command, expected result, negative cases; label self-checks)\n"
    else:
        role_block = (
            f"- Planner: {planner}\n"
            "- Executors: (unassigned)\n"
            "- Reviewer: (optional)\n"
            f"- Next: {planner} — define plan and acceptance checks\n"
        )
        check_line = "- Planner-owned acceptance check (before `ready`): (plan/command, expected result, negative cases; WORKFLOW.md §2)\n"
    return (
        f"# Task: {task}\n\n"
        "## Current state\n\n"
        f"- Goal: {goal}\n"
        f"{fork_line}"
        f"- Mode: {mode}\n"
        "- State: ready\n"
        "- Stage: single_stage\n"
        f"{role_block}"
        f"- Workspace: {workspace}\n"
        f"- Records: {task_record_rel(task)}\n"
        f"- Plan: (inline or .coworkers/tasks/{task}/stages/NN_slug.md)\n\n"
        "## Scope and acceptance\n\n"
        "- Write scope & non-goals: (intended scope is not an active claim)\n"
        "- Acceptance: (observable checks, thresholds, exceptions)\n"
        f"{check_line}"
        f"{deps_line}"
        "## Open questions\n\n"
        "## Decisions\n\n"
        f"{decisions_body}"
        "## Handoffs\n\n"
        "## Retained artifacts\n\n"
        "| Added | Path | Purpose / reproduction | Consumers / protection | Last used |\n"
        "|---|---|---|---|---|\n\n"
        "## Closure\n\n"
        "- Acceptance / exceptions:\n"
        "- Task README & cleanup disposition:\n"
        "- Owned jobs stopped & claims released:\n"
        "- Publication: local only unless authorized.\n"
    )


def _render_task_record(task, goal, forked_from=None, context=None):
    lineage = f" · Forked from: `{forked_from}`" if forked_from else ""
    ctx = f"\n\nContext from `{forked_from}`: {context}" if (forked_from and context) else ""
    return (
        f"# {task}\n\n"
        f"Task ID: `{task}` · Outcome: in progress{lineage}\n\n"
        "## At a glance\n\n"
        f"{goal}{ctx}\n\n"
        "## Validation\n\n"
        "| Check | Code / config / environment | Baseline | Result | Acceptance / exception |\n"
        "|---|---|---|---|---|\n\n"
        "## Evidence manifest\n\n"
        "| Artifact / deliverable path | Retained or removed | Provenance / checksum | Purpose |\n"
        "|---|---|---|---|---|\n\n"
        "## Closure\n\n"
        "- Acceptance & exceptions:\n"
        "- Keep / promote / delete / defer disposition:\n"
        "- Owned jobs stopped / claims released:\n"
        "- Publication status: local only unless authorized\n"
    )


class Store:
    def __init__(self, root, timeout=2):
        if fcntl is None or not hasattr(os, "O_NOFOLLOW"):
            raise CoordinationError("local POSIX filesystem support is required; unsupported platform")
        self.root = Path(root).expanduser().absolute()
        if self.root != self.root.resolve():
            raise CoordinationError("use the real canonical root, without symlinks or dot segments")
        if not math.isfinite(timeout) or not 0 <= timeout <= 30:
            raise CoordinationError("lock timeout must be between 0 and 30 seconds")
        self.timeout = timeout
        # Do not silently resolve aliases: every writer must use the same real root.
        for path in (*reversed(self.root.parents), self.root):
            if path.is_symlink() or not path.is_dir():
                raise CoordinationError("coordination root and its parents must be real directories")
        self.device = self.root.stat().st_dev

    def target(self, name):
        valid = name in ("COWORKERS.md", SHARED, TASKS_INDEX)
        match = re.fullmatch(r"\.coworkers/tasks/([^/]+)/state\.md", name)
        if match:
            check_task(match[1])
            valid = True
        if not valid:
            raise CoordinationError(
                "target must be COWORKERS.md, .coworkers/shared/README.md, "
                ".coworkers/tasks/README.md, or .coworkers/tasks/<task_id>/state.md"
            )
        return self.safe_path(name)

    def safe_path(self, relative, create_parents=False):
        path = self.root
        parts = Path(relative).parts
        if Path(relative).is_absolute() or any(p in (".", "..") for p in parts):
            raise CoordinationError("unsafe relative path")
        for index, part in enumerate(parts):
            path = path / part
            if path.is_symlink():
                raise CoordinationError("symlink destinations and parents are not supported")
            if not path.exists():
                if create_parents and index < len(parts) - 1:
                    path.mkdir(mode=0o700, exist_ok=True)
                else:
                    continue
            info = path.lstat()
            if info.st_dev != self.device:
                raise CoordinationError("coordination paths cannot cross mounts")
            if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
                raise CoordinationError("non-directory parent")
            if index == len(parts) - 1 and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
                raise CoordinationError("target must be a regular, non-hardlinked file")
        return path

    def read(self, name):
        path = self.target(name)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise CoordinationError("not a regular file")
            content = stream.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise CoordinationError("board exceeds 2 MiB limit")
        content.decode("utf-8")
        return content

    @contextmanager
    def lock(self, name):
        if fcntl is None:
            raise CoordinationError("OS advisory locking requires POSIX; unsupported platform")
        self.target(name)
        key = hashlib.sha256(name.encode()).hexdigest()
        path = self.safe_path(f"{LOCKS_DIR}/{key}.lock", create_parents=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise CoordinationError("unsafe lock file")
            deadline = time.monotonic() + self.timeout
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise CoordinationError("coordination lock busy; retry later", 4)
                    time.sleep(0.01)
            yield
        finally:
            os.close(fd)  # Closing releases flock; never unlink the persistent lock file.

    def replace(self, name, content):
        self.target(name)
        path = self.safe_path(name, create_parents=True)
        if len(content) > MAX_BYTES:
            raise CoordinationError("board exceeds 2 MiB limit")
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
        fd, temporary = tempfile.mkstemp(prefix=".coord-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                os.fchmod(stream.fileno(), mode)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            self.target(name)
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _ensure_tasks_index(self):
        if self.read(TASKS_INDEX) is not None:
            return False
        with self.lock(TASKS_INDEX):
            if self.read(TASKS_INDEX) is not None:
                return False
            self.replace(TASKS_INDEX, _render_tasks_index().encode("utf-8"))
            return True

    def snapshot(self, name):
        content = self.read(name)
        if name == SHARED and content is not None:
            parse_claims(content.decode())
        return {"revision": revision(content), "content": None if content is None else content.decode()}

    def update(self, name, expected, content):
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_BYTES:
            raise CoordinationError("board exceeds 2 MiB limit")
        with self.lock(name):
            previous = self.read(name)
            if revision(previous) != expected:
                raise CoordinationError("stale revision; snapshot again and merge, do not retry unchanged", 3)
            if name == SHARED:
                old_claims = [] if previous is None else parse_claims(previous.decode())
                if parse_claims(content) != old_claims:
                    raise CoordinationError("generic update cannot change claims; use claim, annotate or release")
            if previous != encoded:
                self.replace(name, encoded)
        return {"revision": revision(encoded), "changed": previous != encoded}

    def change_claim(self, action, task, session, resources=(), claim_id=None, job="-", pid=None, ttl=None):
        check_task(task)
        check_session(session)
        formatted_job = _format_job(job, pid=pid, ttl=ttl) if action in ("claim", "annotate") else cell(job)
        items = [resource(item) for item in resources]
        if action == "claim":
            if not items:
                raise CoordinationError("at least one resource is required")
            if self.read(task_board_rel(task)) is None:
                raise CoordinationError("task state board missing; obtain task selection/setup approval first")
        with self.lock(SHARED):
            previous = self.read(SHARED)
            if previous is None:
                raise CoordinationError("shared board missing; request setup, do not infer free resources")
            text = previous.decode()
            claims = parse_claims(text)
            if action == "claim":
                occupied = [item for claim in claims for item in claim["resources"]]
                for item in items:
                    if any(overlaps(item, other) for other in occupied):
                        raise CoordinationError(f"conflicting resource: {item}", 3)
                    occupied.append(item)
                claim_id = uuid.uuid4().hex
                claims.append({"claim": claim_id, "task": task, "session": session,
                               "resources": items, "since": datetime.now().strftime("%Y-%m-%d %H:%M"),
                               "job": formatted_job})
            else:
                found = next((c for c in claims if c["claim"] == claim_id), None)
                if found is None or found["task"] != task or found["session"] != session:
                    raise CoordinationError("claim not found or ownership mismatch", 3)
                if action == "release":
                    claims.remove(found)
                elif action == "annotate":
                    found["job"] = formatted_job
                else:
                    raise CoordinationError("invalid claim operation")
            new_text = render_claims(text, claims)
            parse_claims(new_text)
            self.replace(SHARED, new_text.encode())
        return {"claim": claim_id, "revision": revision(new_text.encode()), "action": action}

    def status(self, include_closed=False):
        """Read-only cross-task and claims summary; reads only tasks/*/state.md and shared/README.md."""
        shared = self.read(SHARED)
        claims = []
        if shared is not None:
            now = datetime.now()
            for item in parse_claims(shared.decode()):
                hints = _claim_stale_hints(item, now=now)
                enriched = dict(item)
                if hints:
                    enriched["stale_hints"] = hints
                claims.append(enriched)
        tasks = []
        closed_tasks = 0
        tasks_dir = self.root / ".coworkers/tasks"
        if tasks_dir.exists() and not tasks_dir.is_symlink() and tasks_dir.is_dir():
            for entry in sorted(tasks_dir.iterdir()):
                if entry.is_symlink() or not entry.is_dir():
                    continue
                if not TASK.fullmatch(entry.name) or len(entry.name) > 64:
                    continue
                rel = task_board_rel(entry.name)
                raw = self.read(rel)
                if raw is None:
                    continue
                fields = _parse_task_fields(raw.decode())
                state_val = fields.get("State", "")
                is_closed = state_val.strip().lower() in ("done", "cancelled")
                if is_closed:
                    closed_tasks += 1
                    if not include_closed:
                        continue
                mode_raw = fields.get("Mode", "cowork").strip("` ").lower()
                tasks.append({
                    "task": entry.name,
                    "mode": mode_raw if mode_raw in MODES else "cowork",
                    "state": state_val,
                    "stage": fields.get("Stage", ""),
                    "next": fields.get("Next", ""),
                    "owner": fields.get("Owner", ""),
                    "planner": fields.get("Planner", ""),
                    "executors": fields.get("Executors", ""),
                    "blocked": fields.get("Blocked by / Unblock", ""),
                })
        return {
            "root": str(self.root),
            "tasks": tasks,
            "closed_tasks": closed_tasks,
            "include_closed": bool(include_closed),
            "claims": claims,
        }

    def _ensure_task_dirs(self, task):
        for sub in ("stages", "runs"):
            rel = f".coworkers/tasks/{task}/{sub}"
            path = self.root
            for part in Path(rel).parts:
                path = path / part
                if path.is_symlink():
                    raise CoordinationError("symlink destinations and parents are not supported")
                if not path.exists():
                    path.mkdir(mode=0o700, exist_ok=True)
                info = path.lstat()
                if info.st_dev != self.device:
                    raise CoordinationError("coordination paths cannot cross mounts")
                if not stat.S_ISDIR(info.st_mode):
                    raise CoordinationError("non-directory parent")

    def init_task(self, task, goal, planner="(unassigned)", workspace="(current workspace)", purpose=None, mode="cowork"):
        """Create task state.md, durable README.md (if absent), stages/, runs/, tasks/README.md, and COWORKERS.md row."""
        check_task(task)
        if mode not in MODES:
            raise CoordinationError(f"mode must be one of: {', '.join(MODES)}")
        cell(goal)
        cell(planner)
        cell(workspace)
        summary = cell(purpose if purpose is not None else goal)
        if self.read("COWORKERS.md") is None:
            raise CoordinationError("COWORKERS.md missing; run approved setup first")
        self._ensure_tasks_index()
        board = task_board_rel(task)
        result = self.update(board, "missing", _render_task_board(task, goal, planner, workspace, mode=mode))
        self._ensure_task_dirs(task)
        record_rel = task_record_rel(task)
        record_path = self.safe_path(record_rel, create_parents=True)
        record_created = False
        if not record_path.exists():
            fd = os.open(record_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
            with os.fdopen(fd, "wb") as stream:
                stream.write(_render_task_record(task, goal).encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            record_created = True
        today = datetime.now().strftime("%Y-%m-%d")
        row = f"| {today} | {task} | {summary} | `{board}` |"
        with self.lock("COWORKERS.md"):
            raw = self.read("COWORKERS.md")
            if raw is None:
                raise CoordinationError("COWORKERS.md missing; run approved setup first")
            text = raw.decode()
            if f"| {task} |" not in text:
                updated = _append_index_row(text, row)
                self.replace("COWORKERS.md", updated.encode("utf-8"))
        return {"task": task, "mode": mode, "board": board, "record": record_rel,
                "record_created": record_created, "revision": result["revision"]}

    def fork_task(self, source, task, goal=None, planner="(unassigned)", workspace=None,
                  purpose=None, context=None, copy_decisions=False, mode=None):
        """Fork reusable baseline context from source into a new task; origin stays untouched."""
        check_task(source)
        check_task(task)
        if source == task:
            raise CoordinationError("fork target task must differ from source task")
        if self.read("COWORKERS.md") is None:
            raise CoordinationError("COWORKERS.md missing; run approved setup first")
        source_raw = self.read(task_board_rel(source))
        if source_raw is None:
            raise CoordinationError(f"source task state board missing: {source}")
        source_text = source_raw.decode()
        fields = _parse_task_fields(source_text)
        source_mode = fields.get("Mode", "cowork").strip("` ").lower()
        resolved_mode = mode if mode is not None else (source_mode if source_mode in MODES else "cowork")
        if resolved_mode not in MODES:
            raise CoordinationError(f"mode must be one of: {', '.join(MODES)}")
        resolved_goal = goal if goal is not None else (fields.get("Goal") or f"Fork of {source}")
        resolved_workspace = workspace if workspace is not None else (fields.get("Workspace") or "(current workspace)")
        cell(resolved_goal)
        cell(planner)
        cell(resolved_workspace)
        summary = cell(purpose if purpose is not None else resolved_goal)
        if context is not None:
            cell(context)
        copied = _extract_section_bullets(source_text, "## Decisions") if copy_decisions else []
        self._ensure_tasks_index()
        board = task_board_rel(task)
        rendered = _render_task_board(
            task, resolved_goal, planner, resolved_workspace, mode=resolved_mode,
            forked_from=source, context=context, copied_decisions=copied,
        )
        result = self.update(board, "missing", rendered)
        self._ensure_task_dirs(task)
        record_rel = task_record_rel(task)
        record_path = self.safe_path(record_rel, create_parents=True)
        record_created = False
        if not record_path.exists():
            fd = os.open(record_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
            with os.fdopen(fd, "wb") as stream:
                stream.write(_render_task_record(task, resolved_goal, forked_from=source, context=context).encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            record_created = True
        today = datetime.now().strftime("%Y-%m-%d")
        row = f"| {today} | {task} | {summary} | `{board}` |"
        with self.lock("COWORKERS.md"):
            raw = self.read("COWORKERS.md")
            if raw is None:
                raise CoordinationError("COWORKERS.md missing; run approved setup first")
            text = raw.decode()
            if f"| {task} |" not in text:
                updated = _append_index_row(text, row)
                self.replace("COWORKERS.md", updated.encode("utf-8"))
        return {"source": source, "task": task, "mode": resolved_mode, "board": board,
                "record": record_rel, "record_created": record_created,
                "decisions_copied": len(copied), "revision": result["revision"]}

    def record_entry(self, task, kind, actor, message, state=None, next_action=None,
                     stage=None, blocker=None, print_prompt=False):
        """Atomically append a timestamped handoff or decision and optionally update state fields."""
        check_task(task)
        cell(actor)
        entry_text(message, label="--msg")
        if kind not in ("handoff", "decision"):
            raise CoordinationError("kind must be handoff or decision")
        if state is not None and state not in STATES:
            raise CoordinationError(f"state must be one of: {', '.join(STATES)}")
        if next_action is not None:
            cell(next_action)
        if stage is not None:
            cell(stage)
        if blocker is not None and blocker != "":
            cell(blocker)
        board = task_board_rel(task)
        heading = "## Handoffs" if kind == "handoff" else "## Decisions"
        entry = f"- {datetime.now().strftime('%Y-%m-%d %H:%M')} {actor} — {message}"
        prev_stage = None
        prev_board_mtime = None
        with self.lock(board):
            previous = self.read(board)
            if previous is None:
                raise CoordinationError("task state board missing; create task first")
            board_path = self.safe_path(board)
            prev_board_mtime = board_path.stat().st_mtime
            text = previous.decode()
            prev_stage = _parse_task_fields(text).get("Stage", "").strip("` ")
            lines = text.splitlines()
            if any(v is not None for v in (state, next_action, stage, blocker)):
                cs_start, cs_end = _section_bounds(lines, "## Current state")
                if state is not None:
                    cs_end = _update_section_field(lines, cs_start, cs_end, "State", state)
                if stage is not None:
                    cs_end = _update_section_field(lines, cs_start, cs_end, "Stage", stage)
                if next_action is not None:
                    cs_end = _update_section_field(lines, cs_start, cs_end, "Next", next_action)
                if blocker is not None:
                    _update_section_field(lines, cs_start, cs_end, "Blocked by / Unblock", blocker)
            _append_section_line(lines, heading, entry)
            new_text = "\n".join(lines) + "\n"
            encoded = new_text.encode("utf-8")
            self.replace(board, encoded)
            fields = _parse_task_fields(new_text)
        out = {"task": task, "kind": kind, "entry": entry, "revision": revision(encoded),
               "state": fields.get("State", ""), "next": fields.get("Next", "")}
        warnings = _board_warnings(
            task, new_text, len(encoded), root=self.root, kind=kind,
            prev_stage=prev_stage, new_stage=stage, prev_board_mtime=prev_board_mtime,
        )
        if warnings:
            out["warnings"] = warnings
        if print_prompt:
            nxt = fields.get("Next", "continue task")
            out["pickup_prompt"] = (
                f"Work on task {task}: read COWORKERS.md and {board}, "
                f"then pick up Next ({nxt})."
            )
        return out

    def compact_task(self, task, keep_handoffs=HANDOFF_WARN_LIMIT):
        """Losslessly archive oldest excess ## Handoffs into .coworkers/tasks/<task>/history.md."""
        check_task(task)
        if not isinstance(keep_handoffs, int) or isinstance(keep_handoffs, bool) or not 1 <= keep_handoffs <= 200:
            raise CoordinationError("--keep-handoffs must be an integer between 1 and 200")
        board = task_board_rel(task)
        history_rel = task_history_rel(task)
        with self.lock(board):
            previous = self.read(board)
            if previous is None:
                raise CoordinationError("task state board missing")
            lines = previous.decode().splitlines()
            start, end = _section_bounds(lines, "## Handoffs")
            bullet_indices = [i for i in range(start + 1, end) if lines[i].startswith("- ")]
            if len(bullet_indices) <= keep_handoffs:
                return {
                    "task": task, "archived": 0, "remaining_handoffs": len(bullet_indices),
                    "history": history_rel, "changed": False, "revision": revision(previous),
                }
            archive_indices = bullet_indices[:-keep_handoffs]
            archived_lines = [lines[i] for i in archive_indices]
            history_path = self.safe_path(history_rel, create_parents=True)
            is_new = (not history_path.exists()) or history_path.stat().st_size == 0
            fd = os.open(history_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644)
            with os.fdopen(fd, "wb") as stream:
                prefix = f"# Task history archive: {task}\n\n" if is_new else "\n"
                chunk = (
                    f"{prefix}## Archived handoffs ({datetime.now().strftime('%Y-%m-%d %H:%M')})\n\n"
                    + "\n".join(archived_lines) + "\n"
                )
                stream.write(chunk.encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            remove_set = set(archive_indices)
            kept_lines = [line for idx, line in enumerate(lines) if idx not in remove_set]
            encoded = ("\n".join(kept_lines) + "\n").encode("utf-8")
            self.replace(board, encoded)
        return {
            "task": task, "archived": len(archived_lines), "remaining_handoffs": keep_handoffs,
            "history": history_rel, "changed": True, "revision": revision(encoded),
        }

    def close_task(self, task, actor, verdict, outcome="done", disposition=None, record=None):
        """Close a task atomically after verifying no active claims and durable README exists."""
        check_task(task)
        cell(actor)
        cell(verdict)
        if outcome not in ("done", "cancelled"):
            raise CoordinationError("outcome must be done or cancelled")
        if disposition is not None:
            cell(disposition)
        record_rel = task_record_rel(task)
        if record is None:
            record_path = self.safe_path(record_rel)
            if not record_path.is_file():
                raise CoordinationError(
                    f"durable task record {record_rel} missing; pass --record <worktree-path> or record outcome first"
                )
        else:
            record_path = Path(record).expanduser().absolute()
            if record_path.is_symlink() or not record_path.is_file() or not record_path.as_posix().endswith(f"/{record_rel}"):
                raise CoordinationError(f"--record must point to an existing regular {record_rel} file")
        with self.lock(SHARED):
            shared = self.read(SHARED)
            if shared is not None:
                active = [c for c in parse_claims(shared.decode()) if c["task"] == task]
                if active:
                    raise CoordinationError(
                        f"task {task} still holds {len(active)} active claim(s); stop jobs and release first", 3
                    )
        board = task_board_rel(task)
        entry = f"- {datetime.now().strftime('%Y-%m-%d %H:%M')} {actor} — closed ({outcome}): {verdict}"
        lineage = "-"
        with self.lock(board):
            previous = self.read(board)
            if previous is None:
                raise CoordinationError("task state board missing")
            fields_before = _parse_task_fields(previous.decode())
            if fields_before.get("Forked from"):
                lineage = cell(f"fork of {fields_before['Forked from']}")
            lines = previous.decode().splitlines()
            cs_start, cs_end = _section_bounds(lines, "## Current state")
            cs_end = _update_section_field(lines, cs_start, cs_end, "State", outcome)
            cs_end = _update_section_field(lines, cs_start, cs_end, "Next", f"closed ({outcome})")
            _update_section_field(lines, cs_start, cs_end, "Blocked by / Unblock", "")
            if any(line.strip() == "## Closure" for line in lines):
                cl_start, cl_end = _section_bounds(lines, "## Closure")
                cl_end = _update_section_field(lines, cl_start, cl_end, "Acceptance / exceptions", verdict)
                if disposition is not None:
                    cl_end = _update_section_field(
                        lines, cl_start, cl_end, "Task README & cleanup disposition", disposition
                    )
                _update_section_field(
                    lines, cl_start, cl_end, "Owned jobs stopped & claims released", "verified none active"
                )
            _append_section_line(lines, "## Handoffs", entry)
            encoded = ("\n".join(lines) + "\n").encode("utf-8")
            self.replace(board, encoded)
        index_removed = False
        with self.lock("COWORKERS.md"):
            raw = self.read("COWORKERS.md")
            if raw is not None:
                updated, index_removed = _remove_index_row(raw.decode(), task)
                if index_removed:
                    self.replace("COWORKERS.md", updated.encode("utf-8"))
        archived = False
        today = datetime.now().strftime("%Y-%m-%d")
        archive_row = f"| {today} | {task} | {outcome} | {lineage} | {verdict} | `{record_rel}` |"
        with self.lock(TASKS_INDEX):
            idx_raw = self.read(TASKS_INDEX)
            idx_text = _render_tasks_index() if idx_raw is None else idx_raw.decode()
            if f"| {task} |" not in idx_text and "## Closed task archive" in idx_text:
                self.replace(TASKS_INDEX, _append_archive_row(idx_text, archive_row).encode("utf-8"))
                archived = True
            elif idx_raw is None:
                self.replace(TASKS_INDEX, idx_text.encode("utf-8"))
        return {"task": task, "outcome": outcome, "revision": revision(encoded),
                "index_removed": index_removed, "archived": archived, "entry": entry}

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


def format_status_text(data):
    lines = [f"Root: {data['root']}", "Tasks:"]
    if not data["tasks"]:
        lines.append("  (none)")
    for t in data["tasks"]:
        mode_tag = " (solo)" if t.get("mode") == "solo" else ""
        extra = f" | blocked: {t['blocked']}" if t["blocked"] else ""
        lines.append(f"  - {t['task']} [{t['state'] or '?'}]{mode_tag} stage={t['stage'] or '?'} | next: {t['next'] or '?'}{extra}")
    if data.get("closed_tasks", 0) and not data.get("include_closed"):
        lines.append(f"Closed tasks: {data['closed_tasks']} (pass --all or see {TASKS_INDEX})")
    lines.append("Claims:")
    if not data["claims"]:
        lines.append("  (none)")
    for c in data["claims"]:
        stale = f" [STALE? {'; '.join(c['stale_hints'])}]" if c.get("stale_hints") else ""
        lines.append(f"  - {c['claim'][:8]} {c['task']} ({c['session']}): {', '.join(c['resources'])} [{c['job']}]{stale}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="canonical coordination root (defaults to Git common repo root)")
    parser.add_argument("--timeout", type=float, default=2, help="lock timeout in seconds (0..30)")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("snapshot", "update"):
        p = commands.add_parser(command)
        p.add_argument("target")
        if command == "update":
            p.add_argument("--expected", required=True, help="snapshot revision, or 'missing' for approved creation")
    for command in ("claim", "annotate", "release"):
        p = commands.add_parser(command)
        p.add_argument("--task", required=True)
        p.add_argument("--session", required=True)
        if command == "claim":
            p.add_argument("--resource", action="append", required=True)
            p.add_argument("--job", default="-")
            p.add_argument("--pid", type=int, default=None, help="optional local PID for advisory stale-claim checks")
            p.add_argument("--ttl", type=int, default=None, help="optional advisory TTL in minutes (1..43200)")
        else:
            p.add_argument("--claim", required=True)
            if command == "annotate":
                p.add_argument("--job", default=None)
                p.add_argument("--pid", type=int, default=None, help="optional local PID for advisory stale-claim checks")
                p.add_argument("--ttl", type=int, default=None, help="optional advisory TTL in minutes (1..43200)")
    p_status = commands.add_parser("status")
    p_status.add_argument("--format", choices=("json", "text"), default="json")
    p_status.add_argument("--all", dest="include_closed", action="store_true",
                          help="include closed (done/cancelled) tasks in output")
    p_init = commands.add_parser("init-task")
    p_init.add_argument("--task", required=True)
    p_init.add_argument("--goal", required=True)
    p_init.add_argument("--mode", choices=MODES, default="cowork", help="cowork (default) or solo")
    p_init.add_argument("--planner", "--owner", dest="planner", default="(unassigned)", help="planner or solo owner label")
    p_init.add_argument("--workspace", default="(current workspace)")
    p_init.add_argument("--purpose", default=None)
    p_fork = commands.add_parser("fork-task")
    p_fork.add_argument("--from", dest="source", required=True, help="existing source task ID (read-only)")
    p_fork.add_argument("--task", required=True, help="new snake_case task ID")
    p_fork.add_argument("--goal", default=None, help="new goal (defaults to source goal)")
    p_fork.add_argument("--mode", choices=MODES, default=None, help="cowork or solo (defaults to source mode)")
    p_fork.add_argument("--planner", "--owner", dest="planner", default="(unassigned)", help="planner or solo owner label")
    p_fork.add_argument("--workspace", default=None, help="workspace override (defaults to source workspace)")
    p_fork.add_argument("--purpose", default=None)
    p_fork.add_argument("--context", default=None, help="distilled context brief carried from source task")
    p_fork.add_argument("--copy-decisions", action="store_true", help="copy source ## Decisions bullets")
    for command in ("handoff", "decide"):
        p = commands.add_parser(command)
        p.add_argument("--task", required=True)
        p.add_argument("--by", required=True, help="role/session label, e.g. planner/claude-1")
        p.add_argument("--msg", required=True, help="single-line entry summary")
        p.add_argument("--state", choices=STATES, default=None)
        p.add_argument("--stage", default=None)
        p.add_argument("--next", dest="next_action", default=None)
        p.add_argument("--blocker", default=None, help="set blocker text, or '' to clear")
        if command == "handoff":
            p.add_argument("--print-prompt", action="store_true", help="include 1-line pickup prompt")
    p_compact = commands.add_parser("compact-task")
    p_compact.add_argument("--task", required=True)
    p_compact.add_argument("--keep-handoffs", type=int, default=HANDOFF_WARN_LIMIT,
                           help=f"newest handoffs to retain on board (default {HANDOFF_WARN_LIMIT})")
    p_close = commands.add_parser("close-task")
    p_close.add_argument("--task", required=True)
    p_close.add_argument("--by", required=True, help="role/session label recording closure")
    p_close.add_argument("--verdict", required=True, help="acceptance verdict or cancellation summary")
    p_close.add_argument("--outcome", choices=("done", "cancelled"), default="done")
    p_close.add_argument("--disposition", default=None, help="keep/promote/delete/defer summary")
    p_close.add_argument("--record", default=None, help="durable README path when living in a linked worktree")
    p_migrate = commands.add_parser("migrate-layout")
    mode_grp = p_migrate.add_mutually_exclusive_group()
    mode_grp.add_argument("--dry-run", action="store_true", help="inspect migration actions without writing (default)")
    mode_grp.add_argument("--apply", action="store_true", help="apply paused-writer v2 -> v3 layout migration")
    p_migrate.add_argument("--move-local-tests", action="store_true",
                           help="also move local_tests/<task>/<run> into .coworkers/tasks/<task>/runs/<run>")
    args = parser.parse_args(argv)
    try:
        store = Store(resolve_root(args.root), args.timeout)
        if args.command == "snapshot":
            result = store.snapshot(args.target)
        elif args.command == "update":
            content = sys.stdin.buffer.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                raise CoordinationError("board exceeds 2 MiB limit")
            result = store.update(args.target, args.expected, content.decode("utf-8"))
        elif args.command == "status":
            result = store.status(include_closed=args.include_closed)
            if args.format == "text":
                print(format_status_text(result))
                return 0
        elif args.command == "init-task":
            result = store.init_task(args.task, args.goal, args.planner, args.workspace, args.purpose, mode=args.mode)
        elif args.command == "fork-task":
            result = store.fork_task(
                args.source, args.task, goal=args.goal, planner=args.planner,
                workspace=args.workspace, purpose=args.purpose,
                context=args.context, copy_decisions=args.copy_decisions, mode=args.mode,
            )
        elif args.command == "compact-task":
            result = store.compact_task(args.task, keep_handoffs=args.keep_handoffs)
        elif args.command == "close-task":
            result = store.close_task(args.task, args.by, args.verdict, args.outcome, args.disposition, args.record)
        elif args.command == "migrate-layout":
            result = store.migrate_layout(apply=args.apply, move_local_tests=args.move_local_tests)
        elif args.command in ("handoff", "decide"):
            result = store.record_entry(
                args.task, "handoff" if args.command == "handoff" else "decision",
                args.by, args.msg, state=args.state, next_action=args.next_action,
                stage=args.stage, blocker=args.blocker,
                print_prompt=getattr(args, "print_prompt", False),
            )
        else:
            if args.command == "annotate" and args.job is None and args.pid is None and args.ttl is None:
                raise CoordinationError("annotate requires at least one of --job, --pid, or --ttl")
            result = store.change_claim(args.command, args.task, args.session,
                                        getattr(args, "resource", ()), getattr(args, "claim", None),
                                        getattr(args, "job", None) or "-",
                                        pid=getattr(args, "pid", None), ttl=getattr(args, "ttl", None))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (CoordinationError, OSError, ValueError, RuntimeError) as exc:
        code = exc.code if isinstance(exc, CoordinationError) else 2
        print(json.dumps({"error": str(exc), "exit_code": code}), file=sys.stderr)
        return code


if __name__ == "__main__":
    sys.exit(main())
