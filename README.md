# Personal Agent Skills

个人常用 AI Agent Skills 仓库，兼容 Antigravity (`agy`) 与 Codex (`codex`)。

## Skills 目录

| Skill | 说明 | 入口 |
| :--- | :--- | :--- |
| [devflow](./skills/devflow/SKILL.md) | 双阶段异构研发工作流（文档定稿与拆单 + 全自动串行实现、跨模型互审、额度动态路由与 `it-runner` 管理） | `/devflow`、`/devflow p1`、`/devflow p2` |

## 安装与同步

### 方式一：新机器一键安装（推荐）

```bash
npx skills add 666luyong/skills -g
# 或仅安装单个 skill
npx skills add 666luyong/skills --skill devflow -g
```

### 方式二：主力开发机软链模式（边改边提交）

```bash
git clone git@github.com:666luyong/skills.git
cd skills
./scripts/link-local.sh
```

软链后，修改 `~/.agents/skills/<name>` 会直接反映到本仓库，方便随时 `git diff` / `git commit` / `git push`。
