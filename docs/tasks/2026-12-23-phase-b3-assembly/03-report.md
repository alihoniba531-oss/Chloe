# 03 报告：Phase B3（WO5 `⑤成片` 完整闭环）

## 并行拆分表

| 代理 | 负责文件（动作） | 状态 |
| --- | --- | --- |
| Agent A | `backend/studio/render_engine.py`（新增）、`backend/studio/assembly_jobs.py`（新增）、`backend/studio/storage.py`（修改）、`backend/studio/casting_jobs.py`（修改）、`backend/studio/recovery.py`（修改） | 已完成（实现文件已落盘；门禁与变异复核由主代理补录） |
| Agent B | `backend/studio/assembly.py`（新增）、`backend/routers/studio/assembly.py`（新增）、`backend/routers/studio/_common.py`（修改）、`backend/routers/studio/__init__.py`（修改）、`backend/tests/test_phase_b2_storyboard.py`（修改，仅 L1837 路由子集演进） | 已完成（实现文件已落盘；门禁与变异复核由主代理补录） |
| Agent C | `frontend/lib/studio-assembly.ts`（新增）、`frontend/components/studio/AssemblyQuoteDialog.tsx`（新增）、`frontend/components/studio/AssemblyStage.tsx`（新增）、`frontend/components/studio/StudioWorkbench.tsx`（修改，仅导入并替换 `index === 4`） | 已完成（实现文件已落盘；门禁与变异复核由主代理补录） |
| Agent C（门禁修复回合） | `frontend/components/studio/AssemblyStage.tsx`（仅将两处非法 `text-fs-14` 改为合法字阶 `text-fs-15` 与 `text-fs-16.5`） | 已完成（全仓门禁发现 F10 字号规则命中后派发的唯一修复代理；修复后复跑通过） |
| Agent D | `backend/tests/test_phase_b3_assembly.py`（新增）、`docs/tasks/2026-12-23-phase-b3-assembly/03-report.md`（新增） | 已完成（本报告与测试已落盘；指定验收命令 `51 passed`） |
| 主控（lead） | 文件白名单检查、§4 验收命令独立复跑、6 项 `/tmp` 隔离变异测试、报告整理 | 已完成；全部主控门禁与 M1–M6 变异击杀见下文 |

> 实际通过工作流派出并完成的代理共 5 个实例：Agent A、Agent B、Agent C、Agent D（并行 A/B/C 后串行 D）以及全仓门禁失败后派发的 Agent C 门禁修复回合。所有代理任务均禁止调用 `subagent` / `subagent_fork` / `workflow`，主代理仅执行拆分、派发、汇总、白名单检查、门禁自检、变异测试与报告整理。

---

## 变更总结

### 1. 修改/新增文件清单（16 文件，与规格白名单精确对应）

| 代理 | 动作 | 文件路径 |
| --- | --- | --- |
| Agent A | 新增 | `backend/studio/render_engine.py` |
| Agent A | 新增 | `backend/studio/assembly_jobs.py` |
| Agent A | 修改 | `backend/studio/storage.py` |
| Agent A | 修改 | `backend/studio/casting_jobs.py` |
| Agent A | 修改 | `backend/studio/recovery.py` |
| Agent B | 新增 | `backend/studio/assembly.py` |
| Agent B | 新增 | `backend/routers/studio/assembly.py` |
| Agent B | 修改 | `backend/routers/studio/_common.py` |
| Agent B | 修改 | `backend/routers/studio/__init__.py` |
| Agent B | 修改 | `backend/tests/test_phase_b2_storyboard.py`（仅 L1837 区域） |
| Agent C | 新增 | `frontend/lib/studio-assembly.ts` |
| Agent C | 新增 | `frontend/components/studio/AssemblyQuoteDialog.tsx` |
| Agent C | 新增 | `frontend/components/studio/AssemblyStage.tsx` |
| Agent C | 修改 | `frontend/components/studio/StudioWorkbench.tsx`（仅导入并替换 `index === 4`） |
| Agent D | 新增 | `backend/tests/test_phase_b3_assembly.py` |
| Agent D | 新增 | `docs/tasks/2026-12-23-phase-b3-assembly/03-report.md` |

未新增 pip/npm 依赖，未修改 `frontend/package-lock.json`、`02-spec.md`、受保护文件或白名单外文件。

### 2. 实现功能总结

- **渲染与音视频执行层（Agent A）**
  - `render_engine.py`：实现 `compute_timeline`（硬切与叠化精确重叠扣减、过短退化硬切）、`build_subtitle_cues`（按非空台词字符比例分配并保留 0.05s 边界 / overrides 规范化）、`format_srt` / `format_vtt` / `srt_to_vtt` 与毫秒进位、Pillow 透明 RGBA 字幕条 PNG（`default` / `cinematic`、两行折行与省略号）、本地 `ffmpeg` 管线（统一规格、`concat` / `xfade`+`acrossfade`、配音 `adelay` 混音、BGM 循环与淡入淡出、`amix`、两遍 `loudnorm` 失败回退、`mov_text` 软字幕与 PNG `overlay` 硬字幕烧录、无中文字体时软字幕降级及精确 warning），以及 `_spawn` / `_find_cjk_font` 可替换钩子、`_run_ffmpeg` 取消/超时 kill。
  - `assembly_jobs.py`：进程内按 loop 信号量、`schedule_render` 后台排程、`cancel_render`（queued/running/终态语义）、`execute_render`（CAS 状态、素材校验、成片与字幕入库、`role="render"` 资产、状态落库与取消/失败兜底）、`_record_stats_once`（同分镜仅首次成片调用 WO3e `stats.accumulate`，失败追加 warning 且不回滚成片）。
  - `storage.py`：`asset_file_response` 按 `meta.mime_type` 返回准确 `media_type`；新增 `MAX_BGM_BYTES` / `BGM_EXTENSIONS`、`save_render_video`（校验、sha256 流式原子落盘）、`save_subtitle`、`inspect_and_save_bgm`（大小、扩展名白名单、`ffprobe` 音频校验）。
  - `casting_jobs.py`：`_run_tts` 在 `purpose == "dubbing"` 时转入 `_run_dubbing_tts`，以 `kind="tts", item_id=None` 执行配音合成并写入 `role="dub"` 版本化资产、同台词旧版本取消选中、任务结算与文件回滚清理；原定妆试听路径不变，与 `②定妆` 的 `cast.state()` 任务过滤隔离。
  - `recovery.py`：新增 `_recover_renders()` 将重启滞留的 `queued`/`running` 渲染落为 `failed` + `restart_interrupted` 及固定文案，并在 `recover_studio_jobs()` 末尾调用。

- **成片业务编排与路由（Agent B）**
  - `studio/assembly.py`：成片概览与单集详情（`ready_to_render` / `all_videos_ready` / `missing_video_shots` / `missing_voice_characters` / `uploaded_bgms` / `renders` / `active_render` / `inflight` / `storyboard.shots[].dubs`）、可选配音报价（缺声线 409 指向「②定妆」、15 分钟有效期、预算校验）、原子确认并建任务、版本切换与静音选择、写歌工坊歌曲安全列表、BGM 上传、渲染创建门禁与并发拦截、渲染查询/取消/下载/字幕转换，以及全链路 owner 归属校验与 404。
  - `routers/studio/assembly.py` 挂载 12 条 `/studio` 路由；`_common.py` 新增 `extra="forbid"` 的 `AssemblyDubbingQuoteBody`、`AssemblyDubbingSelectBody`、`AssemblyRenderCreateBody`；`__init__.py` 注册 assembly 路由；`test_phase_b2_storyboard.py` 仅调整 L1837 区域路由数断言以兼容 B3 新增路由。

- **前端 `⑤成片` 舞台（Agent C）**
  - `lib/studio-assembly.ts`：完整类型、12 个请求/URL 函数（GET `cache: "no-store"`、POST JSON、FormData 上传不手写 `Content-Type`）、中文标签与 `assemblyInflight` 判定。
  - `AssemblyQuoteDialog.tsx`：台词明细、预估总价、15 分钟倒计时、确认/取消，无加粗。
  - `AssemblyStage.tsx`：分集切换、前置门禁（前往 ③分镜 / 批准分镜 / 前往 ②定妆）、镜头时间线与配音版本/静音、配音报价弹窗、BGM 三选一与上传、字幕/转场/清晰度/音量设置、免费合成提交、在途取消、成片预览与 `track` 字幕、MP4/SRT 下载、历史版本切换、`params.warnings` 展示、仅 `assemblyInflight(detail)` 为真时的 5 秒可见性感知轮询。
  - `StudioWorkbench.tsx`：仅导入 `AssemblyStage` 并在 `stage === 4` 挂载透传 props，阶段 0–3 行为不变。

- **验收测试与报告（Agent D）**
  - `backend/tests/test_phase_b3_assembly.py`：26 个测试覆盖 T1–T8；纯离线（自建 socket/DNS 守卫、临时 SQLite/工作室/写歌目录、真实 ffmpeg 只处理本地临时文件、零真实付费请求、不读 `.env*`、不依赖 git 历史）；T7 复用 `test_novel_p2_r1.DRIVER`，缺 `node` 或 `frontend/node_modules/typescript` 时自动 skip，未硬编码 `--no-experimental-strip-types`；T8 静态零加粗扫描。
  - 本报告。

### 3. 与规格逐项对应（§3.1–3.4 与 §4 验收点映射到测试名）

| 规格章节 / 验收点 | 对应测试名 |
| --- | --- |
| §3.1 `storage.py`：`asset_file_response` 的 `audio/wav`、`save_render_video` / `save_subtitle`、`inspect_and_save_bgm` 校验与落盘 | `test_t2_dubbing_execution_versions_select_mute_and_isolation`、`test_t3_bgm_upload_rejects_bad_files_and_stores_wav`、`test_t5_real_ffmpeg_end_to_end_download_and_subtitles` |
| §3.1 `casting_jobs.py`：配音任务隔离、`role="dub"` 版本化、旧版本取消选中、`item_id=None` 与 `②定妆` 隔离 | `test_t2_dubbing_voice_gate_quote_expiry_and_start`、`test_t2_dubbing_execution_versions_select_mute_and_isolation` |
| §3.1 `render_engine.py`：`compute_timeline`（硬切/叠化/退化/非法）、`build_subtitle_cues`（比例/边界/多行/overrides/空镜）、`format_srt` / `format_vtt` / `srt_to_vtt` 时间戳与进位、Pillow 字幕条 PNG、无字体软字幕降级 warning | `test_t4_compute_timeline_hard_cut_crossfade_and_validation`、`test_t4_build_subtitle_cues_proportion_overrides_and_empty`、`test_t4_subtitle_timestamp_format_and_srt_to_vtt`、`test_t4_render_subtitle_strip_png_styles_and_long_text`、`test_t4_render_episode_validation_errors`、`test_t4_render_episode_degrades_to_soft_without_font`、`test_t4_render_episode_default_burns_subtitles_when_font_available` |
| §3.1 `render_engine.py`：真实 `ffmpeg` 合成（叠化、配音混音、BGM 循环、软字幕轨、`probe_video`） | `test_t4_render_episode_degrades_to_soft_without_font`、`test_t4_render_episode_default_burns_subtitles_when_font_available`、`test_t5_real_ffmpeg_end_to_end_download_and_subtitles` |
| §3.1 `assembly_jobs.py`：`_run_ffmpeg` 取消/超时 kill、`execute_render` 取消与超时终态、成片与字幕资产、`role="render"`、取消/失败/其他异常兜底、成功参数写入 | `test_t5_run_ffmpeg_cancel_and_timeout_fake_process`、`test_t5_execute_render_cancel_kills_process_and_marks_cancelled`、`test_t5_execute_render_timeout_marks_failed`、`test_t5_real_ffmpeg_end_to_end_download_and_subtitles` |
| §3.1 `assembly_jobs.py`：WO3e 节奏统计按 `storyboard_id` 幂等、失败仅 warning 且 `stats_recorded` 不误标 | `test_t6_stats_accumulate_idempotent_and_failure_keeps_render` |
| §3.1 `recovery.py`：`_recover_renders` 将 `queued`/`running` 落为 `failed(restart_interrupted)`，`recover_studio_jobs` 触发且兼容无 `studio_jobs` 表 | `test_t5_recover_renders_and_recover_studio_jobs` |
| §3.2 成片概览/详情/字段契约/异常状态码、12 条路由挂载、路由总数 105、冻结列 48/19/19/18/26、跨账号 404 与 `private, no-store`、缺声线 409、过期/重复确认 409、并发渲染 409、运行中删除项目 409、英文/歌曲越权 404、BGM 上传 422/200 | `test_t1_routes_columns_and_cross_account_404`、`test_t2_dubbing_voice_gate_quote_expiry_and_start`、`test_t3_bgm_songs_listing_and_render_validation`、`test_t3_bgm_upload_rejects_bad_files_and_stores_wav`、`test_t5_render_gates_concurrency_and_delete_conflict`、`test_t5_real_ffmpeg_end_to_end_download_and_subtitles` |
| §3.2 `/renders/{id}/download`（`video/mp4` + Range 静态文件响应）与 `/subtitle?format=srt\|vtt`（时间戳/转换/`WEBVTT`） | `test_t5_real_ffmpeg_end_to_end_download_and_subtitles` |
| §3.2 B2 测试路由子集演进（`>= 93` + B2 路由集合精确断言） | `tests/test_phase_b2_storyboard.py::test_t7_authz_route_set_columns_delete_conflict_and_cross_project`（随指定命令一起运行） |
| §3.3 前端库 12 个函数请求形状、GET cache、POST JSON、FormData 无手动 `Content-Type`、`asset_id: null`、字幕 URL `?format=vtt`、标签与 `assemblyInflight` | `test_t7_lib_assembly_request_shapes_and_helpers` |
| §3.3 `StudioWorkbench` 第 5 个 tab 挂载 `AssemblyStage` 透传 props、阶段 0–3 不回归 | `test_t7_workbench_tab_mounts_assembly_stage` |
| §3.3 `AssemblyStage` 5 秒轮询纪律（仅在途开启、隐藏暂停、恢复可见立即刷新并重排、终态停止、无在途不排）与分集切换 | `test_t7_assembly_stage_polling_visibility_and_episode_switch` |
| §3.3 前置门禁（无分镜/缺视频/未批准/缺声线）、配音报价弹窗与确认 | `test_t7_assembly_stage_gates_and_dubbing_quote_dialog` |
| §3.3 BGM 三选一、上传与完整渲染提交字段 | `test_t7_assembly_stage_bgm_upload_and_render_submit_shapes` |
| §3.3 成片预览 `<video>` / `<track>`、下载链接、历史版本切换、warnings、在途进度与取消 | `test_t7_assembly_stage_preview_warnings_history_and_cancel` |
| §3.3 零加粗铁律（`AssemblyStage.tsx`、`AssemblyQuoteDialog.tsx`、`StudioWorkbench.tsx`） | `test_t8_static_no_bold_redline` |
| §3.4 验收测试要求 T1–T8、纯离线、前端复用 DRIVER、报告 | 本文件 T1–T8 全部测试 + 本报告 |
| §4 主控验收命令 1–5 与 6 项 `/tmp` 隔离变异（M1–M6） | 主代理已在最终代码状态独立复跑全部通过；6 项变异均 `rc=1` 击杀（详见下节） |

### 4. 实际运行的测试命令与输出摘要

在 `backend/` 目录运行：

```text
/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b3_assembly.py tests/test_phase_b2_storyboard.py
```

实际输出摘要：

```text
51 passed, 46 warnings in 11.45s
```

- 其中 `test_phase_b3_assembly.py` 26 项全部通过，`test_phase_b2_storyboard.py` 25 项全部通过；无失败项、无跳过项。
- 该命令在报告写入前后各复跑一次，两次均为 `51 passed`（耗时分别为 12.11s 与 11.45s）。
- T4/T5/T6 的真实 `ffmpeg`/`ffprobe` 与字体用例在本机实际执行（未触发 skip）；T7 的 node + TypeScript 仿真在本机实际执行（未触发 skip）。
- 46 条 warning 均为既有 `slowapi` 在 Python 3.14 下的 `asyncio.iscoroutinefunction` DeprecationWarning。
- 开发过程中曾对新测试脚本自身的断言/期望做过修正（未涉及生产代码）；最终以上命令无失败。

主代理在最终代码状态独立复跑 §4 全部验收命令的结果：

```text
1) cd backend && python -m pytest -p no:cacheprovider -q \
   tests/test_phase_b3_assembly.py tests/test_phase_b2_storyboard.py \
   tests/test_phase_b1_studio_prep.py tests/test_studio_*.py tests/test_empty_states_studio.py
   1940 passed, 46 warnings in 105.40s (0:01:45)

2) cd backend && NODE_OPTIONS=--no-experimental-strip-types python -m pytest -p no:cacheprovider -q \
   tests/test_phase_b3_assembly.py tests/test_phase_b2_storyboard.py \
   tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py \
   tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py tests/test_empty_states_studio.py
   143 passed, 46 warnings in 28.34s

3) cd backend && python -m pytest -n auto --dist worksteal -q && python -m compileall -q .
   9131 passed, 864 warnings in 90.15s (0:01:30)；compileall rc=0

4) cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build
   tsc rc=0；eslint 0 errors / 25 warnings（≤ 38）；next build 成功（20 个静态页面生成）
```

说明：主代理首次运行全仓门禁命令 3 时发现 `test_design_system_gate.py::test_font_size_rules` 的 F10 字号规则命中 `AssemblyStage.tsx` 两处非法字阶 `text-fs-14`；按失败结果派发 Agent C 修复回合做最小修复（`:740` 状态段落改 `text-fs-15`，`:1106` 标题改 `text-fs-16.5`），随后按最终代码状态完整复跑了以上 1–4 全部命令并通过。

6 项 `/tmp` 隔离变异测试（从 `/tmp/fiona-b3-mut-base` 复制到 `/tmp/fiona-b3-mut-m1` 至 `m6` 独立副本执行，不修改工作树）：

| 编号 | 变异 | 目标测试 | 结果 |
| --- | --- | --- | --- |
| M1 | `assembly.py` 歌曲 BGM 校验去掉 `owner_username` 约束 | `test_t3_bgm_songs_listing_and_render_validation` | `rc=1` 击杀（1 failed） |
| M2 | `assembly.py` 去掉分镜须 `approved` 的门禁 | `test_t5_render_gates_concurrency_and_delete_conflict` | `rc=1` 击杀（1 failed） |
| M3 | `assembly_jobs.py` 破坏 `stats_recorded` 幂等判断 | `test_t6_stats_accumulate_idempotent_and_failure_keeps_render` | `rc=1` 击杀（1 failed） |
| M4 | `assembly.py` 配音任务写入 `item_id=shot_id` 破坏与②定妆隔离 | `test_t2_dubbing_execution_versions_select_mute_and_isolation` | `rc=1` 击杀（1 failed） |
| M5 | `recovery.py` 重启恢复 `error_code` 改为 `interrupted` | `test_t5_recover_renders_and_recover_studio_jobs` | `rc=1` 击杀（1 failed） |
| M6 | `render_engine.py` 无中文字体时不降级 `soft` 且不加 warning | `test_t4_render_episode_degrades_to_soft_without_font` | `rc=1` 击杀（1 failed） |

白名单检查：工作树改动严格落在 16 个白名单文件（其中 `docs/tasks/2026-12-23-phase-b3-assembly/02-spec.md` 为本单输入，其余文档目录内仅本报告新增）；未修改受保护文件、未修改 `package-lock.json`、未新增依赖。

### 5. 未完成或需人工确认项

- **未完成项：无。** §4 全部主控验收命令与 M1–M6 隔离变异均已执行通过，文件白名单检查通过。
- **需人工确认项（按规格离线验收边界）**：本次验收按要求零真实付费请求，未对真实付费 TTS 上游（豆包/CosyVoice）发起在线合成；本机真实 `ffmpeg`/`ffprobe` 合成链路、真实写歌工坊歌曲文件联动（测试用临时表与真实 WAV）与前端离线仿真均已验证。
- **实现口径备注（无需修改，供主代理复核）**：规格 §3.1 未要求 `compute_timeline([])` 抛错，当前实现返回 `[]`；空 clips 的 `RenderError("invalid_clips")` 由 `render_episode` 抛出，测试按此实现断言。
- **已知轻微特性**：24fps 帧取整会使成片时长存在约 1 帧级偏差；不影响媒体验证、播放、下载与字幕对齐验收。
- **无阻塞性风险**：未削弱任何有效断言；全仓 9131 项后端测试与前端 tsc/lint/build 全部通过。
- 未读取/打印/写入任何 `.env` / `.env.local` 或真实 API Key；未执行 `git commit` / `git push` / `git checkout` / `uv` / `npm install`。
