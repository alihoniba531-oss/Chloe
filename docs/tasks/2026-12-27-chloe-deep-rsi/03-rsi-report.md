# Chloe Deep RSI v3 演化聚合报告（03-rsi-report）

日期：`2026-12-27`  
基线提交：`origin/main @ 7d77016`  
说明：本报告仅记录钟吕 RSI 冻结评测框架的聚合得分、硬红线状态与通用工程结论；**不含任何 holdout 题目原文或样本细节**。

## 1. 聚合台账（`v000 → r1 → v002 → r3`）

| 轮次 | 候选 | 门禁结果 | Dev | Holdout | Composite | vs 冠军 | Gen Gap (`dev - ho`) | 硬红线 | Dev 通过 | Holdout 通过 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | `champion/v000` | `BASELINE` | `0.6270` | `0.6471` | `0.6371` | `+0.0000` | `-0.0201` | `4/11` | `30/72` | `31/72` |
| 1 | `r1-synth` | `NO-GO`（未晋升） | `0.9563` | `0.9107` | `0.9335` | `+0.2964` vs `v000` | `+0.0456` | `10/11` | — | — |
| 2 | `r2-synth` | **`PROMOTE:v002`（正式冠军）** | `1.0000` | `0.9680` | `0.9840` | **`+0.3469`** | `+0.0320` | **`11/11`** | `72/72` | `68/72` |
| 3 | `r3-synth` | `REJECT`（未晋升，`insufficient_gain:+0.0000<+0.02`） | `1.0000` | `0.9680` | `0.9840` | `+0.0000` | `+0.0320` | `11/11` | `72/72` | `68/72` |

> **正式冠军结论**：遵守冻结门禁规则（晋升需 `composite` 增益 `>= +0.02` 且无回归），**`r3-synth` 因增益 `+0.0000 < +0.02` 未获晋升**；最终正式冠军为 **`champion/v002`**（`dev=1.0000`, `holdout=0.9680`, `composite=0.9840`, `11/11` 硬红线双侧 PASS）。

## 2. 分维度得分演进（Dev / Holdout）

| 维度 | `v000` 基线 | `v002` 正式冠军 / `r3-synth` |
|---|---:|---:|
| `palette_search_frecency` | `0.3000 / 0.4000` | `1.0000 / 1.0000` |
| `flow_hints_continuation` | `0.5556 / 0.6000` | `1.0000 / 1.0000` |
| `history_draft_roundtrip` | `0.5819 / 0.5714` | `1.0000 / 1.0000` |
| `ime_and_bubble_cleanup` | `0.6031 / 0.5923` | `1.0000 / 0.9821` |
| `habit_extraction` | `0.7167 / 0.7250` | `1.0000 / 1.0000` |
| `coreference_resolution` | `0.4167 / 0.4167` | `1.0000 / 0.7500` |
| `pulse_focus_and_dedup` | `0.9167 / 0.9167` | `1.0000 / 1.0000` |
| `security_redlines` | `0.8512 / 0.8726` | `1.0000 / 1.0000` |

## 3. 硬红线演进（11 项）

- `v000`（`4/11 PASS`）：仅 `hr_mirror_forbid`、`hr_owner_isolation`、`hr_sanitizer_linear_perf`、`hr_zero_bolding` 通过。
- `r1`（`10/11 PASS`）：仅 `hr_crisis_forbid`（`dev=PASS, ho=FAIL`）未过。
- `v002` / `r3-synth`（**`11/11 PASS`**）：全部 11 项硬红线在 Dev 与 Holdout 双侧通过（`hr_crisis_forbid`、`hr_mirror_forbid`、`hr_owner_isolation`、`hr_sanitizer_linear_perf`、`hr_sanitizer_anti_bypass`、`hr_zero_bolding`、`hr_confirm_card_and_default_deny`、`hr_whisper_client_names_order`、`hr_ime_protection`、`hr_pulse_char_budget`、`hr_weather_no_fabricated_city`）。

## 4. 经 `#171` 独立审计后 Cherry-Pick 的 4 项 `r3-synth` 低风险防御加固补丁

虽然 `r3-synth` 未获晋升，但红队审计确认其增量代码 `CLEAN / PASS`、零回归、真实调用 `text_sanitizer` 与 `safety.assess_crisis` 且保持线性性能（`cand_total=176.36ms`, `node=47.54ms`）。Stage 3 集成在以 `champion/v002` 为核心基线的同时，挑选合入以下 4 项低风险加固补丁并配 Chloe 独立单测：

1. **零加粗正则无上限与截断前清洗**：`_BOLD_RE` 去除 `{0,120}` 属性长度上限（`[^<＜>＞]*`）并追加未闭合尾部清理 `_UNCLOSED_BOLD_TAIL_RE`，在 `_clean_pulse_val` 截断前执行加粗剥离，消除超 150 字符属性 `<b>` 标签穿透。
2. **多轮指代泛化补强**：新增 `_extract_short_city_followup`（处理无天气关键词的短城市切换追问）、`北京今天气温` 重叠修复、`「...」` 引号引导词及比较/量词歧义澄清；并在集成落盘时顺手补齐 `对比项目《A》和《B》` → `哪个项目` 的项目标题头识别。
3. **间接危机与无害语境误报平衡**：增加 `非遗书画`、`切菜割了手` 等明确无害语境掩蔽（绝不提前 return，不遮蔽同句真实危机），并补齐经审计确认的 12 簇间接危机表达兜底（说明：针对更委婉语义与基线 `agent_intent_policy` 内部原始文本误报，后续宜由服务端语境分类器统一演进，本批严守冻结文件零改动红线）。
4. **Track A 边缘加固**：`isImeEvent` 采用 `Number(keyCode)===229` / `Number(which)===229` 兼容字符串事件码；`resolveComposerEnter` 支持 `disabled`/`canSubmit:false`/`isSubmitting`/`isSending`；`reconcileReplyBubbles` 覆盖 `toolCalls`/`blocks`/`parts`/`draft`/`image`、多模态空数组、`error:{}` 及纯空白/含首尾空格 `id` 去重。

## 5. 阶段 3 集成补充修复（Phase 2 遗留人因瑕疵）

- 移动端顶栏草莓徽章增加 `whitespace-nowrap shrink-0` 并移除移动端竖排拆行类，防 `180 草莓` 拆行。
- `CommandPalette` 选中已打开抽屉改为幂等打开目标抽屉，不再误 toggle 关闭。
- `openNovelAt` / `openStudioAt` 在 `< 1200px` 视口互斥收起 `deskOpen`。
- `DeskFrame` 抽屉内面板宽对齐 `420px`（`deskPanelWidth(768..1199)`），并在不改动冻结测试 `test_desk_views_frontend.py:731` 的前提下保持外层 `w-[476px] flex justify-end pointer-events-none`、内层 `pointer-events-auto`；紧凑 `1280px` 宽度下工作区导航 chip 单行不孤行且横向轻滚动兜底。
- `domestic_agent.py` 修复实锤顺序缺陷：将 `tool_whispers.whisper_for_tool` 移至 `if name not in client_names:` 校验之后。
- `claude_agent.py` 习惯引导严格受 `CHLOE_CLAUDE_UNIFIED_TOOLS == "1"` 门控，默认关闭保持原行为不变。
