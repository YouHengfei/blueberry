# Worked Multi-Task & Multi-Agent Example

[English README](../README.md) | [简体中文 README](../README.zh-CN.md) | [Quick Start](../QUICKSTART.md) | [快速上手](../QUICKSTART.zh-CN.md) | [INSTALL.md](../INSTALL.md)

This directory contains a complete, project-neutral example of how `blueberry` looks in
an adopting infrastructure repository when **two tasks** (`startup_latency` and
`kv_cache_leak`) run concurrently across multiple harnesses (for example, `agy`, `codex`,
`claude`, and `pi`—roles are harness-agnostic and any agent may fill any role).

## Sample files in this walkthrough

| Example file | Real path in an adopting project | What it demonstrates |
|---|---|---|
| [COWORKERS.example.md](COWORKERS.example.md) | `COWORKERS.md` | Small project index with 2 active tasks, pointers, and setup provenance |
| [shared.example.md](shared.example.md) | `.coworkers/state/shared.md` | Canonical resource namespaces, live `coord.py` claims for GPU 0 vs GPU 1, and protected baselines |
| [task_startup_latency.example.md](task_startup_latency.example.md) | `.coworkers/state/tasks/startup_latency.md` | Full task board with Planner-owned acceptance check, bottom-latest decisions, and multi-agent handoff log |
| [task_readme_startup_latency.example.md](task_readme_startup_latency.example.md) | `.coworkers/tasks/startup_latency/README.md` | Durable task archive written for closure (problem, cause, validation table, evidence manifest, disposition) |

---

## Step-by-step lifecycle walkthrough

### 1. Start a session and inspect state in one shot
Any agent (or human) starts with `/task` or runs the read-only cross-task dashboard:

```bash
python3 .coworkers/tools/coord.py status --format text
```

Sample output:

```text
Root: /workspace/demo-serving-engine
Tasks:
  - kv_cache_leak [running] stage=01_reproduce | next: executor/exec-pi-2 — run 30m soak test on GPU 1
  - startup_latency [review] stage=02_verify | next: planner/agy-1 — review benchmark evidence and accept
Claims:
  - a1b2c3d4 startup_latency (exec-codex-1): host/gpu_node_1/device/0, host/gpu_node_1/port/tcp/8000 [PID 41822; log local_tests/startup_latency/run_002/bench.log]
  - 11223344 kv_cache_leak (exec-pi-2): host/gpu_node_1/device/1, workspace/main/scratch/kv_cache_leak [PID 42015; 30m memory soak]
```

Notice how neither agent needs to read the other task's board: `startup_latency` reads
only `startup_latency.md`, while `kv_cache_leak` reads only `kv_cache_leak.md`.

### 2. Planner initializes a task, implements core code, and sets acceptance checks
After user approval, Planner creates the task atomically:

```bash
python3 .coworkers/tools/coord.py init-task \
  --task startup_latency \
  --goal "Cut cold-start model load latency below 12s without regressing accuracy" \
  --planner planner/agy-1
```

Planner designs and implements the core lazy-weight-loader patch, adds a failing negative
acceptance test (`tests/test_loader.py::test_corrupt_shard_fails_fast`), verifies it
passes locally, and hands off GPU benchmarking to an Executor:

```bash
python3 .coworkers/tools/coord.py handoff \
  --task startup_latency \
  --by planner/agy-1 \
  --state running \
  --stage 02_verify \
  --next "executor/exec-codex-1 — run cold-start GPU benchmark on device 0 and record metrics" \
  --msg "Implemented core lazy loader + negative test in commit 8c41f2a; handed off GPU verification" \
  --print-prompt
```

### 3. Executor claims GPU 0 atomically (without colliding with GPU 1) and hands back
In another terminal, the Executor invokes `/task startup_latency executor`, claims GPU 0
and port 8000 via `coord.py`, annotates the running PID, runs the benchmark, releases the
claim once the job stops, and appends its evidence handoff:

```bash
# Acquire exclusive claim (all-or-nothing; fails with exit 3 if GPU 0 is busy)
python3 .coworkers/tools/coord.py claim \
  --task startup_latency --session exec-codex-1 \
  --resource host/gpu_node_1/device/0 --resource host/gpu_node_1/port/tcp/8000 \
  --job "planned cold-start benchmark; log local_tests/startup_latency/run_002/bench.log"

# After benchmark finishes and process exits, release claim and hand off to Reviewer/Planner
python3 .coworkers/tools/coord.py release \
  --task startup_latency --session exec-codex-1 --claim a1b2c3d4e5f60718293a4b5c6d7e8f90

python3 .coworkers/tools/coord.py handoff \
  --task startup_latency --by executor/exec-codex-1 --state review \
  --next "reviewer/claude-1 — audit diff and benchmark evidence" \
  --msg "Cold-start latency 18.4s -> 9.7s (-47%), 14/14 unit tests pass; log local_tests/startup_latency/run_002/bench.log"
```

### 4. Review, durable archive, closure, and explicit cleanup
1. Optional Reviewer audits the diff + evidence and appends a review decision via
   `coord.py decide`.
2. Planner finalizes [task_readme_startup_latency.example.md](task_readme_startup_latency.example.md)
   and closes the task (refuses with exit 3 if any active claim remains):

   ```bash
   python3 .coworkers/tools/coord.py close-task \
     --task startup_latency --by planner/agy-1 \
     --verdict "Accepted: cold-start 9.7s (<12s), negative test passes, reviewer approved" \
     --disposition "run_001 superseded; run_002 retained until PR merge"
   ```

3. When you want scratch cleaned up, explicitly invoke `/local-tests-cleaner task startup_latency`
   (auto-deletes low-risk superseded/failed scratch, keeps registered baselines and durable
   `.coworkers/tasks/startup_latency/README.md`).

> **Tip — branching a parallel planner or follow-up without polluting the origin task:**
> Instead of running two Planners on one board, use `/fork-task` or
> `python3 .coworkers/tools/coord.py fork-task --from startup_latency --task startup_latency_async --goal 'Prototype async prefetch' --planner planner/claude-2 --copy-decisions`.
> The origin board (`startup_latency.md`) and its active claims remain untouched.
