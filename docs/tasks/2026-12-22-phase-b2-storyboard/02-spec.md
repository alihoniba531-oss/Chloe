# 抓手 B2（WO4 `③分镜` 完整闭环）技术规格

- 日期：2026-12-22（美东 EST）/ 2026-12-23（北京 CST）
- 分支：`feat/phase-b2-storyboard`
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b2`
- 基线提交：`515a305d8ba5176e65f82382825b3d34800830e4`（已含抓手 A、抓手 B1 及 2 条 CI 测试脚本修复）
- 分级：L3（`③分镜` 完整端到端产品闭环，含付费调用编排与多表联动；规格已获用户确认）

---

## 1. 产品目标与使用场景

点亮短片工作室 `StudioWorkbench` 的 `③分镜` 页签，打通从「分集 + G1 定妆」到「分镜表 → 关键帧 → 批量提交视频并自动回写」的完整闭环：

1. 作者进入 `③分镜` 查看分集列表、每集 G1 就绪度与分镜进度；若前置门禁（G0 / 开工设置 / 风格 / 本集 G1）未满足，显示缺失条目并支持一键跳转 `②定妆`。
2. 选集后配置拆镜标签、目标时长、视频模型、是否启用本地导演知识库（`use_kb`）、是否启用交叉审核（`use_review`），经「报价 → 15 分钟内确认 → 原子预留」生成整集分镜；生成后自动执行规则 `lint` 与可选交叉审核并落盘。
3. 作者可逐镜微调字段（自动校验 `gen_duration_s >= edit_duration_s` 与 G1 条目归属并重算 `lint`），也可对单镜发起带修改指令的「单镜重拆」（同样走报价确认，写回原 `shot_no` 并清空过期关键帧/视频引用，保留旧素材文件）。
4. 作者可单镜或批量勾选镜头，按项目画幅（`16:9` → `2560x1440`、`9:16` → `1440x2560`）与 G1 三视图参考图（可选上一镜关键帧）批量生成 **Seedream 5.5** 关键帧；多版本可切换选定，生成的 PNG 已在 B1 去透明底兼容万相 3.0。
5. **按需看图质检（`frame_qc`）**：关键帧生成完成后**绝不自动调用** `frame_qc`；仅在作者主动点击单镜或批量「看图质检」并确认报价后执行，结果（4 项：`structure` / `materials` / `physics` / `realistic_frontal_face`）落盘至对应关键帧资产 `meta_json["frame_qc"]`。
6. 作者可单镜或批量将已具备关键帧的镜头提交至现有 `④镜头` 调度器（`wan` 万相 3.0 / `seedance` Seedance 2.5）；视频下载完成后由 `finish_download` 同一写事务原子回写 `studio_shots.video_asset_id` 与状态。
7. 当本集至少 1 镜且全部镜头已有 `video_asset_id` 时，作者可点击「批准分镜」锁定 `status='approved'`，为后续 B3（WO5 `⑤成片`）铺路。

---

## 2. 现状事实（从基线 `515a305` 实测确认）

- `studio_jobs` 列数：**48 列**（严格冻结，严禁新增列）。
- `studio_storyboards` 列数：18 列；`studio_shots` 列数：26 列；`studio_renders` 列数：19 列（均已由 B1 建立）。
- `backend/routers/studio/` 当前路由数：**78 条**（`projects` / `breakdown` / `casting` / `kb` / `clips`）。
- `studio_assets` 存在唯一索引 `idx_studio_assets_item_version ON studio_assets(item_id,role,version_no) WHERE item_id IS NOT NULL`；关键帧采用 `item_id=shot["id"]`、`role="keyframe"`、`version_no` 自动递增 `1..N`，与定妆图 `role="sheet"` 及试听 `role="audition"` 互不冲突。
- `studio.store.confirm_quote` 拒绝非 list 形状的 `items_json`（返回 `409`），因此字典形状的 5 类分镜报价无法被通用 `/quotes/{qid}/confirm` 误确认。
- `studio.store.delete_project` 已按外键安全顺序清理 `studio_renders` / `studio_shots` / `studio_storyboards`，并拦截所有 `studio_jobs` 在途/待核对任务。
- `backend/studio/providers/image_seedream.py` 已默认使用 `doubao-seedream-5-5-261028`，提供 `generate_keyframe(prompt, *, aspect, reference_images)` 与 `ensure_opaque_png`。
- `backend/tests/test_studio_frontend_shell.py` 通过 `test_novel_p2_r1.DRIVER` 在内存转译 `StudioWorkbench.tsx`；`localRequire` 仅放行：`react`、`react/jsx-runtime`、`next/link`、`next/navigation`、`lucide-react`、`@/lib/agents`、`@/lib/auth`、`@/lib/config`、`@/components/Sidebar`、`@/components/Glaze`、`@/components/InkLandscape` 以及本地 `@/` 或 `.` 模块。
- 本地环境：Node `v26.15.1`；Python venv `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`；GitHub CI 运行 Node 20。

---

## 3. 全局硬约束与白名单

### 3.1 硬约束
1. **`studio_jobs` 严格冻结 48 列**，零 schema 变更、零新增列。
2. **统一付费安全账本**：整集拆镜（+可选交叉审核）、单镜重拆、批量关键帧、按需 `frame_qc`、批量视频提交，全部严格执行「先报价 → 15 分钟有效 → 单次确认原子预留 → 绝不自动重试，超时/断连/5xx 落 `uncertain` 保留预留等作者核对释放」。
3. **禁止自动 `frame_qc`**：任何生图路径（定妆或关键帧）不得自动触发 `frame_qc`。
4. **前端零加粗**：所有新增/修改 `.tsx` 严禁出现 `font-bold`、`font-semibold`、`font-medium`、`font-weight` ≥ 600、`<b>`、`<strong>`；视觉层次仅靠字号与灰度区分。
5. **中文界面 & 账号隔离 & 轮询纪律**：全部中文文案；加载图片统一走 `StudioAssetImage`；请求与异步回写统一走 `useAccountRequest(owner)` 防串号；仅在 `inflight === true` 时开启 5 秒可见性感知轮询。
6. **基线测试保护（含 B1 路由子集演进唯一授权例外）**：除 `backend/tests/test_phase_b1_studio_prep.py` 的 `test_t1_studio_router_package_exports_and_complete_route_set`（L234–235）外，严禁修改任何既有测试文件的输入、断言与夹具。该处唯一授权改为：
   - 保留 `assert len(OLD_STUDIO_ROUTES) == 75`、`assert OLD_STUDIO_ROUTES <= mounted`、`assert NEW_STUDIO_ROUTES <= mounted`、`assert mounted <= app_routes`；
   - 将精确相等断言 `mounted - OLD_STUDIO_ROUTES == NEW_STUDIO_ROUTES` 与 `len(mounted) == 78` 替换为：① 验证原 B1 五个子路由模块（`projects`、`breakdown`、`casting`、`kb`、`clips`，加上 `/studio` 前缀）的路由集合仍精确等于 `OLD_STUDIO_ROUTES | NEW_STUDIO_ROUTES`（78 条，防 B1 子包回归）；② `assert len(mounted) >= 78`（兼容 B2 新增 15 条及后续 B3 新增路由）。
   新测试统一放入 `backend/tests/test_phase_b2_storyboard.py`（其中 T7 负责精确断言 `len(mounted) == 93` 与全部 15 条新分镜路由），且测试源码不得硬编码 Node 22 专属参数 `--no-experimental-strip-types`。
7. **受保护文件严禁修改**：
   - `backend/tools/image_generation.py`
   - `backend/routers/chat.py`
   - `backend/studio/director_kb/cards/**`
   - `CLAUDE.md`
   - `frontend/package-lock.json`
   - `frontend/components/studio/CastingStage.tsx`
   - `frontend/components/studio/CastingQuoteDialog.tsx`
   - `frontend/components/studio/QuoteDialog.tsx`
   - 所有其他既有测试文件（`backend/tests/test_*.py`，唯一例外见 §3.1.6 的 `test_phase_b1_studio_prep.py` L234–235）
8. **安全红线**：不读取/打印/写入 `.env`、`.env.local` 或任何真实密钥；不引入新 npm/pip 依赖；不运行 `npm install`（工作树已 APFS 克隆 `frontend/node_modules`）。

### 3.2 允许改动/新增的文件白名单
**Agent A（后端业务与任务编排）**：
- 新增：`backend/studio/storyboard.py`
- 新增：`backend/studio/storyboard_jobs.py`
- 修改：`backend/studio/brain_tasks.py`
- 修改：`backend/studio/prompts/episode_shot_plan.md`
- 修改：`backend/studio/casting_jobs.py`
- 修改：`backend/studio/brain_jobs.py`

**Agent B（路由、账本、恢复、隔离）**：
- 新增：`backend/routers/studio/storyboard.py`
- 修改：`backend/routers/studio/_common.py`
- 修改：`backend/routers/studio/__init__.py`
- 修改：`backend/studio/store.py`
- 修改：`backend/studio/spend.py`
- 修改：`backend/studio/recovery.py`
- 修改：`backend/studio/casting.py`
- 修改（仅限 L234–235 路由子集演进例外，见 §3.1.6）：`backend/tests/test_phase_b1_studio_prep.py`

**Agent C（前端 `③分镜`）**：
- 新增：`frontend/lib/studio-storyboard.ts`
- 新增：`frontend/components/studio/StoryboardQuoteDialog.tsx`
- 新增：`frontend/components/studio/StoryboardShotCard.tsx`
- 新增：`frontend/components/studio/StoryboardStage.tsx`
- 修改：`frontend/components/studio/StudioWorkbench.tsx`

**Agent D（测试与报告，等待 A+B+C 完成后执行）**：
- 新增：`backend/tests/test_phase_b2_storyboard.py`
- 新增：`docs/tasks/2026-12-22-phase-b2-storyboard/03-report.md`
- 如有跨模块衔接 bug，仅限修复上述白名单文件。

---

## 4. 详细设计契约

### 4.1 `backend/studio/brain_tasks.py` & `prompts/episode_shot_plan.md`（Agent A）
1. 修复 B1 复核建议 #1：`episode_shot_plan` 在 `task_hard_errors` 中：
   - 原：`allowed = set(available) if isinstance(available, (list, set, tuple)) and available else None`
   - 改：`allowed = set(available) if isinstance(available, (list, set, tuple)) else None`
   - 当显式传入 `available_asset_ids=[]` 时，`allowed` 为空集合 `set()`，拦截一切非空 `asset_ids` 与非空 `speaker_item_id`。
2. 单镜重拆硬校验：当 `task == "episode_shot_plan"` 且 `inputs.get("single_shot") is True` 时，若 `len(output.get("shots") or []) != 1`，追加 `'$.shots 单镜重拆时必须只输出 1 个镜头'`。
3. 在 `episode_shot_plan.md` 末尾新增「单镜重拆模式」章节：当输入包含 `single_shot: true`、`target_shot`（原镜）、可选 `prev_shot` / `next_shot`、`author_instruction`（修改意见）时，只输出 1 个 `no` 为 `1` 的替换镜头，保持前后镜空间、光线、视线与动作衔接，并遵守全部基础规则与 `available_asset_ids` 白名单。

### 4.2 `backend/studio/casting_jobs.py`（Agent A）
1. 新增可 monkeypatch 薄封装：
   ```python
   async def _generate_keyframe(prompt: str, *, aspect: str, reference_images: list):
       from .providers.image_seedream import generate_keyframe
       return await generate_keyframe(prompt, aspect=aspect, reference_images=reference_images)
   ```
2. `_run_image(job, token)` 开头检查 `params = job.get("params") or {}`：若 `params.get("purpose") == "keyframe"`，分派至 `await _run_keyframe_image(job, token)`；否则保持现有定妆出图逻辑零变化。
3. `_commit_asset` 增加可选参数 `item_id: str | None = None`（默认回落 `job["item_id"]`），用于关键帧以 `item_id=shot["id"]`、`role="keyframe"` 落库并自动递增 `version_no`。
4. `_run_keyframe_image(job, token)` 完整契约：
   - 校验 `shot_id`、`storyboard_id` 存在；在读连接中查询 `studio_shots`、`studio_storyboards`、`studio_projects`（校验 `owner`、`project_id`、`archived=0`），缺失抛 `PreflightError`。
   - `aspect = params.get("aspect") or storyboard.get("aspect") or project.get("aspect") or "16:9"`；校验仅允许 `"16:9"` / `"9:16"`。
   - 读取 `reference_asset_ids = params.get("reference_asset_ids") or []`（去重，>4 抛 `PreflightError("too_many_references", ...)`），逐个校验 `store.get_asset` 归属本项目 `kind == "image"`（未归档）并经 `_reference_bytes(asset)` 转为 `<=1536px` PNG 字节。
   - 读取 `shot.asset_ids` 对应的 `studio_items` 与 `studio_bible` 信息（名称、类型、外形、`spec.locked_features`），结合 `project.style_json`、镜头景别/角度/`first_frame_prompt`、`extra_prompt` 及参考图说明，组装**单帧首帧提示词**（明确单幅电影画面构图，不拼三视图、不带文字水印、人物不直视镜头）。
   - 调用 `result = await _generate_keyframe(prompt, aspect=aspect, reference_images=images)`（自动按 `16:9`→`2560x1440`、`9:16`→`1440x2560` 且去 Alpha）。
   - 写事务提交资产（`kind="image"`, `source="generated"`, `role="keyframe"`, `item_id=shot["id"]`, `version_no` 自动递增，`meta` 含 `shot_id`/`storyboard_id`/`prompt`/`reference_asset_ids`/`size`/`aspect`/`provider`/`model`）。
   - 在写事务内同时更新 `studio_jobs`（`status="succeeded"`, `result_asset_id=asset["id"]`）并回写 `studio_shots`（`keyframe_asset_id=asset["id"]`、`status=CASE WHEN status='draft' THEN 'keyframe_ready' ELSE status END`、`updated_at=stamp`），前提项目未归档。

### 4.3 `backend/studio/brain_jobs.py`（Agent A）
1. `_background(jid)`：读取 `params = job.get("params") or {}`。若 `params.get("image_asset_ids")` 为非空列表，逐项调用 `store.get_asset(aid, job["owner"])` 并校验 `asset["project_id"] == job["project_id"]` 与 `asset["kind"] == "image"`，经 `storage.resolve_asset_path(asset)` 转为本地 `Path` 列表作为 `images` 传给 `run_brain(...)`。
2. 当 `job.get("task") == "frame_qc"` 且 `run_brain` 成功且 `params.get("keyframe_asset_id")` 为非空字符串时，在 `BEGIN IMMEDIATE` 事务内校验该资产属于本项目未归档图片，将以下对象合并写入 `studio_assets.meta_json["frame_qc"]`：
   ```json
   {
     "job_id": "<final_job_id>",
     "model": "<actual_model>",
     "output": { "structure": ..., "materials": ..., "physics": ..., "realistic_frontal_face": ... },
     "warnings": [...],
     "checked_at": "<utcnow ISO>"
   }
   ```
   若预检失败（图片缺失/已归档/越权），沿用现有 `except (BrainProviderError, HTTPException)` 将 `queued` 任务置为 `rejected`（释放预留，不发付费请求）。

### 4.4 `backend/studio/storyboard_jobs.py`（Agent A，新建）
复用 `kb_trial.py` 的占位安全模式：
- 拆镜任务初始 `kind='sb_shot'`，审核任务初始 `kind='sb_review'`；仅在激活那一刻在事务内 CAS 改为 `kind='brain'`。
- `sb_shot` 失败/拒绝/不确定/取消时，立即把关联的 `sb_review` 占位取消并清零 `reserved_amount`/`reserved_cny`（`status='cancelled', error_code='review_not_needed'`），绝不白发审核请求。
- 使用 `_final_attempt(owner, job_id)` 沿 `parent_job_id` 追踪 schema 修正子任务，确保拿到真实终态与输出。
- 归档项目防护：`cancel_quote_placeholders(quote_id)` 仅取消本报价下仍为 `queued` 的 `sb_shot`/`sb_review` 并清零预留，绝不发请求。
- 提供公开函数：
  - `schedule_plan(quote_id: str) -> None`
  - `schedule_shot_regen(quote_id: str) -> None`
  - `run_plan(quote_id: str) -> None`（异步可被测试直接 `await`）
  - `run_shot_regen(quote_id: str) -> None`（异步可被测试直接 `await`）
  - `cancel_quote_placeholders(quote_id: str) -> None`
- `run_plan(quote_id)` 流程：
  1. 校验报价 `status='confirmed'` 且 `items.kind == 'storyboard_plan'`；项目已删或归档 → `cancel_quote_placeholders`。
  2. 若 `shot_job` 仍为 `sb_shot/queued`，CAS 激活为 `brain` 并 `await brain_jobs._background(shot_job_id)`；然后等待终态 `_final_attempt`。
  3. 若终态不是 `succeeded`：取消 `review_job` 占位；将 `studio_storyboards.status` 置为 `"failed"`（**若分镜已有旧镜头，保留旧镜头绝不清空**）。
  4. 若终态是 `succeeded`：对 `output["shots"]` 逐条执行 `brain_tasks.normalize_shot`，去除不在 `studio_shots` 白名单内的多余字段（如旧 `no` 转为 `shot_no`，`dialogue` 字符串不入 `studio_shots` 列），调用 `storyboard_store.replace_shots`，调用 `director_kb.lint.lint_shots(shots, video_model=..., tags=...)`，更新 `studio_storyboards`（`template_id`, `deviations`, `lint`, `status="ready"`, `brain_job_id=final_shot_job["id"]`）。
  5. 若存在 `review_job_id` 且仍为 `sb_review/queued`：构建 `cross_review.build_inputs(source_text, normalized_shots, bible=..., adaptation_scale="适度")`，激活为 `brain/cross_review` 并执行 `brain_jobs._background(review_job_id)`；等待终态后把 `cross_review.review_record(final_review_job)` 写入 `studio_storyboards.review_json`（审核失败/不确定只记审核状态，绝不回滚主分镜 `ready` 状态）。
- `run_shot_regen(quote_id)` 流程：
  1. 校验报价 `status='confirmed'` 且 `items.kind == 'storyboard_shot_regen'`；项目已删或归档 → `cancel_quote_placeholders`。
  2. 激活 `sb_shot` → `brain` 并执行 `_background`，等待 `_final_attempt`。
  3. 成功后取 `output["shots"][0]`，经 `normalize_shot` 映射白名单字段，调用 `storyboard_store.update_shot(shot_id, owner, ...)`（**保持原 `shot_no` 不变**），同时强制清空过期引用：`keyframe_asset_id=None`、`keyframe_job_id=None`、`video_asset_id=None`、`video_job_id=None`、`status="draft"`（旧 `studio_assets` 保留不删），然后重算并更新 `studio_storyboards.lint_json`。
  4. 若失败：不改动原镜头内容，仅记录终态于 `studio_jobs` 供前端展示错误/释放。

### 4.5 `backend/studio/storyboard.py`（Agent A，新建）
所有入口先校验项目存在未归档且归属 `owner`（`404`）：
1. **`list_overview(pid, owner) -> dict`**：返回 `{"g0_approved", "setup_confirmed", "style_chosen", "aspect", "episodes": [...]}`，每集含 `episode_no`, `title`, `est_seconds`, `g1`（来自 `casting.episode_g1_readiness` / `_episode_g1` 口径）, `storyboard`（`None` 或摘要：`id`, `status`, `shot_count`, `keyframe_count`, `video_count`, `lint_warn_count`, `updated_at`, `revision`）。
2. **`get_episode_storyboard(pid, owner, episode_no) -> dict`**：校验 `episode_no` 存在（否则 `404`），返回：
   - `episode`（含 `no`, `id`, `title`, `est_seconds`, `source_range`）
   - `g1`（按集 G1 就绪度）
   - `setup`（当前开工设置或 `None`）
   - `aspect`、`keyframe_size`
   - `review_provider`、`brain_provider`
   - `available_items`（本集已 `approved` 的 G1 条目列表，含 `id`/`bible_id`/`kind`/`name`/`approved_asset_id`/`voice_asset_id`/`locked_features`）
   - `storyboard`（无则 `None`；有则含全部 `studio_storyboards` 解码字段 + `shots`，每镜附带 `keyframes` 列表、`keyframe_job`、`video_job`、`qc_job`、`frame_qc`）
   - `active_plan_job`、`active_review_job`（如有）
   - `inflight`（bool：存在任意排队/在途的拆镜、审核、单镜重拆、关键帧、看图质检或视频任务）
3. **`quote_plan(pid, owner, episode_no, *, tags, target_seconds=None, video_model=None, use_kb=True, use_review=True) -> dict`**：
   - 门禁：G0 已批、开工已确认、风格已选、本集 `g1["ready"] == True`（否则 `409` 并列出待定妆条目名）。
   - 若该集当前有在途拆镜/审核任务，拒绝 `409`。
   - `tags` 经 `kb_trial.normalize_tags` 校验（缺省可用 `realism=style.realism`）；`target_seconds` 默认取本集 `est_seconds` 并钳制到 `10..600`（显式传入时校验 `10 <= v <= 600`）；`video_model` 默认取 `setup["video_model"]`。
   - 组装本集资料：分集 `title`/`change`/`hook`、本集 `studio_units` 摘要及（若关联快照可读则附带节选 ≤ 6000 字）原文摘录、本集 `available_items`（`available_asset_ids = [it["id"] for it in available_items]`，允许为空列表 `[]`！）、风格信息；当 `use_kb=True` 时调用 `director_kb.retrieval.select_materials(clean_tags, video_model, owner=owner)` 注入 `kb_text`（并保存 `card_ids`/`chars`）。
   - 按 `brain_jobs._quote_item(brain_provider, director_model, "episode_shot_plan", inputs)` 与可选 `cross_review` 报价（参考 `kb_trial._review_quote_item` 使用 `episode_shot_plan.max_tokens` 计算输入上界！）；检查 `spend.check_brain_budget`。
   - 写 `studio_quotes`（`items_json.kind = "storyboard_plan"`，15 分钟有效期），返回公开报价对象（`id`, `kind`, `items`, `total`, `currency`, `totals`, `expires_at`, `meta`）。
4. **`start_plan(pid, owner, episode_no, quote_id) -> dict`**：
   - `BEGIN IMMEDIATE` 事务：校验报价存在、归属项目/用户、`kind == "storyboard_plan"`、`status == "open"`、未过期、`episode_no` 一致、无在途拆镜；复核 `spend.check_brain_budget`。
   - 更新报价 `status='confirmed'`；调用/写入 `studio_storyboards`（`status='generating'`, `tags`, `video_model`, `aspect`, `template_id=None`, `deviations=''` — 若已有旧镜头保留不删！）。
   - 插入 `sb_shot` 占位与可选 `sb_review` 占位到 `studio_jobs`（`kind='sb_shot'` / `kind='sb_review'`, `status='queued'`）；写 `brain_job_id` 与报价 `shot_job_id` / `review_job_id`。
   - 提交后 `storyboard_jobs.schedule_plan(quote_id)`，返回最新 `get_episode_storyboard(pid, owner, episode_no)`。
5. **`patch_shot(shot_id, owner, fields) -> dict`**：
   - 校验字段白名单（`beat`, `shot_size`, `angle`, `camera`, `action`, `first_frame_prompt`, `video_prompt`, `sound_intent`, `edit_duration_s`, `gen_duration_s`, `asset_ids`, `dialogue_lines`, `sensitive`, `basis`, `status`）。
   - 合并校验 `gen_duration_s >= edit_duration_s`（否则 `422`）。
   - 若修改 `asset_ids`，校验均属于本项目未归档非孤儿的 `studio_items`（否则 `422`）。
   - 若修改 `status`：`keyframe_ready` 须有 `keyframe_asset_id`，`video_ready`/`approved` 须有 `video_asset_id`（否则 `409`）。
   - 更新镜头后重算并持久化 `studio_storyboards.lint_json`，返回 `{"shot": updated, "lint": lint}`。
6. **`quote_shot_regen(shot_id, owner, *, instruction, use_kb=True) -> dict`**：
   - `instruction` 非空 ≤ 1000 字；拦截本镜在途拆镜/关键帧/视频任务（`409`）。
   - 构造 `inputs`（`single_shot: True`, `target_shot`, 可选 `prev_shot`/`next_shot`, `author_instruction`, `available_asset_ids`, `available_items`, 可选 `kb_text`, `target_seconds=shot["edit_duration_s"]`, `video_model=storyboard["video_model"]`）。
   - 报价 `episode_shot_plan`（`kind="storyboard_shot_regen"`），检查 `spend.check_brain_budget`，存 15 分钟报价并返回。
7. **`start_shot_regen(shot_id, owner, quote_id) -> dict`**：
   - 原子复核报价未过期/未确认/归属 `shot_id`/预算充足/无冲突在途；确认报价、插入 `sb_shot` 占位并 `schedule_shot_regen(quote_id)`，返回最新单集分镜视图或 `{quote_id, job_id, status: "queued"}`。
8. **`quote_keyframes(storyboard_id, owner, items) -> dict`**：
   - `items` 长度 `1..30`，每项 `{shot_id, versions: 1..4, extra_prompt?, reference_asset_ids?, use_prev_keyframe?: bool}`；合计 `versions <= 60`。
   - 对每项校验镜头属该分镜、无在途关键帧任务（`409`）；计算参考图：优先显式 `reference_asset_ids`（校验属本项目未归档图片），否则自动按 `shot.asset_ids` 取已定妆 `studio_items.approved_asset_id`；若 `use_prev_keyframe=True`，尝试追加上一镜（`shot_no - 1`）的 `keyframe_asset_id`；按顺序去重后最多 4 张（显式传入超过 4 张报 `422`；自动合并超 4 张时截断前 4 张并在 `meta` 中标注）。
   - 按 `pricing.seedream_price()` 计价，检查 `spend.check_quote_budget`，存 `kind="storyboard_keyframes"` 15 分钟报价并返回（含 `aspect`, `keyframe_size`）。
9. **`start_keyframes(storyboard_id, owner, quote_id) -> dict`**：
   - `BEGIN IMMEDIATE` 复核报价（归属、未过期、未确认、每镜无在途关键帧任务、参考图仍有效）、检查 `spend.check_quote_budget`、确认报价。
   - 调用 `casting_jobs.prepare_jobs(db, project, owner, kind="image", media_provider="seedream", quote_id=quote_id, entries=entries)`（每条 `item_id=None`, `params={"purpose": "keyframe", "shot_id": ..., "storyboard_id": ..., "aspect": storyboard["aspect"], "reference_asset_ids": ..., "extra_prompt": ...}`）。
   - 更新对应 `studio_shots.keyframe_job_id` 为新建任务 ID（若同一镜请求多版，记最新一条 `job_id`）。
   - 提交后 `casting_jobs.schedule_jobs(jobs)`，返回最新 `get_episode_storyboard`。
10. **`select_keyframe(shot_id, owner, asset_id) -> dict`**：
    - 校验 `asset_id` 归属本项目、`kind == "image"`、未归档，且 `role == "keyframe"`、`item_id == shot_id`（`404`）。
    - 更新 `studio_shots.keyframe_asset_id = asset_id`，若原状态为 `draft` 则推进为 `keyframe_ready`，返回更新后的镜头。
11. **`quote_frame_qc(storyboard_id, owner, shot_ids) -> dict`**：
    - `shot_ids` 去重 `1..30`；校验均属该分镜、每镜已有有效未归档 `keyframe_asset_id`（否则 `409`）、无针对该镜当前关键帧的在途 `frame_qc` 任务（`409`）。
    - 解析视觉执行方与模型：若 `project["brain_provider"] == "claude"` 则用 Claude BYOK 模型（USD）；否则用千问视觉模型 `get_settings().vision_model`（CNY，`provider="qwen"`）并在报价前验价 `pricing.brain_price(model)`。
    - 每镜按 `brain_jobs._quote_item(qc_provider, qc_model, "frame_qc", inputs, images=[asset_path])` 报价（`image_tokens=16384`），检查 `spend.check_brain_budget`，存 `kind="storyboard_frame_qc"` 15 分钟报价并返回。
12. **`start_frame_qc(storyboard_id, owner, quote_id) -> dict`**：
    - `BEGIN IMMEDIATE` 复核报价、未过期、未确认、关键帧仍在、无在途 QC、预算充足；确认报价。
    - 为每镜插入 `kind='brain', task='frame_qc', status='queued'` 任务到 `studio_jobs`（`params_json` 含 `{"inputs": ..., "image_asset_ids": [keyframe_asset_id], "keyframe_asset_id": keyframe_asset_id, "shot_id": shot_id, "storyboard_id": storyboard_id}`）。
    - 提交后逐个 `brain_jobs._schedule(job["id"])`，返回最新 `get_episode_storyboard`。
13. **`quote_videos(storyboard_id, owner, *, shot_ids, provider=None, resolution=None, audio=True) -> dict`**：
    - `shot_ids` 去重 `1..30`；`provider` 默认取 `storyboard["video_model"]`，`resolution` 默认取 `setup["resolution"]`（未设置则 `"480P"`）。
    - 校验每镜属该分镜、已有有效未归档 `keyframe_asset_id`（否则 `409`）、无在途视频任务（`409`）、`gen_duration_s` 符合模型下限（`wan` ≥ 2、`seedance` ≥ 4，若不足报 `409`/`422` 提示先调整时长）、提示词取 `shot["video_prompt"]`（非空且 ≤ 2000，超长截断？不截断，为空或 > 2000 报 `422` 提示作者修改）。
    - 对 `wan` 校验 `storage.validate_wan_image(asset)`（不透明 PNG + 240..8000 px）。
    - 复用 `pricing.quote_item` 与 `spend.check_quote_budget`，存 `kind="storyboard_videos"` 15 分钟报价（每条附 `shot_id`/`shot_no`），返回公开报价。
14. **`start_videos(storyboard_id, owner, quote_id) -> dict`**：
    - `BEGIN IMMEDIATE` 复核报价（归属、未过期、未确认）、`spend.check_reservation`、复核每镜关键帧仍在、无在途视频任务、再次检查 `wan` 图片合规（如是 `wan`）；确认报价。
    - 插入标准 `kind='i2v'` 任务行到 `studio_jobs`（与 `store.confirm_quote` 同结构与 `fingerprint` 规则，且写入 `confirmed_day` 与 `reserved_cny`），同步更新 `studio_shots.video_job_id = job_id`。
    - 返回最新 `get_episode_storyboard`（后续提交/轮询/下载/回写全部交给现有 `StudioScheduler` + `finish_download`）。
15. **`approve_storyboard(storyboard_id, owner) -> dict`**：
    - 校验分镜存在、至少 1 镜、每镜均有 `video_asset_id`（否则 `409` 并列出缺少视频的镜号列表）。
    - 更新 `studio_storyboards.status='approved'`，返回最新 `get_episode_storyboard`。

### 4.6 Agent B 变更契约
1. **`backend/studio/spend.py`**：`brain_month_used` SQL 扩展为 `WHERE kind IN ('brain','kb_shot','kb_review','sb_shot','sb_review') AND owner=? AND currency='USD' AND confirmed_month=?`。
2. **`backend/studio/store.py`**：`finish_download` 在 `cas_job(job_id, "succeeded", ...)` 成功后、同一 `BEGIN IMMEDIATE` 事务内执行：
   ```sql
   UPDATE studio_shots
   SET video_asset_id=?,
       status=CASE WHEN status='approved' THEN 'approved' ELSE 'video_ready' END,
       updated_at=?
   WHERE video_job_id=? AND project_id=? AND owner=?
   ```
3. **`backend/studio/casting.py`**：`_JOBS_FILTER = "((kind IN ('image','tts') AND item_id IS NOT NULL) OR (kind='brain' AND task IN (?,?)))"`，确保 `item_id IS NULL` 的分镜关键帧任务不进入 `②定妆` 状态与轮询。
4. **`backend/studio/recovery.py`**：`recover_studio_jobs()` 末尾调用 `await _recover_storyboards()`，查找 `studio_quotes.status='confirmed'` 且存在 `studio_jobs.kind IN ('sb_shot','sb_review') AND status='queued'` 的分镜报价（`items.kind IN ('storyboard_plan', 'storyboard_shot_regen')`）：项目不存在或已归档时调用 `storyboard_jobs.cancel_quote_placeholders(qid)`；否则在 `get_settings().enabled` 时调用 `schedule_plan(qid)` 或 `schedule_shot_regen(qid)`。
5. **`backend/routers/studio/storyboard.py` & `_common.py` & `__init__.py`**：
   挂载以下 **15 条路由**（全部前缀 `/studio`、`Depends(studio_user)`、`_guarded`）：
   - `GET /projects/{pid}/storyboards`
   - `GET /projects/{pid}/episodes/{episode_no}/storyboard`
   - `POST /projects/{pid}/episodes/{episode_no}/storyboard/quote`
   - `POST /projects/{pid}/episodes/{episode_no}/storyboard/start`
   - `PATCH /shots/{shot_id}`
   - `POST /shots/{shot_id}/regenerate/quote`
   - `POST /shots/{shot_id}/regenerate/start`
   - `POST /shots/{shot_id}/keyframe/select`
   - `POST /storyboards/{storyboard_id}/keyframes/quote`
   - `POST /storyboards/{storyboard_id}/keyframes/start`
   - `POST /storyboards/{storyboard_id}/frame-qc/quote`
   - `POST /storyboards/{storyboard_id}/frame-qc/start`
   - `POST /storyboards/{storyboard_id}/videos/quote`
   - `POST /storyboards/{storyboard_id}/videos/start`
   - `POST /storyboards/{storyboard_id}/approve`

### 4.7 前端变更契约（Agent C）
1. **`frontend/lib/studio-storyboard.ts`**：完整 TS 类型、15 个 API 请求函数、中文状态/类型标签、金额格式化、`storyboardInflight` 判定函数。
2. **`frontend/components/studio/StoryboardQuoteDialog.tsx`**：复用 `./BreakdownDialog` 与 `./QuoteDialog` 的 `quoteRemainingSeconds`；支持 5 类报价（`storyboard_plan` / `storyboard_shot_regen` / `storyboard_keyframes` / `storyboard_frame_qc` / `storyboard_videos`）、混合 CNY/USD 展示、15 分钟倒计时、明确展示 `Seedream 5.5 · 2560×1440` 或 `1440×2560`；**零加粗**（绝不使用 `<b>` / `<strong>` / `font-bold` / `font-semibold` / `font-medium`）。
3. **`frontend/components/studio/StoryboardShotCard.tsx`**：
   - 展示镜号、复选框、状态标签、`edit_duration_s` / `gen_duration_s`、景别/角度/机位、动作、台词、关联 G1 条目、`lint` 提示。
   - 内联编辑保存（调用 `PATCH /shots/{shot_id}`）。
   - 单镜重拆入口（输入修改指令 → 报价弹窗确认）。
   - 关键帧区：`StudioAssetImage` 展示当前选中关键帧、多版本切换按钮、单镜出图按钮（含「参考上一镜」开关）、**按需「看图质检」按钮**及 4 项质检结果展示。
   - 视频区：有 `video_asset_id` 时 `<video controls preload="metadata" src={studioAssetUrl(...)} />` 预览；显示 `video_job` 状态，对 `uncertain` 任务提供「关联任务号」/「确认未扣费释放」安全操作入口；对 `queued` 提供取消、`submitted`/`running` 提供重新查询。
   - **零加粗**，全部中文。
4. **`frontend/components/studio/StoryboardStage.tsx`**：
   - 前置门禁提示（缺 G0 / 开工设置 / 风格 / 本集 G1 未就绪时列出待定妆条目，并提供一键跳 `②定妆` 按钮）。
   - 分集选择器：展示每集编号、标题、G1 就绪度、镜头数/关键帧数/视频数/告警数。
   - 拆镜表单：`scene_type` 等标签选择、目标时长、视频模型、知识库开关（默认开）、交叉审核开关（默认开），「报价拆镜」按钮。
   - 模板信息、偏离说明、知识库 `lint` 汇总、交叉审核报告（`must` 在前，失败不影响主分镜）。
   - 批量操作工具栏：全选/清空、批量生成关键帧、批量按需看图质检、批量提交视频（含分辨率/模型/声音选项）、批准分镜、一键跳转 `④镜头`。
   - 轮询纪律：仅当 `detail?.inflight === true` 时开启 5 秒可见性感知轮询，终态或页面隐藏即停止。
   - 错误态/空态/加载态/成功提示齐全，**零加粗**。
5. **`frontend/components/studio/StudioWorkbench.tsx`**：
   - 在 `index === 2` 挂载 `stage === 2 && <StoryboardStage project={project} owner={owner} busy={busy} onBusyChange={setComposerBusy} onChanged={changed} onSelectStage={selectStage} />`。
   - 保持其余阶段（0/1/3/4）行为及默认选中页签完全不变。

---

## 5. 验收测试矩阵（`backend/tests/test_phase_b2_storyboard.py`，Agent D）

必须覆盖以下 T1–T9（使用 fake provider/transport 与 monkeypatch，零真实付费请求、零读 `.env`、零依赖 git 历史、不硬编码 `--no-experimental-strip-types`）：

- **T1（硬校验与提示词）**：`episode_shot_plan` 显式传 `available_asset_ids=[]` 时拦截非空 `asset_ids` 与非空 `speaker_item_id`；`single_shot=True` 且输出 0 或 2 镜时被拦截。
- **T2（整集拆镜 + 交叉审核 + USD 月额度 + 失败保旧）**：报价确认一次/过期拒绝/在途拒绝；`sb_shot` 成功后落 `studio_storyboards` + `studio_shots` + `lint` 并激活 `sb_review` 写回 `review_json`；`sb_shot` 失败时取消 `sb_review` 占位清零预留且保留旧镜头；`sb_shot`/`sb_review` 计入 `spend.brain_month_used` USD 额度；`recovery._recover_storyboards()` 续跑确认报价并在归档项目上仅取消占位。
- **T3（人工微调 + 单镜重拆）**：`PATCH /shots/{id}` 校验 `gen_duration_s >= edit_duration_s`、G1 条目归属、前置状态约束并重算 `lint`；单镜重拆保持原 `shot_no`、清空过期关键帧/视频引用并保留旧 `studio_assets`、重算 `lint`。
- **T4（Seedream 5.5 关键帧 + 画幅 + 定妆隔离）**：`16:9` 传 `2560x1440`、`9:16` 传 `1440x2560`；默认挂载 G1 `approved_asset_id` 与可选上一镜关键帧且去重 ≤ 4 张；关键帧写入 `studio_assets(role='keyframe', item_id=shot_id)` 且版本递增、`studio_shots.keyframe_asset_id` 自动绑定；`select_keyframe` 切换版本；**`casting.state()` 的 `jobs` 不含 `item_id IS NULL` 的关键帧任务**；关键帧完成后**零自动 `frame_qc` 调用**。
- **T5（按需 `frame_qc`）**：`frame_qc` 报价（含 `qwen` 视觉与 `claude` BYOK 分支）→ 确认 → `brain_jobs._background` 解析 `image_asset_ids` 传 `images=` → 成功落盘至关键帧资产 `meta.frame_qc`；缺关键帧 / 越权 / 已归档资产拒绝且释放预留。
- **T6（批量提交视频 + `finish_download` 原子回写 + 批准分镜）**：`quote_videos` 校验关键帧存在、万相图片合规、时长下限；`start_videos` 写 `kind='i2v'` 任务并绑定 `studio_shots.video_job_id`；`store.finish_download` 同一事务回写 `studio_shots.video_asset_id` 与 `status='video_ready'`；缺视频时 `approve_storyboard` 返 `409` 列缺镜号，齐备后 `status='approved'`。
- **T7（越权、跨项目、删号与并发安全）**：另一账号访问全部 15 条新路由均返 `404`；跨项目 `asset_id` / `shot_id` 拒绝；有在途分镜任务时 `DELETE /studio/projects/{pid}` 返 `409`；`studio_jobs` 严格 48 列；路由总数为 78 + 15 = **93 条**。
- **T8（前端纯 JS 仿真）**：用 `test_novel_p2_r1.DRIVER`（缺 `node_modules` 或 `node` 时 `skip`）验证 `StudioWorkbench` 切到 `③分镜` 挂载 `StoryboardStage`、仅在 `inflight=true` 时 5 秒轮询、隐藏页面停轮询、切换分集/报价/门禁跳转与 `lib/studio-storyboard.ts` 请求形状；且测试脚本本身不得硬编码 `--no-experimental-strip-types`。
- **T9（静态红线）**：扫全部新增/修改 `.tsx`，确认零 `font-bold` / `font-semibold` / `font-medium` / `font-weight >= 600` / `<b>` / `<strong>`。

---

## 6. 验收命令

1. `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_*.py -q`（必须 0 failed, 0 skipped）
2. Node 20 纯 JS 仿真（在本地 Node >= 22 上临时设 `NODE_OPTIONS=--no-experimental-strip-types`）：`tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py`（必须 0 failed, 0 skipped）
3. `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -n auto --dist worksteal -q`（全量 0 failed, 0 skipped）
4. `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q .`（`rc=0`）
5. `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`（0 errors，新增/改动文件 0 warnings，全部页面构建通过）

---

## 7. 执行与返修纪律

- 遇到规格矛盾、无法在不改既有测试断言/受保护文件/48 列冻结前提下实现时，立即停下来说明。
- 你实测到的事实优先于规格的断言，不符就停下来说明。
- 任何情况下不回滚已完成的工作。
- 变更总结必须包含五项：修改了哪些文件 / 实现了哪些功能 / 与任务清单的逐项对应 / 测试结果 / 未完成或需人工确认的地方。
- 本规格通过 `dsh` 工作流（`workflow` 工具 `parallel()`）按 A / B / C 并行、然后 D 串行执行；每个子代理不得再调用 `subagent` / `subagent_fork` / `workflow`。
