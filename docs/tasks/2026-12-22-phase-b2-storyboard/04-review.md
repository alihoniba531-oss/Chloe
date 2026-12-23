# 抓手 B2（WO4 `③分镜` 完整闭环）独立复核报告

- **复核结论**：**`FAIL`**
- **复核时间**：2026-12-22 16:01 EST（美东 UTC-5）/ 2026-12-23 05:01 CST（北京 UTC+8）
- **复核工作树**：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b2-review`（基于 `B2_BASE_SHA = b7fc0ee3dcc0a12276edf2fc74b2750169e1a9aa`）
- **权威规格**：`docs/tasks/2026-12-22-phase-b2-storyboard/02-spec.md`
- **复核角色**：全新上下文独立复核员（未触碰主仓 `Fiona` 与实现工作树 `fiona-phase-b2`，变异与复现实验均在临时 APFS 克隆目录完成并已销毁）

---

## 一、总体评估摘要

本次抓手 B2 的整体架构、白名单遵守度、测试覆盖广度与代码整洁度较高：21 个新增/修改文件严格落在 `02-spec.md` §3.2 白名单内，`studio_jobs` 严格保持 48 列冻结，路由集合精确为 93 条，前端 4 个 `.tsx` 严格零加粗，既有 1899 条工作室回归测试与 Node 20 纯 JS 仿真 102 条测试全部绿灯通过，3 个核心变异（USD 月额度、定妆任务隔离、`finish_download` 原子回写）均被新测试精准杀死。

但在独立逐行走查与临时 APFS 副本实跑复现（PoC）中，发现 **3 项必须修复的阻塞缺陷（涉及视频下载期轮询提前中断与并发覆盖、付费安全账本 `uncertain` 核对释放闭环断裂及项目删除永久锁死、看图质检报价弹窗模型名称错绑 `review_provider` 显示「关闭」或错显示「千问」）**，违反 `02-spec.md` §3.1.2、§4.4、§4.5.11、§4.7.3/4.7.4 契约，故判定为 **`FAIL`**。3 项修复均无需改动数据库 schema，且全部位于现有白名单文件内，按第三节指令返修即可闭环。

---

## 二、验收标准与复核重点逐条核验

### 2.1 白名单、受保护文件与静态硬指标

| 核验项 | 权威要求 | 独立核验结果 | 结论 |
| --- | --- | --- | --- |
| 文件改动白名单 | 严格落在 `02-spec.md` §3.2 内 | `git status --porcelain` 共 21 个文件（修改 12、新增 9），逐一核对全部属于 §3.2 授权清单，零越界文件 | 通过 |
| 受保护文件 0 diff | `image_generation.py`、`routers/chat.py`、`director_kb/cards/**`、`CLAUDE.md`、`package-lock.json`、`CastingStage.tsx`、`CastingQuoteDialog.tsx`、`QuoteDialog.tsx` 及其他 `test_*.py` 严禁修改 | `git diff` 核实全部受保护文件 0 diff | 通过 |
| `test_phase_b1_studio_prep.py` 唯一例外 | 仅限修改 §3.1.6 授权的 L234–235 所在路由断言块 | `git diff backend/tests/test_phase_b1_studio_prep.py` 核实仅替换原 L234–235 两行为 B1 五子模块精确 78 条集合断言 + `assert len(mounted) >= 78`，其余断言未动 | 通过 |
| `studio_jobs` 列数冻结 | 严格 48 列，零新增列 | `PRAGMA table_info(studio_jobs)` 实测 48 列，`store.py` 仅改 `finish_download` 6 行 | 通过 |
| 路由总数与门禁 | 78 + 15 = 93 条，全部 `Depends(studio_user)` + `_guarded` | 实测 `routers.studio.router.routes` 展开 `(method, path)` 精确 93 条，15 条新分镜路由鉴权与 `private, no-store` 头部齐全 | 通过 |
| 禁用硬编码 Node 22 参数 | `test_phase_b2_storyboard.py` 不含 `--no-experimental-strip-types` | Python 全文扫描 0 命中 | 通过 |
| 前端静态零加粗 & 依赖纪律 | 零 `font-bold`/`semibold`/`medium`/`font-weight>=600`/`<b>`/`<strong>`，无未 mock 外部包 | 扫描 4 个 `.tsx` 全部 0 命中；仅引用 `StudioAssetImage`、`useAccountRequest`、`BreakdownDialog`、`QuoteDialog` 等受支持模块 | 通过 |

### 2.2 付费安全与账本原子性逐行审查

| 核验项 | 代码核查与实跑结论 | 结论 |
| --- | --- | --- |
| 5 类分镜报价 15 分钟有效、单次确认、防通用确认误触 | `storyboard.py` `_quote_stamp()` 统一 `timedelta(minutes=15)`；5 个 `start_*` 均在 `BEGIN IMMEDIATE` 内校验 `kind`、`status=='open'`、`expires_at` 并执行 `UPDATE studio_quotes SET status='confirmed' WHERE id=? AND status='open'` 检查 `rowcount == 1`；`items_json` 为字典，调用通用 `/studio/quotes/{qid}/confirm` 实测返回 `409` 且保持 `open` | 通过 |
| `sb_shot` 失败取消 `sb_review` 占位、清零预留且保留旧镜头 | `storyboard_jobs.py` L309–321：当 `shot_job` 非 `succeeded` 或镜头规范化/落库异常时，立即调用 `_cancel_placeholder` 将 `sb_review/queued` 置为 `cancelled`（`error_code='review_not_needed'`，`reserved_amount='0'`，`reserved_cny='0'`），并将分镜置为 `failed`；`start_plan` 更新既有分镜时不清空 `studio_shots`，旧镜头完整保留 | 通过 |
| `sb_shot` / `sb_review` 计入 `spend.brain_month_used` USD 月额度 | `spend.py` L98–100 已扩展 `WHERE kind IN ('brain','kb_shot','kb_review','sb_shot','sb_review') AND owner=? AND currency='USD' AND confirmed_month=?`；预留期与激活结算后均准确计入月度 USD 额度，`recovery._recover_storyboards()` 在归档项目上仅取消占位清零预留 | 通过 |
| 关键帧路径零自动 `frame_qc` & `/casting` 隔离 | `casting_jobs.py` `_run_keyframe_image` / `_commit_keyframe` 与 `storyboard.py` `start_keyframes` 全程无任何 `frame_qc` 调用；`casting.py` L215 `_JOBS_FILTER` 限定 `(kind IN ('image','tts') AND item_id IS NOT NULL)`，分镜关键帧（`item_id=None`）绝不进入 `/casting` 列表与轮询 | 通过 |
| `finish_download` 同事务原子回写 `studio_shots.video_asset_id` | `store.py` L1100–1122 在同一 `connection(transaction=True)`（`BEGIN IMMEDIATE`）中完成 `_create_asset`、`cas_job(..., 'downloaded')` 与 `UPDATE studio_shots SET video_asset_id=?, status=CASE WHEN status='approved' THEN 'approved' ELSE 'video_ready' END ...` | 通过 |
| 越权 / 跨项目 / 归档项目防护 | 另一账号访问全部 15 条路由均返 `404`；跨项目 `shot_id` / `asset_id` / `item_id` 均返 `404` 或 `422`；在途分镜任务阻塞 `DELETE /studio/projects/{pid}`（`409`） | 通过 |
| **`i2v` 视频「下载中」(`status='succeeded' AND result_asset_id IS NULL`) 在途与冲突防护** | `storyboard.py` L29 仅将 `('queued','submitting','submitted','running')` 视为在途，漏掉了 `i2v` 上游生成完毕等待 `StudioScheduler._download` 下载落盘的 `succeeded`（`result_asset_id IS NULL`）阶段，导致轮询提前停止且可被新任务无 409 覆盖（详见必须修复项 #1） | **未通过** |
| **`uncertain`（结果不确定）保留预留待作者核对释放闭环** | 关键帧、看图质检、整集拆镜、交叉审核、单镜重拆落入 `uncertain` 后前端均无释放入口，且后端冲突检查漏拦 `uncertain`，新任务覆盖 `keyframe_job_id`/`video_job_id` 后产生 UI 不可达的孤儿 `uncertain` 任务，永久占用预算并锁死 `delete_project`（详见必须修复项 #2） | **未通过** |

### 2.3 关键帧与前端契约审查

| 核验项 | 代码核查与实跑结论 | 结论 |
| --- | --- | --- |
| 画幅尺寸、参考图去重 ≤4、单帧提示词、多版本切换 | `16:9` → `2560x1440`、`9:16` → `1440x2560`；默认取 G1 `approved_asset_id` + 可选上一镜关键帧，保序去重 ≤4（显式 >4 返 `422`，自动合并 >4 截断并标记 `references_truncated`）；`_build_keyframe_prompt` 明确单幅电影首帧、不拼三视图、不直视镜头、无文字水印；`version_no` 递增且 `select_keyframe` 正常切换 | 通过 |
| 账号隔离 `useAccountRequest(owner)` & `StudioAssetImage` & 5 秒可见性轮询 | 图片统一走 `StudioAssetImage`；读写统一经 `useAccountRequest(owner)`（自动 abort 陈旧请求防切集/切号串写）；仅 `detail?.inflight === true` 时开启 5000ms 定时器，监听 `visibilitychange` 隐藏即停 | 通过 |
| **报价确认弹窗模型信息准确性** | `StoryboardStage.tsx` L820–824 将 `storyboard_frame_qc` 的模型显示错误绑定到 `detail?.review_provider`（而非后端报价的 `claude` BYOK 或 `qwen` 视觉模型），导致关闭交叉审核时显示 `模型：关闭`，默认配置下把美元 Claude 质检显示为 `模型：千问`（详见必须修复项 #3） | **未通过** |

### 2.4 独立复跑验证与变异测试证据

所有命令均在 `/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b2-review` 下**严格串行**执行，Python 使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`：

1. **Python 字节码编译检查**
   - 执行命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q .`
   - 实跑输出：`rc=0`（零语法/编译错误）。

2. **Node 20 纯 JS 仿真回归（命令行临时注入 `NODE_OPTIONS=--no-experimental-strip-types`）**
   - 执行命令：`cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py -q`
   - 实跑输出：`102 passed, 46 warnings in 18.22s`（`rc=0`，0 failed，0 skipped）。

3. **工作室全套后端与前端仿真回归**
   - 执行命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_*.py -q`
   - 实跑输出：`1899 passed, 46 warnings in 89.96s (0:01:29)`（`rc=0`，0 failed，0 skipped）。

4. **前端 TypeScript 类型检查与 ESLint 检查（与 pytest 严格串行）**
   - 执行命令：`cd frontend && npx tsc --noEmit` → `rc=0`（0 errors）。
   - 执行命令：`cd frontend && npx eslint lib/studio-storyboard.ts components/studio/StoryboardQuoteDialog.tsx components/studio/StoryboardShotCard.tsx components/studio/StoryboardStage.tsx components/studio/StudioWorkbench.tsx` → `rc=0`（本次新增/修改的 5 个文件 **0 errors, 0 warnings**）。
   - 执行命令：`cd frontend && npm run lint -- --max-warnings=38` → `rc=0`（`0 errors, 25 warnings`，25 条均为既有 `app/page.tsx` 与 `app/plaza/page.tsx` 存量警告）。

5. **临时 APFS 克隆副本变异测试（抽检 3 个核心变异，均被精准杀死）**
   - **变异 M1（`backend/studio/spend.py` 从 `brain_month_used` 移除 `'sb_shot','sb_review'`）**：
     - 运行 `test_t2_plan_quote_start_review_ledger_and_failure_preserves_shots` → **`FAILED`（exit code 1）**，在预留期 USD 月额度断言处立即捕获。
   - **变异 M2（`backend/studio/casting.py` 从 `_JOBS_FILTER` 移除 `AND item_id IS NOT NULL`）**：
     - 运行 `test_t4_keyframe_aspects_references_versions_selection_and_casting_isolation` → **`FAILED`（exit code 1）**，报错 `AssertionError: assert [{'id': '...', 'kind': 'image', 'item_id': None, ...}] == []`（L1126）。
   - **变异 M3（`backend/studio/store.py` 注释 `finish_download` 中 `UPDATE studio_shots` 回写语句）**：
     - 运行 `test_t6_video_start_finish_download_atomic_and_approve_storyboard` → **`FAILED`（exit code 1）**，报错 `AssertionError: assert None == '51f9fc70-...'`（L1730）。

---

## 三、必须修复项（阻塞 `PASS`，共 3 项）

### 必须修复项 #1：`i2v` 视频任务「下载中」（`status='succeeded' AND result_asset_id IS NULL`）漏判在途，导致前端轮询提前终止且后端允许并发覆盖

- **文件与行号**：
  - `backend/studio/storyboard.py`：L29（`INFLIGHT_STATUSES`）、L691–698（`_ensure_no_inflight_video`）、L710–735（`_shot_inflight_conflict`）、L875–888（`get_episode_storyboard`）
- **实跑复现与风险**：
  - `StudioScheduler._poll`（`backend/studio/scheduler.py` L195–200）在上游视频生成完成时先将 `i2v` 任务置为 `status='succeeded'`（此时 `result_asset_id IS NULL`，`studio_shots.video_asset_id` 仍为 `None`），随后才由 `_download` 下载视频文件并调用 `store.finish_download` 推进到终态 `downloaded` 并回写 `studio_shots.video_asset_id`（对比 `store.py` L478 与 `frontend/lib/studio.ts` L117/L136：`succeeded` 对应中文标签为「下载中」且属于 inflight）。
  - 独立 PoC 实测：当 `video_job` 处于 `status='succeeded', result_asset_id=None` 时：
    1. `get_episode_storyboard` 返回 `detail["inflight"] == False`；前端 `StoryboardStage.tsx`（L550）立即停止 5 秒轮询，界面永久卡在「视频任务：下载中 / 还没有视频。」，后续 `finish_download` 完成后前端不会自动刷新出视频播放器。
    2. 此时调用 `quote_videos` / `start_videos` 或 `quote_shot_regen` **未返回 `409`（实测返回 `200`）**，可直接覆盖 `studio_shots.video_job_id`，导致原已扣费下载中的视频在 `finish_download`（`WHERE video_job_id=?`）时丢失回写目标。
- **精确修改指令**：
  1. 在 `backend/studio/storyboard.py` 中明确定义 `i2v` 未落盘下载状态判定：对于 `kind == "i2v"`，除 `('queued','submitting','submitted','running')` 外，`status == "succeeded" and not job.get("result_asset_id")` 同样属于正在自动推进的在途状态。
  2. 在 `get_episode_storyboard`（L875–888）查询 `inflight_jobs` 的 SQL 中改为：
     `AND (status IN ('queued','submitting','submitted','running') OR (kind='i2v' AND status='succeeded' AND result_asset_id IS NULL))`
  3. 在 `_ensure_no_inflight_video`（L691–698）与 `_shot_inflight_conflict`（L710–735）中同步将该状态纳入冲突拦截（抛 `409`）。
  4. 在 `backend/tests/test_phase_b2_storyboard.py` T6 中补充断言：`i2v` 任务处于 `succeeded`（未 `finish_download`）时，`GET /storyboard` 返回 `inflight is True`，且再次 `quote_videos` 返回 `409`；`finish_download` 变为 `downloaded` 后 `inflight` 变为 `False`。

---

### 必须修复项 #2：5 类分镜付费任务落入 `uncertain` 后的前端核对释放闭环缺失，且后端未拦冲突覆盖导致永久幽灵任务锁死预算与项目删除

- **文件与行号**：
  - `backend/studio/storyboard.py`：L592–735（`_episode_inflight`、`_plan_review_inflight`、`_keyframe_inflight_for_shot`、`_qc_inflight_for_shot`、`_ensure_no_inflight_video`、`_shot_inflight_conflict`）、L870–977（`get_episode_storyboard`）
  - `frontend/lib/studio-storyboard.ts`：L163–196（`StoryboardShot` 类型）
  - `frontend/components/studio/StoryboardShotCard.tsx`：L297–350（关键帧区与看图质检区）、L386–402（单镜重拆区）
  - `frontend/components/studio/StoryboardStage.tsx`：L918–946（分镜概览区拆镜/审核任务状态）
- **实跑复现与风险**：
  - 违反 `02-spec.md` §3.1.2 全局硬约束（「超时/断连/5xx 落 `uncertain` 保留预留等作者核对释放」）与 §4.4 L160（「若失败：不改动原镜头内容，仅记录终态于 `studio_jobs` 供前端展示错误/释放」）：
    1. **前端缺少释放入口**：`StoryboardShotCard.tsx` 仅在视频区（L376）渲染了「确认未扣费释放」按钮；关键帧区（L309）对 `keyframeJob.status === "uncertain"` 只显示提示文字**无释放按钮**，看图质检区（L333）对 `qcJob.status === "uncertain"` **无提示也无释放按钮**，单镜重拆区（L386–402）与 `StoryboardStage.tsx` 整集拆镜/交叉审核区（L928–929）同样**无释放按钮**。由于分镜关键帧（`item_id IS NULL`）、`frame_qc`、`episode_shot_plan`、`cross_review` 均不在 `①拆解`/`②定妆`/`④镜头` 展示，一旦超时或重启恢复落入 `uncertain`，作者在全站 UI 没有任何入口调用 `POST /studio/jobs/{jid}/release`。
    2. **后端非在途后丢失任务展示**：`get_episode_storyboard`（L875–918）仅从 `INFLIGHT_STATUSES` 中挑选 `active_plan_job` / `active_review_job`，且完全未向前端返回单镜重拆任务（如 `shot.regen_job`）；一旦拆镜/审核/单镜重拆变成 `uncertain` 或 `failed`/`rejected`，`active_plan_job` 变为 `None`，前端既看不到 `error_message` 也拿不到 `job.id` 去释放。此外，同一镜请求 `versions > 1` 批量生成关键帧时，`start_keyframes`（L1806–1817）仅把最后一条 `job_id` 写入 `studio_shots.keyframe_job_id`；若前一条 `uncertain` 而最后一条 `succeeded`，`shot.keyframe_job` 只返回最后一条，前一条 `uncertain` 立即失联。
    3. **后端允许新任务覆盖 `uncertain` 任务产生永久锁死**：独立 PoC 实测，当 `kf_jid1` 处于 `uncertain` 时，`_keyframe_inflight_for_shot` 未拦截 `uncertain`，再次 `quote_keyframes` + `start_keyframes` 直接成功并将 `shot.keyframe_job_id` 覆盖为新 ID；此后 `kf_jid1` 在任何接口中均不再暴露，但 `spend.committed` / `spend.brain_month_used` 永久计入其预留，且 `store.delete_project`（L477 检查 `status IN (...,'uncertain')`）永久报错 `409: 项目仍有在途或待核对任务，请先等待完成、取消或释放后再删除`！
- **精确修改指令**：
  1. **后端冲突保护（`backend/studio/storyboard.py` L592–735）**：
     - 在 `_episode_inflight`、`_plan_review_inflight`、`_keyframe_inflight_for_shot`、`_qc_inflight_for_shot`、`_ensure_no_inflight_video`、`_shot_inflight_conflict` 中，将 `status == 'uncertain'` 一并纳入阻塞条件（抛 `409` 并提示存在结果不确定的待核对任务，请先核对账单并释放后再操作）。
  2. **后端任务透出（`backend/studio/storyboard.py` `get_episode_storyboard` L870–977）**：
     - 保持 **`detail["inflight"]` 仅在存在自动推进任务**（`queued`/`submitting`/`submitted`/`running` 或 `i2v` 未落盘 `succeeded`）时为 `True`（纯 `uncertain` 静态等待作者核对时 `inflight` 必须为 `False`，避免无意义轮询）。
     - `active_plan_job` / `active_review_job`：若无在途任务，从本分镜最新已确认的 `storyboard_plan` 报价（沿 `parent_job_id` 取 `_final_attempt`）或 `storyboard["brain_job_id"]` 读取最新任务；当状态在途或为 `uncertain` / `failed` / `rejected` / `invalid_output` 时返回 `_public_job`，供前端展示错误或释放按钮。
     - 单镜重拆任务：从 `sb_quotes` 中 `kind == "storyboard_shot_regen"` 的已确认报价按时间倒序取每镜最新任务的 `_final_attempt`，作为 `shot["regen_job"]` 返回。
     - 关键帧任务：扫描本分镜下 `kind == 'image'` 且 `_origin_params` 中 `purpose == 'keyframe'` 的任务，按 `shot_id` 聚合；若该镜存在 `status == 'uncertain'`（优先）或在途任务，优先将其作为 `shot["keyframe_job"]` 返回（若有多个 `uncertain`，释放当前这条后刷新即可自动浮出下一条，无需改表结构），否则回落 `_shot_job(shot.get("keyframe_job_id"))`。`qc_by_shot` 同理优先保留该镜 `uncertain` / 在途的 `frame_qc` 任务，其次取最新一条。
  3. **前端核对释放交互（`StoryboardStage.tsx` & `StoryboardShotCard.tsx`，保持零加粗与全中文）**：
     - `StoryboardStage.tsx`（L928–929）：当 `detail.active_plan_job?.status === "uncertain"` 或 `detail.active_review_job?.status === "uncertain"` 时，展示未自动重试/请先核对账单提示，并渲染「确认未扣费释放」按钮（调用 `handleReleaseJob(job.id)`）。
     - `StoryboardShotCard.tsx`：
       - 关键帧区（L309）：`keyframeJob?.status === "uncertain"` 时增加「确认未扣费释放」按钮（调用 `onReleaseJob(keyframeJob.id)`）；`keyframeJob?.status === "queued"` 时可选增加「取消」按钮（`onCancelJob(keyframeJob.id)`）。
       - 看图质检区（L333）：`qcJob?.status === "uncertain"` 时展示核对提示并增加「确认未扣费释放」按钮（调用 `onReleaseJob(qcJob.id)`）。
       - 单镜重拆区（L386–402）：展示 `shot.regen_job` 的状态与 `error_message`；当 `shot.regen_job?.status === "uncertain"` 时展示核对提示并增加「确认未扣费释放」按钮（调用 `onReleaseJob(shot.regen_job.id)`）。
  4. **补充测试**：在 `test_phase_b2_storyboard.py` 中新增后端与 T8 前端用例，验证关键帧 / `frame_qc` / 拆镜 / 单镜重拆落入 `uncertain` 时：① `inflight` 为 `False`；② 重复发起报价返回 `409` 防覆盖；③ 前端渲染出「确认未扣费释放」按钮并调用 `/api/studio/jobs/{id}/release`，释放后预留归零、可重新报价、可正常删除项目。

---

### 必须修复项 #3：`StoryboardStage.tsx` 看图质检报价弹窗模型名称错绑 `review_provider`（显示「模型：关闭」或错把美元 Claude 显示为「千问」）

- **文件与行号**：
  - `frontend/components/studio/StoryboardStage.tsx`：L815–825
  - `frontend/lib/studio-storyboard.ts`：L274–285（`StoryboardQuote` 接口可选字段补充）
- **实跑复现与风险**：
  - 按 `02-spec.md` §4.5.11 与后端 `quote_frame_qc`（`backend/studio/storyboard.py` L1858–1874、L1958–1959）：看图质检仅在 `project["brain_provider"] == "claude"` 时使用 Claude BYOK（USD），其余一律使用千问视觉模型 `get_settings().vision_model`（CNY，`qwen3-vl-plus`），与交叉审核设置 `review_provider` 完全无关；且后端报价响应已在顶层和 `meta` 中返回了权威 `{provider, model}`。
  - 但 `StoryboardStage.tsx` L820–824 写成了：
    `quote.kind === "storyboard_frame_qc" ? (detail?.review_provider ?? detail?.brain_provider ?? project.brain_provider) : ...`
  - 独立 PoC 实测：
    - 当 `brain_provider="claude"` 且作者关闭交叉审核（`review_provider="off"`）时，美元 Claude BYOK 看图质检报价弹窗显示 **`模型：关闭`**！
    - 当项目处于新建默认配置（`brain_provider="claude"`, `review_provider="qwen"`）时，美元 Claude BYOK 看图质检报价弹窗显示 **`模型：千问`**（账单币种为 `$` 美元，模型却写千问，严重误导付费确认）！
- **精确修改指令**：
  1. 在 `frontend/lib/studio-storyboard.ts` 的 `StoryboardQuote` 接口中补充可选属性 `provider?: string | null; model?: string | null;`。
  2. 在 `frontend/components/studio/StoryboardStage.tsx` L815–825 中改为优先读取报价对象自身携带的权威 `provider` / `model`（`quote.quote.provider ?? quote.quote.meta?.provider` 与 `quote.quote.model ?? quote.quote.meta?.model`）：
     - `storyboard_keyframes`：保持 `storyboardKeyframeModelLabel(quote.quote.aspect ?? detail?.aspect, quote.quote.keyframe_size ?? detail?.keyframe_size)`。
     - `storyboard_videos`：读取报价 `provider` / `resolution`（回落 `effectiveBatchProvider` / `effectiveBatchResolution`），格式化为 `${storyboardVideoModelLabel(provider)} · ${resolution}`。
     - `storyboard_frame_qc`：读取报价返回的 `provider` 与 `model`（回落规则严格对齐后端：`detail?.brain_provider === "claude" ? "claude" : "qwen"`，**绝不使用 `review_provider`**），展示如 `千问 · qwen3-vl-plus` 或 `Claude · claude-sonnet-5-5`。
     - `storyboard_plan` / `storyboard_shot_regen`：优先读报价 `meta.provider` / `meta.model`（若 `storyboard_plan` 含 `meta.use_review === true` 且 `meta.review_provider` 非空且非 `"off"`，可一并展示 `导演：... · 审核：...`），回落 `storyboardProviderLabel(detail?.brain_provider ?? project.brain_provider)`。
  3. 在 `test_phase_b2_storyboard.py` T8 中补充 `review_provider="off"` + `brain_provider="claude"` 场景下的 `frame_qc` 报价弹窗模型文案断言。

---

## 四、可优化项（非阻塞建议）

1. **内联编辑台词更换说话人时的 `speaker_item_id` 同步（`frontend/components/studio/StoryboardShotCard.tsx` L79–95）**：
   - `parseDialogueLines` 当前按行下标 `index` 无条件继承旧行的 `prior?.speaker_item_id`。若作者把第 1 行从 `阿甲：你好` 改成 `阿乙：你好`（或增删前序台词行），旧 `speaker_item_id` 会串到新角色上。建议仅当 `(prior?.speaker ?? "").trim() === speaker` 时保留原 `speaker_item_id`，否则在 `availableItems` 中按同名 `character` 匹配 `id` 或置为 `null`，避免后续 B3 配音阶段串音色。
2. **`patch_shot` 对 `dialogue_lines[].speaker_item_id` 的 G1 条目白名单校验（`backend/studio/storyboard.py` L1306–1318）**：
   - 当前 `patch_shot` 已严格校验 `asset_ids` 必须属于本集已定妆 G1 条目，建议对 `fields` 中传入的 `dialogue_lines` 内非空 `speaker_item_id` 同步校验归属同一 `allowed` 集合（不满足返 `422`），与 `brain_tasks.task_hard_errors` 保持同一严密度。
3. **已有分镜重拆时的表单默认值回填（`frontend/components/studio/StoryboardStage.tsx` L246–250）**：
   - `defaultPlanVideoModel` 目前仅读 `detail?.setup?.video_model`，可在当前集已有 `storyboard` 时像 `defaultBatchProvider` 一样优先读取 `detail?.storyboard?.video_model`。

---

## 五、快照核对与环境清洁度确认

- **基线提交（`HEAD`）**：`b7fc0ee3dcc0a12276edf2fc74b2750169e1a9aa`（未发生任何 `commit` / `merge` / `push`）
- **审阅前快照哈希**：
  - `DIFF_SHA256 = 7b8244cdbe6dd21648165eb01bc34d2e328760a57c1c84771f6ab333d37e42d8`（与输入锚点完全一致）
  - `MANIFEST_SHA256 = d220fe7592753557332880b714a56576430c6d853f5a68b7c1703904a08e864a`（21 个待审文件，与输入锚点完全一致）
- **审阅后快照哈希（落盘本报告 `04-review.md` 后复核）**：
  - 跟踪文件 `DIFF_SHA256 = 7b8244cdbe6dd21648165eb01bc34d2e328760a57c1c84771f6ab333d37e42d8`（完全一致，0 改动）
  - 原 21 个待审文件 `MANIFEST_SHA256 = d220fe7592753557332880b714a56576430c6d853f5a68b7c1703904a08e864a`（完全一致，0 污染）
  - 工作树除原 21 个待审文件与本报告 `docs/tasks/2026-12-22-phase-b2-storyboard/04-review.md` 外无任何残留临时文件；临时 APFS 变异测试副本已彻底清理。
