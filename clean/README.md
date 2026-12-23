# clean（Mac 开发工具大缓存记录与清理）

按开发工具分子目录存放，记录电脑上容易产生大体积缓存的工具路径、**缓存收敛配置（如全局统一目录）与一键清理命令**。

## 工具清单

| 工具 | 状态 | 目录 | 主要缓存路径 |
| --- | --- | --- | --- |
| Cargo（Rust） | 已完成 | [cargo/](cargo) | `~/.cache/target`、`~/.cargo/registry`、`~/.cargo/git` |

## 快速巡检

一键查看已收录工具的当前磁盘占用：

```bash
du -sh "$HOME/.cache/target" "$HOME/.cargo/registry" "$HOME/.cargo/git" "$HOME/.rustup/toolchains" 2>/dev/null
```
