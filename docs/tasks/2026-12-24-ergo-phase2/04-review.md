# Chloe Phase 2（人体使用工学方案 A + B）独立复核报告

- 复核角色：全新上下文独立复核专家（Gemini 4 Neon），未参与规格编写或代码实现
- 复核时间：美东（EST/EDT）2026-12-24 15:40 / 北京时间（UTC+8）2026-12-25 04:40（基于本机系统通知时间戳 `2026-12-24T20:37:35Z`）
- 复核副本：`/tmp/chloe-ergo-review`（detached HEAD `582d8b05b24518b94802210cae58a1632685b164`）
- 复核依据：`docs/tasks/2026-12-24-ergo-phase2/02-spec.md`、`.review/diff.patch`（2,239 行，已核实与 `git diff` 逐字节一致）、4 个新增文件、19 个相关 pytest 套件、TypeScript 类型检查、6 组非等价变异验证、6 张生产构建 Chrome CDP 截图
- 边界声明：本次未修改 `/Users/yangjing/Desktop/ai-workspace/Chloe/` 主仓或 `.worktrees/ergo-phase2`；未重跑全量 9,189 条 pytest（仅实跑下表所列 19 个相关测试文件，共 343 passed），未重跑 `next build` 与实时浏览器交互（基于落盘代码与 6 张既有截图完成复核）

---

## 一、验收标准与核心审查项逐条核验表

| # | 核验项 | 状态 | 实跑命令 / 检查方法与证据 |
| --- | --- | --- | --- |
| 1 | 白名单与禁止改动项 | 通过 | `git -C /tmp/chloe-ergo-review status --porcelain`：仅含 35 个白名单修改文件、4 个新增文件（`frontend/lib/ergo.ts`、`frontend/components/CommandPalette.tsx`、`backend/services/tool_whispers.py`、`backend/tests/test_ergonomics_phase2.py`）、`docs/tasks/2026-12-24-ergo-phase2/` 与 `backend/.venv`。未触碰 `globals.css`、`layout.tsx`、`proxy.ts`、`test_ui_batch1_rsi.py`、`test_desk_contract_frontend.py`、`test_novel_p2_frontend.py`、`test_studio_frontend_navigation.py`、`test_discuss_frontend_navigation.py`、`test_local_watch_capture_frontend_r4.py`、`test_design_system_*.py`、`test_design_tokens_contrast.py`。 |
| 2 | `diff.patch` 与源码一致性 | 通过 | `diff -u <(git diff) .review/diff.patch` 输出为空（逐字节一致）。 |
| 3 | `page.tsx` 文件头 UTF-8 BOM | 通过 | `head -c 3 frontend/app/page.tsx \| xxd` 输出 `00000000: efbb bf`，且变异恢复后复验仍为 `efbb bf`。 |
| 4 | 无注释伪装欺骗单测 | 通过 | 逐行检查 `git diff` 与 3 个新增业务文件：未见伪造契约字符串或虚假注释。`LocalWatchSection.tsx` 与 `page.tsx` 中 `typeof createPollGovernor !== "undefined"` 内联回退确系兼容既有单测（已核实 `test_local_watch_capture_frontend_r4.py` 与 `test_studio_wo3_polish_frontend.py` 均使用 `new Function` 裸跑提取的 `useEffect` 代码块，未注入 `createPollGovernor`）。 |
| 5 | 3 个授权基线测试改动 | 通过 | `git diff backend/tests/test_desk_logic_frontend.py backend/tests/test_ui_polish_beijing_time.py backend/tests/test_ui_polish_page_contracts.py` 仅含授权的 4 处断言：`test_desk_logic_frontend.py` 2 处 `1200px` 断点、`test_ui_polish_beijing_time.py:247` 移除过时 `font-medium`、`test_ui_polish_page_contracts.py:90` 移除 `\|\| isLoading` 匹配 Voice Barge-in。理由真实充分。 |
| 6 | 全站零加粗与 `.readout` 灰度层级 | 通过 | 独立 Python 扫描 `frontend/` 下全部 `.tsx/.ts/.css`（排除 `node_modules`/`.next`）：`Scanned 172 files, hits=0`；补跑大小写不敏感 `grep` 同样零命中。`test_readout_spans_keep_ink_contrast_in_migrated_files` 通过，人工抽查 `history/page.tsx`、`AgentExchangeWorkspace.tsx`、`AgentMemoryPanel.tsx`、`MyAgentWorkspace.tsx`、`CastingItems.tsx`、`CastingQuoteDialog.tsx`、`SetupCard.tsx` 均将 `.readout b` 替换为 `<span className="text-[color:var(--ink)]">`（`AgentExchangeWorkspace.tsx:223` 原 `<b className="readout font-normal">` 改为 `<span className="readout font-normal">`）。 |
| 7 | `frontend/lib/ergo.ts` 与 `CommandPalette.tsx` | 通过 | 纯 TS 模块零 React import；草稿键隔离（`chloe.draft.v1:` + `encodeURIComponent`）、`6000` 字截断、异常吞错；`resolveGlobalShortcut` 屏蔽 IME、放行 `Cmd/Ctrl + N/W/T/R`、支持 `Cmd/Ctrl+K`、`Cmd/Ctrl+J`、空框 `↑`、分层 `Escape`；`CommandPalette.tsx` 具 `role="dialog" aria-modal="true" aria-label="快切面板"`、仅用 Chloe CSS 变量、零加粗、键盘导航与 `nativeEvent?.isComposing` 保护。 |
| 8 | `page.tsx` 核心交互与层叠 | 通过 | ① `handleStopGeneration` abort 后清空 `chatAbortRef.current = null`、`streamDoneRef.current = true`、`clearTtsQueue()`、`stopHandsFreeRecording({ discard: true })`、`setIsLoading(false)`，使 `handleSend` 的 `catch`/`finally` 通过 `isCurrentStream()` 安静退出，无误报错或竞态；② Voice Barge-in 同时接通轻点（`toggleInlineVoice`）与按住（`useEffect([recording])`），均在启动收音前调用 `bargeInRef.current()`；`VoiceButton.tsx` 本身无需修改（无加粗、仅透传 `disabled={disabled}`）；③ 草稿存取接管 `input` 与切换会话恢复，`handleSend` 仅在 `textOverride === undefined` 时清草稿；④ `<textarea>` `max-h-[120px]` 与 `Math.min(el.scrollHeight, 120)` 对齐；⑤ 三层导航互斥（`closeDrawer`/`setDeskOpenPersisted`/`toggleDrawer`）已按规格落地；⑥ `data-chat-panel` 移除 `z-[1]` 后 DOM 仍位于 `.ink-landscape`（`z-index: 0`）之后，`.chat-toast`（`position: absolute; z-index: 65` 桌面 / `position: fixed; z-index: 65` 移动）留在 `data-chat-panel` 内居中且摆脱 `z-[1]` 封锁；⑦ 5 个保活 iframe（`plaza`/`settings`/`novel`/`studio`/`discuss`）均保留挂载契约，并在 `onLoad` 及 `drawer`/`worldTab`/`settingsTab` 变更时通过 `postEmbedVisibility` 同源广播 `chloe:embed-visibility`；⑧ 四表面 IME 保护到位，桌面关闭钮升 `h-8 w-8`、待发送图移除钮升 `h-8 w-8` 并改为并排 flex 布局。 |
| 9 | `DeskFrame.tsx` / `DeskDock.tsx` / `desk.ts`（方案 B） | 通过 | `desk.ts` 断点下探 `1200px`（`NaN` 落 `"sheet"`），新增 `deskPanelWidth`、`deskNeedsScrim`、`deskDismissOnEscape`；`DeskFrame.tsx` 在 `dock` 模式用 `w-[396px] min-[1440px]:w-[448px]` 与外层 `w-[436px] min-[1440px]:w-[488px]`；`drawer` 模式补 `z-[49]` scrim 背板、`role="dialog" aria-modal="true"`、将 `[data-chat-panel]` 设 `inert` + `aria-hidden="true"` 并迁入焦点、卸载恢复属性；`Escape` 仅在 `!dialogOpen && !defaultPrevented && !isComposing && !document.querySelector("dialog[open]")` 时关闭案头，且 `DeskDock.tsx` 已将 `episodeDialogOpen` 纳入 `dialogOpen` 并在 `drawer` 态撤去自身重复 `Escape` 监听。 |
| 10 | `LocalWatchSection.tsx` 与 6 处轮询节流 | 通过 | `match/page.tsx`、`LocalWatchSection.tsx`、`useStrawberryBalance.ts`、`useHotTopics.ts`、`Sidebar.tsx`、`page.tsx` 均接入 `createPollGovernor`、`visibilitychange` 与同源 `event.origin === window.location.origin` 校验。`LocalWatchSection.tsx` 的 `document.visibilitychange` 路径按规格保留立即补拉以零改动兼容 `test_local_watch_capture_frontend_r4.py`，1500ms 冷却防抖作用于 iframe `chloe:embed-visibility` 路径。 |
| 11 | `tool_whispers.py` 与双 agent 接入（方案 A） | 通过 | 覆盖 14 个真实工具 + 6 个别名（共 20 项），长度 4–24 字、零感叹号；未知工具与 `generate_image` 返回 `None`；节流抑制时**不写入** `seen_tools`；非数字/`bool` 的 `now_ms` 与异常 state 均安全容错；`domestic_agent.py` 与 `claude_agent.py` 均在 `if name != "generate_image":` 下基于每轮局部 `whisper_state = {}` 发出 SSE `status` 事件，不破坏生图 SSE 契约。 |
| 12 | 关键 pytest 回归套件 | 通过 | 批次 1（12 个测试文件）：`298 passed, 46 warnings in 9.91s`（exit 0）；批次 2（`test_studio_wo3_polish_frontend.py`、`test_local_watch_frontend.py`、`test_studio_frontend_shell.py`、`test_design_system_gate.py`、`test_design_system_css.py`、`test_design_tokens_contrast.py`、`test_design_system_cn.py`）：`45 passed in 8.64s`（exit 0）。合计 343 passed, 0 failed。 |
| 13 | TypeScript 静态类型检查 | 通过 | `cd frontend && npx --no-install tsc --noEmit --incremental false`：exit 0，零报错。 |
| 14 | 独立变异验证（防空集假绿） | 通过 | 实跑 6 组非等价变异，全部被测试精准击杀（exit != 0），结束后恢复原状并复验 `diff` 与 `page.tsx` BOM 完全干净（详见第二节）。 |

---

## 二、变异验证记录

所有变异仅在 `/tmp/chloe-ergo-review` 内执行，`try...finally` 原样恢复：

| 编号 | 变异内容 | 执行目标 | 实测结果 |
| --- | --- | --- | --- |
| `M1_zero_bold` | 在 `CommandPalette.tsx` 注入 `font-medium` | `test_all_frontend_sources_have_zero_bold_styling` | `rc=1`（击杀） |
| `M2_whisper_throttle_pollutes_seen` | 在 `tool_whispers.py` 节流返回前误调用 `_record_seen(state, tool_name, seen)` | `test_ergonomics_phase2.py -k throttle` | `rc=1`（击杀） |
| `M3_desk_breakpoint_1440` | 将 `desk.ts` 的 `width >= 1200` 改回 `width >= 1440` | `test_desk_logic_frontend.py` + `test_ergonomics_phase2.py -k desk_` | `rc=1`，2 failed（击杀） |
| `M4_browser_shortcut_hijack` | （等价变异对照）仅从 early-return 移除 `"w"`（下方亦无 `"w"` 绑定，仍落 `return null`） | `test_ergonomics_phase2.py -k shortcuts` | `rc=0`（确认属等价变异，随即补跑 `M4b`） |
| `M4b_browser_shortcut_hijack_n` | 将 `mod && lower === "n"` 改为返回 `"open_palette"` | `test_ergonomics_phase2.py -k shortcuts` | `rc=1`（击杀） |
| `M5_readout_ink_loss` | 将 `CastingItems.tsx` `.readout` 内 `<span className="text-[color:var(--ink)]">` 退化为裸 `<span>` | `test_ergonomics_phase2.py -k readout` | `rc=1`（击杀） |
| `M6_chat_panel_z1_restored` | 将 `page.tsx` `data-chat-panel` 恢复 `z-[1]` | `test_ergonomics_phase2.py -k polling_visibility_protocol` | `rc=1`（击杀） |

恢复核验：`diff -u <(git diff) .review/diff.patch` 返回 `DIFF_CLEAN`；`head -c 3 frontend/app/page.tsx | xxd` 为 `efbb bf`。

---

## 三、6 张生产构建 Chrome CDP 实拍截图审看

1. `01-desktop-1440-day.png`（1440px 昼·天青）：版面通透雅致，零加粗层次清晰；右侧竖向「案头」折叠页签完整不遮挡；顶栏「待命 / 朗读 / 免提 / 夜 / 180 草莓」单行完整。
2. `02-laptop-1280-desk-day.png`（1280px 紧凑并排案头）：`396px` 案头与主对话区并排，主对话区宽裕且未遮挡顶栏与输入区；「章回」卡片、定稿印章与底部留言区清晰可读；小瑕疵：案头顶部 7 枚导航 chip 折为两行，「设置」孤立在第二行（不遮挡、可点）。
3. `03-laptop-1263-desk-w17.png`（1263px 紧凑并排案头）：与 1280px 表现一致，零截断、零重叠、零横向溢出。
4. `04-tablet-960-desk-scrim.png`（960px 浮层抽屉 + 遮罩）：`z-[49]` 半透明 scrim 正确压住左侧对话区与输入区，右侧案头面板及竖向页签（立意/章回/分集/分镜/成片）均清晰浮在遮罩之上，零加粗、对比度良好。
5. `05-mobile-390-day.png`（390px 移动昼模式）：底部 5 tab（对话/分身/创作/世界/设置）间距均衡、无横向溢出、热区充裕；小瑕疵：顶栏最右侧 `180 草莓` 发生换行（`180` 在上，`草莓` 在下）。
6. `06-desktop-1280-night-palette.png`（1280px 夜·建盏 + 快切面板）：`CommandPalette` 层次与对比度俱佳，零加粗，底栏按键提示清晰；列表底部滚动边缘露出「书斋」顶部数像素（正常 `overflow-y-auto` 滚动提示）。

---

## 四、必须修复项（Blocker）

无。

---

## 五、可优化项（Optional）

1. **移动端顶栏 `180 草莓` 换行**（截图 `05-mobile-390-day.png`）：建议给该徽章容器加 `whitespace-nowrap shrink-0`，避免窄屏拆行。
2. **1280px / 1263px 案头顶部导航 chip 孤行**（截图 `02`/`03`）：`396px` 紧凑宽下「设置」单独掉到第二行，可考虑微调 chip 内边距或改横向轻滚动以维持单行整洁。
3. **`DeskFrame.tsx` `drawer` 宽与 `deskPanelWidth` 对齐**：`desk.ts` 中 `deskPanelWidth(768..1199)` 返回 `420`，而 `DeskFrame.tsx:150` 与 `:306` 在 `drawer` 模式下仍写死 `w-[448px]` / `w-[476px]`。虽 `960px` 效果正常，建议后续统一为 `420px` 以改善 `768px` 竖屏平板遮罩留白。
4. **`isImeEvent` 兼容 React SyntheticEvent 的 `nativeEvent?.isComposing`**：React `KeyboardEvent` 类型无顶层 `isComposing` 字段；目前依赖 `onCompositionStart/End` + `keyCode === 229` 双保险已工作，建议在 `ergo.ts` 的 `isImeEvent` 中补充读取 `e.nativeEvent?.isComposing`，并在 `page.tsx` 主聊天 `handleKeyDown` 中复用 `shouldSubmitOnEnter`、在 `login/page.tsx` 切换步骤时复位 `isComposingRef.current = false`。
5. **`handleStopGeneration` 清理空 `replyId` 气泡**：若流在 `res.ok` 后、首字 `data.text` 到达前中止，`id` 已由 `"typing"` 替换为 `replyId`，虽 `ChatBubble.tsx` 不渲染空文字块，仍可能残留空助手消息行（建议对无正文/无图/无卡/无重试的助手 `replyId` 一并过滤）。
6. **`domestic_agent.py:816-820` 工具轻语与 `client_names` 校验顺序**：`claude_agent.py:753` 已先校验 `item.get("name") in client_names`，建议 `domestic_agent.py` 同样将 `whisper_for_tool` 移到 `if name not in client_names:` 之后，避免模型幻觉工具名时闪现轻语再报错。
7. **`openNovelAt` / `openStudioAt` 互斥与 `CommandPalette.onOpenDrawer` 语义**：`openNovelAt`、`openStudioAt`（`page.tsx:565-579`）在 `< 1200px` 时未像 `toggleDrawer` 一样收起 `deskOpen`；`CommandPalette` 选择已打开抽屉时调用 `toggleDrawer` 会将其关闭而非保持打开。
8. **`M4` 测试粒度备注**：`resolveGlobalShortcut` 下方本无 `w` 快捷键绑定，当前用例主要防未来误绑（`M4b` 已证实拦截有效）。

---

## 六、给执行者的精准指令

本次复核通过，无需返修阻断项。若后续安排打磨迭代，优先处理 Optional #1（移动端 `180 草莓` `whitespace-nowrap`）、#3（`drawer` 宽对齐 `420px`）、#4（`isImeEvent` 读 `nativeEvent?.isComposing`）与 #6（`domestic_agent.py` 移至 `client_names` 校验后），并按主流程确认全仓 pytest 与 `next build` 门禁。

VERDICT: APPROVE
