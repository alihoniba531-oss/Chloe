# Chloe 速度 · 丝滑 · 外部工具 · 意图理解 深度进化 RFC

基线提交：`89806e5`（分支 `feat/chloe-speed-intent-ext-rsi`，100% 云端 `google-tokyo-cloud` 执行）。
模型分工：思考/分析/反审/独立复核使用 `gemini-4-carbon-high`（Carbon High）；迭代/实现/修复使用 `gemini-4-neon-xhigh`（Neon Xhigh）。

## 1. 三路深度诊断核心发现（Carbon High 实测证据）

详细原稿存放在云端 `~/work/chloe-deep-evo/brainstorm/`：
- `speed_fluency.md`（329 行）：
  1. `ChatBubble.tsx:21-57,422-423` 全量历史气泡（最多约 250 条）永不停表 `requestAnimationFrame`（60Hz 空转约 15,000 次/秒）；浮点丢弃导致 22.6~60fps 锁死 1 字/帧；`MessageText.tsx:182` 每帧 O(L) 重解析 Markdown；流结束后缺少有界收尾导致快模型拖尾 8~20s+。
  2. `mode_switcher.py:327-367` 朋友模式命中高频情绪词时漏做 `not is_concrete_question(msg)` 短路，同步调用百炼模型（无独立短超时，增加 380~1400ms TTFT，极端可卡 60s+）。
  3. 首字前 14~24 次串行 SQLite 短连接瀑布流：`external_tools_store.py` 每轮热路径重复跑 7 条 DDL；`workspace_pulse.py` 5 个子采集器全串行零超时；`db_txn.py` 未设 `PRAGMA synchronous=NORMAL` / `temp_store=MEMORY`；缺 `messages`/`watch_devices`/`chat_slot_state` 等复合索引。
  4. `page.tsx` 逐 token `setMessages`、回调未 `useCallback` 击穿 `memo`、流尾 `reconcileReplyBubbles` 深拷贝全表、`ChatScrollArea.tsx` 2px 容差在状态卡卸载时误断滚底。
- `ext_tools_depth.md`（454 行）：
  1. 模型省略 `ext_<slug>_` 前缀或短名/下划线误差时，`claude_agent.py:1004-1032` 直接 `break` 不回传 `tool_result` 甚至抛 `EmptyReplyError`；`agent_tool_dispatch.py` 回落内部 `tool_autonomy` 错推天气/热榜。
  2. `domestic_agent.py:680`、`claude_agent.py:746`、`agent_tool_dispatch.py:183` 全部漏传 `workspace_pulse` 与 `user_habits`，外部发现个性化增益为零。
  3. 系统提示词缺少外部工具目录简报与两步挂载契约，工具 Schema 描述缺少连接器显示名与风险模式前缀。
  4. 外部工具等待期间被屏蔽所有轻语（不得修改冻结的 `tool_whispers.py`）。
  5. `tool_autonomy.py:1696-1705` 漏检 `subtype="external_action"` 越权声称；以及 Round 2 复核的 4 项非阻塞 P2 精确落点。
- `intent_understanding.md`（221 行）：
  1. 混合情绪 + 外部工具请求遭三层串联误拦与反向封杀死锁（`agent_intent_policy.py` 跨度与域覆盖、`tool_autonomy.py` 仅 13 个静态内置域与零间隔正则）。
  2. `mode_switcher.py` 复合轮误锁 `mirror` 态且 `CONCRETE_QUESTION_INDICATORS` 缺外部动作词。
  3. 危机与镜像折叠五路不对称（组合音标 `我\u0301想\u0301死`、`k\u0301ill myself`、`I wish I were dead`、`想找根绳子挂起来` 等穿透内部门禁；同时须保留「绑行李」良性豁免）。
  4. 多轮指代跨象限劫持（前轮问 Linear 后接「帮我记到刚才那个项目里」被强绑工作室项目），「把这条同步过去」「那边的进展呢」0 召回。
  5. 硬契约红线：`test_phase_c2_agent_intent_policy.py:19` 要求 `agent_intent_policy.policy_char_count() == 1092`，不得修改 `DOMESTIC_TOOL_INSTRUCTIONS` 与 `TOOL_DESCRIPTIONS`。

## 2. 方案选型（采用最小侵入双环 ZL-RSI 架构）

- 方案 A（选定）：新增两个纯标准库零 I/O 核心模块 `backend/services/ext_intent_bridge.py` 与 `backend/services/stream_fluency_core.py`，经 2 个独立 ZL-RSI 闭环共 6 轮（Loop 1: r1–r3 单轮核；Loop 2: r4–r6 多轮编排与对抗核）进化达标后接入生产，同时落地前后端无风险性能与 P2 修复。
- 方案 B：直接重写 `agent_intent_policy.py` / `tool_autonomy.py` —— 否决，会破坏 `policy_char_count() == 1092` 契约及既有 C2 冻结测试面。
