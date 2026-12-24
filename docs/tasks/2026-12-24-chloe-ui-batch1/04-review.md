# Phase 2 · Chloe UI Batch 1 独立复核报告（04-review.md）

> **复核时间**：本机 `2026-12-24 13:48 EST` / 北京时间 `2026-12-25 02:48 CST`
> **复核基线**：`7283af3eb1b0e6d48117ad528f4fb0f8fb297ac5`
> **复核副本**：`/Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-chloe-ui-batch1`（分离副本；真实工作区与 worktree 全程零改动）
> **复核原则**：所有结论均基于亲读源码/Diff、独立复跑验证命令、隔离变异实验与亲看 11 张真实渲染截图的一手证据；执行者首轮及返修报告仅作线索、未作为结论依据。

---

## 1. 复核结论

**VERDICT: REQUEST_CHANGES**

**结论说明**：
- **16 个生产前端文件（14 修改 + 2 新增）全部满足 Batch 1 规格与硬红线**：白名单干净、`page.tsx` 保留 UTF-8 BOM `efbbbf`、零粗体、设计系统与毛玻璃安全约束全过、锁区与基线 `7283af3` 逐字一致、61 个前端契约测试文件 `941 passed, 0 failed, 0 skipped`、`tsc` 0 error、`eslint` 0 error（25 warnings 与基线一致）、`01`–`10` 真实截图质感克制且无遮挡溢出。**生产代码无需返工。**
- **判定 `REQUEST_CHANGES` 的唯一阻塞原因在新增测试 `backend/tests/test_ui_batch1_rsi.py`**：独立变异实验 `M4`（仅破坏主温度 `ChatBubble.tsx:185` 的 `className="temp-dash"` 为 `className="temp-gap"`）**逃逸成功、`pytest` 返回 `RC=0`（`18 passed`）**，属于实测假绿；同时 `globals.css` 缺少语义级 `container-type` 护栏、`chat-toast` 容器归属断言偏弱。修补范围仅限 `backend/tests/test_ui_batch1_rsi.py` 单文件，零生产代码风险。
- 另有 `11-desktop-desk-open-1280.png` 暴露的 `1280px` `DeskDock` 抽屉覆盖问题，经核查属基线既有架构边界（`frontend/lib/desk.ts` `deskMode(width) < 1440 => "drawer"`，已被 `test_desk_logic_frontend.py` 锁定），不作为 Batch 1 回归缺陷，单独列入客观边界与后续批次建议。

---

## 2. 验收标准逐条核验

### 2.1 白名单、BOM 与 Diff 卫生

| 核验项 | 命令 / 检查方式 | 结果与证据 |
| --- | --- | --- |
| 基线与工作区状态 | `git -C <review> rev-parse HEAD` & `git status --porcelain=v1` | `HEAD` 为 `7283af3eb1b0e6d48117ad528f4fb0f8fb297ac5`；仅含白名单内 14 个修改文件 + 3 个新增文件（`useStrawberryBalance.ts`、`ChatMobileNav.tsx`、`test_ui_batch1_rsi.py`）+ `docs/tasks/2026-12-24-chloe-ui-batch1/`（仅 `02-spec.md`）。无 `.env`、无 `package.json`/lock 改动、无既有 `backend/tests/` 修改。 |
| 空白/冲突检查 | `git -C <review> diff --check` | exit `0`，无尾随空格或冲突标记。 |
| `page.tsx` UTF-8 BOM | `head -c 3 frontend/app/page.tsx \| xxd -p` | 输出 `efbbbf`（前 3 字节完整保留）。 |
| 锁定区与基线对比 | Python 对比 `git show 7283af3:frontend/app/page.tsx` 与当前文件 | 6 大锁定区 SHA-256 全部 `identical=True`：SSE 旅行卡→`done`（`a0776f6da56d`）、`ChatModelFooter` 定义（`efb2371198e0`）、`data-chat-openers`（`61bd1415731d`）、`ComposerImageMenu`（`db056b69d829`）、`VoiceButton`（`ba558ccee6f1`）、`checkDiscussAccess`（`47e70846dd4d`）。 |
| `Sidebar` / `ConversationPicker` | `git diff` | `Sidebar.tsx` 仅删除第 135、153 行 `font-medium`；`ConversationPicker.tsx` 仅第 49 行删除 `font-medium` 并按规格补 `text-[color:var(--ink)]`。 |

### 2.2 红线、设计系统与毛玻璃安全审计（全仓与 16 个 Batch 1 文件）

| 核验项 | 实测结果 | 证据摘要 |
| --- | --- | --- |
| 零粗体铁律 | 通过 | 16 个 Batch 1 前端文件扫描 `font-medium/semibold/bold/extrabold/black`、`font-[\d+]`、`fontWeight >= 500/bold`、`font-weight >= 500/bold`、`<b>/<strong>` → `bold_hits: []`；`globals.css` 仅保留既有两条 `400` 重置规则。 |
| `var(--stamp)` 全仓扫描 | 通过 | 全仓 `frontend/` 仅 2 处：`frontend/app/globals.css:300`（`--seal-soft` 定义）与 `frontend/components/Seal.tsx:10`（`fill="var(--stamp)"`）。 |
| JSX `<dialog` 计数 | 通过 | 排除 `frontend/components/ui/` 后全仓恰为 `15` 个；`ChatMobileNav.tsx` 不区分大小写扫描 `<dialog` 为 `False`。 |
| `--ink3` / 文字透明度 / 颜色与字阶门禁 | 通过 | `--ink3` 仅在 `globals.css:67,123,179,235` 四套主题块中定义，16 文件零文字色引用；文字透明度后缀、非法 `text-[var(--`、非法 `text-xs/sm/base/lg` 或 `text-[Npx]`、数值 `fontSize` 均 0 命中。 |
| 毛玻璃安全约束（`@container` / `container-type`） | 通过 | 16 个文件扫描 `@container` 与 `container-type` 均 0 命中；`<Glaze as="header">` 与 `data-chat-panel` 均未引入容器查询上下文。 |
| `DeskDock` / `DeskFrame` 禁词 | 通过 | 零命中 `var(--stamp)`、`var(--ink3)`、`var(--dim)`、`<iframe`、`fetch(`、`ceramic-card`、`rgb(`、`rgba(`、`#hex`。 |
| `globals.css` 新增可读性 | 通过 | `.ceramic-card` 圆角改为 `12px`（行 351）；新增 165 行区域中所有新增行均多行缩进且 `<= 160` 字符；桌面遮罩行 668（len 49）、移动遮罩行 687（len 117）。注：同切片内的 4 条 >160 字符旧行（`.btn`/`.chip`/`.tag`/`.bubble-user`）均未改动。 |
| `InkLandscape.tsx` | 通过 | 无 `font-size`、无 `var(--stamp)`；`login` 分支零硬编码 hex 色值，含 `hillFar`/`hillMid`/`hillNear` 三层平远曲线及 `mistA`/`mistB` 晨雾与 `yql-grain`；`chat`/`mobile`/`page`/`world` 均带响应式 `preserveAspectRatio`。 |
| `page.tsx` 关键计数 | 通过 | `readout font-normal`: `4`、`drawer-panel`: `7`、`aria-controls="desk-panel"`: `1`（位于 `aria-label="朗读"` 之前）、`checkStudioAccess(`: `1`、`className="chat-toast"`: `1`（位于 `data-chat-panel` 内第 2893 行）、`chat-left-material`: `0`、`<Sidebar`: `0`、`<ChatMobileNav`: `1`、`useStrawberryBalance()`: `1`、`max-md:px-1.5`: `0`。 |
| 新文件代码审查 | 通过（含轻微建议） | `useStrawberryBalance.ts`：未登录置 `null`，`requestId !== latestRequest` 防乱序覆盖，`cancelled`、`clearInterval`、`removeEventListener("storage"/"chloe-user-changed")` 清理完整。`ChatMobileNav.tsx`：无内部英文模块名外泄（`studio`/`discuss` 仅在 props/回调/`aria-controls`）；`keydown` 同时监听了 `window` 与 `document`（轻微冗余，卸载均清理）。`page.tsx`：`toastTimerRef` 与 `citedTimerRef` 每次重触发先清旧定时器、卸载时全部清理；`toggleTheme()` 调用时 `dark` 为切换前态，toast 文案准确。 |

### 2.3 独立复跑命令与退出码

| 命令 | 退出码 | 关键输出摘录 |
| --- | --- | --- |
| `backend/` 下 venv `python -m pytest -q -p no:cacheprovider`（61 个前端契约测试文件，含 `test_ui_batch1_rsi.py`） | `0` | `Test file count: 61` / `941 passed in 137.19s (0:02:17)` / `PYTEST_RC=0`（0 failed, 0 skipped） |
| 排除 `frontend/node_modules` 的 rsync 临时副本跑 `tests/test_ui_batch1_rsi.py` | `0` | `13 passed, 5 skipped in 0.09s` / `NONODE_RC=0`（0 failed，Node SSR 用例优雅跳过） |
| `frontend/` 下 `npx tsc --noEmit` | `0` | `TSC_RC=0`（0 error） |
| `frontend/` 下 `npm run lint` | `0` | `✖ 25 problems (0 errors, 25 warnings)` / `LINT_RC=0`（24 条在 `app/page.tsx`、1 条在 `app/plaza/page.tsx`，均属基线历史警告） |

说明：本次复核副本复用主仓软链 `frontend/node_modules`，按复核范围未在分离副本中重复执行 Turbopack `npm run build`（主仓已知软链限制）。

### 2.4 隔离变异实验（全部在 `/tmp` 临时副本执行，测完自动 `rm -rf`）

| 编号 | 变异内容 | 退出码 | 结果 | 复核判断 |
| --- | --- | --- | --- | --- |
| M1 | `globals.css:462` 将 `.chat-toast` `bottom: calc(var(--composer-height) + 76px);` 改为 `bottom: 24px;` | `1` | `3 failed, 15 passed` | 有效拦截 |
| M2 | `page.tsx:2893` 将 `chat-toast` 移至 `<ChatMobileNav ... />` 之后 | `1` | `2 failed, 16 passed` | 有效拦截 |
| M3 | `ChatMobileNav.tsx` 移除 `discussAccessAllowed === true && (` 门禁改为 `true && (` | `1` | `3 failed, 15 passed` | 有效拦截（静态门禁先拦下，未触达后续 Node SSR 断言） |
| **M4** | **`ChatBubble.tsx:185` 将主温区 `className="temp-dash"` 改为 `className="temp-gap"`（仅改 1 处）** | **`0`** | **`18 passed in 1.74s`** | **逃逸失败（假绿）**：`check_weather_card_html` 仅检查子串 `"temp-dash" in html`，被次日预测的 `class="temp-dash temp-dash-sm"`（行 212）误命中；自检 line 584 又漏了 `count=1` |
| M5 | `NovelDraftCard.tsx` 向 `待确认` 标签插入 `font-medium` | `1` | `1 failed, 17 passed` | 有效拦截 |
| M6 | `page.tsx:2618` 在 `chat-header` 加入 `@container` | `1` | `2 failed, 16 passed` | 有效拦截 |
| **M7** | **`globals.css` 在 `.chat-toast` 前插入单行 `.chat-header { container-type: inline-size; }`** | `1` | `3 failed, 15 passed` | **仅因单行排版正则被拦**：报错位置在 `test_ui_batch1_rsi.py:200`（压缩单行规则检查），若写成多行缩进则会绕过 |

---

## 3. 11 张真实截图逐张视觉审查表

| 截图 | 场景 | 零粗体 / 天青建盏气质 / 遮挡与溢出检查 | 发现问题（区分缺陷与建议） |
| --- | --- | --- | --- |
| `01-desktop-day-1440.png` | 昼·天青 1440 聊天主视图（含 toast） | 顶栏 52px 清朗、无文字透出顶栏、双环与 `知` 印章干净、`Signal` 与 `待命`/`朗读` 间距舒适；两张卡片圆角 12px、方点眉饰克制；右缘 `案头 ‹` 位于 `right: 12px` 与滚动条分离；无横向溢出。 | **轻微遮挡（规格所致）**：`已切换至昼 · 天青` toast 居中悬于输入框上方，左半边缘搭在 `讨论群任务` 卡片右下角空边框上（未盖住 `建群后主持人立项会调用模型并扣草莓。` 文字；若当前位置为满宽正文，短时 toast 会浮于文字上）。 |
| `02-desktop-night-1440.png` | 夜·建盏 1440 聊天主视图 | 暖炭陶釉层次温和、远山轮廓可辨且不硬切边、卡片描边与文字对比清晰、`昼` 切换键与 `180 草莓` 克制协调、无溢出。 | 无阻塞问题。 |
| `03-desktop-desk-open-1440.png` | 昼·1440 `DeskDock` 展开态（`dock` 并排） | `Signal` 与 `待命` 均清晰显示、与 `朗读` 间距充足无重叠；`DeskDock` 顶置 7 枚模块 chip（`分身`→`设置`）单行排齐不换行；竖排页签 `立意/章回/分集/分镜/成片` 清晰、`章回` 印红竖线克制；聊天流与滚动条居中且与案头面板留白得体。 | 无阻塞问题，毛玻璃质感自然。 |
| `04-desktop-narrow-960.png` | 昼·960 窄桌面 | `<Signal>` 与 `待命` 按 `max-[980px]:hidden` 干净隐藏，顶栏两侧留白充裕，右缘 `案头 ‹` 不挤占卡片或滚动条，无横向溢出。 | 无问题。 |
| `05-mobile-day-390.png` | 昼·390 手机主对话 | 顶栏 48px 紧凑清晰、`知` 印章背景纯净无滚过文字透出、右上 `180 草莓` 右边距（`pr-2.5`）舒适不贴边；卡片与输入框圆角协调；底栏 5 等宽 Tab（`对话/分身/创作/世界/设置`）印红短线清晰；无横向溢出。 | 无问题。 |
| `06-mobile-night-390.png` | 夜·390 手机主对话 | 深色建盏釉感统一、`知` 印章与文字层次分明、`180 草莓` 清晰不贴边、顶栏下方无文字透出、输入栏与 5 Tab 底栏秩序良好。 | 无问题。 |
| `07-mobile-create-sheet-390.png` | 昼·390 手机「创作」浮层展开 | `创作与案头` 浮层 4 项（`案头`/`书斋`/`工作室`/`讨论群`）全中文无内部英文 ID、说明清楚、触控高度充裕（`>= 44px`）、右上 `收起` 按钮易点、`创作` Tab 印红指示清晰；圆角毛玻璃柔和承托底部。 | 背景卡片暗色主按钮 `去讨论群建群` 经圆角边缘微露（正常浮层滚动态）；无遮挡与溢出。 |
| `08-login-day-1440.png` | 昼·1440 登录页 | 三层水平平远山水与晨雾柔和温润、宣纸织纹细腻、右侧竖排题款 `气韵生动 · 器为神用` 位置与灰度极雅致；无「手机号验证码登录」按钮、零粗体。 | **主观打磨建议**：① 底部提示在 `新用户赠送 200` 后换行，致 `颗草莓。` 孤立成行；② `Seal variant="brand"` 内已有双环，旁侧再并列一枚黑描边双环 SVG 略显重复（按规格 4.3 保留）；③ `Signal` 波形与毛玻璃卡片顶沿间距偏紧（约数像素）。 |
| `09-login-night-1440.png` | 夜·1440 登录页 | 深釉山水层次与晨雾温柔、竖排题款清晰不抢戏、卡片顶部微高光精致、对比度良好、无溢出。 | 同 `08` 轻微排版建议。 |
| `10-desktop-empty-openers.png` | 昼·1440 空对话开场态 | 留白极佳、`和 知微 开始新的交流。` + 三枚开场 chip（`聊聊今天`/`帮我画一张…`/`看看我拍的这张图`）居中有气韵，山水意境完整、无多余元素。 | 无问题。 |
| `11-desktop-desk-open-1280.png` | 昼·1280 `DeskDock` 展开态（`drawer` 覆盖） | 左侧聊天区 `Signal`/`待命` 已按 `max-[1360px]:hidden` 隐藏，`DeskDock` 本身排版完整。 | **客观边界（既有架构问题）**：因 `deskMode(1280)` 为 `"drawer"`（`width < 1440`，被 `test_desk_logic_frontend.py` 锁定），`fixed right-3 w-[476px]` 浮层直接压住了顶栏右侧整组控件（`朗读`、`免提`、`夜`、`180 草莓`）、消息右尾（`轻点右缘「案头」即可并排展` 被截挡）以及输入栏右半（`语音`、`发送`、`DeepSeek Flash · 不扣草莓`、`改用平台`）；同时左侧可见顶栏出现大段空白。此问题非 Batch 1 新引入，但应在后续批次专门规划 `768–1439px` 案头布局。 |

---

## 4. 必须修复项（仅限 `backend/tests/test_ui_batch1_rsi.py`）

> 再次明确：16 个生产前端文件均无需修改；以下 3 项均为新增测试文件的断言漏洞，全部属于真实可复现的验证盲区。

1. **`backend/tests/test_ui_batch1_rsi.py:559-585`（阻塞 · `M4` 假绿逃逸）**
   - **原因**：`check_weather_card_html` 第 562 行仅写 `"temp-dash" in html`，当主温度 `ChatBubble.tsx:185` 的 `className="temp-dash"` 被破坏为 `temp-gap` 时，次日温度 `ChatBubble.tsx:212` 的 `class="temp-dash temp-dash-sm"` 仍会令该断言通过（实测 `M4` 退出码 `0`、`18 passed`）。同时第 584 行自检 `source.replace("temp-dash", "temp-gap")` 漏传 `count=1`，同时改掉了两处，掩盖了该盲区。
   - **修复方向**：在 `check_weather_card_html` 中分别精确校验主温区独立 class `class="temp-dash"`（例如正则 `r'class="temp-dash"'` 或 `html.count('class="temp-dash"') == 1`）与次温区 `class="temp-dash temp-dash-sm"`（至少 1 处）；在 `test_chat_bubble_weather_card_ssr_selfchecks` 中将第 584 行改为 `count=1` 的单点替换，并分别覆盖主温区与次温区缺失两条坏副本。

2. **`backend/tests/test_ui_batch1_rsi.py:182-270`（与规格毛玻璃安全约束对齐 · `M7`）**
   - **原因**：`check_globals_css_contract` 未显式禁止在 `globals.css` 新增块或 `.chat-header` / `[data-chat-panel]` 规则上写入 `container-type`，本次 `M7` 仅因写成了单行而被压缩格式正则（第 200 行）意外拦下；若写入多行缩进的 `container-type: inline-size;` 则会绕过检查。
   - **修复方向**：在 `check_globals_css_contract`（及坏副本自检）中增加对 `container-type` 与 `@container` 的语义禁用断言（覆盖 `new_block` 及 `.chat-header` 相关区块；同时可顺手检查 `page.tsx` 不含 `container-type`）。

3. **`backend/tests/test_ui_batch1_rsi.py:845-849`（弱代理断言加固）**
   - **原因**：`source.index("data-chat-panel") < source.index('className="chat-toast"') < nav_start` 只校验源码顺序，若 `toast` 节点被移出 `data-chat-panel` 的闭合 `</div>` 之后、但仍留在 `<ChatMobileNav` 之前（例如放到 `<DeskDock` 同级），断言仍会假绿。
   - **修复方向**：用 `data-chat-panel` 对应的 `</div>` 边界（或括号/JSX 标签深度配对）确认 `className="chat-toast"` 严格位于 `data-chat-panel` 元素内部；同时清理第 889 行无效的 `.replace("chat-left-material", "", 1)` 链式调用（改为单独的「恢复 `chat-left-material`」与「删除 `desk-edge`」两份坏副本）。

---

## 5. 可优化项（主观打磨与客观边界，不阻塞本次合并）

1. **既有架构边界：`1280px`（`768–1439px`）`DeskDock` `drawer` 覆盖主界面**（见 `11-desktop-desk-open-1280.png`）
   - 根因在基线 `frontend/lib/desk.ts`（`deskMode(width) < 1440` 返回 `"drawer"`）与 `DeskFrame.tsx`（固定右侧 `476px` 无遮罩浮层）。后续批次若想改善中屏并排体验，需单独评审 `deskMode` 断点（同步更新 `test_desk_logic_frontend.py`），或在 `drawer` 态给聊天区加轻量 scrim / 收起态提示，避免右半按钮看似丢失。
2. **移动端 `ChatMobileNav` 与 `DeskDock` 交互联动边界**（符合当前规格字面量，供 Batch 2 参考）
   - `page.tsx:3152` `onDeskClick={() => setDeskOpenPersisted(true)}`：若当前已打开任意右侧抽屉（`z-[55]`），手机点「创作 → 案头」时 `DeskDock`（`z-[50]`）会被抽屉压住而无可见变化。
   - `page.tsx:3141` `onChatClick={closeDrawer}`：若手机端仅开着 `案头`（`sheet` 态），点底栏「对话」并不会收起 `案头`，且 `ChatMobileNav.tsx:95-96` 会继续把「创作」标为激活、「对话」不标 `aria-current="page"`。
   - `ChatMobileNav.tsx:300,316,332,348`：浮层未打开时 4 个 Tab 仍挂 `aria-controls="chat-mobile-nav-sheet"`（指向 DOM 中不存在的 ID），建议仅在 `sheet === key` 时绑定 `aria-controls={SHEET_ID}`。
   - `ChatMobileNav.tsx:71-72`：同时向 `window` 和 `document` 注册 `keydown` 监听存在轻微冗余，保留单一监听即可。
3. **`.chat-toast` 层叠上下文（Stacking Context）说明**
   - `data-chat-panel` 带有 `relative z-[1]`，所以即使 `.chat-toast` 设为 `z-index: 65`（移动端为 `position: fixed; z-index: 65`），它仍被限制在 `z-[1]` 上下文中，无法浮于 `DeskDock`（`z-[50]`）或右侧抽屉（`z-[55]`）之上。如后续在抽屉或 `drawer` 态 `DeskDock` 内触发 `askFromDesk`，建议考虑将 toast portal 到 `chat-shell` 根节点同时通过 CSS 变量传递 `--composer-height`。
4. **桌面 `.chat-toast` 位置与卡片边角轻微交叠**（`01-desktop-day-1440.png`）
   - 按修订规格设 `bottom: calc(var(--composer-height) + 76px)` 后已彻底避开输入栏与 `回到最新` 按钮，但左缘轻搭在 `讨论群任务` 卡片右下角边框。若希望更洁净，可考虑在后续迭代微调至顶部（桌面 `top: 76px`）或保持现状（当前无文字遮挡且短暂显示 2.2s）。
5. **登录页文案孤行与微距打磨**（`08`/`09`）
   - `内测阶段凭邀请码进入。登录即同意用户协议，新用户赠送 200` / `颗草莓。` 可通过 `text-wrap: balance` 或微调文案消除孤行；`Signal` 与毛玻璃表单顶沿可增加 6–8px 间距；`<Seal variant="brand" />` 与旁侧黑描边双环 SVG 的重复意象可由视觉评审酌情取舍。

---

## 6. 给执行者的二次修改指令（最小化单文件返修）

请**仅修改** `backend/tests/test_ui_batch1_rsi.py`（不得触碰任何前端源码、既有 `backend/tests/` 文件、`package.json` 或 `docs/`，完成后不提交不推送）：

1. 在 `check_weather_card_html` 中，分别精确校验主温区 `class="temp-dash"`（存在且独立）与次温区 `class="temp-dash temp-dash-sm"`（至少 1 处）；在 `test_chat_bubble_weather_card_ssr_selfchecks` 中将 `source.replace("temp-dash", "temp-gap")` 改为 `count=1` 单点变异，新增次温区单点变异，确保主/次温区任一退化都会变红。
2. 在 `check_globals_css_contract` 中新增多行 `container-type` 与 `@container` 语义禁用检查（覆盖新增块与 `.chat-header`/`[data-chat-panel]`），在 `check_page_contract` 中补充 `assert "container-type" not in source`，并分别添加坏副本自检。
3. 在 `check_page_contract` 中加固 `chat-toast` 嵌套检查：按 `data-chat-panel` 开始标签后的标签深度配对定位其真实闭合 `</div>`，断言 `className="chat-toast"` 位于该容器内部（而非仅在 `<ChatMobileNav` 之前）；并将第 889 行合并变异拆为「恢复 `chat-left-material`」与「移除 `desk-edge`」两条独立坏副本。
4. 返修后在 `backend/` 下用项目 venv 运行 `python -m pytest -q -p no:cacheprovider tests/test_ui_batch1_rsi.py`，并在 `/tmp` 副本独立复验 `M4`（仅改 `ChatBubble.tsx:185`）、多行 `container-type` 注入、以及将 `chat-toast` 挪到 `data-chat-panel` 闭合 `</div>` 后但在 `<ChatMobileNav` 之前三种变异，确认全部变红（`RC=1`）。
