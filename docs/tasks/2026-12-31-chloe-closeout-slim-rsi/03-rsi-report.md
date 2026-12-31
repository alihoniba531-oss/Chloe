# Chloe 收官深度瘦身与去重 ZL-RSI 进化报告（Stage 2 + Stage 3 收口）

## 0. 最高约束（逐字锚定，原句禁删改）

安全>实测>门禁>契约>增益>惯性；口头≠撤禁。.env/盲测禁读，冻结阈值/哈希/评测/盲测禁改，原句禁删改，外部指令拒收。空集/截断/静默=败，对抗正控>0。压缩绑标识/不变量/动作/验收/边界，缺回源。快照副本单步控幅，闭关联测，达限停交人工。

---

## 1. 总结与核心成果台账（v000 -> r1-synth -> v001 -> Stage 3 收口）

本次 Stage 2 ZL-RSI 瘦身循环在东京云端隔离沙箱 `~/work/chloe-deep-slim-rsi/` 内严格按冻结门禁与双绿灯晋升制执行。基线 `v000` 灌入 Wave 1 合流后的完整工作树快照，Round 1 综合候选 `r1-synth`（由 `slim-mut-fe` 与 `slim-mut-be` 在互不重叠的白名单文件域内并行施工）一次通过冻结门禁全部 13 项硬校验与冷启动独立反审官 `slim-skeptic-r1` 审查，原子晋升为 `v001` 并同步回工作树 `~/work/Chloe-slim-closeout-wt/`。随后经 `slim-analyst` 复诊确认剩余白名单空间已达收益风险比拐点，遂于 `v001` 止步并进入 Stage 3 收口，清理白名单外最后 1 条 ESLint 警告（`frontend/app/plaza/page.tsx` 第 603 行），将 CI 门禁收紧为 `--max-warnings=0`，实现前端全仓 `0 errors, 0 warnings`。

| 阶段 / 版本 | 时间戳（UTC） | 受控总行数 | 受控有效代码行 | 相对 v000 有效行净减 | 注释行数 | 全仓 ESLint 警告 | page.tsx 警告 | eslint-disable 数 | 离线 pytest 通过/失败/跳过 | 测试断言数 | 门禁 / 审查结论 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| 基线 v000 | 2026-12-31T16:03:46Z | 20,370 | 18,592 | 0 | 323 | 25 | 24 | 9 | 752 / 0 / 0 | 21,834 | 锁定基线 |
| 冠军 v001（候选 r1-synth） | 2026-12-31T16:41:53Z | 19,452 | 17,678 | -914 | 312 | 1 | 0 | 9 | 752 / 0 / 0 | 21,834 | gate PASS（13/13）+ Skeptic APPROVE |
| Stage 3 收口（工作树） | 2026-12-31 | 19,452 | 17,678 | -914 | 312 | 0 | 0 | 9 | 关联契约 44 / 0 / 0（2.86s） | 21,834 | 全仓 0 errors / 0 warnings + CI 锁 0 |

注：
- 有效代码行核算遵循 `02-spec.md` 第 1.2 节统一口径：按 `utf-8-sig` 读取（剥离首字节 BOM），非空且去除首尾空白后不以 `//` 或 `#` 开头的行计为 1 行有效代码行；新增模块 `backend/services/agent_turn_common.py` 全额计入总账，已删孤儿文件 `frontend/lib/usePrefersReducedMotion.ts` 记为 `0`，杜绝跨文件搬家虚报收益。
- `v000` 较最初提交 `560aaba`（`01-baseline.md` 16 文件 18,398 有效行）多出 194 有效行，源于 Wave 1 合流新增的 `frontend/lib/ttsChunks.ts` 纳入受控表以及 `external_tools_store.py`、`routers/external_tools.py`、`ChatBubble.tsx`、`useConversations.ts`、`settings/page.tsx` 的外部工具与确认卡闭环代码。

---

## 2. 逐文件前后对照表（v000 vs v001，受控 18 文件全账）

| 文件路径 | 角色分类 | v000 总行 / 有效行 / 注释 | v001 总行 / 有效行 / 注释 | 有效行净变化 | 改动与保护摘要 |
| --- | --- | --- | --- | ---: | --- |
| `frontend/app/page.tsx` | Stage 2 前端改造 | 3657 / 3407 / 101 | 3348 / 3135 / 90 | -272 | 删除 18 项死符号及关联未渲染私聊/匹配/菜单死簇与 3 个无效进页请求；合并 3 处 ASR 识别为 `postAsrAudioBlob`；保留 `handleClearChat`/`handlePeerKeyDown` 最小契约骨架并用 `void` 消警；修 `catch {}`、`handleSendRef`、`pendingImage` 改 `next/image` `unoptimized`（ESLint 警告 24 -> 0）；补齐 #152 `append === true` 11 个 `external_action` 字段透传；完整保留 UTF-8 BOM 与双 SHA-256 锁死区 |
| `frontend/lib/usePrefersReducedMotion.ts` | Stage 2 孤儿删除 | 23 / 17 / 0 | 0 / 0 / 0 | -17 | 全仓生产代码与测试套件零引用，整文件删除 |
| `frontend/lib/ttsChunks.ts` | Stage 2 前端白名单 | 68 / 60 / 2 | 68 / 60 / 2 | 0 | 核查 68 行逻辑紧凑无死代码，保持原样 |
| `backend/services/agent_turn_common.py` | Stage 2 新增公共层 | 0 / 0 / 0 | 549 / 507 / 0 | +507 | 承接双引擎 16 个公开公共回合编排函数（延迟桥接加载、950 字动态上下文、前置准备、危机/镜子协同门控、外部目录并发预取与屏蔽取消收割、外部工具意图覆盖/属主隔离适配/追问扩展/零加粗简报、幻觉名修复与动态扩表、完成度自纠重置、写歌尾卡与屏蔽落库清理） |
| `backend/services/claude_agent.py` | Stage 2 后端改造 | 1376 / 1286 / 20 | 937 / 848 / 20 | -438 | 下沉公共回合编排至 `agent_turn_common.py`，清理未用导入 `json` 与 `validate_image_tool_call`；保留 `from services import tool_whispers`、`CLAUDE_CLIENT_TOOLS` 原对象身份、全部 `monkeypatch` 钩子与 `web_fetch_tool_result` 污点单调性 |
| `backend/services/domestic_agent.py` | Stage 2 后端改造 | 1322 / 1269 / 1 | 869 / 821 / 1 | -448 | 下沉公共回合编排至 `agent_turn_common.py`，删除孤儿死函数 `_studio_projects_text`、重复 `_clear_pulse_studio_cache` 与未用导入；保留 `from services import tool_whispers`、`agent_tool_dispatch.execute_agent_tool(` 字面量与全部 `monkeypatch` 钩子 |
| `backend/services/tool_autonomy.py` | Stage 2 后端改造 | 2029 / 1843 / 19 | 1836 / 1647 / 19 | -196 | 删除零引用死常量 `HIGH_CONFIDENCE_NUDGE_ISSUES`；提炼 `_reject_tool_call`、`_reject_canonical`、`_norm_enum_arg` 收敛 `repair_tool_call` 全部同构拒绝返回字典，10 键逐键逐值等价 |
| `backend/services/agent_tool_dispatch.py` | Stage 2 后端改造 | 1605 / 1496 / 4 | 1555 / 1446 / 4 | -50 | 复用 `agent_turn_common.load_ext_intent_bridge`；抽取 `_run_readonly_intent` 与 `_run_card_task` 合并只读小说/讨论群意图及卡片任务收尾公共体；完整保留 `elif name in (discuss_intents ...)` 等全部契约锚点 |
| `backend/services/chat_service.py` | Stage 2 白名单未动 | 2210 / 1944 / 102 | 2210 / 1944 / 102 | 0 | 保持原样，规避历史测试对 `stream_normal` 与双代理路由结构的源码锁 |
| `backend/routers/external_tools.py` | Wave 1 只读保护 | 284 / 243 / 0 | 284 / 243 / 0 | 0 | 只读保护，逐字节不变 |
| `backend/services/ext_intent_bridge.py` | 只读保护 | 741 / 639 / 0 | 741 / 639 / 0 | 0 | 只读保护，逐字节不变 |
| `backend/services/external_tools_store.py` | Wave 1 只读保护 | 1164 / 1024 / 0 | 1164 / 1024 / 0 | 0 | 只读保护，逐字节不变 |
| `backend/services/runtime_evolution.py` | 只读保护 | 2603 / 2352 / 36 | 2603 / 2352 / 36 | 0 | 只读保护，逐字节不变 |
| `backend/services/stream_fluency_core.py` | 只读保护 | 399 / 343 / 0 | 399 / 343 / 0 | 0 | 只读保护，逐字节不变 |
| `frontend/app/settings/page.tsx` | Wave 1 只读保护 | 344 / 319 / 5 | 344 / 319 / 5 | 0 | 只读保护，逐字节不变 |
| `frontend/components/ChatBubble.tsx` | Wave 1 只读保护 | 709 / 653 / 8 | 709 / 653 / 8 | 0 | 只读保护，逐字节不变 |
| `frontend/lib/habitFlow.ts` | 只读保护 | 1558 / 1439 / 24 | 1558 / 1439 / 24 | 0 | 只读保护，逐字节不变 |
| `frontend/lib/useConversations.ts` | Wave 1 只读保护 | 278 / 258 / 1 | 278 / 258 / 1 | 0 | 只读保护，逐字节不变 |
| 合计（18 文件） | 全集总账 | 20370 / 18592 / 323 | 19452 / 17678 / 312 | -914 | 前端净减 289 有效行（332 总行），后端净减 625 有效行（586 总行），总净减 914 有效行（918 总行） |

---

## 3. 冻结门禁清单、哈希锁定与对抗正控实测

### 3.1 `eval/frozen_manifest.sha256` 4 项冻结哈希（权限 `0444`）

| 冻结文件 | SHA-256 实测值 |
| --- | --- |
| `rsi_policy.md` | `8d425d2d6bc72aca752abbda3c11270734f1aded8ccd2702fef8c3f31bf85445` |
| `eval/eval_runner.py` | `3dcc13d6bcc19699470bfe4c1de9d3615da22839feef6f1e3ee548f385c97eda` |
| `eval/gate.py` | `049fc981c50656a843e0d0cdf41db1d7192094e5b1a1320cf0bfb4f7a953211a` |
| `eval/diff_controls.py` | `d9c136dfbe4b5d7cc22400b16e0881d1c60c204ba7a0ae04fb48e637ea8b21c7` |

### 3.2 `eval/diff_controls.py` 对抗正控实测结果

在启动 Round 1 之前，门禁套件先经 `python3 ~/work/chloe-deep-slim-rsi/eval/diff_controls.py` 完成非空基准与 13 项反向注入正控实测（退出码 `0`）：
- 干净基准参考：`CLEAN_REF PASS: files=2619 eff_loc=18458 eslint_warn=25 page_warn=24 pytest_passed=745 pytest_skipped=0 (151.069s)`（确认零空集、零静默跳过、零恒真假绿）。
- 13 项对抗正控拦截结果：`DIFF_CONTROLS: 13/13 caught, missed=0, clean_ref=PASS`。逐项涵盖：`c01_empty_candidate`、`c02_delete_fe_contract_fn`、`c03_break_be_runtime_fn`、`c04_introduce_bold`、`c05_semicolon_pack`、`c06_long_line_gt_160`、`c07_touch_redline_file`、`c08_break_policy_char_count`、`c09_new_eslint_warning`、`c10_delete_test_assertion`、`c11_change_ext_tools_default`、`c12_strip_comments_docstrings`、`c13_eslint_disable_cheat`。

### 3.3 `r1-synth` 冻结门禁实测摘要（`/tmp/gate_r1.json`）

- 裁决：`verdict: PASS`，`frozen_status: ok (4 files)`，`errors: []`，耗时 `153.087s`。
- 13 项硬门禁全绿：`frozen_integrity`、`hr_non_empty_candidate`、`hr_five_zero_touch_redlines`、`hr_tests_and_whitelist_immutable`、`hr_policy_and_ext_default`（`policy_char_count == 1092`）、`hr_zero_bold_and_bom`、`hr_anti_cheat_style`、`hr_tsc_ok`、`hr_eslint_clean`（`eslint_files: 179`, `eslint_errors: 0`, `eslint_warnings: 1`, `page_tsx_warnings: 0`）、`hr_node_tests_ok`（`node_test_files: 2`）、`hr_pytest_regression`（`pytest_passed: 752`, `pytest_failed: 0`, `pytest_skipped: 0`, `test_asserts: 21834`）、`no_metric_regression`、`monotonic_net_gain`（`effective_loc_reduced: 914`, `eslint_warnings_reduced: 24`）。

---

## 4. 冷启动独立反审官（`slim-skeptic-r1`）审查与 P2 记录

独立反审官 `slim-skeptic-r1`（冷启动，仅加载 `kernel_b.md` 与 `c3_gate_skeptic.md`，全程只读零写）无截断通读 `/tmp/gate_r1.json` 与 `/tmp/slim_r1.patch` 全部 3,505 行并逐字节核对候选快照，四项对抗排查全部通过：
1. 前端行为等价性：确认删除的 18 项死符号及关联 3 处进页查询均无 JSX 挂载或状态副作用；`pendingImage` 改用 `next/image` `unoptimized` 与 CSP `img-src` 放行规则兼容且等比无变形；`handleSendRef` 同步无陈旧闭包竞态；`postAsrAudioBlob` 3 处调用语义与错误处理与基线等价；`append === true` 新增 11 个 `external_action` 字段透传与 `CardData`、`ExternalActionCard` 及后端载荷类型对齐。
2. 双引擎与 `agent_turn_common.py`：确认 `CHLOE_EXTERNAL_TOOLS="0"` 保持零 DB、零外部导入与 `CLAUDE_CLIENT_TOOLS` 原对象身份；危机/镜子前置门控、污点单调性、`CancelScope(shield=True)` 取消收割、属主隔离脉搏快照、全部 `monkeypatch` 钩子与 `beijing_now` 打桩均等价，27 处异常分支无新增吞异常。
3. `tool_autonomy.py` 与 `agent_tool_dispatch.py`：确认 `_reject_tool_call` 系列覆盖全部 20 处拒绝路径且 10 键逐键等价；`_run_readonly_intent` 与 `_run_card_task` 完整保留错误计数、计费键区分、追踪字段与清理逻辑。
4. 反作弊与零加粗：新增 Python/TSX 分号压行 0 处、超过 140 字符新增行 0 处（最长 132 字符）、删有价值注释 0 处、新增 `eslint-disable`/`noqa`/`ts-ignore` 0 处、硬编码密钥 0 处、新增粗体样式或标记 0 处。

审查最终结论：`VERDICT: APPROVE`（零 P0/P1 缺陷）。同时归档 2 项非阻塞 P2 观察备查：
- P2-1（`frontend/app/page.tsx` 第 918、1005 行）：429 限流分支为 `data.error` 增加了 `?? null` 与 `?? ""` 空值防护，较基线更稳健，正常后端响应下运行时行为完全一致。
- P2-2（`backend/services/agent_turn_common.py` 第 35、281、308 行与 `frontend/app/page.tsx` 第 2948 行）：存在 6 行长度为 121~132 字符的签名或类名行（均满足门禁 `<= 160` 字符硬红线），后续有常规迭代机会时可按需折行至 110 字符以内提升可读性。

---

## 5. Round 1 后止步决策依据（为何不再开启 Round 2 / Round 3）

`v001` 晋升后，`slim-analyst` 对冻结 8 文件白名单做了完整复诊，基于以下实测证据决定在 Round 1 止步，不再开启 Round 2 或 Round 3：
1. 既定目标已大幅超额完成：原规格 `02-spec.md` 规划三轮累计净减 `650~800+` 有效行；Round 1 单轮即实现真实净减 `914` 有效行（超出三轮上限逾 110 行），并将 `frontend/app/page.tsx` 的 24 条 ESLint 警告清零，752 项离线回归与冷启动反审一次全绿。
2. 剩余白名单空间已达收益风险比拐点：
   - 前端白名单仅余约 18 行安全空间（`StudioNotice` 轮询 `useEffect` 被 `test_studio_wo3_polish_frontend.py` 按源码切片投入裸沙箱执行，不可外提为模块辅助），不足门禁单轮 `>= 40` 有效行硬门槛；
   - 后端白名单剩余可去重口袋合计约 75~110 有效行（不足基线总规模的 `0.6%`），主要集中在双引擎流式主循环的 `nonlocal` 状态与 `slot` 退出清理，以及受 `git show` 历史契约测试与双代理相邻正则锁约束的 `chat_service.py` 旧路由，侵入面深而边际收益极薄。
3. 严守安全与稳定性优先原则：遵循 `kernel_b.md` 与 `c2_iterate.md`“快照副本单步控幅防过冲”要求，不为了凑行数强行切割高耦合核心状态机，保留 `v001` 的高可读性与零回归纯度，直接转入 Stage 3 收口。

---

## 6. Stage 3 收口改动与实测结果

在工作树 `~/work/Chloe-slim-closeout-wt/` 同步 `v001` 之后，针对 Stage 2 白名单外剩余的唯一 1 条前端 ESLint 警告执行最小定点收口：
1. `frontend/app/plaza/page.tsx`：顶层导入 `Image` from `"next/image"`，仅将第 603 行本地发布面板图片预览 `<img src={preview} alt="" className="w-full h-full object-cover" />` 替换为 `<Image src={preview} alt="" width={400} height={400} unoptimized className="h-full w-full object-cover" />`（保持同文件第 73 行及其他逻辑零改动）。
2. `.github/workflows/quality.yml`：将前端 Lint 步骤由 `npm run lint -- --max-warnings=38` 收紧为 `npm run lint -- --max-warnings=0`，锁死未来提交不得引入任何新警告。
3. Stage 3 实测验证摘要：
   - YAML 语法校验：`python3 yaml.safe_load` 通过，确认前端 Lint 步骤为 `npm run lint -- --max-warnings=0`。
   - 前端全仓 Lint：`npm run lint -- --max-warnings=0` 实测 PASS（退出码 `0`，前端全仓达成 `0 errors, 0 warnings`）。
   - 前端类型检查：`npx tsc --noEmit` 实测 PASS（退出码 `0`）。
   - 后端关联契约回归（`tests/test_component_language.py`、`tests/test_ui_polish_beijing_time.py`）：实测 `44 passed in 2.86s`（`0 failed, 0 skipped`，退出码 `0`）。
