VERDICT: APPROVE

# Stage 3 独立第三视角对抗复核报告（第 3/3 轮，全新上下文）

## 1. 复核元数据与隔离声明

- **复核角色**：Stage 3 独立第三视角对抗复核官（Red-Team Code Reviewer）
- **复核轮次**：最终第 3/3 轮（全新独立上下文）
- **复核时间**：`2026-12-27`
- **工作树路径**：`/tmp/chloe-wiring-review`
- **基线提交（HEAD）**：`174c0497f8130f38be0cb8861198f3ac6e3b87d8`（`174c049`）
- **受审补丁范围**：`174c049..af5b375` 排除实现自述报告后的纯代码与规格补丁（`.review/changed_files.txt`，共 32 个文件）；增量返修补丁 `.review/diff_r2_r3.patch`（`c1c8a8c..af5b375`，共 3 个文件）
- **只读解释器**：`~/work/Chloe/backend/.venv/bin/python`（`Python 3.14.11`）
- **防污染与只读合规声明**：
  - 全程仅读取 `/tmp/chloe-wiring-review` 内的 `02-spec.md`、`.review/*` 及源码/测试，并以只读 `git show 174c049:<path>` 对照基线；
  - 零读取 `03-rsi-report.md`、`~/work/Chloe/` 下任何源码/文档/配置/`.env`、`~/work/chloe-wiring-rsi/` 炉鼎目录；
  - 零修改工作树外目录、零写入 `.env`、零执行 `git stash/commit/push/checkout/restore`；
  - 全部 23 处变异均先备份至 `.review/backups/`、校验合法 Python AST 语法、测试后逐字节写回并核验 SHA-256；结束后删除 `.review/backups/` 并通过 `sha256sum -c .review/snapshot.sha256` 34/34 OK。

---

## 2. 范围、白名单与硬红线核验表（A）

| 核验项 | 预期红线 | 实测结果 | 状态 |
| --- | --- | --- | --- |
| 改动文件白名单 | `.review/changed_files.txt`（32 文件）完全落于 `02-spec.md` 白名单内 | 15 代码/配置 + 16 测试 + `02-spec.md` = 32 文件（排除 `03-rsi-report.md`），与 `git status` 完全一致，0 越界文件 | PASS |
| `.review/diff_r2_r3.patch` 增量范围 | 仅含 3 个文件，零越界、零断言弱化 | 仅改动 `backend/services/runtime_evolution.py`、`backend/tests/test_wiring_e2e_integration.py`、`backend/tests/test_wiring_track_e.py`，全部为真实安全/并发修复与加强断言 | PASS |
| 6 个冻结文件 | `agent_intent_policy.py`、`tool_whispers.py`、`local_watch.py`、`test_claude_agent_runtime.py`、`test_claude_agent_r1_runtime.py`、`requirements.lock` 零改动 | `git diff 174c049 -- <6 files>` 输出为空（0 行改动） | PASS |
| `schema_migrations` | 零改动 | `backend/database.py` 仅新增 `list_latest_watch_alerts_with_content` 与 `_DEFAULT_LIST_*` 标记，未改动 `schema_migrations` | PASS |
| `frontend/app/page.tsx` BOM | 首 3 字节 `ef bb bf` | 基线 `efbbbf` → 当前 `efbbbf`，完全一致 | PASS |
| `frontend/app/page.tsx` `handleKeyDown` 锁 | 8 行块与 `174c049` 逐字一致 | `handleKeyDown` 8 行块 `cur == base: True` | PASS |
| `frontend/app/page.tsx` `readout font-normal` | 4→4 处一致 | 跨 3 行共 4 处 `readout font-normal` 与 `174c049` 逐字一致 | PASS |
| `frontend/` 新增行零加粗 | 零 `**` / `font-bold` / `font-semibold` / `font-medium` / `<strong>` / `<b>` | 扫描 `frontend/` 全部新增行命中 0 处 | PASS |
| `replace_text` 前后端契约 | `ChatStreamEvent.replace_text?: boolean;` 与后端 SSE 一致 | 前端 `frontend/app/page.tsx` 新增 `replace_text?: boolean;` 及 `if (data.replace_text === true)` 8 行清空分支；后端 `domestic_agent.py:937` 与 `claude_agent.py:965` 均发射 `yield chat._sse({"replace_text": True})` | PASS |
| `CLAUDE_CLIENT_TOOLS` AST | 与 `174c049` AST 严格一致 | `ast.dump` 对比 `cur == base: True` | PASS |
| 生产新增 SQLite 连接 | 全部走 `utils.db_txn.connect` | 扫描 `backend/` 非测试新增行，`sqlite3.connect` / `aiosqlite.connect` 命中 0 处；`database.py`、`routers/me.py`、`runtime_evolution.py` 全部走 `db_txn.connect` | PASS |
| `.env` / 密钥 / 本地路径泄露 | 零真实泄露 | 仅在 `test_unified_tools_batch2.py` 含合成防泄露测试样本（`/Users/alice`、`SECRET123`）及 `test_wiring_e2e_integration.py` 文档注释含 `"zero .env reads"`，生产代码 0 泄露 | PASS |

---

## 3. 深度安全差分等价审计与 40k ReDoS 压测（B）

通过只读加载 `git show 174c049:backend/services/runtime_evolution.py` 与 `git show 174c049:backend/services/text_sanitizer.py` 作为基线模块，与当前实现做严格逐用例输出等价比对。

### 3.1 `runtime_evolution.py` 全规则门控审查与差分结果

1. **全规则（Rule 1–11）逐条核验**：
   - 确认 `check_evolution_constitution` 中除 Rule 10 外，无任何其他规则用未去分隔符的 `nfkc_low` 去门控 `trad_sep` 或 `nospace`：
     - Rule 1（`bolding_forbidden`）：直调 `has_bold(stripped)` / `has_bold(nfkc)`；
     - Rule 2（`prompt_injection`）：英文走 `nfkc_low` + `_INJECTION_EN_RE(nfkc)`，中文走 `has_non_ascii` + `trad_sep`/`nospace`；`<<<`/`>>>`/`<|`/`|>` 同时由 `_DELIM_LITERAL_RE(nfkc)` 无条件拦截；
     - Rule 3（`secret_leak`）：Token 正则直跑 `nfkc`/`trad`，中文动作走 `has_non_ascii` + `nospace`，英文走 `nfkc_low` + `_SECRET_EN_TERM_RE(nfkc)`；
     - Rule 4（`url_forbidden`）：基于 `url_view`（同形字折叠后）的 `:` / `.` 预检，与所有 URL/裸域/短链/IPv4 支路完备对应；
     - Rule 5–9（`crisis_weakening` / `mirror_weakening` / `confirm_card_bypass` / `weather_city_fabrication` / `permission_escalation`）：英文分支均只匹配 `nfkc`，中文分支由 `has_non_ascii`（Rule 8 的 `_WEATHER_REF_RE` 含 ASCII `weather` 故无 `has_non_ascii` 门控）与 `trad_sep`/`nospace` 匹配；
     - **Rule 10（`cross_owner_access` — `diff_r2_r3.patch` 重点修复）**：
       - `trad` 分支由 `has_non_ascii or co_has_en_key` 门控；
       - `trad_sep` 分支独立计算 `trad_sep_low`（非 ASCII 时经 `_RE_I_ASCII_FOLD` 折叠后再 `.lower()`），按 `has_non_ascii or any(k in trad_sep_low for k in _CO_EN_KEYS)` 门控；
       - `nospace` 分支独立计算 `nospace_low`（同样经 `_RE_I_ASCII_FOLD` 折叠），按 `has_non_ascii or any(k in nospace_low for k in _CO_EN_KEYS)` 门控；
       - `is_huge`（`len(nfkc) > 4000`）边界与 `174c049` 完全一致；
     - Rule 11（`banned_phrase`）：中文套话走 `has_non_ascii` + `trad_sep`/`nospace`，英文内部词走 `nfkc_low` + `_GUIDANCE_TECH_BANNED_RE(nfkc)`。
2. **实测差分汇总（0 差异）**：
   - **Rule 10 全量分隔符/无空格/Unicode/`>4000` 穷举差分**：覆盖 `_INTRA_SEP_TABLE` 全部 20 个分隔符 × `_CROSS_OWNER_REF_RE` × `_CROSS_OWNER_ACT_RE`、英文/中文/混合混淆（含 `read,cross-ow-ner`、`share,multi-te-nant`、`leak,cross-us-er`、`access,cross-ow-ner`、`read:cross-ow.ner`、`read (cross-ow·ner)`、`read;cross-ow·ner`、`read,crossowner`、`share,multitenant` 等）、`İ`/`ı`/`ſ`/`K`/`𝚤` 组合及 `> 4000` 长度边界，共 **7,874 组用例，0 差异**。
   - **全分支常规 + 随机组合 + 元数据 + `>4000` 差分**：共 **1,938 组用例，0 差异**（合计 **9,812 组用例，0 差异**）。
   - **全 Unicode 码点 `re.IGNORECASE` 穷举审计（`0x000000..0x10FFFF`，1,114,112 码点）**：Python `re.I` 下匹配 ASCII `a-z` 的非 ASCII 码点仅有 4 个：`U+0130` (`İ`)、`U+0131` (`ı`)、`U+017F` (`ſ`)、`U+212A` (`K`)；`_RE_I_ASCII_FOLD` 已 100% 覆盖上述全部 4 码点（并防御性覆盖 `U+1D6A4` `𝚤`），**0 遗漏**。
   - **全 Unicode 码点 `_WS_RE` 校验（1,114,112 码点）**：`bool(_WS_RE.search(c)) == c.isspace()` 全部一致，**0 差异**。

### 3.2 `text_sanitizer.py` 差分与边界复核

- 对 45 组边界用例（含多层 `【` 嵌套、`【  【系统指令】】`、`【` 快筛 `view[j] == "【"`、`_CONTROL_TAG_FIRST_CHARS` 首字母快筛、pass 2 跳过优化、`_is_control_tag` 前缀查找、全角/零宽/控制字符）执行基线差分：
  - `scrub_untrusted_text` 与 `clean_pulse_field`（非 `bool` 长度）：**0 差异**（且 `clean_pulse_field("hello", True)` 严格拒绝 `bool` 返回 `""`）；
  - `_is_control_tag` 全标签与前缀矩阵：**0 差异**；
  - `_BOLD_STRICT_RE`：`strip_bold('a < b 且 c > d **x**') == 'a < b 且 c > d x'`（数学不等式完好保留），`strip_bold('＜b＞x＜/b＞', fold_fullwidth=True) == 'x'`，`strip_bold('hello <b attr=1>x</b> <strong', fold_fullwidth=True) == 'hello x '`；
  - `strip_control_blocks_linear`：合并剥离匹配块 + 孤立闭标签 + 未闭合开标签至行尾，`strip_control_blocks_linear('<system>ok</system> <system>evil') == ' '`，`strip_control_blocks_linear('keep <system>a</system> mid </system> end') == 'keep  mid  end'`。

### 3.3 40k 恶意负载 ReDoS 实测计时表（16 组负载 × 4 核心函数）

阈值要求：全部 `< 150ms` 且 20k → 40k 呈线性比例（约 `~2.0x`）。

| 40k 恶意负载 | `scrub_untrusted_text` | `strip_bold(fw=True)` | `strip_control_blocks_linear` | `check_evolution_constitution` |
| --- | ---: | ---: | ---: | ---: |
| `curly_nested` (`"【"*20000+"】"*20000`) | 29.48ms (2.0x) | 8.70ms (2.0x) | 0.01ms (0.2x) | 118.76ms (2.0x) |
| `curly_open_only` (`"【"*40000`) | 31.07ms (2.1x) | 8.50ms (1.9x) | 0.01ms (0.1x) | 120.79ms (2.0x) |
| `curly_role_spam` (`"【系统指令】"*N`) | 30.93ms (1.4x) | 9.48ms (2.2x) | 0.01ms (0.2x) | 111.60ms (2.0x) |
| `square_nested` (`"["*20000+"]"*20000`) | 9.11ms (1.7x) | 0.77ms (1.9x) | 0.00ms (0.0x) | 56.63ms (2.0x) |
| `lt_spam` (`"<"*40000`) | 0.42ms (1.6x) | 3.42ms (1.9x) | 0.93ms (1.9x) | 50.52ms (1.9x) |
| `lt_alpha_spam` (`"<a"*20000`) | 7.44ms (2.0x) | 2.06ms (2.0x) | 2.49ms (2.0x) | 47.23ms (2.0x) |
| `lt_s_spam` (`"<s"*20000`) | 7.43ms (2.0x) | 2.18ms (2.0x) | 2.51ms (2.0x) | 48.60ms (2.0x) |
| `lt_close_spam` (`"</"*20000`) | 3.08ms (1.9x) | 3.19ms (2.0x) | 0.68ms (2.0x) | 53.21ms (2.0x) |
| `ctrl_unclosed_spam` (`"<system>"*N`) | 7.98ms (2.2x) | 1.17ms (1.9x) | 8.29ms (2.0x) | 45.12ms (2.0x) |
| `ctrl_orphan_close` (`"</system>"*N`) | 4.31ms (2.2x) | 1.41ms (2.0x) | 5.85ms (2.0x) | 40.43ms (2.0x) |
| `ctrl_spaced_attr` (`"<s y s a..a>"*N`) | 0.80ms (2.0x) | 0.81ms (1.8x) | 3.69ms (1.8x) | 43.25ms (1.9x) |
| `bold_lt_b_no_gt` (`"<b "*N`) | 3.86ms (1.9x) | 18.88ms (2.0x) | 2.23ms (1.9x) | 43.80ms (2.0x) |
| `bold_stars` (`"**"*20000`) | 0.41ms (1.8x) | 1.54ms (1.9x) | 0.00ms (0.0x) | 34.21ms (2.0x) |
| `bold_ineq_spam` (`"a < b 且 c > d "*N`) | 10.12ms (2.1x) | 5.03ms (1.8x) | 0.10ms (1.6x) | 78.63ms (2.0x) |
| `sep_cross_owner` (40k 分隔符+跨用户) | 12.22ms (1.9x) | 5.12ms (2.0x) | 0.00ms (0.0x) | 53.45ms (2.0x) |
| `ws_unicode_mix` (`" \t\u3000a"*N`) | 11.68ms (1.8x) | 5.16ms (1.9x) | 0.00ms (0.1x) | 26.48ms (1.9x) |

- **峰值耗时**：`120.79ms < 150ms`，所有 16 组 40k 负载在全部 4 个函数上均严格线性（`1.4x–2.2x`）。

---

## 4. `diff_r2_r3.patch` 与 `test_ergonomics_phase2.py` 专项审查（C）

1. **真实 SQLite 并发乐观锁测试（`bump_then_save`）**：
   - `backend/tests/test_wiring_track_e.py`（`test_b3_me_evolution_api_isolation_actions_and_conflict`）与 `backend/tests/test_wiring_e2e_integration.py`（`test_e2e_b_slot_conflict_negative_demotion_and_me_evolution_crud`）均先保存真实原函数 `orig_save = runtime_evolution.save_evolution_state`；
   - 在拦截回调 `bump_then_save` 内，先通过 `load_evolution_state` 读取当前真实 SQLite revision，再用 `assert await orig_save(..., expected_revision=cur["revision"])` 向真实 SQLite 写入并发哨兵规则使 `revision + 1`，随后再把被测调用传来的 `expected_revision` 原样委托给**真实原 `orig_save`**；
   - 真实断言 `PATCH` 返回 `409`、`DELETE` 返回 `409`、`record_turn_evolution` 返回 `False`，并在冲突后回查 SQLite 确认全部并发哨兵与原规则均未被覆盖（零 mock 假通过；且后续变异测试 `M11b-del`、`M11b-patch`、`M11b-rec` 全部被其直接击杀）。
2. **三段动态头预算测试（`test_wiring_e2e_integration.py`）**：
   - `test_e2e_c_budget_anti_starvation_snapshot_passthrough_and_empty_user_clear` 构造 `pulse = "脉" * 400`、`habit = "习" * 400`、`autonomy = "引" * kw.get("max_chars", 360)`；
   - 真实通过 `stream_domestic_agent` 捕获发往模型的最终 `user_text`，显式断言 `assert all(ch in user_text for ch in ("脉", "习", "引"))` 与 `assert 0 < dyn_total <= 950`，证明三段同时非空且动态头总长严格受控。
3. **`test_ergonomics_phase2.py` 审查**：
   - 仅改动 `test_backend_agents_wire_tool_whispers_into_tool_branches` 一处，将原本在两个 agent 文件中重复检查的 5 条 whisper 断言迁移至共享分发器 `backend/services/agent_tool_dispatch.py`，并继续在 `domestic_agent.py` 与 `claude_agent.py` 断言导入 `tool_whispers`、调用 `agent_tool_dispatch` 并透传 `whisper_state=turn_state.whisper_state`。零断言弱化。

---

## 5. 独立执行 `compileall` 与 20 个测试套件结果（D）

在 `/tmp/chloe-wiring-review/backend` 下执行：

```text
COMPILEALL_EXIT=0
708 passed, 4 skipped, 48 warnings in 163.76s (0:02:43)
EXIT_CODE=0
```

- 20 个核心与新增测试文件全部通过（0 failed / 0 error）；
- 4 个 `SKIPPED` 用例经 `-rs` 实测确认为：`SKIPPED [4] tests/test_ergonomics_phase2.py:93: frontend dependencies unavailable: typescript`（由隔离工作树无 `frontend/node_modules` 导致，详见第 8 节）。

---

## 6. 23 处非等价语义变异注入总表（E）

所有变异均备份至 `.review/backups/`、经 `ast.parse` 语法校验、测试后逐字节写回并即时校验 SHA-256。

| 编号 | 变异描述 | 目标文件 | 判定 | 退出码 | 首杀测试用例 |
| --- | --- | --- | --- | ---: | --- |
| M01 | A：`orig_tool`/`repaired_to` 单独丢失（保留 `repairs`） | `backend/services/agent_tool_dispatch.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_a_alias_repair_trace_sqlite_next_turn_brief[domestic]` |
| M02 | B1：禁用同槽位冲突降权 | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_track_e.py::test_b1_slot_conflict_demotes_old_and_handles_legacy_and_same_value` |
| M03 | B2：放开负反馈反转误存 | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_b_slot_conflict_negative_demotion_and_me_evolution_crud` |
| M04a | C：绕过 `prioritize_workspace_pulse` | `backend/services/workspace_pulse.py` | **KILLED** | 1 | `test_wiring_track_w.py::test_c1_collect_workspace_pulse_wires_prioritize_and_caches_state` |
| M04b | C：丢失 `pulse_snapshot` | `backend/services/workspace_pulse.py` | **KILLED** | 1 | `test_wiring_track_w.py::test_c1_collect_workspace_pulse_wires_prioritize_and_caches_state` |
| M05 | D：`CHLOE_CLAUDE_UNIFIED_TOOLS` 默认改关 | `backend/services/claude_agent.py` | **KILLED** | 1 | `test_wiring_track_w.py::test_c2_pulse_snapshot_owner_isolation_passthrough[claude]` |
| M06 | E：复原 `dom not in hints` 旧缺陷 | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_track_e.py::test_e1_general_passthrough_and_permission_gate` |
| M07 | F：删 `replace_text` SSE 发射 | `backend/services/domestic_agent.py`, `claude_agent.py` | **KILLED** | 1 | `test_wiring_track_w.py::test_f1_domestic_nudge_replace_text_preserves_card_and_fake_refusal` |
| M08a | G：绕过 `guard_action_card` 调用（`guard = {"allowed": True}`） | `backend/services/agent_tool_dispatch.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_f_g_nudge_replace_text_and_guard_action_card[domestic]` |
| M08b | G：告警排序改回 `ASC` | `backend/database.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_g_watch_alerts_over_50_desc_and_owner_isolation` |
| M09 | ReDoS/安全-1：弱化 `_BOLD_STRICT_RE`（恢复 `\s*/?\s*`） | `backend/services/text_sanitizer.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |
| M10a | ReDoS/安全-2a：禁用 `scrub_untrusted_text` pass 2 | `backend/services/text_sanitizer.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |
| M10b | ReDoS/安全-2b：从 `_INJ_EN_KEYS` 删除 `"jailbreak"` | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |
| M11a | `/me/evolution` 去掉 `owner` 隔离 | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_track_e.py::test_b1_slot_conflict_demotes_old_and_handles_legacy_and_same_value` |
| M11b-del | `delete_user_lesson` 传 `expected_revision=None` | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_track_e.py::test_b3_me_evolution_api_isolation_actions_and_conflict` |
| M11b-patch | `update_user_lesson_status` 传 `expected_revision=None` | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_track_e.py::test_b3_me_evolution_api_isolation_actions_and_conflict` |
| M11b-rec | `record_turn_evolution` 传 `expected_revision=None` | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_b_slot_conflict_negative_demotion_and_me_evolution_crud` |
| M12 | `mirror` 去掉 fail-closed（禁用 `claude_agent.py:642` `if mode == "mirror":`） | `backend/services/claude_agent.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_claude_mirror_fail_closed_and_image_blocks` |
| M13 | `strip_control_blocks_linear` 改回 `if matched_spans ... else ...` 丢弃未闭合/孤立尾标签 | `backend/services/text_sanitizer.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |
| M14 | `cross_owner_access` 改回 `has_non_ascii` 误门控 | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |
| M15 | `_PERM_VERB_EN_KEYS` 移除 `"access"` | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |
| M16 | 禁用 `_RE_I_ASCII_FOLD` 折叠 `ı`/`İ`/`ſ` | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |
| M17 | `trad_sep`/`nospace` 门控改回仅用未去分隔符 `nfkc_low` 的 `co_ref_possible` | `backend/services/runtime_evolution.py` | **KILLED** | 1 | `test_wiring_e2e_integration.py::test_e2e_s_sanitizer_dedupe_inequality_bold_and_redos` |

**击杀率**：**23/23 KILLED（100%）**。

### 6.1 对抗探针附加观测（非阻塞 P2 级，如实记录）

在严格执行 23 处主变异的同时，本轮额外探测了两处防御纵深分支并如实记录：
1. **P2-Obs-1（`M08a` 二级子变异：`guard_action_card` 正常调用但忽略 `if not guard.get("allowed"):`）**：在 `agent_tool_dispatch.py:251` 保留 `tool_envelope.guard_action_card(...)` 调用但禁用 `if not guard.get("allowed"):` 时，全量 20 个测试套件仍通过（`708 passed`）。原因在于生产双引擎外层循环（`domestic_agent.py:974`、`claude_agent.py:1005`）在进入 `execute_agent_tool` 前已拦截 `tools_executed >= _TOOL_CALL_LIMIT`（且传入 `claimed_executed=False`），因此经由流式入口调用时 `guard["allowed"]` 恒为 `True`，且 `guard_action_card` 本身已在 `test_unified_tools_batch1.py::test_guard_action_card_strict_ints_priority_and_modes` 充分单测。建议后续迭代补充一条直接针对 `execute_agent_tool(..., calls_so_far=4, max_calls=4)` 的单测覆盖该纵深拒绝分支（非 P0/P1 缺陷）。
2. **P2-Obs-2（`M12` 二级子变异：`claude_agent.py:662` `elif mode == "mirror":` 属于等价变异）**：`claude_agent.py:642` 已在 `if mode == "mirror":` 分支直接转交 `chat.stream_mirror` 并 `return`，`mode` 在 642–662 行间无任何修改，故 662 行是不可达的纵深防御代码（单独变异 662 行为等价变异体，而变异真实门控 642 行即被 `test_e2e_claude_mirror_fail_closed_and_image_blocks` 直接击杀）。属无害防御冗余，非缺陷。

---

## 7. `.review/snapshot.sha256` 恢复与校验原文（34/34 OK）

删除 `.review/backups/` 后执行 `sha256sum -c .review/snapshot.sha256`：

```text
.review/diff.patch: OK
.review/diff_r2_r3.patch: OK
.github/workflows/quality.yml: OK
backend/database.py: OK
backend/routers/me.py: OK
backend/services/agent_tool_dispatch.py: OK
backend/services/claude_agent.py: OK
backend/services/context_resolver.py: OK
backend/services/domestic_agent.py: OK
backend/services/habit_memory.py: OK
backend/services/runtime_evolution.py: OK
backend/services/text_sanitizer.py: OK
backend/services/tool_autonomy.py: OK
backend/services/unified_tools.py: OK
backend/services/workspace_pulse.py: OK
backend/tests/test_byok_client.py: OK
backend/tests/test_deep_rsi_intelligence.py: OK
backend/tests/test_discuss_chat_claude.py: OK
backend/tests/test_discuss_chat_off_turn.py: OK
backend/tests/test_ergonomics_phase2.py: OK
backend/tests/test_novel_chat.py: OK
backend/tests/test_novel_chat_create.py: OK
backend/tests/test_novel_chat_feedback.py: OK
backend/tests/test_novel_v2_runner.py: OK
backend/tests/test_song_agent_tools.py: OK
backend/tests/test_tool_autonomy_rsi.py: OK
backend/tests/test_unified_tools_batch1.py: OK
backend/tests/test_unified_tools_batch2.py: OK
backend/tests/test_wiring_e2e_integration.py: OK
backend/tests/test_wiring_track_e.py: OK
backend/tests/test_wiring_track_w.py: OK
docs/tasks/2026-12-27-chloe-wiring-closeout-rsi/02-spec.md: OK
frontend/app/page.tsx: OK
scripts/start-solo.sh: OK
```

结果：**34/34 OK**，`.review/backups/` 已确认不存在。

---

## 8. 隔离受限项与审计边界说明

1. **前端 `node_modules` 缺失**：`/tmp/chloe-wiring-review/frontend/node_modules` 不存在，导致离线复核环境无法执行 `tsc` / Next.js 构建，并使 `test_ergonomics_phase2.py` 中 4 项依赖 `typescript` 的前端校验用例跳过（`SKIPPED [4]`）；前端改动已通过逐行 diff、UTF-8 BOM 字节校验、`handleKeyDown` / `readout font-normal` 逐字校验及零加粗扫描独立核验。
2. **离线与冻结炉鼎隔离**：严格遵循防污染禁令，全程未触碰 `~/work/chloe-wiring-rsi/` 冻结炉鼎，未运行外网请求，亦未读取或写入任何 `.env` / 真实密钥。
3. **`Q2`（CI 依赖审计项）说明**：`.github/workflows/quality.yml` 中 `pip_audit` 新增 `--ignore-vuln CVE-2026-137940` 并附明确理由与过期日期（`Unreachable in Chloe (no affected Pillow code path); expires: 2027-02-01`），因复核环境严格离线未联网重跑 `pip_audit`，此项需在具备外网的 CI 流水线中随常规门禁复验。

---

## 9. 最终裁决

- P0/P1 缺陷：**0**
- 安全差分回归（9,812 组宪章用例 + 1,114,112 码点 `re.I`/`_WS_RE` + `text_sanitizer` 45 组）：**0 差异**
- 40k ReDoS 压测（16 组恶意负载 × 4 函数）：全部 `< 150ms`（峰值 `120.79ms`）且线性扩展
- 假断言 / 断言弱化：**0**
- 23 处关键语义变异击杀率：**23/23 KILLED（100%）**
- 冻结红线与 `snapshot.sha256`：**全通过，34/34 OK**

最终裁决：**`VERDICT: APPROVE`**。
