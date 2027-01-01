# macOS 编译、固定签名与本地重启规则

适用于在本机编译、打包、签名、启动或调试 macOS 应用（Swift/SwiftUI、Tauri、Electron 等）。纯静态检查、单测或 CI 编译不强制启动 App。项目已有 `build.sh` / 构建脚本时优先复用；若脚本行为与本文冲突且影响本次调试（如固定 ad-hoc、只 open 不重启），最小修正脚本或显式按本文执行并说明。

## 1. 保持签名身份稳定，减少 TCC 重复授权
- 本地权限调试时保持新旧构建的指定要求（Designated Requirement，DR）兼容。签名方式会影响 DR，ad-hoc 构建的代码变化可能触发重新授权。必要时对比两版的 `codesign -d -r- <App.app>` 输出，参考 [Apple TN3127](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements/)。
- 先遵循项目明确指定的签名身份。未指定时，优先沿用该应用已有的可用开发身份，再考虑对应团队的 `Apple Development` 或本机指定的固定开发证书（如 `WeSnap Dev`）。用 `security find-identity -v -p codesigning` 核实可用身份，归属不明时先确认，禁止随意选用其他证书。
- **禁止静默退回 ad-hoc**：找不到稳定身份或签名失败（如沙箱拦钥匙串访问）时，先说明原因并请求提权/解锁钥匙串；未经用户明确同意，绝不退回 `codesign --sign -`，也不把已有 ad-hoc 签名的包直接交付权限调试。
- 本地权限调试慎用 `--options runtime`（hardened runtime）：缺少对应音频等 entitlements 时可能抑制麦克风等权限授予；确需 hardened runtime 或发布构建时配齐 entitlements。
- 含嵌套可执行（helper、framework、XPC 等）时需确保嵌套部分也以同一身份签名（内到外或脚本封装处理），签完执行 `codesign --verify --verbose=2 <App.app>`。

## 2. 固定 TCC 身份（Bundle ID、路径与启动入口）
- 同一软件的 `CFBundleIdentifier` 和 `.app` 输出路径保持固定；**不同软件使用各自独立的 Bundle ID**，不要两个软件共用同一个 ID。
- 更新已存在的 `.app` 时保持目录路径不变、替换二进制与资源后重新签名（必要时先清旧 `_CodeSignature`）。
- 调试一律运行已签名的 `.app`（`open <绝对路径.app>` 或直接执行其 `Contents/MacOS/<可执行名>`），不要直接运行未打包的 `.build/debug/<bin>` 等裸二进制——它会形成另一套临时 TCC 身份导致额外弹窗。

## 3. 仅在需要运行新版时重启目标实例
- 任务包含“编译并运行/重启/看效果”或需要启动新构建验收时，先检查是否已有实例。若没有，直接执行第 4 步。只执行 `open <App>` 可能仅将旧窗口置前。
  1. 核对 Bundle ID、可执行文件绝对路径和 PID。退出前先检查实例归属和未保存数据风险。实例不明确或可能丢失用户工作时暂停并告知用户，禁止宽泛匹配进程。
  2. 优先请求应用正常退出。仅在目标唯一时使用 `osascript -e 'quit app id "<bundleId>"'`。遇保存提示交还用户，禁止代选丢弃。
  3. 轮询最多 5 秒。仍未退出时，仅对本次启动、确认无数据风险且重新核对过路径和 PID 的实例发送一次 `TERM`，再等最多 5 秒。仍在运行或不满足条件时停止重启并说明，禁止擅自强杀。
  4. 确认旧进程退出后再 `open <新 .app 绝对路径>`（带参时用 `open ... --args` 或直接运行 bundle 内二进制）。核对新进程的路径、启动时间及可用的构建标识。
- 例外：纯编译检查/测试不启动 App；App 自带单实例锁需启动前检查；仅修改了 MCP stdio 服务端、后台 daemon 或 helper 时，旧子进程不一定随主 App 重启更新——按项目机制重载插件或说明需重启宿主，**不擅自杀掉 DSH、ChatGPT 等宿主进程**。

## 4. 验证边界
- 验证汇报区分：编译通过、`codesign --verify` 通过、App 进程已重启为新包、真实权限/原生交互已验证；未实际重启运行不得声称“已运行新版”。
