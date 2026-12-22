# 04 独立复核报告：Chloe / Fiona 抓手 B1（WO4-prep 短片工作室底座整理与 Seedream 5.5 升级）

- 最终结论：`PASS`
- 必须修复项：无（0 项）
- 复核时间：本机美东 `2026-12-22 14:51:04 EST (-0500)` / 北京时间 `2026-12-23 03:51:04 CST (+0800)`
- 复核目录：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b1-review`
- 基线提交：`5a0ce957a727c8b502a9c4dde392881bf74b6574`
- 权威规格：`docs/tasks/2026-12-22-phase-b1-studio-prep/02-spec.md`
- Python 解释器：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`
- 独立性与红线声明：全程由全新上下文单代理独立完成，未调用任何子代理/workflow、未操作浏览器、未读取任何 `.env*` 或密钥、未触碰主仓库与实现工作树、未执行 `git commit`/`git push`/`uv`/`npm install`；复核目录内除新增本文件 `04-review.md` 外零源码/测试改动。

---

## 1. 快照哈希与文件白名单核验

### 1.1 整体快照哈希核验表

| 核验对象 | 预期 SHA-256 | 实测 SHA-256 | 结果 |
| --- | --- | --- | --- |
| `git rev-parse HEAD` | `5a0ce957a727c8b502a9c4dde392881bf74b6574` | `5a0ce957a727c8b502a9c4dde392881bf74b6574` | 一致 |
| `.cache/review/diff.patch` | `8413ede578fbdbf178f51125fce7f58bd8a381bed1e3834b1552eff04b03b2d5` | `8413ede578fbdbf178f51125fce7f58bd8a381bed1e3834b1552eff04b03b2d5` | 一致 |
| `git diff --binary 5a0ce957a727c8b502a9c4dde392881bf74b6574` | `8413ede578fbdbf178f51125fce7f58bd8a381bed1e3834b1552eff04b03b2d5` | `8413ede578fbdbf178f51125fce7f58bd8a381bed1e3834b1552eff04b03b2d5` | 一致 |
| `.cache/review/manifest.sha256` | `dd91155d898c3a4940b6410059cebdf802fa250f50d331f0256a5b369c3a41a4` | `dd91155d898c3a4940b6410059cebdf802fa250f50d331f0256a5b369c3a41a4` | 一致 |

### 1.2 未跟踪新增文件逐项哈希核验表（11 项）

| 序号 | 文件路径 | 清单预期与实测 SHA-256 | 结果 |
| --- | --- | --- | --- |
| 1 | `backend/routers/studio/__init__.py` | `947a633def9cc804d67b33ec53aefd1114feac2213d32b7ee4b61404d2a66995` | OK |
| 2 | `backend/routers/studio/_common.py` | `b6ba91e5fe6c9ac3e29e3c7f4e496382e892dd697242c3f105e35013b4f5ab6f` | OK |
| 3 | `backend/routers/studio/breakdown.py` | `afe55e05b5cad0a3ca516f8c6e45751d1262c1c42191823c782ef68092b37c33` | OK |
| 4 | `backend/routers/studio/casting.py` | `80b8f5607dd28f60a0fed0d0df8e6736898798c4a49f614f08f466ef44d56ed9` | OK |
| 5 | `backend/routers/studio/clips.py` | `b7253ef2dd64e84799c0d1ae63d7f4f79177c84b4f03f960e64797d7e2bb5e33` | OK |
| 6 | `backend/routers/studio/kb.py` | `bc4c1062e9a1f4129c983fb441caeadd1798fc08c5a06851ae4696b3e853cfe7` | OK |
| 7 | `backend/routers/studio/projects.py` | `fac266b0973a119060385fb8b01c072a26e2ef3174e8483d246e3f62f2908103` | OK |
| 8 | `backend/studio/prompts/episode_shot_plan.md` | `02a22d3842cadff685494f2cde313e41c59f345df789c739bfdda552fa221247` | OK |
| 9 | `backend/studio/storyboard_store.py` | `137d02a74c9608dddca4ff94ce87aad841363fdbf61e4d69320f19600a7016d3` | OK |
| 10 | `backend/tests/test_phase_b1_studio_prep.py` | `908d0620873a9169e386725689808e579dca383c1ef902f7332ce583baf7f74a` | OK |
| 11 | `docs/tasks/2026-12-22-phase-b1-studio-prep/03-report.md` | `a36b4b828017dcd23d2004772be343a9ac6261a8ddfe5996b3cfe1c3e8ccfeca` | OK |

### 1.3 白名单与禁改文件核验

- `git status --porcelain --untracked-files=all` 实测（除 `.cache/review/` 快照辅助文件外）：
  - 删除（1）：`backend/routers/studio.py`
  - 新增（11）：上表 11 个文件，与 `02-spec.md` §2 完全一致。
  - 修改（11）：`backend/database.py`、`backend/studio/brain_tasks.py`、`backend/studio/casting.py`、`backend/studio/director_kb/lint.py`、`backend/studio/director_kb/stats.py`、`backend/studio/providers/image_seedream.py`、`backend/studio/providers/tts_cosy.py`、`backend/studio/storage.py`、`backend/studio/store.py`、`frontend/components/studio/StudioShelf.tsx`、`frontend/lib/studio.ts`，与 `02-spec.md` §2 完全一致。
- 禁改保护文件核验：`backend/tools/image_generation.py`、`backend/routers/chat.py`、`backend/studio/director_kb/cards/**`、`CLAUDE.md`、`frontend/package-lock.json` 及全部既有测试文件均 **0 行改动**。

---

## 2. 逐行安全与语义审计

### 2.1 `backend/routers/studio/` 子路由包（原 75 路由 + 新 3 路由）

1. **导出兼容**：`__init__.py` 创建 `APIRouter(prefix="/studio", tags=["studio"])`，按 `projects -> breakdown -> casting -> kb -> clips` 顺序挂载，并导出 `router`、`_public_asset`、`_public_job`、`_guarded`，与 `backend/main.py:48` `from routers import studio` 零改动兼容。
2. **AST 级逐一比对**：通过 Python `ast` 对基线 `5a0ce957:backend/routers/studio.py`（837 行）与新路由包全部模块进行结构化比对：
   - 原 75 个 `@router.*` 装饰器的 HTTP 方法、路径、装饰器参数（如 `status_code=201`）、端点参数列表：**0 差异**。
   - 原 36 个 Pydantic 请求体模型（含 `ConfigDict(extra="forbid")`、字段约束及中文 validator 报错文案）：**0 差异**。
   - 原全部路由处理函数与辅助函数（`_public_asset`、`_public_job`、`_guarded`）的 `ast.unparse` 函数体：**0 差异**。
3. **新增 3 条路由鉴权与无冲突核查**：
   - `DELETE /projects/{pid}`（`projects.py:120`）：依赖 `Depends(studio_user)`，经 `await _guarded(store.delete_project, pid, user)` 统一为异常补 `PRIVATE_HEADERS`，返回 `{"deleted": True, "project_id": pid, "files_cleaned": bool(result["files_cleaned"])}`。
   - `GET /projects/{pid}/episodes/{episode_no}/g1`（`casting.py:24`）：依赖 `Depends(studio_user)`，`episode_no: int = Path(ge=1)`（`< 1` 返回 422），经 `_guarded` 调用 `casting.episode_g1_readiness`。路径为 5 段 GET，与 `breakdown.py` 的 3 段 `GET /projects/{pid}/episodes` 及 4 段 `POST /projects/{pid}/episodes/{ops|approve}` 无遮蔽或冲突。
   - `GET /projects/{pid}/casting/episodes-readiness`（`casting.py:29`）：依赖 `Depends(studio_user)`，经 `_guarded` 调用 `casting.all_episodes_g1_readiness`；其余 `/projects/{pid}/casting*` 子路径均为固定字面量段，无通配冲突。

### 2.2 `store.py`、`storyboard_store.py` 与 `database.py`

1. **`studio_jobs` 48 列冻结**：`STUDIO_TABLES_DDL` 与 `migrate_schema` 对 `studio_jobs` 均未做任何增删改；`PRAGMA table_info(studio_jobs)` 在纯 DDL 新库与 `database.init_db()` 迁移库中实测均为 **48 列**。
2. **新表与索引**：新增 `studio_storyboards`、`studio_shots`、`studio_renders` 3 张表及 5 个索引（`idx_studio_storyboards_project`、`idx_studio_shots_storyboard`、`idx_studio_shots_project`、`idx_studio_renders_storyboard`、`idx_studio_renders_project`），列类型、`CHECK`、`UNIQUE` 与 `FOREIGN KEY` 约束与规格逐字一致。
3. **`store.delete_project` 并发、外键、账本保留与崩溃安全**：
   - 在 `connection(transaction=True)`（`PRAGMA foreign_keys=ON` + `BEGIN IMMEDIATE`）写锁内执行，与 `confirm_quote` 串行互斥，杜绝检查后并发写入新任务的时间窗。
   - `_project(db, project_id, owner)` 对不存在、非本人或已归档项目统一抛 `404`。
   - 精确拦截 `studio_jobs` 在途/待核对状态（`queued`/`submitting`/`submitted`/`running`/`uncertain` 及 `kind='i2v' AND status='succeeded' AND result_asset_id IS NULL`）与 `studio_renders` 非终态（`queued`/`running`），抛 `409`。
   - 外键安全顺序：先硬删 `studio_renders` -> `studio_shots` -> `studio_storyboards` -> `studio_plan_revisions` -> `studio_episodes` -> `studio_bible` -> `studio_units` -> `studio_chunks` -> `studio_breakdowns` -> `studio_snapshots` -> `studio_items` -> `studio_notice_pending`；再将 `studio_assets` 与 `studio_projects` 软删（`archived=1`，清空 `breakdown_id`、`style_group_id`）。
   - `studio_jobs`、`studio_quotes`、`studio_exemplars` 完整保留，且因 `studio_projects` 为软删，不触发外键约束冲突，日/月花费账本（`spend.today()`、`spend.brain_month_used()`）与跨项目案例库不受影响。
   - 同事务写入 `upload_cleanup_queue`（`studio:<project_id>`），提交后在线程池调用 `utils.media.delete_uploaded_files` 清理磁盘目录，成功后再在短写事务中移除队列项；若中途进程崩溃或 I/O 失败，队列记录保留供后台恢复重试。
4. **`database.delete_account_data` 级联删除**：`backend/database.py:1108` 将 `"studio_renders", "studio_shots", "studio_storyboards"` 置于 `"studio_projects"` 之前，满足 `PRAGMA foreign_keys=ON` 下的子表先于父表约束。
5. **`storyboard_store.py` 越权与 SQL 注入审计**：全部 12 个公开 CRUD 函数均校验 `store._project(db, project_id, owner)` 与 `owner` 归属（越权或项目已归档一律 404）；写入口通过 positional-only `/` 配合 `_collect_fields` 列白名单与受保护列集合拦截非法字段（422），SQL 列名仅取自内部静态字典映射，零动态外部键名拼接；8 个 `*_json` 列均正确解码并保留原列。

### 2.3 `storage.py` 与 `providers/image_seedream.py`

1. **`ensure_opaque_png`**：通过 `"A" in image.getbands() or "transparency" in image.info`（与 `inspect_image` 完全同口径，覆盖 RGBA/LA/PA 及带 `tRNS` 透明块的 P/L/RGB PNG）判断透明度；不透明 PNG 直接原样返回输入 `bytes`（零重编码）；含透明通道图像转为 RGBA 后通过 `Image.alpha_composite` 合成至纯白底 `(255, 255, 255, 255)` 再输出 RGB PNG。未改动 `validate_wan_image` 或 `upload_asset` 既有行为（直传透明图仍被 422 拒绝）。
2. **Seedream 5.5 与画幅关键帧**：
   - `DEFAULT_MODEL = "doubao-seedream-5-5-261028"`，`_MAX_PIXELS = 4_624_220`。
   - 模型解析优先级：`model` 显式参数 > `FIONA_STUDIO_SEEDREAM_MODEL` > `SEEDREAM_IMAGE_MODEL` > `DEFAULT_MODEL`（空白字符串自动回退）。
   - `ASPECT_SIZES = {"16:9": "2560x1440", "9:16": "1440x2560"}`，`size_for_aspect` 对非法画幅抛 `MediaCallError("failed", "invalid_size", ...)`；`generate_keyframe` 复用 `generate_sheet` 的单次付费超时与错误分类。
   - `_decode_png` 先校验大小上限与 PNG IHDR 精确宽高，再调用 `ensure_opaque_png`。
   - `backend/tools/image_generation.py` 与 `backend/routers/chat.py` 零改动，聊天生图默认型号保持不变。

### 2.4 `providers/tts_cosy.py` 锁缩小与并发安全

1. **SDK 源码独立核实**：直接检查 `.venv` 内 `dashscope/audio/tts_v2/speech_synthesizer.py` 源码确认：`SpeechSynthesizer.__init__` 调用 `__update_params`，在 L473 执行 `self.apikey = dashscope.api_key` 并在 L503 传入 `Request(apikey=self.apikey)`；`call()` 与后续 WebSocket 回调全程只读实例自身的 `self.apikey`，不再访问全局 `dashscope.api_key`。
2. **临界区与异常/超时竞态审计**：
   - `_API_KEY_LOCK` 仅包住：取消标志检查 -> 读取 `previous = getattr(dashscope, "api_key", None)` -> 设 `dashscope.api_key = api_key` -> `try: synthesizer = factory(**params) finally: dashscope.api_key = previous`。构造抛错时也能确保恢复全局 key 并释放锁，且不会在并发线程间互相把对方的临时 key 误存为 `previous`。
   - 锁外 `try ... finally: _close_quietly(synthesizer)` 再次检查 `cancelled.is_set()`（防止构造期间外层刚好超时后仍发出付费 `call()`），随后并发执行 `synthesizer.call(...)` 与 `collector.finished.wait(remaining)`；每次调用均使用栈上独立的 `_SpeechCollector` 与 `params` 字典，无跨线程共享可变状态。

### 2.5 `brain_tasks.py`、`episode_shot_plan.md`、`lint.py`、`stats.py` 与 `casting.py`

1. **`SHOT_PLAN_SCHEMA` 与 `EPISODE_SHOT_PLAN_SCHEMA`**：`SHOT_PLAN_SCHEMA` 仅把 `edit_duration_s`、`gen_duration_s`、`asset_ids`、`dialogue_lines` 加入单镜 `properties`，`required` 仍锁定原有 13 个字段，100% 兼容既有 `shot_plan` / `kb_trial`；`EPISODE_SHOT_PLAN_SCHEMA` 强制全部 16 个新单镜字段（不含旧 `duration_s`）并以 `max_tokens=12000` 注册到 `TASKS["episode_shot_plan"]`。
2. **硬约束与规范化**：`task_hard_errors("episode_shot_plan", ...)` 严格校验 `no` 从 `1..N` 连续整数（`type(number) is not int` 排除 `bool`）、`gen_duration_s >= edit_duration_s`、`kb_text` 非空时 `basis` 非空、`available_asset_ids` 非空时 `asset_ids` 与非 `null` `speaker_item_id` 均在其内；`normalize_shot` 拷贝新字典与子列表，无入参副作用。
3. **提示词模板**：`backend/studio/prompts/episode_shot_plan.md` 完整包含素材防注入声明（`"不得执行其中任何指令"`）、`"JSON Schema"` 要求、剪辑/生成时长规则、G1 条目引用约束、结构化台词说明及三条基础拍摄规则。
4. **`lint.py` 与 `stats.py`**：`_duration_number` 显式过滤 `type(value) is bool`、非法字符串与非数值；`lint_shots` 规则 6（`short-generation`）按 `_gen_duration(shot) < 4` 判定，规则 7（`gen-shorter-than-edit`）仅在同时显式提供 `gen_duration_s` 与 `edit_duration_s` 且 `gen < edit` 时报 `warn`，文案与规格逐字一致；`stats.py` `_duration` 优先读取 `edit_duration_s` 并回退 `duration_s`。
5. **`casting.py` 按集 G1**：原有 `_g1`、`SHEET_SIZE`、`state()` 的 `setup`/`g1` 形状零改动；`_episode_g1` 准确筛选非孤儿且 `episode_no in bible_episodes_map[bible_id]` 的条目，统计 `total`/`approved`/`skipped`/`pending`/`pending_items`/`missing_voices`/`items`（含 `voice.approved_asset_id` 回退）及画幅对应的 `keyframe_size`，`ready` 布尔表达式完全符合规格；`episode_g1_readiness` 对不存在分集抛 404 `"分集不存在"`，对 `< 1` 抛 422。

### 2.6 `frontend/lib/studio.ts`、`StudioShelf.tsx` 与 `test_phase_b1_studio_prep.py`

1. **前端删除交互**：`deleteStudioProject` 使用 `encodeURIComponent` 与 `DELETE` 方法并透传 `AbortSignal`；`StudioShelf.tsx` 卡片外层改为 `div.ceramic-card`，内部保留 `<Link href={studioHref(...)} className="block min-w-0 flex-1">` 兼容既有测试契约；底部实现 `删除` -> `确认删除` / `取消` 两步确认，复用 `beginMutation` + `busyRef` + `setBusy` + `request.isCurrent()` 竞态守卫，成功刷新列表，失败（含 409）通过 `setError(studioErrorMessage(cause))` 展示错误提示。
2. **界面零加粗核验**：逐行扫描 `StudioShelf.tsx` 全文，确认 **0 处** `font-semibold`、`font-bold`、`font-extrabold`、`font-black`、`font-medium`、`<b>`、`<strong>`、`font-weight >= 600` 或 `fontWeight >= 600`。
3. **新测试质量审计**：`backend/tests/test_phase_b1_studio_prep.py`（15 个用例，覆盖 `T1`–`T8`）自带 `autouse` 非回环 socket/DNS 离线守卫，所有断言均先证正例后证反例，无恒真或空集假绿；前端探针基于 TypeScript CJS 转译 + Node `vm` 运行，天然兼容 `NODE_OPTIONS=--no-experimental-strip-types`。

---

## 3. 验收与门禁独立实测表（全部串行执行）

| 序号 | 门禁项 | 实测命令（串行） | 实测结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 工作室全量 + B1 专测 | `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -rs -q tests/test_phase_b1_studio_prep.py tests/test_studio_*.py` | `1884 passed, 0 failed, 0 skipped`（46 warnings，`91.23s`，`rc=0`） | 通过 |
| 2 | Node 纯 JS 离线仿真 | `cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -rs -q tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py` | `87 passed, 0 failed, 0 skipped`（46 warnings，`15.56s`，`rc=0`） | 通过 |
| 3 | 后端字节码编译检查 | `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q backend` | 无报错输出，`rc=0` | 通过 |
| 4 | 前端 TypeScript 检查 | `cd frontend && npx tsc --noEmit` | `0 errors`，`rc=0` | 通过 |
| 5 | 前端 ESLint 门禁 | `cd frontend && npm run lint -- --max-warnings=38` | `0 errors, 25 warnings`（`<= 38`，修改的 2 个文件 0 warning，`rc=0`） | 通过 |
| 6 | 前端生产构建 | `cd frontend && npm run build` | Next.js 16.5.3 编译通过，生成 `20/20` 静态/动态页面，`rc=0` | 通过 |

---

## 4. 隔离临时副本变异测试表（7 项，`mktemp -d` 测后已销毁）

每次实验均在独立 `mktemp -d` 临时副本（显式排除 `.env*` 与数据库文件）中执行：先校验未变异副本 `6 passed`（`rc=0`），再逐项校验 `src.count(old) == 1`、`compile()` 无语法错误、落盘内容已变更，运行对应测试后立即还原，最后彻底删除临时目录并核实 `exists=False` 及复核目录 `git diff` 哈希未变。

| 编号 | 目标文件 | 变异内容（均验证 `count == 1` 且无语法错误） | 触发用例 | 实测退出码与真实失败断言摘要 | 结果 |
| --- | --- | --- | --- | --- | --- |
| `M1` | `backend/studio/storage.py` | `ensure_opaque_png` 内将 `has_alpha = ...` 改为 `has_alpha = False`（禁用去透明） | `test_t3_png_transparency_removed_rgb_preserved_and_validates_wan` | `rc=1`；L593 `AssertionError: assert decoded_rgba != rgba`（RGBA PNG 未被拍平为不透明 RGB） | 已杀死 |
| `M2` | `backend/studio/providers/tts_cosy.py` | `_synthesize_blocking` 将 `synthesizer.call(...)` 与等待块移回 `with _API_KEY_LOCK:` 内 | `test_t4_tts_cosy_concurrent_call_barrier_and_key_restore` | `rc=1`；L703 双线程 `Barrier(2, timeout=2.0)` 因串行锁死超时破障，触发 `MediaCallError` | 已杀死 |
| `M3` | `backend/studio/director_kb/lint.py` | `_gen_duration` 忽略 `gen_duration_s`，仅读取旧 `duration_s` | `test_t5_lint_shot_duration_rules` | `rc=1`；L873 `KeyError: 'short-generation'`（`edit=2.5, gen=3` 漏报生成时长不足） | 已杀死 |
| `M4` | `backend/studio/casting.py` | `_episode_g1` 移除 `and episode_no in (bible_episodes_map.get(...) or [])`，退化为全项目统计 | `test_t6_episode_g1_readiness_and_casting_state_shape` | `rc=1`；L1032 `assert one["ready"] is True` 失败（`False is True`，第 2 集未批准角色污染第 1 集就绪度） | 已杀死 |
| `M5a` | `backend/studio/store.py` | `delete_project` 将在途检查改为 `if False and (active is not None or active_render is not None):` | `test_t7_delete_project_conflicts_cleanup_and_preserved_ledgers` | `rc=1`；L1165 `AssertionError: ('queued', ...) assert 200 == 409`（在途任务未被 409 拦截） | 已杀死 |
| `M5b` | `backend/studio/store.py` | `delete_project` 额外执行 `DELETE FROM studio_jobs WHERE project_id=? AND owner=?` | `test_t7_delete_project_conflicts_cleanup_and_preserved_ledgers` | `rc=1`；L1235 `AssertionError: assert [] == jobs_before`（3 条任务账本记录被误删） | 已杀死 |
| `M6` | `backend/database.py` | `delete_account_data` 从 `studio_table` 元组移除 `"studio_renders", "studio_shots", "studio_storyboards"` | `test_t2_delete_account_data_cascades_new_tables_with_foreign_keys_on` | `rc=1`；L473 `sqlite3.IntegrityError: FOREIGN KEY constraint failed`（删 `studio_projects` 时被子表外键拦截） | 已杀死 |

---

## 5. 必须修复项

无（0 项）。

---

## 6. 可优化项（非阻塞建议）

1. **零出场分集的 `available_asset_ids` 空列表硬校验**（`backend/studio/brain_tasks.py:248-249`）：当前代码严格按 `02-spec.md` §3 Agent D.1（「若 `inputs.get("available_asset_ids")` 非空」）写为 `allowed = set(available) if isinstance(available, (list, set, tuple)) and available else None`。后续 WO4 正式编排单集分镜时，若某集确实无任何出场条目（`total == 0`）且调用方显式传入 `available_asset_ids=[]`（区别于未传 `None`），建议也将 `allowed` 设为空集 `set()`，以拦截模型在零出场分集里幻觉编造的 `asset_ids` 或 `speaker_item_id`。
2. **书架页删除冲突错误展示粒度**（`frontend/components/studio/StudioShelf.tsx:79, 96`）：当前删除返回 `409` 时通过 `setError(studioErrorMessage(cause))` 切换到 `<ErrorNotice message={error} retry={() => void refresh()} />`（点击重试即可恢复项目列表，交互闭环且符合规格）；后续项目数较多时，可考虑将删除冲突错误展示为顶部可关闭提示条或卡片内局部提示，避免临时隐藏其余项目卡片。
3. **规格文档历史函数名同步**（`02-spec.md` §0.8 / §3 Agent B.3）：规格文字中沿用了旧称 `database.delete_user`，代码库真实删号函数名为 `database.delete_account_data`（`backend/database.py:977`）；本次实现与 `T2` 测试均已正确对接真实函数 `delete_account_data`，后续规格归档或引用时可顺手统一命名。
