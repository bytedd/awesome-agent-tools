# tech-guide-html

> 从程序员视角，为不熟悉的技术、工具、框架或协议生成一份**单文件、离线可开**的 HTML 技术教程，并额外附一个**最小化、完整可运行**的 Demo。

核心目标：**先理解原理 → 再掌握工程用法 → 最后通过最小 Demo 实际跑通。**

| 特性 | 说明 |
| --- | --- |
| 产出形态 | 单个 `.html` 文件，浏览器直接打开，无需构建、无需联网 |
| 配图 | 原生内联 `<svg>`，不使用任何外部图片或第三方 CDN |
| 风格 | GitHub 浅色主题（`#f6f8fa` 背景 / `#0d1117` 代码块），带目录导航与折叠区 |
| 实战 | 每个教程都附一个可复制运行的最小 Demo，含验证命令与预期输出 |

## 工作流

![工作流：触发场景 → 执行步骤 → 产出物](assets/workflow.svg)

1. **明确目标技术与读者基线**：默认读者是有经验的软件工程师，跳过历史沿革与营销话术，直接用工程心智模型和类比切入。
2. **按 6 大核心模块组织内容**：原理、上手、概念、配置解剖、避坑、Demo（见下图）。
3. **输出为单文件 HTML**：全部内容写进一个 `html` 代码块，提示用户保存为 `<技术名>-guide.html` 后用浏览器打开。

## 内容结构

![内容结构：6 大核心模块与最小化实战 Demo](assets/modules.svg)

第 6 项是硬性要求：Demo 必须**完整可运行**（含全部代码、配置、目录结构、启动命令），并给出明确的验证命令与预期输出 —— 只跑起来不算完成。

## 触发方式

对 Agent 说下面这类话即可触发：

- 「给我一个 Docker 技术教程」
- 「讲讲 OpenTelemetry 怎么用」
- 「给我生成一个 K8s 教程方案」
- 「帮我快速搞懂 Redis，要架构图 + 逐行配置解剖 + 避坑指南」

## 产出物

| 产出 | 内容 |
| --- | --- |
| `<技术名>-guide.html` | 6 大模块的完整教程：内联 CSS、内联 SVG 架构图、逐行注释的生产级配置示例、避坑清单 |
| 最小化 Demo | 目标说明、技术链路图、完整文件树、全部代码、运行步骤、效果验证、核心逻辑解释、1~2 个延伸实验 |

## 安装

```bash
# 方式一：直接复制到 Agent 的 skills 目录
cp -R skills/tech-guide-html ~/.codex/skills/      # Codex
cp -R skills/tech-guide-html ~/.claude/skills/     # Claude Code
cp -R skills/tech-guide-html ~/.agents/skills/     # 通用 agents 目录

# 方式二：用 Codex 自带的 skill-installer 从 GitHub 安装
python3 ~/.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py \
  --repo bytedd/awesome-agent-tools --path skills/tech-guide-html
```

安装后在下一轮对话即可生效。

## 目录结构

```
skills/tech-guide-html/
├── SKILL.md          # skill 本体，Agent 实际读取的指令
├── README.md         # 本文档
└── assets/
    ├── workflow.svg  # 工作流图：触发 → 执行 → 产出
    └── modules.svg   # 内容结构图：6 大模块 + Demo
```

## 设计约束

- **零外部依赖**：教程本身禁止引入外部 CSS、JS 或远程图片；Demo 可以使用所讲技术必需的依赖，但必须列出安装方式。
- **内容准确**：涉及版本、命令、配置项和 API 时以当前官方文档为准，避免已废弃写法；不得编造运行结果。
- **内容分层**：原理讲解、生产级工程示例、最小化实战 Demo 三者明确区分，不混杂不重复。
- **贴合技术栈**：用户指定语言或生态（Go、Python、Docker…）时，类比与代码示例优先贴合该技术栈。
