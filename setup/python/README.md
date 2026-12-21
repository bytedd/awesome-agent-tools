# Mac Python 环境（uv + AI Agent）

**三条原则**：不碰系统 `/usr/bin/python3` 和 Homebrew Python；只用 `uv` 管版本、项目 `.venv` 和全局工具；所有文件收口在 `~/.local/share/uv/`、`~/.cache/uv/` 与项目 `.venv/`，删项目即零残留。

## 1. 原理解析

| 机制 | 作用与原理 |
| --- | --- |
| **单一工具 `uv` 收口** | 替代 `pyenv + pip + venv + pipx`，纯二进制无 shell shim；解释器集中在 `~/.local/share/uv/python/`，包缓存硬链接复用，删项目即彻底清理。 |
| **Agent 扫描 + 幂等追加** | 脚本先扫描已知 Agent 目录及 `$HOME/.*` 下的规则文件，手动勾选后用 `grep -q` 判重、`>>` 追加到末尾，不覆盖原有配置。 |
| `PIP_REQUIRE_VIRTUALENV=true` | `pip` 官方内置开关：未激活虚拟环境时直接拦截全局 `pip install`；项目 `.venv` 与 `uv` 不受影响，临时放行加 `PIP_REQUIRE_VIRTUALENV=false` 前缀。 |
| `UV_PYTHON_PREFERENCE=only-managed` | `uv` 官方环境变量：忽略 Homebrew / 系统 Python，只用 `~/.local/share/uv/python/` 托管版本，避免 `brew upgrade` 冲坏 `.venv` 软链。 |

## 2. 新机安装与高频命令

```bash
# 安装 uv 并拉取常用版本
curl -LsSf https://astral.sh/uv/install.sh | sh && export PATH="$HOME/.local/bin:$PATH" && uv python install 3.12 3.14

# 项目隔离（无需手动 activate）
uv init --python 3.12 && uv add requests && uv run python main.py

# 单文件脚本 / 全局 CLI 工具（独立沙箱）
uv run --with requests script.py
uv tool install ruff && uvx cowsay -t "clean"
```

## 3. 配置 AI Agent 强制使用 `uv`

运行交互式脚本——会先扫描本机所有 Agent 目录并编号展示（含配置状态），手动勾选后幂等追加中文规则，并可选开启 `~/.zshrc` 防污染开关：

```bash
bash /Users/pony/work/soft/awesome-agent-tools/setup/python/setup-uv-for-agents.sh
```

> Cursor / Windsurf 等桌面 IDE 直接把 [setup-uv-for-agents.sh](setup-uv-for-agents.sh) 里的中文规范粘贴到 `Settings - Rules - User Rules`。

<details>
<summary>旧机排查与清理官网 .pkg Python（按需展开）</summary>

**1. 检查哪些项目或进程依赖官网 `Python.framework`：**

```bash
echo "=== 虚拟环境 ===" && (find "$HOME" -maxdepth 8 \( -path "$HOME/Library" -o -path "$HOME/Pictures" -o -path "$HOME/Movies" -o -path "$HOME/Music" -o -name "node_modules" -o -name ".git" \) -prune -o -name "pyvenv.cfg" -exec grep -l "Python.framework" {} + 2>/dev/null | grep . || echo "无") && echo "=== 进程/定时任务 ===" && ( (ps aux | grep -i "Python.framework" | grep -v grep; grep -rnE "Python\.framework|/usr/local/bin/python3" "$HOME/Library/LaunchAgents" /Library/LaunchAgents /Library/LaunchDaemons 2>/dev/null; crontab -l 2>/dev/null | grep -i python) | grep . || echo "无")
```

**2. 迁移旧项目 `.venv` 到 `uv` 托管版本（替换路径与版本号）：**

```bash
export PATH="$HOME/.local/bin:$PATH" && cd /abs/path/to/project && uv pip freeze --python .venv/bin/python > /tmp/venv-freeze.txt && rm -rf .venv && uv venv --python 3.14 --python-preference only-managed && ( [ -f uv.lock ] && uv sync --python-preference only-managed || ( [ -s /tmp/venv-freeze.txt ] && uv pip install -r /tmp/venv-freeze.txt || true ) ) && rm -f /tmp/venv-freeze.txt && cat .venv/pyvenv.cfg
```

**3. 卸载官网 `.pkg` Python 及全局/个人包残留（替换版本号）：**

```bash
sudo sh -c 'rm -rf "/Library/Frameworks/Python.framework" "/Applications/Python 3.14" && for l in /usr/local/bin/*; do if [ -L "$l" ] && readlink "$l" | grep -q "Python.framework"; then rm -v "$l"; fi; done' && rm -rf "$HOME/Library/Python/3.14" "$HOME/Library/Caches/pip" && sed -i '.bak' '/Python\.framework/d' "$HOME/.zprofile"
```

</details>
