# 阶段二：全自动串行实现

全程以项目根目录 `PRD.md`、`TechStack.md`、`TASKS.md` 为准，自动串行执行，不中途向用户提问。API、接口、业务需求先查代码和文档，不猜；查不到就把假设写入 `TASKS.md`，取推荐方案继续。

## 开工预检

1. **排除文件检查**：确保 `.agent-tmp/` 与 `.devflow/` 已在 `.git/info/exclude` 中。
2. **工作区洁净检查**：运行 `git status --porcelain`。若存在未提交业务改动（`PRD.md` / `TechStack.md` / `TASKS.md` / `.env.example` / `.gitignore` 之外的脏文件），先停下汇报让用户处理，避免首次提交误卷入无关改动。
3. **额度初检（硬熔断线 `< 5%`）**：执行 `scripts/ai_quota.py --json`，按 `SKILL.md` 路由表确认额度；**阶段二全程严禁修改 `scripts/ai_quota.py`**。
4. **基线比对（Advisor 节点 a）**：
   - 计算当前三份文档 `sha256`，与 `.devflow/state.json` 对比。
   - 仅当 `TASKS.md` 哈希变化且发生“大改”（任务增删 `>= 2` 条或依赖顺序变化）时，调 1 次 Advisor 审拆分与顺序；否则跳过。
   - 更新 `.devflow/state.json`：`phase = "phase2-running"`，刷新 `docs_sha256`。

## 逐条串行执行循环

读 `TASKS.md`，从第一条未完成 `- [ ]`（或上次中断的 `[~]`）按顺序往下做，不跳项。主 Agent 在当前工作区与当前分支内亲自实现（多仓库按 `AGENTS.md` 进入子仓库），禁止新建 worktree、新分支或 subagent 并行实现。

每条任务严格按以下顺序执行：

1. **任务前额度检查与模型锁定**：
   - 执行 `scripts/ai_quota.py --json`。若主 Agent 池或必需 Reviewer 池 `< 5%`（或 `reached` 非空），立即安全停下，汇报当前进度与重置时间。
   - 锁定本条任务的 Reviewer 模型与推理档位；**本条审查循环内不再中途降级换模型**。
2. **前置依赖检查**：
   - 若本条 `deps:` 包含已标 `[!]` 的任务，或已连续出现 2 条 `[!]`，立即停下汇报，防止错误滚雪球。
3. **实现与自测**：
   - 完成编码与测试；若涉及前后端常驻服务，按 `SKILL.md` 第 5 节通过 `it-runner` 启停/重启，严禁 `nohup` 后台静默起进程。
   - 若同一 Bug 排查 2 轮仍无根因，调用 Advisor（节点 c）分析根因后再修。
4. **准备审查材料**：
   - 对新建未跟踪业务文件执行 `git add -N <file>`，用 `git diff HEAD` 导出完整变更（避免漏掉新文件），写入 `.agent-tmp/review.txt`（附该条 `TASKS.md` 内容、对应 `PRD.md` 段落与完整 diff）。
   - 记录 Review 前 `git status --porcelain`。
5. **异构 Reviewer 审查（常规上限 3 轮 + 仲裁收尾至多 1 轮）**：
   - 首轮要求读完整 diff，专找功能遗漏、契约偏差和真实 Bug，不得以“建议增强”打回；严格执行 `SKILL.md` 第 4.3 节极简输出约束（通过仅输出 `VERDICT: PASS`，打回仅输出 `文件:行号 | 问题 | 修复方向` + `VERDICT: FAIL`，禁止贴大段重写代码）。
   - **复审收敛纪律**：第 2 轮起复审提示词须明文要求“仅核对上轮问题清单是否修齐，以及本轮新改动本身是否引入回归”，禁止在复审轮横向发散提出与本轮改动无关的旧代码边缘项。
   - Review 后再次比对 `git status --porcelain`，确认 Reviewer 未修改工作区；若输出缺少 `VERDICT:` 行，视为调用异常重发或报错。
   - **被打回**：
     - 第 1 次打回：直接修复并用固定复审模板同会话复审。
     - 第 2 次打回：先调用 Advisor（节点 b）定位根因，再动手修复并复审。
     - 第 3 轮仍 `FAIL`：触发 **Advisor 仲裁（节点 e，单任务最多 1 次）**，将第 3 轮问题清单、本轮改动与测试结果交由 Advisor 裁决：
       - 若 Advisor 判定无同一 P0/P1 死循环、且剩余问题为明确可收口项或仅剩 P2：按裁决做 1 轮定点收尾（P2 可按裁决顺手修或记入后续任务），验证通过后完成收口复审（或由 Advisor 放行）并自动继续下一条任务。
       - 若同一 P0/P1 连续 2 轮无法收口、Advisor 判定存在架构阻塞，或仲裁收尾轮仍不通过：在 `TASKS.md` 将本条标为 `[!]` 并在下方写明未解决问题，精准 `git add` 本任务文件以 `WIP(!): <Txx> <摘要>` 提交，更新 `state.json` 后检查是否触发依赖/连续停机条件。
   - **中途触及硬熔断**：在 `TASKS.md` 将本条标为 `[~]`，**不 commit**，在 `.devflow/state.json` 的 `interrupted_task` 中记录本条任务 ID 与改动文件清单，立即停下汇报续跑方法。
6. **过审落盘与提交**：
   - 收到 `VERDICT: PASS` 后，删除 `.agent-tmp/`。
   - 在 `TASKS.md` 将本条勾选为 `[x]`。
   - 仅 `git add` 本条任务涉及的文件与 `TASKS.md`（不用 `git add -A`），本地 `git commit`（不采纳 Advisor 建议时在 commit message 写一句理由；默认禁止 `git push`）。
   - 更新 `.devflow/state.json` 的 `last_commit` 与 `interrupted_task: null`。

## Advisor 严格 5 节点汇总

严禁在以下 5 个节点外调用 Advisor（每次发送自包含：目标、相关 `PRD.md` 段落、diff/报错、已排除假设；只给判断，不写代码、不扩大范围）：
- **(a)** 用户大改 `TASKS.md` 后开工前首审（未大改跳过）；
- **(b)** 某条任务被 Reviewer 第 2 次打回时问根因；
- **(c)** 排查同一 Bug 2 轮仍无根因时；
- **(d)** 全部任务完成后、输出验收表前做终审；
- **(e)** 某条任务第 3 轮复审仍 `FAIL` 时仲裁是否可 1 轮定点收尾/放行或必须 `[!]` 停机。

## 交付输出

1. 执行 Advisor 节点 (d) 终审。
2. 若仓库配有 `.it-runner` 验证任务且挂载 AgentFlow MCP（或本机 CLI 可用），在授权范围内运行相关检查，汇报本轮新建或重启过的 `it-runner` 任务及最终状态。
3. 运行相关测试与 `git status`，确认无残留 `.agent-tmp/` 或未提交业务改动。
4. 对照 `PRD.md` 验收标准逐条输出核对表，附：
   - 实际使用的模型组合与是否触发降级/回退；
   - Advisor 终审结论；
   - 单列所有 `[!]`、`[~]` 条目及写入 `TASKS.md` 的假设项。
