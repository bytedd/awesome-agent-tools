# Cargo（Rust）缓存收敛与清理

**核心思路**：通过全局配置把所有 Rust 项目的 `target/` 编译产物统一收口到 `~/.cache/target`，既能跨项目复用依赖构建缓存、避免各个代码仓库散落数十 GB 的 `target/`，也让磁盘清理只需针对固定目录执行。

## 1. 大缓存来源与路径

| 路径 | 内容说明 | 常见占用 | 能否安全清理 |
| --- | --- | --- | --- |
| `~/.cache/target` | 全局统一存放的 Rust 编译产物（配置全局 `target-dir` 后生效） | 数 GB ~ 数十 GB | 可直接清空，下次编译按需重建 |
| `~/.cargo/registry` | 已下载的 crate 压缩包（`cache/`）、解压源码（`src/`）与索引（`index/`） | 数百 MB ~ 数 GB | 可清理 `cache/` 和 `src/`，下次按需重新下载 |
| `~/.cargo/git` | 通过 Git 拉取的依赖仓库与 checkout 副本（`db/`、`checkouts/`） | 数百 MB ~ 数 GB | 可直接清理，下次按需重新拉取 |
| `~/.rustup/toolchains` | 已安装的各版本 Rust 工具链（含 `stable` / `nightly` / 历史版本） | 每个工具链约 1~2 GB | 卸载不再使用的旧版本即可 |

## 2. 将编译产物设为全局目录（`~/.cache/target`）

将编译产物统一收口到 `~/.cache/target` 有两种方式，**推荐方式一**（对终端、VS Code / Cursor / Zed 中的 `rust-analyzer` 及脚本统一生效）。

### 方式一（推荐）：写入 `~/.cargo/config.toml`

> 注意：Cargo 解析 `config.toml` 时**不会自动展开 `~`**，因此 `target-dir` 必须写成绝对路径（下面的命令会自动展开 `$HOME`）。若 `~/.cargo/config.toml` 中已存在 `[build]` 段，请手动把 `target-dir = "/Users/<用户名>/.cache/target"` 加到已有的 `[build]` 下，避免出现重复的 `[build]` 表头。

```bash
mkdir -p "$HOME/.cargo" "$HOME/.cache/target" && grep -q 'target-dir' "$HOME/.cargo/config.toml" 2>/dev/null || printf '\n[build]\ntarget-dir = "%s/.cache/target"\n' "$HOME" >> "$HOME/.cargo/config.toml" && cat "$HOME/.cargo/config.toml"
```

### 方式二：通过环境变量 `CARGO_TARGET_DIR` 配置

环境变量优先级高于 `~/.cargo/config.toml`，但在部分 GUI / IDE 进程中可能未加载 `~/.zshrc`：

```bash
mkdir -p "$HOME/.cache/target" && grep -q 'CARGO_TARGET_DIR' "$HOME/.zshrc" 2>/dev/null || printf '\nexport CARGO_TARGET_DIR="$HOME/.cache/target"\n' >> "$HOME/.zshrc" && source "$HOME/.zshrc" && echo "$CARGO_TARGET_DIR"
```

### 验证配置是否生效

```bash
cargo config get build.target-dir 2>/dev/null || cat "$HOME/.cargo/config.toml"
```

## 3. 查看占用与清理命令

### 查看当前磁盘占用

```bash
du -sh "$HOME/.cache/target" "$HOME/.cargo/registry" "$HOME/.cargo/git" "$HOME/.rustup/toolchains" 2>/dev/null
```

### 彻底清理全局编译产物（`~/.cache/target`）

最直接、释放空间最大的操作（清理前建议先关闭正在打开 Rust 项目的 IDE，避免 `rust-analyzer` 后台立即重新全量编译）：

```bash
rm -rf "$HOME/.cache/target" && mkdir -p "$HOME/.cache/target" && echo "已清理 $HOME/.cache/target"
```

### 清理 Cargo 下载缓存（`registry` 与 `git`）

```bash
rm -rf "$HOME/.cargo/registry/cache" "$HOME/.cargo/registry/src" "$HOME/.cargo/git/checkouts" "$HOME/.cargo/git/db" && echo "已清理 Cargo registry 与 git 缓存"
```

### 精细清理与工具链清理（按需选用）

- **按天清理旧编译产物（`cargo-sweep`）**：只删除超过 30 天未访问的构建缓存，保留近期活跃项目缓存：

```bash
cargo install cargo-sweep && cargo sweep --time 30 "$HOME/.cache/target"
```

- **一键分析并清理 Cargo 全局缓存（`cargo-cache`）**：

```bash
cargo install cargo-cache && cargo cache -a
```

- **查看并卸载不再使用的旧版 Rust 工具链**：

```bash
rustup toolchain list
```

卸载指定旧版本时执行（将 `<toolchain>` 替换为上面列出的名称）：

```bash
rustup toolchain uninstall <toolchain>
```
