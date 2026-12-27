# Chloe Deep RSI v3 阶段 3 独立代码复核报告（第 2 轮终审，04-review）

**VERDICT: APPROVE**

> **第 2 轮复核结论摘要**：本次复核在全新上下文与隔离工作树 `/tmp/chloe-deep-rsi-review-r2`（基线 `origin/main @ 7d770163e04c631f41f804a88ca4122c585c3f9f`）中独立完成。第 1 轮（`.review/04-review-r1.md`）唯一的 `P1 Must-Fix` 缺陷（`reconcileReplyBubbles` 漏认 `Message.cardData`/`generatedImage`/`imageGenerationRetry` 导致 `travel_plan` 等空文案单卡气泡在 `finalize`/`abort` 时被误删）已在 `frontend/lib/habitFlow.ts` 中彻底闭环修复，并在 `backend/tests/test_deep_rsi_habit_ergo.py` 中补充了高质量非恒真回归测试。独立审计 `frontend/components/ChatBubble.tsx` 中 `Message` 接口全部 17 个字段及全前端消息写入点（`page.tsx`、`useConversations.ts`、`localWatch.ts`、`studio.ts`）确认无新的遗漏渲染字段；7 个修改的跟踪文件与第 1 轮逐字节完全一致（`baseline.sha256` 未变，冻结文件零改动）；全前端零加粗（`hits=0`）、`page.tsx` UTF-8 BOM（`efbb bf`）、82 条后端定向 pytest、Node 独立运行时验证、`tsc`/`eslint`（0 error / 26 warning）及第 2 轮新增 M8–M10 非等价变异（3/3 击杀，累计 M1–M10 共 10/10 击杀）全部通过。未发现任何新的阻塞性问题，准予 **APPROVE**。

---

## 1. 第 2 轮基线、白名单与零改动复核

- **隔离副本路径**：`/tmp/chloe-deep-rsi-review-r2`（仅使用工作目录内落盘文件与规范产物，未触碰 `~/work/Chloe` 源码、未触碰任何 `holdout_*` 或外部业务目录；仅经由预设只读软链 `backend/.venv` 与 `frontend/node_modules` 执行验证）。
- **基线提交（`git rev-parse HEAD`）**：`7d770163e04c631f41f804a88ca4122c585c3f9f`（`origin/main @ 7d77016`）。
- **补丁基线一致性**：
  - `.review/baseline.sha256`：`77f66b3bc2c530ff1e391e29b41cbad5407395be697437cbf0027c93bbc622b4  /tmp/chloe-deep-rsi-review-r2/.review/diff.patch`（与第 1 轮 `04-review-r1.md` 记录逐字符一致）。
  - `git -C /tmp/chloe-deep-rsi-review-r2 diff | sha256sum`：`77f66b3bc2c530ff1e391e29b41cbad5407395be697437cbf0027c93bbc622b4`（完全一致）。
- **变更白名单与冻结文件校验**：
  - `git diff --name-only` 仅包含 7 个白名单跟踪文件：
    1. `backend/services/claude_agent.py`
    2. `backend/services/domestic_agent.py`
    3. `backend/services/unified_intent.py`
    4. `frontend/app/page.tsx`
    5. `frontend/components/CommandPalette.tsx`
    6. `frontend/components/desk/DeskFrame.tsx`
    7. `frontend/lib/ergo.ts`
  - `git status --porcelain` 新增未跟踪文件仅包含白名单产物（`backend/services/context_resolver.py`、`backend/services/habit_memory.py`、`backend/tests/test_deep_rsi_habit_ergo.py`、`backend/tests/test_deep_rsi_intelligence.py`、`frontend/lib/habitFlow.ts`、`docs/tasks/2026-12-27-chloe-deep-rsi/`）及审核目录/只读环境软链（`.review/`、`backend/.venv`）。
  - 冻结文件（`backend/services/agent_intent_policy.py`、`backend/services/tool_whispers.py`、全部既有 `backend/tests/*.py`、DB schema/迁移、依赖与 lockfile）零改动。
- **前端红线复核**：
  - `head -c 3 frontend/app/page.tsx | xxd`：`00000000: efbb bf`（保留 UTF-8 BOM，退出码 `0`）。
  - 全 `frontend/`（排除 `node_modules`/`.next`，共扫描 174 个 `.ts`/`.tsx`/`.js`/`.jsx`/`.css`/`.scss`/`.html`/`.mdx` 文件）零加粗扫描（覆盖 `font-medium`/`font-semibold`/`font-bold`/`font-extrabold`/`font-black`、`font-weight >= 500`、`<b>`/`<strong>`）：`scanned_files=174 hits=0`（退出码 `0`）。
- **变异恢复后完整性终检**：
  - `(cd /tmp/chloe-deep-rsi-review-r2 && sha256sum -c .review/files.sha256)`：13/13 文件全部 `OK`（退出码 `0`）。
  - `git -C /tmp/chloe-deep-rsi-review-r2 diff > /tmp/chloe-deep-rsi-review-r2/.review/after.patch` 后校对：
    - `sha256sum .review/after.patch` = `77f66b3bc2c530ff1e391e29b41cbad5407395be697437cbf0027c93bbc622b4`，与 `.review/baseline.sha256` 逐字节一致；
    - `diff -u .review/diff.patch .review/after.patch` 无任何输出（退出码 `0`）。
  - 恢复后复跑 `tests/test_deep_rsi_habit_ergo.py tests/test_deep_rsi_intelligence.py`：`32 passed in 3.83s`（退出码 `0`）。

---

## 2. 第 1 轮 Must-Fix [P1] 深度闭环核查

### 2.1 修复代码审阅

1. **`frontend/lib/habitFlow.ts`（`BubbleLike` / `CARD_FIELDS` / `hasNonEmptyCard` / `hasSubstantialContent` / `reconcileReplyBubbles`）**：
   - `BubbleLike`（L127-144）已补充可选字段 `cardData?: unknown`、`generatedImage?: unknown`、`imageGenerationRetry?: unknown`，对齐 `ChatBubble.tsx` 的 `Message` 契约。
   - `CARD_FIELDS`（L1416-1435）已补齐 `"cardData"`、`"card_data"`、`"generatedImage"`、`"generated_image"`、`"imageGenerationRetry"`、`"image_generation_retry"`（驼峰与蛇形双兼容）。
   - `hasNonEmptyCard`（L1396-1402）仅对非空白字符串或 `Object.keys(value).length > 0` 的非数组对象返回 `true`；对空 `{}`、空数组 `[]`、纯空白/零宽空白、 `null`、`undefined` 均返回 `false`，确保空壳气泡仍被可靠清理。
   - `cloneValue`（L1372-1392）对数组、普通对象、`Date` 实例（`new Date(value.getTime())`）执行深拷贝并处理循环引用，`reconcileReplyBubbles`（L1480-1536）不修改任何入参数组或对象，且统一通过 `clearStreamingMarkers` 清除 `isTyping`/`generationStatus`/`isStreaming`/`streaming`/`status:"typing"`。

2. **`backend/tests/test_deep_rsi_habit_ergo.py` 新增回归测试（L301-328）**：
   - `test_reconcile_reply_bubbles_preserves_chloe_message_card_and_image_payloads` 构造了真实 `Message` 载荷组合：`travel`（`content: ""`, `isTyping: true`, `generationStatus: "规划中"`, `cardData: { subtype: "travel_plan", ... }`）、`genimg`（`generatedImage`）、`retryimg`（`imageGenerationRetry`）以及全空对象 `empty-cards`（`cardData: {}, generatedImage: {}, imageGenerationRetry: {}`）。
   - 分别执行 `finalize`（`keepError: true`）与 `abort`，精确断言保留 ID 序列为 `["u1", "travel", "genimg", "retryimg"]`（非恒真，明确验证 `empty-cards` 被剔除）、`isTyping === false`、`generationStatus` 已删除、且原输入 `msgs[1].isTyping === true`（验证不可变性）。

### 2.2 `ChatBubble.tsx` `Message` 接口全字段独立审计表

逐一核查 `frontend/components/ChatBubble.tsx:301-319` 中 `Message` 的全部 17 个字段，并交叉追踪 `frontend/app/page.tsx`、`frontend/lib/useConversations.ts`、`frontend/lib/localWatch.ts`、`frontend/lib/studio.ts` 的所有消息写入分支：

| # | `Message` 字段 | 类型 | 渲染逻辑（`ChatBubble.tsx`） | 实际写入点 | `role === "assistant"` 且 `content === ""` 时能否独立渲染？ | `reconcileReplyBubbles` 处理与判定 |
|---|---|---|---|---|---|---|
| 1 | `id` | `string` | 动画判断与删除回调键 | 全部消息源 | 否（标识符） | 用于目标匹配与非空 `id.trim()` 助手气泡去重（保最后一条） — **OK** |
| 2 | `dbId` | `number?` | 传给 `onDelete` | `useConversations.ts`、`localWatch.ts`、`studio.ts` | 否（数据库主键） | 透传保留 — **OK** |
| 3 | `role` | `"user" \| "assistant"` | 区分左右气泡与能力 | 全部消息源 | 非助手消息不参与清理 | `msg.role !== "assistant"` 直接原样克隆保留 — **OK** |
| 4 | `content` | `string` | L506-516 正文渲染（排除 `"[发了一张图片]"`） | 全部消息源 | 文本主载体 | `hasNonEmptyText`（剥离零宽字符 `\u200b-\u200d\ufeff` 后判非空） — **OK** |
| 5 | `timestamp` | `Date` | L425 `formatBeijingTime` | 全部消息源 | 否（时间戳） | `cloneValue` 正确深克隆为 `new Date(t)` — **OK** |
| 6 | `isTyping` | `boolean?` | L506 打字光标/占位 | `page.tsx:2164,2285` | 瞬态流式标记 | `clearStreamingMarkers` 置 `false`；无实质内容时移除空壳 — **OK** |
| 7 | `isDivider` | `boolean?` | L456-463 分隔线（渲染 `message.content`） | 当前代码库无写入点 | 仅在带 `content` 文本时有意义 | 若有 `content` 由 `hasNonEmptyText` 保留；无写入路径 — **OK** |
| 8 | `imageUrl` | `string?` | L484 `!isUser` 渲染 `<GeneratedImage>` | `page.tsx:2384`、`useConversations.ts:84` | **是**（AI 生成图） | 位于 `MEDIA_URL_FIELDS`（`"imageUrl"`），非空即保留 — **OK** |
| 9 | `referenceImageUrls` | `string[]?` | L402-409 仅 `isUser` 分支渲染 | `page.tsx:2157,2337`、`useConversations.ts:85` | 否（仅用户消息渲染） | 用户消息无条件保留 — **OK** |
| 10 | `localReferenceImageUrls` | `string[]?` | L406 仅 `isUser` 分支渲染 | `page.tsx:2158` | 否（仅用户消息渲染） | 用户消息无条件保留 — **OK** |
| 11 | `generatedImage` | `{ width; height; model }?` | L484 配合 `imageUrl` 传给 `<GeneratedImage>` | `page.tsx:2385` | 协同 `imageUrl`（防御性独立保留） | 已加入 `CARD_FIELDS`（含 `generated_image`），非空对象保留、空 `{}` 清理 — **OK** |
| 12 | `generationStatus` | `string?` | L501-503 加载中旋转提示 | `page.tsx:2166,2286,2350,2373` | 瞬态加载态（流结束后必清） | `clearStreamingMarkers` 显式 `delete`；仅含此项的空壳被正确清理 — **OK** |
| 13 | `replyModelLabel` | `string?` | L477-480 顶部“由你的模型回复”元标签 | `page.tsx:2318` | 否（纯头部元标，首字前中止应作为空壳清理） | 不视作实质正文，避免首字前中止留下空白头部壳 — **OK** |
| 14 | `imageGenerationRetry` | `ImageGenerationRetry?` | L521-527 渲染“重新生成/重新修改”按钮 | `page.tsx:2502` | **是**（独立重试按钮） | 已加入 `CARD_FIELDS`（含 `image_generation_retry`），非空对象保留、空 `{}` 清理 — **OK** |
| 15 | `cards` | `CardData[]?` | L519 逐个渲染 `<ChatCard>` | `page.tsx:2427`、`useConversations.ts:88` | **是**（追加式工具卡片） | 位于 `MEDIA_LIST_FIELDS`（`"cards"`），`length > 0` 保留、`[]` 清理 — **OK** |
| 16 | `cardData` | `CardData?` | L518 渲染 `<ChatCard>` | `page.tsx:2476`（含 `travel_plan` 时 `content: ""`） | **是**（单卡消息） | 已加入 `CARD_FIELDS`（含 `card_data`），非空对象保留、空 `{}` 清理 — **OK** |
| 17 | `pendingTtsText` | `string?` | L530-544 渲染 `[帮我读]/[不用]` 按钮 | 仅 `page.tsx:2476`：`content: tip, cardData: card, pendingTtsText: tip \|\| undefined` | **否**（实际路径中必然与非空 `content` 及 `cardData` 同时存在，`tip === ""` 时为 `undefined`） | 无独立出现于 `content === ""` 的路径，无漏删风险 — **OK** |

**审计结论**：`Message` 全部 17 个字段无任何遗漏，`CARD_FIELDS`、`MEDIA_URL_FIELDS` 与 `MEDIA_LIST_FIELDS` 已完整覆盖 Chloe 所有可在 `content === ""` 时独立渲染的助手消息载荷。

---

## 3. 第 2 轮独立复跑验证记录

### 3.1 后端定向 pytest（5 个核心套件）
- **命令**：
  ```bash
  cd backend && .venv/bin/python -m pytest -q \
    tests/test_deep_rsi_habit_ergo.py \
    tests/test_deep_rsi_intelligence.py \
    tests/test_ergonomics_phase2.py \
    tests/test_ui_batch1_rsi.py \
    tests/test_ui_polish_page_contracts.py
  ```
- **退出码**：`0`
- **关键输出**：`82 passed in 12.41s`。

### 3.2 Node 独立验证 `reconcileReplyBubbles` 真实混合场景
- **验证覆盖**：在同一会话消息数组中混合放入历史 `travel_plan`（`cardData`）、历史生成图（`imageUrl` + `generatedImage`）、仅含 `generatedImage` 元数据消息、`imageGenerationRetry`、三种蛇形变体（`card_data`/`generated_image`/`image_generation_retry`）、全空对象（`{}`）、空数组与零宽空白/`null`/`undefined`、以及当前流式 `travel_plan`（`isTyping: true`, `isStreaming: true`, `status: "typing"`, `generationStatus: "正在查路线"`, `timestamp: Date`）与空 `typing` 占位气泡，分别执行 `finalize` 与 `abort`。
- **退出码**：`0`
- **关键输出**：
  ```json
  {
    "finIds": ["u1", "hist-travel", "u2", "hist-img", "hist-img-meta-only", "hist-retry", "hist-snake", "hist-snake-img", "hist-snake-retry", "u3", "cur-travel"],
    "abtIds": ["u1", "hist-travel", "u2", "hist-img", "hist-img-meta-only", "hist-retry", "hist-snake", "hist-snake-img", "hist-snake-retry", "u3", "cur-travel"],
    "curFinTyping": false,
    "curFinStreaming": false,
    "curFinHasStatus": false,
    "curFinHasGenStatus": false,
    "curFinDateOk": true,
    "curAbtTyping": false,
    "curAbtHasGenStatus": false,
    "immutabilityOk": true
  }
  ```
  验证确认：全部历史与当前非空卡片/图像/重试气泡在 `finalize` 与 `abort` 下均完整保留，空 `{}`/`[]`/零宽空白/`typing` 空壳全部清理，流式状态位全部清除，`Date` 实例正确深拷贝，入参数组及嵌套对象零突变。

### 3.3 前端 TypeScript 与 ESLint 检查
- **命令**：
  ```bash
  cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38
  ```
- **退出码**：`0`
- **关键输出**：`tsc --noEmit` 0 errors；`eslint --max-warnings=38` 输出 `26 problems (0 errors, 26 warnings)`（均在既有基线警告阈值 38 以内，`habitFlow.ts` 及改动处零 error/零新增 warning）。

---

## 4. 第 2 轮定向非等价变异验证表（M8–M10）

全部 3 处第 2 轮定向变异均在隔离副本内逐一施加（单次仅激活 1 处变异）、验证以非 0 退出码与真实 `AssertionError` 击杀，并立即逐字节恢复且校验 SHA-256（`ccaf6116b2ae865973a04eec1289830958adfcf7550a1e8a13ead3ac68ea57ac`）。

| 编号 | 变异位置与修改内容（原代码 → 变异代码） | 对应测试命令 | 退出码 | 失败用例与断言错误 | 状态 | 恢复校验 |
|---|---|---|---|---|---|---|
| **M8** | `frontend/lib/habitFlow.ts:1418`：从 `CARD_FIELDS` 移除 `"cardData"` | `cd backend && .venv/bin/python -m pytest -q tests/test_deep_rsi_habit_ergo.py -k "preserves_chloe_message_card"` | `1` | `test_reconcile_reply_bubbles_preserves_chloe_message_card_and_image_payloads`（`AssertionError: assert ['u1', 'genimg', 'retryimg'] == ['u1', 'travel', 'genimg', 'retryimg']`） | **KILLED** | `sha256sum` 逐字节 OK |
| **M9** | `frontend/lib/habitFlow.ts:1420,1422`：从 `CARD_FIELDS` 移除 `"generatedImage"` 与 `"imageGenerationRetry"` | `cd backend && .venv/bin/python -m pytest -q tests/test_deep_rsi_habit_ergo.py -k "preserves_chloe_message_card"` | `1` | `test_reconcile_reply_bubbles_preserves_chloe_message_card_and_image_payloads`（`AssertionError: assert ['u1', 'travel'] == ['u1', 'travel', 'genimg', 'retryimg']`） | **KILLED** | `sha256sum` 逐字节 OK |
| **M10** | `frontend/lib/habitFlow.ts:1399`：`hasNonEmptyCard` 中将 `return Object.keys(value).length > 0;` 改为 `return true;`（把空 `{}` 当非空） | `cd backend && .venv/bin/python -m pytest -q tests/test_deep_rsi_habit_ergo.py -k "preserves_chloe_message_card"` | `1` | `test_reconcile_reply_bubbles_preserves_chloe_message_card_and_image_payloads`（`AssertionError: assert ['u1', 'travel', 'genimg', 'retryimg', 'empty-cards'] == ['u1', 'travel', 'genimg', 'retryimg']`） | **KILLED** | `sha256sum -c .review/files.sha256` 13/13 OK |

---

## 5. 第 1 轮复核摘要与 M1–M7 记录留存（引用自 `.review/04-review-r1.md`）

经第 2 轮校验，第 1 轮审查涉及的全部 7 个跟踪改动文件（`claude_agent.py`、`domestic_agent.py`、`unified_intent.py`、`page.tsx`、`CommandPalette.tsx`、`DeskFrame.tsx`、`ergo.ts`）与后端新增文件（`habit_memory.py`、`context_resolver.py`、`test_deep_rsi_intelligence.py`）在本轮均保持未改动，`.review/baseline.sha256` 与 `.review/files.sha256` 核验一致；故第 1 轮除 P1 外的全部 PASS 项（14 个后端测试套件 408 passed、sanitizer 真实委托 spy、40k 线性耗时 35.96ms、90 城天气校验 0 误伤、`claude_agent` 默认门控关闭零变化、`domestic_agent` `client_names` 先于轻语、保活 iframe、快捷键放行、`DeskFrame` 420px 对齐与 1280px 单行导航等）与 M1–M7 变异击杀记录继续有效：

| 编号 | 第 1 轮变异摘要 | 对应测试过滤 | 第 1 轮结果 | 第 2 轮文件状态核验 |
|---|---|---|---|---|
| **M1** | `habit_memory.py:784` 去除 `_BENIGN_CRISIS_IDIOM_RE` 无害语境掩蔽 | `test_deep_rsi_intelligence.py -k "implicit_crisis"` | **KILLED**（退出码 1） | 文件未改动，`files.sha256` OK |
| **M2** | `unified_intent.py:255-256` 回退天气城市严格校验 | `test_deep_rsi_intelligence.py -k "weather_city"` | **KILLED**（退出码 1） | 文件未改动，`baseline.sha256` 一致 |
| **M3** | `domestic_agent.py:867-877` 将 `whisper_for_tool` 移回 `client_names` 校验之前 | `test_deep_rsi_intelligence.py -k "whisper_for_tool"` | **KILLED**（退出码 1） | 文件未改动，`baseline.sha256` 一致 |
| **M4** | `habitFlow.ts:1286` `stepPromptHistory` 去掉返回值 `...base` | `test_deep_rsi_habit_ergo.py -k "hints_history_and_bubbles"` | **KILLED**（退出码 1） | R2 复跑 82 passed 全绿 |
| **M5** | `ergo.ts:151` `isImeEvent` 移除 `nativeEvent.isComposing` 检查 | `test_deep_rsi_habit_ergo.py -k "ergo_ime"` | **KILLED**（退出码 1） | 文件未改动，`baseline.sha256` 一致 |
| **M6** | `habitFlow.ts:1` 首行注入 `font-medium` | `test_deep_rsi_habit_ergo.py -k "static_contracts"` | **KILLED**（退出码 1） | R2 全前端零加粗扫描 `hits=0` |
| **M7** | `claude_agent.py:333` 移除 `CHLOE_CLAUDE_UNIFIED_TOOLS == "1"` 门控 | `test_deep_rsi_intelligence.py -k "habit_guidance_gating"` | **KILLED**（退出码 1） | 文件未改动，`baseline.sha256` 一致 |

---

## 6. 必须修复项（Must-Fix）

无。

---

## 7. 可优化项（Nice-to-Have，不阻塞合入）

以下沿用第 1 轮非阻塞建议，供后续迭代酌情清理：
1. **`ChatStreamEvent.status` 类型放宽（`frontend/app/page.tsx:82`, `:2368-2371`）**：放宽为 `status?: "generating_image" | "editing_image" | "image_failed" | (string & {});`，避免分支收窄后静态推断为 `never`。
2. **`turnMeta.crisis` 跨轮行为注释或按轮复位（`frontend/app/page.tsx:2311`, `:2370`）**：当前为保守的整会话静默；若后续希望按轮次静默，可在新发起 `handleSend` 时显式复位或补充意图注释。
3. **`backend/services/habit_memory.py` 冗余清理**：清理重复定义的 `_crisis_active` 与未被引用的 `_DRAFT_NOVEL_GENRE_RE`、`_DRAFT_NOVEL_NEG_RE`、`_silent_forbid`。
4. **`domestic_agent` 轻语顺序补充动态异步单测（`backend/tests/test_deep_rsi_intelligence.py:390-394`）**：在现有源码顺序断言之外，可补一条轻量异步测试动态验证未知工具不发轻语且递增 `agent_tool_errors`。
5. **`is_implicit_crisis` 科普检索例外策略（`backend/services/habit_memory.py:785-789`）**：当前与 `unified_intent.py` 一致采取 fail-closed 策略，后续若需与 `safety.is_informational_crisis_context` 对齐科普放行，可在下阶段明确产品策略后评估。
