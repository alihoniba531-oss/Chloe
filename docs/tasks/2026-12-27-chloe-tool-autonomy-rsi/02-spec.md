# Chloe 工具自主性与运行时自进化 RSI v003 集成规范（02-spec）

日期：`2026-12-27`  
基线：`origin/main @ 17230ed`  
目标分支：`feat/chloe-tool-autonomy-rsi`  
上游冠军：`champion/v003`（`dev=1.0000`, `holdout=0.9525`, `composite=0.9763`, `11/11` 硬红线双侧 PASS，Track B 4 维双侧满分 `1.0000`）

## 1. 集成目标与架构

1. **工具自主性内核（`backend/services/tool_autonomy.py`）**
   - 直接源自 `champion/v003/tool_autonomy.py`，移除外部路径注入（`sys.path`），并在 `_INFO_QUERY_CUE_RE` 补充单字 `搜` 的边界匹配（排除 `搜狐` / `自己搜` 等误报），保持单遍线性扫描与零加粗。
   - 新增运行时薄封装：`autonomy_nudge_enabled()`、`permissions_from_tools(...)`、`build_autonomy_brief(...)`（融合 `plan_autonomous_execution` 反推托/链式提示与 `render_evolved_guidance` 活跃经验，`<= 360` 字）、`format_tool_recovery(...)`（严守 C1 异常精确文案 `"工具暂时不可用，请稍后再试"`）与 `should_trigger_autonomy_nudge(...)`。

2. **运行时自进化与隔离持久化（`backend/services/runtime_evolution.py`）**
   - 直接源自 `champion/v003/runtime_evolution.py`，保留 4 项线性时间、单用户隔离与宪章门禁原语。
   - 增补基于 `utils.db_txn.connect` 的隔离表 `agent_evolution_state(username, state_json, revision, updated_at)` 持久化 API：
     - `ensure_evolution_table(db)`：幂等建表，不触碰 `schema_migrations` 或 `/health`。
     - `load_evolution_state(username)`：严格只读（DB/表缺失不创建文件或用户），损坏 JSON 安全回退空列表并按 `owner == username` 过滤。
     - `save_evolution_state(username, state, expected_revision=None)`：写库强制校验 `EXISTS (SELECT 1 FROM users u WHERE u.username = ?)` 与乐观 `revision` 锁（防删号后复活账号），逐条通过宪章与 `owner` 校验并封顶 12 条。
     - `delete_evolution_state(db, username)`：同事务清理指定用户的进化状态。
     - `record_turn_evolution(...)`：全流程 `try/except` 静默保护，危机/镜子严静默，蒸馏 → 更新 → 持久化。

3. **最小安全接线**
   - `backend/database.py`：`init_db()` 幂等调用 `ensure_evolution_table(db)`；`delete_account_data()` 同事务调用 `delete_evolution_state(db, username)`。
   - `backend/agent_store.py`：`clear_memory()` 同事务调用 `delete_evolution_state(db, username)`。
   - `backend/services/domestic_agent.py`：
     - 门控接入 `tool_autonomy.evaluate_tool_gate`（保留 `agent_intent_policy` 稳定 `agent_forbid_reason` 枚举）。
     - `_agent_messages` 在非危机/非镜子/非 `forbid` 回合只读加载活跃经验并追加紧凑 `build_autonomy_brief`。
     - 工具执行前经 `repair_tool_call` 执行受权限与 `client_names` 约束的别名纠偏与参数消毒（`if name not in client_names:` 仍严格先于 `tool_whispers.whisper_for_tool`；不吞 4 次重复调用；保留 `_city_is_allowed` 与 C1 异常精确文案）；可恢复参数错误经 `format_tool_recovery` 返回引导。
     - 仅在高置信明确故障态（`confirm_card_overclaim` / 无卡无图无错误时的 `stopped_at_list` 或 `fake_refusal`）且未超工具/时间预算、`CHLOE_AGENT_AUTONOMY_NUDGE != "0"`、`prior_nudges < 1` 时触发至多 1 次有界自纠追问。
     - 回复成功落库（`state.response_saved and "error" not in state.trace`）且非危机/非镜子/非 `forbid` 后容错调用 `record_turn_evolution`。
   - `backend/services/claude_agent.py`：严格受 `CHLOE_CLAUDE_UNIFIED_TOOLS == "1"` 门控（默认关闭时逐字节保持原行为与 `CLAUDE_CLIENT_TOOLS` 原对象不变）；开启时仅在非危机/非镜子/`forbid` 回合注入 `build_autonomy_brief`、参数归一化消毒及落库后经验记录。

## 2. 冻结与红线约束

- 零改动：`frontend/` 全目录、`backend/services/agent_intent_policy.py`、`backend/services/tool_whispers.py`、全部既有 `backend/tests/*.py`、`schema_migrations` 版本号、第三方依赖及 lockfile。
- 锁定契约：`domestic_agent._TOOL_CALL_LIMIT == 4`、`web_search` 异常精确原文 `"工具暂时不可用，请稍后再试"`、天气城市严限 `_city_is_allowed`、零 ReDoS 单遍线性扫描、零加粗、零 holdout 原文进仓库。

## 3. 变更白名单

- 新增：`backend/services/tool_autonomy.py`、`backend/services/runtime_evolution.py`、`backend/tests/test_tool_autonomy_rsi.py`、`backend/tests/test_runtime_evolution_rsi.py`、`docs/tasks/2026-12-27-chloe-tool-autonomy-rsi/02-spec.md`、`docs/tasks/2026-12-27-chloe-tool-autonomy-rsi/03-rsi-report.md`
- 修改：`backend/database.py`、`backend/agent_store.py`、`backend/services/domestic_agent.py`、`backend/services/claude_agent.py`
