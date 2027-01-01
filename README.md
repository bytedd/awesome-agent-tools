# awesome-agent-tools

在这个仓库统一维护 Codex 和 DeepSeek Harness（DSH）的全局提示词、按需规则和自有 Skills。两个宿主通过软链接读取同一份文件。日常直接改仓库里的源文件，用 Git 管理版本。

## 首次关联

把仓库放在准备长期保留的位置，在仓库根目录先预览链接计划。

```bash
./link-global-agents-and-skills.sh --dry-run
```

检查输出中的改指、备份和冲突项。确认后运行同一个脚本建立链接。

```bash
./link-global-agents-and-skills.sh
```

[脚本](link-global-agents-and-skills.sh) 只处理配置目录已存在的宿主。可以只装其中一个，安装另一个后再运行。自定义配置目录时，脚本读取 `CODEX_HOME` 和 `DSH_HOME`，共享规则仍放在 `~/.agents/rules/`。

| 在仓库里维护 | Codex 默认路径 | DSH 默认路径 |
| --- | --- | --- |
| [prompts/agents/AGENTS.md](prompts/agents/AGENTS.md) | `~/.codex/AGENTS.md` | `~/.dsh/AGENTS.md` |
| [prompts/agents/rules/](prompts/agents/rules/) | `~/.agents/rules/<文件名>` | `~/.agents/rules/<文件名>` |
| [skills/](skills/)`<技能名>/` | `~/.codex/skills/<技能名>/` | `~/.dsh/skills/<技能名>/` |

## 日常维护

- **修改已有内容**。直接编辑 `prompts/agents/AGENTS.md`、`prompts/agents/rules/` 或 `skills/<技能名>/` 下的文件。链接保持有效，无需重新运行脚本。可在新会话中验证改动。
- **新增 Skill**。创建 `skills/<技能名>/SKILL.md`，再运行脚本。脚本按技能名链接整个目录，跳过缺少 `SKILL.md` 的目录。内置和第三方 Skills 可留在原处。
- **新增规则**。在 `prompts/agents/rules/` 添加文件，在全局提示词中写明读取条件和路径，再运行脚本。详见[规则维护说明](prompts/README.md)。
- **移动仓库或重命名条目**。从新位置重新运行脚本。删除或重命名 Skill、规则后，脚本不会自动清理旧名称的链接。

## 已有文件怎么处理

| 目标状态 | 脚本行为 |
| --- | --- |
| 路径空闲 | 创建软链接 |
| 已有软链接 | 指向正确则复用，指向错误或失效则更新 |
| 宿主的 `AGENTS.md` 是普通文件 | 先备份到 `/tmp/agents-link-backup.*`，再替换为链接，输出备份路径 |
| 同名 Skill 或规则被真实文件或目录占用 | 保留原件，报告冲突，继续处理其他条目。不同名的内容不动 |

共享规则默认逐文件链接。若 `~/.agents/rules` 本身是软链接，脚本会复用或更新整个目录链接，不会向旧目录写入文件。

出现冲突时，脚本以状态码 `2` 退出，其他已完成的链接会保留。检查冲突路径，把需要保留的内容合并到仓库或另行备份，腾出同名路径后再运行。可再次用 `--dry-run` 检查是否还有待处理项。

## 收录内容

| 名称 | 类型 | 说明 |
| --- | --- | --- |
| [tech-guide-html](skills/tech-guide-html) | Skill | 从程序员视角生成单文件、带内联 SVG 架构配图的可视化 HTML 技术教程，并附最小化可运行 Demo |
| [explain-concepts-and-principles](skills/explain-concepts-and-principles) | Skill | 从熟悉的问题讲懂概念和机制，或结合源码逐步解构项目与插件。支持多轮追问、教学路线校验和离线交互式 HTML 图解 |
| [wechat-local-export](skills/wechat-local-export) | Skill | 本机 macOS 微信（4.x）聊天记录导出：使用已保存密钥快照 `db_storage`，导出 Markdown / HTML、原图与引用消息预览 |
| [全局提示词与按需规则](prompts/README.md) | 提示词 | Codex 与 DeepSeek Harness 共用的执行规范，以及架构、桌面界面和 macOS 调试规则 |
| [setup/python](setup/python) | 装机配置 | Mac 干净 Python（`uv`）环境原理、操作步骤与交互式 Agent 配置脚本 |
| [setup/terminal](setup/terminal) | 装机配置 | Mac 终端与 Shell 环境：Warp + zsh 默认配置与 `~/.zprofile` / `~/.zshrc` 分工 |
| [setup/node](setup/node) | 装机配置 | Mac 干净 Node.js（独立版 `pnpm` + `pnpm runtime`）环境原理与操作步骤 |
| [clean/cargo](clean/cargo) | 缓存清理 | Cargo（Rust）全局编译产物（`~/.cache/target`）收敛配置与各类缓存清理命令 |

## 目录约定与其他工具

- [setup/](setup/) 收录 Mac 装机与开发环境配置指南及交互式脚本。
- [clean/](clean/) 收录 Mac 开发工具的缓存配置与清理指南。
- `mcp/` 用于规划中的 MCP 工具。每个 Skill 或 MCP 工具独立成目录，使用 `README.md` 介绍用法，图示放在 `assets/` 下。
