# 独立 HTML 图解制作手册

**不要读取也不要手抄 `assets/html-guide-template.html`。** `scripts/assemble_html_guide.py --meta` 会自动套用内置模板（含侧栏固定导航、底部读者起点、窄屏选择器、统一样式和通用分步演示引擎），你只需写 `meta.json`、章节片段 `sections/<id>.html` 和演示数据 `demos/<key>.json`。

## 1. 目录与 `meta.json`

在临时工作目录（如 `mktemp -d` 建立的独立目录）创建 `meta.json`、`sections/`、`demos/`：

```json
{
  "title": "从接手到验收",
  "brand": "交接任务",
  "subtitle": "如何判断故障已经修好",
  "reader_start": "用过 AI 改代码，从页面自动滚动讲起。",
  "extra_css": "",
  "sections": [
    {"id": "intro", "title": "1. 页面真的不动了吗？"},
    {"id": "flow", "title": "2. 谁负责检查结果？"},
    {
      "id": "deep-a",
      "title": "下钻 A · 交接规则",
      "fragments": ["deep-a", "deep-a-2"],
      "children": [
        {"id": "deep-a-1", "title": "A.1 执行者能看到什么"},
        {"id": "deep-a-2", "title": "A.2 怎样传递必要规则"}
      ]
    },
    {"id": "quiz", "title": "小结与自测"}
  ]
}
```

- **目录层级不设限制**：按内容结构自然决定几级目录（1 级、2 级、3 级或更多），在 `meta.json` 的 `sections` 里按需递归嵌套 `children`（对应正文里的 `<section id>`、`<h3 id>`、`<h4 id>` 等锚点），不要人为压扁成只有一级菜单。
- `fragments` 可选：大章或大下钻拆多片段时填写，侧栏父链接指向 `id`（首个片段 ID），各小节 `<h3 id="...">`/`<h4 id="...">` 或片段 ID 列入对应层级的 `children`。
- `extra_css` 可选：仅在内置样式不够用时补充少量 CSS，禁止引入外部字体/CDN。

## 2. 章节片段 `sections/<id>.html`

- 根元素必须为 `<section class="chapter" id="<id>">`（下钻章用 `chapter chapter-deep`）；不得含 `<html>`/`<head>`/`<style>`/`<script>`/`<link>`。
- 复用内置类名：`lead`、`card`、`diagram-box`、`callout`（`.green`/`.amber`）、`table-wrap`、`details`/`summary`。
- 首片段根 ID 与父目录一致，小节分别使用标题锚点或后续片段根 ID。单片段控制在 **300–400 行**以内；新增元素 ID 以 `<id>-` 为前缀防冲突。

## 3. 分步交互演示（过程/协议/状态变化必配）

画布放在 `<figure class="diagram-box stepper" data-demo="<key>">` 内：
- 控制栏：`data-action="start|prev|next|reset"`、状态文字 `data-ui="progress"`、跳步按钮 `data-goto="1..N"`。
- 画布：2 角色用 `.diagram-canvas`；3+ 角色多跳用 `.diagram-canvas.multi-hop`。角色用 `.scene-actor[data-actor="<id>"]` + 状态 `.actor-state[data-ui="<id>"]`；连线用 `.connection[data-actor="<conn>"]`，内放 `<div class="packet" data-ui="packet" hidden></div><div class="line"></div>`。
- 解释与状态表：`.step-explain`（`data-ui="title"`、`data-ui="description"`）+ `.table-wrap.state-table`（空 `<tbody></tbody>`，引擎以 `textContent` 安全渲染，支持 `<SYN, ACK>`、`Map<K,V>`）。

下面是分片和无数据包的演示示例。每个文件名注释后的 section 单独保存，另写 intro 和 quiz 两个章节。

```html
<!-- sections/deep-a.html -->
<section class="chapter chapter-deep" id="deep-a">
  <h2>深入理解任务交接</h2>
  <h3 id="deep-a-1">执行者能看到什么</h3>
  <p>沿用同一个滚动问题，先看执行者实际收到的任务说明。</p>
</section>
<!-- sections/deep-a-2.html -->
<section class="chapter chapter-deep" id="deep-a-2">
  <h3>怎样传递必要规则</h3>
  <p>再检查启动说明里有哪些共享规则和验收要求。</p>
</section>
<!-- sections/flow.html -->
<section class="chapter" id="flow">
  <h2>谁负责检查结果？</h2>
  <p>假设已经记下页面自行移动的操作。主对话把调查交给另一个助手，收到报告后再回到原页面验证。</p>
  <figure class="diagram-box stepper" data-demo="message">
    <div class="controls">
      <button class="btn primary" data-action="start">交给助手</button>
      <button class="btn" data-action="prev">上一步</button>
      <button class="btn" data-action="next">下一步</button>
      <button class="btn" data-action="reset">重置</button>
      <span data-ui="progress"></span>
    </div>
    <div class="step-picker">
      <button class="step-choice" data-goto="1">1. 调查</button>
      <button class="step-choice" data-goto="2">2. 复验</button>
    </div>
    <div class="diagram-canvas">
      <div class="scene-actor" data-actor="lead">主对话<div class="actor-state" data-ui="lead"></div></div>
      <div class="connection"><div class="line"></div></div>
      <div class="scene-actor" data-actor="worker">助手<div class="actor-state" data-ui="worker"></div></div>
    </div>
    <div class="step-explain" aria-live="polite"><strong data-ui="title"></strong><p data-ui="description"></p></div>
    <div class="table-wrap state-table"><table><tbody></tbody></table></div>
  </figure>
</section>
```

对应 `demos/message.json`（至少两步，第一项为初始状态，后续项对应按钮 1..N）。

```json
[
  {"title":"任务待分配","description":"已记下页面移动的条件。","states":{"lead":"准备交接","worker":"等待"},"active":["lead"],"table":[["阶段","准备交接"]]},
  {"title":"调查原因","description":"助手按原操作收集证据，报告调查结果。","states":{"lead":"等待报告","worker":"调查中"},"active":["worker"],"table":[["阶段","调查中"]]},
  {"title":"复验改动","description":"完成修改后，主对话回到原页面重复原操作。","states":{"lead":"复验中","worker":"已交付"},"active":["lead"],"done":["worker"],"table":[["阶段","复验中"]]}
]
```

- `packet` 支持 `false`、`"文字"`（单连线）、`{"on": "conn-id", "text": "..."}` 或对象数组（多跳）。
- 同一演示的正文小节与 JSON 必须由同一作者同批产出；拼装脚本会强校验 `active`/`done` ↔ `[data-actor]`、`states` ↔ `[data-ui]` 与 `packet.on`。
- `packet` 可省略或设为 `false`。架构和工作流用 `active`、`done` 高亮角色，用 `states` 更新状态。每一步都给出各角色当前状态，确保跳步、回退和重置后显示一致。全景或依赖关系可配内联 SVG。


## 4. 分章与渐进展示

先让读者看见现象，再随知识增长增加角色、判断和交接。小图保持编号一致，最后显示全貌。把“为什么增加这个机制”和“任务实际怎样运行”分开展示。若一次高亮会暴露未解释的概念，先拆为多张小图。用同一请求改变一个条件，说明只读、失败或回退路径。

- 常规图解由主讲者完成。超过 6 章、超过 2 个演示或有多个独立深入章节，任一满足即按大型处理。
- 大型图解从[教学路线](teaching-workflow.md)派生章节契约，写明全局场景与拓扑、每章 ID、已知前提、首次引入术语、开场问题、结尾衔接、证据和演示 ID。主讲者维护路线、目录与首章。授权和工具允许时由 2–4 名协作者各写自己的章节及配套演示，返回路径和摘要，再由独立验收者通读成品。新增前提先反馈主讲者。无法并行时按同一契约串行编写并通读，说明实际复验方式。

## 5. 拼装与复验

在 Skill 目录运行。先做教学路线预检（若启用），再做拼装预检。`TASK_DIR` 和 `OUTPUT` 分别是实际临时目录和目标文件路径。

```sh
python3 scripts/assemble_html_guide.py --meta "$TASK_DIR/meta.json" \
  --sections "$TASK_DIR/sections" --demos "$TASK_DIR/demos" --check
python3 scripts/assemble_html_guide.py --meta "$TASK_DIR/meta.json" \
  --sections "$TASK_DIR/sections" --demos "$TASK_DIR/demos" --output "$OUTPUT"
```

启用 v2 路线时按教学工作流执行 `final --meta` 对照目录。通读正文和各章衔接，离线打开成品，在桌面与窄屏分别核对父子目录、首尾跳转、开始、进退、跳步、重置、图文状态同步、遮挡与截断。修正后重跑相关检查。说明未实测项，零错误只代表通过脚本所查的部分。

- **向旧 HTML 追加大型下钻**：原片段不在时，从旧 HTML 衍生 `skeleton.html`（在插入点放 `<!-- GUIDE:SECTION:<id> -->`、侧栏补子目录、`demos` 末补 `/* GUIDE:DEMOS */`），改用 `--skeleton` 拼装校验，不整文件重写。

先核对旧目录和读者起点，补齐局部路线。保留原内容，在独立输出位置验收。旧成品无 meta 时只做路线终检并手动对照实际目录。
