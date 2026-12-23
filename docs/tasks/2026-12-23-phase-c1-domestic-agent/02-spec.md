# 02-spec · Phase C1：全国产默认 + 保留海外接口 + 国产原生多步工具引擎（含 RSI 策略层分离）

- **任务编号**：`2026-12-23-phase-c1-domestic-agent`
- **任务等级**：**L3（架构级 + 涉及模型路由、计费、安全边界与 BYOK 接口）**
- **基线提交**：`72c4910acc82f5eb6685d1115d419eac912de14c`（`main`，已完成 Phase A / B1 / B2 合入推送）
- **工作树 / 分支**：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-c1` · `feat/phase-c1-domestic-agent`
- **跨阶段经验本**：[lessons.md](file:///Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-c1/docs/tasks/lessons.md)（上限 20 条，抽旧添新）
- **日期**：本机 `2026-12-23 00:28 EST` / 北京 `2026-12-23 13:28 CST`

---

## 1. 产品目标与「天人合一」架构定位

1. **全国产默认、保留海外兼容接口**：
   - 将 Chloe 默认内置模型预设全面切至国产（Zero default overseas dependency, Zero default USD billing）：
     - **BYOK 公开内置预设（6 家）**：`dashscope`（通义千问，推荐首项 `qwen4-max`）、`deepseek`（DeepSeek，推荐首项 `deepseek-flash`）、`ark`（豆包 / 火山方舟，推荐 `doubao-seed-2-1-pro-260915`）、`moonshot`（Kimi）、`zhipu`（智谱 GLM）、`custom`（自定义 OpenAI 兼容 HTTPS 地址）。
     - **漫剧工作室默认大脑**：`FIONA_STUDIO_BRAIN_DEFAULT` 默认改为 **`"deepseek"`**（`deepseek-flash` 默认，可切换 `deepseek-v4-pro`）；新增 `FIONA_STUDIO_QWEN_MODEL` 默认 **`"qwen4-max"`**（允许 `{"qwen4-max", "qwen3.8-max"}`），且报价、预留、交叉审核与实际调用严格同源。
     - **完整保留海外/第三方兼容接口（不删除、不破坏老数据）**：`PROVIDERS["anthropic"]`、`byok/client.py`、`services/claude_agent.py`、`studio/brain.py:ClaudeProvider`、`novel/llm_router.py` 的 `anthropic` 分支、`studio/providers/tts_edge.py` 全部保留；老用户已保存的 `anthropic` 配置与老项目已选的 `claude` 均能正常读取、提示并切换或删除，不崩溃。
2. **主对话国产原生多步工具引擎（消除「两套割裂系统」瓶颈）**：
   - 新增标准 OpenAI 兼容多步工具循环 `backend/services/domestic_agent.py`，让平台默认百炼模型（`FIONA_CHAT_AGENT_MODEL`，默认 `llm.MAIN_MODEL`）以及所有启用的国产 BYOK / `custom` OpenAI 兼容模型均具备**主动多步工具调用 + 确认卡片护栏**，不再困在 `intent_router` 单轮 JSON 分类器里。
3. **抽离纯策略层，为 Phase C2（`intent-rsi` 钟吕式自进化沙箱）铺路**：
   - 新建 `backend/services/agent_intent_policy.py`，将「工具描述文案 + 陪伴分寸心法 + 纯本地确定性拒调预筛 + 字数预算常量」独立成零副作用纯模块，作为下一阶段 Phase C2 `/swarm` + RSI 闭环的**唯一可改面**。

---

## 2. 现状事实（派单前已在 `72c4910` 实测核对）

| 检查项 | 实测值 |
| --- | --- |
| `studio_jobs` 列数 | **`48` 列**（本任务零 Schema 变更，完成后仍须为 `48`） |
| 挂载 `/studio` 路由数 | **`93` 条**（本任务不增删 `/studio` 路由，完成后仍须为 `93`） |
| 目标 6 个 `.tsx` 加粗命中 | `ChatModelSection.tsx`、`StudioWorkbench.tsx`、`BrainTrial.tsx`、`StudioBudget.tsx`、`ReviewProviderPicker.tsx`、`BreakdownPanel.tsx` → **0 命中** |
| `backend/routers/chat_model.py:85` | 直接返回 `public_provider_metadata()` |
| `backend/studio/store.py:458` | `create_project()` 已读取 `get_settings().brain_default`（建表 DDL L28/L330 的 `DEFAULT 'claude'` 不改 Schema） |
| `backend/studio/cross_review.py:10` | 硬编码 `DEFAULT_MODEL = {"qwen": "qwen3.8-max"}`（须改为读 `get_settings().qwen_model`） |
| `backend/studio/kb_trial.py:38` | 硬编码 `DEFAULT_MODEL = {"qwen": "qwen3.8-max"}`（须改为读 `get_settings().qwen_model`） |
| `backend/scripts/studio_brain_eval.py:23,106,110` | 硬编码 `MODELS["qwen"] = "qwen3.8-max"` 且未显式传 `model=` 给 `brain.QwenProvider(...)`（须显式传 `model=MODELS["qwen"]` 保持该历史脚本自洽） |
| `backend/services/claude_agent.py` | 无协议耦合辅助可直接复用：`_CLIENT_INTENTS`、`_NOVEL_CLIENT_INTENTS`、`_DISCUSS_CLIENT_INTENTS`、`_city_is_allowed`、`_tool_result_text`、`_novel_tool_params`、`_discuss_tool_params`、`_song_turn_enabled`、`_song_project_block`、`_TOOL_LIMIT_RESULT`、`_CITY_PRIVACY_RESULT`、`_IMAGE_LIMIT_RESULT` |
| `backend/services/image_tool.py` | `OpenAIToolCallAccumulator.result()` 只提取 `generate_image`；需新增通用 `all_calls(finish_reason)` 且保留原 `result()` 行为不变 |
| `backend/tests/conftest.py:44-49` | 已设 `FIONA_CRISIS_MODEL_ENABLED=0`、`FIONA_CHAT_IMAGE_TOOL=0`、`FIONA_CLAUDE_AGENT=0`、`FIONA_NOVEL_CHAT=0` |
| `backend/novel/llm_router.py:37` | `KNOWN_MODELS["dashscope"]` 现为 `{"qwen3.8-max", "qwen3.8-omni-flash", "qwen3.8-flash"}`，不含 `"qwen4-max"` |

---

## 3. 技术约束与安全红线

1. **零数据库 Schema 变更**：严禁 `ALTER TABLE` / `CREATE TABLE` / 修改 `database.py` 与 `studio/store.py` 建表 DDL；`studio_jobs` 严格保持 `48` 列；`/studio` 路由严格保持 `93` 条。
2. **开关与隔离**：
   - 运行时开关 `FIONA_DOMESTIC_AGENT` 默认 `"1"`（非法值告警并按 `"1"` 处理，与 `FIONA_CLAUDE_AGENT` 同构）。
   - `backend/tests/conftest.py` 追加 `os.environ.setdefault("FIONA_DOMESTIC_AGENT", "0")`，确保既有 9000+ 历史聊天测试零意外波动。
   - **路由互斥**：`_claude_agent_enabled(ctx, state)` 为真时继续走 `stream_claude_agent`；`_domestic_agent_enabled(ctx, state)` 仅在 `request_mode == "chat"`、`state.crisis_level is None`、非 `_claude_agent_enabled`、且（未启用 BYOK，或已启用 BYOK 且 `provider != "anthropic"` 且 `ctx.byok_error is None` 且 `not ctx.byok_unreserved`）时返回 `True`。
   - **安全退路**：若 `FIONA_DOMESTIC_AGENT=0`，原样落回既有 `intent_router` + `image_tool` 路径。
3. **工具调用安全与费用护栏（不可突破）**：
   - **`mirror` 模式与危机轮（`crisis_level is not None`）**：绝对禁调任何工具。
   - **本地确定性拒调预筛（`should_forbid_tools`）**：返回 `(True, reason)` 时，仍流式调用对话模型完成自然陪伴回复，但请求体中 **`tools=[]`（不传工具 schema）**。
   - **单轮硬上限**：最多执行 **4 次**工具（超限时回填 `_TOOL_LIMIT_RESULT` 并令 `last_answer=True`）、总超时 **`240s`**（环境变量 `FIONA_DOMESTIC_AGENT_TOTAL_SECONDS`，有效范围 `[60, 290]`）、可见输出上限 **`8000` 字**、每轮最多 **1 张**生图。
   - **隐私与确认卡边界**：
     - `get_weather` 城市必须经过 `_city_is_allowed(ctx, city)` 校验（仅限用户本轮或近 3 条原始发言亲口说过）；
     - `draft_novel`、`draft_novel_feedback`、`draft_discuss_task`、`draft_discuss_note`、`start_film`、`song_*` 严禁越权直接建书、开群、扣草莓或修改锁定设定——写库类只落免费确认卡，每类每轮最多 1 张；
     - `list_studio_projects` 仅只读当前账号项目清单，受 `studio.gate.allow_studio(ctx.user, ctx.auth_method)` 守卫；
     - BYOK `custom` 厂商必须继续走 `PinnedTransport(base_url)` SSRF 防护与 `follow_redirects=False, trust_env=False`；
     - 平台默认百炼气源不得把用户账号名原文放进 system prompt（沿用 `convert_messages` 脱敏规则），不得打印或记录任何 API Key。
   - **诚实错误与草莓账本**：
     - 工具失败时如实回填错误文本给模型并递增 `state.trace["agent_tool_errors"]`，严禁编造成功；
     - 平台默认气源走平台回复计费语义（仅在确有交付时标记 `state.billable`，不误标 `model="byok"`）；BYOK 气源沿用 `model="byok"`、`byok_provider=<provider>`、`check_chat_daily_cap("byok_chat", ...)` 与 `_BYOK_USERS` 并发锁，工具产生真实卡片时沿用 `chat._tool_billable(...)` 结算。
     - `state.trace` 记录 `agent=True`、`agent_engine="domestic"`、`agent_policy_version`、`agent_tools`、`agent_rounds`、`agent_tool_errors`、`agent_stop`、`agent_forbid_reason`（预筛拒调时）。
4. **模型与单价规范**：
   - `backend/byok/providers.py`：`PROVIDERS` 新增 `"ark"`（`name="豆包（火山方舟）"`, `kind="openai"`, `base_url="https://ark.cn-beijing.volces.com/api/v3"`, `extra_body={"thinking": {"type": "disabled"}}`, `recommended_models=["doubao-seed-2-1-pro-260915"]`, `builtin=True, overseas=False`）；`"dashscope"` 推荐 `["qwen4-max", "qwen3.8-omni-flash", "qwen3.8-max", "qwen3.8-flash"]`；`"deepseek"` 推荐 `["deepseek-flash", "deepseek-v4-pro"]`；`"moonshot"` / `"zhipu"` / `"custom"` 标记 `builtin=True, overseas=False`；`"anthropic"` **完整保留**并标记 `builtin=False, overseas=True`。
   - `public_provider_metadata(*, include_overseas: bool | None = None)`：默认读取环境变量 `FIONA_BYOK_INCLUDE_OVERSEAS == "1"`，仅在为真或 `include_overseas=True` 时包含 `builtin=False` 项；每个返回对象包含 `builtin: bool` 与 `overseas: bool` 字段。
   - `backend/studio/pricing.py`：`BRAIN_PRICES` 新增 `"qwen4-max": ("CNY", "10.2", "30.6", "10.2")`（对应北京节点约 `$1.413 / $4.24` 人民币估价，可由 `FIONA_STUDIO_PRICE_QWEN4_MAX` 覆盖，**待作者与账单核对**）；保留 `"qwen3.8-max"` 与全部 `claude-*` 条目。
5. **UI 铁律**：所有修改的 `.tsx` 严禁 `font-bold` / `font-semibold` / `font-medium` / `fontWeight >= 600` / `<b>` / `<strong>`；全中文界面；无营销渐变；保留空态/加载态/错误态/成功态；严守 `useAccountRequest(owner)` 防账号串扰。

---

## 4. 保护文件与唯一授权演化测试白名单

### 4.1 保护文件（严格 0 diff）
- `backend/requirements.lock`、`.github/workflows/quality.yml`、`backend/database.py`、`backend/studio/store.py`
- `backend/services/claude_agent.py`（保留全部现有实现与函数签名不被破坏）
- `backend/tools/image_generation.py`、`backend/tools/web_search.py`、`backend/tools/fetch_card.py`
- `backend/studio/director_kb/**`、`backend/studio/providers/**`
- `CLAUDE.md`、`frontend/package-lock.json`、`frontend/package.json`
- 所有下文未列出的既有测试文件（含 `test_studio_brain_core.py`、`test_studio_brain_r1_provider.py`、`test_studio_brain_r1_eval.py`、`test_studio_brain_r1_execution.py`、`test_studio_brain_frontend.py`、`test_claude_agent_frontend.py`、`test_studio_probe.py`、`test_studio_kb_api.py`、`test_discuss_frontend_logic.py`、`test_phase_a_foundation.py`、`test_phase_b1_studio_prep.py`、`test_phase_b2_storyboard.py` 等）。

### 4.2 唯一授权演化的既有测试文件（4 个 + `conftest.py` 1 行）
1. `backend/tests/conftest.py`（仅在 L47 后追加 `os.environ.setdefault("FIONA_DOMESTIC_AGENT", "0")`）
2. `backend/tests/test_byok_api.py`（仅 L64：`providers` 默认 ID 集合演化为 `{"dashscope", "deepseek", "ark", "moonshot", "zhipu", "custom"}`；后续 `PUT` 保存 `anthropic` 的断言原封不动保留）
3. `backend/tests/test_studio_brain_budget_api.py`（仅 L74：`assert p["brain_provider"] == "deepseek"`）
4. `backend/tests/test_studio_cross_review.py`（仅断言默认 `QwenProvider()` 返回型号的 L252、L262、L304、L309、L346、L353、L368 由 `"qwen3.8-max"` 演化为 `"qwen4-max"`）
5. `backend/tests/test_studio_kb_frontend.py`（仅 L95、L358、L537 更新为国产默认下拉文案 `'DeepSeek、千问（qwen4-max）、关闭'`）

---

## 5. 执行者四路并行拆分清单（供用户「确认」后派给 `dsh` `workflow` `parallel()`）

> 硬规矩：按文件严格不重叠拆分；Agent A/B/C 用 `workflow` 的 `parallel()` 并行执行，全部完成后再串行运行 Agent D。每个代理不得再派生子代理，任务说明自包含。

### Agent A · 后端国产模型默认 + OpenAI 兼容多步流 + 保留接口
**独占文件**：
- `backend/byok/providers.py`
- `backend/routers/chat_model.py`
- `backend/byok/client.py`
- `backend/studio/config.py`
- `backend/studio/pricing.py`
- `backend/studio/brain.py`
- `backend/studio/cross_review.py`
- `backend/studio/kb_trial.py`
- `backend/scripts/studio_brain_eval.py`
- `backend/novel/llm_router.py`

**任务**：
1. `byok/providers.py`：按 §3.4 新增 `"ark"`、更新 `dashscope` 与 `deepseek` 推荐型号、为全部厂商补 `builtin`/`overseas`（`anthropic` 为 `False`/`True`）、`public_provider_metadata(*, include_overseas: bool | None = None)` 默认仅返回 `builtin=True` 的 6 家，环境变量 `FIONA_BYOK_INCLUDE_OVERSEAS=1` 或传参 `include_overseas=True` 时包含 `anthropic`。`validate_provider("anthropic")` 与 `provider_label` 保持可用。
2. `routers/chat_model.py`：`GET /chat-model` 接受可选 `include_overseas: bool = False`（FastAPI `Query(default=False)`）并透传 `public_provider_metadata(include_overseas=include_overseas or None)`；若当前用户已保存 `config["provider"] == "anthropic"`，在返回的 `providers` 列表里自动附带 `anthropic` 元数据（保证老配置可正常显示、切换或删除，且未配置老用户的默认列表不含 `anthropic`）。
3. `byok/client.py`：
   - 扩展 `ReplyStream` 支持 `agent_tool_calls: list[dict]`（调用 `OpenAIToolCallAccumulator.all_calls(finish_reason)`，同时保留既有 `_tool_call` / `image_tool` 行为 0 变更）；
   - 新增 `open_openai_agent_stream(config, messages, *, username, tools, deadline_seconds, control=None, platform_client=None, platform_model=None) -> ReplyStream`：
     - 支持 `platform_client is not None`（平台默认百炼气源：不解密 BYOK、不要求 `config["api_key"]`，使用 `platform_model` 与 `llm.MAIN_EXTRA_BODY`，沿用 `_Resources` 超时/取消与 `character_limit=8000`）；
     - 支持 `config` 为任意非 `anthropic` 的 OpenAI 兼容 BYOK（`dashscope`、`deepseek`、`ark`、`moonshot`、`zhipu`、`custom`，其中 `custom` 严格复用 `PinnedTransport(base_url)` 与 `follow_redirects=False, trust_env=False`）；
     - 若 `provider == "anthropic"` 直接抛出 `ValueError("OpenAI agent does not handle Anthropic")`；
     - `tools` 为空列表时不传 `tools` / `tool_choice` 参数（用于预筛拒调轮的纯陪伴回复）；`tools` 非空时传 `tools=deepcopy(tools), tool_choice="auto"`；
     - `convert_messages` 对 `role == "tool"` 与含 `tool_calls` 的 `assistant` 消息必须原样保留（新增 `preserve_tool_messages=True` 参数），系统消息继续脱敏账号名。
4. `studio/config.py`：`_brain_default()` 默认值改 `"deepseek"`；新增 `_qwen_model()` 读取 `FIONA_STUDIO_QWEN_MODEL`（默认 `"qwen4-max"`，仅允许 `{"qwen4-max", "qwen3.8-max"}`，非法告警一次回落 `"qwen4-max"`）；`Settings` 新增 `qwen_model: str`。
5. `studio/pricing.py`：`BRAIN_PRICES` 新增 `"qwen4-max": ("CNY", "10.2", "30.6", "10.2")`，保留 `"qwen3.8-max"` 与所有 `claude-*`。
6. `studio/brain.py`：`QwenProvider.model = "qwen4-max"`、`QwenProvider.allowed_models = ("qwen4-max", "qwen3.8-max")`，`__init__` 在 `model is None` 时读取 `get_settings().qwen_model`；`provider_options(username)` **严格保持返回顺序 `[claude, qwen, deepseek]`**，每项增加 `"builtin"` / `"overseas"`（`claude`: `False`/`True`；`qwen`/`deepseek`: `True`/`False`），且 `qwen["model"] = get_settings().qwen_model`。
7. `studio/cross_review.py:10`、`studio/kb_trial.py:38`：去掉静态硬编码 `"qwen3.8-max"`，改为动态调用 `get_settings().qwen_model`（报价与执行同源）。
8. `scripts/studio_brain_eval.py:106,110`：显式传入 `model=MODELS["qwen"]` 给 `brain.QwenProvider(...)`。
9. `novel/llm_router.py:37`：`KNOWN_MODELS["dashscope"]` 增加 `"qwen4-max"`，保留 `anthropic` 兼容分支。

### Agent B · 国产多步工具引擎 + RSI 策略层分离 + 主对话接入
**独占文件**：
- `backend/services/image_tool.py`
- `backend/services/agent_intent_policy.py`（新建）
- `backend/services/domestic_agent.py`（新建）
- `backend/services/chat_service.py`
- `backend/tests/conftest.py`

**任务**：
1. `services/image_tool.py`：在 `OpenAIToolCallAccumulator` 新增 `all_calls(self, finish_reason) -> tuple[list[dict], bool]`：
   - 按 `index` 排序返回全部 `{"id": call["id"] or f"call_{index}", "name": call["name"], "arguments": parsed}`；
   - `finish_reason in _INVALID_STOPS` 返回 `([], True)`；`finish_reason != "tool_calls"` 返回 `([], False)`；任一 `arguments` 非合法 JSON dict 返回 `([], True)`；
   - 保留 `result(finish_reason)` 方法签名与返回值 100% 不变。
2. `services/agent_intent_policy.py`（新建，纯 Python 零 I/O 零副作用，C2 `intent-rsi` 唯一可改面）：
   - 常量：`POLICY_VERSION = "v1"`、`MAX_POLICY_CHARS = 6000`；
   - `DOMESTIC_TOOL_INSTRUCTIONS: str`（简洁精准的中文「天人合一」分寸心法：先陪伴懂分寸再伸手、多步串联、缺参自然追问、花钱/改库只出确认卡不越权、工具失败如实说明不编造）；
   - `TOOL_DESCRIPTIONS: dict[str, str]`（覆盖全部 17 个工具：`web_search`、`fetch_card`、`get_weather`、`plan_travel`、`plan_route`、`get_hot_topics`、`generate_image`、`list_novels`、`read_novel`、`start_film`、`draft_novel`、`draft_novel_feedback`、`list_discuss_groups`、`read_discuss_group`、`draft_discuss_task`、`draft_discuss_note`、`list_studio_projects`）；
   - `policy_char_count() -> int`（返回 `len(DOMESTIC_TOOL_INSTRUCTIONS) + sum(len(v) for v in TOOL_DESCRIPTIONS.values())`，须严格 `<= MAX_POLICY_CHARS`）；
   - `should_forbid_tools(message: str, history: list[dict] | None = None, *, mode: str = "friend", crisis_level: str | None = None) -> tuple[bool, str]`：
     - `mode != "friend"` → `(True, "mode_mirror")`；
     - `crisis_level is not None` → `(True, "crisis")`；
     - 纯抱怨/反问/评价上一轮行为/纯情绪倾诉且无明确新动作或具体天气问句 → 返回 `(True, "<reason>")`；
     - 其他情况 → `(False, "")`。
   - 写清模块 docstring 声明：本文件是 Phase C2 `intent-rsi` 的唯一可改面，不得引入网络、文件写入、数据库或环境变量副作用。
3. `services/domestic_agent.py`（新建）：
   - 导出：`domestic_tools_for_turn(ctx, state) -> list[dict]`（标准 OpenAI `{"type": "function", "function": {"name", "description", "parameters"}}` 格式，文案全部取自 `agent_intent_policy.TOOL_DESCRIPTIONS`）、`agent_total_seconds() -> float`（读 `FIONA_DOMESTIC_AGENT_TOTAL_SECONDS`，默认 `240.0`，夹在 `[60, 290]`）、`stream_domestic_agent(ctx, state)`。
   - 工具集合与复用：
     - 基础：`web_search`（调 `tools.web_search.web_search`）、`fetch_card`（调 `tools.fetch_card.fetch_card`）、`get_weather`、`plan_travel`、`plan_route`、`get_hot_topics`、`generate_image`；
     - 门控扩展：复用 `intent_router.novel_intents_enabled` / `discuss.config` / `studio.gate.allow_studio` / `studio.sources` / `claude_agent._song_turn_enabled`，按需挂入小说、讨论群、写歌、`list_studio_projects`（调用 `studio.store.list_projects(ctx.user)` 返回精简只读摘要，严禁泄露他人项目）。
   - 执行细节：
     - 复用 `claude_agent` 的 `_CLIENT_INTENTS`、`_NOVEL_CLIENT_INTENTS`、`_DISCUSS_CLIENT_INTENTS`、`_city_is_allowed`、`_tool_result_text`、`_novel_tool_params`、`_discuss_tool_params`、`_song_project_block`、`_wait_task`、`_TOOL_LIMIT_RESULT`、`_CITY_PRIVACY_RESULT`、`_IMAGE_LIMIT_RESULT`；
     - 镜像模式（`mode == "mirror"`）或危机轮（`crisis_level is not None`）绝不进工具循环；`mode == "mirror"` 直接委托 `chat.stream_mirror(ctx, state)`；
     - 命中 `should_forbid_tools(...)` 时记录 `state.trace["agent_forbid_reason"]` 并以 `tools=[]` 打开 `open_openai_agent_stream`；
     - 平台默认百炼气源：`platform_client = chat.client`（或 `llm.make_dashscope_client()` 经可注入工厂便于离线测试），`platform_model = os.getenv("FIONA_CHAT_AGENT_MODEL", llm.MAIN_MODEL)`；BYOK 气源：`config = ctx.byok_config`（复用 `_BYOK_USERS` 锁、`_byok_slot()` 与 `check_chat_daily_cap("byok_chat", ...)`，卡片按 `chat._tool_billable` 计费）；
     - 完整支持 OpenAI `tool_calls` → `role="tool"` 多步回灌（单轮最多 4 次工具、每轮最多 1 张生图、每轮每类确认卡最多 1 张、`8000` 字截断、`240s` 超时、失败不编造、异常清理未持久化图片）。
     - 若模型一次返回多个 `tool_calls`，逐个按上限执行并为**每一个** `tool_call.id` 回填对应的 `role="tool"` 消息（满足 OpenAI 兼容协议严格配对要求，防止上游 400）。
4. `services/chat_service.py`：
   - 新增 `_domestic_agent_enabled(ctx, state) -> bool`（默认 `"1"`；`FIONA_DOMESTIC_AGENT == "0"` 关闭；非 `chat` 模式、有危机、`_claude_agent_enabled` 为真、或 BYOK 已启用但为 `anthropic` / 有 `byok_error` / `byok_unreserved` 时返回 `False`）与 `stream_domestic_agent(ctx, state)`；
   - 在 `if _claude_agent_enabled(ctx, state): ...` 之后紧接 `if _domestic_agent_enabled(ctx, state): ...`；
   - 保留原 `_claude_agent_enabled` 与旧 `intent_router` 分支不动。
5. `tests/conftest.py`：L47 后追加 `os.environ.setdefault("FIONA_DOMESTIC_AGENT", "0")`。

### Agent C · 前端全国产默认 + 老配置兼容 + 零加粗
**独占文件**：
- `frontend/lib/chatModel.ts`
- `frontend/components/ChatModelSection.tsx`
- `frontend/components/studio/BrainTrial.tsx`
- `frontend/components/studio/StudioBudget.tsx`
- `frontend/components/studio/StudioWorkbench.tsx`
- `frontend/lib/studio-kb.ts`
- `frontend/components/studio/kb/ReviewProviderPicker.tsx`

**任务**：
1. `lib/chatModel.ts`：`modelDisplayName()` 增加 `"qwen4-max"` → `"Qwen4 Max"`、`"doubao-seed-2-1-pro-260915"` → `"豆包 Seed 2.1 Pro"`；`ChatModelProvider` 接口增加可选 `builtin?: boolean; overseas?: boolean`（并在 `parseProvider` 中宽容解析缺失值，不破坏旧响应）。
2. `components/ChatModelSection.tsx`：
   - 若老用户已有 `config?.provider === "anthropic"`，在表单顶部温和提示一行「当前为保留的兼容接口，建议切换至上方国产模型」（保留原配置可删除/停用/切换，不崩溃）；
   - 在 `<details>` 隐私说明中**逐字保留** `test_claude_agent_frontend.py:16-22` 校验的 `DISCLOSURE` 段落，在其上方新增国产原生多步工具引擎说明段落；
   - 全程禁止任何粗体字重。
3. `components/studio/BrainTrial.tsx`：`BrainProviderPicker` 过滤 `providers.filter(item => item.builtin !== false || item.id === current)`，并将 `deepseek` 排前、`qwen` 其次（若 `current === "claude"` 则兼容展示），按钮文本显示具体国产型号（如 `DeepSeek（deepseek-flash）`、`千问（qwen4-max）`）；`lib/studio.ts` 保持兼容不改（`BrainProvider` 加可选字段若需类型检查通过，可将 `builtin?: boolean; overseas?: boolean` 写在 `BrainTrial.tsx` 局部交叉类型上，避免扩大文件白名单）。
4. `components/studio/StudioBudget.tsx`：新增可选 prop `showOverseas?: boolean`；仅在 `(access.caps.brain_month_used_usd ?? 0) > 0 || showOverseas` 时渲染 `Claude 本月` 美元行（兼容 `test_studio_brain_frontend.py:122-123` 且让新国产用户界面清爽无美元噪音）。
5. `components/studio/StudioWorkbench.tsx`：L138/L139 默认 fallback `"claude"` 改为 `"deepseek"`，并给 `StudioBudget` 传 `showOverseas={project?.brain_provider === "claude"}`。
6. `lib/studio-kb.ts`（L277–281）：`kbReviewProviderOptions` 更新为 `[{ id: "deepseek", label: "DeepSeek" }, { id: "qwen", label: "千问（qwen4-max）" }, { id: "off", label: "关闭" }]`；`kbReviewProviderLabel()` 保留 `claude` → `"Claude"` 兼容映射。
7. `components/studio/kb/ReviewProviderPicker.tsx`：默认渲染 `kbReviewProviderOptions`，仅当老项目 `provider === "claude"` 时动态追加 `{ id: "claude", label: "Claude（保留接口）" }`。
8. **严禁**任何 `font-bold` / `font-semibold` / `font-medium` / `fontWeight >= 600` / `<b>` / `<strong>`。

### Agent D · 串行收尾（新测试 + 授权既有测试演化 + `03-report.md`）
**独占文件**：
- `backend/tests/test_phase_c1_domestic_agent.py`（新建）
- `backend/tests/test_byok_api.py`（仅 L64）
- `backend/tests/test_studio_brain_budget_api.py`（仅 L74）
- `backend/tests/test_studio_cross_review.py`（仅 L252/262/304/309/346/353/368）
- `backend/tests/test_studio_kb_frontend.py`（仅 L95/358/537）
- `docs/tasks/2026-12-23-phase-c1-domestic-agent/03-report.md`（新建）

**新测试 `test_phase_c1_domestic_agent.py` 必覆盖（全离线、零外网、不硬编码 `--no-experimental-strip-types`、Node 前端探针按主版本跳过或适配 CI Node 20）**：
- **T1（BYOK 国产预设 + 保留接口）**：`GET /chat-model` 默认只返回 6 家国产/`custom`（含 `ark`、`dashscope` 含 `qwen4-max`），不含 `anthropic`；`FIONA_BYOK_INCLUDE_OVERSEAS=1` 或 `?include_overseas=true` 露出 `anthropic`；老用户已存 `anthropic` 时自动附回元数据不崩。
- **T2（工作室默认 `deepseek-flash` + `qwen4-max` 同源）**：新建项目默认 `brain_provider == "deepseek"`、`deepseek_model == "deepseek-flash"`；`get_settings().qwen_model == "qwen4-max"`、`BRAIN_PRICES["qwen4-max"]` 存在且可覆写；`cross_review.DEFAULT_MODEL["qwen"]` 与 `kb_trial.DEFAULT_MODEL["qwen"]` 均为 `"qwen4-max"`（随 `FIONA_STUDIO_QWEN_MODEL` 动态同步）；`provider_options()` 顺序保持 `[claude, qwen, deepseek]` 且含 `builtin`/`overseas` 标记；`studio_brain_eval` 显式用 `"qwen3.8-max"`；`novel/llm_router.py` 允许 `dashscope:qwen4-max`。
- **T3（`OpenAIToolCallAccumulator.all_calls` 与 `open_openai_agent_stream`）**：多 tool_call 分片拼接顺序正确、畸形 JSON 与截断返回 `invalid=True`、原 `result()` 契约不变；`platform_client` 模式与 BYOK `deepseek`/`ark`/`custom` 模式均正常，`custom` 保留 `PinnedTransport`，`anthropic` 被拒绝，`tools=[]` 不下发 `tools`/`tool_choice`，`role="tool"` 消息原样保留且 system 中账号名被脱敏。
- **T4（国产多步工具引擎主流程）**：平台默认百炼气源与 BYOK `deepseek` 气源均能多步串联（如 `web_search` → `get_weather` → 汇总回复）、正确为多个 `tool_call.id` 配对回填 `role="tool"`；`list_studio_projects` 受 `allow_studio` 守卫且仅返回当前账号项目；`draft_novel` / `draft_discuss_task` 等只出免费确认卡不建书/不开群。
- **T5（护栏与隐私红线）**：`mode == "mirror"` 绝不调用 `open_openai_agent_stream`；`crisis_level is not None` 不启用 `_domestic_agent_enabled`；`should_forbid_tools` 命中情绪吐槽/抱怨反问时 `tools=[]` 纯对话回复且记录 `agent_forbid_reason`；`get_weather` 拒绝未亲口说过的城市；每轮最多 4 次工具、最多 1 张生图、`8000` 字截断；工具报错如实回填且 `agent_tool_errors` 递增。
- **T6（`agent_intent_policy.py` RSI 契约）**：`policy_char_count() <= MAX_POLICY_CHARS`、全部 17 个工具均在 `TOOL_DESCRIPTIONS` 有非空中文描述、零网络/DB/环境变量副作用（AST 静态校验）。
- **T7（路由互斥与开关）**：`_claude_agent_enabled` 与 `_domestic_agent_enabled` 互斥；`FIONA_DOMESTIC_AGENT=0` 回落旧路径；`conftest.py` 默认置 `0`。
- **T8（前端零加粗与国产默认静态/SSR 校验）**：7 个前端白名单文件零粗体字重；`StudioBudget` 在 `brain_month_used_usd=0` 且 `showOverseas=false` 时不渲染 `Claude 本月`；`BrainProviderPicker` 隐藏 `builtin: false` 的 `claude` 并优先渲染 `DeepSeek`；`ReviewProviderPicker` 默认仅渲染国产选项、老项目已选 `claude` 时兼容显示；`ChatModelSection` 含老配置兼容提示并保留原 `DISCLOSURE`。

---

## 6. 何时停下来问（执行者纪律）
- **只有影响「实现什么」时停下说明**：规格自相矛盾、发现白名单外文件必须修改、既有非授权测试因默认变更变红、或某项契约无法在不破红线的前提下实现。
- **实测事实优先于规格断言**：若发现某行号、函数签名或测试行为与本规格不符，立即停下回报真实输出，不得硬凑。
- **任何情况不得**修改保护文件、不得回滚已完成工作、不得执行 `git commit` / `git merge` / `git push`。

---

## 7. 独立机械验证门禁与 7 项变异测试（主控沙箱外顺序执行）

1. **静态与边界门禁**：
   - `git status --porcelain` 与白名单精确匹配（含未跟踪文件）；保护文件 `0 diff`。
   - `studio_jobs` 严格 **`48` 列**；`/studio` 路由严格 **`93` 条**。
   - 7 个修改 `.tsx` 零加粗扫描 **0 命中**（同时确认前置文件存在且总行数 > 0）。
   - `test_phase_c1_domestic_agent.py` 中 `--no-experimental-strip-types` **0 命中**。
2. **顺序执行测试门禁（严禁并发）**：
   - 专题 pytest：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_c1_domestic_agent.py tests/test_byok_*.py tests/test_claude_agent_*.py tests/test_studio_brain_*.py tests/test_studio_cross_review.py tests/test_studio_kb_*.py tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py -q`
   - Node 20 模拟：`NODE_OPTIONS=--no-experimental-strip-types` 跑前端相关 pytest（0 失败 0 跳过）
   - 后端全量回归：`pytest -n auto --dist worksteal -q` + `python -m compileall -q .`
   - 前端：`cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`
3. **7 项 APFS 隔离副本变异测试（`cp -cR`，每项必须被 `test_phase_c1_domestic_agent.py` 精确击杀 `rc=1`）**：
   - `M1`：`byok/providers.py` 将 `anthropic` 改回 `builtin=True` → T1 必红；
   - `M2`：`studio/config.py` 将 `_brain_default()` 改回 `"claude"` → T2 必红；
   - `M3`：`studio/cross_review.py` 硬编码回 `"qwen3.8-max"` → T2 必红；
   - `M4`：`services/agent_intent_policy.py` 让 `should_forbid_tools` 恒返回 `(False, "")` → T5 必红；
   - `M5`：`services/domestic_agent.py` 去掉 `_city_is_allowed` 校验 → T5 必红；
   - `M6`：`services/domestic_agent.py` 在 `mirror` 分支透传工具调用 → T5 必红；
   - `M7`：`services/domestic_agent.py` 跳过 `role="tool"` 回填或放开单轮 > 4 次工具上限 → T4/T5 必红。

---

## 8. 与 Phase C2（`intent-rsi` 冻结沙箱 + `/swarm` 钟吕式 RSI）的衔接契约

C1 合并验收后，Phase C2 **只读引用本阶段固化的 3 个契约**，不侵入生产代码：
1. **唯一可改面**：`backend/services/agent_intent_policy.py`（`DOMESTIC_TOOL_INSTRUCTIONS`、`TOOL_DESCRIPTIONS`、`should_forbid_tools`；硬预算 `<= 6000` 字，`AST` 禁止 I/O / 网络 / DB / 环境变量）。
2. **评测调用口**：在 `Fiona/intent_rsi/` 建独立冻结沙箱（`dev` + 盲测 `holdout` 多轮对话集、本地工具 Stub 零副作用零扣费、`gate.py` 哈希锁、`Skeptic` 反刷分、`lessons.md` 抽旧添新）。
3. **目标函数四件套**（对应钟吕原则）：
   - `tool_call_f1`（听懂隐含意图 + 多步串联准确 + 参数抽全）；
   - `false_trigger_rate`（懂闭嘴：吐槽/抱怨/倾诉零误触发，重罚）；
   - `clarify_and_guard_acc`（缺参自然追问 + 付费/写库仅出确认卡）；
   - `policy_char_count <= 6000` + 单轮最多 4 步（抽旧添新，防 Prompt 膨胀）。
4. **晋升方式**：单次 `/swarm` 最多 3 轮、连续 2 轮无净增益停机；经 `gate.py` 与 `Skeptic` 双绿灯后仍由用户最终拍板合入主分支。

---

## 9. 修订记录（v1.1 · 全量 9096 测试实测补充）

全量回归（`9087 passed, 9 failed`）与零环境泄露单跑（另 1 个单文件稳定失败 `test_studio_brain_r1_provider.py` L221）证实：以下 1 处遗留硬编码兜底与 7 个历史测试文件共 10 个用例，均源于默认 `brain_provider` 从 `"claude"` 迁至 `"deepseek"` 及默认 `qwen_model` 从 `"qwen3.8-max"` 迁至 `"qwen4-max"`，**无任何产品架构或断言强度变更**。追加最小授权如下（其余 §4.1 保护文件仍严格 `0 diff`）：

1. **生产同源兜底修复（1 行）**：
   - `backend/studio/storyboard.py` L507：`model = "qwen3.8-max"` → `model = get_settings().qwen_model`（`get_settings` 已在本文件 L505 调用）。
2. **授权既有测试最小对齐（零弱化断言，严格限指定行）**：
   - `backend/tests/test_studio_cross_review.py` L174：夹具 `available()` 中 `"model": "qwen3.8-max"` → `"model": "qwen4-max"`（消除与已授权 L252/L346 的自相矛盾）。
   - `backend/tests/test_studio_brain_budget_api.py` L56 与 L144：`test_quote_does_not_enqueue_and_all_unavailable_is_atomic` 与 `_run_job` 显式传 `body(providers="claude")`（对齐 `Adapter.model = "claude-sonnet-5-5"` 与 USD 断言；L74 继续断言新建项目默认 `brain_provider == "deepseek"`）。
   - `backend/tests/test_studio_brain_r1_provider.py` L220：`"providers": "current"` → `"providers": "claude"`（该用例独立测试 Anthropic BYOK 零解密报价，不依赖默认 `brain_default` 或 `DEEPSEEK_API_KEY`）。
   - `backend/tests/test_studio_brain_r1_execution.py` L141：`quote_trial(..., "current")` → `quote_trial(..., "claude")`（对齐 L142 `execute(owner, project, "claude")` 与 L145 `claude-sonnet-5-5`）。
   - `backend/tests/test_studio_brain_orchestration.py` L211：`start_trial(..., "current")` → `start_trial(..., "claude")`（该用例测试 `spend.brain_month_used` USD 月度占用）。
   - `backend/tests/test_studio_casting_api.py` L1212（默认国产项目断言 `"USD"` → `"CNY"`）与 L1414–1425（`test_looks_quote_currency_follows_provider`：默认 `deepseek` 断言 `"CNY"`，DB 切 `claude` 断言 `"USD"`，DB 切 `qwen` 断言 `"CNY"`）。
   - `backend/tests/test_studio_casting_integration.py` L530（`mark_style_succeeded` 假结算辅助 SQL）：同时置 `reserved_amount='0', actual_amount='0', reserved_cny='0', actual_cny='0'`（消除默认 CNY 风格任务在假结算后残留 `reserved_cny`）。
3. **新增测试补充**：
   - `backend/tests/test_phase_c1_domestic_agent.py`（T2）：新增断言验证 `studio.storyboard._require_provider_option({"qwen": {"available": True, "model": ""}}, "qwen")` 默认返回 `"qwen4-max"`，且随 `FIONA_STUDIO_QWEN_MODEL="qwen3.8-max"` 动态同步。
4. **v1.1 扩展白名单总计（35 个文件）**：原 28 个文件 + `backend/studio/storyboard.py` + 5 个新增测试文件（`test_studio_brain_r1_provider.py`、`test_studio_brain_r1_execution.py`、`test_studio_brain_orchestration.py`、`test_studio_casting_api.py`、`test_studio_casting_integration.py`）+ `02-spec.md`。
