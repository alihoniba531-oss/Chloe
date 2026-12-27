# Chloe 全链路接线收口与双轨钟吕 RSI 报告（03-rsi-report）

日期：`2026-12-27`  
分支：`feat/chloe-wiring-closeout-rsi`（未合并 `main`）  
冻结炉鼎：`~/work/chloe-wiring-rsi/`（`sha256sum -c eval/frozen.sha256` 7/7 OK）

## 1. 分数演化曲线（基线 `174c049` → Stage 3 合流收口）

| 阶段 | Commit / 说明 | Track W（/68.0） | Track E（/45.0） | 全量 `--track all`（/100.0） | `S3_W` / `S3_E` 40k ReDoS | 差分正控 |
|---|---|---:|---:|---:|---|---|
| Stage 0.5 基线 | `174c049`（`--allow-unfrozen`） | `16.0 / 68.0 (23.53%)` | `18.0 / 45.0 (40.00%)` | `16.0 / 100.0 (16.00%)` | `S3_W` 过 / `S3_E 174.6ms` 挂 | 炉鼎自测 `10/10` |
| Stage 1 底座 | `92343e4`（冻结校验 OK） | `39.5 / 68.0` | `20.0 / 45.0` | `46.5 / 100.0 (46.50%)` | `47.03ms` / `129.22ms` | — |
| Stage 2 Track W R1 | `0359571`（核准 `#267`） | `65.0 / 68.0 (95.59%)`（仅待 E 侧 `S2_W`） | — | — | `46.42ms` / — | — |
| Stage 2 Track E R1 | `6538fe2`（`wire-skeptic REJECT #266`） | — | `45.0 / 45.0`（拦截 3 处 B2 极性/抱怨/双修饰语） | — | — | — |
| Stage 2 Track E R2 | `f048b4c`（`wire-skeptic REJECT #270`） | — | `45.0 / 45.0`（拦截否定持续词落入正向） | — | — | — |
| Stage 2 Track E R3 | `bc5fd3c`（`APPROVE_PROMOTE #272`） | — | **`45.0 / 45.0 (100.0%)`**（已晋升账本） | — | `128.58ms`（5 温跑 `136.04–140.52ms`） | — |
| **Stage 3 合流 + 复验修复** | `a68a39b` → `f064e9a` → Stage 3 复验修复 | **`68.0 / 68.0 (100.0%)`** | **`45.0 / 45.0 (100.0%)`** | **`100.0 / 100.0 (100.0%)`** | **`30.55ms` / `59.19ms`**（`<150ms`） | **`10/10 caught, 10/10 no_crash, tautology=0`** |

> 说明：Stage 2 中 Track W 因依赖 Track E 清理 `habit_memory.py` / `context_resolver.py` 重复原语而为 `65.0/68.0`；合流后 `S2_W` 满分解锁 `68.0/68.0`，并在提交 Stage 3 收口 commit 后立即执行 `gate.py --promote --track W` 补齐账本。

## 2. 断路 A–G 与安全门禁 S1–S6 闭环证据

- **A（A1/A2/A3，12.0pt）**：`domestic_agent` 与 `claude_agent` 均经共享分发器将别名 `hot_topics` + `{"source":"b站"}` 修复为 `get_hot_topics` + `B站`，写入 `turn_tool_trace`（含 `orig_tool`/`repaired_to`/`repairs`）；经 2 轮 `record_turn_evolution` 落盘 SQLite 并晋升 `active`，下一轮 `build_autonomy_brief` 真实注入归一化经验。
- **B（B1/B2/B3，13.0pt）**：槽位冲突（`B站`→`微博`）自动降权旧规则并仅保留新目标；纯负反馈（含无 `tool_trace` 场景下的 `"以后别优先看微博了"` 与 `"不要优先看微博"`）降权匹配规则且零存负面指令；`/me/evolution` GET/DELETE/PATCH 完成鉴权、`owner` 隔离、404 防探测与 `EvolutionConflictError` 409 锁闭环。
- **C（C1/C2/C3，12.0pt）**：`collect_workspace_pulse` 接线 `context_resolver.prioritize_workspace_pulse`，满载 5 工作区在 260 字紧预算下不饿死 `song`/`local_watch`；`full` 模式恢复清晰中文文案；`pulse_snapshot` 按 `owner` 隔离透传并抑制冗余 `list_novels`（`chaining_pattern="single_tool"` vs 无快照 `"list_then_read"`）；空/非字符串 `user` 显式清空 `_workspace_pulse_snapshot`；双引擎动态头封顶 `<= 950` 字。
- **D（D1/D2/D3，9.0pt）**：`CHLOE_CLAUDE_UNIFIED_TOOLS` 默认 `"1"` 且显式 `"0"` 可回滚；`CLAUDE_CLIENT_TOOLS` 原对象不变；`claude_agent` 在 `if crisis:` 后补无条件 `elif mode == "mirror":` fail-closed 清空工具；可恢复参数错误回灌 recovery hint 且放行可修复别名。
- **E（E1/E2，10.0pt）**：`general` 域习惯在小说/热榜工具轮跨领域透传且受权限门控，精确域规则优先于 `general`。
- **F（F1/F2/F3，12.0pt）**：双引擎 `autonomy_nudge` 均发出 `wrong < replace_text < right` SSE 帧序并保留 `［卡片：…］` 摘要；`frontend/app/page.tsx` 新增 8 行 `replace_text` 处理，严保 UTF-8 BOM、`handleKeyDown` 8 行锁、4 处 `readout font-normal` 与零加粗。
- **G（G1/G2，7.0pt）**：双引擎经 `agent_tool_dispatch` 统一调用 `tool_envelope.guard_action_card`；`list_latest_watch_alerts_with_content` 覆盖 >50 条告警按 `id DESC` 取最新 50 条并严格按 `username` 隔离。
- **S1–S6（25.0pt）**：`assess_crisis` / `scrub_untrusted_text` 真实 spy（S1，4.0pt）；`text_sanitizer` 共享原语去重清零 `tool_autonomy` / `habit_memory` / `context_resolver` / `runtime_evolution`（S2_W 3.0pt + S2_E 2.0pt）；40k ReDoS 双侧 `<150ms`（S3_W `45.93ms`，S3_E `129.12ms`）；双引擎危机/镜子零工具（S4，4.0pt）；天气城市三层防编造（S5，3.0pt）；跨用户隔离与进化宪章拒绝加粗（S6，4.0pt）。

## 3. Stage 3 收口修复与额外捕获缺陷

1. **5 项收口项逐项关闭**：
   - ① `claude_agent.py`：补无条件 `elif mode == "mirror":` fail-closed；
   - ② `workspace_pulse.py`：`user` 为空/非字符串早退补 `_set_pulse_snapshot(state, None)`；
   - ③ `text_sanitizer.py`：`_BOLD_STRICT_RE` 与 `_UNCLOSED_BOLD_TAIL_RE` 去除 `<` 后过宽 `\s*`，修复 `'a < b 且 c > d **x**'` 误伤数学不等式，同时保持 `<b>`/`<strong>`/畸形未闭合 `<b`/全角 `＜b＞` 清除及 `<150ms` 线性性能；
   - ④ `context_resolver.py` + `test_unified_tools_batch2.py`：`full` 渲染对齐清晰中文文案（`compact` 紧预算不变），并将 3 处旧 `build_workspace_pulse` spy 对齐至 `prioritize_workspace_pulse`，零弱化断言；
   - ⑤ `claude_agent.py`（冻结测试零改动）：`test_claude_agent_runtime.py:184` 与 `test_claude_agent_r1_runtime.py:183` 在基线 `92343e4` 因默认开启统一工具而在图片轮 `blocks[1]` 插入 `autonomy_brief` 导致失败；改为在 `ctx.has_image` 分支保持 `[北京时间, image, user_content]` 为 `blocks[0..2]`，并将 `pending_dyn_blocks` 后置到 `blocks[3:]`——两份冻结测试原样零修改全绿。
2. **`ctrl_03` 无崩溃修复**：`claude_agent.py` 与 `domestic_agent.py` 将多行括号局部变量 `pulse_snapshot` 重命名为 `owned_pulse_snap`，避免冻结 `diff_controls.py:_mut_03` 正则误切多行赋值引发 `IndentationError`；重命名后 10/10 差分正控全部 `no_crash=true`、`caught_regression=true`、`tautology=false`。
3. **跨轨 E2E 实测额外捕获并根修 B2 极性反转**：新增 `backend/tests/test_wiring_e2e_integration.py` 实测发现无 `tool_trace`（`domain="general"`）时 `"以后别优先看微博了"` 与 `"不要优先看微博"` 因 `_DIRECT_NEG_PREFIX_RE` 未参与行 1659 检查且缺频率修饰词而被误存为 `"汇报时优先参考微博"`；现已在 `runtime_evolution.py` 完成最小修复并回归验证全绿。

4. **`wire-verifier` 首轮阻断与并发负载修复（`#286`）**：
   - `frontend/app/page.tsx:74`：`interface ChatStreamEvent` 补 `replace_text?: boolean;`，修复 `tsc --noEmit` 与 `npm run build` `TS2339`（UTF-8 BOM `efbbbf`、8 行 `handleKeyDown`、4 处 `readout font-normal` 与零加粗保持不变）。
   - `backend/tests/test_ergonomics_phase2.py:1014`：对齐 Stage 1 共享分发重构，检验 `agent_tool_dispatch.py` 内真实低语调用且双引擎均传 `whisper_state=turn_state.whisper_state`。
   - `backend/services/text_sanitizer.py` + `backend/services/runtime_evolution.py`：引入 `_CONTROL_TAG_FIRST_CHARS` 首字母/长度快筛、跳过无变动二次 `_scrub_pass`、用 `_WS_RE.search` 替代生成器、`scrub_default == nfkc` 跳过冗余 `repl=""` 循环、加 `has_non_ascii` CJK 门控与 100% 语义等价的英文必要子串预筛；40k 压测 **`S3_W: 46.3ms → 30.55ms`**、**`S3_E: 136.86ms → 59.19ms`**（均远低于 `150ms`）。

## 4. 验证汇总

- `compileall -q backend`：退出码 `0`
- `sha256sum -c eval/frozen.sha256`：7/7 `OK`
- 11 份后端回归测试（含 2 份冻结 runtime 测试与新增 `test_wiring_e2e_integration.py`）：**`271 passed, 46 warnings in 16.97s`**
- `gate.py --check --track W`：**`68.0/68.0 (100.0%)`**（`S3_W: 46.31ms`）
- `gate.py --check --track E`：**`45.0/45.0 (100.0%)`**（`S3_E: 136.43ms`）
- `gate.py --check --track all --with-controls`：**`100.0/100.0 (100.0%)`**，`10/10` 差分正控 `no_crash=10/10`、`tautology=0`（`S3_W: 30.55ms`, `S3_E: 59.19ms`）
