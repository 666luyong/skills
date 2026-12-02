---
name: devflow
description: >-
  Dual-phase heterogeneous development workflow (spec/task breakdown + autonomous
  serial implementation with cross-model review, quota-aware routing, and it-runner
  management). Use when the user invokes /devflow, or asks to run the two-phase
  PRD/TechStack/TASKS workflow after discussing requirements.
---

# devflow — 双阶段异构研发工作流

支持三种调用方式：`/devflow`（自动判断阶段）、`/devflow p1`（强制阶段一）、`/devflow p2`（强制阶段二）。

## 1. 阶段判定与入口路由

1. **显式指定**：
   - 用户输入 `/devflow p1`（或明确指定阶段一）：直接读取 [references/phase1.md](./references/phase1.md) 并执行阶段一。
   - 用户输入 `/devflow p2`（或明确指定阶段二）：直接读取 [references/phase2.md](./references/phase2.md) 并执行阶段二。
2. **自动判断（仅 `/devflow` 无参数时执行）**：检查项目根目录 `PRD.md`、`TechStack.md`、`TASKS.md` 以及 `.devflow/state.json`：
   - **进入阶段一**：三份文档缺任意一份，或 `.devflow/state.json` 的 `phase == "phase1-drafting"`。读取 [references/phase1.md](./references/phase1.md) 并执行。
   - **停下并提示确认（不直接改代码）**：三份文档均已存在且 `phase` 为 `phase1-done` / `phase2-running`（或无 `state.json` 但三份文档均存在）。汇报 `TASKS.md` 当前勾选进度（已完成 / `[!]` / 未完成数量），提示用户：
     - 确认文档并开始或续跑实现：发送 **`/devflow p2`**
     - 重新修订文档与拆单：发送 **`/devflow p1`**

## 2. 全局硬规则

- **复用优先**：先查仓库现有代码、目录结构、`.it-runner/` 与 `AGENTS.md`，能复用不新建。只做要求的功能，不加多余抽象层与扩展点（同样约束 Reviewer 与 Advisor）。
- **目录与临时文件边界**：业务操作严格限制在当前项目目录内，严禁在 `/tmp` 或项目外创建/修改/删除文件。临时提示词与 diff 放 `.agent-tmp/`（用完即删），状态文件放 `.devflow/state.json`，两者开工时写入 `.git/info/exclude`（不污染老项目 `.gitignore`）。
- **密钥与安全**：严禁打印本地密钥明文，严禁把任何密钥值拼入发给 Reviewer 或 Advisor 的内容。
- **错误暴露**：不写兜底吞错，修根因不打补丁；定位不到补日志并报告“信息不足”，不谎称修好。
- **代码质量**：单文件不超过 1000 行，无 dead code，无废弃 v1/v2 接口，注释不超过 1 行且非必要不写，改完必测。技术栈或产品方向变更时同步更新 `AGENTS.md`。
- **行文风格**：短句，用动词和名词，少用副词，只陈述事实。

## 3. 额度探测、动态选型与熔断（Fail-Closed）

### 3.1 路径补齐与脚本调用

子 shell 先补齐路径再执行额度检查：

```bash
NVM_BIN="$(ls -d "$HOME/.nvm/versions/node/"*/bin 2>/dev/null | sort -V | tail -n1)"
export PATH="$HOME/.local/bin:${NVM_BIN:+$NVM_BIN:}$HOME/.agentflow/bin:$PATH"
python3 "$HOME/.agents/skills/devflow/scripts/ai_quota.py" --json
```

### 3.2 Fail-Closed 规则与脚本维护护栏

- **查不到就停**：脚本退出码非 0、超时、JSON 缺少 `schema_version` 或目标服务 `ok != true`，一律按熔断处理，立即停下汇报，不静默放行或跳过审查。
- **脚本允许更新的唯一例外**：`scripts/ai_quota.py` 是唯一允许跨项目目录维护的文件，但**仅限手动维护或在阶段一开工前发现 CLI 升级不兼容时修复**；**阶段二全自动运行期间严禁修改该脚本**。
- 更新 `scripts/ai_quota.py` 时必须保持：只读、不打印/不保存任何 token、不消耗对话额度、保留 `schema_version` 与 `--json` 结构；修改后实测运行一次并向用户展示 diff。

### 3.3 有效余量与集中路由表

每个池的有效余量 = `min(该池所有窗口的 remaining_percent)`；Codex 若 `reached` 非空直接视为 `0%`。

- **硬熔断线**：主 Agent 所在池或必需 Reviewer 所在池有效余量 **阶段一 `< 5%` / 阶段二 `< 5%`** → 立即停止，输出各池剩余百分比与重置时间（`resets_at_cn` / `reset_time_cn`）。
- **订阅效率原则（中等写代码 + 高级做规划/评审）**：阶段一重思考低输出，宜用高级主力；阶段二重输出多循环，宜用余量更充裕池子的中等主力（Codex `gpt-6.2-sol (medium)` 或 AGY `gemini-4-hydrogen-medium` / `gemini-4-neon-medium`）承担编码，高级模型专注低输出评审与仲裁；Claude 池（`3p`）不用于大量编码，专留 Advisor 关键节点。
- **单条任务模型锁定**：同一条任务的审查循环内保持同一 Reviewer 模型，中途不降级换模型；仅触及硬熔断时安全停下。
- **异构硬规则**：Reviewer 必须使用对向模型；**Advisor 不得与主 Agent 同模型系列**（若主 Agent 本身运行在 Claude Opus/Sonnet，Advisor 改用 Codex 高档模型或跳过）。

| 角色 | 主 Agent 身份 | 使用 CLI & 额度池 | 充裕档 | 偏紧档（降级） | 熔断/回退 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Reviewer** | Antigravity / Gemini 系 | `codex`（Codex 池） | `>= 25%`: `gpt-6.2-astra`（不可用则 `gpt-6.2-sol`）+ `high` | `5%~24%`: `gpt-6.2-sol` + `medium` | `< 5%` 停止 |
| **Reviewer** | Codex / GPT 系 | `agy`（Gemini 池） | `>= 25%`: `gemini-4-neon-high` | `5%~24%`: `gemini-4-hydrogen-high`（或 `gemini-4-carbon-medium`） | `< 5%` 停止 |
| **Advisor** | 非 Claude 主力 | `agy`（Claude 池） | `>= 35%`: `claude-opus-5-5-medium` | `5%~34%`: `claude-sonnet-5-5-medium` | `< 5%` 且 Gemini 池 `>= 20%` 回退 `gemini-4-carbon-medium`，否则停止 |
| **Advisor** | Claude 主力 | `codex`（Codex 池） | `>= 35%`: `gpt-6.2-astra`（或 `gpt-6.2-sol`）+ `high` | `5%~34%`: `gpt-6.2-sol` + `medium` | `< 5%` 停止 |

## 4. Worker CLI 调用规范（本机实测避坑）

### 4.1 调用 `agy`（Reviewer / Advisor）

- **参数顺序**：`-p` 必须放最后并用 `=` 连接：`agy --mode plan --model <model> [--output-format json] [--conversation <id>] -p="$(cat .agent-tmp/<file>)"`。
- **禁止加 `--disable-slash-commands`**（会导致 `--mode plan` 失效）；提示词文件首行不得以 `/` 开头。
- **必须纯文本自包含且禁止调工具**：在 `agy --mode plan` 非交互 `-p` 模式下，子 Agent 一旦尝试调本地工具会提前退出且返回码为 `0`。发给 `agy` 的提示词必须包含完整上下文，并在开头明文要求“仅基于下文纯文本评审，禁止调用任何文件读取、命令执行或其他工具”。
- **输出校验**：Reviewer 末行必须为 `VERDICT: PASS` 或 `VERDICT: FAIL`；Advisor 必须包含完整结论。若提前退出或缺少裁决行，视为调用异常，禁止误判通过。
- **参数长度控制**：`-p="$(cat ...)"` 受系统单参数上限（约 128KB）约束，单条 diff 超过 ~80KB 时先拆分或裁剪非关键自动生成文件。

### 4.2 调用 `codex`（Reviewer / Advisor）

- 首轮（提取 `session_id`）：
  `codex exec -s read-only -m <model> -c model_reasoning_effort="<high|medium>" --json - < .agent-tmp/review.txt`
  从 JSONL 事件流提取 `session_id` 存入 `.agent-tmp/review_session`；拿不到则退回无状态重发。
- 同条复审：
  `codex exec -s read-only resume -m <model> -c model_reasoning_effort="<high|medium>" <session_id> - < .agent-tmp/review.txt`
- 复审统一模板：无论 `agy` 还是 `codex`，复审提示词必须包含「上轮问题编号清单 + 主力逐条回应 + 本轮增量与完整 diff」。

### 4.3 极简输出约束、只读性校验与状态文件格式

- **极简输出（压低高级模型 Output 消耗）**：发给 Reviewer 的提示词必须明文要求——无阻断问题时**仅输出 `VERDICT: PASS`**（不写表扬与代码复述）；有问题时**仅输出编号清单（`文件:行号 | 问题 | 修复方向`）+ 末行 `VERDICT: FAIL`**，禁止贴大段重写代码。Advisor 同样只给结论与依据，不贴整段实现代码。
- 每次 Review 前后各跑一次 `git status --porcelain`；若 Reviewer 改动了工作区，立即还原并作废本轮结果。
- 两者均前台同步等待返回，不后台轮询，调用结束立即删除 `.agent-tmp/`。
- `.devflow/state.json` 极简结构：
  ```json
  {
    "phase": "phase1-drafting | phase1-done | phase2-running",
    "docs_sha256": { "PRD.md": "...", "TechStack.md": "...", "TASKS.md": "..." },
    "last_commit": "<sha>",
    "interrupted_task": null
  }
  ```

## 5. 本地服务与 `it-runner` 管理

- **严禁后台静默起服务**：禁止使用 `nohup`、`&`、`setsid`、`screen`、`tmux` 在后台启动前端、后端或任何常驻进程。
- **复用并控制当前 worktree 的 `it-runner` 任务**：起停或重载服务前，先通过 AgentFlow MCP（`it_runner_list_tasks`、`it_runner_status`）查看当前作用域任务；改动需生效时使用 `it_runner_restart`（或 `it_runner_run` / `it_runner_stop`），再调用 `it_runner_status` 确认结果，不盲目重试。
- **无 MCP 时的回退**：若当前执行器未挂载 AgentFlow MCP，改用本机 `it-runner` CLI 操作；两者均不可用则停下报告。
- **新增任务归属**：阶段一只在 `TechStack.md` 列出需新增的 `.it-runner/` 任务；实际创建与提交统一放进阶段二 `T01`。
