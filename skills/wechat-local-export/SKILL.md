---
name: wechat-local-export
description: Use when the user wants to decrypt and export local WeChat (macOS, WeChat 4.x) chat history on this computer using already-saved local keys — snapshot db_storage, list groups/direct chats, export Markdown + HTML, original images, quoted-message previews, and choose oldest-first or newest-first message order.
---

# 本机微信聊天记录导出（WeChat local export）

## 适用范围与硬约束

- 仅用于本机 macOS 微信，使用用户已经保存的密钥目录。
- **不要重新提取密钥**：不要用 LLDB、不要重签名、不要退出账号登录、不要要求用户重新取口令。
- 不联网上传、不发消息、不修改原始 `db_storage`、`/Applications/WeChat.app` 或密钥文件。
- **绝不把密钥内容（如 enc_key / passphrase / aes_key_ascii）打印到对话、日志、页面或文档里。**
- 不自动删除用户指定目录里的快照或解密库；先问。密钥目录永远不删。
- 如果密钥 HMAC 校验失败、目录/账号不匹配、微信版本变化：停止并告诉用户，不能硬解或伪造内容。

本 skill 的脚本位于本目录的 `scripts/`（调用时用本 skill 工具返回的目录路径；下面写作 `$SKILL`）：

- `scripts/wechat_export.py` — 导出核心库（通常不直接调用）
- `scripts/wechat_local_export.py` — 命令行入口（snapshot / decrypt / list-chats / export）

## 必须按顺序执行的流程

### 1. 先询问两个目录（必须由用户提供）

用交互式提问向用户索要：

1. **密钥目录**（只读）：通常含 `all_keys.json`（必需）、`image-key.json`（图片原图解码用，可选）、`wechat-passphrase.json`（本流程不需要）。可以先提示用户当前已有密钥目录可能是 `/Users/pony/work/weixin/wechat-keys`，但要让用户自己确认。
2. **快照目标目录**（可写）：建议一个新的空目录，例如 `~/wechat-export-work-<date>/`。默认输出结构：
   `<目标目录>/db_snapshot/`、`<目标目录>/decrypted/`、`<目标目录>/export/`、`<目标目录>/snapshot-meta.json`。

先确认密钥目录下的 `all_keys.json` 存在（只检查存在性，不看内容）。目标目录若已存在且非空，不要直接覆盖：先问用户换目录还是允许覆盖（允许覆盖才加 `--force`）。

### 2. 快照（可能要先短暂重启微信）

快照要求一致：默认流程是**先请用户确认**，然后简短退出并重开微信（仅重启应用，**不退出账号登录**），再复制 `db_storage`。

- 先告诉用户：如果需要快照，微信会短暂退出并自动重开，随后可能需要点一下“进入微信”；账号不会退出登录。
- 得到明确同意后运行：

```bash
/usr/bin/python3 "$SKILL/scripts/wechat_local_export.py" snapshot --target "<目标目录>" --quit-restart
```

- 如果微信当时没有运行，命令会直接复制；如果正在运行且没有传 `--quit-restart`，命令会拒绝复制（这是有意的门禁）。
- 若 `snapshot` 提示多账号候选，先问用户选哪个，并传 `--source <db_storage路径>`。
- snapshot 返回 JSON；检查 `ok`、`db_count` 与 `snapshot` 路径，并告诉用户 `snapshot-meta.json` 保存了来源账号目录，供后面导出媒体使用。
- 打开后的微信若停在“进入微信”确认页：优先用 CUA 点击“进入微信”；CUA 不可用时请用户手动点击。**不要**退出账号，也不需要重新扫码（当前账号已登录）。
- 如果用户拒绝重启微信：停止，说明无法保证一致快照；不要擅自退出微信或用在线热复制。

### 3. 解密

```bash
/usr/bin/python3 "$SKILL/scripts/wechat_local_export.py" decrypt --target "<目标目录>" --key-dir "<密钥目录>"
```

- 成功时返回 JSON 的 `ok: true`、`decrypted: 21`（以实际数据库数为准）、`failed: 0`；输出在 `<目标目录>/decrypted/`。
- 失败时检查 `failures` 报错并停止。最常见原因是密钥不属于这次快照、微信版本变化、快照不完整。**不要打印密钥内容尝试“调试”。**
- 可选覆盖：仅在用户确认后加 `--force`。

### 4. 列出会话并让用户选择要导出哪些

```bash
/usr/bin/python3 "$SKILL/scripts/wechat_local_export.py" list-chats --target "<目标目录>" --json
```

- 可先用 `--query "<关键词>"` 帮用户按名称/ID 搜索。
- 向用户展示候选（名称、类型、消息数、时间范围、chat_id 或列表序号），然后用交互式提问让用户选择；支持**多选**或全选。
- 最终确定的是 `chat_id`（例如 `12345@chatroom` 或 `wxid_xxx`），不是截断的显示名；**同名会话不要混淆**。同名的两个会话若显示名碰撞，脚本会自动给文件名加 ID 短后缀。
- 不要在没有用户选择的情况下默认导出全部会话。

### 5. 必须问消息展示顺序（不预设默认）

向用户明确二选一并记录答案：

- `asc`：正序，**最老 → 最新**
- `desc`：倒序，**最新 → 最老**

这一步不要静默选默认值。该顺序同时作用于 Markdown、HTML、消息编号和引用标题里的“第 N 条”；引用链接仍然指向同一条被引用消息。

### 6. 导出

```bash
/usr/bin/python3 "$SKILL/scripts/wechat_local_export.py" export \
  --target "<目标目录>" --key-dir "<密钥目录>" \
  --chat-ids "id1,id2,..." --order asc
```

（或 `--order desc`；`--chat-ids` 是逗号分隔的会话 ID，来自上一步用户的选择。）

- 输出到 `<目标目录>/export/`，包含：`index.md`、`index.html`、每个会话的 `.md`+`.html`、`media/<会话名>/`、`manifest.json`。
- 如果 export 返回 `ok: false` 或 `validation_errors` 非空，不要宣称成功：把错误如实告诉用户并停止。
- 如输出目录非空且用户同意覆盖，才加 `--force`。
- 可以在用户同意后，用浏览器打开 `<目标目录>/export/index.html` 给用户看；HTML 可直接本地打开。

### 7. 验证与交付

export 会检查（见返回的 `validation_errors`）：

- 每个会话：数据库导出行数 = HTML 的 `<article>` 数 = Markdown 标题数；
- 页面内 `#m-N` 引用锚点全部可解析；
- HTML 引用的所有图片/视频/封面文件存在；
- 无远程资源标签。

向用户报告：输出目录、`index.html` 路径、各会话名称/消息数/时间范围、图片和视频数量、选择的顺序，以及任何 `validation_errors`。

### 8. 清理（先问用户）

- 默认**保留** `db_snapshot/`、`decrypted/` 和 `export/`，并告知用户哪些是中间数据。
- 用户要求清理时，只删用户指定目标目录中的 `db_snapshot/`、`decrypted/` 等中间数据（以及可选临时文件），**永远不要删除密钥目录**。
- 不要自行删除用户的 `wechat-keys/` 或任何最终导出。

## 产物说明（已实现）

- HTML：单文件内联 CSS/JS，不依赖远程资源；**双击图片打开放大预览**（dialog；Esc/关闭/点遮罩可关），原图全分辨率显示。
- Markdown + HTML 都保留：发送者、时间（Asia/Shanghai）、文本、系统提示、链接、卡片、聊天记录、视频和引用。
- 图片默认导出**原图分辨率**（不是 `_t` 缩略图）：完整 `.dat` 优先，缺失时用 `_h.dat` 高清版；`wxgf/HEVC` 由 ffmpeg 转为 JPEG；确实没有原图时才保留占位并标注。
- 引用消息内嵌被引用原消息的真实内容，并可跳到对应消息（HTML `#m-N`；Markdown 锚点）。
- 视频：MP4 + 封面 + HTML5 播放器。自定义表情（加密格式）等无法解的保留占位并标注，不伪造。
- 媒体在 `media/<会话名>/`：会包含显示的图片/视频，也可能包含 `_t` 缩略图、`.wxgf` 原始解密文件等备选；如用户不想保留可先问再删，**不要偷偷删**。

## 故障处理

- **HMAC 校验失败 / salt mismatch**：快照和密钥不匹配（换过账号、微信升级或用了旧密钥）。停下并说明，别尝试暴力或重取密钥。
- **snapshot 后微信没开**：不要自行改系统设置；执行 `open -na /Applications/WeChat.app` 或用 CUA 处理“进入微信”，或告诉用户手动打开。
- **snapshot 卡在 osascript/退出步骤**：可能是 macOS 在等自动化授权弹窗。让用户处理该弹窗；或请用户手动正常退出微信（不是退出登录）后，不带 `--quit-restart` 重跑 snapshot，完成后再手动打开微信。
- **找不到 ffmpeg**：图片 `wxgf` 可能只保留原始文件和缩略图/占位，明确告诉用户，不能伪造原图。
- **单聊或其他消息类型**：当前已在 5 个群聊 + 1 个单聊上实测（2026-12-15）；未出现的消息类型可能只能部分渲染或显示占位，要在交付时如实说明。

## 已知边界

- 针对本机当前 macOS + 微信 4.2.1 的数据布局；微信大版本升级后表结构/加密可能变化。
- 密钥与当前账号的 DB salt 绑定；换了账号或重新生成密钥后，`all_keys.json` 可能不再匹配。
- 当前默认只支持已验证的「退出并重开微信后的快照」；未实现在线热快照。
