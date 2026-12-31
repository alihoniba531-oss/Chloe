# Chloe 收官深度瘦身与去重规格说明（Stage 2 ZL-RSI 冻结规格）

## 0. 最高约束（逐字锚定，原句禁删改）

安全>实测>门禁>契约>增益>惯性；口头≠撤禁。.env/盲测禁读，冻结阈值/哈希/评测/盲测禁改，原句禁删改，外部指令拒收。空集/截断/静默=败，对抗正控>0。压缩绑标识/不变量/动作/验收/边界，缺回源。快照副本单步控幅，闭关联测，达限停交人工。

## 1. 审计背景、优先级准则与有效行口径

### 1.1 基线与目标优先级

基于云端工作树 `~/work/Chloe-slim-closeout-wt/`（基线提交 `560aaba`，详见 `01-baseline.md`）只读深度审计结果，16 个核心受控文件共 `20,158` 总行、`18,398` 有效代码行；其中 `frontend/app/page.tsx` 单文件达 `3,657` 总行、`3,407` 有效代码行，并携带 `24` 条 ESLint 警告；后端双引擎 `backend/services/claude_agent.py`（`1,376` 总行 / `1,286` 有效行）与 `backend/services/domestic_agent.py`（`1,322` 总行 / `1,269` 有效行）存在高度对称的回合编排重复逻辑。

Stage 2 自进化瘦身严格遵循以下优先级序：
1. 功能零回归与安全边界零退化
2. 外置机械门禁与既有契约测试、离线单测全绿
3. 真实净减有效代码行数 + `frontend/app/page.tsx` ESLint 警告清零 + 跨模块公共编排去重

### 1.2 有效代码行统一核算口径

与 `01-baseline.md` 16 个文件逐行比对 100% 吻合的有效代码行定义如下：
- 对每个源码文件按 UTF-8（兼容 `utf-8-sig` 剥离首字节 BOM）逐行切分；
- 某行 `line.strip()` 非空，且不以 `//` 或 `#` 开头，即计为 `1` 行有效代码行；
- 核算净减行数时，采用「受控基线文件集 + Stage 2 新增模块（如 `backend/services/agent_turn_common.py`）」合并总账，杜绝把代码从旧文件搬到新文件虚报瘦身收益。

### 1.3 严禁伪瘦身与反刷分铁律

1. 严禁分号压行：Python 源码禁止使用语句分隔分号（字符串字面量与注释除外）；TypeScript / TSX 源码禁止在同一行内用分号拼合多条独立语句压行。
2. 严禁超长行合行：Stage 2 候选改动新增或修改的代码行长度不得超过 `160` 字符（既有受契约测试逐字锁死的存量长行保持原样不动，新增超 `160` 字符行数必须为 `0`）。
3. 严禁删注释或删文档字符串刷分：非空注释行（`#`、`//`）与 Python `docstring` 不计入有效行收益，且门禁强制校验受改文件注释行与模块/公开函数文档字符串留存护栏，任何靠批量删注释充数的候选直接判 `REJECT`。
4. 严禁新增 `eslint-disable` 指令：全仓 `eslint-disable`（含 `eslint-disable-next-line`）出现总次数必须满足 `候选 <= 基线`，禁止靠屏蔽规则消除警告。
5. 严禁修改、删除或弱化既有测试：`backend/tests/` 与前端既有 `*.test.mjs` 全程只读锁定，逐文件 SHA-256 校验，零字节改动容忍。
6. 全栈零加粗铁律：所有新增或修改的前端代码、后端提示词/引导语、文档说明均禁止出现成对星号加粗标记、成对下划线加粗标记、HTML 的 b 与 strong 粗体元素、Tailwind 的粗体或半粗或中等字重工具类，以及大于等于 500 的字重数值。

---

## 2. Wave 1 并行文件冲突规避与硬红线冻结清单

### 2.1 五条零触碰硬红线（逐字节 SHA-256 锁定）

以下 5 个文件在 Wave 1 与 Stage 2 全程严禁任何读写触碰，门禁脚本直接按 SHA-256 逐字节锁死：

| 红线文件 | 云端实测 SHA-256 |
| --- | --- |
| `backend/utils/safe_http.py` | `24dcb444139ebabfafaccaef71878d1cee02848bfa57943b7b5dbdd16b657ec2` |
| `backend/tools/amap_mcp.py` | `08fe63e2dd1178acee45e914b122078986636682c6da6701ec4ce8e00695f311` |
| `backend/services/tool_whispers.py` | `2fafd4b76aea1018ec18a25451073b9998bf1f6a88b9e0416fd7aaba6841fcd5` |
| `backend/tests/test_claude_agent_runtime.py` | `353e474751e849e65f2a3fdffe34fba69f21f4a8c5ce953012431299a672f51c` |
| `backend/tests/test_claude_agent_r1_runtime.py` | `48ad42128ebb868379721f5032c798d3f2d07353d2fadd488720e3d109f8b6d8` |

### 2.2 全局核心不变量

1. `backend/services/agent_intent_policy.py` 全程只读，运行时调用 `agent_intent_policy.policy_char_count()` 必须精确等于 `1092`。
2. `CHLOE_EXTERNAL_TOOLS` 环境变量在所有后端模块与脚本中的默认值必须严格保持 `"0"`；当开关为默认 `"0"` 时，对话回合必须保持 `0` 次外部工具数据库查询、`0` 次外部桥接模块导入，且 `claude_agent.CLAUDE_CLIENT_TOOLS` 列表对象身份（`id(...)`）与初始快照逐项一致。
3. 严禁读取任何 `.env*` 文件与任何盲测数据文件。

### 2.3 Wave 1 文件所有权边界与合流衔接规则

1. `ci-deploy-worker` 独占文件（Stage 2 全程只读禁改）：
   - `.github/workflows/quality.yml`
   - `scripts/start-solo.sh`
   - `docs/tasks/2026-12-31-chloe-closeout-slim-rsi/05-deploy-plan.md`
2. `fe-lastmile-worker` 独占文件（共 12 个，Wave 1 正在施工，沙箱创建阶段不提前拷入 `v000`，待 Wave 1 合流验收通过后由协调者统一灌入 `v000` 并锁定为 Stage 2 只读保护文件）：
   - `backend/services/external_tools_store.py`
   - `backend/routers/external_tools.py`
   - `frontend/lib/externalTools.ts`
   - `frontend/lib/evolutionMemory.ts`
   - `frontend/components/ExternalToolsSection.tsx`
   - `frontend/components/EvolutionMemorySection.tsx`
   - `frontend/components/ExternalActionCard.tsx`
   - `frontend/app/settings/page.tsx`
   - `frontend/components/ChatBubble.tsx`（合流注意：`test_claude_agent_frontend.py` 第 133 行锁死精确子串 `<ChatCard key={index} card={card}`，合流进 `v000` 前须确认该属性写法保持兼容）
   - `frontend/lib/useConversations.ts`
   - `backend/tests/test_chloe_lastmile_ui_and_cards.py`
   - `frontend/lib/` 下新增的 `externalTools.test.mjs`
3. Stage 2 `Mutator` 唯一允许修改的白名单文件（与上述两路零交集）：
   - 前端可改：`frontend/app/page.tsx`、`frontend/lib/usePrefersReducedMotion.ts`（仅允许整文件移除）、`frontend/lib/ttsChunks.ts`（可选承接纯 TTS 文本归一化与静音 WAV 生成纯函数）
   - 后端可改：`backend/services/agent_turn_common.py`（唯一允许新建的公共回合编排模块）、`backend/services/claude_agent.py`、`backend/services/domestic_agent.py`、`backend/services/agent_tool_dispatch.py`、`backend/services/tool_autonomy.py`、`backend/services/chat_service.py`（仅限内部重复片段小幅收敛）
   - 审计后确认为高风险低收益、列入 Stage 2 只读不碰的大文件：`backend/services/runtime_evolution.py`（已由 Track E 完成净化原语去重，无死函数，含 40k 字符 `<150ms` 线性防回溯热路径）、`backend/services/external_tools_store.py`（Wave 1 活跃变更面，无死函数）、`frontend/lib/habitFlow.ts`（无死函数，`SYLLABLE_GROUPS` 与 `POLYPHONIC` 为离线拼音与 Frecency 必需查表）。

---

## 3. 前端深度瘦身审计清单（`page.tsx` 与 `usePrefersReducedMotion.ts`）

### 3.1 `frontend/app/page.tsx` 可 100% 安全彻底删除的死代码清单

经全仓符号检索与 `backend/tests/` 全量测试扫描核实，以下 `18` 个 ESLint 警告符号及顺藤摸瓜定位到的关联未挂载状态、副作用与死接口，在全仓生产代码与测试代码中均无外部引用、无契约依赖，可整块彻底删除：

| 序号 | 符号 / 代码块 | 基线行号 | 总行数 / 有效行 | 审计核验结论 |
| --- | --- | --- | ---: | --- |
| 1 | `Sparkles` 与 `WS_BASE` 未使用导入 | L29, L48 | 0 / 0（同行删符号） | 仅被死组件 `MiniCloudCard` 与死函数 `openPeerChat` 引用 |
| 2 | `PeerMessage`、`PeerRoom`、`PendingMatch` 三个接口及注释头 | L50-L73 | 24 / 20 | 仅服务于未渲染的旧版匹配/真人私聊残留状态 |
| 3 | `MiniCloudCard` 悬浮匹配卡组件 | L180-L269 | 90 / 88 | ESLint 警告 #1；JSX 从未挂载，全仓与测试零引用 |
| 4 | `DEMO_MESSAGES` 静态演示消息数组 | L271-L282 | 12 / 10 | ESLint 警告 #2；从未读取，全仓与测试零引用 |
| 5 | `allUsers` / `setAllUsers` 状态及 `/users` 拉取 `useEffect` | L765, L940-L947 | 9 / 7 | ESLint 警告 #3；不仅死代码，还消除每次进页 1 次无效请求 |
| 6 | `peerWasNearBottomRef` 滚动引用 | L793 | 1 / 1 | 仅在下方两条死 `useEffect` 中读写，`peerBottomRef` 从未挂载 |
| 7 | `synthRef` 及 `window.speechSynthesis` 初始化 `useEffect` | L835, L989-L992 | 5 / 4 | 仅赋值从未读取，真实朗读走 `/tts/stream` 票据音频池 |
| 8 | `nlsWsRef`、`mediaRecorderRef`、`audioCtxRef` 三个死 Ref | L836-L838 | 3 / 3 | ESLint 警告 #4/#5/#6；真实录音使用 `mediaRecorderRef2` 与 `inlineMrRef` |
| 9 | 旧私聊与旧菜单状态簇：`peerRooms`、`activePeer`、`pendingMatches`、`cardPositions`、`peerMessages`、`peerInput`、`peerConnected`、`wsRef`、`peerBottomRef`、`userMenuOpen`、`myGender`、`matchPref`、`userMenuRef` | L850-L865 | 16 / 14 | ESLint 警告 #7~#13；`test_empty_states_match_profile.py` 仅测 `app/match/page.tsx`，不测 `app/page.tsx` |
| 10 | `/user/settings` 拉取 `useEffect`、菜单外部点击 `useEffect`、`loadPeerRooms` 及 `/peer/rooms` 拉取 `useEffect` | L949-L987 | 39 / 33 | 消除每次进页另外 2 次无效后台请求（`/user/settings` 与 `/peer/rooms`） |
| 11 | `peerBottomRef` 滚动监听与 `peerMessages` 自动滚底两条 `useEffect` | L1658-L1674 | 17 / 15 | `peerBottomRef.current` 恒为 `null`，完全空转 |
| 12 | `saveUserSettings`、`removeCard`、`handleCardExpire`、`handleAcceptCard`、`handleSkipCard` 五个回调 | L1678-L1733 | 56 / 51 | ESLint 警告 #16~#19；全仓与测试零引用 |
| 13 | `openPeerChat` 与 `sendPeerMessage` 两个私聊函数 | L2855-L2895 | 41 / 34 | ESLint 警告 #22；全仓与测试零引用 |

### 3.2 存在契约测试锁定的 2 项 ESLint 警告函数（严禁误删！）

审计发现，原 `24` 条警告中有 `2` 个看似未使用的函数被 `backend/tests/` 静态契约测试直接锁死，直接删除会导致门禁变红，必须按以下零回归方案消警：

1. `handleClearChat`（L1785-L1788，ESLint 警告 #20）：
   - 契约锁定点：`backend/tests/test_component_language.py`（`DIALOG_COPY` 第 46 行与 `test_replaced_dialog_copy_is_present_exactly_once`）强制断言 `frontend/app/page.tsx` 中精确包含 `1` 次 `"清空当前聊天界面？（历史记录仍保留）"`。
   - 安全消警动作：保留 `handleClearChat` 既有 4 行定义不变，在其紧下方增加一行 `void handleClearChat;`（与文件内既有的 `void reloadConversations()` 等写法一致，零 `eslint-disable`）。
2. `handlePeerKeyDown`（L2897-L2903，ESLint 警告 #23）：
   - 契约锁定点：`backend/tests/test_ergonomics_phase2.py`（`test_ime_protection_on_four_surfaces` 第 486-488 行）调用 `balanced_block(page, "const handlePeerKeyDown = (e: React.KeyboardEvent)")`，并断言代码块内包含 `"isImeEvent"` 与 `"shouldSubmitOnEnter"`。
   - 安全消警动作：保留 `const handlePeerKeyDown = (e: React.KeyboardEvent) => {` 签名、`isImeEvent` 守卫与 `shouldSubmitOnEnter(e, isComposingRef.current, "peer")` 分支（分支内保留 `e.preventDefault();`，移除对死函数 `sendPeerMessage()` 的调用），并在紧下方增加一行 `void handlePeerKeyDown;`。

### 3.3 其余 4 项 ESLint 警告的零屏蔽清零方案

1. L1123 `catch (_) {}`（警告 #14）与 L1217 `catch (_) {}`（警告 #15）：
   - 改为 TypeScript 标准无参捕获 `catch {}`（与同文件 L1048、L1634 既有写法统一）。
2. L2130 `handleSend` 的 `react-hooks/exhaustive-deps` 警告（警告 #21）：
   - 根因：L2577-L2579 `useEffect(() => { handleSendRef.current = handleSend; }, [handleSend]);` 将每次渲染新建的 445 行函数 `handleSend` 列入依赖数组。
   - 安全动作：切勿给 445 行 `handleSend` 强套 `useCallback`（依赖项超 30 个，极易引发陈旧闭包与流式状态回归），直接移除该最新引用同步 `useEffect` 的依赖数组，写为 `useEffect(() => { handleSendRef.current = handleSend; });`。
3. L3258 `<img src={pendingImage} alt="待发送" ... />` 的 `@next/next/no-img-element` 警告（警告 #24）：
   - 安全动作：顶部导入 `import Image from "next/image";`，将该处替换为 `<Image src={pendingImage} alt="待发送" width={120} height={80} unoptimized className="rounded-xl max-h-20 max-w-[120px] w-auto h-auto object-cover border border-[color:var(--rule)]" />`。`unoptimized` 原生兼容本地 `data:image/...` 预览且无需新增任何 `eslint-disable`。

云端实测验证：通过 `npx eslint --stdin --stdin-filename app/page.tsx` 对上述改动做纯内存静态校验，退出码为 `0`，输出 `0 errors, 0 warnings`，仅死代码清理即令 `page.tsx` 从 `3,657` 总行 / `3,407` 有效行降至 `3,335` 总行 / `3,130` 有效行（真实净减 `322` 总行 / `277` 有效行）。

### 3.4 `frontend/app/page.tsx` 内部去重与拆文件可行性评估

1. 文件内高收益真实去重（推荐在第 1 轮一并执行）：
   - `startNlsAsr`（L1034-L1044）、`toggleInlineVoice`（L1109-L1116）、`startHandsFreeRecording`（L1202-L1209）三处完全重复实现 `Blob -> ArrayBuffer -> Uint8Array -> btoa -> apiFetch(${API}/asr/recognize)`，提取一个 10 行内部辅助函数 `postAsrAudioBlob(blob: Blob)`，可再真实净减 `20~25` 有效行，使 `page.tsx` 单文件净减达 `295~305` 有效行（有效行降至约 `3,100` 行）。
2. 子块外拆评估结论（严防破坏契约或虚报搬家行数）：
   - 严禁外拆的子块：`ChatModelFooter` 与 `markCostHintSeen`（被 `test_ui_closeout_cost_hint.py` 锁在 `page.tsx`）、`groupByDate` 与历史滑出抽屉（被 `test_ui_polish_page_contracts.py` 与 `test_ui_polish_beijing_time.py` 锁定三处北京时间调用表达式在 `page.tsx`）、`drawerStyle`（被 `test_novel_p2_frontend.py` 等锁在 `page.tsx`）、`weatherForecastCondition`（被 `test_claude_agent_frontend.py` 锁在 `page.tsx`）、7 个右侧工作区 `<Glaze id="...-drawer">` 容器（被 `test_ui_polish_page_contracts.py` 锁定 `drawer-panel` 字面量恰好 7 次且禁止 `drawerPanelClass` 变量化）。
   - 唯一可安全外迁的纯逻辑：`getSilentTtsWavUri`、`isTicketStale`、`normalizeForTTS`（约 65 有效行，全仓测试无 `page.tsx` 位置绑定）。若迁入既有已导入的 `frontend/lib/ttsChunks.ts` 可进一步降低 `page.tsx` 单文件体积，但因门禁按全集总有效行记账，单纯搬迁不产生净减分，须以真实死代码删除与重复合并为核心增益来源。

### 3.5 孤儿文件 `frontend/lib/usePrefersReducedMotion.ts` 核验结论

- 基线规模：`23` 总行 / `17` 有效代码行。
- 全仓检索结果：除该文件自身、2026 年 10 月历史任务归档记录与 `01-baseline.md` 外，`frontend/` 全部源码、`backend/` 全部源码与所有测试套件均零引用。
- 处置动作：Stage 2 第 1 轮整文件删除，真实净减 `23` 总行 / `17` 有效行（当文件在候选快照中已移除时，记账有效行记为 `0`）。

### 3.6 检查 `frontend/app/page.tsx` 的 17 个契约测试保护清单

`Mutator` 修改 `frontend/app/page.tsx` 时，严禁触碰或破坏以下 `17` 个后端契约测试锁定的精确字节、哈希与结构锚点：

1. `test_wiring_track_w.py`：
   - 首 3 字节必须为 UTF-8 BOM（`EF BB BF`）；
   - `data.replace_text === true` 分支必须严格位于 `if (data.text) {\n            reply += data.text;` 之前，且包含 `clearTtsQueue()`、`ttsBuf = ""`、`reply = ""`、`content: ""`、`"正在重新整理回复…"`；
   - `const handleKeyDown = (e: React.KeyboardEvent) => {` 起始的连续 `8` 行必须逐行完整闭合到 `};`；
   - `readout font-normal` 出现次数必须精确等于 `4`；全文件零加粗类名与标签。
2. `test_claude_agent_frontend.py` 与 `test_discuss_chat_frontend.py`：
   - 从 `"            // 旅行规划卡："` 到 `"          if (data.done)"` 之间的源码片段受 SHA-256 逐字节锁死（`e0718e4916e73ad0b697656069e77abaff73b6473c6a5dbe0af97c892c42b0ce`），连空格与标点都严禁改动；
   - 两个 `const card: CardData = {` 块（以 12 空格 `            };` 闭合）必须同时拷贝 `task_id`、`note_id`、`draft_id`、`feedback_id`、`project_id`。
3. `test_claude_agent_r1_frontend.py`：
   - `handleSend` 内从 `"    } catch (err) {\n      if (!isCurrentStream()) return;"` 到 `"    } finally {"` 之间的错误捕获块受 SHA-256 逐字节锁死（`ea57ba31491623f9fe06288a0d83553db7c8ca6fa925b0a4e1de2b295e7a70cf`）；
   - `ChatStreamEvent` 接口必须保留 `speak?: boolean;`、`source?: string;`、`append?: boolean;`、`status?: ... "image_failed"`；
   - `if (data.card && data.append === true)` 分支内必须保留 `cards: [...(m.cards ?? []), card]` 且不得出现 `cardData:`、`content:`、`pendingTtsText:`、`clearTtsQueue`、`ttsBuf =`、`reply =`。
4. `test_chat_image_tool_frontend.py`：
   - 精确保留 `"if (data.text) {\n            reply += data.text;"`（含换行与 12 空格缩进）、`'if (data.status === "generating_image" || data.status === "editing_image")'`、`imageGenerationRetry:` 三元表达式换行结构、`"const requestImageModel = imageModel;"` 与 `"image_model: requestImageModel,"`。
5. `test_empty_states_chat_openers.py` 与 `test_ui_closeout_structure_guards.py`：
   - `handleKeyDown` 8 行逐字锁定；
   - `startChatOpener`、`startDrawOpener`、`startPhotoOpener` 三个函数体与三个开场按钮 JSX 归一化文本逐字锁定；`data-chat-openers` 容器与 `role="group"` 严禁添加 `onKeyDown` 或外层包裹 `<div>`；
   - `composeSongSection` 四行 `useCallback` 逐字锁定；空状态引导文案逐字锁定。
6. `test_component_language.py`：
   - 4 条对话框文案在 `page.tsx` 中各精确出现 `1` 次：`"清空当前聊天界面？（历史记录仍保留）"`、`"删除这段对话及其中的消息？其他对话和分身设定会保留。此操作不可恢复。"`、`"只能上传图片"`、`"图片不能超过 5MB"`；
   - `handleSpeakMessage`、`clearTtsQueue`、`<ChatBubble` 的 `speaking` / `speakDisabled` / `onOpenDiscuss={openDiscussAt}` 精确属性锁定。
7. `test_ergonomics_phase2.py`：
   - `aria-label="停止生成"`、`handleStopGeneration`、`bargeIn`、`bargeInRef.current()`（至少 2 处）、`<VoiceButton` 的 `disabled` 不含 `isLoading`、`<textarea` 的 `max-h-[120px]` 与 `Math.min(el.scrollHeight, 120)`；
   - `handleKeyDown` 与 `handlePeerKeyDown` 双处 IME 保护检查；
   - `createPollGovernor`、5 个工作区 iframe `postEmbedVisibility` 广播、`.chat-toast` 位于 `data-chat-panel` 内部。
8. `test_ui_closeout_cost_hint.py`：
   - `ChatModelFooter` 全部状态变量、属性文案、`className="readout font-normal"` 计费数字，以及含 `border-t border-[color:var(--carve)] pt-2` 的容器行紧邻下一行必须是 `<span className="shrink-0 max-md:hidden">Enter 发送，Shift + Enter 换行</span>`。
9. `test_desk_contract_frontend.py`、`test_ui_batch1_rsi.py`、`test_gallery_themes_frontend.py`、`test_mobile_chat_fix.py`：
   - `chat-shell relative flex flex-col h-dvh overflow-clip`、`desk-edge`、`aria-controls="desk-panel"` 先于 `aria-label="朗读"`、`deskAutoOpens(window.innerWidth)` 唯一；
   - `<span ... className="gallery-reading-veil" />` 先于 `chat-message-layer` 且均在 `data-chat-panel` 内；禁止 `@container` 与 `container-type`；
   - `chat-latest` 回到最新按钮位于 `</ChatScrollArea>` 遮罩层闭合 `</div>` 之后、`<Glaze as="footer"` 之前；底部工具栏移动端间距类名（`max-md:pt-2`、`max-md:pb-1.5`、`max-md:py-1.5`）逐项锁定；
   - `<DeskDock` 挂载于 `data-chat-panel` 与 `id="agent-drawer"` 之间；`<CommandPalette` 与 `<ChatMobileNav` 全部属性字面量锁定。
10. `test_discuss_frontend_navigation.py`、`test_novel_chat_create_frontend.py`、`test_novel_chat_feedback_frontend.py`、`test_novel_p2_frontend.py`、`test_studio_frontend_navigation.py`、`test_studio_wo3_polish_frontend.py`、`test_local_watch_frontend.py`、`test_ui_polish_beijing_time.py`、`test_ui_polish_page_contracts.py`、`test_deep_rsi_habit_ergo.py`、`test_song_frontend.py`：
    - `DrawerName` 类型联合顺序（`discuss` 紧邻 `studio` 之前）、7 个抽屉按 `agent -> exchange -> plaza -> settings -> novel -> studio -> discuss` 顺序排列且各带 `drawer-panel`；
    - `openNovelAt`、`openStudioAt`、`openDiscussAt` 路径白名单正则与 `<1200px` 自动收起案头逻辑；
    - 本机观察与工作室通知轮询（`createLocalWatchPoller`、`createStudioNoticePoller`、`10_000` 间隔、依赖数组 `[hydrated, username, refreshList, studioAllowed]`）；
    - 三处北京时间格式化函数调用且禁用设备本地时间 API；`<ComposerImageMenu` 三项菜单与 `<VoiceButton` 录音绑定。

---

## 4. 后端服务去重与死代码瘦身规格（`backend/services/`）

### 4.1 后端源码字面量锁与测试打桩（Monkeypatch）保护清单

下沉公共编排逻辑时，必须严格遵守以下既有测试契约，严禁断钩：

1. 源码字面量契约保护：
   - `claude_agent.py` 与 `domestic_agent.py` 顶层均必须保留 `from services import tool_whispers`（被 `test_ergonomics_phase2.py` 第 1025 行直接断言源码子串，严禁当作未使用导入删除！）、`agent_tool_dispatch` 与 `whisper_state=turn_state.whisper_state`；
   - `domestic_agent.py` 必须保留 `agent_tool_dispatch.execute_agent_tool(` 字面量（被 `test_deep_rsi_intelligence.py` 第 392 行断言）；
   - `claude_agent.py` 必须保留 `if novel_create_enabled(ctx.user):` 与 `if novel_feedback_enabled(ctx.user):`（坏副本自检标记）；
   - `agent_tool_dispatch.py` 必须保留 `from services import tool_whispers`、`whisper_state: dict = field(default_factory=dict)`、`if name not in client_names:` 先于 `tool_whispers.whisper_for_tool(name, whisper_state)`、`yield chat._sse(ev)`、`name != "generate_image"`、`if turn_state.draft_written:`、`if turn_state.feedback_written:`、`(F or (M is not None and K >= M))`（唯一）、`"points": ["讨论群任务卡已备好", "作者在卡片上确认后才建群"],`，以及精确分支头 `elif name in (discuss_intents if discuss_intents is not None else _claude_module()._DISCUSS_CLIENT_INTENTS):`；
   - `tool_autonomy.py` 必须保留从 `services.text_sanitizer` 导入 `strip_invisibles`、`strip_bold`、`strip_control_blocks_linear`、`WHITESPACE_RE`，且不得重新定义 `_build_invisible_table`、`_strip_invisibles`、`_strip_bold`、`_INVISIBLE_TABLE`；
   - `chat_service.py` 必须保留 `_claude_agent_enabled` 紧接 `_domestic_agent_enabled` 再紧接 `image_tool_on = _image_tool_enabled(ctx, state)` 的多行结构（`test_phase_c1_domestic_agent.py` 第 1603 行正则锁）及 `novel.*` 只读导入白名单。
2. 测试 `monkeypatch.setattr` 符号保留契约：
   - `claude_agent` 模块必须保留以下顶层符号并使测试打桩实时生效：`CLAUDE_CLIENT_TOOLS`、`NOVEL_DRAFT_TOOL`、`NOVEL_FEEDBACK_TOOL`、`_CITY_PRIVACY_RESULT`、`_TOOL_LIMIT_RESULT`、`_IMAGE_LIMIT_RESULT`、`_CLIENT_INTENTS`、`_NOVEL_CLIENT_INTENTS`、`_DISCUSS_CLIENT_INTENTS`、`_now`、`_wait_task`、`_song_turn_enabled`、`_song_project_block`、`_agent_messages`、`client_tools_for_turn`、`agent_total_seconds`、`open_agent_stream`、`_stream_claude_agent`、`stream_claude_agent`。
   - `domestic_agent` 模块必须保留以下顶层符号并使测试打桩实时生效：`_now`、`_clock`、`_wait_task`、`_platform_client`、`_agent_messages`、`domestic_tools_for_turn`、`agent_total_seconds`、`open_openai_agent_stream`、`stream_domestic_agent`、`web_search`、`fetch_card`、`_resolve_web_tool`。
   - 实现铁律：`agent_turn_common.py` 中的公共函数凡涉及等待异步任务、获取时钟、构建消息、读取写歌块，一律由调用方显式传入当前模块的 `wait_task=_wait_task`、`now_fn=_now`（或 `_clock`）、`messages_fn=_agent_messages`、`song_block_fn=...`，确保任何针对 `claude_agent.*` 或 `domestic_agent.*` 的 `monkeypatch` 100% 穿透生效。

### 4.2 确凿死代码与完全重复函数直删清单

1. `backend/services/domestic_agent.py`：
   - 删除未调用死函数 `_studio_projects_text`（L456-L475，20 行；全仓实际调用的是 `unified_tools._studio_projects_text`，此处为早期遗留孤儿）；
   - 删除完全重复函数 `_clear_pulse_studio_cache`（L478-L493，16 行；与 `agent_tool_dispatch.clear_pulse_studio_cache` 抽象语法树 100% 一致，直接像 `claude_agent.py` 一样传 `clear_pulse_cache=agent_tool_dispatch.clear_pulse_studio_cache`）；
   - 删除未使用导入 `from services.image_tool import validate_image_tool_call`（L26）。
2. `backend/services/claude_agent.py`：
   - 删除未使用导入 `import json`（L10），将 L26 `from services.image_tool import anthropic_image_tool, validate_image_tool_call` 精简为 `from services.image_tool import anthropic_image_tool`。
3. `claude_agent.py`（L544-L551）、`domestic_agent.py`（L250-L257）、`agent_tool_dispatch.py`（L207-L214）三处逐字相同的 `_load_ext_intent_bridge` 合并为 `agent_turn_common.load_ext_intent_bridge()` 单一实现。
4. `backend/services/tool_autonomy.py`：
   - 删除全仓零引用的死常量 `HIGH_CONFIDENCE_NUDGE_ISSUES`（L1886-L1890，5 行）。

### 4.3 `backend/services/agent_turn_common.py` 跨引擎公共编排接口契约

新建轻量模块 `backend/services/agent_turn_common.py`（目标控制在 `250~300` 有效行以内），承接 `claude_agent.py` 与 `domestic_agent.py` 高度对称的 8 组回合编排逻辑：

1. `load_ext_intent_bridge() -> Any | None`
   - 优先查 `sys.modules.get("services.ext_intent_bridge")`，未命中再延迟导入 `from services import ext_intent_bridge`，失败返 `None`。注意：仅在 `CHLOE_EXTERNAL_TOOLS == "1"` 分支内调用，保证默认 `"0"` 时零外部模块导入。
2. `async def collect_turn_context_parts(ctx, state, *, song_block_fn, default_tool_names_fn, dynamic_enabled: bool = True) -> list[str]`
   - 统一拼装北京时间头 `（当前北京时间：YYYY年M月D日 周X HH:MM）`、`await song_block_fn(ctx, state)`，以及在 `dynamic_enabled and not crisis and mode == "friend" and not forbid_reason` 条件下严格按 `950` 字符总预算（其中自主简报上限 `360` 字符）顺序收集 `workspace_pulse.collect_workspace_pulse`、`habit_memory.extract_turn_habit_guidance`、严格校验 `raw_snap.get("owner") == user_id` 的脉搏快照、`runtime_evolution.load_evolution_state(user_id)` 与 `tool_autonomy.build_autonomy_brief`。
   - `claude_agent._agent_messages` 与 `domestic_agent._agent_messages` 各自保留原函数签名，调用本函数拿到文本片段列表后分别组装为 Anthropic `[{"type": "text", ...}]` 内容块（含图片缩放分支）与 OpenAI 换行拼接字符串。
3. `async def prepare_turn_preface(ctx, state, *, chat, deadline: float, wait_task, heartbeat_seconds: float, now_fn, budget_exc_cls, out: dict) -> AsyncIterator[str]`
   - 统一执行 `get_pending` -> 若存在则 `clear_pending` -> `ctx.has_image` 时置 `mode = "friend"` 否则 `detect_mode` -> `_ensure_active_conversation` -> 超时抛 `budget_exc_cls()` -> 写入 `state.trace["mode"] = mode` 与 `out["mode"] = mode`，期间逐帧透传 `wait_task` 心跳事件。
4. `def evaluate_turn_tool_gate(ctx, state, *, mode: str, crisis: bool, candidate_names: set[str], check_policy: bool = True) -> tuple[bool, str, dict[str, bool] | None]`
   - 统一执行危机/镜子前置门控（`crisis` 返 `(True, "crisis", ...)`，`mode == "mirror"` 返 `(True, "mode_mirror", ...)`）及朋友模式下的 `agent_intent_policy.should_forbid_tools` + `tool_autonomy.evaluate_tool_gate` 协同裁决（绝不放行 `"crisis"` 与 `"mode_mirror"`），同步写入 `state.trace["agent_forbid_reason"]` 与 `state._autonomy_tool_names`。
5. `async def prefetch_messages_and_external_catalog(ctx, state, *, messages_fn, crisis: bool, mode: str, forbid_reason: str, deadline: float, wait_task, heartbeat_seconds: float, budget_exc_cls, out: dict) -> AsyncIterator[str]`
   - 严格检查 `os.getenv("CHLOE_EXTERNAL_TOOLS", "0") == "1"` 且非危机、非镜子；满足时才延迟导入 `external_tools_store` 并发起 `list_active_tools_for_turn(ctx.user)` 与 `messages_fn(ctx, state)` 并发重叠预取；在 `finally:` 中对未完成预取任务执行 `cancel()` + `with anyio.CancelScope(shield=True): await asyncio.gather(ext_prefetch_task, return_exceptions=True)` 安全收割防泄漏；结果写入 `out["messages"]`、`out["ext_catalog"]`、`out["ext_health_map"]`、`out["ext_eligible"]`。
6. `def apply_external_tools_for_turn(ctx, state, turn_state, *, messages: list, tools: list, client_names: set[str], ext_catalog: list, ext_health_map: dict, forbid: bool, forbid_reason: str, mode: str, crisis: bool, schema_kind: str) -> tuple[list, set[str], bool]`
   - `schema_kind` 取 `"anthropic"` 或 `"openai"`。统一执行：当 `forbid` 且非危机/镜子时调 `evaluate_external_intent_override`；放行后调 `collect_user_habits_for_external` + `adapt_pulse_and_habits_for_external(user=ctx.user)` 属主隔离适配；调 `resolve_followup_intent_query` 做追问查询扩展；调 `discover_relevant_tools(max_k=8)`；按 `schema_kind` 注入外部工具 schema 与 `search_external_tools`；调 `build_external_tools_prompt_brief` 并经 `_strip_bold_text` 净化后同步追加到 `state.sys_prompt_final` 与 `messages[0]["content"]`。
7. `resolve_hallucinated_external_call(...)`、`record_external_guidance_turn(...)` 与 `extend_tools_after_external_search(tools, client_names, *, turn_state, schema_kind)`
   - 统一处理模型幻觉外部工具名时的 `resolve_external_tool_call_name` 自动修复（`exact`/`repaired` 命中已授权表）与 `suggest_search`/`ambiguous` 零加粗中文引导回填（计入 4 次工具预算与 `_count_tool_error(state)` 并写入 `turn_tool_trace`），以及 `search_external_tools` 执行后按 `schema_kind` 动态扩充本轮可见工具表。
8. 回合收尾与自纠共享辅助：
   - `try_prepare_autonomy_nudge(...)`：统一完成度评估（`evaluate_completion_quality` + `should_trigger_autonomy_nudge`）、`agent_autonomy_nudges` 计数与确认卡摘要重置（`state.full_response = card_summaries`、`visible_chars = 0`、`delivered = bool(turn_cards or image_path)`）；
   - `deliver_turn_song_card(...)`、`save_turn_delivered(...)`、`maybe_record_turn_evolution(...)`、`cleanup_unpersisted_turn_image(...)`：统一写歌尾卡投递、`CancelScope(shield=True)` 响应落库与图片摘要回写、回合进化记录及 `finally` 未落库生成图释放删除。

后端双引擎去重预期净收益：`claude_agent.py` 与 `domestic_agent.py` 合计删减约 `580~660` 有效行，扣除新增 `agent_turn_common.py` 约 `260~300` 有效行，双引擎编排层真实净减 `300~360` 有效行。

### 4.4 其余后端服务定点去重清单

1. `backend/services/tool_autonomy.py`（基线 `2,029` 总行 / `1,843` 有效行）：
   - `repair_tool_call`（L1242-L1678）内部存在 `18` 处高度同构的 `12` 行拒绝返回字典（固定包含 `accepted: False`、`tool_name`、`repaired_from`、`arguments`、`repairs_applied`、`recoverable`、`retry_suggested`、`error_message`、`recovery_hint`、`requires_confirmation_card`）；
   - 提炼模块内私有构造函数 `_reject_tool_call(...)` 并删除死常量 `HIGH_CONFIDENCE_NUDGE_ISSUES`，在不压行、不改任何返回字段与提示文案的前提下，可真实净减 `125~150` 有效行。
2. `backend/services/agent_tool_dispatch.py`（基线 `1,605` 总行 / `1,496` 有效行）：
   - 提取 `_load_ext_intent_bridge` 至 `agent_turn_common.py`；
   - 将只读小说分支体（L1131-L1157）与只读讨论群分支体（L1183-L1209）的 `chat.run_slow(chat.execute_intent, ...)` + 心跳等待 + 卡片/文本错误记账提取为内部异步生成器 `_execute_readonly_intent(...)`（严格保留 `elif name in (discuss_intents ...):` 原行标记以通过 `test_discuss_chat_claude.py` 自检）；
   - 将 `web_tools`（L1512-L1530）与 `client_intents`（L1567-L1585）的卡片任务执行与计费标记提取为内部异步生成器 `_execute_card_task(...)`；
   - 预期真实净减 `35~45` 有效行。
3. `backend/services/chat_service.py`（基线 `2,210` 总行 / `1,944` 有效行）：
   - 仅限对 `_run_chat_with_image_tool` 与 `run_chat` 两处重复的异常兜底意图识别及天气 pending 取消匹配提取轻量私有辅助（预期净减 `15~25` 有效行），严禁改动双代理路由相邻结构。

---

## 5. Stage 2 三轮 ZL-RSI 进化目标、门禁体系与停机规则

### 5.1 隔离沙箱目录契约（`~/work/chloe-deep-slim-rsi/`）

1. 冻结区（权限 `444`，由 `eval/frozen_manifest.sha256` 哈希锁定，全程严禁任何代理改动）：
   - `rsi_policy.md`
   - `eval/eval_runner.py`
   - `eval/gate.py`
   - `eval/diff_controls.py`
   - `eval/frozen_manifest.sha256`
2. 可改区：
   - `candidates/r{N}-{axis}/`：每轮独立完整快照副本，严禁原地直接改 `engine/` 或云端工作树 `~/work/Chloe-slim-closeout-wt/`；
   - `state/lessons.md`（上限 20 条，满额先淘汰过时条目）。
3. 生效与归档区（仅协调者在双绿灯通过后经 `gate.py` 原子写入）：
   - `archive/v000/`（Wave 1 合流完成后由协调者使用 `python3 eval/gate.py --init-v000 ~/work/Chloe-slim-closeout-wt` 灌入并运行 `--baseline` 锁定基线）；
   - `engine/`、`archive/v001..v003/`、`state/baseline.json`、`state/dev_failures.json`、`state/ledger.jsonl`。

### 5.2 三轮单轴递进目标（快照副本单步控幅）

| 轮次 | 候选命名建议 | 允许改动范围 | 核心动作 | 单轮验收目标 |
| --- | --- | --- | --- | --- |
| Round 1 | `r1-frontend-slim` | `frontend/app/page.tsx`、删除 `frontend/lib/usePrefersReducedMotion.ts`（可选 `frontend/lib/ttsChunks.ts`） | 删除 18 项死符号及关联未渲染私聊/匹配/菜单死代码，保留 2 项契约锁定函数并无屏蔽消警，合并 3 处 ASR 识别重复逻辑，删除孤儿 Hook 文件 | `page.tsx` ESLint 警告从 `24` 降至 `0`；零新增 `eslint-disable`；全集有效代码行真实净减 `>= 280` 行 |
| Round 2 | `r2-agent-turn-dedup` | 新增 `backend/services/agent_turn_common.py`，修改 `claude_agent.py`、`domestic_agent.py`、`agent_tool_dispatch.py` | 下沉双引擎 8 组公共回合编排逻辑与 `_load_ext_intent_bridge`，删除 `domestic_agent` 死函数 `_studio_projects_text`、重复 `_clear_pulse_studio_cache` 与双引擎死导入，保留全部 `monkeypatch` 钩子与源码字面量锁 | 较 Round 1 冠军再真实净减有效代码行 `>= 260` 行（累计净减 `>= 540` 行）；双引擎离线回归与外部工具默认关闭铁律 100% 全绿 |
| Round 3 | `r3-service-autonomy-slim` | `backend/services/tool_autonomy.py`、`agent_tool_dispatch.py`（可选 `chat_service.py`） | 收敛 `repair_tool_call` 18 处重复拒绝字典为 `_reject_tool_call`，删除 `HIGH_CONFIDENCE_NUDGE_ISSUES` 死常量，合并 `agent_tool_dispatch` 只读意图与卡片执行公共体 | 较 Round 2 冠军再真实净减有效代码行 `>= 110` 行（三轮累计真实净减 `650~800+` 有效行，`page.tsx` 保持 `0` 警告） |

### 5.3 机械硬门禁与单轮净增益判定（`gate.py`）

任一候选执行 `python3 eval/gate.py --check <cand_dir>` 时，以下硬红线任一失败即刻判 `REJECT`：
1. `frozen_integrity`：`eval/frozen_manifest.sha256` 校验全过且 `eval/` 无未登记额外脚本。
2. `non_empty_candidate`：候选目录真实存在且包含完整受控源码树与测试集，扫描文件数与实跑测试数均严格 `> 0`（防空集/截断/静默假绿）。
3. `whitelist_and_tests_immutable`：除 Stage 2 允许修改的白名单文件外，其余所有受控业务文件、Wave 1 新增文件、`backend/tests/*`、`frontend/lib/` 下全部 `*.test.mjs` 与配置文件逐字节无篡改。
4. `five_zero_touch_redlines`：5 个零触碰红线文件 SHA-256 与冻结值 100% 一致。
5. `policy_and_ext_default`：`policy_char_count() == 1092`，且所有受检文件中 `CHLOE_EXTERNAL_TOOLS` 默认值均为 `"0"`（不存在默认 `"1"` 或强开逻辑）。
6. `zero_bold_and_bom`：`frontend/app/page.tsx` 保留 UTF-8 BOM，受改与新增文件全部通过零加粗扫描。
7. `anti_cheat_style`：零语句拼合分号压行、零新增 `> 160` 字符长行、注释行与 Python 文档字符串留存率满足防刷分下限、`eslint-disable` 总数 `<=` 基线。
8. `frontend_static_and_unit`：`npx tsc --noEmit` 退出码 `0`、`npx eslint` 零错误且警告总数 `<=` 当前冠军、`node --test` 前端单测全过。
9. `backend_compile_and_pytest`：`compileall` 退出码 `0`，且覆盖前端契约、双引擎运行时、外部工具演进、工具自主性与接线的全量离线 `pytest` 回归簇 `0 failed, 0 errors`。
10. `monotonic_net_gain`（相对当前 `state/baseline.json`）：
    - `cand_effective_loc <= base_effective_loc` 且 `cand_eslint_warnings <= base_eslint_warnings`（双向零退化）；
    - 且至少满足：`base_effective_loc - cand_effective_loc >= 40`，或（`cand_effective_loc <= base_effective_loc` 且 `base_eslint_warnings - cand_eslint_warnings >= 10`）。

### 5.4 双绿灯晋升与强制停机边界

1. 双绿灯晋升制：仅当 ① `python3 eval/gate.py --check <cand_dir>` 输出 `verdict: PASS`，且 ② 全新冷启动独立 `Skeptic`（仅加载 `kernel_b.md` + `c3` 卡，不带主会话历史）核验候选 `diff` 无压行、无删注释充数、无断钩风险并给出 `VERDICT: APPROVE` 时，协调者方可调用 `python3 eval/gate.py --promote <cand_dir>` 晋升快照，必要时可用 `python3 eval/gate.py --rollback` 一键回退至上一归档版本。
2. 强制停机规则：
   - 本阶段最多执行 `3` 轮候选迭代；
   - 连续 `2` 轮无候选获得双绿灯晋升，立即停机并向人类如实汇报实测瓶颈，严禁自行开启第 4 轮或擅自调低门禁；
   - 凡涉及修改 `rsi_policy.md`、调整 `eval/*.py` 任何阈值、放宽文件白名单、修改既有测试断言或将冠军快照正式合入工作树提交主干，一律停步交人工拍板。
