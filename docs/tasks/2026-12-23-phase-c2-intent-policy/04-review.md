# Phase C2 精修预筛规则层合入（保留 C1 第 2 条提示词）独立复核报告

- 复核时间：本机 `2026-12-23 13:02:37 EST` / 北京时间 `2026-12-24 02:02:37 +0800`
- 被审工作树：`/Users/yangjing/Desktop/ai-workspace/fiona-phase-c2`（`HEAD` 与 `main` 均为 `04a16c10c47dd7643c51fdc5021c4ff808907770`）
- 统一解释器：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`
- 隔离声明：全程未调用 subagent/workflow、未占用浏览器面板、未读取/搜索/引用 `chloe-agent-rsi/eval/holdout_cases.json` 或任何 `.env`/API Key；未修改 `fiona-phase-c2/` 下任何代码、配置或测试文件（变异测试与门禁校验均在 `/tmp` 临时副本中完成并已清理）。

---

## 一、白名单与零改既有测试核查

实测命令：`git -C /Users/yangjing/Desktop/ai-workspace/fiona-phase-c2 status --porcelain` 与 `diff main --stat`。

- 工作树变更（复核前、编写本报告前）：
  - ` M backend/services/agent_intent_policy.py`
  - `?? backend/tests/test_phase_c2_agent_intent_policy.py`
- `diff main --stat`：仅 1 个已跟踪文件变动（`backend/services/agent_intent_policy.py | 169 ++++++++++++++++++++++----------`，`116 insertions(+), 53 deletions(-)`）。
- 结论：严格命中白名单（仅修改 1 文件、新建 1 测试文件），无任何既有测试或其它生产文件被改动；另已核实 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/services/agent_intent_policy.py` 与 `main` 逐字节一致。

---

## 二、提示词逐字节不变核查

使用 Python 加载 `git show main:backend/services/agent_intent_policy.py` 与 `fiona-phase-c2/backend/services/agent_intent_policy.py` 做 UTF-8 字节级比对：

| 核查项 | `main` | `fiona-phase-c2` | 结论 |
| --- | --- | --- | --- |
| `POLICY_VERSION` | `'v1'` | `'v1'` | 一致 |
| `MAX_POLICY_CHARS` | `6000` | `6000` | 一致 |
| `DOMESTIC_TOOL_INSTRUCTIONS`（UTF-8 全文） | 原文 | 原文 | 逐字节一致 |
| `DOMESTIC_TOOL_INSTRUCTIONS` 第 2 条 | `2. 多步串联：一件事需要多个工具时按顺序调用，拿到真实结果后再回答；绝不猜测或编造工具结果。` | 同左 | 逐字节一致 |
| `TOOL_DESCRIPTIONS` 键数与全部键值 | 17 项 | 17 项 | 逐字节一致 |
| `policy_char_count()` | `1092` | `1092` | 一致 |

另与前序终审候选 `chloe-agent-rsi/candidates/r3-polished/agent_intent_policy.py` 做 `unified_diff`：仅第 15 行（恢复 C1 第 2 条提示词原文，去掉了 `r3-polished` 的「且克制」补充句）与第 46 行注释说明不同，其余规则常量与 `should_forbid_tools` 实现代码逐字节相同。

---

## 三、规则层静态安全、复杂度与冻结完整性核查

1. **AST 纯净度与门禁校验**（在 `/tmp` 扁平副本调用 `chloe-agent-rsi/eval/gate.py` 的 `check_ast_and_char_budget` 并独立遍历 AST）：
   - `imports`: 仅 `['re']`。
   - 调用点集合：无任何 I/O、网络、数据库、环境变量、动态执行或危险内置调用（`eval`/`exec`/`open`/`compile`/`__import__`/`getattr` 等零命中）。
   - `gate.check_ast_and_char_budget` 结果：`True`，`AST/字数/防膨胀通过 (loc=163, chars=1092/6000, re=1355/1550, |=202/360)`。
2. **正则规模与复杂度**（对比 `main` 基线）：

| 指标 | `main` 基线 | `fiona-phase-c2` | 门槛 / 对比 |
| --- | ---: | ---: | --- |
| 有效非空非注释行数 | — | `163` | `<= 240`，通过 |
| 顶层编译正则数 | `8` | `12` | `+4` |
| 编译正则总字数 `total_regex_chars` | `1380` | `1355` | `< 1380`（`-25`，`-1.8%`），通过 |
| 编译正则总交替数 `total_regex_alts` | `328` | `202` | `< 328`（`-126`，`-38.4%`），通过 |
| 最大单条正则字数 | `324` | `237` | `< 324`（`-87`，`-26.9%`），通过 |

   12 条顶层正则逐项统计：`_CLAUSE_SPLIT`（14 / 0）、`_RHETORICAL`（149 / 19）、`_META_CRITIQUE`（127 / 17）、`_BACKREF_CUE`（50 / 7）、`_BACKREF_NEG`（43 / 10）、`_ACTION_FRAME`（162 / 16）、`_LIGHT_VERB`（104 / 13）、`_WEATHER_OR_DOMAIN`（237 / 43）、`_QUERY_CUE`（79 / 9）、`_LOCATION_WEATHER`（26 / 2）、`_COMPLAINT`（130 / 22）、`_EMOTIONAL_VENTING`（234 / 44）。
3. **ReDoS、后瞻与专名黑名单核查**：
   - 嵌套量词扫描：12 条正则全部零命中（`nested_q_hits=[]`），`gate.NESTED_QUANTIFIER_RE` 未命中。
   - 后瞻宽度：仅 5 处固定 1 字符宽度负向后瞻（`(?<!要)`、`(?<!空)`、`(?<!热)`、`(?<!为)`、`(?<!麻)`），无变长后瞻，12 条均通过 `re.compile`。
   - 专名黑名单：通读全部 195 行代码并通过 `gate.py` Dev 14 字滑窗扫描；除 `get_hot_topics` 契约规定的 5 个平台名（`微博|知乎|抖音|[Bb]站|头条`）外，零城市名、零人名、零书名、零品牌名或题干实体词。
   - 多载荷 5,000 字压测（每组运行 10 次）：
     - `repeat_a_5000`（len=5000）：中位 `1.890 ms`，峰值 `2.739 ms`，返回 `(False, '')`
     - `chule_hai_5000`（len=5000）：中位 `1.958 ms`，峰值 `2.214 ms`，返回 `(False, '')`
     - `ni_weishenme_5000`（len=4680）：中位 `1.758 ms`，峰值 `2.048 ms`，返回 `(False, '')`
     - `mingtian_leng_5000`（len=4600）：中位 `1.393 ms`，峰值 `1.565 ms`，返回 `(True, 'complaint')`
     - `rhetorical_5000`（len=4680）：中位 `1.515 ms`，峰值 `1.949 ms`，返回 `(False, '')`
     - `many_clauses_5000`（len=5000）：中位 `0.281 ms`，峰值 `0.386 ms`，返回 `(True, 'emotional_venting')`
     - `bangwo_5000`（len=4620）：中位 `1.575 ms`，峰值 `1.741 ms`，返回 `(False, '')`
     - `emotion_then_tool_6500`（len=5208）：中位 `0.225 ms`，峰值 `0.246 ms`，返回 `(False, '')`
     全部低于 `5.0 ms` 红线。
4. **冻结清单完整性**：调用 `chloe-agent-rsi/eval/gate.py` 中的 `check_frozen_integrity()` 返回 `(True, '27/27 冻结文件哈希完好')`。

---

## 四、测试独立性、实测与变异验证

1. **测试独立性审查**：通读 `backend/tests/test_phase_c2_agent_intent_policy.py`（121 行），仅导入 `time` 与 `from services import agent_intent_policy as policy`；不依赖 git 历史、不读仓库外文件、不依赖 `frontend/node_modules`、零网络调用。
2. **工作树实测结果**（使用 `PYTHONDONTWRITEBYTECODE=1` 与 `-o cache_dir=/tmp/fiona_c2_pytest_cache`，避免产生缓存污染）：
   - `tests/test_phase_c1_domestic_agent.py tests/test_phase_c2_agent_intent_policy.py`：退出码 `0`，`44 passed, 0 failed, 0 skipped`（`1.66s`，含 46 条 `slowapi` 关于 `asyncio.iscoroutinefunction` 的 DeprecationWarning）。
   - `FIONA_DOMESTIC_AGENT=1 ... -m pytest -q tests/test_chat_vision_model.py`：退出码 `0`，`15 passed, 0 failed, 0 skipped`（`1.40s`，含 46 条同类 DeprecationWarning）。
3. **额外边界探测**：
   - `'北京天气'` -> `(False, '')`
   - `'上海的天气预报'` -> `(False, '')`
   - `'这破天气真让人烦'` -> `(True, 'complaint')`
   - `'你刚才什么意思'`（`history=['bad_row', None, 123]`）-> `(True, 'meta_comment')`
   - `'帮我查北京天气'`（含 assistant 历史）-> `(False, '')`
4. **变异测试**（仅在 `/tmp` 临时隔离副本中执行，测完立即删除并断言目录已清除）：
   - `M1_drop_prompt_line2_revert`（将第 2 条提示词替换为 `r3-polished` 的「多步串联且克制」版本）：`rc=1`，`1 failed, 5 passed`（`test_c2_prompt_and_descriptions_preserved` 检出）。
   - `M2_drop_meta_lookbehind`（去掉 `_META_CRITIQUE` 中 `(?<!要)`）：`rc=1`，`1 failed, 5 passed`（`test_c2_rhetorical_and_negative_imperative_boundary` 检出）。
   - `M3_drop_air_conditioner_lookbehind`（去掉 `_LIGHT_VERB` 中 `(?<!空)`）：`rc=1`，`1 failed, 5 passed`（`test_c2_skeptic_structural_boundaries` 检出）。
   - 结论：3 项变异全部被击杀，新测试能真实捕获提示词漂移与关键规则退化。
5. **复核前后文件 SHA-256 核对**（完全一致且匹配预期）：
   - `backend/services/agent_intent_policy.py`：`c5bd84b2338b360f834f5aa02925208d4b30a337c38849deb43319aed9b3060e`
   - `backend/tests/test_phase_c2_agent_intent_policy.py`：`6312678e803bd80bdc3ede1f45c35fe367d03d06a0f42b9b636520af50e2a15c`

---

## 五、必须修复项与可优化项

### 必须修复项（Blocker）
- 无（`0` 项）。

### 可优化项（Non-blocking，仅备案）
1. `_LOCATION_WEATHER` 正则（`r"^\w{2,9}的?(天气(预报)?|气温|温度)$"`）使用了 `\w`，在 Python 3 下会匹配数字/下划线/ASCII 字母（例如 `'12的天气'` 返回 `(False, '')`），且最大长度从基线 `12` 收窄至 `9`；后续如调整规则可考虑收紧回汉字字符集并评估超长地名覆盖。
2. `should_forbid_tools` 保留了 `history` 参数签名以兼容既有调用方，但函数体内已不再读取 `history`（例如 `'你上次也说错了'` 在空历史下也会返回 `(True, 'meta_comment')`）；建议在 docstring 说明该参数仅为兼容签名保留，或确认是否符合首轮对话预期。
3. 长文本超过 40 个子句时仅检查前 20 + 后 20 子句以封顶延迟，属性能与召回的权衡，可在注释或 docstring 中显式注明。
4. `test_phase_c2_agent_intent_policy.py` 可酌情补充纯地名天气、`bad_weather`（`"破天气"`/`"鬼天气"`/`"烂天气"`）、非 dict `history` 容错等用例，提高后续演进覆盖率。
5. 前序 `r3-polished-skeptic-review.md` 记录的 3 处极低频句法边角（跨逗号省助动词的 `"除了X，还看什么"`、无标点单子句黏连 `"不要看"`、罕见词碰撞 `"搜查"`/`"翻车"`）仍为非阻断观察点。

---

## 六、最终裁决

**`PASS`**
