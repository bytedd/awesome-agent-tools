# awesome-agent-tools

个人自用的 Agent 扩展集合：各类 Agent（Codex / Claude Code 等）的 Skill、MCP Tool、全局提示词等。

## 目录结构

```
skills/   # Agent Skills，每个子目录一个 skill，入口为 SKILL.md
mcp/      # MCP Tools（规划中）
prompts/  # 各 Agent 的全局提示词（AGENTS.md）快照，按 Agent 分目录
```

## 收录内容

| 名称 | 类型 | 说明 |
| --- | --- | --- |
| [tech-guide-html](skills/tech-guide-html) | Skill | 从程序员视角生成单文件、带内联 SVG 架构配图的可视化 HTML 技术教程，并附最小化可运行 Demo |
| [deepseek-harness](prompts/deepseek-harness) | 全局提示词 | DeepSeek Harness 全局 `AGENTS.md` 快照（源：`~/.dsh/AGENTS.md`） |
| [chatgpt](prompts/chatgpt) | 全局提示词 | ChatGPT（Codex 桌面端）全局 `AGENTS.md` 快照（源：`~/.codex/AGENTS.md`） |

## 目录约定

每个 skill / mcp 目录自包含，便于单独安装和阅读：

- `SKILL.md`（或工具入口）：Agent 实际读取的指令
- `README.md`：面向人的介绍，含图示与使用示例
- `assets/*.svg`：README 引用的图示，仓库内联、零外部依赖
- `prompts/<agent>/AGENTS.md`：对应 Agent 全局提示词的原样快照，源路径与同步方式见 [prompts/README.md](prompts/README.md)

## 安装

单个 skill 可直接复制到 Agent 的 skills 目录：

```bash
# Codex
cp -R skills/tech-guide-html ~/.codex/skills/

# Claude Code / 通用 agents 目录
cp -R skills/tech-guide-html ~/.claude/skills/
cp -R skills/tech-guide-html ~/.agents/skills/
```

也可以用 Codex 自带的 skill-installer 从 GitHub 安装：

```bash
python3 ~/.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py \
  --repo bytedd/awesome-agent-tools --path skills/tech-guide-html
```
