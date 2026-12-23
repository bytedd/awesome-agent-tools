# Mac Node.js 环境（独立版 pnpm）

**三条原则**：不用 `brew install node`、官网 `.pkg` 或传统 `nvm`；只装独立版 `pnpm` 统一管 Node 版本（`pnpm runtime`）、项目依赖与全局工具；所有文件收口在 `~/Library/pnpm/`，删项目即零残留。

## 1. 原理解析

| 机制 | 作用与原理 |
| --- | --- |
| **独立版 `pnpm` + `pnpm runtime`** | pnpm 官方推荐的独立二进制安装方式，无需预装 Node；Node 版本、全局 CLI 与缓存全部收口在 `~/Library/pnpm/`，不受 `brew upgrade` 干扰。 |
| **内容寻址硬链接仓库** | 依赖统一存放在 `~/Library/pnpm/store`，各项目 `node_modules` 通过硬链接复用，既不重复占磁盘，也杜绝 `npm` 扁平化带来的幽灵依赖。 |
| **`pnpm dlx` 临时运行** | 类似 Python 的 `uvx`，运行脚手架或一次性工具用完即走，避免乱装全局包。 |

## 2. 新机安装与高频命令

```bash
# 安装独立版 pnpm 并托管 Node LTS
curl -fsSL https://get.pnpm.io/install.sh | sh - && export PNPM_HOME="$HOME/Library/pnpm" && export PATH="$PNPM_HOME:$PATH" && pnpm runtime set node lts -g && node -v && pnpm -v

# 项目依赖管理
pnpm install && pnpm add axios && pnpm run dev

# 全局 CLI 工具 / 临时免安装运行
pnpm add -g <工具名>
pnpm dlx create-vite@latest
```

<details>
<summary>旧机从 Homebrew node 平滑迁移（按需展开）</summary>

**1. 排查现有 `node` / `npm` 来源与全局包：**

```bash
which -a node npm pnpm && npm list -g --depth=0
```

**2. 安装独立版 `pnpm`、托管 Node LTS，并迁移需要的全局 CLI（按需替换包名）：**

```bash
curl -fsSL https://get.pnpm.io/install.sh | sh - && export PNPM_HOME="$HOME/Library/pnpm" && export PATH="$PNPM_HOME:$PATH" && pnpm runtime set node lts -g && pnpm add -g @colbymchenry/codegraph @larksuite/cli && which node pnpm
```

**3. 确认 `which node pnpm` 已指向 `~/Library/pnpm/` 后，卸载旧 Homebrew `node` 与残留：**

```bash
/opt/homebrew/bin/npm uninstall -g @colbymchenry/codegraph @larksuite/cli pnpm && brew uninstall node && rm -rf "$HOME/.npm" && echo "清理完成，新开终端生效"
```

</details>
