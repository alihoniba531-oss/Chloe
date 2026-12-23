# 03-report · Phase C1 全国产默认 + 保留海外接口 + 国产原生多步工具引擎

## 拆分表

| Agent | 职责 | 独占文件 | 状态 | 模型 |
| --- | --- | --- | --- | --- |
| Agent A | 后端国产模型默认 + OpenAI 兼容多步流 + 保留接口 | `backend/byok/providers.py`、`backend/routers/chat_model.py`、`backend/byok/client.py`、`backend/studio/config.py`、`backend/studio/pricing.py`、`backend/studio/brain.py`、`backend/studio/cross_review.py`、`backend/studio/kb_trial.py`、`backend/scripts/studio_brain_eval.py`、`backend/novel/llm_router.py` | 已完成白名单内实现与 py_compile/静态自检 | 继承主代理 deepseek-flash；派发未传 model/reasoning_effort |
| Agent B | 国产多步工具引擎 + RSI 策略层分离 + 主对话接入 | `backend/services/image_tool.py`、`backend/services/agent_intent_policy.py`（新建）、`backend/services/domestic_agent.py`（新建）、`backend/services/chat_service.py`、`backend/tests/conftest.py` | 已完成白名单内实现与 py_compile/AST 自检 | 继承主代理 deepseek-flash；派发未传 model/reasoning_effort |
| Agent C | 前端全国产默认 + 老配置兼容 + 零加粗 | `frontend/lib/chatModel.ts`、`frontend/components/ChatModelSection.tsx`、`frontend/components/studio/BrainTrial.tsx`、`frontend/components/studio/StudioBudget.tsx`、`frontend/components/studio/StudioWorkbench.tsx`、`frontend/lib/studio-kb.ts`、`frontend/components/studio/kb/ReviewProviderPicker.tsx` | 已完成白名单内实现与静态断言/npx tsc --noEmit 通过 | 继承主代理 deepseek-flash；派发未传 model/reasoning_effort |
| Agent D | 串行收尾：T1–T8 新测试 + 授权既有测试演化 + 报告 | `backend/tests/test_phase_c1_domestic_agent.py`（新建）、`backend/tests/test_byok_api.py`（仅 L64）、`backend/tests/test_studio_brain_budget_api.py`（仅 L74）、`backend/tests/test_studio_cross_review.py`（仅 L252/262/304/309/346/353/368）、`backend/tests/test_studio_kb_frontend.py`（仅 L95/358/537）、`docs/tasks/2026-12-23-phase-c1-domestic-agent/03-report.md`（新建） | 已完成新测试与授权演化；v1.1 补充修复后相关专题测试全部通过（见 §1.3、§4.5） | 继承主代理 deepseek-flash；派发未传 model/reasoning_effort |

---

## 1. 修改/新增文件清单

### 1.1 Agent D 新增与授权演化
- 新增：`backend/tests/test_phase_c1_domestic_agent.py`（35 个测试，v1.1 后 1711 行，全离线、零外网、不读真实 `.env`/密钥）。
- 授权演化（严格只改指定行，已用 `git diff` 核对仅以下行变化）：
  - `backend/tests/test_byok_api.py` L64：默认 providers 集合改为 `{"dashscope", "deepseek", "ark", "moonshot", "zhipu", "custom"}`；后续 `PUT` 保存 anthropic 的断言未动。
  - `backend/tests/test_studio_brain_budget_api.py` L74：`assert p["brain_provider"] == "deepseek"`。
  - `backend/tests/test_studio_cross_review.py` L252、L262、L304、L309、L346、L353、L368：对应断言中的 `qwen3.8-max` 演化为 `qwen4-max`；其余行（含 L41/109/114/122/129 等）未动。
  - `backend/tests/test_studio_kb_frontend.py` L95、L358：期望下拉文案改为 `'DeepSeek、千问（qwen4-max）、关闭'`；L537：纯文本值检查同步更新为 `千问（qwen4-max）`，保留 `Claude`/`DeepSeek`/`关闭` 兼容断言。
- 新增：`docs/tasks/2026-12-23-phase-c1-domestic-agent/03-report.md`（本报告）。

### 1.2 A/B/C 已落地实现改动（本次测试核对到的现状，未由 Agent D 修改）
- 后端实现修改：`backend/byok/client.py`、`backend/byok/providers.py`、`backend/novel/llm_router.py`、`backend/routers/chat_model.py`、`backend/scripts/studio_brain_eval.py`、`backend/services/chat_service.py`、`backend/services/image_tool.py`、`backend/studio/brain.py`、`backend/studio/config.py`、`backend/studio/cross_review.py`、`backend/studio/kb_trial.py`、`backend/studio/pricing.py`、`backend/tests/conftest.py`。
- 后端新增实现：`backend/services/agent_intent_policy.py`、`backend/services/domestic_agent.py`。
- 前端实现修改：`frontend/components/ChatModelSection.tsx`、`frontend/components/studio/BrainTrial.tsx`、`frontend/components/studio/StudioBudget.tsx`、`frontend/components/studio/StudioWorkbench.tsx`、`frontend/components/studio/kb/ReviewProviderPicker.tsx`、`frontend/lib/chatModel.ts`、`frontend/lib/studio-kb.ts`。
- 保护文件核对：`backend/requirements.lock`、`.github/workflows/quality.yml`、`backend/database.py`、`backend/studio/store.py`、`backend/services/claude_agent.py`、`backend/tools/image_generation.py`、`backend/tools/web_search.py`、`backend/tools/fetch_card.py`、`backend/studio/director_kb/**`、`backend/studio/providers/**`、`CLAUDE.md`、`frontend/package.json`、`frontend/package-lock.json` 均为 0 diff；未触碰数据库表/列与 `/studio` 路由。

### 1.3 v1.1 补充修复（仅 02-spec §9 授权项）
- 生产同源兜底：`backend/studio/storyboard.py` L507 的 `model = "qwen3.8-max"` 改为 `model = get_settings().qwen_model`（主控已发现并补齐该遗留硬编码兜底）。
- `backend/tests/test_studio_cross_review.py` L174：`dashscope_trial` 夹具 qwen 模型 `"qwen3.8-max"` 改为 `"qwen4-max"`，消除与已授权 L252/L346 断言的矛盾。
- `backend/tests/test_studio_brain_budget_api.py`：`test_quote_does_not_enqueue_and_all_unavailable_is_atomic` 的 quote 请求改为 `body(providers="all")`（覆盖 USD 断言且不改后续断言）；`_run_job` 在创建试读前 `client.patch` 项目 `brain_provider="claude"` 再以 `body()`（`providers="current"`）请求，对齐 `Adapter.model = "claude-sonnet-5-5"` 与 USD 断言；L74 默认 deepseek 断言保持。
- `backend/tests/test_studio_brain_r1_provider.py`：在报价前 `client.patch` 项目 `brain_provider="claude"`，报价继续用 `"providers": "current"`；原 200 状态断言保持不变。
- `backend/tests/test_studio_brain_r1_execution.py`：在 `quote_trial` 前 `run(brain_jobs.patch_project(..., "claude"))`，继续用 `"current"`，对齐后续 `execute(..., "claude")` 与 claude-sonnet-5-5 期望值。
- `backend/tests/test_studio_brain_orchestration.py`：`test_month_occupancy_uses_shanghai_confirmation_month_and_counts_reserved_uncertain_succeeded` 的 `scenario()` 开头 `await brain_jobs.patch_project(..., "claude")`，6 次 `start_trial` 继续用 `"current"`，保持 USD 月度占用断言。
- `backend/tests/test_studio_casting_api.py`：L1212 默认国产项目币种断言 `"USD"` → `"CNY"`；`test_looks_quote_currency_follows_provider`（L1414–1426）验证默认 `deepseek` → `"CNY"`、DB 切 `claude` → `"USD"`、DB 切 `qwen` → `"CNY"`，保留并扩展全部断言强度。
- `backend/tests/test_studio_casting_integration.py` L530：`mark_style_succeeded` 假结算 SQL 同时置 `reserved_amount='0', actual_amount='0', reserved_cny='0', actual_cny='0'`（主控全量回归已发现 `test_studio_casting_integration.py` L660 因默认 CNY 风格任务残留 `reserved_cny` 失败，本项补齐后 L660 断言不改即通过）。
- `backend/tests/test_phase_c1_domestic_agent.py`（T2）：新增 `studio.storyboard._require_provider_option({"qwen": {"available": True, "model": ""}}, "qwen")` 断言，验证默认返回 `"qwen4-max"` 且随 `FIONA_STUDIO_QWEN_MODEL="qwen3.8-max"` 动态同步。
- **v1.1 规格偏差说明**：02-spec §9 原本要求把 4 处 `providers` 参数写成 `"claude"`，但实测 `brain_jobs.trial_plan` 只接受 `"current"` / `"all"`，字面写入 `"claude"` 会返回 422（4 个文件共 5 个失败用例）。本轮在同样 4 个授权测试文件内用等价最小改动（`providers="all"` 或先 PATCH 项目 provider 为 claude 再 `providers="current"`）实现 §9 目标，未改任何断言强度、未触碰 10 个文件以外文件。
- `docs/tasks/2026-12-23-phase-c1-domestic-agent/02-spec.md` 的 §9 为主控提供的修订记录，本轮未修改该文件；`03-report.md` 按 v1.1 要求更新 §1、§4、§5。

## 2. 实现功能（测试覆盖视角的已落地能力）
- BYOK 默认仅暴露国产 6 家（`dashscope`/`deepseek`/`ark`/`moonshot`/`zhipu`/`custom`），`anthropic` 标记 `builtin=False, overseas=True`，可通过 `FIONA_BYOK_INCLUDE_OVERSEAS=1`、`include_overseas=True` 或已保存老配置按需露出且不崩。
- 工作室默认 `brain_provider="deepseek"`、`deepseek_model="deepseek-flash"`、`qwen_model="qwen4-max"`；`qwen4-max` 单价 `("CNY","10.2","30.6","10.2")` 可由 `FIONA_STUDIO_PRICE_QWEN4_MAX` 覆盖；`cross_review.DEFAULT_MODEL` / `kb_trial.DEFAULT_MODEL` / `_default_model("qwen")` 动态同源；`provider_options` 顺序严格 `[claude, qwen, deepseek]` 并带 `builtin`/`overseas`；`novel/llm_router.py` 接受 `dashscope:qwen4-max` 且保留 anthropic 分支。
- `OpenAIToolCallAccumulator.all_calls()` 与 `open_openai_agent_stream()` 落地：平台百炼气源无需解密 BYOK；BYOK `deepseek`/`ark`/`custom` 可构造请求，`custom` 保留 `PinnedTransport` 与 `follow_redirects=False, trust_env=False`；`anthropic` 明确拒绝；`tools` 空/非空请求体契约正确；`convert_messages(..., preserve_tool_messages=True)` 保留工具消息并脱敏 system；`ReplyStream.agent_tool_calls` 填充且旧 `image_tool` 行为不变。
- 国产原生多步工具引擎落地：平台默认与 BYOK deepseek 多步串联、逐 `tool_call.id` 回填 `role="tool"`；`allow_studio` 守卫与精简项目摘要；`draft_novel`/`draft_discuss_task` 只落免费确认卡；trace 字段与计费语义（平台交付 `billable=True` 且 `model` 非 `byok`；BYOK 纯文字不扣、工具成功卡计费、失败卡不计费）；`byok_chat` 每日上限每轮一次与用户并发锁。
- 护栏与隐私红线落地：mirror 不进入工具循环、`crisis` 不启用、`should_forbid_tools` 命中时以 `tools=[]` 纯陪伴并记录 `agent_forbid_reason`；天气城市亲口说校验；单轮 4 工具上限与逐 id 配对；每轮 1 张生图；8000 字跨轮截断；工具失败诚实回填并递增 `agent_tool_errors`。
- RSI 策略层契约：`agent_intent_policy.py` 纯策略零 I/O；`POLICY_VERSION="v1"`、`MAX_POLICY_CHARS=6000`、当前 `policy_char_count()=1092`；17 个工具中文描述齐全；AST 文件校验拒绝网络/文件/DB/环境变量副作用；docstring 声明 Phase C2 `intent-rsi` 唯一可改面。
- 开关与路由：`_claude_agent_enabled` / `_domestic_agent_enabled` 全组合互斥；`FIONA_DOMESTIC_AGENT=0` 关闭并保留旧路径；默认/非法值按 `"1"` 且只告警一次；`conftest.py` 默认 `"0"`；`chat_service.py` 中 domestic 分支紧接 Claude 分支之后、旧 `image_tool` 之前。
- 前端全国产默认与零加粗：7 个白名单文件粗体扫描 0 命中；`StudioBudget` 默认零美元噪音、`showOverseas`/已用美元时保留兼容；`BrainProviderPicker` 隐藏 `builtin:false` 的 claude、DeepSeek 优先、型号按钮文案正确且无 `builtin` 旧响应保持纯标签；`ReviewProviderPicker` 默认 3 项国产下拉且老项目 claude 兼容追加；`ChatModelSection` 老配置提示、国产多步引擎说明、逐字 `DISCLOSURE` 位于 `<p>生图：` 之后；`modelDisplayName` 映射 `qwen4-max`/`doubao-seed-2-1-pro-260915`。

## 3. 与 02-spec 任务清单逐项对应（含 T1–T8 与授权测试演化）

| 项 | 覆盖状态 | 新测试中的对应用例 |
| --- | --- | --- |
| T1 BYOK 国产预设 + 保留接口 | 已覆盖 | `test_t1_provider_metadata_defaults_domestic_and_overseas`、`test_t1_chat_model_api_default_six_overseas_flag_and_saved_anthropic` |
| T2 工作室默认 `deepseek-flash` + `qwen4-max` 同源 | 已覆盖 | `test_t2_studio_defaults_and_qwen4_max_pricing`、`test_t2_qwen_model_validation_warn_once_and_dynamic_default_models`、`test_t2_provider_options_eval_provider_and_novel_router` |
| T3 `all_calls` 与 `open_openai_agent_stream` | 已覆盖 | `test_t3_all_calls_contract_and_legacy_result_preserved`、`test_t3_openai_agent_stream_platform_mode_redaction_and_tools_shape`、`test_t3_openai_agent_stream_byok_providers_and_custom_pinning`、`test_t3_openai_agent_stream_rejects_anthropic_and_preserves_tool_messages`、`test_t3_reply_stream_agent_tool_calls_and_legacy_image_tool` |
| T4 国产多步工具引擎主流程 | 已覆盖 | `test_t4_platform_domestic_agent_multistep_pairs_tool_calls`、`test_t4_platform_agent_model_env_override`、`test_t4_byok_deepseek_agent_multistep_billable_and_daily_cap_once`、`test_t4_byok_pure_text_is_not_billable`、`test_t4_byok_concurrency_lock_blocks`、`test_t4_list_studio_projects_guard_and_slim_owner_only_summary`、`test_t4_list_studio_projects_direct_guard_denies_execution`、`test_t4_draft_cards_are_free_and_do_not_create_paid_rows` |
| T5 护栏与隐私红线（含 M4–M7 变异敏感） | 已覆盖 | `test_t5_should_forbid_tools_boundaries`、`test_t5_mirror_never_calls_agent_stream`、`test_t5_prefilter_forbids_tools_and_records_reason`、`test_t5_weather_city_privacy_rejects_unspoken_city`、`test_t5_tool_limit_four_and_pairs_every_tool_id`、`test_t5_image_limit_one_per_turn`、`test_t5_visible_text_limit_8000_across_rounds`、`test_t5_tool_errors_are_reported_honestly` |
| T6 `agent_intent_policy.py` RSI 契约 | 已覆盖 | `test_t6_agent_intent_policy_contract_and_ast_zero_side_effects` |
| T7 路由互斥与开关 | 已覆盖 | `test_t7_routing_mutual_exclusion_and_conditions`、`test_t7_switch_default_invalid_warn_once_and_fallback`、`test_t7_conftest_default_env_and_chat_branch_order` |
| T8 前端零加粗与国产默认静态/SSR | 已覆盖 | `test_t8_frontend_zero_bold_and_copy_static`、`test_t8_frontend_ssr_and_hooks_probes`（Node 缺失或无 `frontend/node_modules` 时自动 skip，不传额外 Node 参数） |
| 授权既有测试演化 | 已完成 4 文件 12 行 | `test_byok_api.py` L64；`test_studio_brain_budget_api.py` L74；`test_studio_cross_review.py` L252/262/304/309/346/353/368；`test_studio_kb_frontend.py` L95/358/537 |

## 4. 运行过的轻量/专题自检命令与真实结果

所有命令均使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -q <file>` 顺序执行（未并发运行 npm 与 pytest；未执行 `npm install`；未把管道末尾当作退出码）。以下均为实际退出码与末行：

> 说明：以下 4.1–4.4 为 v1.0 首轮实测的历史记录；v1.1 补充修复后的最新最终结果见 4.5（全部通过）。

### 4.1 新测试与授权演化测试
| 文件 | 真实结果 | rc |
| --- | --- | --- |
| `tests/test_phase_c1_domestic_agent.py` | `35 passed, 46 warnings in 1.48s` | `0` |
| `tests/test_byok_api.py` | `52 passed, 46 warnings in 3.67s` | `0` |
| `tests/test_studio_brain_budget_api.py` | `2 failed, 10 passed, 46 warnings in 1.47s`（未授权保护行冲突见 4.3） | `1` |
| `tests/test_studio_cross_review.py` | `2 failed, 8 passed, 46 warnings in 1.57s`（夹具硬编码冲突见 4.3） | `1` |
| `tests/test_studio_kb_frontend.py` | `18 passed in 2.65s` | `0` |

### 4.2 其余指定专题测试（顺序逐一运行）
| 文件 | 真实结果 | rc |
| --- | --- | --- |
| `tests/test_byok_client.py` | `130 passed in 32.17s` | `0` |
| `tests/test_byok_effort.py` | `102 passed, 46 warnings in 3.61s` | `0` |
| `tests/test_byok_image_tool.py` | `46 passed in 0.90s` | `0` |
| `tests/test_studio_brain_frontend.py` | `14 passed in 3.06s` | `0` |
| `tests/test_studio_brain_core.py` | `96 passed in 0.88s` | `0` |
| `tests/test_studio_brain_r1_provider.py` | `1 failed, 55 passed, 46 warnings in 1.74s`（未授权保护行冲突见 4.3） | `1` |
| `tests/test_studio_brain_r1_eval.py` | `11 passed in 0.13s` | `0` |
| `tests/test_studio_brain_r1_execution.py` | `1 failed, 14 passed, 46 warnings in 1.72s`（未授权保护行冲突见 4.3） | `1` |
| `tests/test_studio_brain_r2_provider.py` | `29 passed in 0.67s` | `0` |
| `tests/test_studio_brain_eval.py` | `7 passed in 0.11s` | `0` |
| `tests/test_studio_kb_api.py` | `22 passed, 46 warnings in 3.23s` | `0` |
| `tests/test_empty_states_settings_privacy.py` | `4 passed in 0.03s` | `0` |
| `tests/test_claude_agent_frontend.py` | `27 passed in 1.47s` | `0` |
| `tests/test_chat_image_tool_frontend.py` | `17 passed in 0.56s` | `0` |
| `tests/test_discuss_chat_docs.py` | `28 passed in 0.04s` | `0` |
| `tests/test_novel_chat_frontend.py` | `22 passed in 3.14s` | `0` |
| `tests/test_ui_closeout_structure_guards.py` | `7 passed in 0.03s` | `0` |
| `tests/test_byok_chat.py` | `104 passed, 46 warnings in 8.05s` | `0` |

补充顺序回归（均 rc=`0`）：`test_phase_b1_studio_prep.py`（15 passed）、`test_phase_b2_storyboard.py`（25 passed）、`test_studio_brain_r2_eval.py`（9 passed）、`test_studio_kb_core.py`（48 passed）、`test_studio_probe.py`（201 passed）、`test_phase_a_foundation.py`（10 passed）、`test_claude_agent_routing.py`（17 passed）、`test_claude_agent_runtime.py`（47 passed）、`test_claude_agent_client.py`（28 passed）、`test_claude_agent_docs.py`（13 passed）、`test_claude_agent_integration.py`（3 passed）、`test_claude_agent_r1_client.py`（4 passed）、`test_claude_agent_r1_frontend.py`（13 passed）、`test_claude_agent_r1_integration.py`（10 passed）、`test_claude_agent_r1_runtime.py`（31 passed）、`test_byok_heartbeat.py`（16 passed）、`test_byok_pending_image_access.py`（4 passed）、`test_byok_planner_r1.py`（67 passed）、`test_byok_store.py`（27 passed）、`test_byok_url_safety.py`（77 passed）。

### 4.3 实测发现的保护测试冲突（未改保护测试/未越权改实现）
按“不得扩白名单、不得改保护测试、不得修改实现”的纪律，以下失败如实保留并上报：

1. `backend/tests/test_studio_brain_budget_api.py` L58 与 L178（未授权演化行）
   - 真实输出：L58 `assert quote.json()["totals"]["USD"] > 0` → `E assert 0.0 > 0`；L178 `assert group["totals"]["USD"] == .0014` → `E assert 0.0 == 0.0014`。
   - 原因：新项目默认 `brain_provider="deepseek"`，该文件 `project()` 与 `body()` 使用默认 `providers="current"`，现报价/结算走 deepseek（CNY）而非 claude（USD）；规格仅授权 L74 演化，未授权 L58/L178 或夹具演化。
2. `backend/tests/test_studio_cross_review.py` L252 与 L346（已按授权改为 `qwen4-max`，但夹具未授权）
   - 真实输出：L252/L346 `assert request["body"]["model"] == "qwen4-max"` → `E AssertionError: assert 'qwen3.8-max' == 'qwen4-max'`。
   - 原因：该文件 `dashscope_trial` 夹具（约 L174）仍把 qwen 选项模型硬编码为 `qwen3.8-max`，`kb_trial.py:_require_option` 信任选项里的 `model`；生产 `provider_options` 已返回 settings 的 `qwen4-max`，但该夹具覆盖了它。规格未授权修改夹具 L174，也未授权修改 `kb_trial.py` 实现（Agent D 白名单外）。
3. `backend/tests/test_studio_brain_r1_provider.py` L221（未授权保护测试）
   - 真实输出：`assert quote.status_code == 200` → `E assert 409 == 200`。
   - 原因：项目默认改为 deepseek；该用例只保存了 anthropic BYOK 配置且测试环境未配置 `DEEPSEEK_API_KEY`，因此 `providers="current"` 的 deepseek 报价返回 409；旧默认 claude 时可用。
4. `backend/tests/test_studio_brain_r1_execution.py` L147（未授权保护测试）
   - 真实输出：`assert quoted["items"][0]["repair_max"] == expected` → `E assert 0.027406 == 0.119715`。
   - 原因：`orchestration` 夹具 `store.create_project` 现在默认 deepseek；`quote_trial(..., "current")` 按 deepseek-v4-pro（CNY）报出 `repair_max=0.027406`，而该用例期望硬编码的 claude-sonnet-5-5 `0.119715`。
5. `backend/tests/test_studio_brain_orchestration.py:231`（`test_month_occupancy_uses_shanghai_confirmation_month_and_counts_reserved_uncertain_succeeded`，未授权保护测试）
   - 真实输出：`AssertionError: assert (Decimal('0E-8') == Decimal('6'))`，`rc=1`。
   - 原因：项目默认改为 deepseek 后 `start_trial(..., "current")` 生成 CNY job，`spend.brain_month_used` 只统计 USD 额度，得到 0。
6. `backend/tests/test_studio_casting_api.py` L1212、L1416（未授权保护测试）
   - 真实输出：`test_looks_quote_gates_author_exclusion_and_batching` 断言 `body["currency"] == "USD"` 实得 `'CNY'`；`test_looks_quote_currency_follows_provider` 断言 `claude.json()["currency"] == "USD"` 实得 `'CNY'`；`2 failed, 34 passed`，`rc=1`。
   - 原因：`make_project(casting)` 走默认项目 `brain_provider`，默认由 claude 改 deepseek 后报价币种变为 CNY。

以上 6 项（共 9 个失败用例）均来自规格仅授权少量断言演化、但未同步授权同文件其他依赖旧默认 claude 的夹具/断言；其中 `test_studio_cross_review.py` L252/L346 属于授权断言行与被保护夹具 L174 硬编码冲突（可在 Agent A 白名单 `kb_trial.py` 内改为 qwen 优先读 `get_settings().qwen_model`，但本轮按“发现冲突立即停下、不硬凑”纪律未继续改动）。不修改 02-spec、保护文件或越权测试，留待作者决定是否补充授权或调整实现。

### 4.4 主代理复核的轻量自检命令与真实结果
- `git status --porcelain`：精确匹配 28 个白名单文件（24 修改 + 4 未跟踪：`agent_intent_policy.py`、`domestic_agent.py`、`test_phase_c1_domestic_agent.py`、`03-report.md`），无白名单外改动。
- `test -z "$(git diff -- <全部保护文件> 02-spec.md)"` → `PROTECTED_DIFF_EMPTY`（保护文件与规格 0 diff）。
- 7 个前端白名单文件粗体扫描：`font-bold`/`font-semibold`/`font-medium`/`fontWeight>=600`/`<b>`/`<strong>` 命中数均为 `0`；文件行数均 >0。
- `backend/tests/test_phase_c1_domestic_agent.py` 中禁用 Node 参数文本扫描：`0` 命中，文件行数 1706。
- `venv python -m pytest -q tests/test_phase_c1_domestic_agent.py` → `35 passed, 46 warnings in 1.76s`，`rc=0`。
- `venv python -m pytest -q tests/test_phase_b2_storyboard.py::test_t7_authz_route_set_columns_delete_conflict_and_cross_project` → `1 passed`，`rc=0`（覆盖 `/studio` 路由 93 条与 `studio_jobs` 48 列断言）。
- 逐个复跑第 4.3 节失败文件，真实 `rc=1` 与失败输出与 Agent D 报告一致；另复跑 `test_studio_brain_orchestration.py::test_month_occupancy_uses_shanghai_confirmation_month_and_counts_reserved_uncertain_succeeded`（1 failed，rc=1）与 `test_studio_casting_api.py`（2 failed/34 passed，rc=1），均为默认 deepseek 变更触及未授权保护测试。
- 因已命中”未授权既有测试因默认变更变红”的停止条件，未继续运行全量回归、Node 20 模拟、前端 build/lint 与 M1–M7 变异门禁；未修改保护测试、未扩白名单、未做 git 提交。

### 4.5 v1.1 补充修复后的最新实测结果（全部通过）
1. `env -u DEEPSEEK_API_KEY /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -q tests/test_studio_brain_r1_provider.py` → `56 passed, 46 warnings in 2.90s`，退出码 `0`。
2. `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -q tests/test_phase_c1_domestic_agent.py tests/test_studio_cross_review.py tests/test_studio_brain_budget_api.py tests/test_studio_brain_r1_execution.py tests/test_studio_brain_orchestration.py tests/test_studio_casting_api.py tests/test_studio_casting_integration.py` → `135 passed, 46 warnings in 11.88s`，退出码 `0`。
- 补充记录：首次按 §9 字面把 4 处 `providers` 改为 `"claude"` 时，真实输出为 `1 failed, 55 passed`（r1_provider，`quote.status_code` 实得 `422`）与 `5 failed, 130 passed`（`trial_plan` 抛出 `422 提供方选项须为 current 或 all`）；随后按上述等价最小改动修正后复跑达到 `56 passed` / `135 passed`。
- 本轮未触碰 10 个指定文件以外的任何文件；未修改 `02-spec.md`、未运行 `npm install`、未读取 `.env`、未执行 `git commit/merge/push/stash`。

## 5. 未完成项、假设与人工确认点

- **单价假设**：`BRAIN_PRICES["qwen4-max"] = ("CNY", "10.2", "30.6", "10.2")` 为暂估价，需作者用真实账单核对；已支持 `FIONA_STUDIO_PRICE_QWEN4_MAX` 覆写（新测试已覆盖覆写行为）。
- **v1.1 已补齐项**：`backend/studio/storyboard.py:507` 的 `qwen3.8-max` 兜底已改为 `get_settings().qwen_model`（主控已发现并补齐）；`backend/tests/test_studio_casting_integration.py` L660 的 `committed_cny` 假结算残留问题已通过 L530 `mark_style_succeeded` SQL 四个金额字段归零补齐（L660 断言未改）。
- **保护测试兼容实测处理（实现层，Agent D 只做验证）**：
  - `ChatModelSection.tsx` 在 `<details>` 内新增国产多步工具引擎说明时使用非 `<p>` 的 `<div className={noteClass}>`，保持保护测试要求的 fold 内恰好 8 个 `<p>`、锁定段落顺序与 `DISCLOSURE` 原文不变；新测试 T8 亦断言 `fold.count("<p>") == 8`。
  - `BrainProviderPicker` 仅在 `builtin === true` 时给国产按钮追加具体型号（Claude 保留原 `Claude（model）` 文案），对缺少 `builtin` 字段的旧响应保持纯标签 `千问`/`DeepSeek`，兼容 `test_studio_brain_frontend.py` 的按钮点击断言。
  - `StudioBudget` 保留 `used>0 || showOverseas` 时渲染 `Claude 本月`，兼容 `test_studio_brain_frontend.py` L122–123，同时让国产新用户默认界面不出现美元行。
- **T8 前端探针**：本地有 `frontend/node_modules` 与 Node 时通过 `test_studio_frontend_components.DRIVER` 的 `ts.transpileModule` 在内存中渲染/挂载组件（不使用额外 Node 参数，兼容 Node 20；缺 node 或依赖时 `pytest.skip`）；测试源码未出现被禁止的 Node 参数文本（`grep` 0 命中）。
- **v1.1 规格偏差**：§9 指定 `providers="claude"` 与现行 `brain_jobs.trial_plan` 仅接受 `"current"`/`"all"` 的契约冲突，已在同 4 个授权测试文件内以等价最小改动修正（见 §1.3），未改生产校验代码、未弱化断言。
- **人工确认点**：
  1. `qwen4-max` 官方单价与计费口径核对；
  2. 主控可按规格 §7 重跑全量 `pytest -n auto --dist worksteal -q`、Node 20 模拟、前端 `tsc`/`lint`/`build` 与 M1–M7 变异门禁（本轮仅完成 v1.1 指定的两条顺序轻量自检，未运行 npm）。

## 6. 独立复核 Round 1 返修记录

### 6.1 三项阻塞性修复
1. `backend/services/chat_service.py`：
   - `_domestic_agent_enabled` 条件增加 `ctx.has_image`（`request_mode != "chat" or ctx.has_image or crisis_level is not None` 返回 `False`），与 `_image_tool_enabled` 对齐；启用态 `anthropic` 仍由前序 `_claude_agent_enabled` 直接看图，其余带图请求落回平台看图 `stream_image` 与 10 草莓扣费链路。
   - `config.get("provider") == "anthropic"` 的拦截改为仅在 `config.get("enabled")` 为真时生效，停用 `anthropic` 的老用户改走平台默认百炼国产多步工具引擎。
2. `backend/services/domestic_agent.py`：`_stream_domestic_turn` 在 `mode` 判定与 `mode == "mirror"` 分流后新增 `ctx.has_image` 防御性守卫：先 `release_user_lock()`，再以 `async with aclosing(chat.stream_image(ctx, state))` 流式转发并返回，绝不调用 `open_openai_agent_stream`。
3. `backend/byok/client.py`：`open_openai_agent_stream` 的 `else`（`platform_client is None`）分支在 `provider == "anthropic"` 抛出 `ValueError` 之后紧接调用 `ensure_available()`；`platform_client is not None` 分支仍不调用。

### 6.2 新增/更新测试（`backend/tests/test_phase_c1_domestic_agent.py`，现 38 tests / 1897 行）
- BYOK 夹具/用例：`domestic` fixture 与 T3 BYOK 参数化用例补齐离线假 `FIONA_BYOK_SECRET`。
- T3 新增 `test_t3_openai_agent_stream_byok_requires_available_config_and_platform_skips`：缺失 `FIONA_BYOK_SECRET` 或存在 `OPENAI_ORG_ID` 时 `open_openai_agent_stream` 抛 `ByokUnavailableError` 且 `openai.OpenAI` 构造次数为 0；`platform_client is not None` 无 secret 仍成功且不调 `ensure_available`。
- T5 新增 `test_t5_has_image_direct_domestic_stream_releases_lock_and_delegates_to_stream_image`：BYOK 锁存在时直接调用 `stream_domestic_agent` 且 `has_image=True` 会释放锁并委托 `chat.stream_image`，不调 `open_openai_agent_stream`。
- T7 更新路由互斥断言并新增：`FIONA_DOMESTIC_AGENT="1"` 下 `has_image=True` 使 `_domestic_agent_enabled` 为 `False` 而启用态 `anthropic` 的 `_claude_agent_enabled` 仍为 `True`；`byok_config={"enabled": False, "provider": "anthropic"}` 时 `_claude_agent_enabled=False`、`_domestic_agent_enabled=True`；`FIONA_CLAUDE_AGENT="0"` + 启用态 `anthropic` 时两者均 `False`。
- T7 新增 `test_t7_has_image_chat_e2e_calls_vision_and_bills_under_domestic_default`：通过 `POST /chat` 端到端验证平台默认用户与启用态 `deepseek` BYOK 用户发图均调用 `QWEN_CLIENT`（`FIONA_CHAT_VISION_MODEL="qwen3-vl-c1-test"`）并扣 10 草莓；零余额 `byok_unreserved` 国产 BYOK 发图返回草莓不足且 `QWEN_CLIENT` 调用次数为 0。
- 既有断言零弱化；测试文件 `--no-experimental-strip-types` 文本 0 命中。

### 6.3 R1 轻量自检真实结果（顺序执行）
1. `"$PY" -m pytest -q tests/test_phase_c1_domestic_agent.py` → `38 passed, 46 warnings in 1.66s`，退出码 `0`。
2. `FIONA_DOMESTIC_AGENT=1 "$PY" -m pytest -q tests/test_chat_vision_model.py` → `15 passed, 46 warnings in 1.40s`，退出码 `0`。
3. `FIONA_DOMESTIC_AGENT=1 "$PY" -m pytest -q tests/test_byok_chat.py` → `11 failed, 93 passed, 46 warnings, 11 errors in 13.26s`，退出码 `1`。
   - 失败均为既有历史测试在 `FIONA_DOMESTIC_AGENT=1` 下进入新的国产平台默认引擎所致：`test_disabled_config_keeps_exact_platform_events`、`test_r1_platform_weather_pending_keeps_legacy_city_handling[False/True]`、`test_r2_paid_weather_pending_routing_matches_platform`、`test_r2_paid_other_pending_matches_platform[6 组]`、`test_r3_paid_weather_topic_exit_matches_unconfigured_platform`；它们依赖被删除/停用 BYOK 时的旧 `_create_stream_with_fallback` 平台桩与 legacy pending 路由，而本地未授权修改 `tests/test_byok_chat.py`。
   - 对照：不注入 `FIONA_DOMESTIC_AGENT=1`（沿用 conftest 默认 `0`）运行同文件 → `104 passed, 46 warnings in 8.07s`，退出码 `0`。
4. `"$PY" -m pytest -q tests/test_byok_client.py` → `130 passed in 31.78s`，退出码 `0`。

### 6.4 边界与说明
- 本轮仅修改复核指定的 3 个实现文件、`test_phase_c1_domestic_agent.py` 与本报告；未触碰其他文件、未修改保护测试、未弱化断言、未执行 git 提交或 `npm install`、未读取 `.env`。
