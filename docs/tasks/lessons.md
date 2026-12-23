# Chloe / Fiona 跨阶段经验本（上限 20 条）

> **抽旧添新纪律**：本文件只记录本项目真实踩过、已复核验证并具备跨阶段复用价值的工程教训。**硬上限 20 条**；超过上限时，每新增 1 条必须同时淘汰 1 条已固化进自动化门禁、已失效或价值最低的旧条目。

## 当前条目（9 / 20）

1. **【计费/并发】付费任务 `uncertain` 终态必须纳入在途并发守卫与 `409` 阻断，并提供人工释放入口**（来源：Phase B2 R1 复核）
   - 若只拦 `queued` / `running`，当上一笔付费调用结果不确定（可能已扣费）时，并发或重试请求会穿透造成重复扣费。所有付费任务类型（含 `frame_qc`、`keyframe`、`i2v`、`tts` 等）须统一纳入在途阻断并提供 `not_charged=true` 人工核销释放入口。

2. **【状态机】异步两段式任务的所有中间态都必须进入在途过滤集合**（来源：Phase B2 R1 复核）
   - 如 `i2v` 的 `downloading`（以及 `submitting` / `submitted` / `running` / `succeeded`）漏掉任何一个，前端轮询会提前停止、并发互斥会被穿透。

3. **【报价同源】报价、预留、落库与实际执行必须读取同一个模型配置源**（来源：Phase B2 R1 复核 & Phase C1 规格核查）
   - `frame_qc` 报价弹窗曾误读 `review_provider` 而后端按 `vision_model` 计价；`cross_review.py` / `kb_trial.py` 硬编码 `"qwen3.8-max"` 会在默认切到 `"qwen4-max"` 时产生报价与执行分叉。凡报价处与执行处禁止各自硬编码型号，统一读取 `studio.config.get_settings()`。

4. **【数据库查询】部分列 `SELECT` 查询 `studio_jobs` 时必须包含分支读取的全部列**（来源：Phase B2 R1 复核）
   - 状态推进、计费结算或恢复逻辑若读取 `brain_provider` 等列，而外层只 `SELECT` 了部分列，会在运行期抛出 `KeyError`。

5. **【CI 兼容】Node 20 不支持 `--no-experimental-strip-types`**（来源：Phase B1 CI 修复 `515a305`）
   - 本机 Node 为 v26，GitHub CI 为 Node 20.20.2。测试源码内不得硬编码 `--no-experimental-strip-types`，若需传参必须先检测 Node 主版本 `>= 22`；本地模拟 CI 用命令行环境变量 `NODE_OPTIONS=--no-experimental-strip-types`。

6. **【并发隔离】门禁验证时 `pytest` 与 `npm run build` 绝不同步并发跑**（来源：Phase A / B1 / B2 门禁纪律）
   - 并发运行会触发资源争抢和假性超时。所有独立门禁（后端专题、Node 20 模拟、后端全量 + `compileall`、前端 `tsc`/`lint`/`build`、变异测试）必须严格顺序执行。

7. **【界面审美】所有 UI 文字一律禁止加粗（`font-weight < 600`）**（来源：跨任务设计铁律）
   - 新增或修改的 `.tsx` 严禁出现 `font-bold`、`font-semibold`、`font-medium`、`fontWeight >= 600`、`<b>`、`<strong>`；视觉层次只靠字号大小与灰度深浅区分。

8. **【基线保护】冻结文件与既有基线测试严禁静默修改**（来源：Phase B2 首轮派单暂停 & `claude-codex-workflow` §2）
   - 若规格变更确实影响既有测试断言（如默认厂商、路由总数、下拉文案），必须在 `02-spec.md` 中先实查并精确授权到文件名与行号；未列出的既有测试一字不许动。

9. **【防假绿】承接断言与行号必先实查源码，验证命令须先证明扫到了真实目标**（来源：Phase A / B1 / B2 复核 & C1 规格核查）
   - 「零 diff」「零命中」「按名过滤通过」均须先确认前置目标非空（如文件存在、扫描条数 `> 0`、退出码不接管道 `| tail`）。
