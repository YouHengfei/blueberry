"""Shared constants, regexes, and error types for coord_lib."""

import re

CLI_DESCRIPTION = "Cooperative Markdown coordination on local POSIX filesystems; stdlib only."
STATUS_SCHEMA_VERSION = 1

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
SESSION = re.compile(r"(?:(?:planner|executor|reviewer|solo)/)?[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
COMPONENT = re.compile(r"[A-Za-z0-9_.:-]+\Z")
OP_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}\Z")
NUMBERED_STAGE = re.compile(r"\d{2}_[a-z0-9][a-z0-9_-]*\Z")
ACTIVE_STATES = ("ready", "running", "blocked", "review")
TERMINAL_STATES = ("done", "cancelled")
STATES = ACTIVE_STATES + TERMINAL_STATES
MODES = ("cowork", "solo")
ROLES = ("planner", "executor", "reviewer", "solo")
DECISION_KINDS = ("decision", "correction")
ROUTER_START = "<!-- blueberry:router:start -->"
ROUTER_END = "<!-- blueberry:router:end -->"
LEARNED_START = "<!-- blueberry:learned:start -->"
LEARNED_END = "<!-- blueberry:learned:end -->"
HANDOFF_WARN_LIMIT = 15
DECISION_WARN_LIMIT = 20
BOARD_WARN_BYTES = 16 * 1024
PID_PATTERN = re.compile(r"\bpid\s*[=:\s]\s*(\d+)\b", re.IGNORECASE)
TTL_PATTERN = re.compile(r"\bttl\s*[=:\s]\s*(\d+)\s*m\b", re.IGNORECASE)
ENTRY_PREFIX_RE = re.compile(r"^- \d{4}-\d{2}-\d{2} \d{2}:\d{2} ([^—]+?) — (.*)$")


class CoordinationError(Exception):
    def __init__(self, message, code=2, details=None):
        super().__init__(message)
        self.code = code
        self.details = details or {}
