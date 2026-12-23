# 04-review-r2 · Phase C1（全国产默认 + 保留海外接口 + 国产原生多步工具引擎 + RSI 策略层分离）第二轮（R2）独立复核报告

- **最终结论**：`PASS`（R1 列出的 **3 项必须修复的阻塞缺陷已全部按最小外科边界修复到位**，无任何越界改动或既有断言弱化，4/4 项新增变异测试全部以 `rc=1` 精准击杀，全量后端回归 **`9099 passed, 0 failed, 0 skipped`**）
- **复核时间**：本机美东 `2026-12-23 06:45 EST (-0500)` / 北京时间 `2026-12-23 19:45 CST (+0800)`
- **隔离复核工作树**：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-c1-review`（detached `HEAD` @ `0bc9fe43b341fb027c6e39ed4e5df03489c1757f`）
- **权威规格与复核依据**：
  - `docs/tasks/2026-12-23-phase-c1-domestic-agent/02-spec.md`（含 §9 v1.1 修订记录）
  - `docs/tasks/lessons.md`
  - `.review/04-review-r1.md`（R1 3 项必须修复项基准）
  - `.review/c1-r2.patch`
- **Python 解释器**：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`
- **独立复核边界声明**：本轮遵循 `claude-codex-workflow` §6 第二轮复核纪律，严格限定核验 R1 报告列出的 3 项必须修复项及是否引入回归副作用；全程由全新上下文单代理独立完成，未采信 `03-report.md` 自报结论；未调用任何子代理、`workflow` 或浏览器工具；未读写主仓库 `Fiona` 或真实开发工作树 `fiona-phase-c1`；未读取或打印任何 `.env*` 与真实密钥；未执行 `git commit`/`merge`/`push`/`stash` 或 `npm install`；全部测试命令均严格顺序执行且不接吞退出码管道；4 项变异测试均在 `/tmp` APFS 克隆隔离副本（`cp -cR`）中完成并已彻底销毁。

---

## 1. 前后快照、白名单与零越界校验表（排除 `.review/` 与 `04-review-r2.md`）

| 校验项 | 派单锚点基准 | 复核开始实测值 | 复核结束实测值（落盘 `04-review-r2.md` 后） | 一致性判定 |
| --- | --- | --- | --- | --- |
| `HEAD` 提交 | `0bc9fe43b341fb027c6e39ed4e5df03489c1757f` | `0bc9fe43b341fb027c6e39ed4e5df03489c1757f` | `0bc9fe43b341fb027c6e39ed4e5df03489c1757f` | 完全一致 |
| 待审文件数 `FILES` | `35` | `35`（31 `M` + 4 `??`，精确匹配 `02-spec.md` §5 + §9 v1.1 白名单，`EXTRA=set(), MISSING=set()`） | `35`（31 `M` + 4 `??`） | 完全一致 |
| `PATCH_SHA256`（`.review/c1-r2.patch` 与 `git diff HEAD`） | `66f16ef8e82f2bf86abd155149e1076b25d69928b03c024b4994d15a039163d9` | `66f16ef8e82f2bf86abd155149e1076b25d69928b03c024b4994d15a039163d9`（`PATCH_EQ_GIT_DIFF=True`） | `66f16ef8e82f2bf86abd155149e1076b25d69928b03c024b4994d15a039163d9`（`PATCH_EQ_GIT_DIFF=True`） | 逐字节一致 |
| `MANIFEST_SHA256`（35 文件 `path\tsha256\n` 排序 SHA-256） | `ac4925ea54d19ccb2e0c6418f5bba6b1bb0c628f387ce60f4096e8dec90f9b27` | `ac4925ea54d19ccb2e0c6418f5bba6b1bb0c628f387ce60f4096e8dec90f9b27` | `ac4925ea54d19ccb2e0c6418f5bba6b1bb0c628f387ce60f4096e8dec90f9b27` | 逐字节一致 |
| §4.1 保护文件与未授权测试 `0 diff` | 0 diff | 84 个显式保护文件 + 313 个未授权测试文件均存在非空，`git diff HEAD` 长度均为 `0`（`UNAUTHORIZED_TESTS=[]`） | `0` | 严格零越界 |
| 静态门禁（Node 参数、7 前端文件零粗体、`48` 列、`93` 路由） | 0 命中 / 48 / 93 | `test_phase_c1_domestic_agent.py`（1897 行）`--no-experimental-strip-types` `0` 命中；7 前端文件（1440 行）粗体 `0` 命中；`studio_jobs` `48` 列；`/studio` `93` 条路由 | 无变化 | 全部通过 |
| `/tmp/fiona-c1-r2-mut.*` 临时副本残留 | 无残留 | 不存在 | 已销毁，不存在（`TMP_CLEAN=True`） | 干净无残留 |

> 注：覆盖全部 35 个文件（含 31 个已跟踪修改文件与 4 个未跟踪新文件全量字节）的 `MANIFEST_SHA256` 以及已跟踪补丁 `PATCH_SHA256` 均与派单锚点逐位吻合，并在复核开始与结束时保持零字节变化（派单中的 `DIFF_BUNDLE_SHA256=be396838...` 仅为主控拼接未跟踪文件分隔头时的外部文本封装摘要，文件级内容已由 `MANIFEST_SHA256` 100% 锁定）。

---

## 2. R1 三项必须修复项逐项核销表

| R1 编号 | 问题摘要 | 源码修改逐行核查 | 新增/更新测试与区分力核查 | 回归与副作用检查 | 核销结论 |
| --- | --- | --- | --- | --- | --- |
| **#1** | `FIONA_DOMESTIC_AGENT=1` 下 `ctx.has_image=True` 误入 `stream_domestic_agent` 丢图盲答、污染 `image_summary` 且国产 BYOK 平台看图漏扣草莓 | 1. `backend/services/chat_service.py:334`：已改为 `if ctx.request_mode != "chat" or ctx.has_image or state.crisis_level is not None: return False`（与 L293 `_image_tool_enabled` 对齐）；前序 L1985 `_claude_agent_enabled` 未排斥 `has_image`，启用态 `anthropic` 仍直接看图。<br>2. `backend/services/domestic_agent.py:483-488`：在 `if mode == "mirror":` 之后紧接 `if ctx.has_image:`，先调用 `release_user_lock()` 释放 `_BYOK_USERS` 锁，再以 `aclosing(chat.stream_image(ctx, state))` 流式委托平台看图并 `return`，不进入纯文本工具循环，亦不触发 `domestic_agent` 自身的 `set_message_image_summary` 盲答写入。 | 1. `test_t7_routing_mutual_exclusion_and_conditions`（L1550-1554）：显式断言 `has_image=True` 时 `_domestic_agent_enabled` 为 `False`，且启用态 `anthropic` 下 `_claude_agent_enabled` 仍为 `True`。<br>2. `test_t5_has_image_direct_domestic_stream_releases_lock_and_delegates_to_stream_image`（L1275-1303）：直接调用 `stream_domestic_agent` 验证调用 `stream_image` 时 `_BYOK_USERS` 已清空释放、`open_openai_agent_stream` 零调用、`saves == []`。<br>3. `test_t7_has_image_chat_e2e_calls_vision_and_bills_under_domestic_default`（L1619-1709）：在 `FIONA_DOMESTIC_AGENT="1"` 下走真实 `POST /chat`，验证平台默认用户与启用态 `deepseek` BYOK 用户发图均真实调用 `QWEN_CLIENT`（`model="qwen3-vl-c1-test"`）且余额从 `10` 扣至 `0`；零余额 `deepseek` BYOK 用户（`byok_unreserved`）返回草莓不足错误且 `QWEN_CLIENT` 与 `open_openai_agent_stream` 均零调用。 | `FIONA_DOMESTIC_AGENT=1` 下实跑 `test_chat_vision_model.py`（R1 为 `7 failed`）现为 `15 passed, 0 failed`；`test_byok_chat.py -k "vision or image"` 为 `25 passed, 0 failed`；变异 `M8a`/`M8b` 均 `rc=1` 击杀。无任何回归。 | **已核销** |
| **#2** | 停用态 `anthropic` 配置（`enabled=False`）被 `_domestic_agent_enabled` 误拦，违背 `02-spec.md` §3.2 / §5 Agent B.4 | `backend/services/chat_service.py:339`：已由 `if config and config.get("provider") == "anthropic":` 修正为 `if config and config.get("enabled") and config.get("provider") == "anthropic": return False`。停用态 `anthropic` 用户无 `byok_error` 时正常进入 `stream_domestic_agent`，且 `domestic_agent.py:376` `byok` 为 `False`，严格使用平台默认百炼气源；而当 `FIONA_CLAUDE_AGENT="0"` + 启用态 `anthropic` 时，L339 仍返回 `False`，不会把启用态 Claude BYOK 串入国产引擎。 | `test_t7_routing_mutual_exclusion_and_conditions`（L1515-1550）：保持 6×3×3×2×2 全排列互斥矩阵不弱化，在 L1544-1550 显式断言 `byok_config={"enabled": False, "provider": "anthropic"}` 时 `_claude_agent_enabled is False` 且 `_domestic_agent_enabled is True`，并显式断言 `FIONA_CLAUDE_AGENT="0"` + `{"enabled": True, "provider": "anthropic"}` 时两者均为 `False`。 | 变异 `M9`（去掉 `config.get("enabled")`）实测以 `rc=1` 被 L1546 立即击杀；未影响 `byok_error` / `byok_unreserved` 阻断语义。 | **已核销** |
| **#3** | `byok/client.py:open_openai_agent_stream` 的 BYOK 分支（`platform_client is None`）漏调 `ensure_available()`，绕过 `FORBIDDEN_ENV` 环境污染阻断 | `backend/byok/client.py:518-523`：在 `else:`（`platform_client is None`）分支中保留 `if provider == "anthropic": raise ValueError("OpenAI agent does not handle Anthropic")`，紧接在第 522 行调用 `ensure_available()`；`if platform_client is not None:` 分支保持不调用 `ensure_available()`，确保平台默认气源零 `FIONA_BYOK_SECRET` 依赖。 | `test_t3_openai_agent_stream_byok_requires_available_config_and_platform_skips`（L792-834）：将 `openai.OpenAI` 替换为调用即失败的 `forbidden_constructor`，分别验证 ① 缺失 `FIONA_BYOK_SECRET`、② 存在合法 `FIONA_BYOK_SECRET` 但注入 `OPENAI_ORG_ID="org-forbidden"`（`FORBIDDEN_ENV`）时调用 `open_openai_agent_stream`（`platform_client=None`）均必抛 `ByokUnavailableError` 且 `constructed == []`（0 次构造）；③ 无 `FIONA_BYOK_SECRET` 且将 `ensure_available` 打桩为调用即抛错时，`platform_client` 模式照常流式返回 `"好"`。同时 `offline` autouse 夹具（L102-104）默认清理 `FIONA_BYOK_SECRET` 与 `FORBIDDEN_ENV`，杜绝测试间环境变量串扰。 | `test_byok_client.py` `130 passed, 0 failed`；变异 `M10`（去掉 `ensure_available()`）实测直击 `forbidden_constructor` 以 `rc=1` 击杀。无任何回归。 | **已核销** |

---

## 3. 顺序实测命令与退出码证据表（全部严格顺序执行）

| 序号 | 验证项 | 独立实测命令（均不接吞退出码管道） | 真实退出码 | 实测结果与耗时 | 判定 |
| --- | --- | --- | --- | --- | --- |
| 1 | 快照哈希、35 文件白名单、保护文件 `0 diff` 与静态门禁 | Python 校验 `git status --porcelain -uall`、`git diff HEAD`、84 个显式保护文件 + 313 个未授权测试文件、禁用 Node 参数、7 个前端文件粗体正则、`studio_jobs` 列数、`/studio` 路由数 | `rc=0` | `FILES=35`；`PATCH_EQ_GIT_DIFF=True`；`PROTECTED_DIFF_LEN=0`；`UNTOUCHED_DIFF_LEN=0`；`STRIP_TYPES_HITS=0`；`BOLD_HITS=0`；`48` 列 / `93` 路由 | 通过 |
| 2 | C1 专题全集（默认 Node 环境） | `.../python -m pytest -rs -q tests/test_phase_c1_domestic_agent.py` | `rc=0` | **`38 passed`**, 0 failed, 0 skipped（1.79s） | 通过 |
| 3 | C1 专题全集（模拟 Node 20 CI 环境） | `NODE_OPTIONS=--no-experimental-strip-types .../python -m pytest -rs -q tests/test_phase_c1_domestic_agent.py` | `rc=0` | **`38 passed`**, 0 failed, 0 skipped（1.46s） | 通过 |
| 4 | 生产默认 `FIONA_DOMESTIC_AGENT=1` 下平台看图回归 | `FIONA_DOMESTIC_AGENT=1 .../python -m pytest -rs -q tests/test_chat_vision_model.py` | `rc=0` | **`15 passed`**, 0 failed, 0 skipped（1.33s；R1 失败的 7 个 `/chat` 看图用例全部转绿） | 通过 |
| 5 | BYOK 客户端安全与传输层契约 | `.../python -m pytest -rs -q tests/test_byok_client.py` | `rc=0` | **`130 passed`**, 0 failed, 0 skipped（31.80s） | 通过 |
| 6 | BYOK 主对话集成回归（默认 + `FIONA_DOMESTIC_AGENT=1` 看图子集） | `.../python -m pytest -rs -q tests/test_byok_chat.py` 及 `FIONA_DOMESTIC_AGENT=1 .../python -m pytest -rs -q tests/test_byok_chat.py -k "vision or image"` | `rc=0` | 默认 **`104 passed`**, 0 failed, 0 skipped（8.12s）；`FIONA_DOMESTIC_AGENT=1` 下看图/生图相关 **`25 passed`**, 0 failed, 0 skipped（2.62s） | 通过 |
| 7 | 后端全量回归 + 全仓字节码编译 | `.../python -m pytest -n auto --dist worksteal -rs -q` → `.../python -m compileall -q .` | `rc=0` | **`9099 passed`**, 0 failed, 0 skipped（101.42s）；`compileall` 零错误（`RC_COMPILE=0`） | 通过 |

---

## 4. R2 四项变异测试结果表（`/tmp` APFS 隔离副本独立复跑，测后已销毁）

在 `/tmp/fiona-c1-r2-mut.*/repo`（`cp -cR` 克隆副本）中先确认未变异基线 `38 passed (rc=0)`，每项变异均先校验 `original.count(old) == 1` 且 `compile()` 无语法错误，再单跑 `pytest -q --tb=short tests/test_phase_c1_domestic_agent.py`：

| 变异编号 | 目标文件 | 变异操作 | 真实退出码 | 实测失败用例与击杀断言摘要 | 判定 |
| --- | --- | --- | --- | --- | --- |
| `M8a` | `backend/services/chat_service.py` | 去掉 L334 `_domestic_agent_enabled` 中的 `or ctx.has_image` | `rc=1` | `1 failed, 37 passed`：`test_t7_routing_mutual_exclusion_and_conditions` 捕获 `has_image=True` 时 `_domestic_agent_enabled` 误返 `True`（`AssertionError: assert True is False`） | **已击杀** |
| `M8b` | `backend/services/domestic_agent.py` | 禁用 L483 `if ctx.has_image:` 防御性释放锁并委托 `stream_image` 分支 | `rc=1` | `1 failed, 37 passed`：`test_t5_has_image_direct_domestic_stream_releases_lock_and_delegates_to_stream_image` 中 `spy_open` 拦截非法穿透并触发返回事件断言失败 | **已击杀** |
| `M9` | `backend/services/chat_service.py` | 去掉 L339 的 `and config.get("enabled")` | `rc=1` | `1 failed, 37 passed`：`test_t7_routing_mutual_exclusion_and_conditions` 捕获 `{"enabled": False, "provider": "anthropic"}` 时 `_domestic_agent_enabled` 误返 `False`（`AssertionError: assert False is True`） | **已击杀** |
| `M10` | `backend/byok/client.py` | 去掉 L522 `open_openai_agent_stream` BYOK 分支中的 `ensure_available()` | `rc=1` | `1 failed, 37 passed`：`test_t3_openai_agent_stream_byok_requires_available_config_and_platform_skips` 直击 `AssertionError: OpenAI client must not be constructed when BYOK is unavailable` | **已击杀** |

---

## 5. 非阻塞可优化项（不阻塞本轮 `PASS`）

1. **直接调用 `stream_domestic_agent` 兜底分支的 `detect_mode` 与提示词顺序（微调可选）**：正常 `/chat` 请求因 `chat_service.py:334` 已排除 `ctx.has_image` 而走原生 `detect_mode` → `mirror` / `stream_image` 链路，不受影响；仅当外部直接调用 `domestic_agent.stream_domestic_agent` 且 `ctx.has_image=True` 时，`domestic_agent.py:438,459` 会跳过 `detect_mode` 固定 `mode="friend"` 并在委托 `stream_image` 前将 `DOMESTIC_TOOL_INSTRUCTIONS` 拼入 `state.sys_prompt_final`。后续若需要在直接调用入口也支持镜子模式带图回复，可将 `ctx.has_image` 兜底提前或保留 `detect_mode`。
2. **延续 R1 的后续阶段备忘（均非缺陷）**：
   - 正式跑批量漫剧拆镜/交叉审核出账前，结合阿里云百炼账单核对一次 `studio/pricing.py` 中 `"qwen4-max"` 的暂估单价；
   - Phase C2 建立 `intent-rsi` 评测集时，可将含 `"你刚才"` / `"为什么你"` 但实际带明确后续工具祈使的回指句纳入 `dev/holdout` 语料调优，并可按需为 `stream.agent_tool_invalid` 补充 `trace` 统计字段。
