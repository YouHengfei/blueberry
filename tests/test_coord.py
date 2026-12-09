"""Isolated, CPU-only tests. All writes are under TemporaryDirectory."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "toolkit/general/tools/coord.py"
SHARED_TEMPLATE = ROOT / "toolkit/general/templates/SHARED.template.md"
spec = importlib.util.spec_from_file_location("coord", HELPER)
coord = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coord)


@unittest.skipUnless(os.name == "posix", "local POSIX locking implementation")
class CoordinationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="blueberry-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.store = coord.Store(self.root)
        self.shared = SHARED_TEMPLATE.read_text()
        self.store.update(coord.SHARED, "missing", self.shared)
        self.board = ".coworkers/tasks/task_a/state.md"
        self.store.update(self.board, "missing", "# Task A\n")
        self.store.update(".coworkers/tasks/task_b/state.md", "missing", "# Task B\n")

    def cli(self, *args, content=None):
        return subprocess.run([sys.executable, str(HELPER), "--root", str(self.root), *args],
                              input=content, text=True, capture_output=True, timeout=10)

    def claim(self, resources=("host/worker_a/device/0",), task="task_a", session="session-a"):
        return self.store.change_claim("claim", task, session, resources, job="test job")

    def claims(self):
        return coord.parse_claims(self.store.snapshot(coord.SHARED)["content"])

    def test_snapshot_missing_is_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            result = coord.Store(root).snapshot("COWORKERS.md")
            self.assertEqual(result, {"revision": "missing", "content": None})
            self.assertEqual(list(root.iterdir()), [])

    def test_create_update_noop_and_preserved_mode(self):
        snap = self.store.snapshot(self.board)
        result = self.store.update(self.board, snap["revision"], "# Updated\n")
        self.assertTrue(result["changed"])
        self.assertEqual(self.store.snapshot(self.board)["content"], "# Updated\n")
        path = self.root / self.board
        path.chmod(0o640)
        before = path.stat().st_ino
        self.assertFalse(self.store.update(self.board, result["revision"], "# Updated\n")["changed"])
        self.assertEqual(path.stat().st_ino, before)
        self.store.update(self.board, result["revision"], "# Second\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o640)

    def test_stale_update_cannot_overwrite(self):
        snap = self.store.snapshot(self.board)
        self.store.update(self.board, snap["revision"], "# Writer one\n")
        with self.assertRaises(coord.CoordinationError) as ctx:
            self.store.update(self.board, snap["revision"], "# Stale writer\n")
        self.assertEqual(ctx.exception.code, 3)
        self.assertEqual(self.store.snapshot(self.board)["content"], "# Writer one\n")
        with self.assertRaises(coord.CoordinationError):
            self.store.update(self.board, "missing", "# Accidental reset\n")

    def test_partial_resource_set_is_not_claimed(self):
        self.claim()
        before = self.store.read(coord.SHARED)
        with self.assertRaises(coord.CoordinationError):
            self.claim(("host/worker_a/port/tcp/8000", "host/worker_a/device/0/core/1"), "task_b", "session-b")
        self.assertEqual(self.store.read(coord.SHARED), before)
        self.assertEqual(len(self.claims()), 1)

    def test_resource_prefix_boundaries_and_workspace_scopes(self):
        self.claim(("host/worker_a/device/1", "workspace/main/files/src"))
        self.claim(("host/worker_a/device/10", "workspace/other/files/src"), "task_b", "session-b")
        with self.assertRaises(coord.CoordinationError):
            self.claim(("host/worker_a",))
        with self.assertRaises(coord.CoordinationError):
            self.claim(("workspace/main/files/src/module.py",))
        self.assertEqual(len(self.claims()), 2)

    def test_redundant_resources_rejected_atomically(self):
        for resources in (("host/a", "host/a"), ("host/a", "host/a/device/0")):
            with self.subTest(resources=resources), self.assertRaises(coord.CoordinationError):
                self.claim(resources)
        self.assertEqual(self.claims(), [])

    def test_namespace_validation(self):
        for value in ("/host/a", "host//a", "host/a/", "host/../a", "host/./a",
                      "host/a,b", "host/a|b", "host/a\nb", "host/a b", "single"):
            with self.subTest(value=value), self.assertRaises(coord.CoordinationError):
                self.claim((value,))
        self.assertEqual(self.claims(), [])

    def test_claim_needs_approved_task_and_shared_board(self):
        with self.assertRaises(coord.CoordinationError):
            self.claim(task="missing_task")
        (self.root / coord.SHARED).unlink()
        with self.assertRaises(coord.CoordinationError):
            self.claim()
        self.assertFalse((self.root / coord.SHARED).exists())

    def test_owner_checked_annotate_release_and_persistent_lock(self):
        result = self.claim()
        claim_id = result["claim"]
        for task, session in (("task_b", "session-a"), ("task_a", "session-b")):
            for action in ("release", "annotate"):
                with self.subTest(action=action), self.assertRaises(coord.CoordinationError):
                    self.store.change_claim(action, task, session, claim_id=claim_id, job="PID 1")
        self.store.change_claim("annotate", "task_a", "session-a", claim_id=claim_id, job="PID 123; log path")
        self.assertEqual(self.claims()[0]["job"], "PID 123; log path")
        self.store.change_claim("release", "task_a", "session-a", claim_id=claim_id)
        self.assertEqual(self.claims(), [])
        self.assertTrue(list((self.root / ".coworkers/.locks").glob("*.lock")))
        with self.assertRaises(coord.CoordinationError):
            self.store.change_claim("release", "task_a", "session-a", claim_id=claim_id)

    def test_claim_preserves_surrounding_text_and_order(self):
        snap = self.store.snapshot(coord.SHARED)
        self.store.update(coord.SHARED, snap["revision"], snap["content"] + "\nProtected external evidence.\n")
        first = self.claim(("host/a",))["claim"]
        second = self.claim(("host/b",), "task_b", "session-b")["claim"]
        self.assertEqual([c["claim"] for c in self.claims()], [first, second])
        self.assertTrue(self.store.snapshot(coord.SHARED)["content"].endswith("Protected external evidence.\n"))

    def test_generic_update_cannot_edit_claims(self):
        self.claim()
        snap = self.store.snapshot(coord.SHARED)
        with self.assertRaises(coord.CoordinationError):
            self.store.update(coord.SHARED, snap["revision"], self.shared)
        self.assertEqual(self.store.snapshot(coord.SHARED), snap)
        # Protection notes may change without losing/reordering claim data.
        self.store.update(coord.SHARED, snap["revision"], snap["content"] + "\nNew protection.\n")
        self.assertEqual(len(self.claims()), 1)

    def test_new_claim_invalidates_stale_protection_update(self):
        snap = self.store.snapshot(coord.SHARED)
        self.claim()
        with self.assertRaises(coord.CoordinationError) as ctx:
            self.store.update(coord.SHARED, snap["revision"], snap["content"] + "\nProtection update\n")
        self.assertEqual(ctx.exception.code, 3)
        fresh = self.store.snapshot(coord.SHARED)
        self.store.update(coord.SHARED, fresh["revision"], fresh["content"] + "\nProtection update\n")
        self.assertEqual(len(self.claims()), 1)

    def test_invalid_shared_state_fails_closed(self):
        for content in ("legacy board", self.shared + coord.START,
                        self.shared.replace(coord.SEPARATOR, "| malformed |")):
            with self.subTest(content=content[:20]):
                # Simulates an uncooperative editor; the helper must not reset it.
                (self.root / coord.SHARED).write_text(content)
                with self.assertRaises(coord.CoordinationError):
                    self.claim()
                with self.assertRaises(coord.CoordinationError):
                    self.store.snapshot(coord.SHARED)
                self.assertEqual((self.root / coord.SHARED).read_text(), content)

    def test_duplicate_claims_invalid_timestamps_and_overlap_fail_closed(self):
        self.claim()
        text = self.store.snapshot(coord.SHARED)["content"]
        rows = coord.parse_claims(text)
        cases = []
        cases.append(coord.render_claims(text, rows + rows))
        bad = dict(rows[0], since="yesterday")
        cases.append(coord.render_claims(text, [bad]))
        bad = dict(rows[0], claim="1" * 32, resources=["host/worker_a/device/0/core/1"])
        cases.append(coord.render_claims(text, rows + [bad]))
        for content in cases:
            with self.subTest(content=content[-40:]), self.assertRaises(coord.CoordinationError):
                coord.parse_claims(content)

    def test_disallowed_targets_and_task_ids(self):
        for target in ("README.md", "../outside.md", "/tmp/outside.md", ".coworkers/shared/../x.md",
                       ".coworkers/tasks/task_a/README.md", ".coworkers/state/tasks/task_a.md",
                       ".coworkers/tasks/bad-task/state.md"):
            with self.subTest(target=target), self.assertRaises(coord.CoordinationError):
                self.store.update(target, "missing", "must not write")
        for task in ("Task", "a__b", "../x", "x" * 65):
            with self.subTest(task=task), self.assertRaises(coord.CoordinationError):
                self.claim(task=task)

    def test_symlink_target_and_parent_are_rejected(self):
        outside = self.root / "outside.md"
        outside.write_text("protected")
        board = self.root / self.board
        board.unlink()
        board.symlink_to(outside)
        with self.assertRaises(coord.CoordinationError):
            self.store.snapshot(self.board)
        self.assertEqual(outside.read_text(), "protected")
        board.unlink()
        task_dir = board.parent
        task_dir.rmdir()
        task_dir.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(coord.CoordinationError):
            self.store.update(self.board, "missing", "no")
        self.assertFalse((self.root / "state.md").exists())

    def test_noncanonical_root_and_cross_device_guard(self):
        with self.assertRaises(coord.CoordinationError):
            coord.Store(str(self.root / ".coworkers" / ".."))
        # Exercise the guard without creating a mount or touching host resources.
        self.store.device += 1
        with self.assertRaises(coord.CoordinationError):
            self.store.snapshot(self.board)

    def test_symlink_root_and_hardlinked_target_are_rejected(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(coord.CoordinationError):
            coord.Store(alias)
        os.link(self.root / self.board, self.root / "hardlink")
        with self.assertRaises(coord.CoordinationError):
            self.store.snapshot(self.board)

    def test_symlink_lock_is_rejected(self):
        name = ".coworkers/tasks/task_c/state.md"
        key = hashlib.sha256(name.encode()).hexdigest()
        lock = self.root / f".coworkers/.locks/{key}.lock"
        lock.symlink_to(self.root / self.board)
        with self.assertRaises(coord.CoordinationError):
            self.store.update(name, "missing", "# C\n")
        self.assertEqual(self.store.snapshot(self.board)["content"], "# Task A\n")

    def test_write_failure_preserves_old_file_and_cleans_temporary(self):
        snapshot = self.store.snapshot(self.board)
        with patch.object(coord.os, "replace", side_effect=OSError("simulated failure")):
            with self.assertRaises(OSError):
                self.store.update(self.board, snapshot["revision"], "new")
        self.assertEqual(self.store.snapshot(self.board), snapshot)
        self.assertEqual(list((self.root / self.board).parent.glob(".coord-*")), [])

    def test_size_bound_and_utf8_errors(self):
        snap = self.store.snapshot(self.board)
        with self.assertRaises(coord.CoordinationError):
            self.store.update(self.board, snap["revision"], "x" * (coord.MAX_BYTES + 1))
        (self.root / self.board).write_bytes(b"\xff")
        result = self.cli("snapshot", self.board)
        self.assertEqual(result.returncode, 2)
        self.assertIn("error", json.loads(result.stderr))
        self.assertNotIn("Traceback", result.stderr)

    def test_busy_lock_is_bounded_and_other_board_can_progress(self):
        with self.store.lock(self.board):
            start = time.monotonic()
            result = self.cli("--timeout", "0.05", "update", self.board,
                              "--expected", self.store.snapshot(self.board)["revision"], content="new")
            self.assertEqual(result.returncode, 4, result.stderr)
            self.assertLess(time.monotonic() - start, 3)
            other = self.cli("update", ".coworkers/tasks/task_c/state.md", "--expected", "missing", content="# C\n")
            self.assertEqual(other.returncode, 0, other.stderr)

    def test_unsupported_platform_fails_explicitly(self):
        with patch.object(coord, "fcntl", None):
            with self.assertRaisesRegex(coord.CoordinationError, "unsupported platform"):
                coord.Store(self.root)

    def test_post_replace_io_error_requires_snapshot_not_blind_retry(self):
        snap = self.store.snapshot(self.board)
        original_fsync = coord.os.fsync
        calls = 0

        def fail_directory_sync(fd):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated directory sync failure after replace")
            return original_fsync(fd)

        with patch.object(coord.os, "fsync", side_effect=fail_directory_sync):
            with self.assertRaises(OSError):
                self.store.update(self.board, snap["revision"], "# Already replaced\n")
        self.assertEqual(self.store.snapshot(self.board)["content"], "# Already replaced\n")
        with self.assertRaises(coord.CoordinationError):
            self.store.update(self.board, snap["revision"], "# Blind retry\n")

    def test_timeout_validation(self):
        for value in (-1, 31, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(coord.CoordinationError):
                coord.Store(self.root, value)

    def test_simultaneous_cas_writers_one_wins(self):
        expected = self.store.snapshot(self.board)["revision"]
        processes = []
        with self.store.lock(self.board):
            for text in ("# One\n", "# Two\n"):
                process = subprocess.Popen([sys.executable, str(HELPER), "--root", str(self.root),
                                            "update", self.board, "--expected", expected],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, text=True)
                process.stdin.write(text)
                process.stdin.close()
                process.stdin = None
                processes.append(process)
            time.sleep(0.1)
        for process in processes:
            process.communicate(timeout=10)
        self.assertEqual(sorted(p.returncode for p in processes), [0, 3])
        self.assertIn(self.store.snapshot(self.board)["content"], ("# One\n", "# Two\n"))

    def test_parallel_first_time_task_creation(self):
        fresh = self.root / "fresh"
        fresh.mkdir()
        processes = []
        for task in ("task_a", "task_b"):
            process = subprocess.Popen([sys.executable, str(HELPER), "--root", str(fresh), "update",
                                        f".coworkers/tasks/{task}/state.md", "--expected", "missing"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True)
            process.stdin.write(f"# {task}\n")
            process.stdin.close()
            process.stdin = None
            processes.append(process)
        for process in processes:
            _, error = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, error)
        self.assertEqual(len(list((fresh / ".coworkers/tasks").glob("*/state.md"))), 2)

    def test_simultaneous_claims_one_wins(self):
        processes = []
        with self.store.lock(coord.SHARED):
            for task in ("task_a", "task_b"):
                processes.append(subprocess.Popen([sys.executable, str(HELPER), "--root", str(self.root),
                                                    "claim", "--task", task, "--session", task,
                                                    "--resource", "host/shared/device/0"],
                                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
            time.sleep(0.1)
        for process in processes:
            process.communicate(timeout=10)
        self.assertEqual(sorted(p.returncode for p in processes), [0, 3])
        self.assertEqual(len(self.claims()), 1)

    def test_crashed_lock_holder_does_not_erase_reservation(self):
        self.claim()
        code = (f"import sys,time; sys.path.insert(0, {str(HELPER.parent)!r}); import coord; "
                f"store=coord.Store({str(self.root)!r}); "
                "\nwith store.lock(coord.SHARED):\n print('ready', flush=True)\n time.sleep(30)\n")
        process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        try:
            ready, _, _ = select.select([process.stdout], [], [], 5)
            self.assertTrue(ready, "child failed to acquire lock in time")
            self.assertEqual(process.stdout.readline().strip(), "ready")
            blocked = self.cli("--timeout", "0", "claim", "--task", "task_b", "--session", "b",
                               "--resource", "host/free/device/0")
            self.assertEqual(blocked.returncode, 4, blocked.stderr)
        finally:
            process.kill()  # Only this test's child, never a project/device process.
            process.communicate(timeout=5)
        with self.store.lock(coord.SHARED):
            self.assertEqual(len(self.claims()), 1)
        with self.assertRaises(coord.CoordinationError):
            self.claim(task="task_b", session="b")

    def test_cli_round_trip(self):
        snap = self.cli("snapshot", self.board)
        self.assertEqual(snap.returncode, 0)
        expected = json.loads(snap.stdout)["revision"]
        result = self.cli("update", self.board, "--expected", expected, content="# CLI\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        claim = self.cli("claim", "--task", "task_a", "--session", "cli",
                         "--resource", "host/cli/port/tcp/8000")
        self.assertEqual(claim.returncode, 0, claim.stderr)
        claim_id = json.loads(claim.stdout)["claim"]
        note = self.cli("annotate", "--task", "task_a", "--session", "cli", "--claim", claim_id, "--job", "PID 99")
        self.assertEqual(note.returncode, 0, note.stderr)
        release = self.cli("release", "--task", "task_a", "--session", "cli", "--claim", claim_id)
        self.assertEqual(release.returncode, 0, release.stderr)

    def test_init_task_status_handoff_and_decide_round_trip(self):
        coworkers = (ROOT / "toolkit/general/templates/COWORKERS.template.md").read_text()
        self.store.update("COWORKERS.md", "missing", coworkers)
        init = self.cli("init-task", "--task", "multi_agent_bus",
                        "--goal", "Verify ergonomic commands", "--planner", "planner/claude-1")
        self.assertEqual(init.returncode, 0, init.stderr)
        payload = json.loads(init.stdout)
        self.assertTrue(payload["record_created"])
        self.assertTrue((self.root / ".coworkers/tasks/multi_agent_bus/README.md").is_file())
        self.assertTrue((self.root / ".coworkers/tasks/README.md").is_file())
        self.assertIn("| multi_agent_bus |", self.store.snapshot("COWORKERS.md")["content"])
        # Duplicate init-task fails closed with stale/conflict exit 3.
        dup = self.cli("init-task", "--task", "multi_agent_bus", "--goal", "Duplicate")
        self.assertEqual(dup.returncode, 3)

        ho = self.cli("handoff", "--task", "multi_agent_bus", "--by", "planner/claude-1",
                      "--state", "running", "--stage", "01_core",
                      "--next", "executor/codex-1 — run regression suite",
                      "--blocker", "waiting on GPU 0", "--msg", "core code ready", "--print-prompt")
        self.assertEqual(ho.returncode, 0, ho.stderr)
        ho_data = json.loads(ho.stdout)
        self.assertEqual(ho_data["state"], "running")
        self.assertIn("multi_agent_bus", ho_data["pickup_prompt"])

        dec = self.cli("decide", "--task", "multi_agent_bus", "--by", "executor/codex-1",
                       "--blocker", "", "--msg", "keep stdlib only; no deps; tests pass")
        self.assertEqual(dec.returncode, 0, dec.stderr)

        st_json = self.cli("status")
        self.assertEqual(st_json.returncode, 0, st_json.stderr)
        status = json.loads(st_json.stdout)
        row = next(t for t in status["tasks"] if t["task"] == "multi_agent_bus")
        self.assertEqual(row["state"], "running")
        self.assertEqual(row["stage"], "01_core")
        self.assertEqual(row["blocked"], "")
        st_text = self.cli("status", "--format", "text")
        self.assertEqual(st_text.returncode, 0, st_text.stderr)
        self.assertIn("multi_agent_bus [running]", st_text.stdout)

    def test_concurrent_handoffs_and_decisions_both_preserved(self):
        coworkers = (ROOT / "toolkit/general/templates/COWORKERS.template.md").read_text()
        self.store.update("COWORKERS.md", "missing", coworkers)
        self.store.init_task("parallel_ho", "Concurrent append check", "planner/agy-1")
        board = ".coworkers/tasks/parallel_ho/state.md"
        procs = []
        with self.store.lock(board):
            procs.append(subprocess.Popen(
                [sys.executable, str(HELPER), "--root", str(self.root), "handoff",
                 "--task", "parallel_ho", "--by", "executor/codex-1", "--msg", "worker one finished"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
            procs.append(subprocess.Popen(
                [sys.executable, str(HELPER), "--root", str(self.root), "decide",
                 "--task", "parallel_ho", "--by", "reviewer/pi-1", "--msg", "approved diff"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
            time.sleep(0.1)
        for p in procs:
            _, err = p.communicate(timeout=10)
            self.assertEqual(p.returncode, 0, err)
        content = self.store.snapshot(board)["content"]
        self.assertIn("executor/codex-1 — worker one finished", content)
        self.assertIn("reviewer/pi-1 — approved diff", content)

    def test_auto_root_resolves_from_regular_and_linked_git_worktrees(self):
        import shutil
        if not shutil.which("git"):
            self.skipTest("git not available")
        repo = self.root / "gitrepo"
        wt = self.root / "gitwt"
        repo.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        git = lambda cwd, *a: subprocess.run(
            ["git", "-c", "user.name=T", "-c", "user.email=t@invalid",
             "-c", "commit.gpgSign=false", *a],
            cwd=cwd, env=env, text=True, capture_output=True, check=True, timeout=15)
        git(repo, "init", "-q", "--template=")
        (repo / "f.txt").write_text("x\n")
        git(repo, "add", "f.txt")
        git(repo, "commit", "-qm", "init")
        git(repo, "worktree", "add", "-qb", "task/auto", str(wt))
        coord.Store(repo).update(coord.SHARED, "missing", self.shared)
        for cwd in (repo, wt):
            proc = subprocess.run([sys.executable, str(HELPER), "status"],
                                  cwd=cwd, env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["root"], str(repo.resolve()))

    def test_close_task_guards_claims_and_record_then_closes_cleanly(self):
        coworkers = (ROOT / "toolkit/general/templates/COWORKERS.template.md").read_text()
        self.store.update("COWORKERS.md", "missing", coworkers)
        self.store.init_task("close_me", "End-to-end closure test", "planner/agy-1")
        self.store.init_task("keep_me", "Sibling task stays indexed", "planner/agy-1")
        claim_id = self.claim(("host/node0/device/0",), task="close_me", session="exec-1")["claim"]

        # Refuses to close while active claims remain (exit 3), preserving board & index.
        blocked = self.cli("close-task", "--task", "close_me", "--by", "planner/agy-1",
                           "--verdict", "tests green")
        self.assertEqual(blocked.returncode, 3, blocked.stderr)
        self.assertIn("| close_me |", self.store.snapshot("COWORKERS.md")["content"])

        # Release claim, remove durable record -> fails closed (exit 2).
        self.store.change_claim("release", "close_me", "exec-1", claim_id=claim_id)
        rec = self.root / ".coworkers/tasks/close_me/README.md"
        rec_text = rec.read_text()
        rec.unlink()
        missing_rec = self.cli("close-task", "--task", "close_me", "--by", "planner/agy-1",
                               "--verdict", "tests green")
        self.assertEqual(missing_rec.returncode, 2, missing_rec.stderr)

        # Support linked-worktree --record path.
        wt_rec = self.root / "wt/.coworkers/tasks/close_me/README.md"
        wt_rec.parent.mkdir(parents=True)
        wt_rec.write_text(rec_text)
        closed = self.cli("close-task", "--task", "close_me", "--by", "planner/agy-1",
                          "--verdict", "52/52 tests pass", "--disposition", "scratch deleted",
                          "--record", str(wt_rec))
        self.assertEqual(closed.returncode, 0, closed.stderr)
        data = json.loads(closed.stdout)
        self.assertEqual(data["outcome"], "done")
        self.assertTrue(data["index_removed"])
        self.assertTrue(data["archived"])
        board_text = self.store.snapshot(".coworkers/tasks/close_me/state.md")["content"]
        self.assertIn("- State: done", board_text)
        self.assertIn("closed (done): 52/52 tests pass", board_text)
        self.assertIn("scratch deleted", board_text)
        index_text = self.store.snapshot("COWORKERS.md")["content"]
        self.assertNotIn("| close_me |", index_text)
        self.assertIn("| keep_me |", index_text)
        archive_text = self.store.snapshot(coord.TASKS_INDEX)["content"]
        self.assertIn("| close_me | done |", archive_text)

        # Default status hides closed tasks and summarizes count; --all shows them.
        st_active = self.cli("status", "--format", "text").stdout
        self.assertNotIn("close_me [done]", st_active)
        self.assertIn("keep_me [ready]", st_active)
        self.assertIn("Closed tasks: 1 (pass --all", st_active)
        st_all = self.cli("status", "--format", "text", "--all").stdout
        self.assertIn("close_me [done]", st_all)
        self.assertIn("keep_me [ready]", st_all)
        self.assertNotIn("Closed tasks:", st_all)

        # Cancelled outcome also works cleanly.
        canc = self.cli("close-task", "--task", "keep_me", "--by", "planner/agy-1",
                        "--outcome", "cancelled", "--verdict", "superseded by design change")
        self.assertEqual(canc.returncode, 0, canc.stderr)
        self.assertIn("- State: cancelled", self.store.snapshot(".coworkers/tasks/keep_me/state.md")["content"])
        self.assertIn("| keep_me | cancelled |", self.store.snapshot(coord.TASKS_INDEX)["content"])

    def test_fork_task_keeps_origin_untouched_and_carries_context(self):
        coworkers = (ROOT / "toolkit/general/templates/COWORKERS.template.md").read_text()
        self.store.update("COWORKERS.md", "missing", coworkers)
        self.store.init_task("origin_task", "Cut cold-start latency", "planner/agy-1", workspace="/repo/main; rev 4b10e9c")
        self.store.record_entry("origin_task", "decision", "planner/agy-1", "Keep checkpoint format unchanged")
        self.store.record_entry("origin_task", "handoff", "executor/codex-1", "Baseline 18.4s on GPU 0", state="running")
        self.claim(("host/node0/device/0",), task="origin_task", session="exec-1")

        origin_board_before = (self.root / ".coworkers/tasks/origin_task/state.md").read_bytes()
        origin_readme_before = (self.root / ".coworkers/tasks/origin_task/README.md").read_bytes()
        shared_before = (self.root / coord.SHARED).read_bytes()

        forked = self.cli(
            "fork-task", "--from", "origin_task", "--task", "forked_plan",
            "--goal", "Prototype async prefetch without blocking main task",
            "--planner", "planner/claude-2",
            "--context", "Baseline 18.4s at rev 4b10e9c; GPU 0 busy on origin",
            "--copy-decisions",
        )
        self.assertEqual(forked.returncode, 0, forked.stderr)
        data = json.loads(forked.stdout)
        self.assertEqual(data["source"], "origin_task")
        self.assertEqual(data["task"], "forked_plan")
        self.assertTrue(data["record_created"])
        self.assertEqual(data["decisions_copied"], 1)

        # Origin board, origin README, and shared claims must be byte-for-byte untouched.
        self.assertEqual((self.root / ".coworkers/tasks/origin_task/state.md").read_bytes(), origin_board_before)
        self.assertEqual((self.root / ".coworkers/tasks/origin_task/README.md").read_bytes(), origin_readme_before)
        self.assertEqual((self.root / coord.SHARED).read_bytes(), shared_before)

        board = self.store.snapshot(".coworkers/tasks/forked_plan/state.md")["content"]
        self.assertIn("- Forked from: origin_task", board)
        self.assertIn("- State: ready", board)
        self.assertIn("- Planner: planner/claude-2", board)
        self.assertIn("- Workspace: /repo/main; rev 4b10e9c", board)
        self.assertIn("Keep checkpoint format unchanged", board)
        self.assertIn("Baseline 18.4s at rev 4b10e9c", board)
        self.assertNotIn("Baseline 18.4s on GPU 0", board)  # handoffs are not copied

        record = (self.root / ".coworkers/tasks/forked_plan/README.md").read_text()
        self.assertIn("Forked from: `origin_task`", record)
        self.assertIn("Baseline 18.4s at rev 4b10e9c", record)

        index = self.store.snapshot("COWORKERS.md")["content"]
        self.assertIn("| origin_task |", index)
        self.assertIn("| forked_plan |", index)

        # Duplicate target fails with exit 3; missing source and self-fork fail with exit 2.
        dup = self.cli("fork-task", "--from", "origin_task", "--task", "forked_plan")
        self.assertEqual(dup.returncode, 3, dup.stderr)
        missing = self.cli("fork-task", "--from", "no_such_task", "--task", "forked_two")
        self.assertEqual(missing.returncode, 2, missing.stderr)
        same = self.cli("fork-task", "--from", "origin_task", "--task", "origin_task")
        self.assertEqual(same.returncode, 2, same.stderr)

    def test_status_parses_bold_labels_backtick_state_and_status_alias(self):
        self.store.update(
            ".coworkers/tasks/styled_board/state.md",
            "missing",
            "# Task: styled_board\n\n## Snapshot\n\n"
            "- **Status:** `running`\n"
            "- **Stage:** 02_bisect\n"
            "- **Next:** `Executor` — run canary\n"
            "- **Purpose:** Isolate FP16 accuracy gap\n",
        )
        self.store.update(
            ".coworkers/tasks/backtick_state/state.md",
            "missing",
            "# Task: backtick_state\n\n## Snapshot\n\n"
            "- State: `review`\n"
            "- Next: **important** verify diff\n",
        )
        # Historical README-only task folder and binary runs/ must not break status().
        only_rec = self.root / ".coworkers/tasks/archive_only"
        only_rec.mkdir(parents=True)
        (only_rec / "README.md").write_bytes(b"\xffARCHIVE_ONLY")
        summary = self.store.status()
        by_id = {t["task"]: t for t in summary["tasks"]}
        self.assertEqual(by_id["styled_board"]["state"], "running")
        self.assertEqual(by_id["styled_board"]["stage"], "02_bisect")
        self.assertEqual(by_id["styled_board"]["next"], "`Executor` — run canary")
        self.assertEqual(by_id["backtick_state"]["state"], "review")
        self.assertEqual(by_id["backtick_state"]["next"], "**important** verify diff")

    def test_init_task_and_fork_task_solo_mode(self):
        coworkers = (ROOT / "toolkit/general/templates/COWORKERS.template.md").read_text()
        self.store.update("COWORKERS.md", "missing", coworkers)

        # Default mode remains cowork.
        cw = self.cli("init-task", "--task", "cw_task", "--goal", "Multi-agent feature", "--planner", "planner/agy-1")
        self.assertEqual(cw.returncode, 0, cw.stderr)
        self.assertEqual(json.loads(cw.stdout)["mode"], "cowork")
        cw_board = self.store.snapshot(".coworkers/tasks/cw_task/state.md")["content"]
        self.assertIn("- Mode: cowork", cw_board)
        self.assertIn("- Executors:", cw_board)

        # Opt-in solo mode keeps a task board without Planner/Executor split.
        solo = self.cli("init-task", "--task", "solo_fix", "--mode", "solo",
                        "--goal", "Fix flaky timeout in one session", "--owner", "solo/agy-1")
        self.assertEqual(solo.returncode, 0, solo.stderr)
        self.assertEqual(json.loads(solo.stdout)["mode"], "solo")
        solo_board = self.store.snapshot(".coworkers/tasks/solo_fix/state.md")["content"]
        self.assertIn("- Mode: solo", solo_board)
        self.assertIn("- Owner: solo/agy-1", solo_board)
        self.assertNotIn("- Executors:", solo_board)

        # status --format text tags (solo) and leaves cowork clean.
        st_text = self.cli("status", "--format", "text")
        self.assertEqual(st_text.returncode, 0, st_text.stderr)
        self.assertIn("solo_fix [ready] (solo)", st_text.stdout)
        self.assertIn("cw_task [ready] stage=", st_text.stdout)

        # fork-task inherits solo mode by default and can escalate to cowork with --mode cowork.
        f_solo = self.cli("fork-task", "--from", "solo_fix", "--task", "solo_branch", "--owner", "solo/agy-2")
        self.assertEqual(f_solo.returncode, 0, f_solo.stderr)
        self.assertEqual(json.loads(f_solo.stdout)["mode"], "solo")
        f_cw = self.cli("fork-task", "--from", "solo_fix", "--task", "cw_escalated",
                        "--mode", "cowork", "--planner", "planner/agy-1")
        self.assertEqual(f_cw.returncode, 0, f_cw.stderr)
        self.assertEqual(json.loads(f_cw.stdout)["mode"], "cowork")
        self.assertIn("- Executors:", self.store.snapshot(".coworkers/tasks/cw_escalated/state.md")["content"])

        # Solo task supports milestone logging and clean close-task.
        self.assertEqual(self.cli("handoff", "--task", "solo_fix", "--by", "solo/agy-1",
                                  "--state", "running", "--msg", "Self-check pytest passed").returncode, 0)
        closed = self.cli("close-task", "--task", "solo_fix", "--by", "solo/agy-1",
                          "--verdict", "Self-check passed; no regressions")
        self.assertEqual(closed.returncode, 0, closed.stderr)
        self.assertIn("- State: done", self.store.snapshot(".coworkers/tasks/solo_fix/state.md")["content"])

    def test_handoff_warnings_and_lossless_compact_task(self):
        coworkers = (ROOT / "toolkit/general/templates/COWORKERS.template.md").read_text()
        self.store.update("COWORKERS.md", "missing", coworkers)
        self.store.init_task("long_task", "20-sprint feature", "planner/agy-1")
        self.store.record_entry("long_task", "decision", "planner/agy-1", "Binding constraint D1")
        self.store.record_entry("long_task", "decision", "planner/agy-1", "Binding constraint D2")

        for i in range(1, 18):
            res = self.cli("handoff", "--task", "long_task", "--by", "executor/codex-1", "--msg", f"sprint_{i:02d} done")
            self.assertEqual(res.returncode, 0, res.stderr)
            payload = json.loads(res.stdout)
            if i <= 15:
                self.assertNotIn("warnings", payload)
            else:
                self.assertIn("warnings", payload)
                self.assertTrue(any("compact-task" in w for w in payload["warnings"]))

        compacted = self.cli("compact-task", "--task", "long_task", "--keep-handoffs", "5")
        self.assertEqual(compacted.returncode, 0, compacted.stderr)
        data = json.loads(compacted.stdout)
        self.assertTrue(data["changed"])
        self.assertEqual(data["archived"], 12)
        self.assertEqual(data["remaining_handoffs"], 5)

        board = self.store.snapshot(".coworkers/tasks/long_task/state.md")["content"]
        self.assertIn("Binding constraint D1", board)
        self.assertIn("Binding constraint D2", board)
        self.assertNotIn("sprint_01 done", board)
        self.assertNotIn("sprint_12 done", board)
        self.assertIn("sprint_13 done", board)
        self.assertIn("sprint_17 done", board)

        history = (self.root / ".coworkers/tasks/long_task/history.md").read_text()
        self.assertIn("sprint_01 done", history)
        self.assertIn("sprint_12 done", history)
        self.assertNotIn("sprint_13 done", history)

        # Second compact with same limit is a clean no-op.
        noop = self.cli("compact-task", "--task", "long_task", "--keep-handoffs", "5")
        self.assertEqual(noop.returncode, 0, noop.stderr)
        self.assertFalse(json.loads(noop.stdout)["changed"])

    def test_claim_pid_ttl_and_advisory_stale_hints_in_status(self):
        # Obtain a guaranteed-dead local PID by spawning and waiting on a trivial subprocess.
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        dead_pid = proc.pid
        proc.wait(timeout=10)

        dead_claim = self.cli(
            "claim", "--task", "task_a", "--session", "exec-dead",
            "--resource", "host/node0/device/0", "--pid", str(dead_pid), "--ttl", "60", "--job", "soak bench",
        )
        self.assertEqual(dead_claim.returncode, 0, dead_claim.stderr)
        dead_id = json.loads(dead_claim.stdout)["claim"]

        live_claim = self.cli(
            "claim", "--task", "task_b", "--session", "exec-live",
            "--resource", "host/node0/device/1", "--pid", str(os.getpid()), "--ttl", "60", "--job", "active run",
        )
        self.assertEqual(live_claim.returncode, 0, live_claim.stderr)
        live_id = json.loads(live_claim.stdout)["claim"]

        # Status flags dead PID as advisory [STALE?] without auto-releasing it.
        st_json = json.loads(self.cli("status").stdout)
        claims_by_id = {c["claim"]: c for c in st_json["claims"]}
        self.assertIn(dead_id, claims_by_id)
        self.assertTrue(any("not running" in h for h in claims_by_id[dead_id].get("stale_hints", [])))
        self.assertNotIn("stale_hints", claims_by_id[live_id])

        st_text = self.cli("status", "--format", "text").stdout
        self.assertIn(f"[STALE? pid {dead_pid} not running", st_text)
        live_line = next(line for line in st_text.splitlines() if "exec-live" in line)
        self.assertNotIn("[STALE?", live_line)

        # Annotate supports --pid / --ttl without requiring --job, and rejects all-empty annotate.
        ann = self.cli("annotate", "--task", "task_a", "--session", "exec-dead",
                       "--claim", dead_id, "--pid", str(os.getpid()), "--ttl", "120")
        self.assertEqual(ann.returncode, 0, ann.stderr)
        self.assertNotIn("stale_hints", json.loads(self.cli("status").stdout)["claims"][0])
        bad_ann = self.cli("annotate", "--task", "task_a", "--session", "exec-dead", "--claim", dead_id)
        self.assertEqual(bad_ann.returncode, 2)

        # Deterministic TTL expiration check.
        from datetime import datetime as _dt
        hints = coord._claim_stale_hints(
            {"since": "2026-12-01 10:00", "job": "ttl=30m; bench"},
            now=_dt(2026, 12, 1, 11, 5),
        )
        self.assertEqual(hints, ["age 65m > ttl 30m"])

    def test_migrate_layout_guards_active_claims_and_migrates_v2_cleanly(self):
        v2 = self.root / "v2repo"
        (v2 / ".coworkers/state/tasks").mkdir(parents=True)
        (v2 / ".coworkers/state/locks").mkdir(parents=True)
        (v2 / ".coworkers/state/locks/abc.lock").write_text("")
        (v2 / "COWORKERS.md").write_text(
            "# COWORKERS\nLayout: task-scoped v2.\nShared: `.coworkers/state/shared.md`\n"
            "Task state lives at `.coworkers/state/tasks/<task_id>.md`.\n\n"
            "## Active task index\n\n| Added | Task ID | Purpose | State board |\n|---|---|---|---|\n"
            "| 2026-12-01 | legacy_task | Migrate me | `.coworkers/state/tasks/legacy_task.md` |\n"
        )
        active_shared = coord.render_claims(
            self.shared,
            [{"claim": "a" * 32, "task": "legacy_task", "session": "s1",
              "resources": ["host/n0/device/0"], "since": "2026-12-01 10:00", "job": "busy"}],
        )
        (v2 / ".coworkers/state/shared.md").write_text(active_shared)
        (v2 / ".coworkers/state/tasks/legacy_task.md").write_text(
            "# Task: legacy_task\n\n## Current state\n\n- State: review\n- Stage: 01_test\n"
            "- Next: planner — review\n- Dependencies: register in `shared.md` (`shared.md`)\n"
        )
        (v2 / "local_tests/legacy_task/run_01").mkdir(parents=True)
        (v2 / "local_tests/legacy_task/run_01/trace.json").write_text("{}\n")

        # Refuses while legacy claims are active (paused-writer gate, exit 3).
        blocked = subprocess.run(
            [sys.executable, str(HELPER), "--root", str(v2), "migrate-layout", "--apply"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(blocked.returncode, 3, blocked.stderr)

        # Clear active claims; dry-run reports changes without writing.
        (v2 / ".coworkers/state/shared.md").write_text(self.shared)
        dry = subprocess.run(
            [sys.executable, str(HELPER), "--root", str(v2), "migrate-layout", "--dry-run"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(dry.returncode, 0, dry.stderr)
        dry_data = json.loads(dry.stdout)
        self.assertFalse(dry_data["applied"])
        self.assertTrue(dry_data["moved_shared"])
        self.assertEqual(len(dry_data["moved_boards"]), 1)
        self.assertTrue((v2 / ".coworkers/state/shared.md").exists())
        self.assertFalse((v2 / ".coworkers/shared/README.md").exists())

        # Apply with --move-local-tests moves shared, task boards, and local_tests cleanly.
        applied = subprocess.run(
            [sys.executable, str(HELPER), "--root", str(v2), "migrate-layout", "--apply", "--move-local-tests"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertTrue((v2 / ".coworkers/shared/README.md").is_file())
        self.assertTrue((v2 / ".coworkers/tasks/README.md").is_file())
        self.assertTrue((v2 / ".coworkers/tasks/legacy_task/state.md").is_file())
        self.assertTrue((v2 / ".coworkers/tasks/legacy_task/stages").is_dir())
        self.assertTrue((v2 / ".coworkers/tasks/legacy_task/runs/run_01/trace.json").is_file())
        self.assertFalse((v2 / ".coworkers/state").exists())
        self.assertFalse((v2 / "local_tests").exists())
        self.assertIn(".coworkers/tasks/<task_id>/state.md", (v2 / "COWORKERS.md").read_text())
        self.assertIn(".coworkers/tasks/legacy_task/state.md", (v2 / "COWORKERS.md").read_text())
        migrated_board = (v2 / ".coworkers/tasks/legacy_task/state.md").read_text()
        self.assertIn("in `.coworkers/shared/README.md` (`.coworkers/shared/README.md`)", migrated_board)
        self.assertNotIn("`shared.md`", migrated_board)
        st = coord.Store(v2).status()
        self.assertEqual([t["task"] for t in st["tasks"]], ["legacy_task"])

    def test_task_dir_scaffolding_msg_validation_and_stage_warnings(self):
        coworkers = (ROOT / "toolkit/general/templates/COWORKERS.template.md").read_text()
        self.store.update("COWORKERS.md", "missing", coworkers)

        init = self.cli("init-task", "--task", "stage_task", "--goal", "Multi-stage feature", "--planner", "planner/p1")
        self.assertEqual(init.returncode, 0, init.stderr)
        self.assertTrue((self.root / ".coworkers/tasks/stage_task/stages").is_dir())
        self.assertTrue((self.root / ".coworkers/tasks/stage_task/runs").is_dir())

        forked = self.cli("fork-task", "--from", "stage_task", "--task", "stage_fork", "--planner", "planner/p2")
        self.assertEqual(forked.returncode, 0, forked.stderr)
        self.assertTrue((self.root / ".coworkers/tasks/stage_fork/stages").is_dir())
        self.assertTrue((self.root / ".coworkers/tasks/stage_fork/runs").is_dir())

        # Bullet --msg supports >512 chars and '|' (up to 1024), and reports a clear error above 1024.
        long_ok = "A" * 600 + " | metric=ok"
        ok_dec = self.cli("decide", "--task", "stage_task", "--by", "planner/p1", "--msg", long_ok)
        self.assertEqual(ok_dec.returncode, 0, ok_dec.stderr)
        too_long = self.cli("decide", "--task", "stage_task", "--by", "planner/p1", "--msg", "B" * 1025)
        self.assertEqual(too_long.returncode, 2)
        self.assertIn("--msg exceeds 1024 characters", too_long.stderr)
        self.assertNotIn("table cell", too_long.stderr)

        # Advancing stage with empty stages/ and older README.md emits both soft warnings.
        readme_path = self.root / ".coworkers/tasks/stage_task/README.md"
        board_path = self.root / ".coworkers/tasks/stage_task/state.md"
        old_ts = board_path.stat().st_mtime - 120
        os.utime(readme_path, (old_ts, old_ts))
        adv = self.cli("handoff", "--task", "stage_task", "--by", "planner/p1",
                       "--stage", "stage_2_gpu", "--msg", "Advancing to stage 2")
        self.assertEqual(adv.returncode, 0, adv.stderr)
        warns = json.loads(adv.stdout).get("warnings", [])
        self.assertTrue(any("stages/" in w for w in warns), warns)
        self.assertTrue(any("README.md" in w for w in warns), warns)

        # Adding a stage file and refreshing README.md clears both warnings on next transition.
        (self.root / ".coworkers/tasks/stage_task/stages/02_gpu.md").write_text("# Stage 2\n")
        fresh_ts = board_path.stat().st_mtime + 10
        os.utime(readme_path, (fresh_ts, fresh_ts))
        clean = self.cli("handoff", "--task", "stage_task", "--by", "planner/p1",
                         "--stage", "stage_3_perf", "--msg", "Stage 2 done; moving to stage 3")
        self.assertEqual(clean.returncode, 0, clean.stderr)
        self.assertNotIn("warnings", json.loads(clean.stdout))


if __name__ == "__main__":
    unittest.main()
