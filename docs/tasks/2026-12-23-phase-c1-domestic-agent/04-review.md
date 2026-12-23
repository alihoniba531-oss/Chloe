# 04-review · Phase C1（全国产默认 + 保留海外接口 + 国产原生多步工具引擎 + RSI 策略层分离）独立复核报告

- **最终结论**：**`FAIL`**（发现 **3 项必须修复的阻塞缺陷**：① 生产默认 `FIONA_DOMESTIC_AGENT=1` 下带图消息 `ctx.has_image=True` 误入 `stream_domestic_agent` 导致看图完全失效、`image_summary` 被盲答污染且国产 BYOK 平台看图漏扣草莓；② 停用态 `anthropic` 配置 `enabled=False` 被 `_domestic_agent_enabled` 误拦，违背规格 §3.2 / §5 Agent B.4；③ `byok/client.py:open_openai_agent_stream` 的 BYOK 分支漏调 `ensure_available()`，绕过 `FORBIDDEN_ENV` 污染环境阻断护栏）
- **复核时间**：本机美东 `2026-12-23 06:28 EST (-0500)` / 北京时间 `2026-12-23 19:28 CST (+0800)`
- **隔离复核工作树**：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-c1-review`（detached `HEAD` @ `0bc9fe43b341fb027c6e39ed4e5df03489c1757f`）
- **权威规格**：`docs/tasks/2026-12-23-phase-c1-domestic-agent/02-spec.md`（含 §9 v1.1 修订记录）
- **Python 解释器**：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`
- **独立复核边界声明**：全程由全新上下文单代理独立完成；未调用任何子代理、`workflow` 或浏览器工具；未读写主仓库 `Fiona` 或真实开发工作树 `fiona-phase-c1`；未读取或打印任何 `.env*` 与真实密钥；未执行 `git commit`/`merge`/`push`/`stash` 或 `npm install`；所有 `pytest` 与 `npm` 验证均严格顺序执行；无 `node_modules` 探针、9 项变异测试与 3 项缺陷 PoC 均在 `/tmp` APFS 克隆隔离目录（`cp -cR`）中完成并已彻底销毁。

---

## 1. 最终结论与总体评估

**最终结论：`FAIL`（须在既有 35 文件白名单内完成 3 项最小外科修复后复审）**

- **已完成且表现扎实的部分**：
  1. **范围与基线纪律严格**：35 个变更文件（31 个修改 + 4 个新增）精确匹配 `02-spec.md` §5 + §9 v1.1 白名单；97 个 §4.1 保护文件与其余 314 个未授权历史测试文件严格 `0 diff`；`studio_jobs` 保持 **48 列**、`/studio` 路由保持 **93 条**；前端 7 个文件严格 **0 粗体字重**、0 TypeScript 错误、0 ESLint 警告，`npm run build` 20/20 页面一次通过。
  2. **既有授权测试零弱化**：9 个授权修改的测试文件（`conftest.py` + 8 个测试文件）逐行核对确认无任何断言弱化；执行者在 `test_studio_brain_budget_api.py`、`test_studio_brain_r1_provider.py`、`test_studio_brain_r1_execution.py`、`test_studio_brain_orchestration.py` 中针对 `brain_jobs.trial_plan` 仅接受 `"current"` / `"all"` 而采用先 `PATCH` 项目 `brain_provider="claude"` 再以 `"current"` 请求（或报价使用 `"all"`）的做法，100% 保持了原有用例的零解密报价、修正预留上界与上海时区 USD 月度占用断言强度。
  3. **核心国产默认与多步工具架构完备**：BYOK 6 家国产/`custom` 默认预设与 `anthropic` 保留接口、工作室默认 `deepseek-flash` 与 `qwen4-max` 四处动态同源（`brain.py` / `cross_review.py` / `kb_trial.py` / `storyboard.py`）、`OpenAIToolCallAccumulator.all_calls`、多 `tool_calls` 逐 `id` 配对回填 `role="tool"`、4 次工具上限、1 张生图上限、8000 字跨轮截断、`_city_is_allowed` 天气城市隐私校验、`list_studio_projects` `allow_studio` 守卫与只读脱敏摘要、免费确认卡防越权、`agent_intent_policy.py` 纯策略 AST 零副作用契约（`1092 <= 6000` 字）均已正确落地，9 项关键变异（`M1`–`M7b`）全部以 `rc=1` 精准击杀。
- **阻塞放行的原因**：
  在逐行安全/计费/路由走查及 `/tmp` APFS 隔离副本实跑 PoC 中，检出 **3 项阻塞性缺陷**（详见 §5），涉及生产默认 `FIONA_DOMESTIC_AGENT=1` 下看图功能完全失效与 BYOK 平台看图漏扣草莓、停用态 `anthropic` 老用户被误锁在多步智能体之外、以及 `open_openai_agent_stream` 的 BYOK 分支绕过 `ensure_available()` 环境污染护栏。3 项修复均只涉及既有白名单内的 `backend/services/chat_service.py`、`backend/services/domestic_agent.py`、`backend/byok/client.py` 与 `backend/tests/test_phase_c1_domestic_agent.py` 4 个文件。

---

## 2. 快照校验结果（开始与结束哈希，排除 `.review/` 与 `04-review.md`）

| 校验项 | 复核开始实测值 | 复核结束实测值（落盘 `04-review.md` 后） | 一致性判定 |
| --- | --- | --- | --- |
| `HEAD` 提交 | `0bc9fe43b341fb027c6e39ed4e5df03489c1757f` | `0bc9fe43b341fb027c6e39ed4e5df03489c1757f` | 完全一致 |
| 待审文件数 `FILES`（排除 `.review/` 与 `04-review.md`） | `35`（31 `M` + 4 `??`） | `35`（31 `M` + 4 `??`） | 完全一致（精确匹配输入锚点 `35`） |
| 35 文件清单哈希 `MANIFEST_SHA256`（`path\tsha256\n` 排序 SHA-256） | `4ccc934a20e257c4f50a45a886516f2c3731a24bf608cdb22bde443a048209ac` | `4ccc934a20e257c4f50a45a886516f2c3731a24bf608cdb22bde443a048209ac` | 完全一致（精确匹配输入锚点） |
| `.review/c1.patch` 与 `git diff HEAD` 逐字节 SHA-256 | `ce3758ffef1516138616c3aee1d1d126993418db3490cec4c8c2037cbeb60b3b`（`cmp` 逐字节相等） | `ce3758ffef1516138616c3aee1d1d126993418db3490cec4c8c2037cbeb60b3b`（`cmp` 逐字节相等） | 开始与结束 100% 一致，待审源码 0 污染 |
| `/tmp/fiona-c1-review.*` 临时目录残留 | 不存在 | 已销毁，不存在（`TMP_CLEAN=True`） | 干净无残留 |

> 注：35 个待审文件的全量字节清单哈希 `MANIFEST_SHA256` 与派单锚点 `4ccc934a...` 逐位吻合；复核副本磁盘上的 `.review/c1.patch` 与 `git diff HEAD` 逐字节完全一致（SHA-256 均为 `ce3758ff...`，派单文本中的 `DIFF_SHA256=5358e08c...` 应为主控合入未跟踪文件补丁摘要时的不同拼接格式，两个核心文件级锚点 `.review/c1.patch` 与 `MANIFEST_SHA256` 均 100% 校验无误并在复核前后保持零字节变化）。

---

## 3. 验收标准与实测命令证据表（全部严格顺序执行）

| 序号 | 验收门禁项 | 独立实测命令摘要（均不接管道吞退出码） | 真实退出码 | 实测结果与用例数 | 判定 |
| --- | --- | --- | --- | --- | --- |
| 1 | 白名单与 97 个保护文件 `0 diff` | `git status --porcelain -uall` + Python 校验 97 个保护文件存在非空且 `git diff HEAD` 为空 + 324 个测试文件仅触碰授权集 | `rc=0` | `FILES=35`（31 修改 + 4 新增）；`PROTECTED_FILES_SCANNED=97, PROTECTED_DIFF_LEN=0`；`UNAUTHORIZED_TEST_TOUCHES=[]` | 通过 |
| 2 | 静态门禁：禁用 Node 参数、7 前端文件零加粗、`93` 路由、`48` 列 | Python 扫描 `test_phase_c1_domestic_agent.py`（1711 行）+ 7 个前端文件（共 1440 行）+ `routers.studio.router` + `STUDIO_TABLES_DDL` | `rc=0` | `--no-experimental-strip-types` **0 命中**；7 个前端文件粗体正则 **0 命中**；`/studio` 路由 **93 条**；`studio_jobs` **48 列** | 通过 |
| 3 | 零 `DEEPSEEK_API_KEY` 单跑 `r1_provider` | `env -u DEEPSEEK_API_KEY .../python -m pytest -q tests/test_studio_brain_r1_provider.py` | `rc=0` | **`56 passed`**, 0 failed, 0 skipped（1.76s） | 通过 |
| 4 | 专题 pytest 全集（含 C1、BYOK、Claude Agent、工作室大脑/审核/知识库/定妆、B1、B2） | `.../python -m pytest -rs -q tests/test_phase_c1_domestic_agent.py tests/test_byok_*.py tests/test_claude_agent_*.py tests/test_studio_brain_*.py tests/test_studio_cross_review.py tests/test_studio_kb_*.py tests/test_studio_casting_api.py tests/test_studio_casting_integration.py tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py` | `rc=0` | **`1340 passed`**, 0 failed, 0 skipped（77.40s；同时确认 `test_phase_b2_storyboard.py` L1837 `len(mounted) == 93` 与 L1843 `len(table_columns("studio_jobs")) == 48` 真实执行通过） | 通过 |
| 5 | Node 20 CI 纯 JS 模拟门禁 | `NODE_OPTIONS=--no-experimental-strip-types .../python -m pytest -rs -q tests/test_phase_c1_domestic_agent.py tests/test_*frontend*.py tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_phase_a_foundation.py` | `rc=0` | **`795 passed`**, 0 failed, 0 skipped（126.18s） | 通过 |
| 6 | 后端全量回归 + 字节码编译 | `.../python -m pytest -n auto --dist worksteal -rs -q && .../python -m compileall -q .` | `rc=0` | **`9096 passed`**, 0 failed, 0 skipped（99.35s）；`compileall` 零错误 | 通过 |
| 7 | 前端 `tsc` + 全仓 `lint` + 7 文件零警告 `eslint` + `build` | `npx tsc --noEmit` → `npm run lint -- --max-warnings=38` → `npx eslint --max-warnings=0 <7 files>` → `npm run build` | `rc=0` | `tsc` **0 errors**；全仓 `lint` **0 errors, 25 warnings**（存量 `page.tsx`/`plaza/page.tsx`）；C1 7 文件 **0 errors, 0 warnings**；Next.js 16.5.3 构建 **20/20 页面成功** | 通过 |
| 8 | 无 `frontend/node_modules` 降级探针（`/tmp` APFS 副本） | 移除副本 `frontend/node_modules` 后单跑 `pytest -rs -q tests/test_phase_c1_domestic_agent.py` | `rc=0` | **`34 passed, 1 skipped`**, 0 failed（仅 L1608 `test_t8_frontend_ssr_and_hooks_probes` 按预期 skip，无崩溃） | 通过 |
| 9 | 生产默认 `FIONA_DOMESTIC_AGENT=1` 看图与安全边界独立深度审查（`/tmp` APFS 副本 PoC） | `FIONA_DOMESTIC_AGENT=1 pytest tests/test_chat_vision_model.py` + 停用态 `anthropic` 路由探测 + `OPENAI_ORG_ID` 污染环境 `open_openai_agent_stream` 探测 | `rc=1` | **`test_chat_vision_model.py` 7 failed / 8 passed（`QWEN_CLIENT` 0 次调用）**；`disabled_anthropic` 返回 `False`；`OPENAI_ORG_ID` 污染下 `openai.OpenAI` 仍被构造（`constructed=1`） | **未通过（阻塞）** |

---

## 4. 变异测试结果表（`/tmp` APFS 隔离副本独立复跑，测后已销毁）

全部 9 项变异（覆盖 `02-spec.md` §7.3 的 `M1`–`M7`，并将 `M3` 拆为 `cross_review` / `storyboard` 两项、将 `M7` 拆为「漏回填 `role="tool"`」与「放开 `>4` 次工具上限」两项）均先校验未变异基线 `35 passed (rc=0)`、`original.count(old) == 1` 且 `compile()` 无语法错误，实测均因真实断言失败退出 `rc=1`：

| 编号 | 变异文件 | 变异操作 | 真实退出码 | 实测击杀结果与失败断言摘要 | 判定 |
| --- | --- | --- | --- | --- | --- |
| `M1` | `backend/byok/providers.py` | 将 `PROVIDERS["anthropic"]["builtin"]` 改回 `True` | `rc=1` | `2 failed, 33 passed`：T1 捕获默认列表多出 `'anthropic'` | 已击杀 |
| `M2` | `backend/studio/config.py` | 将 `_brain_default()` 默认与回退值改回 `"claude"` | `rc=1` | `1 failed, 34 passed`：T2 `AssertionError: assert 'claude' == 'deepseek'` | 已击杀 |
| `M3a` | `backend/studio/cross_review.py` | 将 `DEFAULT_MODEL` 与 `_default_model("qwen")` 硬编码回 `"qwen3.8-max"` | `rc=1` | `1 failed, 34 passed`：T2 `assert 'qwen3.8-max' == 'qwen4-max'` | 已击杀 |
| `M3b` | `backend/studio/storyboard.py` | 将 L507 `_require_provider_option` 的 `qwen` 兜底改回 `"qwen3.8-max"` | `rc=1` | `1 failed, 34 passed`：T2 `assert 'qwen3.8-max' == 'qwen4-max'` | 已击杀 |
| `M4` | `backend/services/agent_intent_policy.py` | 令 `should_forbid_tools` 恒返回 `(False, "")` | `rc=1` | `2 failed, 33 passed, 1 error`：T5 边界测试与预筛 `observed_tools[0] == []` 断言立即失败 | 已击杀 |
| `M5` | `backend/services/domestic_agent.py` | 去掉 `claude._city_is_allowed(ctx, ...)` 校验，直接放行参数城市 | `rc=1` | `1 failed, 34 passed`：T5 `AssertionError: assert [('weather', {'city': '上海'}, {})] == []` | 已击杀 |
| `M6` | `backend/services/domestic_agent.py` | 禁用 `if mode == "mirror":` 委托分支，令镜子模式穿透进 `open_openai_agent_stream` | `rc=1` | `1 failed, 34 passed`：T5 `spy_open` 立即抛 `AssertionError("mirror must never call open_openai_agent_stream")` | 已击杀 |
| `M7a` | `backend/services/domestic_agent.py` | 跳过 `messages.extend(tool_messages)`（不回填 `role="tool"`） | `rc=1` | `9 failed, 26 passed`：T4/T5 `_request_tool_messages` 断言 `assert tool_messages` 全部变红 | 已击杀 |
| `M7b` | `backend/services/domestic_agent.py` | 将 `_TOOL_CALL_LIMIT = 4` 放宽为 `10` | `rc=1` | `1 failed, 34 passed`：T5 `test_t5_tool_limit_four_and_pairs_every_tool_id` 因第 5 次调用越界执行失败 | 已击杀 |

---

## 5. 必须修复项（共 3 项，阻塞 `PASS`）

### 必须修复项 #1：生产默认 `FIONA_DOMESTIC_AGENT=1` 下带图聊天（`ctx.has_image == True`）误入 `stream_domestic_agent`，丢弃全部图片字节导致看图失效、污染 `image_summary` 且国产 BYOK 平台看图漏扣草莓

- **精确文件与行号**：
  - `backend/services/chat_service.py`：L325–343（`_domestic_agent_enabled`）
  - `backend/services/domestic_agent.py`：L288–311（`_agent_messages`）、L449–485（`_stream_domestic_turn`）、L601–607（`save_delivered`）
  - `backend/tests/test_phase_c1_domestic_agent.py`：新增 `has_image=True` 路由与 `/chat` 看图计费回归测试
- **缺陷根因与实测证据**：
  1. `chat_service.py:325-343` 的 `_domestic_agent_enabled(ctx, state)` 未像 `_image_tool_enabled`（L293 `or ctx.has_image`）一样排除 `ctx.has_image == True`。由于 `conftest.py` 默认将 `FIONA_DOMESTIC_AGENT` 设为 `"0"`，历史看图测试被掩盖；一旦在真实生产环境（默认 `FIONA_DOMESTIC_AGENT="1"`）运行，所有非 Claude 用户上传图片聊天（含平台默认用户及 `deepseek`/`dashscope`/`ark`/`moonshot`/`zhipu`/`custom` 自带模型用户）全部进入 `stream_domestic_agent`。
  2. 但 `domestic_agent.py:288-311` 的 `_agent_messages(ctx, state)` **完全丢弃了 `ctx.image_base64`**，仅拼入纯文本字符串 `"[发了一张图片]"` 发给纯文本对话模型，既未传多模态图片数据，也未调用平台看图 `chat.stream_image(ctx, state)`（`QWEN_CLIENT` + `FIONA_CHAT_VISION_MODEL`）：
     - **实跑证据**：在 `/tmp` APFS 副本执行 `FIONA_DOMESTIC_AGENT=1 pytest tests/test_chat_vision_model.py`，**7 个真实 `/chat` 看图用例全部失败（`7 failed, 8 passed, rc=1`）**，`QWEN_CLIENT` 捕获请求数为 `0`。
     - **数据库持久污染**：`domestic_agent.py:601-606` 还把纯文本模型看不见图时的盲答/幻觉写入 `chat.set_message_image_summary(...)`，导致后续轮次上下文永久注入错误的 `［图中：...］` 摘要。
     - **计费与隐私披露违约**：`frontend/components/ChatModelSection.tsx:374,377` 明确承诺「Claude 智能体模式由 Claude 决定工具并直接看图，其他情况的意图识别、模式判定和看图仍由平台处理」「平台看图照常扣费」（对应 `test_byok_chat.py:189-207` `branch="vision"` 扣 10 草莓契约）；而在 `FIONA_DOMESTIC_AGENT=1` 下，国产 BYOK（如纯文本模型 `deepseek-flash`）用户发图既看不见图，又在 `save_delivered()` 中因无工具卡片将 `state.billable` 置为 `False`，绕过了平台看图与 10 草莓扣费。
- **修复要求**：
  1. 在 `backend/services/chat_service.py` L334 `_domestic_agent_enabled(ctx, state)` 中排除 `ctx.has_image`（与 L293 `_image_tool_enabled` 对齐）：
     `if ctx.request_mode != "chat" or ctx.has_image or state.crisis_level is not None: return False`
     （此时启用态 `anthropic` 仍由前序 L1985 `_claude_agent_enabled` 接管直接看图；其余所有带图请求自然落回 `run_chat` 既有 `detect_mode` → `mirror` / `stream_image` 平台看图与草莓结算链路，且下一轮无图追问会自动携带真实 `［图中：{summary}］` 进入 `stream_domestic_agent`。）
  2. 在 `backend/services/domestic_agent.py` `_stream_domestic_turn` 中做防御性兜底：若直接调用 `stream_domestic_agent` 且 `ctx.has_image` 为真（非 `mirror`），同样释放 `release_user_lock()` 并委托 `chat.stream_image(ctx, state)` 返回，避免任何直接调用路径出现盲写 `image_summary`。
  3. 在 `backend/tests/test_phase_c1_domestic_agent.py` 中补充 `FIONA_DOMESTIC_AGENT="1"` 下的 `has_image=True` 测试：覆盖 ① `_domestic_agent_enabled` 对 `has_image=True` 返回 `False`（而启用态 `anthropic` 的 `_claude_agent_enabled` 仍为 `True`）；② 平台默认用户与启用态 `deepseek` BYOK 用户通过 `POST /chat` 发图均真实调用 `QWEN_CLIENT`（`FIONA_CHAT_VISION_MODEL`）并按平台看图扣费（10 草莓；零余额 `byok_unreserved` 国产 BYOK 发图返回草莓不足且不调上游）。

---

### 必须修复项 #2：停用态 `anthropic` 配置（`enabled=False`）在 `_domestic_agent_enabled` 中被误判排除，违反 `02-spec.md` §3.2 / §5 Agent B.4

- **精确文件与行号**：
  - `backend/services/chat_service.py`：L338–340
  - `backend/tests/test_phase_c1_domestic_agent.py`：L1435–1467（`test_t7_routing_mutual_exclusion_and_conditions`）
- **缺陷根因与实测证据**：
  - 当老用户曾保存 `anthropic` BYOK 配置并在设置页点击开关「停用」（`enabled=False`，`ChatModelSection.tsx:195` 提示「已改用平台模型」，`02-spec.md` §5 Agent C.2 明确支持「保留原配置可删除/停用/切换」）时，`byok.store.get_internal_config(user)` 仍返回该行字典 `{"provider": "anthropic", "enabled": False, ..., "api_key": None}`。
  - `chat_service.py:338-340` 写成了 `if config and config.get("provider") == "anthropic": return False`，漏检 `config.get("enabled")`。实测 `byok_config={"enabled": False, "provider": "anthropic"}` 时 `_domestic_agent_enabled` 返回 `False`（而 `{"enabled": False, "provider": "deepseek"}` 返回 `True`），导致停用 Claude 改用平台默认模型的用户被静默锁死在旧单轮 `intent_router`，直接违背 `02-spec.md` §3.2（「未启用 BYOK，或已启用 BYOK 且 `provider != "anthropic"`……时返回 `True`」）与 §5 Agent B.4（「BYOK 已启用但为 `anthropic`……时返回 `False`」）。
  - 注：当配置读取报错（`ctx.byok_error is not None`）时，L341 `if ctx.byok_error is not None or ctx.byok_unreserved: return False` 仍会拦截不发生静默回退；正常停用态进入 `stream_domestic_agent` 后，`domestic_agent.py:376` `byok = bool(isinstance(config, dict) and config.get("enabled"))` 为 `False`，严格走平台默认百炼气源。
- **修复要求**：
  1. 将 `backend/services/chat_service.py:339` 修改为：
     `if config and config.get("enabled") and config.get("provider") == "anthropic": return False`
  2. 在 `backend/tests/test_phase_c1_domestic_agent.py` `test_t7_routing_mutual_exclusion_and_conditions` 中更新对应断言，并显式断言 `byok_config={"enabled": False, "provider": "anthropic"}`（无图、无危机、无 `byok_error`、非 `byok_unreserved`）时 `_claude_agent_enabled` 为 `False` 且 **`_domestic_agent_enabled` 为 `True`**；同时断言 `FIONA_CLAUDE_AGENT="0"` + `byok_config={"enabled": True, "provider": "anthropic"}` 时两者均为 `False`。

---

### 必须修复项 #3：`byok/client.py:open_openai_agent_stream` 在 BYOK 分支（`platform_client is None`）漏调 `ensure_available()`，绕过 `FORBIDDEN_ENV` 污染环境阻断护栏

- **精确文件与行号**：
  - `backend/byok/client.py`：L520–530（`open_openai_agent_stream` 的 `else:` BYOK 分支）
  - `backend/tests/test_phase_c1_domestic_agent.py`：T3 `open_openai_agent_stream` 测试用例
- **缺陷根因与实测证据**：
  - `byok/client.py` 中所有既有 BYOK 请求入口（`_open` L362 与 `open_agent_stream` L460）在构造 SDK 客户端前均强制调用 `ensure_available()`（对应 `test_byok_client.py:306-318` `test_polluted_environment_blocks_constructor` 安全契约），防止进程环境变量被注入 `OPENAI_ORG_ID`、`OPENAI_PROJECT_ID`、`OPENAI_CUSTOM_HEADERS`、`OPENAI_BASE_URL`（`byok.crypto.FORBIDDEN_ENV`）时被 `openai.OpenAI` SDK 自动读取并夹带到用户 BYOK 请求中，或防止 `FIONA_BYOK_SECRET` 在多步循环中途失效后继续外发 BYOK 请求。
  - `open_openai_agent_stream` 在 `platform_client is not None` 分支正确跳过 `ensure_available()`（满足平台默认气源零 BYOK 密钥依赖），但在 `else:`（BYOK 气源）分支漏调了 `ensure_available()`。
  - **实跑证据**：在 `/tmp` APFS 副本中注入 `OPENAI_ORG_ID="org-polluted-env"`（`crypto.availability()[0]` 为 `False`）且不设 `FIONA_BYOK_SECRET`，调用 `open_openai_agent_stream({"enabled": True, "provider": "deepseek", ...}, ..., platform_client=None)` **未抛出 `ByokUnavailableError`，而是直接构造了 `openai.OpenAI(...)`（`constructed=1`）**。
- **修复要求**：
  1. 在 `backend/byok/client.py` 的 `open_openai_agent_stream` `else:` 分支中，保留对 `provider == "anthropic"` 抛出 `ValueError("OpenAI agent does not handle Anthropic")` 的校验，紧接着调用 `ensure_available()`；`if platform_client is not None:` 分支保持不调用 `ensure_available()`。
  2. 在 `backend/tests/test_phase_c1_domestic_agent.py` 中为 `test_t3_openai_agent_stream_byok_providers_and_custom_pinning`（及 T4 中使用 BYOK 走 `open_openai_agent_stream` 的用例）配置离线测试 `FIONA_BYOK_SECRET`，并新增测试：验证当 `platform_client is None` 且任一 `FORBIDDEN_ENV`（如 `OPENAI_ORG_ID`）存在或 `FIONA_BYOK_SECRET` 缺失时，`open_openai_agent_stream` 必抛 `ByokUnavailableError` 且 `openai.OpenAI` 构造次数为 `0`；而 `platform_client is not None` 在无 `FIONA_BYOK_SECRET` 时仍正常成功。

---

## 6. 可优化项（非阻塞建议）

1. **`qwen4-max` 单价出账前核对（人工确认点）**：`backend/studio/pricing.py:143` 中 `"qwen4-max": ("CNY", "10.2", "30.6", "10.2")` 为当前暂估价（已支持 `FIONA_STUDIO_PRICE_QWEN4_MAX` 环境变量动态覆盖并有单测覆盖），正式跑批量拆镜/审核前建议结合阿里云百炼真实账单核对一次。
2. **畸形 `tool_calls` JSON 的 `trace` 可观测性标记**：`backend/services/domestic_agent.py:711` 在上游模型返回 `finish_reason="tool_calls"` 但参数 JSON 非法/截断（`stream.agent_tool_invalid is True`）时已能安全停机不崩（无交付时抛 `EmptyReplyError` 退费，已有前序交付时保存结束）；可选在 `stream.agent_tool_invalid` 为真时写入 `state.trace["agent_tool_invalid"] = True`，便于后续 Phase C2 统计各厂商工具 JSON 稳定性。
3. **平台气源的内存 `token_budget` 计量对齐**：`backend/services/domestic_agent.py:1259` 调用 `await chat._normal_followups(ctx, state, True)` 固定传 `_actually_qwen=True`；若改为传 `byok`（平台百炼默认时为 `False`），可使内存 `token_budget` 的统计口径与历史 `stream_normal` 主脑分支保持一致。
4. **Phase C2 `intent-rsi` 预筛语料建议**：`backend/services/agent_intent_policy.py` 的 `_META_COMMENT` 含 `"你刚才"` / `"为什么你"`，当用户说不含显式祈使前缀的正常回指请求（如「你刚才说的那个链接是什么，发我看看」）时会命中 `meta_comment` 走纯文本回复。作为 C1 `v1` 确定性防误触基线完全合理，建议纳入 Phase C2 `intent-rsi` `dev/holdout` 评测集进一步调优边界。

---

## 7. 给执行者的二次修改指令（R1 返修清单）

请严格限制在既有 35 文件白名单内的以下 **4 个文件**（严禁触碰任何保护文件或扩充文件白名单，严禁执行 `git commit`/`merge`/`push` 或 `npm install`）：

1. **`backend/services/chat_service.py`**：
   - L334：将 `if ctx.request_mode != "chat" or state.crisis_level is not None:` 改为 `if ctx.request_mode != "chat" or ctx.has_image or state.crisis_level is not None:`；
   - L339：将 `if config and config.get("provider") == "anthropic":` 改为 `if config and config.get("enabled") and config.get("provider") == "anthropic":`。
2. **`backend/services/domestic_agent.py`**：
   - 在 `_stream_domestic_turn` 完成 `mode` 判定及 `if mode == "mirror":` 分流后增加防御性守卫：若 `ctx.has_image` 为真，调用 `release_user_lock()` 并委托 `chat.stream_image(ctx, state)` 流式返回（不进入纯文本盲答循环，不以盲答覆写 `set_message_image_summary`）。
3. **`backend/byok/client.py`**：
   - 在 `open_openai_agent_stream` 的 `else:`（`platform_client is None`）分支中，在 `if provider == "anthropic": raise ValueError("OpenAI agent does not handle Anthropic")` 之后紧接调用 `ensure_available()`；保持 `if platform_client is not None:` 分支不调用 `ensure_available()`。
4. **`backend/tests/test_phase_c1_domestic_agent.py`（及同步更新 `03-report.md` 实测记录）**：
   - 为使用 BYOK 模式（`platform_client=None`）测试 `open_openai_agent_stream` / `stream_domestic_agent` 的夹具或用例补齐离线 `FIONA_BYOK_SECRET`；
   - 在 T3 增加 `FORBIDDEN_ENV`（如 `OPENAI_ORG_ID`）污染或缺失 `FIONA_BYOK_SECRET` 时 `open_openai_agent_stream`（`platform_client=None`）抛 `ByokUnavailableError` 且 `openai.OpenAI` 零构造、而 `platform_client is not None` 照常成功的断言；
   - 在 T5/T7 增加 `FIONA_DOMESTIC_AGENT="1"` 下 `ctx.has_image=True` 的路由与 `POST /chat` 端到端看图（`QWEN_CLIENT` 真实调用 + 平台默认与 `deepseek` BYOK 扣 10 草莓 + 零余额 `byok_unreserved` 拦截图看）断言；
   - 在 T7 更新并显式断言 `byok_config={"enabled": False, "provider": "anthropic"}` 时 `_domestic_agent_enabled` 为 `True`；
   - 顺序复跑 `tests/test_phase_c1_domestic_agent.py`、`FIONA_DOMESTIC_AGENT=1` 下的 `tests/test_chat_vision_model.py` 与 `tests/test_byok_chat.py` 相关用例确认全绿，不得包含 `--no-experimental-strip-types` 硬编码。
