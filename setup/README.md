# setup（Mac 装机与开发环境配置）

按开发环境分子目录存放，每个子目录自包含对应环境的**原理解析、具体操作步骤与自动化脚本**。

## 环境清单

| 环境 | 状态 | 目录 | 核心方案 |
| --- | --- | --- | --- |
| Python | 已完成 | [python/](python) | 用 `uv` 统一管版本/虚拟环境/全局工具 + AI Agent 全局规范 + `pip` 物理锁 |
| Go | 待补充 | — | — |
| Node.js | 已完成 | [node/](node) | 独立版 `pnpm` 统一管 Node 版本（`pnpm runtime`）、硬链接包缓存与全局 CLI |
| 终端 / Shell | 已完成 | [terminal/](terminal) | Warp 作为默认终端 + zsh 作为默认 Shell（`~/.zprofile` 与 `~/.zshrc` 分工） |
