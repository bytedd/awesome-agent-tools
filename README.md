# awesome-agent-tools

个人自用的 Agent 扩展集合：各类 Agent（Codex / Claude Code 等）的 Skill、MCP Tool 等。

## 目录结构

```
skills/   # Agent Skills，每个子目录一个 skill，入口为 SKILL.md
mcp/      # MCP Tools（规划中）
```

## 收录内容

| 名称 | 类型 | 说明 |
| --- | --- | --- |
| [tech-guide-html](skills/tech-guide-html) | Skill | 从程序员视角生成单文件、带内联 SVG 架构配图的可视化 HTML 技术教程，并附最小化可运行 Demo |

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
