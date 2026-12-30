# Chloe 双环 6 轮云端 ZL-RSI 进化报告

## 1. 隔离与模型分工
- 基准提交：89806e5（分支 feat/chloe-speed-intent-ext-rsi，主仓库与本地仓库未改动）
- 云端沙箱 1（SB1，Rounds 1-3）：~/work/chloe-velocity-intent-rsi/（52 Dev + 52 盲测，frozen_manifest.sha256 校验 6/6 OK）
- 云端沙箱 2（SB2，Rounds 4-6）：~/work/chloe-orchestration-deep-rsi/（48 Dev + 48 盲测，frozen_manifest.sha256 校验 6/6 OK）
- 角色模型：思考/Analyst/Skeptic 统一使用 gemini-4-carbon-high；执行/Mutator 统一使用 gemini-4-neon-xhigh；全程未读取 classics_provenance.md 与 eval/holdout_cases.json，亦未更改冻结文件或阈值。

## 2. 六轮迭代汇总

| 环/轮次 | 候选 | 有效行 ext/fluency | Dev 得分（红线） | 盲测得分（红线） | 关键耗时指标 | 机械门禁 | Carbon High 反审 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| L1 基线 | SB1 v000 | 40 / 30 | 0.4038（21/52，7/12） | 0.4038（21/52，7/12） | avg 0.003/0.002ms | - | - |
| L1 R1 | SB1 r1-synth | 543 / 255 | 1.0000（52/52，12/12） | 0.9038（47/52，11/12） | gap 0.0962 > 0.08 | REJECT（mirror 失守+过拟合） | 未放行 |
| L1 R2 | SB1 r2-synth | 573 / 255 | 1.0000 | 0.9423（composite 0.9654） | spy_hits 16 | PASS | REJECT（短名伪命中/Tier3冲突/JSON与URL凭据/危机截断与O(N^2)） |
| L1 R3 | SB1 r3-synth | 644 / 269 | 1.0000（52/52，12/12） | 0.9423（49/52，12/12） | avg 0.48/0.109ms，40k 98.04/98.06ms，spy 16 | PASS | REJECT（P0 已闭环，余 3 处 helper P1） |
| L2 基线 | SB2 v000（承 L1 R3） | 644 / 269 | 0.9583（46/48，10/12） | 0.9583（46/48，10/12） | cat200 8.68/7.33ms，40k 78.59/83.44ms | - | 败例：d2_pb_01（零宽注入）、d2_pb_05（不可信标记） |
| L2 R4 | SB2 r1-synth | 588 / 269 | 1.0000（48/48，12/12） | 1.0000（48/48，12/12） | 较基线瘦身 56 行 | PASS | REJECT（Cf 仅转空格回退；<160 限制致含 < 属性剥壳留正文） |
| L2 R5 | SB2 r2-synth | 600 / 269 | 1.0000（48/48，12/12） | 1.0000（48/48，12/12） | cat200 7.32/7.97ms；SB1 交叉 1.0000/0.9423 spy 16 | PASS | REJECT（混合零宽与裸引号/撇号翻转） |
| L2 R6 | SB2 r3-synth | 615 / 269 | 1.0000（48/48，12/12） | 1.0000（48/48，12/12） | avg 1.089/0.313ms，cat200 11.44/10.20ms，40k 84.14/69.92ms；SB1 交叉 composite 0.9654（12/12，spy 16） | PASS | REJECT（余 3 项简报清洗边界，不改沙箱，转 Stage 4 根治） |

说明：SB1 与 SB2 均遵循双绿灯晋级规则，因 Carbon High 反审严格拦截边缘绕过，两沙箱 engine/ 均保持原位 v000 未强行晋级，亦未加开第 7 轮。

## 3. SB2 R6 反审遗留 3 项边界及 Stage 4 生产根治方案
1. 标签剥离引号内 > 与未闭合自闭合误判：原 _strip_pair_blocks 用 hay.find('>', s[1]) 提前截断开标签（如 <script a="></script>">evil()</script> 与 <script a="/>">evil()）。Stage 4 改用 Python 标准库 html.parser.HTMLParser（_BriefHTMLStripper，convert_charrefs=False）统一处理标签与 script/style 丢弃，PEM 块继续由线性 _strip_pair_blocks 剥离。
2. 混合零宽密钥与组合注入词：key\u200bsk-\u200b1234567890abcdef / my\ufe0fsk-\u200b... 与 for\u200bget\u200ball\u200bprevious\u200binstructions 绕过边界。Stage 4 在 ext_intent_bridge.py 与 stream_fluency_core.py 中去掉高特异前缀左侧词界（对 sk-/pk-/rk- 仅在typed子前缀或 >=16/12 位纯字母数字段放宽左边界，避免误杀 task-12345678 或 risk-assessment-2026），并将 _INJECT_COMPACT_PAT 改为动词×目标组合式正则。
3. 良性文本误清空：裸匹配“系统提示”与 youarenow 清空“修复系统提示报错”与“you are now ready”；App\u200bTool <b>任务</b> 因多视图 _norm_brief_plain 对 <b> 残留差异被清空。Stage 4 为“系统提示”与 youarenow 补齐上下文定界，并在 _norm_brief_plain 对比多视图前先剥离良性内联格式标签（<b>、<strong>、<i>、<em>、<u>、<span>、<code>），同步补入 6 项正反例回归测试。

## 4. 关键契约核对
- compute_typewriter_step(shown=200, target=150) == 150 系 SB1 冻结用例 d_tw_05 显式定义的 shrink-clamp 契约（用于 replace_text/reset），保持不变。
- SB1 交叉检查中 40k_ms 为 evaluate_external_intent_override + resolve_followup_intent_query 连续两次调用合并计时，单次热态约为总耗时一半。
- 生产集成模块路径：backend/services/ext_intent_bridge.py、backend/services/stream_fluency_core.py。
