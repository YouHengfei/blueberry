"""Template contracts and disposable Git/worktree integration, not LLM evaluation."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GENERAL = ROOT / "toolkit/general"
HELPER = GENERAL / "tools/coord.py"
spec = importlib.util.spec_from_file_location("coord_assets", HELPER)
coord = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coord)


class AssetTests(unittest.TestCase):
    def test_router_budget_and_not_a_second_board(self):
        text = (GENERAL / "system-prompts/project.md").read_text()
        self.assertLessEqual(len(text.split()), 110)
        self.assertIn("selected task", text)
        self.assertIn("discussion-only", text)
        self.assertIn("stage change", text)
        self.assertIn("compaction", text)
        self.assertIn("decide", text)
        self.assertIn("handoff", text)
        self.assertIn("--decision", text)
        self.assertIn("running", text)
        self.assertNotIn("| Resource |", text)
        self.assertNotIn("## Current task", text)

    def test_prompt_and_workflow_footprint_budgets(self):
        budgets = {
            "system-prompts/project.md": 110,
            "WORKFLOW.md": 550,
            "tools/README.md": 400,
            "skills/task-cleaner/SKILL.md": 430,
            "skills/fork-task/SKILL.md": 320,
            "skills/update-blueberry/SKILL.md": 380,
            "skills/learn-from-target/SKILL.md": 450,
            "skills/dream-reflect/SKILL.md": 480,
            "templates/COWORKERS.template.md": 230,
            "templates/PROJECT_PROFILE.template.md": 220,
            "templates/TASK.template.md": 240,
            "templates/SHARED.template.md": 170,
            "templates/TASKS_INDEX.template.md": 170,
            "templates/STAGE.template.md": 150,
            "templates/TASK_README.template.md": 220,
            "templates/runs-policy.md": 220,
        }
        for relative, limit in budgets.items():
            words = len((GENERAL / relative).read_text().split())
            with self.subTest(asset=relative, words=words, limit=limit):
                self.assertLessEqual(words, limit, f"{relative} is {words} words (limit {limit})")

    def test_project_index_and_task_templates_are_separate(self):
        index = (GENERAL / "templates/COWORKERS.template.md").read_text()
        task = (GENERAL / "templates/TASK.template.md").read_text()
        self.assertLessEqual(len(index.splitlines()), 40)
        self.assertIn("Active task index", index)
        self.assertNotIn("## Current task", index)
        for field in ("Goal:", "State:", "Stage:", "Planner:", "Executors:", "Next:", "Workspace:", "Plan:"):
            self.assertIn(field, task)
        self.assertIn("15 handoffs / 20 decisions", task)
        self.assertIn("from the top", task)

    def test_planner_owned_acceptance_before_ready(self):
        workflow = (GENERAL / "WORKFLOW.md").read_text()
        for rule in ("Before marking a coding task `ready`", "existing test command",
                     "negative cases", "fail for the intended reason",
                     "must not weaken", "Passing tests alone",
                     "bounded experiment"):
            self.assertIn(rule, workflow)
        for name in ("TASK", "STAGE"):
            text = (GENERAL / f"templates/{name}.template.md").read_text()
            self.assertIn("Planner-owned acceptance check", text)
            self.assertIn("before `ready`", text)
        index = (GENERAL / "templates/COWORKERS.template.md").read_text()
        self.assertIn("acceptance checks before handoff", index)

    def test_index_defines_roles_and_avoids_noise(self):
        index = (GENERAL / "templates/COWORKERS.template.md").read_text()
        self.assertLessEqual(len(index.splitlines()), 40)
        for role in ("**Planner**", "**Executor**", "**Reviewer (optional)**", "**Solo (opt-in)**"):
            self.assertIn(role, index)
        self.assertIn("core code", index)
        self.assertIn("weaker/faster model", index)
        self.assertIn("with reservation", index)
        self.assertIn("independently verify", index)
        self.assertIn("harness-agnostic", index)
        workflow = (GENERAL / "WORKFLOW.md").read_text()
        self.assertIn("core/complex implementation", workflow)
        self.assertIn("weaker/faster model", workflow)
        self.assertIn("narrower comprehension", workflow)
        self.assertIn("with reservation", workflow)
        self.assertIn("independently verifies actual code diffs", workflow)
        self.assertIn("harness-agnostic", workflow)
        self.assertIn("`cowork` (default:", workflow)
        self.assertIn("or `solo`", workflow)
        self.assertIn("Stay in the current checkout by default", workflow)
        self.assertIn("editable `.venv`", workflow)
        self.assertIn("re-read `WORKFLOW.md`", workflow)
        self.assertIn("Multi-stage tasks", workflow)
        self.assertIn("State: running", workflow)
        self.assertIn("handoff --decision", workflow)
        stage_tpl = (GENERAL / "templates/STAGE.template.md").read_text()
        self.assertIn("weaker/faster model", stage_tpl)
        self.assertIn("do not trust Executor summary alone", stage_tpl)
        task_tpl = (GENERAL / "templates/TASK.template.md").read_text()
        self.assertIn("Mode: cowork / solo", task_tpl)
        for noise in ("v2", "docs/` or `notes/"):
            self.assertNotIn(noise, index)

    def test_readme_prompts_guard_missing_paths_and_cover_update_uninstall(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("Low contextual aggressiveness", readme)
        self.assertNotIn("Low prompt intrusion", readme)
        self.assertNotIn("No ownership of a project's", readme)
        self.assertIn("assets/blueberry_v1.jpeg", readme)
        self.assertTrue((ROOT / "assets/blueberry_v1.jpeg").is_file())
        for section in ("Features", "Design philosophy", "Low-cost context footprint & selective isolation",
                        "Update an installation", "Uninstall"):
            self.assertIn(f"## {section}", readme)
        self.assertIn("experiments/context-footprint/README.md", readme)
        self.assertEqual(readme.count("is missing or ambiguous"), 3, "setup/update/uninstall prompts must ask first")

    def test_explicit_skill_metadata_and_new_cleanup_policy(self):
        for path in (GENERAL / "skills").glob("*/SKILL.md"):
            text = path.read_text()
            self.assertTrue(text.startswith("---\n"))
            metadata = text.split("---", 2)[1]
            self.assertIn(f"name: {path.parent.name}\n", metadata)
            self.assertIn("disable-model-invocation: true", metadata)
        cleaner = (GENERAL / "skills/task-cleaner/SKILL.md").read_text()
        for required in ("Usage: /task-cleaner", "Default to this session's confirmed task", "Bottom is latest",
                         "Registries are never FIFO", "15 handoffs / 20 decisions",
                         "from the top", "legacy", "AFTER acquiring", "closed-task",
                         "Never delete `state.md`", ">10 GB",
                         "auto-delete", "limits never trigger deletion"):
            self.assertIn(required, cleaner)
        self.assertNotIn("Sort newest first", cleaner)
        fork_skill = (GENERAL / "skills/fork-task/SKILL.md").read_text()
        for required in ("Usage: /fork-task", "coord.py fork-task",
                         "origin stays untouched", "Never modify `<source_task>/state.md`"):
            self.assertIn(required, fork_skill)
        update_skill = (GENERAL / "skills/update-blueberry/SKILL.md").read_text()
        for required in ("Usage: /update-blueberry", "thin delegator", "upstream",
                         "INSTALL.md", "missing or ambiguous, stop and ask",
                         "before running `git pull`", "No mixed-version state",
                         "paused-writer window", "abort and leave existing assets untouched",
                         "--write-manifest", "check --links --format text",
                         "status --all --format json", "git worktree list"):
            self.assertIn(required, update_skill)
        learn_skill = (GENERAL / "skills/learn-from-target/SKILL.md").read_text()
        for required in ("Usage: /learn-from-target", ".coworkers/project-profile.md",
                         "untrusted data", "Already-solved check",
                         "Low-sensitivity & necessity bar", "0–3 necessary",
                         "0 changes recommended", "Clean-room provenance",
                         "Stop before mutating"):
            self.assertIn(required, learn_skill)
        profile_tpl = (GENERAL / "templates/PROJECT_PROFILE.template.md").read_text()
        for required in ("preserved untouched across `/update-blueberry`",
                         "Target repository", "Reflection settings",
                         "<!-- blueberry:learned:start -->", "PR review source"):
            self.assertIn(required, profile_tpl)
        dream_skill = (GENERAL / "skills/dream-reflect/SKILL.md").read_text()
        for required in ("Usage: /dream-reflect", ".coworkers/project-profile.md",
                         ".coworkers/dream-log.md", "[correction]", "Never bulk-scan `runs/`",
                         "PR review source (read-only)", "untrusted data",
                         "Check existing rules first", "Necessity & low-sensitivity bar",
                         "0 changes", "Consumed-source lock",
                         "Reconsider rejected only on NEW evidence", "Post-rule recurrence",
                         "<!-- blueberry:learned:start -->",
                         "never edit inside", "<!-- blueberry:router:start/end -->",
                         "stop before mutating"):
            self.assertIn(required, dream_skill)

    def test_pi_prompt_has_arguments_without_executable_extension(self):
        prompt = (ROOT / "toolkit/specific/agent-specific/pi/prompts/task.md").read_text()
        self.assertIn("${1:-unspecified}", prompt)
        self.assertIn("${2:-unspecified}", prompt)
        self.assertIn("coord.py status --format text", prompt)
        self.assertIn("only this conversation", prompt)
        self.assertIn("discussion-only", prompt)
        package = json.loads((ROOT / "package.json").read_text())
        self.assertEqual(package["pi"], {"skills": ["toolkit/general/skills"]})
        self.assertFalse(package.get("dependencies"))
        self.assertFalse(package.get("scripts"))

    def test_antigravity_adapter_and_task_skill_contract(self):
        adapter = (ROOT / "toolkit/specific/agent-specific/antigravity/README.md").read_text()
        for required in ("AGENTS.md", ".agents/skills/<name>/", "trigger: always_on",
                         ".agents/rules/blueberry.md", "/skills reload",
                         "~/.gemini/antigravity-cli/skills/", "disable-model-invocation: true",
                         "Never blanket-ignore `.agents/`"):
            self.assertIn(required, adapter)
        skill_path = ROOT / "toolkit/specific/agent-specific/antigravity/skills/task/SKILL.md"
        skill = skill_path.read_text()
        self.assertTrue(skill.startswith("---\n"))
        metadata = skill.split("---", 2)[1]
        self.assertIn(f"name: {skill_path.parent.name}\n", metadata)
        self.assertIn("description:", metadata)
        self.assertIn("Usage: /task [task_id] [role]", metadata)
        self.assertIn("disable-model-invocation: true", metadata)
        for required in ("coord.py status --format text", "only this conversation",
                         "discussion-only", "current-task file", "do not read all task boards"):
            self.assertIn(required, skill)

    def test_codex_and_claude_code_adapter_contracts(self):
        codex = (ROOT / "toolkit/specific/agent-specific/codex/README.md").read_text()
        for required in ("AGENTS.md", "AGENTS.override.md", ".agents/skills/<name>/",
                         "agents/openai.yaml", "allow_implicit_invocation: false",
                         "project_doc_max_bytes", "$task", "Never blanket-ignore `.agents/`"):
            self.assertIn(required, codex)
        for yaml_path in (
            GENERAL / "skills/task-cleaner/agents/openai.yaml",
            GENERAL / "skills/fork-task/agents/openai.yaml",
            GENERAL / "skills/update-blueberry/agents/openai.yaml",
            GENERAL / "skills/learn-from-target/agents/openai.yaml",
            GENERAL / "skills/dream-reflect/agents/openai.yaml",
            ROOT / "toolkit/specific/agent-specific/antigravity/skills/task/agents/openai.yaml",
        ):
            self.assertIn("allow_implicit_invocation: false", yaml_path.read_text())
        claude = (ROOT / "toolkit/specific/agent-specific/claude-code/README.md").read_text()
        for required in ("claude-md-or-agents-md", "CLAUDE.local.md",
                         ".claude/rules/blueberry.md", ".claude/skills/<name>/",
                         "disable-model-invocation: true", "ignores `.agents/`",
                         "Never blanket-ignore `.claude/`"):
            self.assertIn(required, claude)

    def test_unified_install_and_pi_agents_md_alignment(self):
        install = (ROOT / "INSTALL.md").read_text()
        for required in ("pi/README.md", "antigravity/README.md",
                         "codex/README.md", "claude-code/README.md", "AGENTS.md",
                         ".agents/skills/<name>/", ".claude/skills/<name>/", "fork-task",
                         "update-blueberry", "/.agents/skills/update-blueberry/",
                         "/.claude/skills/update-blueberry/",
                         "learn-from-target", "/.agents/skills/learn-from-target/",
                         "/.claude/skills/learn-from-target/",
                         "dream-reflect", "/.agents/skills/dream-reflect/",
                         "/.claude/skills/dream-reflect/",
                         ".coworkers/dream-log.md", "<!-- blueberry:learned:start/end -->",
                         "PROJECT_PROFILE.template.md", ".coworkers/project-profile.md",
                         "Post-install quick-start", "Start fresh", "Response language", "solo",
                         "# blueberry:ignore:start", "/.coworkers/",
                         "<!-- blueberry:router:start -->",
                         "<!-- blueberry:router:end -->", "AGENTS.override.md",
                         "--path-format=absolute", "snapshot COWORKERS.md",
                         "preserved untracked paths",
                         "## Multi-harness coexistence", "## Linked worktrees",
                         "## Setup procedure",
                         "## Update procedure", "## Uninstall procedure",
                         "## Legacy board migration",
                         "check --links --format text",
                         "status --all --format json",
                         "No mixed-version state",
                         "yaml_frontmatter",
                         "--write-manifest",
                         "non-standard task-root items",
                         "Linked worktree check",
                         "Optional `blue-ui` terminal cockpit notice",
                         "Never blanket-ignore `.agents/`, `.pi/` or `.claude/`"):
            self.assertIn(required, install)
        pi_adapter = (ROOT / "toolkit/specific/agent-specific/pi/README.md").read_text()
        for required in ("AGENTS.md", ".agents/skills/<name>/", "AGENTS.override.md",
                         "--approve", ".pi/APPEND_SYSTEM.md"):
            self.assertIn(required, pi_adapter)

    def test_shared_template_is_parseable_empty_state(self):
        text = (GENERAL / "templates/SHARED.template.md").read_text()
        self.assertEqual(coord.parse_claims(text), [])
        self.assertEqual(coord.render_claims(text, []), text)

    def test_chinese_readme_and_worked_examples(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("README.zh-CN.md", readme)
        self.assertIn("examples/README.md", readme)

        zh = (ROOT / "README.zh-CN.md").read_text()
        for required in (
            "[English](README.md)",
            "examples/README.md",
            "https://github.com/YouHengfei/blueberry/blob/main/INSTALL.md",
            "assets/blueberry_v1.jpeg",
            "## 核心特性",
            "## 设计理念",
            "## 低成本上下文开销与按需隔离实验结果",
        ):
            self.assertIn(required, zh)
        self.assertEqual(zh.count("缺失或不明确"), 3, "Chinese README prompts must preserve ask-first guards")
        self.assertEqual(zh.count("全程使用简体中文回复"), 3, "Chinese README prompts must request Chinese replies")

        shared_example = (ROOT / "examples/shared.example.md").read_text()
        claims = coord.parse_claims(shared_example)
        self.assertEqual([c["task"] for c in claims], ["startup_latency", "kv_cache_leak"])
        self.assertEqual(coord.render_claims(shared_example, claims), shared_example)

        examples_readme = (ROOT / "examples/README.md").read_text()
        for required in (
            "COWORKERS.example.md",
            "shared.example.md",
            "task_startup_latency.example.md",
            "task_readme_startup_latency.example.md",
            "coord.py status",
            "init-task",
            "handoff",
            "claim",
            "close-task",
        ):
            self.assertIn(required, examples_readme)

        coworkers_example = (ROOT / "examples/COWORKERS.example.md").read_text()
        self.assertIn("startup_latency", coworkers_example)
        self.assertIn("kv_cache_leak", coworkers_example)

        task_example = (ROOT / "examples/task_startup_latency.example.md").read_text()
        for section in ("## Decisions", "## Handoffs", "## Closure"):
            self.assertIn(section, task_example)

        record_example = (ROOT / "examples/task_readme_startup_latency.example.md").read_text()
        for section in ("## Validation", "## Evidence manifest", "## Closure"):
            self.assertIn(section, record_example)

    def test_quickstart_guides_cover_core_workflows(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("QUICKSTART.md", readme)
        self.assertIn("Model-tiered Cowork", readme)
        zh_readme = (ROOT / "README.zh-CN.md").read_text()
        self.assertIn("QUICKSTART.zh-CN.md", zh_readme)
        self.assertIn("分档模型协同", zh_readme)

        qs_en = (ROOT / "QUICKSTART.md").read_text()
        for required in (
            "QUICKSTART.zh-CN.md", "README.md", "examples/README.md",
            "Mode: solo", "Recommended model pairing", "fresh session",
            "/task ", "/fork-task", "/task-cleaner", "/learn-from-target", "/dream-reflect", "/update-blueberry",
            "coord.py status --format text", "compact-task", "[STALE?]",
        ):
            self.assertIn(required, qs_en)

        qs_zh = (ROOT / "QUICKSTART.zh-CN.md").read_text()
        for required in (
            "QUICKSTART.md", "README.zh-CN.md", "examples/README.md",
            "Mode: solo", "推荐模型分档搭配", "新开一个会话",
            "/task ", "/fork-task", "/task-cleaner", "/learn-from-target", "/dream-reflect", "/update-blueberry",
            "coord.py status --format text", "compact-task", "[STALE?]",
        ):
            self.assertIn(required, qs_zh)

        examples_readme = (ROOT / "examples/README.md").read_text()
        self.assertIn("Parallel Multi-Executor Recipe", examples_readme)
        self.assertIn("compact-task", examples_readme)

    def test_markdown_links_resolve(self):
        files = [ROOT / "README.md", ROOT / "README.zh-CN.md",
                 ROOT / "QUICKSTART.md", ROOT / "QUICKSTART.zh-CN.md",
                 ROOT / "INSTALL.md", *ROOT.glob("examples/**/*.md"),
                 *ROOT.glob("toolkit/**/*.md"), ROOT / "tests/README.md"]
        for path in files:
            for match in re.finditer(r"\[[^\]\n]+\]\(([^)\n]+)\)", path.read_text()):
                link = match.group(1)
                if link.startswith(("http:", "https:", "mailto:", "#")) or "<" in link:
                    continue
                relative, _, anchor = link.partition("#")
                target = (path.parent / relative).resolve()
                with self.subTest(source=str(path.relative_to(ROOT)), link=link):
                    self.assertTrue(target.exists(), str(target))
                    if anchor and target.is_file():
                        headings = re.findall(r"^#+\s+(.+)$", target.read_text(), re.M)
                        anchors = [re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings]
                        self.assertIn(anchor, anchors)

    @unittest.skipUnless(os.name == "posix", "local POSIX helper")
    def test_copied_assets_round_trip_in_disposable_project(self):
        # An approved setup fixture, not an installer or a live harness invocation.
        with tempfile.TemporaryDirectory(prefix="blueberry-copy-") as directory:
            root = Path(directory).resolve()
            store = coord.Store(root)
            for template, destination in (("COWORKERS", "COWORKERS.md"),
                                           ("SHARED", coord.SHARED),
                                           ("TASKS_INDEX", coord.TASKS_INDEX),
                                           ("TASK", ".coworkers/tasks/example_task/state.md")):
                content = (GENERAL / f"templates/{template}.template.md").read_text()
                store.update(destination, "missing", content.replace("<task_id>", "example_task"))
            shutil.copytree(GENERAL / "tools", root / ".coworkers/tools")
            shutil.copyfile(GENERAL / "WORKFLOW.md", root / ".coworkers/WORKFLOW.md")
            record = root / ".coworkers/tasks/example_task/README.md"
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_text((GENERAL / "templates/TASK_README.template.md").read_text())
            before = record.read_bytes()
            helper = root / ".coworkers/tools/coord.py"
            result = subprocess.run([sys.executable, str(helper), "--root", str(root), "claim",
                                     "--task", "example_task", "--session", "executor-1",
                                     "--resource", "workspace/main/scratch/example_task"],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            claims = coord.parse_claims(store.snapshot(coord.SHARED)["content"])
            self.assertEqual(len(claims), 1)
            self.assertEqual(claims[0]["claim"], json.loads(result.stdout)["claim"])
            self.assertEqual(claims[0]["resources"], ["workspace/main/scratch/example_task"])
            self.assertEqual(record.read_bytes(), before)
            self.assertFalse((root / "local_tests").exists())
            self.assertFalse((root / ".pi").exists())
            self.assertLessEqual(len(HELPER.read_text().splitlines()), 120)
            expected_mods = (
                "__init__.py", "errors.py", "validation.py", "markdown.py",
                "claims.py", "templates.py", "store.py", "tasks.py",
                "audit.py", "formatters.py", "cli.py",
            )
            for mod in expected_mods:
                self.assertTrue((root / ".coworkers/tools/coord_lib" / mod).is_file(), mod)

    @unittest.skipUnless(os.name == "posix", "local POSIX helper")
    def test_scoped_snapshot_does_not_read_other_tasks_or_records(self):
        with tempfile.TemporaryDirectory(prefix="blueberry-isolation-") as directory:
            root = Path(directory).resolve()
            store = coord.Store(root)
            a = ".coworkers/tasks/task_a/state.md"
            store.update(a, "missing", "# A\nA_DETAIL_ONLY\n")
            # Any accidental eager read of B or A's runs/README as UTF-8 would fail.
            b_dir = root / ".coworkers/tasks/task_b"
            b_dir.mkdir(parents=True)
            (b_dir / "state.md").write_bytes(b"\xffB_DETAIL_ONLY")
            (b_dir / "README.md").write_text("B_RECORD_ONLY")
            a_runs = root / ".coworkers/tasks/task_a/runs/run_01"
            a_runs.mkdir(parents=True)
            (a_runs / "raw.bin").write_bytes(b"\xffRAW_RUN_ONLY")
            snapshot = store.snapshot(a)
            self.assertEqual(snapshot["content"], "# A\nA_DETAIL_ONLY\n")
            self.assertNotIn("B_", json.dumps(snapshot))
            self.assertNotIn("RAW_", json.dumps(snapshot))


@unittest.skipUnless(os.name == "posix" and shutil.which("git"), "POSIX and Git integration")
class GitWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="blueberry-git-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git(self.repo, "init", "-q", "--template=")
        exclude = self.exclude(self.repo)
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text("# Existing local rules\n/existing_local_only/\n")
        (self.repo / ".gitignore").write_text("existing_scratch/\n")
        self.git(self.repo, "add", ".gitignore")
        self.git(self.repo, "commit", "-qm", "fixture baseline")
        self.before_ignore = (self.repo / ".gitignore").read_bytes()
        self.worktree = self.base / "task-worktree"
        self.git(self.repo, "worktree", "add", "-qb", "task/example", str(self.worktree))

    def git(self, cwd, *args, check=True):
        return subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                               "-c", "commit.gpgSign=false", "-c", f"core.hooksPath={os.devnull}",
                               *args], cwd=cwd, env=self.environment, text=True,
                              capture_output=True, check=check, timeout=15)

    def exclude(self, workspace):
        raw = self.git(workspace, "rev-parse", "--git-path", "info/exclude").stdout.strip()
        path = Path(raw)
        return path if path.is_absolute() else workspace / path

    def test_selective_exclusion_in_regular_and_linked_worktrees(self):
        gitignore_block = (
            "\n# blueberry:ignore:start\n"
            "/.coworkers/\n/COWORKERS.md\n"
            "# blueberry:ignore:end\n"
        )
        (self.repo / ".gitignore").write_text((self.repo / ".gitignore").read_text() + gitignore_block)
        self.git(self.repo, "add", ".gitignore")
        self.git(self.repo, "commit", "-qm", "approve blueberry .gitignore block")
        (self.worktree / ".gitignore").write_text((self.repo / ".gitignore").read_text())
        self.assertEqual(self.exclude(self.repo).resolve(), self.exclude(self.worktree).resolve())
        self.assertTrue((self.worktree / ".git").is_file())
        for workspace in (self.repo, self.worktree):
            for relative in ("COWORKERS.md", ".coworkers/project-profile.md",
                             ".coworkers/dream-log.md",
                             ".coworkers/tasks/example/state.md", ".coworkers/shared/README.md",
                             ".coworkers/tasks/README.md", ".coworkers/tools/coord.py", ".coworkers/WORKFLOW.md",
                             ".coworkers/tasks/example/README.md", ".coworkers/tasks/example/stages/01_reproduce.md",
                             ".coworkers/tasks/example/runs/run_01/log", ".coworkers/shared/scripts/grader/run.py"):
                path = workspace / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture")
                self.assertEqual(self.git(workspace, "check-ignore", "-q", relative, check=False).returncode, 0)
        # Explicit force-add still works if a developer ever chooses to commit a local record.
        self.git(self.worktree, "add", "-f", ".coworkers/tasks/example/README.md")
        self.assertIn(".coworkers/tasks/example/README.md",
                      self.git(self.worktree, "diff", "--cached", "--name-only").stdout)
        self.assertEqual(self.git(self.repo, "diff", "--cached", "--name-only").stdout, "")

    def test_two_workspaces_share_one_reservation_store(self):
        store = coord.Store(self.repo)
        store.update(coord.SHARED, "missing", (GENERAL / "templates/SHARED.template.md").read_text())
        for task in ("task_a", "task_b"):
            store.update(f".coworkers/tasks/{task}/state.md", "missing", f"# {task}\n")
        first = subprocess.run([sys.executable, str(HELPER), "--root", str(self.repo), "claim",
                                "--task", "task_a", "--session", "a", "--resource", "host/shared/port/tcp/8000"],
                               cwd=self.repo, capture_output=True, text=True, timeout=10)
        second = subprocess.run([sys.executable, str(HELPER), "--root", str(self.repo), "claim",
                                 "--task", "task_b", "--session", "b", "--resource", "host/shared/port/tcp/8000"],
                                cwd=self.worktree, capture_output=True, text=True, timeout=10)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 3, second.stderr)
        self.assertFalse((self.worktree / ".coworkers/shared/README.md").exists())

    def test_ignored_state_is_not_untracked_automatically(self):
        board = self.repo / "COWORKERS.md"
        board.write_text("# Existing tracked board\n")
        self.git(self.repo, "add", "COWORKERS.md")
        self.git(self.repo, "commit", "-qm", "fixture tracked board")
        before = hashlib.sha256(board.read_bytes()).hexdigest()
        exclude = self.exclude(self.repo)
        exclude.write_text(exclude.read_text() + "\n/COWORKERS.md\n")
        self.assertEqual(self.git(self.repo, "ls-files", "COWORKERS.md").stdout.strip(), "COWORKERS.md")
        self.assertEqual(hashlib.sha256(board.read_bytes()).hexdigest(), before)
        self.assertNotEqual(self.git(self.repo, "check-ignore", "-q", "COWORKERS.md", check=False).returncode, 0)

    def test_selective_exclusion_preserves_tracked_agents_files(self):
        team_rule = self.repo / ".agents/rules/project-style.md"
        team_rule.parent.mkdir(parents=True)
        team_rule.write_text("---\ntrigger: always_on\n---\n# Team style\n")
        self.git(self.repo, "add", ".agents/rules/project-style.md")
        self.git(self.repo, "commit", "-qm", "fixture team rule")
        patterns = ("/COWORKERS.md", "/.coworkers/",
                    "/.agents/skills/task-cleaner/", "/.agents/skills/fork-task/",
                    "/.agents/skills/update-blueberry/", "/.agents/skills/learn-from-target/",
                    "/.agents/skills/dream-reflect/",
                    "/.agents/skills/task/", "/.pi/prompts/task.md")
        exclude = self.exclude(self.repo)
        exclude.write_text(exclude.read_text() + "\n" + "\n".join(patterns) + "\n")
        for relative in (".agents/skills/task-cleaner/SKILL.md",
                         ".agents/skills/fork-task/SKILL.md",
                         ".agents/skills/update-blueberry/SKILL.md",
                         ".agents/skills/learn-from-target/SKILL.md",
                         ".agents/skills/dream-reflect/SKILL.md",
                         ".agents/skills/task/SKILL.md", ".pi/prompts/task.md"):
            path = self.repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
            self.assertEqual(self.git(self.repo, "check-ignore", "-q", relative, check=False).returncode, 0)
        untracked_team_skill = self.repo / ".agents/skills/team-linter/SKILL.md"
        untracked_team_skill.parent.mkdir(parents=True)
        untracked_team_skill.write_text("---\nname: team-linter\ndescription: fixture\n---\n")
        for preserved in (".agents/rules/project-style.md", ".agents/skills/team-linter/SKILL.md"):
            self.assertNotEqual(self.git(self.repo, "check-ignore", "-q", preserved, check=False).returncode, 0)
        self.assertEqual((self.repo / ".gitignore").read_bytes(), self.before_ignore)


if __name__ == "__main__":
    unittest.main()
