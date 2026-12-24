# 04 独立复核报告：Phase B3（WO5 `⑤成片` 完整闭环）

- 复核日期：2026-12-23 14:02 EST（美东）/ 2026-12-24 03:02 CST（北京）
- 复核对象：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b3`（基线 `main` @ `9cff5df865b5066ca3b7f93065c01eefba70e49d`）
- 对照规格：`docs/tasks/2026-12-23-phase-b3-assembly/02-spec.md`
- 复核立场：全新上下文独立复核方；未修改任何代码、配置或测试文件；仅写入本文件；全部变异测试与探针均在 `/tmp/fiona-b3-rev-*` 副本内完成并已清理（`TMP_CLEAN`）。
- 最终裁决：**`PASS`**

> **说明**：执行者报告 `03-report.md` 仅作不可信线索参考；下文所有结论、数字、代码行为与安全校验结果均由本复核方独立实测核验。未读取/搜索/引用任何 `.env` / `.env.local` / API Key / `holdout_cases.json`，未运行 `npm run build`，未写入 `.next` 或 `frontend/node_modules`。

---

## 一、逐条验收核验与证据

### 1. 白名单、保护文件与冻结契约

| 核验项 | 独立实测结果 | 证据 |
| --- | --- | --- |
| 文件白名单（16 文件 + 输入规格 `02-spec.md`） | 通过 | `git status --porcelain` 与 `git ls-files --others --exclude-standard` 仅含：修改 7 项（`backend/routers/studio/__init__.py`、`backend/routers/studio/_common.py`、`backend/studio/casting_jobs.py`、`backend/studio/recovery.py`、`backend/studio/storage.py`、`backend/tests/test_phase_b2_storyboard.py`、`frontend/components/studio/StudioWorkbench.tsx`）+ 新增 9 项（`backend/routers/studio/assembly.py`、`backend/studio/assembly.py`、`backend/studio/assembly_jobs.py`、`backend/studio/render_engine.py`、`backend/tests/test_phase_b3_assembly.py`、`frontend/components/studio/AssemblyQuoteDialog.tsx`、`frontend/components/studio/AssemblyStage.tsx`、`frontend/lib/studio-assembly.ts`、`docs/tasks/2026-12-23-phase-b3-assembly/03-report.md`）及输入 `02-spec.md` |
| 受保护文件、`store.py`、`database.py` | 零改动 | `git diff --stat main` 未命中 `store.py`、`database.py`、`image_generation.py`、`chat.py`、`director_kb/cards/**`、`CLAUDE.md`、`{CastingStage,CastingQuoteDialog,QuoteDialog,StoryboardStage,StoryboardShotCard,StoryboardQuoteDialog}.tsx`、`package-lock.json` |
| `test_phase_b2_storyboard.py` 授权演进范围 | 仅 L1828–1845 | 仅新增 `storyboard_router` 精确 15 条路由集合断言，并将 `len(mounted) == 93` 改为 `>= 93`（未削弱 B2 路由回归保护） |
| `StudioWorkbench.tsx` 最小改动 | 仅 2 行 | 仅 `import AssemblyStage` 与替换 `index === 4` 为 `{stage === 4 && <AssemblyStage ... />}`，阶段 0–3 保持不变 |
| `/studio` 挂载路由数 | **105 条** | 独立 Python 枚举 `studio_router.router.routes` 实测 `MOUNTED_ROUTES: 105` |
| 数据库冻结列数 | 全部一致 | 独立调用 `database.init_db()` 建临时库并执行 `PRAGMA table_info`：`studio_jobs=48`、`studio_assets=19`、`studio_renders=19`、`studio_storyboards=18`、`studio_shots=26` |

### 2. 后端安全、并发与音视频管线精读审查

| 审查维度 | 结论 | 关键核验点与证据 |
| --- | --- | --- |
| 鉴权与越权 404 | 通过 | 独立检查 `routers/studio/assembly.py` 全部 **12 条**路由均挂载 `Depends(studio_user)` 并经 `_guarded` 封装；`HTTPException` 错误一律附带 `PRIVATE_HEADERS`（`private, no-store`）；`render_download_response`、`render_subtitle_response`、`asset_file_response` 均显式传 `headers=PRIVATE_HEADERS`。非本人/不存在/已归档项目、分镜、镜头、渲染、上传 BGM 与写歌工坊歌曲均返 `404`；`test_t1` 实测 12 条跨账号路由 + 匿名/外部账号全部返 `404` 且含 `private, no-store` |
| 路径逃逸与命令注入 | 通过 | `storage.save_render_video` 与 `save_subtitle` 经 `_component`（`^[A-Za-z0-9_-]+$`）与 `_parent`（`mkdir` 前后双校验 `resolve_path`）；`render_subtitle_response` 经 `storage.resolve_path`；`list_bgm_songs` 与 `_resolve_bgm`/`_validate_render_bgm` 经 `song.media.safe_audio_path` 校验且不暴露本地路径。独立探针实测：`save_subtitle("../escape" / "a/b" / "id\x00x")` 均被 `ValueError` 拦截；`resolve_path("../outside_secret.txt" / "/etc/passwd" / "sym_escape.srt")` 均返 `404`；`inspect_and_save_bgm` 对 `50MB+1` 字节及含 `\x00` 文件名均返 `422`；路由 `assembly_bgm_upload` 限制 `file.read(MAX_BGM_BYTES + 1)` 并 `finally: await file.close()`。`ffmpeg`/`ffprobe` 全程使用参数数组、`-nostdin`、`ffprobe` 带 `-protocol_whitelist file,pipe`，无 `shell=True` 或命令拼接 |
| 付费安全与定妆隔离 | 通过 | 本地 `ffmpeg` 合成不写 `studio_quotes`、不扣 `spend` 额度。可选配音走 `quote_dubbing`（15 分钟有效、预算校验、`kind='assembly_dubbing'`）→ `start_dubbing`（`BEGIN IMMEDIATE` 原子校验归属/未确认/未过期/镜头归属/预算，单次置 `confirmed`）→ `prepare_jobs` 写入 `kind='tts', item_id=None`，天然被 `casting.py` 的 `_JOBS_FILTER` 隔离；`_run_dubbing_tts` 以 `role='dub'` 版本化入库并取消同 `line_index` 旧版本选中，失败回滚且经 `_asset_path_referenced` 保护不误删共享文件 |
| 渲染门禁、并发与恢复 | 通过 | `create_render` 在 `BEGIN IMMEDIATE` 事务内复核 `status == 'approved'`、非空镜头、全部视频有效且未归档、BGM 归属、以及同 `storyboard_id` 无 `queued`/`running` 渲染（冲突返 `409`），阻断双开竞态；`store.delete_project` 已拦截在途 `studio_renders`。`assembly_jobs.execute_render` 持每 loop `Semaphore(1)` + CAS `queued -> running`，`cancel_render` 正确处理 `queued`（直接取消）、`running`（置事件并返 `cancel_requested: True`）、终态（`409`）；取消与超时均 `proc.kill()` + `wait()` 并落终态；`recovery._recover_renders()` 将重启滞留 `queued`/`running` 置为 `failed(restart_interrupted)` 且兼容无 `studio_jobs` 表的库 |
| WO3e 节奏统计幂等 | 通过 | `_record_stats_once` 在成片事务提交后执行，查同 `storyboard_id` 下全部 `status='succeeded'` 记录是否已有 `params.stats_recorded is True`；仅首次调用 `director_kb.stats.accumulate`，异常仅记 warning 并写回 `params.warnings`、不标 `stats_recorded=True`、绝不回滚成片 |
| 字幕降级与硬字幕像素核验 | 通过 | 无中文字体时降级 `effective_style="soft"` 并写入精确中文 warning，`srt_to_vtt` 正确转换毫秒分隔符与 `WEBVTT` 头。独立在 `/tmp` 用真实 `ffmpeg` 对比 `none` vs `default` vs `cinematic` 第 `0.5s` 帧像素差：`PIXEL_DIFF_DEFAULT=(430, 592, 850, 682)`、`PIXEL_DIFF_CINEMATIC=(454, 608, 832, 664)`（1280×720 下半屏），确认硬字幕**真实烧录进画面**，并非空转软字幕 |
| 其它边界检查 | 通过 | `storage.asset_file_response` 兼容 `meta` 字典/字符串与 `meta_json`，返回准确 `mime_type`；`upload_bgm` 失败回滚经 `_asset_path_referenced` 保护内容寻址文件；`studio_assets` 去重逻辑与现有上传口径一致 |

### 3. 前端代码精读审查

| 审查维度 | 结论 | 证据 |
| --- | --- | --- |
| 零加粗铁律 | 通过 | `grep` 扫描 `AssemblyStage.tsx`、`AssemblyQuoteDialog.tsx`、`StudioWorkbench.tsx`、`studio-assembly.ts`：`font-bold`/`font-semibold`/`font-medium`/`font-extrabold`/`font-black`/`font-weight`/`fontWeight`/`<b>`/`<strong>` **0 命中** |
| 非法字阶检查 | 通过 | `grep text-fs-14` **0 命中**；全部字阶为 `text-fs-12`、`text-fs-13`、`text-fs-15`、`text-fs-16.5`、`text-fs-18` |
| `uploadAssemblyBgm` `Content-Type` | 通过 | `grep Content-Type` 全 4 个前端文件仅命中 `studio-assembly.ts:246`（`jsonPost` helper）；`uploadAssemblyBgm` 直接传 `FormData`，未手动硬写 `Content-Type` |
| 账号隔离 `useAccountRequest` | 通过 | `AssemblyStage.tsx` 同时使用 `beginRead` / `beginMutation = useAccountRequest(owner)`，所有异步读取（`initialize`/`refresh`/`loadSongs`/`chooseEpisode`）与变更（`runMutation`）均检查 `request.isCurrent()` 后再更新状态 |
| 5 秒可见性感知轮询 | 通过 | 仅 `assemblyInflight(detail)` 为 `true` 时注册 5000ms `setTimeout`；`document.hidden` 时清表暂停、恢复可见立即 `tick()`、终态停表、操作锁持仓时跳过 |
| `<video>`、`<track>` 与下载 | 通过 | `src={studioAssetUrl(preview.video_asset_id)}`、`<track kind="subtitles" srcLang="zh" label="中文字幕" src={assemblySubtitleUrl(preview.id, "vtt")} default={true} />`、MP4 与 SRT 下载链接齐备（详见下文可优化项 #2） |

### 4. 独立测试与变异验证

1. **独立复跑 B3 验收测试（Node 20 仿真模式）**：
   - 命令：`cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -v tests/test_phase_b3_assembly.py`
   - 结果：**`26 passed, 46 warnings in 13.47s`**（**0 failed, 0 skipped**）。
   - 核实真实 `ffmpeg`/`ffprobe`、中文字体与 Node+TypeScript 前端仿真全部实际执行通过（无任何 `SKIPPED`）。46 条 warning 均为既有 `slowapi` 在 Python 3.14 下的 `asyncio.iscoroutinefunction` DeprecationWarning。
2. **新测试洁净度审查**：
   - `grep` 核实 `test_phase_b3_assembly.py` 不依赖 git 历史、不读取 `.env` 或仓外文件、未在命令中硬编码 `--no-experimental-strip-types`（仅 docstring 说明）。
3. **独立 `/tmp` 变异测试（与报告中 M1–M6 完全不同）**：

| 编号 | 变异点（仅在 `/tmp` 副本） | 目标测试 | 结果 | 说明 |
| --- | --- | --- | --- | --- |
| N1b | `backend/studio/render_engine.py` `_run_ffmpeg` 移除全部 3 处取消分支的 `await _kill_process(proc)` | `test_t5_run_ffmpeg_cancel_and_timeout_fake_process`、`test_t5_execute_render_cancel_kills_process_and_marks_cancelled` | **`rc=1` 击杀**（2 failed） | 断言 `proc.killed == 1` 失败（实际为 0）；注：仅改单处 `cancel_event.is_set()`（N1）时因 `_run_ffmpeg` 存在双层取消守卫而存活（`rc=0`） |
| N2 | `backend/studio/storage.py` `inspect_and_save_bgm` 绕过 `BGM_EXTENSIONS` 扩展名白名单 | `test_t3_bgm_upload_rejects_bad_files_and_stores_wav` | **`rc=1` 击杀**（1 failed） | `notes.txt` 不再返回含「配乐仅支持」的 `422` |
| N3b | `frontend/components/studio/AssemblyStage.tsx` 移除轮询 `useEffect` 内全部 `!document.hidden` 判断 | `test_t7_assembly_stage_polling_visibility_and_episode_switch` | **`rc=1` 击杀**（1 failed） | `hidden=true` 后定时器未被停表（`1 !== 0`）；注：仅删 `schedule()` 内判断（N3）时因 `visibility()` 直接清表且未调用 `schedule()` 而存活（`rc=0`） |

所有 `/tmp/fiona-b3-rev-*` 临时目录均已删除并确认 `TMP_CLEAN`。

---

## 二、必须修复项

**无（0 项）。**

对照 `02-spec.md` 的全部功能契约、安全红线、冻结列数、路由数量、零加粗纪律与验收条件，均已完整满足且经独立实测验证。

---

## 三、可优化项（非阻塞，建议后续迭代跟进）

1. **【优先】同镜多句配音混音时间重叠（规格级局限）**
   - 位置：`backend/studio/render_engine.py`（L711–715、L979–995）
   - 实测证据：在 `/tmp` 构造单镜 2 段配音（`d1.wav` + `d2.wav`）并捕获 `_mix_audio` filtergraph：
     `[1:a:0]...adelay=0|0[dub1];[2:a:0]...adelay=0|0[dub2];[base][dub1][dub2]amix=inputs=3...`
   - 说明：`02-spec.md` §3.1 本身定义了 `dub_paths: list[Path]` 且对齐本镜 `start_s`，因此不算偏离本批规格；但实际多句台词都配音后会同时叠加播放。建议后续批次将 `dub_paths` 扩展为带句序/时长的结构，按前一句音频时长（或字幕 cue 的 `start_s`）依次累加 `adelay` 顺序排布。

2. **【优先】无台词集 `<track>` 与 SRT 链接 404，以及硬字幕预览双字幕**
   - 位置：`frontend/components/studio/AssemblyStage.tsx`（L1069–1083）
   - 说明：当前仅判断 `preview.subtitle_style !== "none"` 就渲染 `<track default>` 与「下载 SRT 字幕」链接。若某集无台词（`preview.subtitle_asset_id === null`），浏览器会请求 `/subtitle?format=vtt` 触发 404，下载 SRT 也会 404；另当 `effective_subtitle_style` 为 `default` / `cinematic` 时，画面已烧录硬字幕，再挂 `<track default />` 会在浏览器预览时显示两层字幕。建议下载链接和 `<track>` 均加上 `Boolean(preview.subtitle_asset_id)` 判断，并对已烧录硬字幕的版本去掉 `default`（或仅在 `effective_subtitle_style === "soft"` 时默认开启 `<track>`）。

3. **渲染历史版本号顺序倒置**
   - 位置：`frontend/components/studio/AssemblyStage.tsx`（L1135）
   - 说明：`renders` 按最新在前（`ORDER BY created_at DESC, id DESC`）返回，但标签写成 `第 {index + 1} 版`，导致最新渲染显示为「第 1 版」、更早的显示为「第 2 版」。建议改为 `第 {renders.length - index} 版`（或显式标注「最新」）。

4. **无 `speaker_item_id` 台词的前端门禁提示不一致**
   - 位置：`backend/studio/assembly.py`（L377–394 vs L494–508）
   - 说明：`get_episode_assembly` 按规格跳过 `speaker_item_id` 为空的台词，`missing_voice_characters` 为空，前端「报价生成配音」按钮可点；但点击后 `quote_dubbing` 会按规格返回 `409`（后端安全拦截正确）。建议后续让 `get_episode_assembly` 与 `quote_dubbing` 对缺失 `speaker_item_id` 的口径保持一致，避免可点后报 409。

5. **纵深防御与小体验优化**
   - `backend/studio/render_engine.py` `_ffmpeg_args`：除 `ffprobe` 外，可一并为 `ffmpeg` 增加 `-protocol_whitelist file,pipe` 作纵深防御。
   - `backend/studio/assembly.py` `render_subtitle_response`：除 `storage.resolve_path(rel_path)` 外，可再校验路径位于 `f"{render['project_id']}/renders/"` 前缀下；并按需为 `format=srt` 增加 `Content-Disposition: attachment` 响应头以兼容跨源下载。
   - `backend/studio/render_engine.py` `_mix_audio`：当 `bgm_loop=False` 且 BGM 短于 `total_dur` 时，淡出窗 `afade=t=out` 落在音频自然结束之后（不报错，但结尾略突然），可按实际 BGM 时长收口淡出。
   - `frontend/components/studio/AssemblyStage.tsx`：上传配乐的 `<input type="file">` 在 `onChange` 处理后重置 `event.target.value = ""`，避免用户失败后重选同一文件不触发事件；`handleUploadBgm` 上传本地配乐后无需重复调用 `listAssemblyBgmSongs`。
   - `backend/studio/assembly_jobs.py` `cancel_render`：在仅通过单测直接调用（未经过 `schedule_render`）且状态为 `queued` 时，新建的 `_CANCEL_EVENTS[render_id]` 未在直接置 `cancelled` 后 pop（不影响生产 `schedule_render` 路径，因完成回调会清理）。
   - `backend/tests/test_phase_b3_assembly.py`：`test_t4_render_episode_default_burns_subtitles_when_font_available` 可补充画面底部像素差分断言（本复核已在 `/tmp` 实测确认烧录生效）；`test_t7_assembly_stage_polling_visibility_and_episode_switch` 可增加「`tick` 完成时页面恰为 hidden」场景以覆盖 `schedule()` 的 `!document.hidden` 分支。

---

## 四、给执行者的二次修改指令

本单裁决为 **`PASS`**，无需二次修改；上述第三节可优化项留待后续迭代排期处理（建议优先纳入 #1 同镜多句配音顺序对齐与 #2 无台词/硬字幕 `<track>` 条件判断）。

---

## 五、最终裁决

**`PASS`**
