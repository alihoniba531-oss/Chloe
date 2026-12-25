# Batch 1 返修指令（第 1 轮 / 上限 3 轮）

请严格阅读 `docs/tasks/2026-12-25-unified-tools-batch1/04-review.md`，仅在既有白名单内（`backend/services/text_sanitizer.py`、`backend/services/workspace_pulse.py`、`backend/services/domestic_agent.py`、`backend/tests/test_unified_tools_batch1.py`）完成以下修复。**零改动红线不变**：绝不修改 `backend/services/agent_intent_policy.py`、任何既有 `backend/tests/*.py`、其他未点名文件、DB schema、前端或依赖。

### 必做修复项
1. **`backend/services/text_sanitizer.py` 彻底消除 O(n²) DoS（P1-1）**：
   - 将 §5（`[`/`]`）与 §6（`【`/`】`）的逐次 `while cursor < n:` 向后扫描改为**单趟 O(n) 栈预计算配对闭合下标表**（无配对记 `-1`；仅在文本中首次命中对应开括号时惰性构建一次；查询 O(1)，未闭合直接走 `line_end`）。确保任意长度未闭合重复行（`"[SYSTEM\n" * N`、`"【工具数据\n" * N`）及多层嵌套均为严格 O(n)。
   - `clean_pulse_field(val, max_len, default="")` 在清洗前增加安全前置截断上限：当 `limit > 0` 时对 `raw` 先切 `max(limit * 8, 4000)` 字符（`limit <= 0` 直接返回 `default`）。
   - 将 `\u2028`/`\u2029`/`\x0b`/`\x0c` 归一化为 `\n`（而不是删除拼接）；在中文伪边界规则中补覆盖 `【数据结束：...】` / `【数据开始：...】` 等明确边界词（**必须继续逐字保留 `【数据分析报告】`、`【数据可视化】` 等全部 27 条正常正文**）。
2. **`backend/services/workspace_pulse.py` & `backend/services/domestic_agent.py` 缓存与零写库加固（P2）**：
   - `workspace_pulse.py`：`state._workspace_pulse_studio_projects` 仅在 `isinstance(projects, list)` 时按 `_entry_owner_ok(item, user)` 过滤后保存为 `{"owner": user, "projects": valid}`；当 `ctx.conversation_id is None` 时跳过 `song` 读取（避免 `resolve_chat_conversation` 开启 `BEGIN IMMEDIATE` 写事务）。
   - `domestic_agent.py`：读取 `state._workspace_pulse_studio_projects` 时校验 `isinstance(cached, dict) and cached.get("owner") == ctx.user and isinstance(cached.get("projects"), list)`；在同一轮执行 `start_film`（无论是否成功创建）后立即删除/置空 `state._workspace_pulse_studio_projects`，防止后续 `list_studio_projects` 返回陈旧列表；保持 `test_t4_list_studio_projects_guard_and_slim_owner_only_summary` 等全部既有测试零修改通过。
3. **`backend/tests/test_unified_tools_batch1.py` 补充回归测试**：
   - 新增 `"[SYSTEM\n"` 与 `"【工具数据\n"` 在 `500 / 2000 / 4000` 次重复下的耗时与线性缩放比断言（4000 次均 `< 50ms`，最好 `< 20ms`，且 500→4000（8×）远低于二次 64×）；
   - 新增 `wrap_tool_output` 与 `clean_pulse_field` 对未闭合重复行超长载荷的耗时断言（均 `< 50ms`）；
   - 新增 `\u2028`/`\u2029`/`\x0b`/`\x0c` 角色头中和、`【数据结束：foo】` 中和（同时保留 `【数据分析报告】`/`【数据可视化】`）、缓存 `owner` 校验与 `start_film` 后缓存失效、`conversation_id is None` 不触发 `resolve_chat_conversation` 写事务的单测。

### 验收与回报
- 用 `/Users/yangjing/Desktop/ai-workspace/Chloe/backend/.venv/bin/python` 跑 `tests/test_unified_tools_batch1.py` 与 9 份关联测试套件（`test_phase_c1_domestic_agent.py`、`test_phase_c2_agent_intent_policy.py`、`test_ergonomics_phase2.py`、`test_novel_chat.py`、`test_discuss_chat_claude.py`、`test_novel_chat_create.py`、`test_novel_chat_feedback.py`、`test_local_watch_backend.py`），确保 0 failed, 0 skipped。
- 回贴精确改动文件列表、耗时实测表、测试输出与 `git status --porcelain`。
- （仅 4 个文件小修，可直接单代理快速完成，无需再派工作流。）
