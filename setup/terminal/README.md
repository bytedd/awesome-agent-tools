# Mac 终端与 Shell 环境（Warp + zsh）

**核心方案**：终端使用 **Warp**，默认 Shell 保持 macOS 自带的 **zsh**，配置统一收口在 `~/.zprofile` 与 `~/.zshrc`。

## 1. 原理解析

| 机制 / 文件 | 作用与原理 |
| --- | --- |
| **Warp + zsh** | Warp 启动时默认拉起系统登录 Shell（`/bin/zsh`），自动继承本地 PATH 与环境变量，无需维护独立的一套 Shell 配置。 |
| `~/.zprofile` | **登录 Shell 启动时加载一次**，适合放基础 `PATH` 注入（如 Homebrew 的 `brew shellenv`、`~/.local/bin`）。 |
| `~/.zshrc` | **每次打开交互式终端标签页都会加载**，适合放环境变量开关（如 `PIP_REQUIRE_VIRTUALENV=true`、`UV_PYTHON_PREFERENCE=only-managed`）、别名和补全。 |
| `~/.warp/tab_configs/*.toml` | **Warp Tab 模板**：新建标签页时直接从 `+` 菜单一键启动预设工作目录与命令（如自动 `ssh vps`）。 |

## 2. 安装与确认默认 Shell

```bash
# 安装 Warp 终端
brew install --cask warp

# 确认当前默认 Shell（非 /bin/zsh 时切换）
echo "$SHELL" && ([ "$SHELL" = "/bin/zsh" ] || chsh -s /bin/zsh)
```

## 3. Warp Tab 配置（VPS）

配置保存在 [warp-tab-configs/vps.toml](warp-tab-configs/vps.toml)，新建 `VPS` 标签页时自动执行 `ssh vps`（依赖 `~/.ssh/config` 中的 `Host vps` 别名，仓库内不含 IP 或密钥等敏感信息）。

新机装机时用软链接同步到 Warp 目录：

```bash
mkdir -p "$HOME/.warp/tab_configs" && ln -sf /Users/pony/work/soft/awesome-agent-tools/setup/terminal/warp-tab-configs/vps.toml "$HOME/.warp/tab_configs/vps.toml"
```

## 4. 常用自检

```bash
# 检查 PATH 优先级与防污染开关是否生效
echo "$PATH" | tr ':' '\n' && echo "---" && env | grep -E "SHELL|PIP_REQUIRE_VIRTUALENV|UV_PYTHON_PREFERENCE"
```
