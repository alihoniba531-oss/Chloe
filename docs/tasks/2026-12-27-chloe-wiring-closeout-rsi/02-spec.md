# Chloe 全链路接线收口与双轨钟吕 RSI 规范（02-spec）

日期：`2026-12-27`  
基线：`main @ 174c049`  
目标分支：`feat/chloe-wiring-closeout-rsi`  
冻结炉鼎：`google-tokyo-cloud:~/work/chloe-wiring-rsi/`（`eval/frozen.sha256` 7/7 上锁 `chmod a-w`）

## 1. 目标与阶段划分

根治历史报告「只测孤立函数、不测真实接线」盲区，全量门禁基于真实 `stream_domestic_agent` / `stream_claude_agent` / `_agent_messages`、Mock LLM 流、隔离临时 SQLite 与回环 `TestClient`（零外网、零 `.env`、零真实 API Key）。

- **Stage 0.5**：冻结评测炉鼎与 10 项差分正控（`#255`，`rsi_policy.md` + `eval/*.py` + `eval/frozen.sha256`）。
- **Stage 1（`92343e4`）**：底座统一——共享分发器 `agent_tool_dispatch.py`、`CHLOE_CLAUDE_UNIFIED_TOOLS` 默认 `"1"`（设 `"0"` 可回滚）、`text_sanitizer` 共享原语与 O(1) `_is_control_tag` 热路径、`list_latest_watch_alerts_with_content` DESC 倒序窗口及 CI 审计修复。
- **Stage 2（双轨并行，零文件交集）**：
  - **Track W（`rsi/track-w @ 0359571`）**：`workspace_pulse` 接线 `prioritize_workspace_pulse` 与 `owner` 校验快照透传、动态头 `<= 950` 字、双引擎 `autonomy_nudge` `replace_text` SSE 保留卡片摘要、`frontend/app/page.tsx` 处理 `replace_text`、`tool_autonomy` 复用 `text_sanitizer` 共享原语。
  - **Track E（`rsi/track-e @ bc5fd3c`）**：`runtime_evolution` 槽位冲突降权 + 纯负反馈纠偏（不存负面规则）、`general` 域跨领域透传且同域优先、`/me/evolution` CRUD（鉴权 + `owner` 隔离 + 乐观 `revision` 锁）、`habit_memory` / `context_resolver` / `runtime_evolution` 复用 `text_sanitizer` 只读/净化原语。
- **Stage 3（合流与收口）**：
  - 合入 `0359571` 与 `bc5fd3c`（合流点 `a68a39b`，零冲突）并清理 `~/work/wt-wire` 与 `~/work/wt-evo` worktree；
  - `claude_agent.py`：在 `if crisis:` 后补无条件 `elif mode == "mirror":` fail-closed 清空工具；图片轮（`ctx.has_image`）保留 `blocks[0..2]` 为 `[北京时间, image, user_content]`，动态块（`pulse` / `habit_guidance` / `autonomy_brief`）后置于 `blocks[3:]`（不碰冻结测试）；重命名局部变量 `pulse_snapshot` → `owned_pulse_snap`，消除 `ctrl_03` 正则误切多行括号赋值引发的 `IndentationError`；
  - `domestic_agent.py`：同步重命名局部变量 `pulse_snapshot` → `owned_pulse_snap`（配合 `ctrl_03` 无崩溃突变）；
  - `workspace_pulse.py`：`user` 为空或非字符串早退时补 `_set_pulse_snapshot(state, None)`；
  - `text_sanitizer.py`：收紧 `_BOLD_STRICT_RE` 与 `_UNCLOSED_BOLD_TAIL_RE`（`[<＜]\s*/?\s*` → `[<＜]/?`），修复 `'a < b 且 c > d **x**'` 误伤数学不等式，同时保持所有正常/畸形加粗标签清除与 `< 150ms` 线性性能；
  - `context_resolver.py`：在 `full` 渲染分支对齐 `workspace_pulse._render_*` 清晰中文文案（`等待确认细纲/新章`、`画幅`、`第 r/m 轮`、`写歌：... 第 r 稿，自检 问题 e 个，提醒 w 条，最近生成 ...`、`本机观察：启用规则 a 条，未读提醒 u 条，采集异常 c 条`），`compact` 分支保持超短不变确保 260 字紧预算不饿死 `song`/`local_watch`；
  - `test_unified_tools_batch2.py`：3 处 spy 目标由旧 `workspace_pulse.build_workspace_pulse` 对齐至 `context_resolver.prioritize_workspace_pulse`，零弱化断言；
  - `runtime_evolution.py`（Stage 3 E2E 实测捕获并根修）：修复 `_DIRECT_NEG_PREFIX_RE` 与行 1659，拦截无 `tool_trace`（`domain="general"`）场景下 `"以后别优先看微博了"` / `"不要优先看微博"` 极性反转误存为 `"汇报时优先参考微博"` 的真实 B2 漏洞；
  - 新增 `backend/tests/test_wiring_e2e_integration.py` 统一串联 Track W 与 Track E；
  - 落盘本文档与 `03-rsi-report.md`。

## 2. 允许改动 / 新增文件白名单（相对 `174c049`）

### 修改 / 新增代码与配置
- `.github/workflows/quality.yml`
- `scripts/start-solo.sh`
- `backend/database.py`（仅新增 `list_latest_watch_alerts_with_content` 倒序窗口与 `_DEFAULT_LIST_*` 标记，保留旧 ASC 契约与 `schema_migrations`）
- `backend/routers/me.py`（新增 `/me/evolution` GET/DELETE/PATCH 端点）
- `backend/services/agent_tool_dispatch.py`（新增共享分发器）
- `backend/services/claude_agent.py`
- `backend/services/domestic_agent.py`
- `backend/services/workspace_pulse.py`
- `backend/services/context_resolver.py`
- `backend/services/text_sanitizer.py`
- `backend/services/unified_tools.py`
- `backend/services/tool_autonomy.py`
- `backend/services/habit_memory.py`
- `backend/services/runtime_evolution.py`
- `frontend/app/page.tsx`（仅 SSE `data.replace_text === true` 8 行分支及 `ChatStreamEvent.replace_text?: boolean;` 类型声明，保留 UTF-8 BOM、8 行 `handleKeyDown` 锁、4 处 `readout font-normal` 与零加粗）

### 新增 / 对齐测试
- `backend/tests/test_byok_client.py`
- `backend/tests/test_deep_rsi_intelligence.py`
- `backend/tests/test_ergonomics_phase2.py`
- `backend/tests/test_discuss_chat_claude.py`
- `backend/tests/test_discuss_chat_off_turn.py`
- `backend/tests/test_novel_chat.py`
- `backend/tests/test_novel_chat_create.py`
- `backend/tests/test_novel_chat_feedback.py`
- `backend/tests/test_novel_v2_runner.py`
- `backend/tests/test_song_agent_tools.py`
- `backend/tests/test_tool_autonomy_rsi.py`
- `backend/tests/test_unified_tools_batch1.py`
- `backend/tests/test_unified_tools_batch2.py`
- `backend/tests/test_wiring_track_w.py`（新增）
- `backend/tests/test_wiring_track_e.py`（新增）
- `backend/tests/test_wiring_e2e_integration.py`（新增）

### 文档
- `docs/tasks/2026-12-27-chloe-wiring-closeout-rsi/02-spec.md`
- `docs/tasks/2026-12-27-chloe-wiring-closeout-rsi/03-rsi-report.md`

## 3. 零触碰冻结红线

1. **冻结文件零改动**：`backend/services/agent_intent_policy.py`、`backend/services/tool_whispers.py`、`backend/routers/local_watch.py`、`backend/tests/test_claude_agent_runtime.py`、`backend/tests/test_claude_agent_r1_runtime.py`、`backend/requirements.lock`、`schema_migrations` 版本号及冻结炉鼎 `~/work/chloe-wiring-rsi/`。
2. **零加粗**：生产输出、引导文本、进化宪章拒绝语义（`allowed=False, sanitized_rule=""`）及 `frontend/app/page.tsx` 新增行零加粗。
3. **前端契约**：`frontend/app/page.tsx` 首 3 字节 `ef bb bf`、`handleKeyDown` 8 行锁与 4 处 `readout font-normal` 原样保留。
4. **`CLAUDE_CLIENT_TOOLS` 不可变**：`CHLOE_CLAUDE_UNIFIED_TOOLS` 默认 `"1"`，显式设 `"0"` 可回滚旧路径。
5. **统一 DB 事务**：全部读写复用 `utils.db_txn.connect`。
6. **危机/镜子零工具**：显式/隐式危机与 `mode="mirror"` 零工具下发、零脉冲/习惯/自进化引导注入。
7. **天气城市三层防编造**：仅本轮及最近 3 条用户原文可授权城市。
8. **线性安全与去重**：净化原语统一收敛至 `services.text_sanitizer`，40k ReDoS 压测 `< 150ms`。
9. **零外网 / 零 `.env` / 零 `holdout_*` 窥探**。

## 4. 验收标准与命令

```bash
cd ~/work/chloe-wiring-rsi
sha256sum -c eval/frozen.sha256
~/work/Chloe/backend/.venv/bin/python eval/gate.py --repo ~/work/Chloe --check --track W
~/work/Chloe/backend/.venv/bin/python eval/gate.py --repo ~/work/Chloe --promote --track W --note "Stage 3 merged 0359571+bc5fd3c"
~/work/Chloe/backend/.venv/bin/python eval/gate.py --repo ~/work/Chloe --check --track E
~/work/Chloe/backend/.venv/bin/python eval/gate.py --repo ~/work/Chloe --check --track all --with-controls

cd ~/work/Chloe/backend
../backend/.venv/bin/python -m compileall -q .
PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m pytest -q \
  tests/test_unified_tools_batch1.py \
  tests/test_unified_tools_batch2.py \
  tests/test_claude_agent_runtime.py \
  tests/test_claude_agent_r1_runtime.py \
  tests/test_claude_agent_integration.py \
  tests/test_deep_rsi_intelligence.py \
  tests/test_tool_autonomy_rsi.py \
  tests/test_runtime_evolution_rsi.py \
  tests/test_wiring_track_w.py \
  tests/test_wiring_track_e.py \
  tests/test_wiring_e2e_integration.py
```
