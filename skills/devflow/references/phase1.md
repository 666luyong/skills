# 阶段一：文档定稿与任务拆解

本阶段严禁编写或修改任何业务代码。完成后立即停下，等待用户确认。

## 执行步骤（严格串行）

1. **环境与额度预检**：
   - 将 `.agent-tmp/` 与 `.devflow/` 写入 `.git/info/exclude`（若尚未包含）。
   - 执行 `scripts/ai_quota.py --json` 检查额度（阶段一硬熔断线 `< 5%`），按 `SKILL.md` 路由表确定当前主 Agent、Reviewer、Advisor 实际模型。若 CLI 缺失、未登录或触及熔断，立即停下汇报。
   - 写入 `.devflow/state.json`：`phase = "phase1-drafting"`。

2. **仓库调研与起草初稿**：
   - 先查仓库现有代码、目录结构、`.it-runner/` 配置与 `AGENTS.md`，能复用不新建。内部细节有多种方案时列出推荐项；仅当存在影响产品核心方向的重大歧义时先向用户提问，否则按已对齐方向推进。
   - 在项目根目录写出第一版：
     - `PRD.md`：按业务章节组织，明确输入输出、边界条件、错误暴露要求和逐条验收标准。
     - `TechStack.md`：明确技术栈、目录边界、依赖清单、需预装 CLI 工具，以及现有与需新增的 `.it-runner/` 前后端运行/验证任务（本阶段不创建任务文件，统一归入阶段二 `T01`）。

3. **密钥模板与忽略规则**：
   - 梳理运行所需的全部 API Key、密码和 Token 名称，生成不含真实密钥值的 `.env.example`。
   - 将真实密钥文件名（如 `.env`、`.env.local`、`.secrets.md`）写入 `.gitignore`。

4. **对向异构交叉验证**：
   - 将需求目标、硬规则与完整 `PRD.md`、`TechStack.md` 写入 `.agent-tmp/spec-review.txt`（若调 `agy`，开头加纯文本禁调工具指令；末行要求输出 `VERDICT: PASS` 或 `VERDICT: FAIL`）。
   - 调用选定的对向 Reviewer，要求专找需求遗漏、逻辑矛盾、状态机缺口和过度设计，禁止提新功能建议。
   - 根据合理反馈修订 `PRD.md` 与 `TechStack.md` 定稿。

5. **拆解任务清单**：
   - 按定稿 `PRD.md` 章节顺序拆出单线串行清单，写入根目录 `TASKS.md`。
   - 格式：`- [ ] T01: <标题> (deps: none)`，含目标、涉及文件、验证命令；若涉及新增 `.it-runner/` 任务，放进 `T01`；若涉及起停前后端服务，明确对应 `it-runner` 任务名，禁止规划 `nohup` 后台启动。

6. **Advisor 首审（节点 a，仅调 1 次）**：
   - 将目标、PRD/TechStack 核心约束与完整 `TASKS.md` 写入 `.agent-tmp/advisor.txt`，调用路由表选定的 Advisor（遵守“不与主 Agent 同模型系列”规则）。
   - 仅审任务拆分粒度、前置依赖与先后顺序。按合理意见修订 `TASKS.md`。

7. **落盘状态与清理**：
   - 计算 `PRD.md`、`TechStack.md`、`TASKS.md` 的 `sha256`，更新 `.devflow/state.json` 为 `phase = "phase1-done"` 并记录 `docs_sha256`。
   - 删除 `.agent-tmp/`。
   - **不执行 `git commit` 和 `git push`**。

## 交付输出（输出后立即停下）

1. 当前主 Agent、Reviewer、Advisor 实际使用的模型名称及当前各池额度余量。
2. `PRD.md`、`TechStack.md`、`TASKS.md` 摘要。
3. 交叉验证修掉的矛盾/遗漏项，以及 Advisor 首审结论（未采纳项写一句理由）。
4. 开工前需用户确认的事项、需安装的 CLI 工具、需在阶段二 `T01` 新增的 `.it-runner` 任务及需填入本地忽略文件的密钥名称。
5. **阶段二高性价比主力推荐**：按当前 `ai_quota.py` 三个池的余量，推荐阶段二切换到余量更充裕的池子跑中等编码主力（Codex `gpt-6.2-sol (medium)` 或 AGY `gemini-4-hydrogen-medium` / `gemini-4-neon-medium`），由对向池的高级模型承担低输出 Reviewer；Claude 池专留 Advisor。
6. 末尾明确提示：**请审阅并按需修订 `PRD.md`、`TechStack.md`、`TASKS.md` 并填好本地密钥；确认后（可按上方推荐切换阶段二编码模型）发送 `/devflow p2` 启动阶段二全自动实现。**
