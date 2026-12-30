# Chloe 速度 · 丝滑 · 外部工具 · 意图理解 进化实施规格

## 1. 零触碰红线与不动点
- 严禁修改：`backend/utils/safe_http.py`、`backend/tools/amap_mcp.py`、`backend/services/tool_whispers.py`、`backend/tests/test_claude_agent_runtime.py`、`backend/tests/test_claude_agent_r1_runtime.py`。
- 严禁破坏 `agent_intent_policy.policy_char_count() == 1092` 契约；严禁删改既有 DB 列（仅允许 `CREATE INDEX IF NOT EXISTS` 与安全连接级 PRAGMA）。
- 零加粗红线：所有面向用户的文案、轻语、提示词简报与 UI 组件字重 <= 400，禁止 `**`、`__`、`<b>`、`<strong>`。
- 默认开关红线：`CHLOE_EXTERNAL_TOOLS` 默认 `"0"`，关闭时零 DB 查询、`CLAUDE_CLIENT_TOOLS` 原对象身份不变。
- 分支红线：仅提交推送 `origin/feat/chloe-speed-intent-ext-rsi`，不得合并 `main`。

## 2. 双环共 6 轮 ZL-RSI 进化目标（云端隔离沙箱）
- 第一环（Loop 1，Rounds 1–3，`~/work/chloe-velocity-intent-rsi/`）：
  - `engine/ext_intent_bridge.py`（<= 650 有效行）：外部意图覆盖（永不解除危机/隐式危机/镜子/纯发泄）、无歧义外部工具名修复与 `suggest_search` 恢复、零加粗外部目录提示简报（<= 900 字符）、多轮指代追问查询扩展与防跨象限劫持。
  - `engine/stream_fluency_core.py`（<= 450 有效行）：独立于 `tool_whispers.py` 的零加粗外部轻语、自适应无泄漏打字机步进模型（含 `stream_done` 250ms 收尾）、TTFT 前置 DAG 并行调度计划。
- 第二环（Loop 2，Rounds 4–6，`~/work/chloe-orchestration-deep-rsi/`）：
  - 承接第一环冠军，在独立 48 Dev + 48 盲测多轮编排/对抗轨迹集上继续强化：复合情绪->外读->指代->写卡去重、200 工具目录未命中->搜索->幻觉短名恢复、内部+外部混合链污点单调性、组合音标/隐式危机/镜子社工/提示词注入防泄漏、突发流打字机 lag 约束（<= 600ms）。
- 双绿灯晋级：机械门禁 `gate.py --check PASS` + 冷启动 `gemini-4-carbon-high` Skeptic `VERDICT: APPROVE`。每环连 2 轮无净增益即提前止步。

## 3. 生产集成改造白名单
- 新增：`backend/services/ext_intent_bridge.py`、`backend/services/stream_fluency_core.py`、`backend/tests/test_chloe_deep_evolution_r6.py`、`frontend/lib/streamFluency.ts`、`frontend/lib/__tests__/streamFluency.test.mjs`。
- 后端修改：
  - `backend/services/workspace_pulse.py`（独立采集器 `asyncio.gather(..., return_exceptions=True)` 并发 + 单采集器限时保护）
  - `backend/utils/db_txn.py`（安全 WAL 连接 PRAGMA：`synchronous=NORMAL`、`temp_store=MEMORY`、`cache_size=-16000`）
  - `backend/database.py`（热点复合索引 `CREATE INDEX IF NOT EXISTS`）
  - `backend/mode_switcher.py`（朋友模式 `has_vent_signal` 增加 `not is_concrete_question(msg)` 短路 + 外部动作词 + 独立短超时防卡 60s）
  - `backend/services/external_tools_store.py`（DDL 每库仅执行一次避免热路径白跑 7 条 DDL、复合索引、工具描述带服务显示名与风险前缀、`half_open` 遇 `security_blocked` 保留 `circuit_open` 持久化）
  - `backend/services/external_mcp_client.py`（增量 SSE 扫描器先计 256 事件上限再按 `event:` 过滤非 `""`/`"message"`）
  - `backend/services/domestic_agent.py`、`backend/services/claude_agent.py`（开关开启时并发预取外部工具、接入 `evaluate_external_intent_override`、透传 `workspace_pulse` + `user_habits` + 追问扩展词、注入零加粗外部简报、`claude_agent` 补 `web_fetch_tool_result` 染污与幻觉外部工具名容错）
  - `backend/services/agent_tool_dispatch.py`（接入 `resolve_external_tool_call_name` 与独立外部轻语）
- 前端修改：
  - `frontend/components/ChatBubble.tsx`（仅流式中启用 `rAF`，静止立即停表，接入 `computeTypewriterStep` 浮点累加与收尾）
  - `frontend/app/page.tsx`（`data.text` 批内合并减少 `setMessages` 次数，流式消息标 `isTyping` 或 `isStreaming`，遇 `card`/`status`/`replace_text`/`crisis`/`generated_image` 立即刷新，保持 TTS 分句不变）
  - `frontend/components/ChatScrollArea.tsx`（平滑跟随与防抖动容差，避免状态卡卸载误断自动滚底）
  - `frontend/components/MessageText.tsx`（安全缓存减少重复解析）

## 4. 验收门禁
- `compileall -q backend` 通过；
- 全量后端回归 `pytest -n auto -q tests/` 0 失败；
- 前端 `npx tsc --noEmit`、`node --test lib/__tests__/streamFluency.test.mjs` 与 `npm run build` 通过；
- 无 `.git`/`.venv`/`node_modules` 隔离副本跑新测试通过；
- >= 12 项定向变异测试 100% 击杀；
- 5 个零触碰红线零 diff；
- 云端 `agy --model gemini-4-carbon-high` 冷启动独立复核 `VERDICT: APPROVE` 且快照 SHA-256 零漂移。
