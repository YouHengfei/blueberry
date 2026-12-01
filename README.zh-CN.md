# blueberry

[English](README.md) | [简体中文](README.zh-CN.md)

面向基础设施开发的轻量级、Agent 优先（agent-first）多任务协作工作流套件。
它由可复用提示词、Markdown 模板、显式技能（skills）和一个零依赖协调工具组成——**不是** Agent 运行时、自动安装器、任务调度器或特定项目配置合集。

## 设计理念

- **人机协同（Human-in-the-loop）：** 仅在需求模糊、范围/风险变更、角色冲突、破坏性清理、最终验收和代码发布时向人确认，而非在每个常规步骤反复打断。
- **高可读性：** 精简的当前状态快照、明确的下一步动作和清晰的任务归档总结；历史记录按时间**底部追加**（最新条目在最下方）。
- **低上下文侵入（Low contextual aggressiveness）：** 仅常驻一个极短的路由提示词（≤110 词），按需加载选定任务及当前计划/证据——绝不把所有任务板、完整手册或原始日志塞进每次请求。
- **任务隔离，共享协调：** 角色（Planner / Executor / Reviewer）绑定在具体任务上且与具体 Agent 工具解耦；跨任务仅共享资源锁/声明、跨任务依赖和项目入口指针。
- **本地优先（Local-first）：** 本地按阶段记录实验与提交；对外发布前再整理干净、经审阅的提交历史。本地记录和 Git 历史均不存放密钥。
- **证据与闭环：** 明确区分通过检查、失败项、已批准例外和未验证范围；任务结束必须附带可读总结和产物处置说明。
- **小而确定的机制：** 用小工具保障原子写入与资源互斥，而非用复杂框架替代判断——无常驻守护进程、无数据库、无自动抢占、无静默清理或自动改写规则。
- **项目中立：** 不内置特定厂商、机器、模型或仓库配置；接入项目原有的工程规范和文档体系始终保持最高权威。

工作流演进遵循：**发现摩擦 → 提出方案 → 人工批准 → 显式合入 → 验证**，绝不静默篡改长期指令。

```mermaid
flowchart TD
    U["用户意图"] --> R["极简路由 (AGENTS.md) → COWORKERS.md"]
    R --> Q{"任务是否明确？"}
    Q -- "否" --> A["询问：已有任务 / 新建任务 / 仅讨论"]
    A --> U
    Q -- "是（仅加载选中任务）" --> T1["当前任务（任意 Agent）\nPlanner：设计、核心代码、验收标准\nExecutor：委派子任务、测试与压测"]
    Q -. "可选并行会话" .-> T2["并行会话\n（独立任务或互斥子切片）"]
    T1 -. "coord.py（原子交接与资源声明）" .-> S[("共享状态与资源声明\n.coworkers/state/")]
    T2 -. "coord.py（原子交接与资源声明）" .-> S
    T1 --> G{"Planner / 用户验收？"}
    G -- "返工" --> T1
    G -- "通过" --> C["关闭任务：沉淀 README.md + 显式清理"]
```

## 接入项目后的目录布局

```text
AGENTS.md                            # 共享路由入口（带标记块的增量合并）
.agents/skills/<name>/SKILL.md       # 共享显式技能（Pi + Antigravity + Codex）
COWORKERS.md                         # 精简项目索引与指针
.coworkers/
  WORKFLOW.md                        # 按需阅读的工作流指南
  state/
    shared.md                        # 全局唯一的资源声明与保护清单
    tasks/<task_id>.md               # 选中任务的实时状态、决策与交接记录
    locks/                           # coord.py 持久化锁文件（非作业租约）
  tasks/<task_id>/
    README.md                        # 可版本化的任务归档与最终结论
    stages/NN_short_description.md   # 可选的阶段执行计划/实验记录
  tools/{coord.py,README.md}         # Python 标准库原子协调工具
local_tests/<task_id>/<run_id>/      # 临时测试与日志输出（非长期知识）
```

接入不会侵占项目已有目录；多 worktree 协作时共用同一个规范协调根目录（canonical root），任务归档记录保留在各自任务 worktree 中。

## 支持的编码 Harness

Pi、Antigravity 和 Codex 默认共享 `AGENTS.md` 与 `.agents/skills/`；Claude Code 在不存在 `CLAUDE.md` 时自动读取 `AGENTS.md`（否则使用 `.claude/rules/blueberry.md`）并使用 `.claude/skills/`。完整规则见 [INSTALL.md](INSTALL.md) 和 [适配器说明](toolkit/specific/agent-specific/README.md)：

| Harness | 路由入口 | 技能目录 | 可选 `/task` 命令 | 适配器文档 |
|---|---|---|---|---|
| **Pi (`1.6.x`)** | `AGENTS.md`（标记块合并） | `.agents/skills/<name>/` | `.pi/prompts/task.md` (`/task`) | [pi/README.md](toolkit/specific/agent-specific/pi/README.md) |
| **Antigravity (`1.5.x`)** | `AGENTS.md`（标记块合并） | `.agents/skills/<name>/` | `.agents/skills/task/` (`/task`) | [antigravity/README.md](toolkit/specific/agent-specific/antigravity/README.md) |
| **Codex CLI** | `AGENTS.md`（标记块合并） | `.agents/skills/<name>/` (`openai.yaml`) | `.agents/skills/task/` (`$task`) | [codex/README.md](toolkit/specific/agent-specific/codex/README.md) |
| **Claude Code (`v2.1.277+`)** | `AGENTS.md` 或 `.claude/rules/blueberry.md` | `.claude/skills/<name>/` | `.claude/skills/task/SKILL.md` (`/task`) | [claude-code/README.md](toolkit/specific/agent-specific/claude-code/README.md) |
| **其他 Harness** | 须先核实官方文档 | 核实显式技能发现路径 | 可选 | [agent-specific/README.md](toolkit/specific/agent-specific/README.md) |

## 使用指南与完整示例

建议结合 [工作流手册](toolkit/general/WORKFLOW.md) 和 **[多任务与交接实战示例](examples/README.md)**（包含真实的 `COWORKERS.md`、`shared.md` 资源声明、多 Agent 交接日志和任务关闭归档样例）快速上手。

| 常见意图 | 典型交互与行为 |
|---|---|
| 启动 / 加入任务（默认 Cowork） | “作为 Executor 处理任务 `startup_latency`” 或直接输入 `/task startup_latency executor`。 |
| 单会话模式（Solo） | “新建 solo 任务 `fix_build` 来……” 或 `/task fix_build solo` — 单会话端到端完成，不拆分角色，仍保留任务板追踪与 `coord.py` 资源锁，随时可升级为 Cowork。 |
| 分叉任务（Fork） | 使用 `/fork-task` 或 `coord.py fork-task` 将已有任务的上下文分叉为新任务（用于并行规划或尝试新方案），同时保持原任务板干净无污染。 |
| 任务不明确 | Agent 列出相关已有任务、建议的新 `snake_case` 任务 ID，或进入仅讨论模式（绝不猜测最近修改的任务）。 |
| 并行工作 | 默认留在当前 checkout；仅在并行编辑冲突或用户要求时创建独立 worktree，共享同一份 `coord.py` 状态。 |
| 恢复会话 | 保持当前会话绑定；上下文压缩或恢复不确定时重新确认任务并刷新状态。 |
| 规划与核心实现 | Planner 负责范围、设计、核心/高复杂代码实现（适用时）、可执行计划以及 `ready` 前的验收测试。 |
| 执行与验证 | Executor 负责委派子切片、测试/压测运行和日志证据，不得未经 Planner 批准弱化验收检查。 |
| 结束任务 | 记录验收结论、可读任务 `README.md`、释放资源声明、给出产物保留/删除处置并调用 `coord.py close-task`。 |
| 清理临时产物 | 显式调用 `/local-tests-cleaner`（默认按单任务清理；全局清理需单独授权）。 |
| 发布代码 | 保留本地实验历史，整理干净的待发布提交并验证，推送前征求人工确认。 |

角色完全与 Harness/模型解耦——任何 Agent 或人都可以担任 Planner、Executor 或 Reviewer（也可单会话兼任，自检须如实标注）。详情见 [coord.py 使用说明](toolkit/general/tools/README.md)。

## 直接复制给你的 Agent（安装）

在目标项目中打开你的编码 Agent，直接发送以下提示词即可完成接入：

```text
Read https://github.com/YouHengfei/blueberry/blob/main/INSTALL.md (or a local blueberry checkout if already cloned) and follow its Setup procedure.
Set up blueberry in the current project for the current agent harness (or specify pi / antigravity / codex / claude-code).
If the source, current project root, or target harness is missing or ambiguous, ask first; never guess or proceed.
Preserve existing instructions, boards, running work, reservations and evidence,
including unrelated harness resources in AGENTS.md, CLAUDE.md, .agents/, .pi/ and .claude/.
Ask before editing a Git-tracked AGENTS.md or CLAUDE.md, resolving conflicts, creating tasks or migrating.
Use local copies, not symlinks. Do not change global settings, run workloads/cleanup, or commit/push.
Validate, report created/preserved/skipped items, explain reload requirements, and include a short quick-start guide.
```

## 更新已有安装

已拷贝到本地项目的文件不会随 `git pull` 自动变化，需通过显式 [更新流程](INSTALL.md#update-procedure) 对比合并：

```text
Read https://github.com/YouHengfei/blueberry/blob/main/INSTALL.md (or a local blueberry checkout if already cloned) and follow its Update procedure for
the current project and its installed harness(es).
If the source, project root, or harness is missing or ambiguous, or no installation exists, ask first.
Compare each installed asset with the source; propose an additive merge that preserves
local modifications, unrelated instructions and other harness resources (including
clean migration from legacy .pi/APPEND_SYSTEM.md or .pi/skills/ copies after approval).
Layout/board changes require the documented paused-writer migration; never mix a new
cleaner with an unmigrated live board. Do not run workloads, cleanup or commit/push.
Report applied, skipped and conflicting changes with required reload steps.
```

## 卸载安装

遵循 [卸载流程](INSTALL.md#uninstall-procedure)，仅移除 blueberry 自身的安装文件，默认完整保留项目任务历史和证据：

```text
Read https://github.com/YouHengfei/blueberry/blob/main/INSTALL.md (or a local blueberry checkout if already cloned) and follow its Uninstall procedure to remove the
blueberry installation from the current project for the requested harness(es).
If the source, project root, or harness is missing or ambiguous, ask first; inventory installed pieces before deleting.
Remove only installed blueberry router blocks, skills, prompts, helper and workflow;
revert only blueberry-added ignore rules for deleted assets (keeping preserved state excluded). Restore anything ambiguous by asking.
Preserve COWORKERS.md, .coworkers/ records and state, local_tests and evidence by
default; deleting them requires explicit approval. Never stop jobs or delete evidence.
Validate and report removed, preserved and leftover items.
```

## 验证与兼容性

在 blueberry 源码仓库中运行全套离线隔离测试（含模板字数预算、并发锁测试、Git worktree 测试和 Tier B 行为评估器自测）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

详见 [测试与上下文开销评估指南](tests/README.md) 及 [Tier A / Tier B 实验说明](experiments/context-footprint/README.md)。Pi (`1.6.x`)、Antigravity (`1.5.x`)、Codex CLI 和 Claude Code (`v2.1.277+`) 均已基于官方文档完成适配；Pi Tier A 系统提示词增量（`122` 词）与 `pi-mock` Tier B 测试均已自动化验证，真实模型多轮行为评估可通过 `run_tier_b.py --confirm-spend` 按需触发。
