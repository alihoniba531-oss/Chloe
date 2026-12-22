# 03 交付报告：Chloe / Fiona 抓手 B1（WO4-prep 短片工作室底座与 Seedream 5.5）

- 分支：`feat/phase-b1-studio-prep`
- 工作目录：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b1`
- Python：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`
- 本报告记录本次实际落盘结果与实测输出，不含任何 `.env` 或密钥内容。

## 1. 并行代理拆分表

| 代理 | 负责文件 / 任务 | 执行方式 |
| --- | --- | --- |
| Agent A | 删除 `backend/routers/studio.py`；新增 `backend/routers/studio/{__init__.py,_common.py,projects.py,breakdown.py,casting.py,kb.py,clips.py}`；拆分子路由包、导出 `router`/`_public_asset`/`_public_job`/`_guarded`、保留原 75 条路由并新增 3 条只读/删除路由 | 与 B/C/D 并行 |
| Agent B | 修改 `backend/studio/store.py`、`backend/database.py`；新增 `backend/studio/storyboard_store.py`；新增 3 表/5 索引、`delete_project`、删号级联顺序、storyboard CRUD | 与 A/C/D 并行 |
| Agent C | 修改 `backend/studio/storage.py`、`backend/studio/providers/image_seedream.py`、`backend/studio/providers/tts_cosy.py`；Seedream 5.5、画幅尺寸、PNG 去透明、`tts_cosy` 缩小锁作用域 | 与 A/B/D 并行 |
| Agent D | 修改 `backend/studio/brain_tasks.py`、`backend/studio/director_kb/lint.py`、`backend/studio/director_kb/stats.py`、`backend/studio/casting.py`；新增 `backend/studio/prompts/episode_shot_plan.md`；时长拆分、`episode_shot_plan` 任务、lint/stats、按集 G1 就绪度 | 与 A/B/C 并行 |
| Agent E | 修改 `frontend/lib/studio.ts`、`frontend/components/studio/StudioShelf.tsx`；新增 `backend/tests/test_phase_b1_studio_prep.py`、`docs/tasks/2026-12-22-phase-b1-studio-prep/03-report.md`；前端两步删除、T1–T8 离线验收与中文交付报告 | 在 A–D 完成后执行 |

## 2. 修改 / 新增 / 删除文件列表（严格对照规格 §2 白名单）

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

已核对实际工作区：共 1 项删除、11 项新增、11 项修改；未修改任何既有测试、`frontend/package-lock.json`、`backend/tools/image_generation.py`、`backend/routers/chat.py`、`backend/studio/director_kb/cards/**`、`CLAUDE.md`。

## 3. 实现功能与规格任务逐项对应

### Agent A（路由包拆分）
- `routers.studio` 导出 `router`、`_public_asset`、`_public_job`、`_guarded`，并按顺序挂载 `projects/breakdown/casting/kb/clips` 五个子路由。
- 原 75 个 `@router.*` 装饰器（含双 `PATCH` 路径计 2 条）的 method/path 集合全部保留；新增 `DELETE /studio/projects/{pid}`、`GET /studio/projects/{pid}/episodes/{episode_no}/g1`、`GET /studio/projects/{pid}/casting/episodes-readiness`，路由总数为 78，且已随 `main.app` 挂载。
- 对应验收：`T1`。

### Agent B（新表、项目删除、删号级联）
- `STUDIO_TABLES_DDL` 与 `database.init_db()` 均建出 `studio_storyboards`、`studio_shots`、`studio_renders` 及 5 个指定索引；`studio_jobs` 实测保持 48 列。
- `storyboard_store.py` 提供分镜/镜头/渲染 CRUD、JSON 列自动解码、字段白名单校验与跨用户 404 隔离。
- `store.delete_project`：在 `BEGIN IMMEDIATE` 中校验在途/待核对 `studio_jobs` 与排队/运行中 `studio_renders` 并返回 409；外键安全顺序硬删运营子表，素材与项目软删，保留 `studio_jobs`、`studio_quotes`、`studio_exemplars`，登记并清理 `studio:<pid>` 文件目录。
- `database.delete_account_data` 在 `studio_projects` 前删除 3 张新表；在 `PRAGMA foreign_keys=ON` 下实测级联删除通过且无 FK 违规。
- 对应验收：`T2`、`T7`。

### Agent C（Seedream 5.5、画幅、PNG 去透明、TTS 锁）
- `image_seedream.DEFAULT_MODEL == "doubao-seedream-5-5-261028"`；模型优先级实测为显式参数 > `FIONA_STUDIO_SEEDREAM_MODEL` > `SEEDREAM_IMAGE_MODEL` > `DEFAULT_MODEL`。
- `size_for_aspect("16:9") == "2560x1440"`、`size_for_aspect("9:16") == "1440x2560"`，非法画幅抛 `MediaCallError`；`5120x2880` 被 `_parse_size`/`generate_sheet` 本地拒绝且不发请求；`generate_keyframe(..., aspect="9:16")` 经 `MockTransport` 实测请求体发送 `"1440x2560"`。
- RGBA PNG 与含 `transparency` 的 P 模式 PNG 经 `_decode_png` 后 `has_alpha=False` 且通过 `storage.validate_wan_image`（落盘于临时 `FIONA_STUDIO_DIR`）；不透明 RGB PNG 字节完全不变。
- `tts_cosy` 锁只覆盖取消检查、设置/恢复 `dashscope.api_key` 与构造合成器；两个线程用 `threading.Barrier(2, timeout=2.0)` 验证 `call()` 真正并行，成功与异常路径均恢复 `dashscope.api_key` 并按 `MediaCallError` 传播。
- `backend/tools/image_generation.py` 的 Seedream 默认型号仍为 `doubao-seedream-5-0-flash-260915`，未升级到 5.5。
- 对应验收：`T3`、`T4`。

### Agent D（分镜 schema、任务、Lint/Stats、按集 G1）
- `SHOT_PLAN_SCHEMA` 将 `edit_duration_s`/`gen_duration_s`/`asset_ids`/`dialogue_lines` 作为可选字段，旧输出仍通过校验；`EPISODE_SHOT_PLAN_SCHEMA` 强制全部 required 字段，缺任一项均报错；`TASKS["episode_shot_plan"]` 已注册。
- `task_hard_errors("episode_shot_plan", ...)` 实测拦截乱序 `no`、`gen_duration_s < edit_duration_s`、非法 `asset_ids`/`speaker_item_id`、`kb_text` 为真时缺少 `basis`。
- `normalize_shot` 兼容旧结构（`duration_s` → `edit_duration_s`/`gen_duration_s`、`dialogue` 合成 `dialogue_lines`）与新结构且不修改入参。
- `lint_shots`：`edit=2.5, gen=5` 无 `short-generation`；`edit=2.5, gen=3` 有 `short-generation`；`edit=6, gen=4` 有 `gen-shorter-than-edit` 且文案精确为「生成时长 4 秒小于剪辑时长 6 秒，成片裁切时画面长度不足」；旧 `duration_s=3.2` 仍有 `short-generation` 且不触发 `gen-shorter-than-edit`。
- `stats.accumulate` 优先使用 `edit_duration_s`（构造与 `duration_s` 相反的值验证 `avg_shot_s`）。
- 真实两集 + 三个总表条目（角色 A `[1]`、角色 B `[2]`、场景 C `[1,2]`）经真实 `breakdown_plan.get_episodes` 验证：`/episodes/1/g1` 返回 `ready=True` 且 `missing_voices` 含 A；`/episodes/2/g1` 返回 `ready=False` 且 `pending_items` 含 B；`/casting/episodes-readiness` 与逐集结果一致；`/episodes/99/g1` 返回 404；既有 `GET /casting` 的 `g1` 与 `setup` 字段形状未变。
- 对应验收：`T5`、`T6`。

### Agent E（前端删除、离线验收、报告）
- `frontend/lib/studio.ts` 新增 `deleteStudioProject(id, signal?)`，向 `projectPath(id)` 发送 `DELETE`。
- `frontend/components/studio/StudioShelf.tsx` 卡片改为 `<div className="ceramic-card flex min-w-0 flex-col rounded-2xl p-5">`，内部保留 `<Link ... className="block min-w-0 flex-1">` 及原有 `href="/studio/project?embed=1"`；底部提供两步删除（`删除` → `确认删除`/`取消`），复用 `beginMutation` + `busyRef` + `setBusy`，成功关闭确认并 `await refresh()`，失败（含 409）通过 `setError(studioErrorMessage(cause))` 展示并 `throw cause`，`finally` 复位忙碌状态并保留 `request.isCurrent()` 守卫；全文件零加粗。
- `frontend/lib/studio.ts` 中 `deleteStudioProject` 的 URL 编码、方法与 `AbortSignal` 传递由 Node 探针实测。
- 新增 `backend/tests/test_phase_b1_studio_prep.py`，覆盖 `T1`–`T8`，全部离线并自带非回环网络/DNS 守卫。
- 对应验收：`T1`–`T8` 与交付报告。

## 4. 实测命令与测试结果

以下命令均按串行顺序实际执行（前端命令在全部 pytest 结束后执行）：

1. 新测试单跑：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b1_studio_prep.py`
   - 结果：**15 passed**，46 warnings，`1.78s`（exit code 0）。
2. 工作室全量 + B1：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b1_studio_prep.py tests/test_studio_*.py`
   - 结果：**1884 passed**，46 warnings，`89.86s`（exit code 0）。
3. Node 纯 JS 仿真：
   - 命令：`cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py`
   - 结果：**87 passed**，46 warnings，`16.11s`（exit code 0）。
4. 前端类型检查：
   - 命令：`cd frontend && npx tsc --noEmit`
   - 结果：无输出，exit code 0。
5. 前端 lint：
   - 命令：`cd frontend && npm run lint -- --max-warnings=38`
   - 结果：25 problems（**0 errors, 25 warnings**），exit code 0；警告均在 `frontend/app/page.tsx` 与 `frontend/app/plaza/page.tsx`，本次修改的两个前端文件无告警。

6. 主控独立复跑工作室全量 + B1（含评审后补充 `_episode_g1` 简表 `voice_asset_id` 回退读取 `voice.approved_asset_id`）：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b1_studio_prep.py tests/test_studio_*.py`
   - 结果：**1884 passed**，46 warnings，`93.65s`（exit code 0）。
7. 主控独立复跑 Node 纯 JS 仿真：
   - 结果：**87 passed**，46 warnings，`15.73s`（exit code 0）。
8. 后端全量回归：
   - 命令：`cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -n auto --dist worksteal -q`
   - 结果：**9036 passed**，864 warnings，`104.45s`（exit code 0）。
9. 字节码编译检查：
   - 命令：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q backend`
   - 结果：无输出，exit code 0。
10. 前端构建（在全部 pytest 结束后串行执行）：
    - 命令：`cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`
    - 结果：`tsc` 无输出 exit 0；lint 0 errors / 25 warnings exit 0；`next build` 成功（Next.js 16.5.3，20 个静态/动态路由生成完成）。
11. 隔离临时副本变异测试（每次复制 `backend/` 到临时目录、排除 `.env*`/数据库/数据目录，应用变异后只跑对应 B1 用例；不修改工作区）：
    - `M1` 去透明禁用（`storage.ensure_opaque_png` 强制 `has_alpha=False`）→ T3 PNG 用例失败（`DID NOT RAISE HTTPException`）。
    - `M2` `tts_cosy` 将 `call()` 移回 `_API_KEY_LOCK` 内 → T4 并发用例失败（`MediaCallError`，Barrier 串行超时）。
    - `M3` `lint.py` 的 `_gen_duration` 忽略 `gen_duration_s` → T5 lint 用例失败（缺 `short-generation`）。
    - `M4` `_episode_g1` 改为全项目判断 → T6 用例失败。
    - `M5a` `delete_project` 移除在途 409 守卫 → T7 用例失败；`M5b` `delete_project` 误删 `studio_jobs` → T7 用例失败。
    - `M6` `delete_account_data` 移除 3 张新表级联删除 → T2 用例失败（`sqlite3.IntegrityError: FOREIGN KEY constraint failed`）。
    - 汇总：**全部 6 项变异均被测试杀死（ALL_MUTANTS_KILLED）**。

未发现 Agent A–D 文件导致测试失败的缺陷。

## 5. 未完成或需人工确认之处

1. **函数名事实差异**：规格 §0 写的是 `database.delete_user`，实际代码中函数名为 `async def delete_account_data(username)`（`backend/database.py:977`），删号时 `studio_*` 表的删除循环在 `backend/database.py:1105–1109`。本次验收测试按实际函数名 `database.delete_account_data` 验证，并在 `PRAGMA foreign_keys=ON` 且三张新表均有数据时确认级联删除成功、无 FK 违规。
2. **主控已补齐验收**：后端全量回归 9036 passed、`compileall` 通过、前端 `tsc`/`lint`/`npm run build` 通过、`M1`–`M6` 隔离临时副本变异测试全部被杀死，详见 §4 第 6–11 项；主控复核期间仅对 `casting._episode_g1` 的条目简表补充了 `voice_asset_id` 回退读取 `voice.approved_asset_id`（未改变既有 `state()` 的 `setup`/`g1` 形状），并复跑上述测试全绿。
3. 未执行任何 `git commit` / `git push` / `git checkout` / `npm install`；未修改 `frontend/package-lock.json`、`backend/tools/image_generation.py`、`backend/routers/chat.py`、`backend/studio/director_kb/cards/**`、`CLAUDE.md` 或任何既有测试文件；工作区仅保留白名单内变更供主控复核。
