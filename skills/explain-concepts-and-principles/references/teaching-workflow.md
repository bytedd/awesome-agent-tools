# 教学路线与多轮恢复

一份计划记录“读者从哪来、现在讲到哪、为什么可以继续”。主讲者在当前任务的独立临时目录保存 `learning-plan.json`。只记必要的教学摘要、证据定位与进度，不保存原始私有材料或整段对话。短讲直接在上下文完成。

## 1. 组织路线

确定用户要能独立解释、推演或迁移什么。区分读者明确掌握的前提、只用过的东西和暂时假设。从熟悉的问题反推最少的知识点，按阅读顺序排列。标题、表格、图注或演示先出现的陌生词同样需要前提。硬依赖只能指向已知或前面已教的内容。问题之间的递进、并列和替代不一定构成硬依赖。协作与循环在实际执行路径中表达。

从 Skill 目录运行，使用 Python 3.9+。初稿前及依赖、选择变更后执行第一条，交付前按形式执行第二条或第三条。脚本只读本地输入。无法运行时逐项人工核查并说明缺失的自动检查。

```sh
python3 scripts/check_learning_plan.py "$TASK_DIR/learning-plan.json" --phase plan
python3 scripts/check_learning_plan.py "$TASK_DIR/learning-plan.json" --phase final
python3 scripts/check_learning_plan.py "$TASK_DIR/learning-plan.json" --phase final --meta "$TASK_DIR/meta.json"
```

## 2. v2 字段与最小通用计划

- `version` 为整数 2，`mode` 取 `concept / system / project`，`goal` 是目标。`output_format` 在等待选择时可为 null，最终填写 `chat / html` 或指定形式。`known` 只列明确已知的 ID。可用 `reader` 补记假设。
- `topics` 依阅读顺序填写。每项需 `id / title / question / requires / status`。`planned` 是待讲，`explained` 是已实际解释并检查，须填 `answer`。最终每项都要讲完。不要仅改状态来消除错误。
- 可选 `depth` 取 `intuition / mechanism / walkthrough`，记录已展示深度。`understanding` 默认 `unknown`。用户明确反馈或完成推演后才用 `confirmed` 并写简短 `confirmation`。用户未懂时用 `needs_help`，先补讲，之后没有反馈就回到未知。给出答案不代表用户答对。
- 可选 `relations` 每项有 `from / to` 指向主题，`kind` 取 `progression / parallel / alternative`，只作叙述提示。HTML 每项 `section_id` 对应目录 ID，可合章，按目录深度优先顺序校验。章内实际锚点、图示和语义另查。

```json
{
  "version": 2, "mode": "system", "goal": "理解文件读取结果如何影响下一步",
  "output_format": "chat", "known": ["chat"],
  "topics": [
    {"id": "read", "title": "取得新内容", "question": "对话里没有最新内容，怎么知道文件改了什么？", "requires": ["chat"], "status": "planned"},
    {"id": "decide", "title": "根据结果行动", "question": "读取失败还能直接总结吗？", "requires": ["read"], "status": "planned"}
  ],
  "branches": []
}
```

## 3. 中断、深入和返回

必要前提当场补，影响后文时复查依赖它的说明和图示。可选分支放在 `branches` 中，按进入顺序排列。每项记录唯一 `id`、引出它的主线主题 `at`、`question`、`decision` 和 `resume`。多个分支可以来自同一主线主题。

- 发现方向记 `unasked`。主线闭环后实际问到才改为 `asked`。未答保持原状，仍可交付。用户明确暂缓、拒绝或要求不再提问时记 `deferred`。不重复问，用户主动要求时可直接进入 `accepted`。
- 深入前更新真实暂停位置。`resume` 是返回点，`topic` 可指任一主线主题或先前的父分支，允许回到同节。主线已结束、没有返回任务时用 null。顶层 `checkpoint` 保存当前暂停位置，字段与返回点相同。分支嵌套时从最近一层返回，先恢复目标与已讲结论，再用 `next_action` 继续。恢复完毕清空顶层暂停点。
- 已接受且已讲解复验才记 `completed`。用户明确要求跳回时，未完成项改为暂缓。新增分支、换目标或上下文压缩后先核对对话，沿用已确认的条件。旧返回位置失效时先更新路线。
- 最终不能遗留 `needs_help`、`unasked`、`accepted` 或非空 `checkpoint`。以下示例展示一个进行中的分支。若读者在询问子 Agent 时需要补前提，补清后直接回到规则交接。

```json
{
  "id": "context", "at": "handoff", "question": "新开的执行者看得见什么？",
  "decision": "accepted",
  "resume": {"topic": "handoff", "question": "谁交代原始要求？", "last_result": "主对话已经分配调查任务", "next_action": "核对启动说明与执行者规则"}
}
```

## 4. 项目计划示例

以下为单个教学单元。`case` 固定贯穿场景，`source` 指明版本和根位置，`evidence` 每项带唯一 ID、`kind`（`source / instruction / run / author`）和可定位的 `ref`。项目主题用 `evidence` 引用依据。重要决策用 `design` 对比朴素办法、局限、机制、替代与代价，`basis` 取 `author / inference / hypothesis`。使用 `author` 时本主题必须引用作者证据，还需核对作者原话。

`traces` 的 `steps` 引用主题，按实际执行顺序，允许重复。完整项目交付至少一个关键设计、一条 `normal` 和一条 `contrast` 或 `failure` 路径及非空结果。证据受限时填 `scope: "partial"` 和非空 `limitations`，说明缺少的证据、受影响的结论和无法走完的路径。无来源的主题须写 `unknown`，不得补造实现。保留已知依据，报告部分分析。

```json
{
  "version": 2,
  "mode": "project",
  "goal": "能区分只查原因和修复请求，并判断何时可声称已经修好",
  "output_format": "chat",
  "known": ["ask-ai"],
  "case": "页面静止时偶尔自行滚动",
  "source": "cursor/plugins@6806285baa693aa11896f68bdb1b9d12d54ff779/pstack",
  "evidence": [
    {"id": "fix", "kind": "instruction", "ref": "skills/poteto-mode/playbooks/bug-fix.md#L7-L15"},
    {"id": "inspect", "kind": "instruction", "ref": "skills/poteto-mode/playbooks/investigation.md#L5-L12"},
    {"id": "entry", "kind": "instruction", "ref": "skills/poteto-mode/SKILL.md#L106-L110"}
  ],
  "topics": [
    {
      "id": "repro", "title": "让问题再次出现", "requires": ["ask-ai"],
      "question": "修改前从未见过页面移动，改完后没动能证明什么？",
      "answer": "先找出让故障再次出现的条件，留下比较依据。",
      "status": "explained", "evidence": ["fix"]
    },
    {
      "id": "verify", "title": "按相同条件复验", "requires": ["repro"],
      "question": "换个页面测试通过，能说明原页面修好了吗？",
      "answer": "回到原页面照原操作重试，证据不足时保留未验证结论。",
      "status": "explained", "evidence": ["fix"]
    },
    {
      "id": "choose", "title": "按目标选择工作手册", "requires": ["verify"],
      "question": "只想查原因时，还要执行修改和复验吗？",
      "answer": "只读调查和修复的目标不同，入口按请求选择工作手册。",
      "status": "explained", "evidence": ["entry", "inspect", "fix"],
      "design": {
        "baseline": "用户手选清单", "limit": "用户可能不熟悉不同清单的范围",
        "mechanism": "用请求目标选流程", "alternative": "流程少时继续手选",
        "cost": "自动选择仍可能误判", "basis": "inference"
      }
    }
  ],
  "traces": [
    {"kind": "normal", "steps": ["choose", "repro", "verify"], "result": "按同一操作复查后报告证据"},
    {"kind": "contrast", "steps": ["choose"], "result": "只查原因，交付解释后停止"},
    {"kind": "failure", "steps": ["choose", "repro", "verify"], "result": "原页面不可达，保留待验证"}
  ],
  "branches": [],
  "checkpoint": null
}
```

## 5. 交付复核

把计划与实际对话、正文和演示对照。脚本不验证证据真实性、读者理解或自然语言中的前提，不能替代通读。计划里的主题顺序必须对应实际阅读顺序。上例先教学复现，实际执行先选择流程，两者各自核对。

旧计划没有版本或版本为 1 时，继续使用原规则，`resume` 是紧邻下一主题 ID，末尾为 null。旧计划直接校验，不自动重写。升级时另存副本，按新字段补齐真实信息后再检查，不将新字段混入无版本计划。
