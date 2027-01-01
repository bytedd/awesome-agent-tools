# Codex 与 DSH 的全局提示词

两端共用 [agents/AGENTS.md](agents/AGENTS.md)。修改全局行为时直接编辑这份文件。默认宿主路径 `~/.codex/AGENTS.md` 和 `~/.dsh/AGENTS.md` 都通过软链接指向它。

首次使用或迁移仓库时，按[仓库首页的关联步骤](../README.md#首次关联)运行脚本。旧的 [chatgpt/](chatgpt/) 和 [deepseek-harness/](deepseek-harness/) 目录仅保留历史快照，脚本不会读取它们。

## 按需规则

通用要求写在 `agents/AGENTS.md`。只适用于特定任务的细节放在 [agents/rules/](agents/rules/)，由全局提示词的「按需规则」一节指定何时读取。

| 任务 | 规则文件 |
| --- | --- |
| 技术方案、架构评审和复杂改动 | [architecture-design.md](agents/rules/architecture-design.md) |
| 桌面应用的界面设计和交互修改 | [gui-design-principles.md](agents/rules/gui-design-principles.md) |
| macOS 应用编译、签名、重启和权限调试 | [macos-build-sign-run.md](agents/rules/macos-build-sign-run.md) |

## 新增规则

1. 在 `prompts/agents/rules/` 下直接添加规则文件，例如 `review.md`。
2. 在 `prompts/agents/AGENTS.md` 的「按需规则」一节写明触发条件，并引用 `~/.agents/rules/review.md`。仅添加文件不会让 Agent 自动读取它。
3. 从仓库根目录重新运行[关联脚本](../link-global-agents-and-skills.sh)。如果已使用整目录软链接，新文件可直接通过该链接访问。
4. 将规则文件和对应的提示词修改一起提交，确保其他机器拉取后也能找到引用的文件。
