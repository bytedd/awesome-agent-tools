# prompts

各 Agent 的**全局提示词**（宿主级 `AGENTS.md`）快照，按 Agent 分目录存放。

约定：目录内只放该 Agent 生效的 `AGENTS.md` 原样副本，不在仓库里改写内容、不加额外包装文件，方便直接拷回宿主。

| Agent | 目录 | 宿主生效路径 | 快照日期 |
| --- | --- | --- | --- |
| DeepSeek Harness | [`deepseek-harness/`](deepseek-harness) | `~/.dsh/AGENTS.md` | 2026-12-06 |
| ChatGPT（Codex 桌面端） | [`chatgpt/`](chatgpt) | `~/.codex/AGENTS.md` | 2026-12-06 |

## 使用

```bash
# 覆盖宿主生效文件前先备份
cp ~/.dsh/AGENTS.md /tmp/dsh-AGENTS.md.bak && cp prompts/deepseek-harness/AGENTS.md ~/.dsh/AGENTS.md
cp ~/.codex/AGENTS.md /tmp/codex-AGENTS.md.bak && cp prompts/chatgpt/AGENTS.md ~/.codex/AGENTS.md
```

## 维护

- 先改宿主文件再同步快照，或改完快照后同步回宿主，两边保持逐字一致。
- 检查是否漂移：

  ```bash
  md5 -q prompts/*/AGENTS.md ~/.dsh/AGENTS.md ~/.codex/AGENTS.md
  ```

- 已知情况：`deepseek-harness/AGENTS.md` 源文件里**串接了两版规范**（第 1–43 行一版，第 44–89 行另一版，且第二个标题前有多余缩进），快照按原样保留，未做去重；如需整理请先确认保留哪一版。
