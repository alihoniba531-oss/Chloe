# Phase 2 · Chloe UI Batch 1 第 2 轮独立复核报告（04-review-r2.md）

> **复核时间**：本机 `2026-12-24 13:53 EST` / 北京时间 `2026-12-25 02:53 CST`
> **复核基线**：`7283af3eb1b0e6d48117ad528f4fb0f8fb297ac5`
> **复核副本**：`/Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-chloe-ui-batch1-r2`（分离副本；真实工作区与 worktree 零改动）
> **复核范围**：严格执行第 2 轮规则，**仅核验第 1 轮 `04-review.md` §4 列出的 3 项必须修复项**，不新增主观问题。所有结论均基于亲读源码、快照哈希核对、独立复跑及 `/tmp` 隔离变异实验的一手证据；执行者返修报告仅作线索、未作为结论依据。

---

## 1. 复核结论

**VERDICT: APPROVE**

**结论说明**：
- R1 vs R2 快照哈希证实：**14 个修改前端文件（diff SHA-256）、2 个新增前端文件及 `02-spec.md` 与第 1 轮逐字节一致**，仅 `backend/tests/test_ui_batch1_rsi.py` 发生变更。
- 第 1 轮 `04-review.md` §4 的 **3 项必须修复项全部修好且经实测拦截有效**：6 处独立 `/tmp` 变异实验（`M4`、`M4b`、`M7`、`M7b`、`M7c`、`M8`）全部返回 `RC=1` 并命中对应的语义断言行，无逃逸假绿；项目 venv 全量单测 `19 passed`（`RC=0`），排除 `frontend/node_modules` 的临时副本 `14 passed, 5 skipped`（`RC=0`，Node 用例优雅跳过）。
- 本轮无剩余必须修复项，可以进入用户拍板与合入流程。

---

## 2. 逐项核验表

### 2.1 R1 vs R2 快照哈希与工作区卫生

| 核验项 | 命令 / 核对方式 | R1 SHA-256 | R2 SHA-256 / 实测结果 | 结论 |
| --- | --- | --- | --- | --- |
| 14 个修改前端文件 `git diff` | `git -C <review> diff \| shasum -a 256` | `047232add39a36dc82d5a499da011a55e0b952874b7337f98f2b0ed047b33a03` | `047232add39a36dc82d5a499da011a55e0b952874b7337f98f2b0ed047b33a03`（一致） | 通过 |
| `frontend/lib/useStrawberryBalance.ts` | `shasum -a 256` | `a3e6ee504329ed5536d4eac3a31d5f3678ab416dd7fb0a19564bbf938518642e` | `a3e6ee504329ed5536d4eac3a31d5f3678ab416dd7fb0a19564bbf938518642e`（一致） | 通过 |
| `frontend/components/ChatMobileNav.tsx` | `shasum -a 256` | `5d62236bf5a728e1ce01454cdeab77a67d295f0793b0c408e0310e79ddc7229e` | `5d62236bf5a728e1ce01454cdeab77a67d295f0793b0c408e0310e79ddc7229e`（一致） | 通过 |
| `docs/tasks/2026-12-24-chloe-ui-batch1/02-spec.md` | `shasum -a 256` | `c7816a242f865d9cd78789463115fdc7b6af1c45f821f2b6501ddd554de431e8` | `c7816a242f865d9cd78789463115fdc7b6af1c45f821f2b6501ddd554de431e8`（一致） | 通过 |
| `backend/tests/test_ui_batch1_rsi.py` | `shasum -a 256` | `5c81b00269f73d609eb21f140e95d20ac0cad2420d53a3df939bbb70319f0d7a` | `50ee289679ed8bad3bd0ee8d6f4848dbb5dcfb6551fef338707442709d9dbdec`（唯一变更） | 通过 |
| `git status --porcelain=v1` / `diff --check` / `page.tsx` BOM | Git 命令 & `head -c 3 \| xxd -p` | — | 仅 14 修改 + 3 新增（含本测试）+ `docs/tasks/2026-12-24-chloe-ui-batch1/`；`DIFF_CHECK_OK`；前 3 字节 `efbbbf` | 通过 |

### 2.2 第 1 轮 3 项必须修复项源码审读

| R1 编号 | 修复内容与源码位置 | 严谨性核查 | 结论 |
| --- | --- | --- | --- |
| §4.1（`M4` 温度区间假绿） | `backend/tests/test_ui_batch1_rsi.py:621-626`：`check_weather_card_html` 改为分别精确断言 `html.count('class="temp-dash"') == 1` 与 `'class="temp-dash temp-dash-sm"' in html`；行 `641-642` 自检改用 `source.replace("temp-dash", "temp-gap", 1)` 与 `source.replace("temp-dash-sm", "temp-gap-sm", 1)` 单点替换。 | 已核对 `ChatBubble.tsx:185` 为主温区 `className="temp-dash"`，行 `212` 为次温区 `className="temp-dash temp-dash-sm"`。主/次温区彼此独立，任一退化均无法被另一处掩盖。 | 通过 |
| §4.2（多行 `container-type` / `@container` 禁用） | `backend/tests/test_ui_batch1_rsi.py:205-212`：`check_globals_css_contract` 移除 CSS 注释得 `css_semantic`，对 `new_block` 与全量 `globals.css` 均执行大小写不敏感正则 `r"\bcontainer-type\s*:"` 与 `r"@container\b"` 禁用检查；行 `359-387` 新增 `test_globals_css_selfcheck_rejects_container_query_regressions`（覆盖块内多行 `.chat-header`、块外 `[data-chat-panel]` 及多行 `@container`）；行 `913-916` 在 `check_page_contract` 补充 `@container` 与 `container-type` 断言，行 `974-980` 构造多行 `<style>` 坏副本。 | 语义级检测不再依赖单行压缩正则；多行缩进、块内/块外及大小写变体均会被拦截。 | 通过 |
| §4.3（`chat-toast` 嵌套与拆分合并变异） | `backend/tests/test_ui_batch1_rsi.py:110-121` 新增 `div_element_end(source, start)` 按 `<div\b\|</div>` 深度配对；行 `903-910` 断言 `panel_start < panel_marker < toast_at < panel_end < nav_start`；行 `952-963` 新增 `toast_outside_panel` 坏副本；行 `964-973` 与 `984-985` 将原合并变异拆为独立 `restored_left_material` 与 `removed_desk_edge` 两条坏副本。 | 已在真实 `page.tsx` 上核验 `div_element_end`：`data-chat-panel` 内自闭合 `<div ... />` 数量为 `0`，准确定位起于行 `2608`（`<div className="relative z-[1] flex-1 min-w-0" data-chat-panel ...>`）、止于行 `2894` 真实闭合 `</div>`（紧邻行 `2895` `<DeskDock` 之前），`toast_at` 位于行 `2893`、`nav_start` 位于行 `3140`。 | 通过 |

### 2.3 独立复跑验证

| 命令 | 退出码 | 输出摘要 | 结论 |
| --- | --- | --- | --- |
| `REVIEW/backend` 下 venv `/Users/yangjing/Desktop/ai-workspace/Chloe/backend/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_ui_batch1_rsi.py` | `0` | `19 passed in 1.89s`（`PYTEST_RC=0`） | 通过 |
| `rsync -a --exclude='frontend/node_modules' --exclude='.git'` 临时副本跑 `tests/test_ui_batch1_rsi.py`（已确认 `frontend/node_modules: No such file or directory`） | `0` | `14 passed, 5 skipped in 0.10s`（`NONODE_RC=0`，0 failed，Node 用例优雅跳过；临时副本已清理） | 通过 |

### 2.4 `/tmp` 隔离变异实验（全部测完即删，已确认 `/tmp/chloe-r2-*` 无残留）

| 编号 | 变异内容（均基于分离 `/tmp` 副本） | 退出码 | 结果 | 精确报错断言行与摘录 |
| --- | --- | --- | --- | --- |
| `M4` | 仅将主温区 `ChatBubble.tsx` 的 `className="temp-dash"` 改为 `className="temp-gap"` | `1` | `2 failed, 17 passed in 1.28s` | `tests/test_ui_batch1_rsi.py:621: AssertionError` — `assert html.count('class="temp-dash"') == 1`（实得 `0 == 1`，`main temperature must keep exactly one standalone temp-dash class`） |
| `M4b` | 仅将次温区 `ChatBubble.tsx` 的 `className="temp-dash temp-dash-sm"` 改为 `className="temp-dash temp-gap-sm"` | `1` | `2 failed, 17 passed in 1.28s` | `tests/test_ui_batch1_rsi.py:624: AssertionError` — `assert 'class="temp-dash temp-dash-sm"' in html`（`forecast temperatures must keep class="temp-dash temp-dash-sm"`） |
| `M7` | 在 `globals.css` 末尾追加多行缩进 `.chat-header {\n  container-type: inline-size;\n}` | `1` | `4 failed, 15 passed in 1.89s` | `tests/test_ui_batch1_rsi.py:207: AssertionError` — `assert not re.search(r"\bcontainer-type\s*:", region, flags=re.I)`（`globals.css must not declare container-type`） |
| `M7b`（补测） | 在 `globals.css` 末尾追加多行 `@container (min-width: 1px) {\n  .chat-header {\n    display: block;\n  }\n}` | `1` | `4 failed, 15 passed in 1.94s` | `tests/test_ui_batch1_rsi.py:210: AssertionError` — `assert not re.search(r"@container\b", region, flags=re.I)`（`globals.css must not use @container queries`） |
| `M7c`（补测） | 保留 `page.tsx` BOM，追加多行 `<style>` 含 `container-type: inline-size;` | `1` | `2 failed, 17 passed in 1.94s` | `tests/test_ui_batch1_rsi.py:914: AssertionError` — `assert "container-type" not in source`（`must not add container-type to chat-header/data-chat-panel`） |
| `M8` | 保留 `page.tsx` BOM，将 `chat-toast` 移至 `data-chat-panel` 真实闭合 `</div>` 之后、`<ChatMobileNav` 之前 | `1` | `2 failed, 17 passed in 1.90s` | `tests/test_ui_batch1_rsi.py:908: AssertionError` — `assert panel_start < panel_marker < toast_at < panel_end < nav_start`（`assert 155246 < 142016`，`className="chat-toast" must stay inside the data-chat-panel element`） |

---

## 3. 必须修复项（仅限 R1 未修好者）

**无。** 第 1 轮 `04-review.md` §4 列出的 3 项必须修复项均已完整修复并经独立变异验证确认有效。
