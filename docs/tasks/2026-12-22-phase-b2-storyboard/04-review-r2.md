# 抓手 B2（WO4 `③分镜` 完整闭环）第 2 轮独立复核报告

- **复核结论**：**`PASS`**
- **复核时间**：2026-12-22 16:28 EST（美东 UTC-5）/ 2026-12-23 05:28 CST（北京 UTC+8）
- **复核工作树**：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b2-review`（基于 `B2_BASE_SHA = b7fc0ee3dcc0a12276edf2fc74b2750169e1a9aa`）
- **权威规格**：`docs/tasks/2026-12-22-phase-b2-storyboard/02-spec.md`
- **前轮报告**：`docs/tasks/2026-12-22-phase-b2-storyboard/04-review.md`
- **复核角色**：第 2 轮全新上下文独立复核员（未触碰主仓 `Fiona` 与实现工作树 `fiona-phase-b2`；变异测试均在临时 APFS `cp -cR` 克隆目录完成并已销毁）

---

## 一、总体复核结论

第 1 轮独立复核报告（`04-review.md` 第三节）指出的 **3 项必须修复项已全部彻底闭环**，初轮返修中出现的 `SELECT studio_jobs` 部分列导致 `store._row` 访问 `brain_provider` 报 `KeyError` 的隐患亦已根治，未引入任何回归问题。

经全新上下文逐行代码审查、全套工作室回归（1909 条）、Node 20 纯 JS 仿真（112 条）、前端 `tsc` + `eslint` 严格串行实跑以及临时 APFS 克隆副本 4 项 Round-2 变异测试核验，全部满足 `02-spec.md` 契约与全局硬约束，判定为 **`PASS`**。

---

## 二、第 1 轮 3 项必须修复项逐项核验

### 2.1 必须修复项 #1：`i2v` 视频「下载中」（`status='succeeded' AND result_asset_id IS NULL`）在途与冲突防护 —— **已闭环（通过）**

1. **后端在途辅助与详情查询（`backend/studio/storyboard.py`）**：
   - L144–152 新增 `_job_auto_inflight(job)`：除 `status in INFLIGHT_STATUSES`（`queued`/`submitting`/`submitted`/`running`）外，明确将 `job.get("kind") == "i2v" and status == "succeeded" and not job.get("result_asset_id")` 纳入自动推进在途判定（非 `i2v` 的 `succeeded` 任务不受影响）。
   - L912–916 `get_episode_storyboard` 查询 `inflight_jobs` 的 SQL 已更新为：
     `AND (status IN ('queued','submitting','submitted','running') OR (kind='i2v' AND status='succeeded' AND result_asset_id IS NULL))`
     并通过 `quote_id in all_quote_ids` 或 `job["id"] in video_job_ids` 关联当前分镜（L922–925），确保视频下载期 `detail["inflight"] === True`，前端 5 秒轮询持续运行直至落盘。
2. **后端并发冲突 `409` 拦截（`backend/studio/storyboard.py`）**：
   - L721–733 `_ensure_no_inflight_video`（被 `quote_videos` L2253 与 `start_videos` L2380 调用）：通过 `_job_auto_inflight(job)` 拦截 `i2v` 下载中任务，返回 `409: 第 X 镜已有在途视频任务，请等待完成`。
   - L736–772 `_shot_inflight_conflict`（被 `quote_shot_regen` L1500 与 `start_shot_regen` L1641 调用）：L748–749 SQL 纳入 `OR (kind='i2v' AND status='succeeded' AND result_asset_id IS NULL)` 且 L769–771 兜底校验 `_job_auto_inflight(job)`，阻断下载期单镜重拆覆盖 `video_job_id`。
3. **落盘后恢复**：
   - `store.finish_download` 同一事务将任务推进为 `status='downloaded'`、填入 `result_asset_id` 并回写 `studio_shots.video_asset_id`；全部在途任务落盘后 `get_episode_storyboard` 返回 `inflight == False`。
4. **实跑与变异证据**：
   - `test_t6_video_start_finish_download_atomic_and_approve_storyboard`（`test_phase_b2_storyboard.py` L1705–1791）实测覆盖双镜头下载中 `inflight is True`、`quote_videos` `409`、`quote_shot_regen` `409`、单镜落盘后仍 `True`、双镜落盘后恢复 `False`。
   - 临时 APFS 副本变异 **M-R2-1**（移除 `_job_auto_inflight` 的 `i2v` 下载中分支）实测触发 `AssertionError: assert 200 == 409`（exit code 1），被精准杀死。

---

### 2.2 必须修复项 #2：5 类分镜付费任务 `uncertain` 冲突保护、任务透出与前端核对释放闭环 —— **已闭环（通过）**

1. **6 处冲突检查全部拦截 `status == 'uncertain'` 返回 `409`（`backend/studio/storyboard.py`）**：
   - `_episode_inflight`（L622–656，被 `quote_plan` L1168 / `start_plan` L1331 调用）：SQL `status IN ('queued','submitting','submitted','running','uncertain')`，拦截整集拆镜、交叉审核及本分镜单镜重拆的 `uncertain` 任务，抛 `409`。
   - `_plan_review_inflight`（L659–686，被 `_shot_inflight_conflict` L738 调用）：同上拦截整集拆镜/审核 `uncertain` 任务。
   - `_keyframe_inflight_for_shot`（L689–704，被 `quote_keyframes` L1815 / `start_keyframes` L1918 调用）：既检查 `shot.keyframe_job_id` 也按 `_origin_params` 扫描本镜所有 `purpose=='keyframe'` 的 `image` 任务，遇到 `uncertain` 返回 `True` 并抛 `409`。
   - `_qc_inflight_for_shot`（L707–718，被 `quote_frame_qc` L2051 / `start_frame_qc` L2171 调用）：按 `_origin_params` 扫描 `kind='brain' AND task='frame_qc'`（兼容 `attempt=2` 修正子任务沿 `parent_job_id` 回溯），遇到 `uncertain` 返回 `True` 并抛 `409`。
   - `_ensure_no_inflight_video`（L721–733）：L728 `job.get("status") == "uncertain"` 显式抛 `409`。
   - `_shot_inflight_conflict`（L736–772）：SQL 与 `shot.keyframe_job_id`/`video_job_id` 双重拦截单镜重拆、关键帧、视频的 `uncertain` 状态，抛 `409`。
2. **`SELECT * FROM studio_jobs` 全量核查（防止 `store._row` 报 `KeyError: 'brain_provider'`）**：
   - 逐处核查 `backend/studio/storyboard.py`（L613、L650、L680、L697、L709、L746、L913、L1022、L1043）与 `backend/studio/storyboard_jobs.py`（L138）中**全部 10 处** `studio_jobs` 查询：100% 为 `SELECT * FROM studio_jobs`，零部分列查询残留，`store._row` 读取 `result["brain_provider"]` 安全无虞。
   - 临时 APFS 副本变异 **M-R2-2b**（将 `_shot_inflight_conflict` 改回部分列查询）实测立即重现 `KeyError: 'brain_provider'` 并使 `test_t3_regen_uncertain_inflight_conflicts` 失败（exit code 1），证明回归防线真实有效。
3. **纯 `uncertain` 时 `detail["inflight"]` 严格为 `False`**：
   - `get_episode_storyboard` 的 `inflight_jobs`（L912–916）不含 `'uncertain'`，且 L981/L992 仅在 `_job_auto_inflight(candidate)` 为真时置 `inflight = True`；纯 `uncertain` 静态等待人工核对时 `inflight` 恒为 `False`，前端不开启无效轮询。
4. **5 类任务 `uncertain` ID 透出完整性（`backend/studio/storyboard.py` L950–1119）**：
   - `active_plan_job` / `active_review_job`（L950–993）：无在途任务时从最新已确认 `storyboard_plan` 报价（或 `storyboard.brain_job_id`）经 `_final_attempt_job`（沿 `parent_job_id` 追踪 schema 修正子任务）读取终态；处于 `uncertain` / `failed` / `rejected` / `invalid_output` 时透出 `_public_job`，释放变为 `released` 后自动置为 `None`。
   - `shot.regen_job`（L994–1017、L1118）：从最新已确认 `storyboard_shot_regen` 报价按镜取 `_final_attempt_job` 透出。
   - `shot.keyframe_job`（L1018–1039、L1108–1114）：扫描本分镜 `purpose=='keyframe'` 的 `image` 任务，按 `keyframe_uncertain_by_shot` > `keyframe_inflight_by_shot` > `_shot_job(shot.keyframe_job_id)` 优先级返回。当 `versions=2`（前一条 `uncertain`、后一条 `succeeded`）或 `versions=3`（多条 `uncertain`）时，优先逐条透出 `uncertain` 任务 ID 供前端释放，全部释放后自动回落至 `succeeded` 任务。
   - `shot.qc_job`（L1040–1066、L1116）：按 `qc_uncertain` > `qc_inflight` > `qc_newest` 优先级透出（按 `shot_id` 聚合，切换关键帧版本亦不会产生不可达孤儿 `uncertain` 任务）。
5. **前端释放入口、全中文与零加粗核查**：
   - `StoryboardStage.tsx`（L962–975）：`activePlanJob` 与 `activeReviewJob` 处于 `uncertain` 时均渲染中文账单核对告警与「确认未扣费释放」按钮，点击调用 `handleReleaseJob(job.id)`（`POST /api/studio/jobs/{id}/release`，body `{"not_charged": true}`）并刷新详情与额度。
   - `StoryboardShotCard.tsx`：关键帧区（L310–313）、看图质检区（L339–342）、视频区（L371–386）、单镜重拆区（L398–404）对 `status === "uncertain"` 全部提供中文核对提示与「确认未扣费释放」按钮（`onReleaseJob`），关键帧 `queued` 状态亦提供「取消」按钮（L329）；全文严格零加粗、全中文。

---

### 2.3 必须修复项 #3：`StoryboardStage.tsx` `quoteModel` 权威模型读取与看图质检模型解耦 `review_provider` —— **已闭环（通过）**

1. **类型与实现核查**：
   - `frontend/lib/studio-storyboard.ts` L285–286：`StoryboardQuote` 已补充 `provider?: string | null; model?: string | null;`。
   - `frontend/components/studio/StoryboardStage.tsx` L824–859：
     - 统一提取权威 `providerValue = textOrNull(quote.quote.provider) ?? textOrNull(quoteMeta?.provider)` 与 `modelValue = textOrNull(quote.quote.model) ?? textOrNull(quoteMeta?.model)`。
     - `storyboard_frame_qc`（L841–843）：`const provider = providerValue ?? (detail?.brain_provider === "claude" ? "claude" : "qwen"); quoteModel = labelWithModel(provider, modelValue);` —— 严格对齐后端 `quote_frame_qc`（L2014–2030），**完全不引用 `review_provider`**。
     - `storyboard_keyframes`、`storyboard_videos`、`storyboard_plan`（支持 `导演：... · 审核：...`）、`storyboard_shot_regen` 均优先读取报价对象权威字段并具备合理回落。
2. **实跑与变异证据**：
   - `test_t8_storyboard_frame_qc_quote_model_display`（`test_phase_b2_storyboard.py` L2894–2972）覆盖 `claude + review=off`（顶层）、`claude + review=qwen`（仅 `meta`）、`claude + review=off`（无字段回落）、`qwen`、`deepseek + review=off` 共 5 组场景及确认开始闭环。
   - 临时 APFS 副本变异 **M-R2-3**（将 `storyboard_frame_qc` 分支改回读取 `detail?.review_provider`）实测立即报错 `claude-off-top: actual '关闭' != expected 'Claude · claude-sonnet-5-5'`（exit code 1），被精准杀死。

---

## 三、独立复跑验证与静态硬指标核对

全部命令在 `/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b2-review` 内**严格串行**执行，Python 使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`：

| 序号 | 验证项 | 执行命令 / 核验方法 | 独立实跑结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 文件白名单与受保护文件 | `git status --porcelain -uall` & `git diff HEAD -- <protected>` | 21 个业务/测试/实现报告文件严格落在 `02-spec.md` §3.2 白名单内；全部受保护文件 **0 diff**；`test_phase_b1_studio_prep.py` 仅含 §3.1.6 授权的路由子集断言块修改 | 通过 |
| 2 | `studio_jobs` 48 列 & 路由 93 条 | `PRAGMA table_info(studio_jobs)` & `routers.studio.router.routes` | `studio_jobs` 严格 **48 列**；工作室路由总数精确 **93 条**（78 + 15），15 条新路由全部挂载鉴权与 `private, no-store` | 通过 |
| 3 | 静态零加粗 & 零硬编码 Node 22 参数 | Python 正则扫描 4 个 `.tsx` 与 `test_phase_b2_storyboard.py` | 4 个 `.tsx` 零 `font-bold`/`semibold`/`medium`/`font-weight>=600`/`<b>`/`<strong>`；`test_phase_b2_storyboard.py` 零 `--no-experimental-strip-types` | 通过 |
| 4 | Python 字节码编译 | `cd backend && .../python -m compileall -q .` | `rc=0`（无语法或字节码错误） | 通过 |
| 5 | Node 20 纯 JS 仿真回归 | `cd backend && NODE_OPTIONS=--no-experimental-strip-types .../python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py -q` | **`112 passed, 46 warnings in 20.40s`**（`rc=0`，0 failed，0 skipped） | 通过 |
| 6 | 工作室全套回归测试 | `cd backend && .../python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_*.py -q` | **`1909 passed, 46 warnings in 92.34s (0:01:32)`**（`rc=0`，0 failed，0 skipped） | 通过 |
| 7 | 前端 TypeScript & ESLint | `cd frontend && npx tsc --noEmit`；5 个新增/改动文件 `npx eslint ...`；`npm run lint -- --max-warnings=38` | `tsc --noEmit`：`rc=0`（0 errors）；5 个改动文件 `eslint`：`rc=0`（**0 errors, 0 warnings**）；全仓 `lint`：`rc=0`（0 errors, 25 条既有存量 warnings） | 通过 |
| 8 | 临时 APFS 克隆副本 Round-2 变异测试 | `cp -cR` 克隆至临时目录，串行注入 **M-R2-1**（删 `i2v` 下载中分支）、**M-R2-2a**（删关键帧 `uncertain` 拦截）、**M-R2-2b**（改回部分列 `SELECT`）、**M-R2-3**（改回 `review_provider`）后彻底 `rm -rf` 销毁 | 4 个变异均立即 **`FAILED`（exit code 1）** 被对应测试杀死，临时副本已销毁 | 通过 |

---

## 四、必须修复项与可优化项

### 4.1 必须修复项（阻塞项）

- **无（0 项）**。

### 4.2 可优化项（非阻塞建议，供后续抓手 B3 或常规打磨参考）

1. **内联编辑台词更换说话人时的 `speaker_item_id` 同步（`frontend/components/studio/StoryboardShotCard.tsx` L79–95）**：`parseDialogueLines` 当前按行下标继承 `prior?.speaker_item_id`，后续接入 B3 配音合成前可仅在说话人同名时保留原 `speaker_item_id` 或按 `availableItems` 角色名重新匹配。
2. **`patch_shot` 对 `dialogue_lines[].speaker_item_id` 的 G1 白名单校验（`backend/studio/storyboard.py` L1454–1465）**：可与 `asset_ids` 及 `brain_tasks.task_hard_errors` 对齐，对手工 PATCH 传入的非空 `speaker_item_id` 同步校验归属本集已定妆条目。
3. **已有分镜重拆时的视频模型默认值回填（`frontend/components/studio/StoryboardStage.tsx` L253–257）**：`defaultPlanVideoModel` 可在已有 `storyboard` 时优先回填 `detail?.storyboard?.video_model`。
4. **整集重拆前跨单镜在途/`uncertain` 任务预检（`backend/studio/storyboard.py` `_episode_inflight`）**：当前 `_episode_inflight` 已拦截整集拆镜、审核及单镜重拆的在途/`uncertain` 任务；后续可进一步在整集重拆替换 `studio_shots` 前同步检查本分镜下是否存在单镜关键帧/看图质检/视频的在途或 `uncertain` 任务，提示作者先等待或释放后再整集重拆，体验更周全。

---

## 五、快照锚点核对与环境清洁度确认

- **基线提交（`HEAD`）**：`b7fc0ee3dcc0a12276edf2fc74b2750169e1a9aa`（未执行任何 `git commit` / `merge` / `push`）
- **审阅前快照锚点核对**：
  - `DIFF_SHA256 = 7b8244cdbe6dd21648165eb01bc34d2e328760a57c1c84771f6ab333d37e42d8`（与输入锚点完全一致）
  - `MANIFEST_SHA256 = 35e5c2784cf204926d8e26e13c89835cc1c5fd0714717d1f6c45f9982528d81c`（22 个输入状态文件含 `04-review.md`，与输入锚点完全一致）
- **审阅后快照锚点核对（落盘本报告 `04-review-r2.md` 后复核）**：
  - 跟踪文件 `DIFF_SHA256 = 7b8244cdbe6dd21648165eb01bc34d2e328760a57c1c84771f6ab333d37e42d8`（完全一致，0 改动）
  - 原 22 个审阅输入文件 `MANIFEST_SHA256 = 35e5c2784cf204926d8e26e13c89835cc1c5fd0714717d1f6c45f9982528d81c`（完全一致，`04-review.md` 与全部 21 个待审文件 0 改动）
  - 工作树除原 22 个文件与新增的本报告 `docs/tasks/2026-12-22-phase-b2-storyboard/04-review-r2.md` 外无任何残留文件；临时 APFS 变异测试目录已彻底清理。
