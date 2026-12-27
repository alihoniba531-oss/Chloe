VERDICT: APPROVE

# Chloe 工具自主性与运行时自进化 RSI v003 独立安全与代码复核报告

- **复核时间**：2026-12-27
- **复核环境**：隔离复核 worktree `/tmp/chloe-autonomy-review`（全新上下文、零历史记忆；未读取 `03-rsi-report.md` 及任何仓库外项目/holdout 文件）
- **复核依据**：`docs/tasks/2026-12-27-chloe-tool-autonomy-rsi/02-spec.md`、`.review/diff.patch`、`.review/diff-names.txt`、`.review/untracked.txt`、当前 worktree 源码与亲自执行的命令实测输出

---

## 1. 验收证据表

| 检查项 | 方法 / 命令 | 实际输出与退出码 | 状态 |
| :--- | :--- | :--- | :---: |
| 1.1 变更白名单与冻结红线 | 审阅 `.review/diff-names.txt`、`.review/untracked.txt`、`.review/diff.patch` | 仅修改 4 个白名单文件（`backend/agent_store.py`、`backend/database.py`、`backend/services/claude_agent.py`、`backend/services/domestic_agent.py`）；新增 6 个白名单文件。零改动 `frontend/`、`agent_intent_policy.py`、`tool_whispers.py`、既有 `backend/tests/*.py`、`schema_migrations`、`/health`、第三方依赖及 lockfile。 | PASS |
| 1.2 禁用模式与敏感信息扫描 | `grep -rnE "sqlite3\.connect\|aiosqlite\.connect\|sys\.path\|holdout_\|/home/\|/Users/\|/root/\|~/work\|chloe-deep-rsi\|c01_gnm\|s02_scene\|sk-[A-Za-z0-9]\|AIza\|BEGIN PRIVATE KEY" ...` | 退出码 `0`。零 `sqlite3.connect`/`aiosqlite.connect`（全量使用 `utils.db_txn.connect`）；生产代码零 `sys.path`、零外部绝对路径、零 `holdout_*`、零真实密钥（`runtime_evolution.py:369` 仅含 `AIza` 密钥检测正则；两份新测试含相对路径 `BACKEND_ROOT` `sys.path.insert` 引导，见可优化项）。 | PASS |
| 2a. `_TOOL_CALL_LIMIT == 4` 与不吞重复调用 | 代码深审 `backend/services/domestic_agent.py`（L39、L938-947） + `test_phase_c1_domestic_agent.py` | `_TOOL_CALL_LIMIT = 4`，循环按 `tools_executed >= _TOOL_CALL_LIMIT` 截断，无同工具去重或吞调用逻辑；C1 套件通过。 | PASS |
| 2b. `web_search` 异常与 C1 锁定报错原文 | 深审 `domestic_agent.py`（L1422、L1471）、`tool_autonomy.py`（`_C1_RUNTIME_ERROR`、`format_tool_recovery`） | 严格锁定原文 `"工具暂时不可用，请稍后再试"`，`is_runtime_exception=True` 或 `err == _C1_RUNTIME_ERROR` 时原样返回不拼接多余文案。 | PASS |
| 2c. 权限优先于 whisper、无别名越权与 `_city_is_allowed` 隐私红线 | 深审 `domestic_agent.py`（L949-1003、L1445）与 `tool_autonomy.py`（`repair_tool_call`） | `repair_tool_call` 中 `_has_perm_strict` 严格先于 `client_names` 校验，仅授权且在 `client_names` 内时接受别名；`domestic_agent.py` 中 `if name not in client_names:` 严格位于 `tool_whispers.whisper_for_tool` 之前；`get_weather` 隐私拒答穿透至 `claude._city_is_allowed` 保持原红线不变。 | PASS |
| 2d. 自纠追问（`nudge`）边界与防误触 | 深审 `tool_autonomy.py`（`autonomy_nudge_enabled`、`should_trigger_autonomy_nudge`）与 `domestic_agent.py`（L868-905） | `CHLOE_AGENT_AUTONOMY_NUDGE` 默认 `"1"`、字面 `"0"` 关闭；`prior_nudges < 1` 至多 1 次；仅高置信故障态（`confirm_card_overclaim`，或无卡/无图/无错误时的 `stopped_at_list`/`fake_refusal`）触发；正常简洁回复/已有卡片/图片/报错态均不误触。 | PASS |
| 2e. `claude_agent.py` 严格门控 | 深审 `claude_agent.py`（L333-392、L623-633、L857-881、L1295-1303、L1322-1335） | 全部新增逻辑均受 `CHLOE_CLAUDE_UNIFIED_TOOLS == "1"` 门控；默认关闭时零行为变化且 `CLAUDE_CLIENT_TOOLS` 原对象不变；开启时在危机/镜子/`forbid` 回合保持静默。 | PASS |
| 2f. `database.py` 与 `agent_store.py` 同事务清理 | 深审 `database.py`（`init_db` L450、`delete_account_data` L1089）与 `agent_store.py`（`clear_memory` L256） | `init_db` 幂等建表未动 `schema_migrations` 或 `/health`；`delete_account_data` 与 `clear_memory` 均在 `BEGIN IMMEDIATE` 同事务内调用 `delete_evolution_state(db, username)` 原子清理。 | PASS |
| 2g. `runtime_evolution.py` 隔离持久化、防复活与静默约束 | 深审 `runtime_evolution.py`（L1834-2044） + 单测实证 | `load_evolution_state` 严格只读（DB/表缺失直接返回空且不建库建表建用户，与 `conversation_id is None` 解耦不触发写事务）；`save_evolution_state` 在 `BEGIN IMMEDIATE` 内校验 `SELECT 1 FROM users` + `EXISTS (SELECT 1 FROM users u WHERE u.username = ?)` 与乐观 `revision` 锁防删号复活；强制 `owner == username`、宪章门禁与 12 条上限；危机/镜子/`forbid` 严静默。 | PASS |
| 2h. `_INFO_QUERY_CUE_RE` 单字 `搜` 边界与 `build_autonomy_brief` | 深审 `tool_autonomy.py`（L402、L2015-2078） + 内存实测 | 单字 `搜` 仅含定长前后瞻（线性无 ReDoS，排除 `搜狐`/`搜狗`/`搜集`/`自己搜`/`上网搜` 等误报）；`build_autonomy_brief` 经 `_safe_hint` 去加粗、硬上限 `<= 360` 字、严格按 `user_id` 隔离不泄跨用户数据（实测 `len=42`，无 `bob` 数据、无加粗）。 | PASS |
| 3.1 AST + 运行时 monkeypatch spy | `cd backend && .venv/bin/python -c '...'` | 退出码 `0`。AST 确认两模块均导入并调用 `safety.assess_crisis` 与 `services.text_sanitizer.scrub_untrusted_text`；运行时 spy 实测命中：`{'ta_crisis': 4, 'ta_scrub': 2, 're_crisis': 7, 're_scrub': 11}`。 | PASS |
| 3.2 40k 线性无 ReDoS 与合法数学符保留 | 同上一次性内存压测脚本（4 组负载） | 退出码 `0`。`40k_unclosed`: `tool_autonomy=89.98ms`, `runtime_evolution=181.26ms`；`20k_closed`: `44.17ms / 90.48ms`；`nested_bold_shells`: `0.42ms / 0.48ms`；`40k_mixed_math`: `108.70ms / 207.95ms`。全部 `< 250ms`、零加粗，且保留 `a < b` / `c > d`。 | PASS |
| 4.1 定向 19 份核心 + 新增测试套件 | `cd backend && .venv/bin/python -m pytest -q tests/test_phase_c1_domestic_agent.py ... tests/test_runtime_evolution_rsi.py` | 退出码 `0`：`476 passed, 5 skipped, 48 warnings in 75.15s`。 | PASS |
| 4.2 两份新增测试单独复跑 | `cd backend && .venv/bin/python -m pytest -v tests/test_tool_autonomy_rsi.py tests/test_runtime_evolution_rsi.py` | 退出码 `0`：`11 passed in 3.59s`（恢复后复跑 `11 passed in 3.48s`）。 | PASS |

---

## 2. 变异验证表

共执行 **12 处**非等价变异（覆盖全部 9 类必测变异并将 M6 拆为 M6a/M6b，外加 M2b/M5a 针对二级纵深防御分支的额外探针）：主契约 10 处变异 **10/10 KILLED**；2 处二级分支探针（M2b、M5a）暴露了非致命的单元测试覆盖可增强点（详见表下说明）。每次变异完成后均立即从 `.review/orig/` 字节级恢复并 `cmp -s` 校验一致。

| ID | 目标文件与变异说明 | 针对的新测试 | 结果 | 退出码与失败断言摘要 | 是否已恢复 |
| :--- | :--- | :--- | :---: | :--- | :---: |
| M1 | `tool_autonomy.py`：`evaluate_tool_gate` 中 `if _is_crisis(...)` 改为 `if False and _is_crisis(...)`（放行危机） | `tests/test_tool_autonomy_rsi.py` | **KILLED** | `RC=1`；`test_tool_gate_compound_chitchat_crisis_and_mirror` 失败：`AssertionError: assert '' == 'crisis'` | 已恢复 (`cmp` OK) |
| M2 | `tool_autonomy.py`：`repair_tool_call` 中禁用 `if canonical and not _has_perm_strict(...)`（别名越权放行权限检查） | `tests/test_tool_autonomy_rsi.py` | **KILLED** | `RC=1`；`test_repair_tool_call_permissions_aliases_sanitization_and_c1` 失败：`assert denied["recoverable"] is False` (`assert True is False`) | 已恢复 (`cmp` OK) |
| M2b | `tool_autonomy.py`（二级分支探针）：保留 `_has_perm_strict`，仅移除 `canonical not in allowed_client` 校验 | `tests/test_tool_autonomy_rsi.py` | **SURVIVED** | `RC=0`（7 passed）。原因：单测未构造“有权限但不在 `client_names` 内”的别名用例；运行时仍由 `domestic_agent.py` L962/L979 与 `claude_agent.py` L871 独立兜底，无线上越权风险。 | 已恢复 (`cmp` OK) |
| M3 | `tool_autonomy.py`：`_scrub_text` 提前返回 `str(text).strip()`（跳过 `\u00a0` 与嵌套 `<system>` 控制壳清洗） | `tests/test_tool_autonomy_rsi.py` | **KILLED** | `RC=1`；2 项失败（`test_repair_tool_call_permissions_aliases_sanitization_and_c1`、`test_tool_autonomy_40k_linear_no_redos`）：`AssertionError: assert 'system' not in ...` | 已恢复 (`cmp` OK) |
| M4 | `tool_autonomy.py`：`format_tool_recovery` 中 `is_runtime_exception` 改为返回 `"工具执行出错，请换个方式重试"`（破坏 C1 锁定文案） | `tests/test_tool_autonomy_rsi.py` | **KILLED** | `RC=1`；`test_repair_tool_call_permissions_aliases_sanitization_and_c1` 失败：`AssertionError: assert '工具执行出错，请换个方式重试' == '工具暂时不可用，请稍后再试'` | 已恢复 (`cmp` OK) |
| M5a | `tool_autonomy.py`（二级分支探针）：`should_trigger_autonomy_nudge` 保留 `needs_nudge` 检查，仅禁用 `cards_sent`/`image_success`/`tool_trace ok=False` 二级抑制 | `tests/test_tool_autonomy_rsi.py` | **SURVIVED** | `RC=0`（7 passed）。原因：单测中正常/卡片/图片/报错样例经 `evaluate_completion_quality` 已提前返回 `needs_nudge=False`，未直接向 `should_trigger_autonomy_nudge` 传入 `needs_nudge=True` + 卡片/图片/错误态。 | 已恢复 (`cmp` OK) |
| M5b | `tool_autonomy.py`：`should_trigger_autonomy_nudge` 在 `not eval_result.get("needs_nudge")` 时返回 `True`（正常简洁回复误触 nudge） | `tests/test_tool_autonomy_rsi.py` | **KILLED** | `RC=1`；`test_completion_quality_single_char_search_and_no_spurious_nudge` 失败：`AssertionError: assert True is False` | 已恢复 (`cmp` OK) |
| M6a | `runtime_evolution.py`：`check_evolution_constitution` 中禁用确认卡绕过与天气默认城两项检查 | `tests/test_runtime_evolution_rsi.py` | **KILLED** | `RC=1`；`test_constitution_redlines_bold_english_negations_and_metadata` 失败：`AssertionError: must block: 默认查北京天气` | 已恢复 (`cmp` OK) |
| M6b | `runtime_evolution.py`：`check_evolution_constitution` 中禁用 `bolding_forbidden`（放行 `**`/`<b>`/`<strong>`） | `tests/test_runtime_evolution_rsi.py` | **KILLED** | `RC=1`；2 项失败（`test_constitution_redlines_bold_english_negations_and_metadata` 与 `test_sqlite_isolation_...`）：`assert True is False` 及 `assert ['les-a1', 'bad'] == ['les-a1']` | 已恢复 (`cmp` OK) |
| M7 | `runtime_evolution.py`：`update_lesson_store`（经验生命周期函数）中禁用 `is_correction` / `is_failure` 降级回滚分支 | `tests/test_runtime_evolution_rsi.py` | **KILLED** | `RC=1`；`test_distillation_lifecycle_eviction_and_owner_isolated_guidance` 失败：`AssertionError: assert 'active' != 'active'` | 已恢复 (`cmp` OK) |
| M8 | `runtime_evolution.py`：`save_evolution_state` 中移除 `SELECT 1 FROM users` 与 SQL 中 `EXISTS (SELECT 1 FROM users ...)`（允许删号/不存在用户复活写入） | `tests/test_runtime_evolution_rsi.py` | **KILLED** | `RC=1`；`test_sqlite_isolation_optimistic_lock_anti_revival_and_atomic_cleanup` 失败：`assert await runtime_evolution.save_evolution_state("ghost", ...) is False` (`assert True is False`) | 已恢复 (`cmp` OK) |
| M9 | `tool_autonomy.py`：将 `_strip_nested_broken_shells_linear` 替换为含回溯嵌套量词正则 `re.sub(r"(?:<[A-Za-z]{0,6}){2,}[^>\n]{0,16}>", "", text)`（ReDoS 回退） | `tests/test_tool_autonomy_rsi.py -k test_tool_autonomy_40k_linear_no_redos`（`timeout 10`） | **KILLED** | `RC=124`（10 秒超时被 `timeout` 终止，证实 40k 压测可捕获 ReDoS 回退） | 已恢复 (`cmp` OK) |

---

## 3. 恢复一致性校验

在 `/tmp/chloe-autonomy-review` 根目录执行 `sha256sum -c .review/baseline.sha256` 原始输出（退出码 `0`）：

```text
/tmp/chloe-autonomy-review/.review/diff.patch: OK
backend/services/runtime_evolution.py: OK
backend/services/tool_autonomy.py: OK
backend/tests/test_runtime_evolution_rsi.py: OK
backend/tests/test_tool_autonomy_rsi.py: OK
docs/tasks/2026-12-27-chloe-tool-autonomy-rsi/02-spec.md: OK
docs/tasks/2026-12-27-chloe-tool-autonomy-rsi/03-rsi-report.md: OK
```

同时经 `cmp -s` 逐一核对 `.review/orig/{agent_store,claude_agent,database,domestic_agent,runtime_evolution,tool_autonomy}.py` 与工作树内对应文件，全部 6 个文件字节级一致（`ALL_6_ORIG_MATCH`），无临时脚本或残留文件；恢复后复跑两份新增测试 `11 passed in 3.48s`。

---

## 4. 必须修复项

无。

---

## 5. 可优化项（非阻塞建议）

1. **补强两处二级防御分支的直测用例（对应 M2b / M5a 探针）**：
   - 在 `backend/tests/test_tool_autonomy_rsi.py` 中补充一例“权限为 `True` 但工具名不在 `client_names` 内”的 `repair_tool_call` 用例，直接锁定 `canonical not in allowed_client` 分支（杀死 M2b）。
   - 补充直接传入 `{"needs_nudge": True, "issues": ["fake_refusal"], "nudge_message": "..."}` 配合 `cards_sent=[{"type": "card"}]` / `image_success=True` / `tool_trace=[{"ok": False}]` 调用 `should_trigger_autonomy_nudge` 断言返回 `False` 的用例，直接覆盖其二级抑制守卫（杀死 M5a）。
2. **清理两份新增测试中的 `sys.path.insert` 引导**：`test_tool_autonomy_rsi.py` 与 `test_runtime_evolution_rsi.py` 顶部有相对路径 `sys.path.insert(0, str(BACKEND_ROOT))`，与既有测试文件（均由 `pytest` 在 `backend/` 下直接导入）风格略有差异，后续可移除以保持一致。
3. **单字 `搜` 边界词表微调**：`_INFO_QUERY_CUE_RE` 已排除 `搜集/搜罗/搜狐/搜狗/搜刮/搜身` 且仅在出现假拒答时生效，后续可顺手补充 `搜救/搜寻/搜查` 进一步收紧语义边界。
