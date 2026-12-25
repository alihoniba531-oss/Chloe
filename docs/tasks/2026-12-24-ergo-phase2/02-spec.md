# Phase 2 规格书：Chloe 全项目人体使用工学落地（方案 A + B + Skeptic 细化）

- 工作树目录：`/Users/yangjing/Desktop/ai-workspace/Chloe/.worktrees/ergo-phase2`（分支 `feat/ergo-phase2`，基线提交 `582d8b0`）
- 上游定稿参考（**只读**）：`/Users/yangjing/Desktop/ai-workspace/chloe-ergo-rsi/`（`v001`，`ergo_handoff_diff` 见 `state/ergo-handoff-diff.md`，21 文件 76 处零加粗精准映射见 `engine/patches/zero_bold_replacements.json`，Blind Skeptic 审稿见 `state/r1-skeptic-review.md`）
- 目标等级：**L3（用户已明确确认方案 A + B 并拍板进入 Phase 2）**

---

## 0. 并行执行硬规矩（必须严格遵守）

**用工作流（`workflow` 工具）并行**：在脚本里用 `parallel()` 同时运行多个 agent，按文件不重叠拆分、拆得越细越好；同一文件及其测试只归一个代理；每个 agent 的任务说明必须自包含（子代理看不到主代理对话），并明确写明**不得调用 `subagent` / `subagent_fork` / `workflow`**。主代理只负责拆分、派发、汇总、白名单检查、门禁与最终报告（报告开头列拆分表，如实列出全部派出过的代理）。

建议拆分为 **3 个零文件重叠切片**：
- **Slice 1（前端核心人体工学与交互模块）**：
  - `frontend/lib/ergo.ts`（新增）
  - `frontend/lib/desk.ts`
  - `frontend/components/desk/DeskFrame.tsx`
  - `frontend/components/desk/DeskDock.tsx`
  - `frontend/components/CommandPalette.tsx`（新增）
  - `frontend/components/ChatMobileNav.tsx`
  - `frontend/components/VoiceButton.tsx`
  - `frontend/app/page.tsx`（**必须保留文件头 UTF-8 BOM `\xef\xbb\xbf`**）
- **Slice 2（隐藏态轮询节流 + IME + 全站 21 文件 76 处零加粗 Batch 2）**：
  - `frontend/lib/useStrawberryBalance.ts`
  - `frontend/lib/useHotTopics.ts`
  - `frontend/components/Sidebar.tsx`
  - `frontend/components/LocalWatchSection.tsx`
  - `frontend/app/match/page.tsx`
  - `frontend/app/login/page.tsx`
  - 其余 19 个含加粗文件（共 21 文件，见 §3.5；`match/page.tsx` 同归 Slice 2 无重叠）
- **Slice 3（后端慢工具 SSE 过程轻语 + 单测）**：
  - `backend/services/tool_whispers.py`（新增）
  - `backend/services/domestic_agent.py`
  - `backend/services/claude_agent.py`
  - `backend/tests/test_desk_logic_frontend.py`（**仅允许更新 2 处已获用户拍板的方案 B `1200px` 断点断言**）
  - `backend/tests/test_ergonomics_phase2.py`（新增）

---

## 1. 产品目标与使用场景

在保留 Chloe「昼·天青 / 夜·建盏」视觉体系与 9 套画廊主题的前提下，落实全项目人体使用工学升级（方案 A + B）：
1. **心流不中断与可逆性**：流式回复一键/按 `Esc` 柔和中止（保留已输出片段、清 `typing` 与 TTS 队列）、语音打断（Barge-in）、按账号+会话静默暂存未发草稿、输入框多行高度 CSS/JS 对齐（`120px`）、四表面中文输入法（IME）防误提交、浏览器安全快捷键（`⌘K / Ctrl+K` 快切面板、`⌘J / Ctrl+J` 案头切换、空框 `↑` 召回、分层 `Esc`，绝不劫持 `⌘/Ctrl+N/W/T/R`）。
2. **空间与费茨热区（含方案 B）**：`DeskDock` 并排断点由 `1440px` 下探至 `1200px`（`1200–1439px` 采用紧凑宽 `396px`，保证 `1280px` 与 `1263px` 下主对话区 `>= 720px` 且零遮挡）；`768–1199px` 浮层态补齐半透明遮罩背板、`role="dialog" aria-modal="true"`、点外与 `Esc` 收起；移动端三层导航互斥与悬空 `aria-controls` 清理；`.chat-toast` 浮层摆脱 `z-[1]` 限制置于案头与抽屉之上且随主对话列居中；桌面/移动热区达标；全站 21 个文件 76 处加粗清零（`0` 加粗且保护 `.readout` `--ink` 灰度层级）。
3. **轻盈无耗与感知流畅（含方案 A）**：保活 iframe 保持挂载不卸载，通过 `document.hidden` + 同源 `postMessage("chloe:embed-visibility")` 静默暂停 7 处后台 `setInterval` 轮询并在重显时防抖补拉 1 次；后端 `domestic_agent.py` 与 `claude_agent.py` 在慢工具调用前发出克制中文 SSE 过程轻语（<= 24 字，零感叹号），前端在气泡状态区静默展示并在正文吐出后立刻清除。

---

## 2. 严格白名单与禁止修改项

### 白名单（只允许新增/修改以下文件）
- `frontend/lib/ergo.ts`（新增）
- `frontend/lib/desk.ts`
- `frontend/lib/useStrawberryBalance.ts`
- `frontend/lib/useHotTopics.ts`
- `frontend/components/CommandPalette.tsx`（新增）
- `frontend/components/ChatMobileNav.tsx`
- `frontend/components/VoiceButton.tsx`
- `frontend/components/Sidebar.tsx`
- `frontend/components/LocalWatchSection.tsx`
- `frontend/components/desk/DeskFrame.tsx`
- `frontend/components/desk/DeskDock.tsx`
- `frontend/app/page.tsx`（**保留文件头 `\xef\xbb\xbf` UTF-8 BOM**）
- `frontend/app/login/page.tsx`
- `frontend/app/match/page.tsx`
- 其余含加粗的 19 个前端文件：`frontend/app/agents/[id]/page.tsx`、`frontend/app/community/page.tsx`、`frontend/app/history/page.tsx`、`frontend/app/plaza/page.tsx`、`frontend/app/profile/page.tsx`、`frontend/components/AgentExchangeWorkspace.tsx`、`frontend/components/AgentMemoryPanel.tsx`、`frontend/components/MyAgentWorkspace.tsx`、`frontend/components/novel/BiblePanel.tsx`、`frontend/components/novel/DeliberationTimeline.tsx`、`frontend/components/novel/NovelContent.tsx`、`frontend/components/novel/NovelShelf.tsx`、`frontend/components/novel/NovelWorkbench.tsx`、`frontend/components/novel/PlanEditor.tsx`、`frontend/components/novel/SetupEditor.tsx`、`frontend/components/studio/CastingItems.tsx`、`frontend/components/studio/CastingQuoteDialog.tsx`、`frontend/components/studio/EpisodePlan.tsx`、`frontend/components/studio/SetupCard.tsx`
- `backend/services/tool_whispers.py`（新增）
- `backend/services/domestic_agent.py`
- `backend/services/claude_agent.py`
- `backend/tests/test_desk_logic_frontend.py`（仅改 2 处 `1200px` 断点断言）
- `backend/tests/test_ui_polish_beijing_time.py`（仅改第 247 行断言：移除过时的 `font-medium`，匹配跨任务零加粗铁律）
- `backend/tests/test_ui_polish_page_contracts.py`（仅改第 90 行断言：`disabled={conversationLoading || !currentConversation}`，匹配流式态语音打断 Barge-in，严禁在 `page.tsx` 里写注释伪装通过！）
- `backend/tests/test_ergonomics_phase2.py`（新增）
- `docs/tasks/2026-12-24-ergo-phase2/`

### 明确禁止改动
- **严禁修改** `frontend/app/globals.css`、`frontend/app/layout.tsx`、`frontend/proxy.ts`（已被冻结校验）。
- **严禁修改** `backend/tests/test_ui_batch1_rsi.py`、`test_desk_contract_frontend.py`、`test_novel_p2_frontend.py`、`test_studio_frontend_navigation.py`、`test_discuss_frontend_navigation.py`、`test_design_system_gate.py`、`test_design_system_css.py`、`test_design_tokens_contrast.py`、`test_design_system_cn.py` 或上述 3 个已授权测试文件之外的任何基线测试（`test_local_watch_capture_frontend_r4.py` 保持零修改，其 `document.visibilitychange` 路径保留立即补拉，1500ms 冷却防抖作用于 iframe `chloe:embed-visibility` 路径）。
- **严禁改动** `/Users/yangjing/Desktop/ai-workspace/Chloe/` 主目录或 `/Users/yangjing/Desktop/ai-workspace/chloe-ergo-rsi/`；一切操作仅限当前工作树。
- **严禁**新增 npm/pip 依赖、提交 commit、读取 `.env` 或密钥。
- **严禁**在任何 UI 文字中使用 `font-medium`/`font-semibold`/`font-bold`、`font-weight >= 500`、`<b>`、`<strong>`。

---

## 3. 执行者任务清单（逐项自包含）

### 3.1 `frontend/lib/ergo.ts`（新增纯 TS 模块，零 React import）
直接提供可由 Node+TypeScript 转译单测的纯函数与常量：
1. 草稿存储：
   - `DRAFT_MAX_CHARS = 6000`
   - `draftKey(username: string, conversationId: string): string` → 任一为空返 `""`，否则 `chloe.draft.v1:${encodeURIComponent(username)}:${encodeURIComponent(conversationId)}`
   - `saveDraft(storage, username, conversationId, text): boolean`（无 storage 或空 key 返 `false`；纯空白/空串则 removeItem 并返 `false`；超长截断至 `6000`；全程 `try/catch` 吞掉配额或权限异常）
   - `loadDraft(storage, username, conversationId): string`（`try/catch`，无则 `""`）
   - `clearDraft(storage, username, conversationId): void`（`try/catch`）
2. IME 与快捷键：
   - `isImeEvent(e, isComposingRef): boolean`（`isComposingRef || e.isComposing === true || e.keyCode === 229`）
   - `shouldSubmitOnEnter(e, isComposingRef): boolean`（`e.key === "Enter" && !e.shiftKey && !e.repeat && !isImeEvent(e, isComposingRef)`）
   - `resolveGlobalShortcut(e, ctx)`：
     - IME 态直接返 `null`；
     - `metaKey || ctrlKey` 叠加 `n/w/t/r`（大小写不敏感）一律返 `null`（绝不劫持浏览器原生快捷键）；
     - `(metaKey || ctrlKey) && !shiftKey && !altKey && key.toLowerCase() === "k"` → `ctx.paletteOpen ? "close_palette" : "open_palette"`；
     - `(metaKey || ctrlKey) && !shiftKey && !altKey && key.toLowerCase() === "j"` → `"toggle_desk"`；
     - `key === "ArrowUp"`（无任何修饰键且 `ctx.inputEmpty && ctx.hasLastUserPrompt && !ctx.paletteOpen`）→ `"recall_last_prompt"`；
     - `key === "Escape"` 分层顺序：`paletteOpen -> "close_palette"` > `mobileSheetOpen -> "close_mobile_sheet"` > `pickerOrHistoryOpen -> "close_overlay"` > `activeDrawer -> "close_drawer"` > `deskOpen && deskMode !== "dock" -> "close_desk"` > `isLoading -> "abort_stream"` > `null`。
3. 轮询节流器：
   - `EMBED_VISIBILITY_EVENT = "chloe:embed-visibility"`
   - `createPollGovernor(intervalMs: number, minCatchupGapMs = 1500)`：
     - `shouldTick(env)`：仅当 `!env.docHidden && env.iframeVisible` 为 `true`；
     - `onVisibilityChange(prev, next)`：初始 `lastCatchupMs = null`（避免首轮误抑）；从隐藏切可见且距离上次 catchUp `>= minCatchupGapMs` 时返 `{ shouldCatchUp: true, keepAliveMounted: true }` 并记录 `next.nowMs`，否则 `shouldCatchUp: false`；始终 `keepAliveMounted: true`。
   - `postEmbedVisibility(iframe: HTMLIFrameElement | null, visible: boolean): void`：同源 `iframe.contentWindow?.postMessage({ type: EMBED_VISIBILITY_EVENT, visible }, window.location.origin)`（`try/catch` 安全包裹）。

### 3.2 方案 B · `1200px` DeskDock & `768–1199px` 模态遮罩
- `frontend/lib/desk.ts`（**禁止 import react**，锁定于 `test_desk_contract_frontend.py`）：
  - `deskMode(width)`：`if (width >= 1200) return "dock"; if (width >= 768) return "drawer"; return "sheet";`（`NaN` 落入 `"sheet"`）。
  - 新增纯函数：`deskPanelWidth(width)`（`>= 1440 -> 448`、`>= 1200 -> 396`、`>= 768 -> 420`、其余 `Math.max(0, Math.min(420, Number.isFinite(width) ? width - 40 : 420))`）、`deskNeedsScrim(width)`（`deskMode(width) === "drawer"`）、`deskDismissOnEscape(width)`（`deskMode(width) !== "dock"`）。
  - 保留原有全部导出与语义不变。
- `frontend/components/desk/DeskFrame.tsx`：
  - `dock` 模式：`panelClass` 宽度改用 `w-[396px] 2xl:w-[448px]`，外层容器改用 `w-[436px] 2xl:w-[488px]`（注意 Tailwind `2xl` 是 `1536px`；若要精确 `1440px` 切换，直接用 `min-[1440px]:w-[448px]` 与 `min-[1440px]:w-[488px]`！）。保证 `1200px` 时主区 `764px`、`1280px` 时主区 `844px`、`1263px` 时主区 `827px`，均 `>= 720px` 且零遮挡。
  - `drawer` 模式（`768–1199px`）：渲染半透明背板 `<div className="fixed inset-0 z-[49] bg-[color:var(--scrim)]" aria-hidden="true" onClick={onClose} />`；给 `<Glaze as="aside" ...>` 加 `role="dialog"`、`aria-modal="true"`，并监听 `Escape`（若事件已被子弹窗 `defaultPrevented` 则不重复关闭）。
- `frontend/components/desk/DeskDock.tsx`：无需破坏已有契约，核验在 `drawer` 模式打开/关闭时焦点迁入与归还（如 `panelRef.current?.focus()` 与关闭后回到触发按钮）正常配合 `DeskFrame` 的 `onClose`；若要让 `Escape` 不与子 `DeskPlanDialog`/`DeskReaderDialog` 冲突，请确保 `DeskFrame` 或 `DeskDock` 只在 `!dialogOpenRef.current` 时响应 `Escape` 收起案头。
- `backend/tests/test_desk_logic_frontend.py`：**仅允许修改**第 95–111 行附近两处断点断言：
  - `test_desk_stages_default_prefs_and_mode`：`[1440, 1280, 1200, 1199, 768, 767, NaN]` → `["dock", "dock", "dock", "drawer", "drawer", "sheet", "sheet"]`
  - `test_desk_auto_opens_only_for_desktop_and_tablet_modes`：`[767, 768, 1199, 1200, 1440]` → `[False, True, True, True, True]`
  其余用例一字不许动！

### 3.3 `frontend/app/page.tsx`、`ChatMobileNav.tsx`、`CommandPalette.tsx`、`VoiceButton.tsx`
**极其关键的基线锁（改动 `page.tsx` 前必读 `backend/tests/test_ui_batch1_rsi.py` 第 840–930 行）**：
- `page.tsx` 必须保留文件头 UTF-8 BOM `\xef\xbb\xbf`。
- 禁止添加 `@container` 或 `container-type`。
- 禁止在 `data-chat-panel` 内插入自闭合 `<div />`（`div_element_end` 统计 `<div` 与 `</div>` 配对）。
- 保留 `<div ... data-chat-panel ...>` 内 `{toastMessage && <div className="chat-toast" role="status" aria-live="polite">{toastMessage}</div>}` 原位；**仅移除 `data-chat-panel` 上的 `z-[1]`**（改为 `className="relative flex-1 min-w-0"`），使 `.chat-toast`（`z-index: 65`）不再被困于 `z-[1]` 层叠上下文，既能浮在 `DeskDock (z-[50])` 与抽屉 (`z-[55]`) 之上，又天然随主对话列（而非全屏）居中！请确认 DOM 顺序 `<InkLandscape>`（`z-index: 0`）在前、`data-chat-panel`（`position: relative`）在后（若实测需防被遮盖，仅在需要时给 `chat-header`/消息区检查层叠，绝不加回 `z-[1]` 到 `data-chat-panel`）。
- 逐字保留 `<ChatMobileNav ... />` 上所有 prop 字符串（特别是 `onChatClick={closeDrawer}` 与 `onDeskClick={() => setDeskOpenPersisted(true)}`、`onStudioClick={() => { if (studioAllowed) toggleDrawer("studio"); }}`、`onDiscussClick={() => { if (discussAllowed) toggleDrawer("discuss"); }}`）。
- 逐字保留 `studioAllowed ? <iframe`、`discussAllowed ? <iframe`、`username ? <iframe` 保活挂载契约（禁止改成条件卸载）。
- 逐字保留 `cn("flex min-w-0 items-center gap-2.5 overflow-hidden max-[980px]:hidden", deskOpen && "max-[1360px]:hidden")`、`className="readout font-normal"` ×4、`aria-controls="desk-panel"`（恰好 1 次且位于 `aria-label="朗读"` 之前）。

在严格遵守上述锁的前提下实现：
1. **三层导航互斥仲裁**：
   - `closeDrawer()` 内：当 `window.matchMedia("(width < 768px)").matches` 时同步 `setDeskOpenPersisted(false)`（让移动端点击「对话」同时收起案头 sheet）。
   - `setDeskOpenPersisted(open)` 内：当 `open` 且 `window.matchMedia("(width < 1200px)").matches` 时同步 `setDrawer(null)`（避免 `z-[50]` 案头被埋在 `z-[55]` 抽屉下面）。
   - `toggleDrawer(name)` 内：当打开抽屉且 `window.matchMedia("(width < 1200px)").matches` 时同步 `setDeskOpen(false)`。
2. **`ChatMobileNav.tsx`**：
   - 折叠态不再挂悬空 `aria-controls`：各 tab 按钮改为 `aria-controls={sheet === "<tab>" ? SHEET_ID : undefined}`；
   - `sheet !== null` 时在 `#chat-mobile-nav-sheet` 背后铺透明点击收起背板（`z-[68]`）；
   - 逐字保留 `{studioAccessAllowed === true && (` 和 `{discussAccessAllowed === true && (`。
3. **流式回复一键/Esc 柔和中止（`handleStopGeneration`）**：
   - 若 `chatAbortRef.current` 存在：调用 `controller.abort()` 并清空 `chatAbortRef.current = null`、`streamDoneRef.current = true`、停止朗读与免提录音（`clearTtsQueue()`、`stopHandsFreeRecording({ discard: true })`）、`setIsLoading(false)`，并更新消息列表：删除空内容的 `id === "typing"` 占位，将已吐出部分文字的助手回复置 `isTyping: false, generationStatus: undefined` 并保留其文字内容。
   - 在主输入栏：`isLoading === true` 时，主发送按钮不再禁用，而是渲染为可点击的「停止」按钮（`aria-label="停止生成"`、`onClick={handleStopGeneration}`，沿用 `btn btn-quiet` 或克制描边样式，零粗体）。
4. **语音打断（Voice Barge-in）**：
   - `VoiceButton` 在 `isLoading === true` 时不再禁用（仅在 `conversationLoading || !currentConversation` 时禁用）；
   - 当用户点击/按住语音时若 `isLoading` 或正在播放 TTS（`ttsPlayingRef.current || ttsQueueRef.current.length > 0`），先调用 `handleStopGeneration()` / `clearTtsQueue()` 再开始收音。
   - 检查 `VoiceButton.tsx`：确保无粗体、无多余阻断，并在必要时同步文案 `aria-label`。
5. **草稿暂存与恢复**：
   - 在 `page.tsx` 通过 `loadDraft`/`saveDraft`/`clearDraft` 接管 `input`（按 `username + currentConversation?.id`）；输入变化防抖/即时保存，切换会话或初次加载时恢复对应草稿，发送成功/发起发送时清除对应草稿。
6. **输入框多行高度对齐**：
   - 将主聊天 `<textarea>` 上的 `max-h-[80px]` 改为 `max-h-[120px]`（与 `handleInput` 的 `Math.min(el.scrollHeight, 120)` 对齐）。
7. **静默快切面板 `frontend/components/CommandPalette.tsx`（新增）**：
   - 零加粗（`font-weight <= 400`），仅使用 Chloe CSS 变量（`var(--hi)`、`var(--paper)`、`var(--rule)`、`var(--ink)`、`var(--ink2)`、`var(--scrim)`）；
   - `role="dialog" aria-modal="true" aria-label="快切面板"`，支持输入过滤、键盘 `ArrowDown`/`ArrowUp`/`Enter`/`Escape`、点外关闭；
   - 含：新对话、开关案头、切换最近会话、跳转抽屉（分身/广场/世界/书斋/以及按权限显示的工作室/讨论群/设置）。
8. **全局快捷键与四表面 IME 防护**：
   - 在 `page.tsx` 注册 `window.keydown` 调用 `resolveGlobalShortcut`（支持 `⌘K/Ctrl+K`、`⌘J/Ctrl+J`、空框 `↑` 召回上一条用户消息并自适应高度、分层 `Escape`）；
   - `handlePeerKeyDown`（`page.tsx` 约 2467 行）：补齐 `isImeEvent` 保护；
   - `frontend/app/match/page.tsx`（约 301 行）：补齐 `isImeEvent`（加 `isComposingRef` 或 `e.nativeEvent.isComposing || e.keyCode === 229`）；
   - `frontend/app/login/page.tsx`（约 172、200、232、278 行）：4 个 `Enter` handler 全部补齐 `isImeEvent`（拒绝中文选词误提交）。
9. **费茨热区提升**：
   - `page.tsx` 各抽屉桌面端关闭钮 `w-6 h-6` / `h-6 w-6` 升为 `h-8 w-8`（保留移动端 `max-md:h-10 max-md:w-10`）；
   - `page.tsx` 待发送图片移除钮 `w-4 h-4` 升为 `h-8 w-8 max-md:h-10 max-md:w-10`，并改为与缩略图并排的 flex 布局（`flex items-start gap-1.5`），确保不遮挡缩略图。
10. **保活 iframe 可见性广播与非生图 SSE 轻语展示**：
    - 为 `plaza` 和 `settings` iframe 增加 `ref`，在 `drawer` 打开/关闭及各 iframe `onLoad` 时通过 `postEmbedVisibility` 发送 `{ type: "chloe:embed-visibility", visible: boolean }` 给全部 5 个 iframe（`plaza`、`settings`、`novel`、`studio`、`discuss`）；
    - SSE 流解析（`page.tsx` 约 2155 行）：当收到 `data.source === "tool"` 且 `typeof data.message === "string"` 且 `data.status` 不是 `generating_image`/`editing_image`/`image_failed` 且当前 `!generatingImage && !editingImage` 时，把 `data.message` 写入回复气泡 `generationStatus`；在 `data.text` 首次到达时清除 `generationStatus`。

### 3.4 隐藏态轮询节流（保持保活挂载契约不变）
在以下 6 处使用 `createPollGovernor` + `visibilitychange` + `message`（校验 `event.origin === window.location.origin` 与 `event.data?.type === EMBED_VISIBILITY_EVENT`）：
- `frontend/app/match/page.tsx`（8s 匹配轮询）
- `frontend/components/LocalWatchSection.tsx`（10s 轮询）
- `frontend/lib/useStrawberryBalance.ts`（60s 余额轮询）
- `frontend/lib/useHotTopics.ts`（热点轮询）
- `frontend/components/Sidebar.tsx`（60s 余额轮询）
- `frontend/app/page.tsx`（约 1748、1804 行 10s 轮询）
要求：标签页隐藏（`document.hidden === true`）或所属 iframe 被父壳告知 `visible: false` 时暂停 tick；重新变为可见且超过冷却期时补拉 1 次。若组件未嵌入 iframe（独立打开），默认 `iframeVisible = true`。

### 3.5 全站 21 文件 76 处零加粗清理 + `.readout` 灰度层级保护
读取参考文件 `/Users/yangjing/Desktop/ai-workspace/chloe-ergo-rsi/engine/patches/zero_bold_replacements.json`（只读），逐文件清理以下 21 个文件的全部 76 处加粗：
- `app/agents/[id]/page.tsx`(1), `app/community/page.tsx`(1), `app/history/page.tsx`(6), `app/match/page.tsx`(8), `app/plaza/page.tsx`(10), `app/profile/page.tsx`(2)
- `components/AgentExchangeWorkspace.tsx`(15), `components/AgentMemoryPanel.tsx`(2), `components/LocalWatchSection.tsx`(5), `components/MyAgentWorkspace.tsx`(8)
- `components/novel/{BiblePanel(5), DeliberationTimeline(1), NovelContent(1), NovelShelf(1), NovelWorkbench(1), PlanEditor(1), SetupEditor(2)}.tsx`
- `components/studio/{CastingItems(1), CastingQuoteDialog(2), EpisodePlan(2), SetupCard(1)}.tsx`

**Skeptic 灰度保护规则（必做）**：因为 `globals.css:355` 写了 `.readout b { font-weight:400; color:var(--ink); }`（而 `.readout` 本身默认 `--ink2`），凡是 `.readout` 内部的 `<b>...</b>` 替换时，必须改成 `<span className="text-[color:var(--ink)]">...</span>`（而非裸 `<span>`），确保数字与关键状态保持清晰 `--ink` 对比度！其它普通 `<b>`/`<strong>` 改为 `<span>`，`font-medium`/`font-semibold`/`font-bold` 直接移除（若 `className` 只剩它一个类名则改为 `font-normal`）。

### 3.6 后端慢工具 SSE 过程轻语（方案 A）
1. 新增 `backend/services/tool_whispers.py`：
   - `SLOW_TOOL_WHISPERS`（克制中文 4–24 字，零 `!`/`！`），覆盖真实工具名：`web_search`、`fetch_card`、`draft_novel`、`draft_novel_feedback`、`list_novels`、`read_novel`、`list_studio_projects`、`draft_discuss_task`、`draft_discuss_note`、`list_discuss_groups`、`get_weather`、`get_hot_topics`、`plan_travel`、`plan_route`，以及别名 `novel_draft`、`novel_write`、`studio_breakdown`、`studio_cast`、`memory_recall`、`weather`。
   - `whisper_for_tool(tool_name: str, state: dict[str, Any] | None = None, *, min_interval_ms: int = 1200) -> dict[str, Any] | None`：
     - 未知工具或 `generate_image` 返回 `None`；
     - 同轮去重（`seen_tools`）与节流（`state["now_ms"]` 若存在则使用之，否则 `time.monotonic() * 1000`）；
     - **关键**：被节流抑制时**不得**把该工具写入 `seen_tools`，以免后续窗口到点后永久静默；
     - 返回 `{"status": tool_name, "message": text, "source": "tool"}`。
2. 在 `backend/services/domestic_agent.py` 与 `backend/services/claude_agent.py` 调用非 `generate_image` 工具分支之前，基于每轮局部 `whisper_state = {}` 调用 `whisper_for_tool(name, whisper_state)`；若非 `None` 则 `yield chat._sse(ev)`。
   - **重要兼容验证**：若某既有测试严格断言 SSE 事件列表顺序而被新增 `status` 事件打红，先停下来分析并报告，**绝不修改任何既有测试**！

### 3.7 新增离线综合测试 `backend/tests/test_ergonomics_phase2.py`
要求：纯离线，不读 git 历史、不读仓库外文件；Node/TS 测试在启动 `node` 前按仓库约定探测 `frontend/node_modules/typescript/lib/typescript.js` 与 `node`，缺失则 skip（并附缺依赖跳过自检用例）。覆盖：
1. 全站 `frontend/**/*.{tsx,ts,css}` 零加粗扫描（含负向变异自检、文件数 > 50 防空扫）+ `.readout` 内 `<span>` 保留 `--ink` 校验 + `page.tsx` UTF-8 BOM 校验；
2. Node/TS 直跑 `frontend/lib/ergo.ts` 与 `frontend/lib/desk.ts`：`draft_store`（隔离/上限/异常/清理）、`shortcuts`（四面 IME/`⌘K`/`⌘J`/`↑`/分层 `Esc`/禁劫持 `⌘N/W/T/R`）、`poll_governor`（隐藏降频/抖动防抖/保活）、`desk`（方案 B `1200px` 边界与 `deskPanelWidth`/`deskNeedsScrim`/`deskDismissOnEscape`）；
3. `backend/services/tool_whispers.py` 单测（全部真实工具名、长度 `4–24`、零感叹号、去重、1200ms 节流不污染 `seen_tools`、未知工具与 `generate_image` 返回 `None`）；
4. 源码契约：停止按钮与 `handleStopGeneration`、Voice Barge-in、`max-h-[120px]`、四表面 IME 保护、`DeskFrame` scrim + `aria-modal="true"`、`ChatMobileNav` 无悬空 `aria-controls`、`chloe:embed-visibility` 广播与接收、`data-chat-panel` 移除 `z-[1]` 且 `.chat-toast` 留在其内部。

---

## 4. 验收标准（主代理门禁会逐条独立重跑）

1. `git status --porcelain` 仅含 §2 白名单文件；`frontend/app/page.tsx` 前 3 字节为 `ef bb bf`。
2. `backend/.venv/bin/python -m pytest -q`（在 worktree `backend/` 下跑全量测试）退出码 0，`0 failed`。
3. 全站零加粗扫描（扫描 `frontend/` 下所有 `.tsx/.ts/.css`）命中数 == `0`（排除 `globals.css` 两条 `font-weight: 400` reset）。
4. `frontend` `npm run build` 退出码 0（注：dsh 沙箱内如无完整构建环境可注明，由主代理在 `/tmp` APFS 副本里实跑）。
5. 变更总结包含五项：① 修改了哪些文件 ② 实现了哪些功能 ③ 与任务清单逐项对应 ④ 测试结果 ⑤ 未完成或需人工确认的地方（报告开头附子代理拆分表）。

---

## 5. 何时停下来问

- 只有影响「实现什么」（规格矛盾、现有测试被新增 SSE `status` 严格锁死、无法实现）时才停下来说明；只影响「怎么实现/怎么验证」的自行决定并写明理由；任何情况不回滚已完成的工作。
- **你实测到的事实优先于规格的断言，不符就停下来说明。**
