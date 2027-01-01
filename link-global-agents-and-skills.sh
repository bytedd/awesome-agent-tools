#!/usr/bin/env bash
#
# 将当前仓库的全局 AGENTS.md 与各技能目录软链接到 DSH 与 ChatGPT（Codex）的默认目录。
# 两个宿主共用 ~/.agents/rules，按文件链接规则，兼容已有的整目录软链接。
# 真实文件只保留在当前仓库；重复执行结果一致（幂等）。
#
# 用法：
#   ./link-global-agents-and-skills.sh [--dry-run]
#
# 默认目标目录（尊重 DSH_HOME / CODEX_HOME 环境变量）：
#   DSH:     ${DSH_HOME:-$HOME/.dsh}/AGENTS.md      与  ${DSH_HOME:-$HOME/.dsh}/skills/<技能名>
#   ChatGPT: ${CODEX_HOME:-$HOME/.codex}/AGENTS.md  与  ${CODEX_HOME:-$HOME/.codex}/skills/<技能名>

set -euo pipefail

DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    -n|--dry-run) DRY_RUN=1 ;;
    -h|--help)
      sed -n '2,15p' "$0"
      exit 0
      ;;
    *)
      echo "未知参数: ${arg}（支持 --dry-run / -h）" >&2
      exit 1
      ;;
  esac
done

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
AGENTS_SRC="$ROOT_DIR/prompts/agents/AGENTS.md"
RULES_SRC_DIR="$ROOT_DIR/prompts/agents/rules"
RULES_DST="$HOME/.agents/rules"
SKILLS_SRC_DIR="$ROOT_DIR/skills"

DSH_TARGET_HOME="${DSH_HOME:-$HOME/.dsh}"
CODEX_TARGET_HOME="${CODEX_HOME:-$HOME/.codex}"

if [ ! -f "$AGENTS_SRC" ]; then
  echo "错误：找不到全局 AGENTS.md 源文件: $AGENTS_SRC" >&2
  exit 1
fi
if [ ! -d "$RULES_SRC_DIR" ]; then
  echo "错误：找不到共享规则源目录: $RULES_SRC_DIR" >&2
  exit 1
fi
if [ ! -d "$SKILLS_SRC_DIR" ]; then
  echo "错误：找不到 skills 源目录: $SKILLS_SRC_DIR" >&2
  exit 1
fi

BACKUP_DIR=""
COUNT_NEW=0
COUNT_RELINK=0
COUNT_UNCHANGED=0
COUNT_SKIP=0
CONFLICTS=0

run_cmd() {
  if [ "$DRY_RUN" -eq 1 ]; then
    printf "  [dry-run] %s\n" "$*"
  else
    "$@"
  fi
}

# 用「同目录临时软链接 + mv 原子替换」覆盖目标软链接
atomic_symlink() {
  local src="$1" dst="$2"
  local dir base tmp
  dir="$(dirname "$dst")"
  base="$(basename "$dst")"
  tmp="$dir/.$base.lnk.$$.$RANDOM"
  # 目标若是指向目录的软链接，避免 mv 把临时链接移入旧目录。
  local mv_flags="-fT"
  case "$OSTYPE" in
    darwin*|*bsd*) mv_flags="-fh" ;;
  esac
  run_cmd ln -s "$src" "$tmp"
  run_cmd mv "$mv_flags" "$tmp" "$dst"
}

# kind=agents: 同名普通文件先备份再替换
# kind=skill/rules:  同名真实目录/文件不删除，跳过并计入冲突
link_item() {
  local kind="$1" src="$2" dst="$3" label="$4"
  if [ -L "$dst" ]; then
    if [ "$dst" -ef "$src" ]; then
      echo "[一致] $label -> $dst"
      COUNT_UNCHANGED=$((COUNT_UNCHANGED + 1))
      return 0
    fi
    echo "[改指] ${label}: ${dst}（原指向 $(readlink "$dst")）"
    atomic_symlink "$src" "$dst"
    COUNT_RELINK=$((COUNT_RELINK + 1))
    return 0
  fi

  if [ -e "$dst" ]; then
    if [ "$kind" = "agents" ]; then
      if [ -z "$BACKUP_DIR" ] && [ "$DRY_RUN" -eq 0 ]; then
        BACKUP_DIR="$(mktemp -d /tmp/agents-link-backup.XXXXXX)"
      fi
      local bak_target="${BACKUP_DIR:-/tmp/<dry-run-backup>}/$label"
      echo "[备份并替换] $label 原为普通文件 -> 备份到 ${bak_target}，再链接到 $src"
      run_cmd mkdir -p "$BACKUP_DIR"
      run_cmd cp -p "$dst" "$bak_target"
      atomic_symlink "$src" "$dst"
      COUNT_RELINK=$((COUNT_RELINK + 1))
    else
      echo "[冲突跳过] $label: $dst 是真实目录/文件（非软链接），为避免删数据未覆盖，请手动处理后重跑。" >&2
      CONFLICTS=$((CONFLICTS + 1))
    fi
    return 0
  fi

  echo "[新建链接] $label: $dst -> $src"
  run_cmd ln -s "$src" "$dst"
  COUNT_NEW=$((COUNT_NEW + 1))
}

link_rule() {
  local src="$1" dst="$2" label="$3" before="$CONFLICTS"
  link_item "rules" "$src" "$dst" "$label"
  if [ "$DRY_RUN" -eq 0 ] && [ "$CONFLICTS" -eq "$before" ] &&
     { [ ! -L "$dst" ] || [ ! "$dst" -ef "$src" ]; }; then
    echo "校验失败：$dst 未指向 $src" >&2
    exit 1
  fi
}

link_shared_rules() {
  local dir src name
  # 已有整目录软链接时只处理链接本身，不能向它指向的目录写入。
  if [ -L "$RULES_DST" ]; then
    link_rule "$RULES_SRC_DIR" "$RULES_DST" "共享规则目录"
    return 0
  fi

  for dir in "${RULES_DST%/*}" "$RULES_DST"; do
    [ -d "$dir" ] && continue
    if [ -e "$dir" ] || [ -L "$dir" ]; then
      echo "[冲突跳过] $dir 不是可用目录，无法链接共享规则。" >&2
      CONFLICTS=$((CONFLICTS + 1))
      return 0
    fi
  done
  if [ ! -d "$RULES_DST" ]; then
    run_cmd mkdir -p "$RULES_DST"
  fi

  for src in "$RULES_SRC_DIR"/*; do
    [ -f "$src" ] || continue
    name="${src##*/}"
    link_rule "$src" "$RULES_DST/$name" "rule:$name"
  done
}

process_target() {
  local agent_label="$1" home_dir="$2"
  echo ""
  echo "=== ${agent_label}（${home_dir}）==="

  if [ ! -d "$home_dir" ]; then
    echo "[跳过] 配置主目录 $home_dir 不存在（视为未安装），不自动创建整个主目录。"
    COUNT_SKIP=$((COUNT_SKIP + 2))
    return 0
  fi

  link_item "agents" "$AGENTS_SRC" "$home_dir/AGENTS.md" "$agent_label-AGENTS.md"

  local skills_dst="$home_dir/skills"
  if [ -e "$skills_dst" ] && [ ! -d "$skills_dst" ]; then
    echo "[错误] $skills_dst 存在但不是目录，跳过该目标的技能链接。" >&2
    CONFLICTS=$((CONFLICTS + 1))
    return 0
  fi
  if [ ! -d "$skills_dst" ]; then
    echo "[创建目录] $skills_dst"
    run_cmd mkdir -p "$skills_dst"
  fi

  local skill_src name
  shopt -s nullglob
  for skill_src in "$SKILLS_SRC_DIR"/*; do
    [ -d "$skill_src" ] || continue
    name="$(basename "$skill_src")"
    case "$name" in
      .*) continue ;;
    esac
    if [ ! -f "$skill_src/SKILL.md" ]; then
      echo "[警告跳过] $skill_src 下没有 SKILL.md，不视为技能目录。" >&2
      continue
    fi
    link_item "skill" "$skill_src" "$skills_dst/$name" "skill:$name"
  done
  shopt -u nullglob
}

if [ -d "$DSH_TARGET_HOME" ] || [ -d "$CODEX_TARGET_HOME" ]; then
  link_shared_rules
fi
process_target "DSH" "$DSH_TARGET_HOME"
process_target "ChatGPT" "$CODEX_TARGET_HOME"

# 最终校验（非 dry-run 时检查已处理的 AGENTS.md 软链接有效且内容一致）
if [ "$DRY_RUN" -eq 0 ]; then
  for home_dir in "$DSH_TARGET_HOME" "$CODEX_TARGET_HOME"; do
    if [ -d "$home_dir" ] && [ -L "$home_dir/AGENTS.md" ]; then
      if [ ! -f "$home_dir/AGENTS.md" ] || ! cmp -s "$AGENTS_SRC" "$home_dir/AGENTS.md"; then
        echo "校验失败：$home_dir/AGENTS.md 链接目标不可读或内容不一致" >&2
        exit 1
      fi
    fi
  done
fi

echo ""
MODE_NOTE=""
if [ "$DRY_RUN" -eq 1 ]; then MODE_NOTE="（--dry-run 未落盘）"; fi
echo "完成${MODE_NOTE}: 新建 ${COUNT_NEW}，改指/备份替换 ${COUNT_RELINK}，已一致 ${COUNT_UNCHANGED}，跳过 ${COUNT_SKIP}，冲突 ${CONFLICTS}。"
if [ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR" ]; then
  echo "原普通文件备份目录：$BACKUP_DIR"
fi
if [ "$CONFLICTS" -gt 0 ]; then
  exit 2
fi
exit 0
