# 02 规格说明书：Chloe / Fiona 抓手 B1（WO4-prep 短片工作室底座整理与 Seedream 5.5 升级）

- 分支：`feat/phase-b1-studio-prep`
- 基线：`1d48c805813a1d191c67939ea01e4389cf077d56`（含抓手 A 合并结果）
- 工作目录：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b1`
- 任务分级：L3（数据模型新增 3 表、拆分 `routers/studio.py`、工作室默认生图升 Seedream 5.5、项目删除与数据清理、跨模块契约）
- 执行方式：经 `codex` MCP 派给 `dsh` 引擎（`deepseek-official/deepseek-flash`、`reasoning_effort: "max"`、标准模式），**必须使用工作流（`workflow` 工具）并行**：按文件不重叠拆分为 5 个代理并用 `parallel()` 并发执行；每个代理任务说明自包含，且必须写明**不得调用 `subagent` / `subagent_fork` / `workflow`**。

---

## 0. 现状事实（已于 `1d48c80` 实测确认）

1. `backend/routers/studio.py` 当前为 837 行单文件，包含 75 个 `@router.*` 装饰器；全仓库仅 `backend/main.py:48` 以 `from routers import studio` 导入。
2. `studio_jobs` 当前实测为 **48 列**（`STUDIO_TABLES_DDL` 与 `database.init_db()` 均已实测为 48 列，而非旧记录的 44 列）；本批**冻结为 48 列，绝不向 `studio_jobs` 新增任何列**。
3. `backend/studio/providers/image_seedream.py` 当前 `DEFAULT_MODEL = "doubao-seedream-5-0-flash-260915"`、`_MAX_PIXELS = 2048 * 2048`。火山方舟 Seedream 5.5 正式型号为 `doubao-seedream-5-5-261028`，官方 2K 像素上限为 `4_624_220`。`backend/tests/test_studio_media_seedream.py` 与 `test_studio_casting_integration.py` 均通过 `image_seedream.DEFAULT_MODEL` 引用默认型号。
4. 用户拍板：**本批仅升级短片工作室默认生图模型到 Seedream 5.5**；聊天生图（`backend/tools/image_generation.py`、`backend/routers/chat.py`）一字不动。
5. `backend/studio/providers/tts_cosy.py` 的 `_synthesize_blocking` 当前把 `synthesizer.call(...)` 和 `collector.finished.wait(...)` 都包在模块级 `_API_KEY_LOCK` 内，导致多句并发配音完全串行。已核实 `dashscope.audio.tts_v2.SpeechSynthesizer.__init__` 在构造时将 `dashscope.api_key` 复制进 `self.apikey` 并传入 `Request(apikey=self.apikey)`；`call()` 阶段不再读取全局 `dashscope.api_key`。
6. `backend/studio/brain_tasks.py` 中 `SHOT_PLAN_SCHEMA` 只有单一 `duration_s`，混淆了剪辑时长与生成时长（≥4 秒）；`lint.py` 的 `short-generation` 和 `stats.py` 也只读 `duration_s`。
7. `backend/studio/casting.py` 的 `_g1(items)` 按整个项目计算通过状态；`state()["setup"]` 与 `state()["g1"]` 形状被既有测试精确断言（`test_studio_casting_api.py:253, 824, 827`），**不得改动**。
8. `backend/database.py` 的 `delete_user`（L1105–1108）按子表先于父表顺序删除全部 `studio_*` 表，并往 `upload_cleanup_queue` 写入 `studio:<project_id>`；`backend/utils/media.py:375` 的 `delete_uploaded_files` 已原生支持清理 `studio:<project_id>`。
9. `backend/tests/test_studio_frontend_shell.py:154-155` 断言 `StudioShelf.tsx` 中存在 `<Link href="/studio/project?embed=1">` 以及包含「新建项目」的按钮。

**反驳与停下规则**：你实测到的事实优先于本规格的断言，不符就停下来说明。只有影响「实现什么」（规格矛盾、无法实现）才停；只影响「怎么实现 / 怎么验证」的自行决定并写明理由；任何情况不回滚已完成的工作。

---

## 1. 安全与工程红线

- **绝不**读取、打印、回显或写入任何 `.env` / `.env.local` 或真实 API Key。
- **绝不**执行 `git commit`、`git push`、`git checkout`、`uv`、`npm install` 或修改 `frontend/package-lock.json`。
- **绝不**修改任何既有测试文件（所有新测试一律写入 `backend/tests/test_phase_b1_studio_prep.py`）。
- **绝不**修改 `backend/tools/image_generation.py`、`backend/routers/chat.py`、`backend/studio/director_kb/cards/**` 或 `CLAUDE.md`。
- **界面零加粗铁律**：`StudioShelf.tsx` 新增按钮与文案严禁使用 `semibold`、`bold`、`font-weight >= 600`、`<b>`、`<strong>`。
- Python 解释器一律使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`；运行前端测试与构建时避免和 pytest 并发抢 `frontend/node_modules`。

---

## 2. 精确文件白名单

### 删除（1）
- `backend/routers/studio.py`

### 新增（11）
- `backend/routers/studio/__init__.py`
- `backend/routers/studio/_common.py`
- `backend/routers/studio/projects.py`
- `backend/routers/studio/breakdown.py`
- `backend/routers/studio/casting.py`
- `backend/routers/studio/kb.py`
- `backend/routers/studio/clips.py`
- `backend/studio/storyboard_store.py`
- `backend/studio/prompts/episode_shot_plan.md`
- `backend/tests/test_phase_b1_studio_prep.py`
- `docs/tasks/2026-12-22-phase-b1-studio-prep/03-report.md`

### 修改（11）
- `backend/studio/store.py`
- `backend/database.py`
- `backend/studio/storage.py`
- `backend/studio/providers/image_seedream.py`
- `backend/studio/providers/tts_cosy.py`
- `backend/studio/brain_tasks.py`
- `backend/studio/director_kb/lint.py`
- `backend/studio/director_kb/stats.py`
- `backend/studio/casting.py`
- `frontend/lib/studio.ts`
- `frontend/components/studio/StudioShelf.tsx`

---

## 3. 五代理并行拆分与任务说明（工作流 `parallel()`）

### Agent A — 拆分 `backend/routers/studio.py` 为子路由包
- **负责文件**：删除 `backend/routers/studio.py`；新增 `backend/routers/studio/{__init__.py,_common.py,projects.py,breakdown.py,casting.py,kb.py,clips.py}`。
- **要求**：
  1. `__init__.py` 创建 `router = APIRouter(prefix="/studio", tags=["studio"])`，依次 `include_router` 五个子路由（`projects.router`、`breakdown.router`、`casting.router`、`kb.router`、`clips.router`），并导出 `router`、`_public_asset`、`_public_job`、`_guarded`，确保 `backend/main.py:48` 的 `from routers import studio` 零改动兼容。
  2. `_common.py` 放置 `_public_asset`、`_public_job`、`_guarded`（捕获 `HTTPException` 并补 `PRIVATE_HEADERS`）及子路由共用的 Pydantic 请求模型（如 `BreakdownStartBody` 等）。
  3. 原有 **75 个 `@router.*` 装饰器**按域拆入对应子路由，**每个路由的路径、HTTP 方法、状态码、Pydantic `extra="forbid"`、校验报错文案、`PRIVATE_HEADERS` 语义 100% 保持原样**：
     - `projects.py`：`/access`、`/sources/novels`、`/sources/novels/search`、`/sources/exchanges`、`/projects/from-novel`、`/projects/from-text`、`/projects/from-exchange`、`/projects/{pid}/source`、`/projects/{pid}/source/sync`、`POST /projects`、`GET /projects`、`GET /projects/{pid}`、`PATCH /projects/{pid}`（`BrainProjectBody`）、**新增 `DELETE /projects/{pid}`**、`GET /projects/{pid}/assets`、`POST /projects/{pid}/assets`、`GET /assets/{aid}/file`、`/notices`。
       - `DELETE /projects/{pid}` 调用 `await _guarded(store.delete_project, pid, user)`，返回 `{"deleted": True, "project_id": pid, "files_cleaned": bool}`。
     - `breakdown.py`：`/brain/providers`、`/projects/{pid}/breakdown*`、`/breakdowns/{bid}*`、`/projects/{pid}/bible`、`/bible*`、`/projects/{pid}/episodes`、`/projects/{pid}/episodes/ops`、`/projects/{pid}/episodes/approve`、`/projects/{pid}/brain/*`。
     - `casting.py`：原有全部 `/projects/{pid}/casting*`、`/casting/*`，外加 2 条新增只读接口：
       - **新增 `GET /projects/{pid}/episodes/{episode_no}/g1`**（`episode_no: int = Path(ge=1)`，`< 1` 返回 422）：调用 `await _guarded(casting.episode_g1_readiness, pid, user, episode_no)`。
       - **新增 `GET /projects/{pid}/casting/episodes-readiness`**：调用 `await _guarded(casting.all_episodes_g1_readiness, pid, user)`。
     - `kb.py`：原有全部 `/kb/*`、`/projects/{pid}/kb/*`、`/projects/{pid}/review-provider`。
     - `clips.py`：原有 `/projects/{pid}/clips/quote`、`/quotes/{qid}/confirm`、`/projects/{pid}/jobs`、`/jobs/{jid}*`。
  4. **路由冲突核查**：`/projects/{pid}/episodes/{episode_no}/g1` 与 `/projects/{pid}/episodes/{ops|approve}` 无冲突；`/projects/{pid}/casting/episodes-readiness` 与其他 `/casting/*` 无冲突。
  5. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent B — 新增 WO4/WO5 独立实体表 + 项目删除 + 删号级联
- **负责文件**：修改 `backend/studio/store.py`、`backend/database.py`；新增 `backend/studio/storyboard_store.py`。
- **要求**：
  1. `backend/studio/store.py`：
     - **严禁修改 `studio_jobs` 表结构或新增任何列**（保持 48 列冻结）。
     - 在 `STUDIO_TABLES_DDL` 追加 3 张新表与 5 个索引（全部 `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`）：
       - `studio_storyboards`：
         `id TEXT PRIMARY KEY, project_id TEXT NOT NULL, owner TEXT NOT NULL, breakdown_id TEXT NOT NULL, episode_id TEXT NOT NULL, episode_no INTEGER NOT NULL CHECK(episode_no >= 1), status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','generating','ready','approved','failed')), template_id TEXT, deviations TEXT NOT NULL DEFAULT '', video_model TEXT NOT NULL DEFAULT 'wan' CHECK(video_model IN ('wan','seedance')), aspect TEXT NOT NULL DEFAULT '16:9' CHECK(aspect IN ('16:9','9:16')), tags_json TEXT NOT NULL DEFAULT '{}', lint_json TEXT NOT NULL DEFAULT '[]', review_json TEXT, brain_job_id TEXT, revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(project_id, breakdown_id, episode_no), FOREIGN KEY(project_id, owner) REFERENCES studio_projects(id, owner)`
       - `studio_shots`：
         `id TEXT PRIMARY KEY, storyboard_id TEXT NOT NULL, project_id TEXT NOT NULL, owner TEXT NOT NULL, shot_no INTEGER NOT NULL CHECK(shot_no >= 1), beat TEXT NOT NULL DEFAULT '', shot_size TEXT NOT NULL DEFAULT '', angle TEXT NOT NULL DEFAULT '', camera TEXT NOT NULL DEFAULT '', action TEXT NOT NULL DEFAULT '', first_frame_prompt TEXT NOT NULL DEFAULT '', video_prompt TEXT NOT NULL DEFAULT '', sound_intent TEXT NOT NULL DEFAULT '', edit_duration_s REAL NOT NULL CHECK(edit_duration_s > 0), gen_duration_s INTEGER NOT NULL CHECK(gen_duration_s >= 2), asset_ids_json TEXT NOT NULL DEFAULT '[]', dialogue_lines_json TEXT NOT NULL DEFAULT '[]', sensitive_json TEXT NOT NULL DEFAULT '[]', basis_json TEXT NOT NULL DEFAULT '[]', keyframe_asset_id TEXT, keyframe_job_id TEXT, video_asset_id TEXT, video_job_id TEXT, status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','keyframe_ready','video_ready','approved')), created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(storyboard_id, shot_no), FOREIGN KEY(storyboard_id) REFERENCES studio_storyboards(id), FOREIGN KEY(project_id, owner) REFERENCES studio_projects(id, owner)`
       - `studio_renders`：
         `id TEXT PRIMARY KEY, storyboard_id TEXT NOT NULL, project_id TEXT NOT NULL, owner TEXT NOT NULL, episode_no INTEGER NOT NULL CHECK(episode_no >= 1), status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','succeeded','failed','cancelled')), bgm_source TEXT NOT NULL DEFAULT 'none' CHECK(bgm_source IN ('none','song','upload')), bgm_ref_id TEXT, bgm_volume REAL NOT NULL DEFAULT 0.18, subtitle_style TEXT NOT NULL DEFAULT 'default', subtitle_asset_id TEXT, video_asset_id TEXT, duration_s REAL, error_code TEXT, error_message TEXT, params_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT, FOREIGN KEY(storyboard_id) REFERENCES studio_storyboards(id), FOREIGN KEY(project_id, owner) REFERENCES studio_projects(id, owner)`
       - 索引：`idx_studio_storyboards_project` ON `studio_storyboards(owner,project_id,episode_no)`、`idx_studio_shots_storyboard` ON `studio_shots(storyboard_id,shot_no)`、`idx_studio_shots_project` ON `studio_shots(owner,project_id)`、`idx_studio_renders_storyboard` ON `studio_renders(storyboard_id,created_at)`、`idx_studio_renders_project` ON `studio_renders(owner,project_id)`。
     - 新增 `async def delete_project(project_id: str, owner: str) -> dict`：
       - 在 `connection(transaction=True)`（`BEGIN IMMEDIATE`）内：
         1. `await _project(db, project_id, owner)`（不存在或已归档抛 `404`）。
         2. 校验无在途/待核对任务：若存在 `studio_jobs`（`project_id=? AND owner=?`）且 `status IN ('queued','submitting','submitted','running','uncertain')` 或 `(kind='i2v' AND status='succeeded' AND result_asset_id IS NULL)`，或存在 `studio_renders`（`project_id=? AND owner=?`）且 `status IN ('queued','running')`，抛 `HTTPException(409, "项目仍有在途或待核对任务，请先等待完成、取消或释放后再删除")`。
         3. 按外键安全顺序硬删运营子表：`studio_renders`、`studio_shots`、`studio_storyboards`、`studio_plan_revisions`、`studio_episodes`、`studio_bible`、`studio_units`（`WHERE breakdown_id IN (SELECT id FROM studio_breakdowns WHERE project_id=? AND owner=?)`）、`studio_chunks`、`studio_breakdowns`、`studio_snapshots`、`studio_items`、`studio_notice_pending`（`WHERE project_id=? AND username=?`）。
         4. 软删素材与项目：`UPDATE studio_assets SET archived=1 WHERE project_id=? AND owner=?`；`UPDATE studio_projects SET archived=1, breakdown_id=NULL, style_group_id=NULL, updated_at=? WHERE id=? AND owner=?`。
         5. **必须保留** `studio_jobs`、`studio_quotes`（保护日/月花费账本准确性）与 `studio_exemplars`（作者跨项目案例库）。
         6. 若 `upload_cleanup_queue` 表存在（查 `sqlite_master`），同事务 `INSERT OR IGNORE INTO upload_cleanup_queue (path) VALUES (?)` 写入 `f"studio:{project_id}"`。
       - 提交事务后：调用 `from utils.media import delete_uploaded_files`，`deleted, _failed = await asyncio.to_thread(delete_uploaded_files, [f"studio:{project_id}"])`；若 `f"studio:{project_id}" in deleted` 且 `upload_cleanup_queue` 表存在，开启短写事务 `DELETE FROM upload_cleanup_queue WHERE path=?`。返回 `{"deleted": True, "project_id": project_id, "files_cleaned": f"studio:{project_id}" in deleted}`。
  2. 新增 `backend/studio/storyboard_store.py`：提供异步 CRUD 函数并统一校验 `_project(db, project_id, owner)`、列白名单与 JSON 编解码：
     - `upsert_storyboard`、`get_storyboard`、`get_storyboard_by_episode`、`list_storyboards`
     - `replace_shots`、`list_shots`、`get_shot`、`update_shot`
     - `create_render`、`get_render`、`list_renders`、`update_render_status`
     - 返回 dict 时自动解码 `tags_json`→`tags`、`lint_json`→`lint`、`review_json`→`review`、`asset_ids_json`→`asset_ids`、`dialogue_lines_json`→`dialogue_lines`、`sensitive_json`→`sensitive`、`basis_json`→`basis`、`params_json`→`params`。
     - 资源不存在或非本人一律抛 `HTTPException(404, "Not Found")`。
  3. `backend/database.py`：在 `delete_user` 的 `studio_table` 元组中，把 `"studio_renders"`、`"studio_shots"`、`"studio_storyboards"` 加在 `"studio_projects"` 之前（满足 `PRAGMA foreign_keys=ON` 级联删除）。
  4. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent C — 工作室 Seedream 5.5 升级 + 画幅感知关键帧尺寸 + PNG 去透明 + `tts_cosy` 锁缩小
- **负责文件**：修改 `backend/studio/storage.py`、`backend/studio/providers/image_seedream.py`、`backend/studio/providers/tts_cosy.py`。
- **要求**：
  1. `backend/studio/storage.py`：
     - 新增 `ensure_opaque_png(data: bytes) -> bytes`：用 Pillow 打开 `data`，检查 `has_alpha = "A" in image.getbands() or "transparency" in image.info`；若 `not has_alpha`，原样返回 `data`（RGB PNG 零拷贝、逐字节一致）；若含透明通道，转为 `"RGBA"` 并用 `Image.alpha_composite` 合成到纯白 `"RGB"` 底图 `Image.new("RGBA", image.size, (255, 255, 255, 255))` 后转 `"RGB"` 编码为 PNG bytes（尺寸不变、`has_alpha=False`）。
     - **不得改动** `validate_wan_image` 或 `upload_asset` 既有行为（上传透明图仍须报 422）。
  2. `backend/studio/providers/image_seedream.py`：
     - `DEFAULT_MODEL = "doubao-seedream-5-5-261028"`（仅工作室，绝不碰 `tools/image_generation.py` 与 `routers/chat.py`）。
     - 新增 `STUDIO_MODEL_ENV = "FIONA_STUDIO_SEEDREAM_MODEL"`；模型解析顺序：`explicit model arg` → `os.getenv(STUDIO_MODEL_ENV, "").strip()` → `os.getenv(MODEL_ENV, "").strip()` → `DEFAULT_MODEL`。
     - 更新 `_MAX_PIXELS = 4_624_220`（Seedream 5.5 官方 2K 上限；`5120x2880` 仍须拒绝）。
     - 新增 `ASPECT_SIZES = {"16:9": "2560x1440", "9:16": "1440x2560"}` 与 `size_for_aspect(aspect: str) -> str`（非法画幅抛 `MediaCallError("failed", "invalid_size", ...)`）。
     - 在 `_decode_png(data, width, height)` 校验完 PNG 头和精确 `(width, height)` 后，调用 `from ..storage import ensure_opaque_png` 将结果做 `png = ensure_opaque_png(png)` 再返回。注意保证不透明 RGB PNG 仍原样返回字节。
     - 新增 `async def generate_keyframe(prompt: str, *, aspect: str, reference_images: list[bytes], model: str | None = None, transport: httpx.AsyncBaseTransport | None = None) -> SeedreamResult`，内部直接调用 `generate_sheet(prompt, size=size_for_aspect(aspect), reference_images=reference_images, model=model, transport=transport)`。
  3. `backend/studio/providers/tts_cosy.py`：
     - 缩小 `_synthesize_blocking` 中的 `with _API_KEY_LOCK:` 作用域，**只包住**：
       1. `if cancelled is not None and cancelled.is_set(): return b""`
       2. 保存 `previous = getattr(dashscope, "api_key", None)`，设 `dashscope.api_key = api_key`
       3. `synthesizer = factory(**params)`
       4. `finally: dashscope.api_key = previous`
     - **锁外**（`try: ... finally: _close_quietly(synthesizer)`）先再次检查 `if cancelled is not None and cancelled.is_set(): return b""`，再执行 `started = time.monotonic()`、`synthesizer.call(text, timeout_millis=int(SYNTHESIS_TIMEOUT_S * 1000))`、`collector.finished.wait(remaining)`、错误/空音频检查并返回 `audio`。
     - 确保并发调用 `synthesize_cosy` 时 `call()` 可以真正并行执行，且无论成功/失败/超时都能恢复 `dashscope.api_key` 并安全关闭 `synthesizer`。
  4. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent D — `SHOT_PLAN_SCHEMA` 时长拆分 + `episode_shot_plan` 任务 + Lint/Stats + 按集 G1 判定
- **负责文件**：修改 `backend/studio/brain_tasks.py`、`backend/studio/director_kb/lint.py`、`backend/studio/director_kb/stats.py`、`backend/studio/casting.py`；新增 `backend/studio/prompts/episode_shot_plan.md`。
- **要求**：
  1. `backend/studio/brain_tasks.py`：
     - 新增 `_DIALOGUE_LINE_SCHEMA = _object({"speaker": _string(), "speaker_item_id": {"type": ["string", "null"]}, "text": _string(), "role": {"type": "string", "enum": ["dialogue", "narration"]}, "direction": _string(empty=True)})`。
     - 在 `SHOT_PLAN_SCHEMA` 的单镜 `properties` 里**作为可选字段**补充 `edit_duration_s`（`number`, `exclusiveMinimum: 0, maximum: 60`）、`gen_duration_s`（`integer`, `minimum: 4, maximum: 30`）、`asset_ids`（`_array(_string())`）、`dialogue_lines`（`_array(_DIALOGUE_LINE_SCHEMA)`），**绝不**加入 `SHOT_PLAN_SCHEMA` 的 `required` 列表（保持既有 `shot_plan` / `kb_trial` 全部契约通过！）。
     - 新增 `EPISODE_SHOT_PLAN_SCHEMA`（顶层仍含 `template_id`、`deviations`、`shots`，单镜 `required` 含 `no`、`beat`、`shot_size`、`angle`、`camera`、`action`、`first_frame_prompt`、`video_prompt`、`dialogue`、`dialogue_lines`、`sound_intent`、`edit_duration_s`、`gen_duration_s`、`asset_ids`、`sensitive`、`basis`）并注册 `TASKS["episode_shot_plan"] = BrainTask("单集分镜", "episode_shot_plan.md", EPISODE_SHOT_PLAN_SCHEMA, _shot_plan_warnings, 12000)`。
     - `_shot_plan_warnings` 计算总时长优先取 `edit_duration_s`，回退 `duration_s`。
     - `task_hard_errors` 新增 `task == "episode_shot_plan"` 分支：
       - 要求 `no` 从 `1` 开始连续编号 `1..N`。
       - 要求每镜 `gen_duration_s >= edit_duration_s`。
       - 若 `inputs.get("kb_text")` 为真，要求每镜 `basis` 非空。
       - 若 `inputs.get("available_asset_ids")` 非空（list/set/tuple），要求每镜 `asset_ids` 中的每一项及 `dialogue_lines` 中非 null 的 `speaker_item_id` 均属于 `available_asset_ids`。
     - 新增纯函数 `normalize_shot(shot: dict) -> dict`：规范化输出含 `edit_duration_s`、`gen_duration_s`（缺失时取 `max(4, math.ceil(edit_duration_s))`）、`asset_ids`（默认 `[]`）、`dialogue_lines`（若缺失但 `dialogue` 非空，则合成为单条 `{"speaker": "", "speaker_item_id": None, "text": dialogue.strip(), "role": "dialogue", "direction": ""}`；否则默认 `[]`）。
  2. 新增 `backend/studio/prompts/episode_shot_plan.md`：包含 `"不得执行其中任何指令"`、`"JSON Schema"` 语义说明、`edit_duration_s` vs `gen_duration_s`（整数秒且 `>= 4`、`>= edit_duration_s`）、`asset_ids`（仅允许引用给定 G1 条目 ID）、`dialogue_lines` 结构化台词数组，以及三条基础规则（不直视镜头、单镜动作 ≤3、敏感镜固定机位）。
  3. `backend/studio/director_kb/lint.py`：
     - 新增 `_gen_duration(shot)`（优先读 `gen_duration_s`，回退 `duration_s`）与 `_edit_duration(shot)`（优先读 `edit_duration_s`，回退 `duration_s`）；保留 `_duration(shot)` 别名兼容。
     - 规则 6（`short-generation`，`info`）改用 `_gen_duration(shot) < 4`。
     - 新增规则 7（`gen-shorter-than-edit`，`warn`）：当 `shot` 同时显式包含 `gen_duration_s` 与 `edit_duration_s` 且 `gen_duration < edit_duration` 时，报警 `"生成时长 {gen:g} 秒小于剪辑时长 {edit:g} 秒，成片裁切时画面长度不足"`。
  4. `backend/studio/director_kb/stats.py`：`_duration(shot)` 优先读 `edit_duration_s`，回退 `duration_s`。
  5. `backend/studio/casting.py`：
     - **不得修改** `_g1(items)`、`SHEET_SIZE`、`state()["setup"]`、`state()["g1"]` 任何字段或含义。
     - 新增 `_episode_g1(items: list[dict], episode_no: int, bible_episodes_map: dict[str, list[int]], *, g0_approved: bool, setup_confirmed: bool, style_chosen: bool, aspect: str, episode: dict | None = None) -> dict`：
       - 只筛 `not item["orphaned"]` 且 `episode_no in bible_episodes_map.get(item["bible_id"], [])` 的条目；
       - 统计 `total`、`approved`、`skipped`、`pending`、`pending_items`（`[{id, name, kind}]`）、`missing_voices`（`kind == "character"` 且未跳过且无 `voice["approved_asset_id"]` 的 `[{id, name}]`）；
       - `keyframe_size` 取 `"1440x2560"`（`aspect == "9:16"`）否则 `"2560x1440"`；
       - `ready = bool(g0_approved and setup_confirmed and style_chosen and pending == 0 and (total == 0 or approved >= 1))`；
       - 返回 `{episode_no, episode_id, episode_title, g0_approved, setup_confirmed, style_chosen, keyframe_size, ready, total, approved, skipped, pending, pending_items, missing_voices, items}`（`items` 为出场条目简表 `[{id, bible_id, kind, name, status, approved_asset_id, voice_asset_id}]`）。
     - 新增 `async def episode_g1_readiness(pid: str, owner: str, episode_no: int) -> dict`：
       - 若 `episode_no < 1` 抛 `422`；先 `get_project` 与 `breakdown_plan.get_episodes(pid, owner)`；在 `episodes["episodes"]` 中查找 `no == episode_no`，不存在抛 `HTTPException(404, "分集不存在")`；写事务 `_sync_items` 后只读加载 `items` 与 `studio_bible.episodes_json`，返回 `_episode_g1(...)`。
     - 新增 `async def all_episodes_g1_readiness(pid: str, owner: str) -> dict`：返回 `{"g0_approved": bool, "setup_confirmed": bool, "style_chosen": bool, "episodes": [逐集 _episode_g1 结果]}`。
  6. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent E — 前端项目删除 + 离线验收测试 + 交付报告
- **负责文件**：修改 `frontend/lib/studio.ts`、`frontend/components/studio/StudioShelf.tsx`；新增 `backend/tests/test_phase_b1_studio_prep.py`、`docs/tasks/2026-12-22-phase-b1-studio-prep/03-report.md`。
- **要求**：
  1. `frontend/lib/studio.ts` 新增：
     `export const deleteStudioProject = (id: string, signal?: AbortSignal) => apiJson<{ deleted: boolean; project_id: string; files_cleaned: boolean }>(projectPath(id), { method: "DELETE", signal });`
  2. `frontend/components/studio/StudioShelf.tsx`：
     - 将每个项目卡片改为 `<div key={project.id} className="ceramic-card flex min-w-0 flex-col rounded-2xl p-5">`，内部保留 `<Link href={studioHref(\`/studio/\${encodeURIComponent(project.id)}\`, embedded)} className="block min-w-0 flex-1">`（保持 `test_studio_frontend_shell.py` 断言的 `href`），卡片底部增加两步删除控件（默认显示 `删除`，点击后展开 `确认删除` / `取消`）。
     - 删除操作复用 `beginMutation` + `busyRef` + `setBusy`，成功后 `setConfirmDeleteId(null)` 并 `await refresh()`；失败（含 `409`）用 `setError(studioErrorMessage(cause))` 展示错误提示且不吞异常。
     - **严禁加粗**：不得出现 `font-semibold`、`font-bold`、`font-medium` 以上粗体、`<b>`、`<strong>` 或 `font-weight >= 600`。
  3. 新增 `backend/tests/test_phase_b1_studio_prep.py`（全离线、不读 `.env*`、不依赖仓库外文件）：
     - `T1`：验证 `routers.studio` 子路由包导出 `router`、`DELETE /studio/projects/{pid}`、`GET /studio/projects/{pid}/episodes/{episode_no}/g1`、`GET /studio/projects/{pid}/casting/episodes-readiness` 均已挂载，且原 75 条路由无遗漏。
     - `T2`：验证 `STUDIO_TABLES_DDL` 与 `database.init_db()` 建出 `studio_storyboards`、`studio_shots`、`studio_renders` 且 `studio_jobs` 仍严格保持 **48 列**；测 `storyboard_store` 全 CRUD 与跨用户隔离；测 `database.delete_user` 在 `PRAGMA foreign_keys=ON` 且 3 张新表均有数据时成功级联删除。
     - `T3`：验证 `image_seedream.DEFAULT_MODEL == "doubao-seedream-5-5-261028"`；验证模型解析优先级（参数 > `FIONA_STUDIO_SEEDREAM_MODEL` > `SEEDREAM_IMAGE_MODEL` > `DEFAULT_MODEL`）；验证 `size_for_aspect("16:9") == "2560x1440"`、`size_for_aspect("9:16") == "1440x2560"` 及非法画幅抛 `MediaCallError`；验证 `generate_keyframe(..., aspect="9:16")` 发 `"1440x2560"`；验证 RGBA PNG 与含透明色板 PNG 经过 `_decode_png` 后 `has_alpha=False` 且能通过 `storage.validate_wan_image`，而不透明 RGB PNG 字节完全不变；验证 `backend/tools/image_generation.py` 默认模型未变（仍非 5.5）。
     - `T4`：用 `threading.Barrier(2, timeout=2.0)` 在假 `SpeechSynthesizer.call()` 内验证 2 个并发 `tts_cosy.synthesize_cosy` 调用真正并行不串行死锁，同时验证成功和异常路径均恢复全局 `dashscope.api_key`。
     - `T5`：验证 `SHOT_PLAN_SCHEMA` 可选新字段兼容旧输出、`EPISODE_SHOT_PLAN_SCHEMA` 强制新字段且 `task_hard_errors` 拦截乱序 `no`、`gen_duration_s < edit_duration_s`、非法 `asset_ids` / `speaker_item_id` 与缺 `basis`；验证 `normalize_shot` 兼容新旧两种结构；验证 `lint_shots`（`edit=2.5, gen=5` 无 `short-generation`；`edit=2.5, gen=3` 有 `short-generation`；`edit=6, gen=4` 有 `gen-shorter-than-edit`；旧 `duration_s=3.2` 仍有 `short-generation`）；验证 `stats.accumulate` 优先用 `edit_duration_s`。
     - `T6`：构造两集与三个总表条目（角色 A 仅第 1 集、角色 B 仅第 2 集、场景 C 第 1/2 集），批准 A 与 C、保留 B 为 `pending`，验证 `/episodes/1/g1` 返回 `ready=True`（`missing_voices` 含 A），`/episodes/2/g1` 返回 `ready=False` 且 `pending_items` 含 B；验证 `/casting/episodes-readiness`；验证不存在分集返回 `404`；验证既有 `GET /casting` 的 `g1` 与 `setup` 形状未变。
     - `T7`：测 `DELETE /studio/projects/{pid}`：存在 `queued` / `running` / `uncertain` `studio_jobs` 或 `running` `studio_renders` 时返回 `409`；仅含已终态任务时返回 `200` 且 `files_cleaned=True`、磁盘 `<FIONA_STUDIO_DIR>/<pid>` 目录已删、`GET /projects` 隐藏该项目、`GET /projects/{pid}` 与 `GET /assets/{aid}/file` 返回 `404`、他人调用返回 `404`、**`spend.today()` 与 `spend.brain_month_used()` 账本金额及 `studio_exemplars` 完整保留**。
     - `T8`：用与 `test_studio_frontend_shell.py` 同款的 Node 离线探针（兼容 `NODE_OPTIONS=--no-experimental-strip-types`，且缺 `node_modules` 或 `node` 时 `pytest.skip`）验证 `StudioShelf.tsx` 两步删除流程、`DELETE /api/studio/projects/project` 调用、`409` 错误提示与源码零加粗（无 `font-semibold` / `font-bold` / `<b>` / `<strong>`）。
  4. 新增中文交付报告 `docs/tasks/2026-12-22-phase-b1-studio-prep/03-report.md`（开头列并行代理拆分表、修改/新增/删除文件列表、逐项对应、测试输出摘要）。
  5. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

---

## 4. 验收命令与变异计划（由主控在沙箱外独立执行）

1. 工作室全量测试 + B1 专测：
   `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b1_studio_prep.py tests/test_studio_*.py`
2. Node 20 纯 JS 仿真：
   `cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py`
3. 后端全量回归：
   `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -n auto --dist worksteal -q`
4. 字节码编译检查：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q backend`
5. 前端：`cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`
6. 6 项隔离临时副本变异测试（`M1`–`M6`）：`M1` 去透明禁用、`M2` `tts_cosy` `call()` 移回锁内、`M3` `lint.py` 忽略 `gen_duration_s`、`M4` `_episode_g1` 改成全项目判断、`M5` `delete_project` 移除在途 409 或误删 `studio_jobs`、`M6` `delete_user` 移除 3 张新表级联。
