#!/usr/bin/env bash
# 扫描本机已安装的 AI Agent 目录，交互式手动选择并写入中文 uv 全局规范，
# 同时可选在 ~/.zshrc 中开启 pip 物理锁与 uv 托管 Python 优先开关。
# 兼容 macOS 默认的 bash 3.2。

set -euo pipefail

RULE_MARKER="Python 环境规范（强制）"

RULE_CONTENT=$(cat << 'EOF'

## Python 环境规范（强制）
- 所有 Python 版本管理、虚拟环境创建、依赖安装与脚本运行，一律使用 `uv`。
- 严禁执行全局 `pip install`、`pip3 install`、`python -m venv`，也严禁往 Homebrew 或 macOS 系统自带 Python 里装包。
- 新建项目使用 `uv init`，增删依赖使用 `uv add <包名>` / `uv remove <包名>`，运行代码或测试使用 `uv run <命令>`，临时使用命令行工具优先用 `uvx <工具名>`。
- 独立单文件脚本使用 `uv run --with <包名> script.py` 或 PEP 723 内联依赖（`uv add --script script.py <包名>`）。
EOF
)

# 已知主流 Agent 候选列表：名称|目录|规则文件名
KNOWN_AGENTS=(
  "Codex|$HOME/.codex|AGENTS.md"
  "DeepSeek Harness (DSH)|$HOME/.dsh|AGENTS.md"
  "Gemini CLI|$HOME/.gemini|GEMINI.md"
  "Claude Code|$HOME/.claude|CLAUDE.md"
  "OpenCode|$HOME/.config/opencode|AGENTS.md"
  "Cline|$HOME/.cline|AGENTS.md"
  "Trae|$HOME/.trae|AGENTS.md"
  "Qoder|$HOME/.qoder|AGENTS.md"
)

FOUND_NAMES=()
FOUND_TARGETS=()
FOUND_STATUS=()

is_already_listed() {
  local check_path="$1"
  local existing
  for existing in "${FOUND_TARGETS[@]+"${FOUND_TARGETS[@]}"}"; do
    if [ "$existing" = "$check_path" ]; then
      return 0
    fi
  done
  return 1
}

add_candidate() {
  local name="$1"
  local target_file="$2"
  local status="未配置"

  if is_already_listed "$target_file"; then
    return 0
  fi

  if [ -f "$target_file" ] && grep -q "$RULE_MARKER" "$target_file" 2>/dev/null; then
    status="已配置"
  fi

  FOUND_NAMES+=("$name")
  FOUND_TARGETS+=("$target_file")
  FOUND_STATUS+=("$status")
}

echo "正在扫描本机已安装的 AI Agent 目录..."

# 1. 扫描已知 Agent 目录
for entry in "${KNOWN_AGENTS[@]}"; do
  IFS='|' read -r name dir filename <<< "$entry"
  if [ -d "$dir" ]; then
    add_candidate "$name" "$dir/$filename"
  fi
done

# 2. 补充自动发现：$HOME 下其他隐藏目录里已有的 AGENTS.md / GEMINI.md / CLAUDE.md
while IFS= read -r discovered_file; do
  [ -n "$discovered_file" ] || continue
  parent_dir="$(dirname "$discovered_file")"
  dir_label="$(basename "$parent_dir")"
  add_candidate "自动发现 ($dir_label)" "$discovered_file"
done < <(find "$HOME" -maxdepth 2 \( -name "AGENTS.md" -o -name "GEMINI.md" -o -name "CLAUDE.md" \) -path "$HOME/.*" 2>/dev/null | sort)

echo ""
if [ "${#FOUND_TARGETS[@]}" -eq 0 ]; then
  echo "未扫描到任何本地 Agent 目录（如 ~/.codex、~/.dsh、~/.gemini 等）。"
else
  echo "扫描到以下 ${#FOUND_TARGETS[@]} 个 Agent 全局规则位置："
  echo ""
  idx=1
  for ((i = 0; i < ${#FOUND_TARGETS[@]}; i++)); do
    display_path="${FOUND_TARGETS[$i]/#$HOME/~}"
    printf "  [%d] %-24s %-32s [%s]\n" "$idx" "${FOUND_NAMES[$i]}" "$display_path" "${FOUND_STATUS[$i]}"
    idx=$((idx + 1))
  done
  echo ""
  echo "提示：如需配置 Cursor / Windsurf 等桌面 IDE，请将规范粘贴到 Settings - Rules - User Rules。"
  echo ""
  read -r -p "请输入要写入的编号（空格分隔，如 1 3；输入 all 全选；直接回车或输入 q 跳过）: " selection

  if [ -n "$selection" ] && [ "$selection" != "q" ] && [ "$selection" != "Q" ]; then
    SELECTED_INDICES=()
    if [ "$selection" = "all" ] || [ "$selection" = "ALL" ]; then
      for ((i = 0; i < ${#FOUND_TARGETS[@]}; i++)); do
        SELECTED_INDICES+=("$i")
      done
    else
      for token in $selection; do
        if [[ "$token" =~ ^[0-9]+$ ]] && [ "$token" -ge 1 ] && [ "$token" -le "${#FOUND_TARGETS[@]}" ]; then
          SELECTED_INDICES+=("$((token - 1))")
        else
          echo "忽略无效编号: $token"
        fi
      done
    fi

    for i in "${SELECTED_INDICES[@]+"${SELECTED_INDICES[@]}"}"; do
      target="${FOUND_TARGETS[$i]}"
      if [ -f "$target" ] && grep -q "$RULE_MARKER" "$target" 2>/dev/null; then
        echo "已跳过（已存在该规范）: ${target/#$HOME/~}"
      else
        printf "%s\n" "$RULE_CONTENT" >> "$target"
        echo "已追加规范: ${target/#$HOME/~}"
      fi
    done
  else
    echo "已跳过 Agent 规则写入。"
  fi
fi

echo ""
read -r -p "是否在 ~/.zshrc 中启用防污染开关（PIP_REQUIRE_VIRTUALENV=true 与 UV_PYTHON_PREFERENCE=only-managed）？[Y/n]: " shell_choice
shell_choice="${shell_choice:-Y}"

if [[ "$shell_choice" =~ ^[Yy]$ ]]; then
  touch "$HOME/.zshrc"
  if grep -q "PIP_REQUIRE_VIRTUALENV" "$HOME/.zshrc" 2>/dev/null; then
    echo "已跳过（已存在）: PIP_REQUIRE_VIRTUALENV"
  else
    echo 'export PIP_REQUIRE_VIRTUALENV=true' >> "$HOME/.zshrc"
    echo "已写入 ~/.zshrc: export PIP_REQUIRE_VIRTUALENV=true"
  fi

  if grep -q "UV_PYTHON_PREFERENCE" "$HOME/.zshrc" 2>/dev/null; then
    echo "已跳过（已存在）: UV_PYTHON_PREFERENCE"
  else
    echo 'export UV_PYTHON_PREFERENCE=only-managed' >> "$HOME/.zshrc"
    echo "已写入 ~/.zshrc: export UV_PYTHON_PREFERENCE=only-managed"
  fi
else
  echo "已跳过 ~/.zshrc 配置。"
fi

echo ""
echo "全部处理完成。新开一个终端窗口并重启对应 AI 工具即可生效。"
