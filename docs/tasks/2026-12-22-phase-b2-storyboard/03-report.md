# 抓手 B2（WO4 `③分镜` 完整闭环）验收报告

- 日期：2026-12-23（北京 CST）
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b2`
- 规格：`docs/tasks/2026-12-22-phase-b2-storyboard/02-spec.md`
- 执行方式：Agent A / B / C 并行实现，Agent D 串行验收（测试与报告）

## 代理拆分表

| 角色 | 文件范围 | 完成状态 |
| --- | --- | --- |
| Agent A（并行） | `backend/studio/storyboard.py`、`backend/studio/storyboard_jobs.py`、`backend/studio/brain_tasks.py`、`backend/studio/prompts/episode_shot_plan.md`、`backend/studio/casting_jobs.py`、`backend/studio/brain_jobs.py` | 完成 |
| Agent B（并行） | `backend/routers/studio/storyboard.py`、`backend/routers/studio/_common.py`、`backend/routers/studio/__init__.py`、`backend/studio/store.py`、`backend/studio/spend.py`、`backend/studio/recovery.py`、`backend/studio/casting.py`、`backend/tests/test_phase_b1_studio_prep.py`（仅 L234–235 授权例外路由子集演进） | 完成 |
| Agent C（并行） | `frontend/lib/studio-storyboard.ts`、`frontend/components/studio/StoryboardQuoteDialog.tsx`、`frontend/components/studio/StoryboardShotCard.tsx`、`frontend/components/studio/StoryboardStage.tsx`、`frontend/components/studio/StudioWorkbench.tsx` | 完成 |
| Agent D（串行） | `backend/tests/test_phase_b2_storyboard.py`、`docs/tasks/2026-12-22-phase-b2-storyboard/03-report.md`、必要的白名单内最小修复：无 | 完成 |

---

## 变更总结

### 1. 修改/新增了哪些文件（完整列表）

**新增（9 个）**

- `backend/studio/storyboard.py`（Agent A）
- `backend/studio/storyboard_jobs.py`（Agent A）
- `backend/routers/studio/storyboard.py`（Agent B）
- `frontend/lib/studio-storyboard.ts`（Agent C）
- `frontend/components/studio/StoryboardQuoteDialog.tsx`（Agent C）
- `frontend/components/studio/StoryboardShotCard.tsx`（Agent C）
- `frontend/components/studio/StoryboardStage.tsx`（Agent C）
- `backend/tests/test_phase_b2_storyboard.py`（Agent D）
- `docs/tasks/2026-12-22-phase-b2-storyboard/03-report.md`（Agent D，本文件）

**修改（12 个）**

- `backend/studio/brain_tasks.py`（Agent A）
- `backend/studio/prompts/episode_shot_plan.md`（Agent A）
- `backend/studio/casting_jobs.py`（Agent A）
- `backend/studio/brain_jobs.py`（Agent A）
- `backend/routers/studio/_common.py`（Agent B）
- `backend/routers/studio/__init__.py`（Agent B）
- `backend/studio/store.py`（Agent B）
- `backend/studio/spend.py`（Agent B）
- `backend/studio/recovery.py`（Agent B）
- `backend/studio/casting.py`（Agent B）
- `backend/tests/test_phase_b1_studio_prep.py`（Agent B，仅 §3.1.6 授权的 L234–235 所在断言块改为 B1 五个子路由模块精确集合断言 + `len(mounted) >= 78`）
- `frontend/components/studio/StudioWorkbench.tsx`（Agent C）

Agent D 未修改任何 A / B / C 白名单业务或前端文件，也未修改任何其他既有测试或受保护文件；未提交 Git。

### 2. 实现了哪些功能（后端 / 前端 / 测试要点）

**后端**

- `brain_tasks.py`：`episode_shot_plan` 硬校验改为显式 `available_asset_ids=[]` 时 `allowed=set()`，拦截非空 `asset_ids` 与非空 `speaker_item_id`；`single_shot=True` 且镜头数 != 1 时追加硬错误。
- `prompts/episode_shot_plan.md`：新增「单镜重拆模式」章节（`single_shot: true`、`target_shot`、`prev_shot` / `next_shot`、`author_instruction`，只输出 1 个 `no=1` 替换镜头，保持衔接并遵守全部基础规则与白名单）。
- `casting_jobs.py`：新增可 monkeypatch 的 `_generate_keyframe`；`_run_image` 按 `params.purpose == "keyframe"` 分派到 `_run_keyframe_image`；`_commit_asset` 支持 `item_id` 覆盖；关键帧任务校验归属/画幅/参考图（去重 ≤ 4，单帧提示词），写入 `studio_assets(role='keyframe', item_id=shot_id, version_no 递增)`，在同一写事务中更新任务成功状态并回写 `studio_shots.keyframe_asset_id` 与 `draft -> keyframe_ready`。
- `brain_jobs.py`：`_background` 解析 `params.image_asset_ids` → 本地 `Path` 列表传给 `run_brain(images=...)`；`frame_qc` 成功后在同一写事务内将 `job_id / model / output(四项) / warnings / checked_at` 合并写入关键帧资产 `meta_json["frame_qc"]`；补充 `_final_attempt_id`。
- `storyboard_jobs.py`：整集拆镜 / 交叉审核 / 单镜重拆占位安全编排：`sb_shot` / `sb_review` 占位仅在激活时 CAS 改为 `brain`；拆镜失败时取消审核占位并清零预留（`cancelled` / `review_not_needed`），保留旧镜头；成功后规格化白名单镜头、落库、重算 lint、写回 `studio_storyboards`（含 `review_json`）；单镜重拆保持原 `shot_no`、清空过期关键帧/视频引用、`status='draft'`、保留旧 `studio_assets`、重算 lint；提供 `schedule_plan` / `schedule_shot_regen` / `run_plan` / `run_shot_regen` / `cancel_quote_placeholders`。
- `storyboard.py`：分镜概览、单集详情、整集拆镜报价/开始、人工微调、单镜重拆报价/开始、关键帧报价/开始/版本选择、按需 `frame_qc` 报价/开始、批量视频报价/开始、批准分镜共 15 个业务入口；G1/风格/G0 门禁、15 分钟报价、单次确认原子预留、关键帧/视觉模型 USD/CNY 报价、wan 首帧合规、时长下限、提示词校验、视频任务 fingerprint/`confirmed_day`/`reserved_cny` 写入与 `studio_shots.video_job_id` 绑定。
- 路由与账本/恢复/隔离：新增 15 条 `/studio` 路由（全部 `studio_user` + `_guarded`，总数 78→93）；`spend.brain_month_used` 计入 `sb_shot` / `sb_review`；`store.finish_download` 同事务回写 `studio_shots.video_asset_id` 与 `video_ready`（`approved` 保持）；`casting._JOBS_FILTER` 排除 `item_id IS NULL` 的关键帧任务（`/casting` 响应形状不变）；`recovery._recover_storyboards` 续跑已确认报价并只取消归档/已删项目占位；`studio_jobs` 保持 48 列。

**前端**

- `lib/studio-storyboard.ts`：完整 TS 类型、15 个请求函数、中文状态/类型/质检标签、金额/币种格式化、`storyboardInflight`、`storyboardKeyframeModelLabel`（`Seedream 5.5 · 2560×1440` / `1440×2560`）等。
- `StoryboardQuoteDialog.tsx`：复用 `BreakdownDialog` 与 `quoteRemainingSeconds`，支持 5 类分镜报价、混合 CNY/USD 展示、15 分钟倒计时、过期禁用、Seedream 5.5 画幅文案、零加粗。
- `StoryboardShotCard.tsx`：展示/内联编辑（`PATCH /shots/{id}`）、单镜重拆入口、`StudioAssetImage` 关键帧与多版本切换、参考上一镜开关、按需「看图质检」及 4 项结果、视频预览与 `uncertain` 关联任务号/释放及 `queued` 取消/`submitted|running` 重新查询。
- `StoryboardStage.tsx`：门禁提示与「前往②定妆」/「前往④镜头」跳转、分集选择、拆镜表单（知识库/交叉审核默认开）、模板/偏离/lint/must 优先审核展示、批量操作工具栏（关键帧/按需质检/视频/批准）、仅 `detail.inflight === true` 时 5 秒可见性感知轮询、错误/空态/加载/提示、零加粗。
- `StudioWorkbench.tsx`：`index === 2` 挂载 `StoryboardStage`，其余阶段与默认选中保持不变。

**测试（T1–T9 覆盖要点）**

- `backend/tests/test_phase_b2_storyboard.py` 使用独立临时 SQLite（`client` fixture）+ `b2` fixture、临时 `FIONA_STUDIO_DIR`、离线网络/DNS 守卫，monkeypatch 假导演提供方、假关键帧封装、假调度与假知识库，全程零外网、零真实付费、零 `.env` 读取、不依赖 Git 历史；新测试源码不含 Node 22 专属参数（原文未出现该参数串）。
- 后端用例覆盖 T1–T7；前端 T8 用 `test_novel_p2_r1.DRIVER` 在内存转译真实 TSX / lib，并 stub `/api/studio/...`；T9 静态扫描 4 个 `.tsx` 零加粗。

### 3. 与 02-spec.md 任务清单 4.1–4.7 及验收测试 T1–T9 的逐项对应

| 规格条目 | 实现落点 | 测试映射 |
| --- | --- | --- |
| 4.1 `brain_tasks.py` & `prompts/episode_shot_plan.md` | `available_asset_ids=[]` 显式白名单拦截、`single_shot` 仅 1 镜硬校验、提示词「单镜重拆模式」章节 | **T1**：`test_t1_hard_validation_and_episode_shot_plan_prompt`（含 `task_hard_errors` 0/1/2 镜、`validate_reply` 集成与提示词文件/`task_prompt` 检查） |
| 4.2 `casting_jobs.py` | `_generate_keyframe`、keyframe 分派、`_commit_asset(item_id=)`、`_run_keyframe_image/_commit_keyframe`、版本递增与 `studio_shots` 回写 | **T4**：`test_t4_keyframe_aspects_references_versions_selection_and_casting_isolation`（16:9/9:16 捕获 aspect 与落盘尺寸、G1 approved_asset_id 与上一镜关键帧、去重/截断 ≤4、版本递增、自动绑定、draft→keyframe_ready、`select_keyframe`、`/casting` 隔离、零自动 `frame_qc`） |
| 4.3 `brain_jobs.py` | `image_asset_ids` → 本地 `Path` 列表；`frame_qc` 成功写入关键帧资产 `meta_json["frame_qc"]`；预检失败 `rejected` 释放预留 | **T5**：`test_t5_frame_qc_qwen_and_claude_quotes_background_meta` 与 `test_t5_frame_qc_rejects_missing_cross_project_archived_and_releases_holds`（qwen/claude 两支报价、任务参数、images 本地 Path、四项结果/meta、缺关键帧/跨项目/他人 owner/归档拒绝与预留释放） |
| 4.4 `storyboard_jobs.py` | `sb_shot`/`sb_review` 占位激活、失败取消审核占位清零预留并保旧、审核成功写 `review_json`、单镜重拆保留 `shot_no`/清空过期引用/保留旧素材/重算 lint、归档防护与公开函数 | **T2**：`test_t2_plan_quote_start_review_ledger_and_failure_preserves_shots`、`test_t2_recovery_resumes_confirmed_quotes_and_cancels_archived`；**T3**：`test_t3_single_shot_regen_clears_refs_preserves_assets_and_failure_keeps_shot` |
| 4.5 `storyboard.py` | 15 个业务入口、门禁、报价确认/过期/在途拒绝、PATCH 校验+lint、单镜重拆、关键帧、按需 `frame_qc`、视频报价/开始、批准分镜 | **T2/T3/T4/T5/T6/T7** 对应测试（报价确认一次/过期/在途拒绝、USD 月额度、patch 校验与 lint 持久化、关键帧与视频报价/开始、原子回写、批准 409/approved、越权与跨项目） |
| 4.6 Agent B（spend/store/casting/recovery/routes） | `brain_month_used` 计入 `sb_shot`/`sb_review`；`finish_download` 同事务回写镜头；`_JOBS_FILTER`；`_recover_storyboards`；15 条路由、78→93、48 列不变 | **T2** USD 月额度（预留与结算两段）与恢复；**T4** `/casting` 隔离；**T6** `finish_download` 原子回写与回滚；**T7** 15 条路由 404、`len==93`、48 列、DELETE 409、跨项目拒绝 |
| 4.7 Agent C（前端 5 个文件） | 15 个请求函数与类型/标签、5 类报价弹窗与画幅/倒计时、镜头卡编辑/重拆/关键帧/按需质检/视频安全操作、阶段门禁/分集/表单/批量/轮询、Workbench 挂载 | **T8**：`test_t8_lib_request_shapes_and_helpers`、`test_t8_workbench_storyboard_stage_polling_episode_quote_gate`、`test_t8_storyboard_quote_dialog_components_translations_and_confirm`；**T9**：`test_t9_static_no_bold_redline` |

**T1–T9 覆盖对照**

- **T1**：`test_t1_hard_validation_and_episode_shot_plan_prompt` —— 覆盖显式空 `available_asset_ids` 拦截非空 `asset_ids` 与 `speaker_item_id`、`single_shot=True` 输出 0/2 镜被 `task_hard_errors` 拦截、提示词「单镜重拆模式」与关键字段。
- **T2**：`test_t2_plan_quote_start_review_ledger_and_failure_preserves_shots`、`test_t2_recovery_resumes_confirmed_quotes_and_cancels_archived` —— 覆盖报价确认一次/过期拒绝/有在途拆镜拒绝、通用 confirm 不会误确认字典报价、`sb_shot` 成功后 `studio_storyboards`+`studio_shots`+lint 落盘与 `sb_review` 激活写 `review_json`、`sb_shot` 失败取消 `sb_review` 占位并清零预留保留旧镜头、`sb_shot`/`sb_review` 计入 USD 月额度（预留与结算）、`recovery._recover_storyboards()` 续跑 confirmed 报价并在归档项目只取消占位、关闭开关不调度。
- **T3**：`test_t3_patch_shot_validation_and_lint_persistence`、`test_t3_single_shot_regen_clears_refs_preserves_assets_and_failure_keeps_shot` —— 覆盖 `gen_duration_s >= edit_duration_s`、跨项目/孤儿/未定妆 `asset_ids` 拒绝、无关键帧/无视频状态前置 409、lint 重算持久化、单镜重拆保持原 `shot_no`/清空 keyframe+videoid 引用/status draft/保留旧 `studio_assets`/重算 lint、失败不改镜头。
- **T4**：`test_t4_keyframe_aspects_references_versions_selection_and_casting_isolation` —— 覆盖 16:9→2560x1440、9:16→1440x2560（捕获 aspect 与落盘尺寸）、默认 G1 `approved_asset_id`、可选上一镜关键帧且去重/截断 ≤4、`studio_assets(role='keyframe', item_id=shot_id)` 版本递增、`studio_shots.keyframe_asset_id` 自动绑定与 `draft→keyframe_ready`、`select_keyframe` 切换版本及越权 404、`casting.state()` `jobs` 不含 `item_id IS NULL` 关键帧任务且 `/casting` 形状不变、关键帧完成后零自动 `frame_qc`。
- **T5**：`test_t5_frame_qc_qwen_and_claude_quotes_background_meta`、`test_t5_frame_qc_rejects_missing_cross_project_archived_and_releases_holds` —— 覆盖 qwen 视觉（CNY，`qwen3-vl-plus`）与 claude BYOK（USD，`claude-sonnet-5-5`）报价、`start_frame_qc` 插入 `kind='brain', task='frame_qc', status='queued'` 及 params 四键、`brain_jobs._background` 传本地 `Path` 列表、meta `frame_qc` 五项（`job_id`/`model`/四项 `output`/`warnings`/`checked_at`）且保留既有 meta、缺关键帧/跨项目资产/他人 owner/归档资产在报价或预检被拒并释放预留（`status=rejected`、reserved 归零、不调用适配器）。
- **T6**：`test_t6_video_quote_validation_keyframe_wan_duration_and_prompt`、`test_t6_video_start_finish_download_atomic_and_approve_storyboard` —— 覆盖缺关键帧 409、wan 透明确认与尺寸 240–8000 校验（spy `storage.validate_wan_image` 调用与 seedance 不调用）、seedance ≥4 秒与 wan ≥2 秒下限、提示词为空拒绝、`start_videos` 写入 `kind='i2v'`（fingerprint/`confirmed_day`/`reserved_cny`/params 正确）并绑定 `studio_shots.video_job_id`、`finish_download` 同事务回写 `video_asset_id` 与 `video_ready`（`approved` 保持 `approved`）并验证失败回滚、缺视频 `approve_storyboard` 409 列出缺镜镜号、齐备后 `status='approved'`。
- **T7**：`test_t7_authz_route_set_columns_delete_conflict_and_cross_project` —— 覆盖另一账号对全部 15 条新路由（合法 GET/PATCH/POST 请求体）均 404 + `private, no-store`、outsider/匿名 404、跨项目 `asset_id`/`shot_id` 拒绝、有在途分镜任务时 `DELETE /studio/projects/{pid}` 409、`studio_jobs` 严格 48 列、`routers.studio.router.routes` 总数精确 93 且 15 条新路由全在集合中。
- **T8**：`test_t8_lib_request_shapes_and_helpers`、`test_t8_workbench_storyboard_stage_polling_episode_quote_gate`、`test_t8_storyboard_quote_dialog_components_translations_and_confirm` —— 覆盖 15 个 lib 请求 URL/method/body 形状与辅助函数、`AccountStudioWorkbench` 切 tab 2 挂载 `StoryboardStage` 与 `onSelectStage` 切换 ①②④、Stage 仅 `inflight===true` 开启 5 秒轮询、`visibilitychange` 隐藏停轮询/显示恢复、终态停止、分集切换、报价弹窗流程（报价→确认→开始→刷新→关闭）、门禁文案/待定妆条目/前往②定妆与④镜头跳转、5 类报价弹窗标题/确认文案/15 分钟/混合币种/Seedream 5.5 画幅/过期禁用/倒计时清理。
- **T9**：`test_t9_static_no_bold_redline` —— 正则大小写与属性形式扫描 `StoryboardQuoteDialog.tsx`、`StoryboardShotCard.tsx`、`StoryboardStage.tsx`、`StudioWorkbench.tsx`，确认零 `font-bold`/`font-semibold`/`font-medium`/`font-extrabold`/`font-black`、零 `font-weight`/`fontWeight` ≥600 或 bold/bolder、零 `<b>`/`<strong>`。

### 4. 实际运行过的测试/检查命令与精确输出

> 全部验收命令串行执行；命令 2 的 `NODE_OPTIONS` 仅为命令行临时环境变量，未写入任何测试源码。

1. 先行单独验证新测试文件：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py -q`
   - 结果：`15 passed, 46 warnings in 4.18s`（rc=0，0 failed，0 skipped）。

2. 验收命令 1：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_*.py -q`
   - 结果：`1899 passed, 46 warnings in 92.34s (0:01:32)`（rc=0，0 failed，0 skipped；warnings 为既有 slowapi `asyncio.iscoroutinefunction` DeprecationWarning）。

3. 验收命令 2（本机 Node `v26.15.1`）：
   - 命令：`cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py -q`
   - 结果：`102 passed, 46 warnings in 18.58s`（rc=0，0 failed，0 skipped；无需修改旧测试）。

4. 验收命令 3（全量后端）：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -n auto --dist worksteal -q`
   - 结果：`9051 passed, 864 warnings in 92.43s (0:01:32)`（rc=0，0 failed，0 skipped；warnings 为既有依赖 DeprecationWarning）。

5. 验收命令 4（Python 字节码编译）：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q .`
   - 结果：无输出，`rc=0`。

6. 验收命令 5（前端检查与构建）：
   - 命令：`cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`
   - 结果：`rc=0`。
     - `npx tsc --noEmit`：0 errors（无输出）。
     - `npm run lint -- --max-warnings=38`：`✖ 25 problems (0 errors, 25 warnings)`，25 条 warnings 均位于既有 `frontend/app/page.tsx` 与 `frontend/app/plaza/page.tsx`；本次新增/改动的 5 个前端文件 0 warnings。
     - `npm run build`：`✓ Compiled successfully`、`Finished TypeScript`、`Generating static pages using 17 workers ... (20/20)`，全部页面构建通过；stderr 仅 Node `DEP0205` 弃用提示。

**Bug 修复记录**

- 未发现需修复的跨模块衔接 bug；Agent D 未修改任何 A/B/C 白名单实现文件。测试文件编写过程中的调试（例如前端探针需要同时替换 `agents.apiJson` 与 `auth.apiFetch` 才覆盖 driver 的 mock 路径、测试夹具唯一索引避让等）仅涉及新测试文件本身，不涉及业务代码。

### 5. 未完成或需人工确认的地方

- 本次 Agent D 范围内无未完成项；全部验收命令均返回 0 failed / 0 skipped / rc=0。
- T5 的 Claude BYOK 分支通过 monkeypatch `brain.provider_options` 构造 available BYOK 选项，并通过 monkeypatch `brain.get_provider` 注入离线假适配器验证 `images=` 本地 Path 与落盘；未调用真实 Anthropic SDK 或真实网络。
- T8 全部为 `test_novel_p2_r1.DRIVER` 内存转译与内存 API stub 的纯 JS 仿真，不启动真实浏览器或 Next.js 运行时；`npm run build` 另验证生产构建通过。
- 本机 Node 为 `v26.15.1`（规格说明 GitHub CI 为 Node 20）；命令 2 已在命令行临时设置环境变量下通过，旧测试未作修改。
- 前端 lint 既有 25 条 warning 不在本次改动文件内；阈值 `--max-warnings=38` 通过，未新增依赖、未执行 `npm install`。
- 全程未读取 `.env` / `.env.local` 或真实密钥，未执行 `git commit` / `merge` / `push`，未调用 `subagent` / `subagent_fork` / `workflow`。

---

## Round 2 返修（针对 `04-review.md` 三项必须修复项）

- 返修日期：2026-12-23（北京 CST）
- 参照报告：`docs/tasks/2026-12-22-phase-b2-storyboard/04-review.md`
- 权威规格：`docs/tasks/2026-12-22-phase-b2-storyboard/02-spec.md`
- 执行方式：F1（后端）与 F2（前端）并行修复，F3（测试与报告）串行收尾；因初轮 F3 发现 F1 残留查询缺陷，F1b 补修 `backend/studio/storyboard.py`，再由 F3b 严格串行复跑三条验证命令并更新本小节为最终结果。F3 / F3b 未修改任何实现、前端、受保护文件、`04-review.md` 或既有其他测试，未执行 Git 提交/合并/推送，未读取 `.env` / `.env.local`，未调用 `subagent` / `subagent_fork` / `workflow`。

### Round 2 代理拆分表

| 角色 | 文件范围 | 完成状态 |
| --- | --- | --- |
| F1（后端返修） | 仅 `backend/studio/storyboard.py` | 复核项 #1/#2 后端修复已落地；初轮 F3 验证发现部分列 `SELECT studio_jobs` 残留缺陷，已移交 F1b 补修 |
| F1b（后端补修） | 仅 `backend/studio/storyboard.py` | 完成（将 `_episode_inflight`、`_plan_review_inflight`、`_shot_inflight_conflict` 3 处部分列查询改为 `SELECT * FROM studio_jobs`，`py_compile` 通过；F3b 复跑验证通过） |
| F2（前端返修） | 仅 3 个前端文件：`frontend/lib/studio-storyboard.ts`、`frontend/components/studio/StoryboardShotCard.tsx`、`frontend/components/studio/StoryboardStage.tsx` | 完成（复核项 #2 前端释放入口与 #3 报价模型显示均已落地并实测通过） |
| F3（测试与报告） | 仅 `backend/tests/test_phase_b2_storyboard.py`（仅新增断言/用例，未删改既有测试意旨）、`docs/tasks/2026-12-22-phase-b2-storyboard/03-report.md`（仅追加本 Round 2 小节） | 初轮完成（新增 10 个用例 + T6 增补断言；初轮 1 个用例因 F1 残留缺陷失败，已如实记录） |
| F3b（复跑与报告收尾） | 仅 `docs/tasks/2026-12-22-phase-b2-storyboard/03-report.md`；复跑未发现测试自身问题，未修改 `backend/tests/test_phase_b2_storyboard.py` | 完成（三条验证命令严格串行复跑全部通过：0 failed / 0 skipped，rc=0；报告更新为最终实测输出） |

### 针对 `04-review.md` 必须修复项 #1/#2/#3 的修复落点与测试覆盖映射

| 复核必须修复项 | 修复落点 | 新增/增补测试覆盖 |
| --- | --- | --- |
| #1 `i2v`「下载中」（`status='succeeded' AND result_asset_id IS NULL`）漏判在途 | F1 `backend/studio/storyboard.py`：`_job_auto_inflight()` 纳入 `kind='i2v' AND status='succeeded' AND result_asset_id 为空`；`get_episode_storyboard()` 的 `inflight_jobs` SQL 纳入该条件；`_ensure_no_inflight_video()` 与 `_shot_inflight_conflict()` 同步冲突 409 | 增补既有 `test_t6_video_start_finish_download_atomic_and_approve_storyboard`：两个 `i2v` 任务进入 `succeeded / result_asset_id=None` 后，`GET /storyboard` 返回 `inflight is True`；再次 `quote_videos` 返回 409 且文案含「在途视频任务」；同镜 `quote_shot_regen` 返回 409；`store.finish_download` 落盘第一条后 `inflight` 仍为 `True`，两条均 `downloaded` 后 `inflight is False`，详情镜头 `video_asset_id` 与 `studio_shots.video_asset_id` 均绑定 |
| #2 `uncertain` 核对释放闭环缺失 + 后端未拦冲突覆盖 + 任务失联/锁死删除 | F1 `backend/studio/storyboard.py`：`_episode_inflight` / `_plan_review_inflight` / `_keyframe_inflight_for_shot` / `_qc_inflight_for_shot` / `_ensure_no_inflight_video` / `_shot_inflight_conflict` 六处纳入 `uncertain` 阻塞；`get_episode_storyboard` 仅自动推进任务时 `inflight=True`（纯 `uncertain` 为 `False`），`active_plan_job` / `active_review_job` 透出 `uncertain/failed/rejected/invalid_output`，新增每镜 `regen_job`，`keyframe_job` / `qc_job` 优先暴露 `uncertain` 再在途再回落；F1b 补齐 `_episode_inflight` / `_plan_review_inflight` / `_shot_inflight_conflict` 的 `SELECT * FROM studio_jobs`。F2 `frontend/lib/studio-storyboard.ts` 增加 `StoryboardShot.regen_job`；`StoryboardStage.tsx` 整集拆镜/交叉审核 `uncertain` 提示与「确认未扣费释放」按钮并调用 `handleReleaseJob` + 刷新；`StoryboardShotCard.tsx` 关键帧/看图质检/单镜重拆 `uncertain` 提示与「确认未扣费释放」按钮、关键帧 `queued` 取消 | 后端：`test_t2_plan_uncertain_inflight_conflicts_release_and_delete`、`test_t2_review_uncertain_inflight_conflicts_release_and_delete`、`test_t3_regen_uncertain_release_requote_and_delete`、`test_t4_keyframes_uncertain_priority_release_requote_and_delete`（`versions=2` 前一条 uncertain 后一条 succeeded 多版本优先级 + 释放后回落）、`test_t4_keyframes_multiple_uncertain_release_next_then_fallback`（释放当前 uncertain 后继续暴露下一条 uncertain 再回落）、`test_t5_frame_qc_uncertain_inflight_conflicts_release_and_delete`；均验证对应重复报价/start 返回 409 且文案含「结果不确定/核对账单/释放」、`reserved` 归零且状态 `released`、释放后可重新报价、全部 uncertain 清理后 `DELETE /studio/projects/{pid}` 返回 200；另 `test_t3_regen_uncertain_inflight_conflicts` 覆盖单镜重拆冲突 409（F3b 复跑已通过）。前端 T8：`test_t8_storyboard_shot_card_uncertain_release_and_queued_cancel`（ShotCard 三类 uncertain 均渲染按钮并实际发出 `POST /api/studio/jobs/{id}/release`、body `{"not_charged":true}`；关键帧 `queued` 取消发出 `/cancel`）、`test_t8_storyboard_stage_plan_review_uncertain_release_refresh`（Stage 的 `active_plan_job`/`active_review_job` uncertain 提示、按正确 job id 释放并刷新，stub 同时覆盖 `agents.apiJson` 与 `auth.apiFetch`，组件全部 `close()` 且无残留 timers） |
| #3 `frame_qc` 报价弹窗模型错绑 `review_provider`（显示「关闭」/把 Claude 显示为千问） | F2 `frontend/lib/studio-storyboard.ts`：`StoryboardQuote` 补充可选 `provider` / `model`；`StoryboardStage.tsx` 的 `quoteModel` 改为优先读取报价 `provider/model` 与 `meta.provider/model`；`storyboard_frame_qc` 回落严格为 `detail.brain_provider === "claude" ? "claude" : "qwen"`，绝不使用 `review_provider`；`storyboard_videos` 读取报价 provider/resolution；`storyboard_plan` / `storyboard_shot_regen` 支持 `meta` provider/model 与 `use_review` 导演+审核信息 | T8：`test_t8_storyboard_frame_qc_quote_model_display` 经 `StoryboardStage` 真实「看图质检」报价流程（stub `quoteStoryboardFrameQc`）覆盖 5 组场景：`claude + review_provider=off`（报价顶部 provider/model）、`claude + review_provider=qwen`（仅 `meta` provider/model）、`claude + review_provider=off`（报价缺 provider/model 的严格回落）、`qwen`、`deepseek`；断言 Stage 传入 `StoryboardQuoteDialog` 的 `model` 与弹窗渲染文本分别为 `Claude · claude-sonnet-5-5` / `Claude` / `千问 · qwen3-vl-plus`，不得出现「模型：关闭」或把 Claude 显示为「模型：千问」；并执行一次确认开始流程确认 `POST /api/studio/storyboards/sb-1/frame-qc/start` body `{"quote_id":"q-qc"}` 且弹窗关闭 |

### 新增测试清单

- T6 增补（既有 `test_t6_video_start_finish_download_atomic_and_approve_storyboard` 内仅新增断言，未改既有测试意旨）：`i2v` 下载中 `inflight=True`、`quote_videos`/`quote_shot_regen` 409、`finish_download` 后 `inflight=False` 与 `video_asset_id` 绑定。
- `test_t2_plan_uncertain_inflight_conflicts_release_and_delete`（整集拆镜 uncertain：`inflight=False`、`active_plan_job.id` 暴露、quote/start 409、USD 月额度释放归零、释放后可再报价、DELETE 200）。
- `test_t2_review_uncertain_inflight_conflicts_release_and_delete`（交叉审核 uncertain：`inflight=False`、`active_review_job.id` 暴露、quote/start 409、USD 月额度释放归零、释放后可再报价、DELETE 200）。
- `test_t3_regen_uncertain_inflight_conflicts`（单镜重拆 uncertain：`inflight=False`、`shot.regen_job.id/status`、quote/start 409；F3b 复跑已通过）。
- `test_t3_regen_uncertain_release_requote_and_delete`（单镜重拆 uncertain 释放→预留归零/`released`→重新报价 200→DELETE 200 的闭环，通过）。
- `test_t4_keyframes_uncertain_priority_release_requote_and_delete`（`versions=2` 前一条 uncertain 后一条 succeeded：`inflight=False`、`shot.keyframe_job` 优先暴露 uncertain 而非后一条 succeeded、quote/start 409、释放后回落 succeeded、重新报价 200、DELETE 200）。
- `test_t4_keyframes_multiple_uncertain_release_next_then_fallback`（`versions=3` 两条 uncertain + 一条 succeeded：逐条释放，刷新依次暴露下一条 uncertain，全部释放后回落 succeeded，且仍阻塞报价/DELETE 直至释放完毕）。
- `test_t5_frame_qc_uncertain_inflight_conflicts_release_and_delete`（看图质检 uncertain：`inflight=False`、`shot.qc_job.id/status`、quote/start 409、释放后重新报价 200、DELETE 200）。
- `test_t8_storyboard_shot_card_uncertain_release_and_queued_cancel`（ShotCard 关键帧/质检/重拆 uncertain 释放按钮与接口/body 断言；关键帧 queued 取消；组件与 timers 清理）。
- `test_t8_storyboard_stage_plan_review_uncertain_release_refresh`（Stage 整集拆镜/交叉审核 uncertain 提示、释放按钮调用正确 job id 并刷新、`onChanged` 触发、组件与 timers 清理）。
- `test_t8_storyboard_frame_qc_quote_model_display`（Stage 报价弹窗 `quoteModel` 5 场景与确认流程）。
- 测试源码仍不含 Node 22 专属参数串（Python 全文扫描 0 命中）。

### F1b 补修原因与 F3b 复跑结论

- **初轮唯一失败**：`backend/tests/test_phase_b2_storyboard.py::test_t3_regen_uncertain_inflight_conflicts`。
- **根因**：`backend/studio/storyboard.py` 的 `_shot_inflight_conflict` 等 3 处使用部分列 `SELECT studio_jobs`（仅选 `id,kind,task,status,quote_id,params_json,parent_job_id` 等列）。当查询命中 `kind='brain'` 的行时，`backend/studio/store.py` 的 `_row()` 读取 `result["brain_provider"]`，因所选列缺少 `brain_provider` 抛出 `KeyError: 'brain_provider'`；FastAPI 将异常转为 500，而不是预期的 409 冲突文案。
- **F1b 修复**：将 `backend/studio/storyboard.py` 中 `_episode_inflight`、`_plan_review_inflight`、`_shot_inflight_conflict` 3 处查询改为 `SELECT * FROM studio_jobs`（不再缺列），并通过 `py_compile` 检查。
- **F3b 复跑**：发现 F1b 修改已落在 `backend/studio/storyboard.py`（3 处均为 `SELECT * FROM studio_jobs`）；复跑三条验证命令全部通过，测试文件本身无问题、F3b 未修改 `backend/tests/test_phase_b2_storyboard.py`，也未改动任何实现/前端/受保护文件/`04-review.md`。

### 三条验证命令最终精确输出（F3b 严格串行复跑：先两条 pytest，后前端 tsc/lint；未并行）

> 命令 2 的 `NODE_OPTIONS` 仅为命令行临时环境变量，未写入任何测试源码。

1. **命令 1（工作室全套后端 + 前端仿真回归）**
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_*.py -q`
   - 实测结果：`1909 passed, 46 warnings in 93.28s (0:01:33)`，`rc=0`（0 failed，0 skipped；46 warnings 为既有 slowapi `asyncio.iscoroutinefunction` DeprecationWarning，来自 `tests/test_phase_b2_storyboard.py`）。
   - 初轮失败的 `test_t3_regen_uncertain_inflight_conflicts` 本次已通过。

2. **命令 2（Node 20 纯 JS 仿真回归；命令行临时注入 `NODE_OPTIONS=--no-experimental-strip-types`）**
   - 命令：`cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py -q`
   - 实测结果：`112 passed, 46 warnings in 21.20s`，`rc=0`（0 failed，0 skipped；46 warnings 同为既有 slowapi DeprecationWarning）。
   - 初轮失败用例已通过；全部新增 T8 前端用例（ShotCard/Stage 释放与 frame_qc 模型显示）保持通过。

3. **命令 3（前端 TypeScript 类型检查与 ESLint）**
   - 命令：`cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38`
   - 实测结果：`rc=0`。
   - `npx tsc --noEmit`：无输出，0 errors。
   - `npm run lint -- --max-warnings=38`：`✖ 25 problems (0 errors, 25 warnings)`；25 条 warning 均位于既有文件 `frontend/app/page.tsx`（24 条）与 `frontend/app/plaza/page.tsx`（1 条），本次改动/新增前端文件 0 warning。

### 5. 未完成或需人工确认项（Round 2 最终状态）

1. **无残留失败**：F1b 已将 `backend/studio/storyboard.py` 3 处部分列查询改为 `SELECT * FROM studio_jobs`，初轮残留缺陷已消除；F3b 复跑三条验证命令全部通过（命令 1：1909 passed / 0 failed / 0 skipped，rc=0；命令 2：112 passed / 0 failed / 0 skipped，rc=0；命令 3：tsc 0 errors，eslint 25 条既有 warning、0 errors，rc=0）。
2. **无新增未完成项**：Round 1 小节列出的既有说明（T5 Claude BYOK 分支为离线假适配器、T8 为内存转译仿真、本机 Node `v26.15.1`、lint 既有 25 条 warning 均不在本次改动文件内、全程未读取 `.env`/`.env.local`、未提交 Git、未调用 `subagent`/`subagent_fork`/`workflow`）继续有效；F3b 未修改测试文件、实现文件、受保护文件或 `04-review.md`。
