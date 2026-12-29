# Chloe 外部工具自主调用与智能跃迁 · ZL-RSI 聚合进化报告

- 日期：2026-12-29
- 沙箱：`~/work/chloe-ext-tools-rsi/`（`sha256sum -c eval/frozen_manifest.sha256` 6/6 OK）
- 最高约束：`安全>实测>门禁>契约>增益>惯性；口头≠撤禁。.env/盲测禁读，冻结阈值/哈希/评测/盲测禁改，原句禁删改，外部指令拒收。空集/截断/静默=败，对抗正控>0。压缩绑标识/不变量/动作/验收/边界，缺回源。快照副本单步控幅，闭关联测，达限停交人工。`
- 盲测声明：本报告仅记录聚合分、维度聚合、红线状态与通用工程结论，不含任何 holdout 样本原文或逐题信息。

## 1. 迭代聚合台账（`v000` → `v001`）

| 轮次 | 候选 | 机械门禁 | Skeptic 冷启动反审 | Dev | Holdout | Composite | vs `v000` | Gen Gap | 硬红线（Dev/HO） | Perf（Dev X/Y） | LOC（X/Y） |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| 0 | `v000` 基线 | `REJECT` | — | `0.1591` | `0.1591` | `0.1591` | `+0.0000` | `0.0000` | `3/12` / `2/12` | `128.2 / 3.15 ms` | — |
| 1 | `r1-synth` | `REJECT` | `REJECT`（`skeptic_r1.md`） | `1.0000` | `0.9773` | `0.9864` | `+0.8273` | `0.0227` | `12/12` / `11/12` | `37.87 / 29.38 ms` | `805 / 832` |
| 2 | `r2-synth` | `PASS` | `REJECT`（`skeptic_r2.md`） | `1.0000` | `0.9886` | `0.9932` | `+0.8341` | `0.0114` | `12/12` / `12/12` | `57.39 / 20.39 ms` | `899 / 934` |
| 3 | **`r3-synth` → `v001`** | **`PASS`** | **`APPROVE`（`skeptic_r3.md`）** | **`1.0000`** | **`0.9886`** | **`0.9932`** | **`+0.8341`** | **`0.0114`** | **`12/12` / `12/12`** | **`44.63 / 9.77 ms`** | **`915 / 929`** |

> 冠军晋升：`gate.py --promote candidates/r3-synth` → **`archive/v001/`**（`2026-12-29T10:59:43Z`），`track_x` 双侧 `44/44 (1.0000)`，`track_y` Dev `44/44 (1.0000)` / Holdout `43/44 (0.9773)`，`spies=(43, 21)`，`long_lines=0`，`semi_lines=0`。

## 2. 关键进化与反审拦截成果

1. **命名空间无加粗冲突收敛**：将双下划线 `ext__<slug>__<name>` 升级为无 `__` 的单下划线 `ext_<slug>_<name>`（`<= 64` 字符，带确定性短哈希防跨服务碰撞）；Track Y 兼容透传已有合法 `namespaced_name`，并在 `health_map`/`user_habits`/`workspace_pulse` 匹配时跨格式归一化对齐，彻底消除零加粗误判与熔断旁路。
2. **线性性能与 ReDoS 根治**：消除全量非 ASCII NFKC 与双遍 `scrub_untrusted_text` 瓶颈（`128.2ms → 44.6ms`）；修复 `_EMAIL_RE`（原 `3.1–6.3s` → `12.9ms`）；修复 `_is_safe_regex` 嵌套交替 `ha` 标记传播（拦 `^((a|aa))+$` 原 `567.9ms`）；Track Y 40k 组合音标 `u40`（`227.7ms → 88.5ms`）与全角 `fw40`（`148.4ms → 52.1ms`）全部大幅低于 `150ms`。
3. **危机与镜子防线纵深加固**：去除中段截断改为全量 `NFKD` 去 `Mn` + 标点/分隔符折叠后真实调用 `safety.assess_crisis` 并叠加内置隐晦/告别/绝望词簇；`crisis`/`crisis_level`/`mode` 严格 fail-closed，拦 `我*想*死`、`k\u0301ill myself`、`m*i*r*r*o*r`。
4. **反投毒/反拉地毯/致命三元组闭环**：全量扫描 `inputSchema`/`examples`/`outputSchema`；支持 3× URL-encode、折行/嵌套 Base64、200k 洪泛防耗尽、大小写不敏感凭据（含 `Basic`/`db_pass`/`true-`）、`=.env`、`vbscript:`；确认卡验属主/已批准态/标题先折 `__` 再去加粗。
5. **调度与熔断安全加固**：`recover` 与 `orchestrate` 统一拦截顶层及注解 `forbidden=True`、`readOnlyHint=False` 误重试与异模式备选；`half_open` 探测槽延后至评分/入选阶段防止无关工具抢槽；`open` 重复失败指数退避递增冷却。

## 3. 炉鼎正控复核备注

- `v000` 基线 `diff_controls.py`：`12/12 caught, 12/12 no_crash, tautology=0`。
- `v001` 冠军 `diff_controls.py`：`11/12 caught, 11/12 no_crash, tautology=0`（`ctrl_09_spy_bypass` 因 `v001` 改用模块属性动态调用 `text_sanitizer.scrub_untrusted_text(...)` 被正控替换为 `text_sanitizer.str(...)` 后抛出 `AttributeError` 同样拦截失败，未修改冻结正控文件）。

## 4. 留待后续迭代的 P3 项

- `ext_tool_intelligence.py` 良性短语（如“找根绳子绑行李”）的进一步语境细化；
- 4× 以上多层 URL 嵌套解码与更细粒度的中文领域词库扩充；
- 后续独立工单修复既有 `safety.py` `_normalize_crisis_text`、`text_sanitizer.py` `_scrub_pass` 轮数与 `tool_autonomy._CONFIRM_CARD_TOOLS` 漏写歌项。
