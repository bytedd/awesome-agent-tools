# awesome-agent-tools

个人自用的 Agent 扩展集合：各类 Agent（Codex / Claude Code 等）的 Skill、MCP Tool、全局提示词等。

## 目录结构

```
skills/   # Agent Skills，每个子目录一个 skill，入口为 SKILL.md
mcp/      # MCP Tools（规划中）
prompts/  # 各 Agent 的全局提示词（AGENTS.md）快照，按 Agent 分目录
setup/    # Mac 装机与开发环境配置指南及交互式脚本
clean/    # Mac 开发工具大缓存记录、收敛配置与清理指南
```

## 收录内容

| 名称 | 类型 | 说明 |
| --- | --- | --- |
| [tech-guide-html](skills/tech-guide-html) | Skill | 从程序员视角生成单文件、带内联 SVG 架构配图的可视化 HTML 技术教程，并附最小化可运行 Demo |
| [explain-concepts-and-principles](skills/explain-concepts-and-principles) | Skill | 循序渐进讲解概念、机制与架构原理，主动确认下钻方向，支持生成带二级目录和动态演示的交互式 HTML 图解 |
| [wechat-local-export](skills/wechat-local-export) | Skill | 本机 macOS 微信（4.x）聊天记录导出：使用已保存密钥快照 `db_storage`，导出 Markdown / HTML、原图与引用消息预览 |
| [deepseek-harness](prompts/deepseek-harness) | 全局提示词 | DeepSeek Harness 全局 `AGENTS.md` 快照（源：`~/.dsh/AGENTS.md`） |
| [chatgpt](prompts/chatgpt) | 全局提示词 | ChatGPT（Codex 桌面端）全局 `AGENTS.md` 快照（源：`~/.codex/AGENTS.md`） |
| [setup/python](setup/python) | 装机配置 | Mac 干净 Python（`uv`）环境原理、操作步骤与交互式 Agent 配置脚本 |
| [setup/terminal](setup/terminal) | 装机配置 | Mac 终端与 Shell 环境：Warp + zsh 默认配置与 `~/.zprofile` / `~/.zshrc` 分工 |
| [setup/node](setup/node) | 装机配置 | Mac 干净 Node.js（独立版 `pnpm` + `pnpm runtime`）环境原理与操作步骤 |
| [clean/cargo](clean/cargo) | 缓存清理 | Cargo（Rust）全局编译产物（`~/.cache/target`）收敛配置与各类缓存清理命令 |

## 目录约定

每个 skill / mcp 目录自包含，便于单独安装和阅读：

- `SKILL.md`（或工具入口）：Agent 实际读取的指令
- `README.md`：面向人的介绍，含图示与使用示例
- `assets/*.svg`：README 引用的图示，仓库内联、零外部依赖
- `prompts/<agent>/AGENTS.md`：对应 Agent 全局提示词的原样快照，源路径与同步方式见 [prompts/README.md](prompts/README.md)

## 安装与同步（软链接）

本仓库是自有 skill 的**唯一事实源**：具体内容只在 `skills/<name>/` 下修改，各 Agent 的 skills 目录通过**软链接（symlink）**引用，避免复制后出现版本漂移。

以 `tech-guide-html` 为例，将 `<name>` 替换为实际 skill 目录名即可：

```bash
REPO=/Users/pony/work/soft/awesome-agent-tools

# DeepSeek Harness（用户级目录，优先级高于 ~/.agents/skills）
ln -s "$REPO/skills/<name>" ~/.dsh/skills/<name>

# Codex
ln -s "$REPO/skills/<name>" ~/.codex/skills/<name>
```

说明：

- 若目标路径已存在旧的复制目录，请先备份（如 `cp -R ~/.dsh/skills/<name> /tmp/`）再移除，然后执行 `ln -s`。
- DSH 与 Codex 也会扫描共享目录 `~/.agents/skills`；若同一 skill 在多处存在，DSH 按项目 `.dsh/skills` > 项目 `.agents/skills` > `~/.dsh/skills` > `~/.agents/skills` 的优先级取先者，建议同名 skill 统一指向本仓库同一目录。
- `~/.codex/skills/.system` 为 Codex 内置系统 skill，请勿改动。
- 第三方或工具自动安装的 skill（如 `lark-*`）保留在 `~/.agents/skills` 即可，无需纳入本仓库。

也可以用 Codex 自带的 skill-installer 从 GitHub 安装（复制模式，后续仓库更新不会自动同步）：

```bash
python3 ~/.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py \
  --repo bytedd/awesome-agent-tools --path skills/<name>
```
