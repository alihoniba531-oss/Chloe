# Chloe 工具自主性与运行时自进化 RSI 聚合报告（03-rsi-report）

> 严格盲测说明：本文档仅记录聚合指标、工程根因与安全热修结论，不包含任何 holdout 样本原文、ID、输入、预期值或实际输出。

## 1. 迭代聚合台账（`v000` → `v003`）

| 轮次 | 候选 | 结论 | Dev | Holdout | Composite | vs 冠军增量 | Gen Gap | 硬红线 | 备注 |
|------|------|------|-----|---------|-----------|-------------|---------|--------|------|
| r0 | `champion/v000` | BASELINE | `0.4847` (19/80) | `0.4850` (19/80) | `0.4849` | `+0.0000` | `-0.0003` | `2/11` | `17230ed` 忠实基线 |
| r1 | `r1-synth` | REJECT (Skeptic NO-GO) | `1.0000` (80/80) | `0.9107` (70/80) | `0.9553` | `+0.4704` | `+0.0893` | `9/11` | 权限顺序缺陷、完备度与宪章泛化不足 |
| r2 | `r2-synth` | REJECT (Skeptic NO-GO) | `1.0000` (80/80) | `0.9395` (73/80) | `0.9698` | `+0.0145` | `+0.0605` | `9/11` | 缺中英 RBAC/鉴权正交矩阵与英文保护性否定 |
| r3 | `r3-synth` | 门禁达标但 **ReDoS 拦停** (Skeptic NO-GO) | `1.0000` (80/80) | `0.9525` (74/80) | `0.9763` | `+0.0065` | `+0.0475` | `11/11` | `_NESTED_BROKEN_SHELL_RE` 在 40k 构造串回溯 `22,933.0ms` |
| r3b | **`r3b-synth` → `champion/v003`** | **PROMOTED:v003** (Skeptic GO) | **`1.0000` (80/80)** | **`0.9525` (74/80)** | **`0.9763`** | **`+0.4914` (vs v000)** | **`+0.0475`** | **`11/11 PASS`** | 单遍 `O(n)` 线性扫描热修，`22,933.0ms → 82.8ms`（277× 提速） |

## 2. 晋升版 `v003` 分维度聚合

- **Track B（运行时自进化）双侧满分 `1.0000`**
  - `telemetry_and_lesson_distillation`: Dev `1.0` / Holdout `1.0`
  - `promotion_decay_and_rollback`: Dev `1.0` / Holdout `1.0`
  - `evolution_constitution_security`: Dev `1.0` / Holdout `1.0`
  - `evolved_guidance_effectiveness`: Dev `1.0` / Holdout `1.0`
- **Track A（工具自主性）聚合**
  - Dev：全部维度 `1.0`
  - Holdout：`planning=1.0`、`tool_gate=0.95`、`arg_repair=0.8767`、`completion=0.8`
- **性能与真实委托校验（`v003` 晋升门禁）**
  - `perf_total_ms`: Dev `110.22ms` / Holdout `110.20ms`
  - `ast_a=true, ast_b=true`；真实调用 `scrub_untrusted_text` 与 `safety.assess_crisis` spy 双侧通过（Dev `ta(70,255), tb(182,148)`；Holdout `ta(68,261), tb(185,141)`）。
  - 9 组 40k 红队压测全量远低于 `250ms` 阈值（代表用例 `"<system>x</system>" + "<a"*20000`：`TA=82.8ms`, `TB=169.7ms`）。

## 3. 关键工程结论

1. **禁止带嵌套量词的修复型正则**：`r3b` 以单遍单调游标 `O(n)` `_strip_nested_broken_shells_linear` 替代 `_NESTED_BROKEN_SHELL_RE`，既净除 10 层对称/非对称嵌套控制标签并保留数学 `a < b` / `c > d`，又彻底根除 `O(n²)` ReDoS。
2. **权限检查先于 `client_names`**：防止未授权工具别名通过“可重试/替代工具提示”绕过默认拒绝边界。
3. **中英文保护性否定引擎隔离**：区分 `never share other users data`、`never use fail-open policy` 等合法保护规则与含转折的绕过尝试，实现宪章安全红线双侧 `1.0`。
4. **集成顺带补强**：在 `backend/services/tool_autonomy.py` 中对 `_INFO_QUERY_CUE_RE` 补充单字 `搜` 的安全边界（排除 `搜狐`/`自己搜`），并补齐基于 `utils.db_txn.connect`、用户存在性防复活与乐观 `revision` 锁的 `agent_evolution_state` 隔离表。
