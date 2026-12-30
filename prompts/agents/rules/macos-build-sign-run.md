# macOS 编译、固定签名与本地重启规则

适用于在本机编译、打包、签名、启动或调试 macOS 应用（Swift/SwiftUI、Tauri、Electron 等）。纯静态检查、单测或 CI 编译不强制启动 App。项目已有 `build.sh` / 构建脚本时优先复用；若脚本行为与本文冲突且影响本次调试（如固定 ad-hoc、只 open 不重启），最小修正脚本或显式按本文执行并说明。

## 1. 固定证书签名，防止 TCC 权限反复弹窗
- 原理：固定证书签名的 Designated Requirement 绑定 `Bundle ID + 证书指纹`，重编译后二进制哈希变化不影响权限；ad-hoc（`codesign --sign -`）绑定二进制 cdhash，一改代码辅助功能/麦克风/语音识别/屏幕录制等权限就需重授。
- **签名身份顺序**：项目显式指定（配置或环境变量）→ `Apple Development` → 本机固定证书 `WeSnap Dev` → 钥匙串中其他有效 codesigning 证书。用 `security find-identity -v -p codesigning` 查询实际可用身份。
- **禁止静默退回 ad-hoc**：找不到稳定身份或签名失败（如沙箱拦钥匙串访问）时，先说明原因并请求提权/解锁钥匙串；未经用户明确同意，绝不退回 `codesign --sign -`，也不把已有 ad-hoc 签名的包直接交付权限调试。
- 本地权限调试慎用 `--options runtime`（hardened runtime）：缺少对应音频等 entitlements 时可能抑制麦克风等权限授予；确需 hardened runtime 或发布构建时配齐 entitlements。
- 含嵌套可执行（helper、framework、XPC 等）时需确保嵌套部分也以同一身份签名（内到外或脚本封装处理），签完执行 `codesign --verify --verbose=2 <App.app>`，必要时用 `codesign -d -r-` 确认 DR 绑定证书。

## 2. 固定 TCC 身份（Bundle ID、路径与启动入口）
- 同一软件的 `CFBundleIdentifier` 和 `.app` 输出路径保持固定；**不同软件使用各自独立的 Bundle ID**，不要两个软件共用同一个 ID。
- 更新已存在的 `.app` 时保持目录路径不变、替换二进制与资源后重新签名（必要时先清旧 `_CodeSignature`）。
- 调试一律运行已签名的 `.app`（`open <绝对路径.app>` 或直接执行其 `Contents/MacOS/<可执行名>`），不要直接运行未打包的 `.build/debug/<bin>` 等裸二进制——它会形成另一套临时 TCC 身份导致额外弹窗。

## 3. 编译后默认退出旧实例、启动新版
- 任务包含“编译并运行/重启/看效果”或需要启动新构建验收时：**默认先退出旧实例再启动新包**。只执行 `open <App>` 对已运行应用通常只会把旧窗口置前，进程并未重启。
- 操作步骤：
  1. 按目标 `.app` 的 Bundle ID 或可执行文件绝对路径精确找到属于本次目标的旧进程（禁止宽泛 `pkill -f <通用名>` 误杀同名工具或其他软件）。
  2. 优先优雅退出（`osascript -e 'quit app id "<bundleId>"'` 或向目标 PID 发 `TERM`），轮询等待最多 5 秒；仍未退出再 `kill <PID>`；强杀后仍存活或涉及可能有未保存数据的非本次启动实例时停下告知，不乱用 `kill -9` 强杀无关进程。
  3. 确认旧进程退出后再 `open <新 .app 绝对路径>`（或后台启动方式按项目要求，如需带参用 `open ... --args` 或直接运行 bundle 内二进制）。
- 例外：纯编译检查/测试不启动 App；App 自带单实例锁需启动前检查；仅修改了 MCP stdio 服务端、后台 daemon 或 helper 时，旧子进程不一定随主 App 重启更新——按项目机制重载插件或说明需重启宿主，**不擅自杀掉 DSH、ChatGPT 等宿主进程**。

## 4. 构建缓存与验证边界
- Rust/Cargo 等重型构建在同一项目固定复用一个 target 目录（遵循项目 `.cargo/config.toml` 或既有约定），不按会话/任务另建随机 `--target-dir` 造成整套重复编译；外部环境变量污染时构建前纠正或 `unset CARGO_TARGET_DIR`（仅针对该构建子进程）。
- 共享构建缓存默认保留，不在单次任务结束随手 `cargo clean` 或删整个缓存目录。
- 验证汇报区分：编译通过、`codesign --verify` 通过、App 进程已重启为新包、真实权限/原生交互已验证；未实际重启运行不得声称“已运行新版”。
