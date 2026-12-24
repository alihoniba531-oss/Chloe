# 02 规格说明书：Phase B3（WO5 `⑤成片` 完整闭环）

- 日期：2026-12-23（美东 EST）/ 2026-12-24（北京 CST）
- 分支：`feat/phase-b3-assembly`
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-b3`
- 基线提交：`9cff5df865b5066ca3b7f93065c01eefba70e49d`（已含 Phase A、B1、B2、C1、C2）
- 分级：L3（0 到 1 `⑤成片` 端到端闭环：本地 `ffmpeg` 合成管线、可选角色配音编排、写歌工坊 BGM 联动与全新前端舞台；规格已获用户确认）

> **并行执行硬规矩（dsh 必须遵守）**
> 本单**必须**使用工作流（`workflow` 工具）并行：在脚本里先用 `parallel()` **同时并发运行 Agent A、Agent B、Agent C**（严格按文件不重叠拆分），待三者全部完成后再**串行运行 Agent D**（编写 `test_phase_b3_assembly.py` 与 `03-report.md`）。每个 agent 的任务说明必须自包含（子代理看不到主会话），且每个 agent 必须明写：**不得调用 `subagent` / `subagent_fork` / `workflow`**。同一文件及其测试只归一个代理；主代理只做拆分、派发、汇总、白名单检查、门禁自检与报告整理；代理失败先读结果再决定，不许盲目重派；最终报告开头列出完整拆分表，如实列出全部派出过的代理。

---

## 0. 现状实测事实（已于 `9cff5df` 实测确认）

1. **零数据库迁移**：`database.init_db()` 与 `STUDIO_TABLES_DDL` 已包含全部表且列数冻结如下：
   - `studio_jobs`：**48 列**（严格冻结，严禁新增/修改任何列）
   - `studio_assets`：**19 列**（不改 `CHECK(kind IN ('image','video','audio'))`；已有唯一索引 `idx_studio_assets_item_version ON studio_assets(item_id,role,version_no) WHERE item_id IS NOT NULL`）
   - `studio_storyboards`：**18 列**
   - `studio_shots`：**26 列**
   - `studio_renders`：**19 列**（含 `id, storyboard_id, project_id, owner, episode_no, status, bgm_source, bgm_ref_id, bgm_volume, subtitle_style, subtitle_asset_id, video_asset_id, duration_s, error_code, error_message, params_json, created_at, updated_at, finished_at`）
2. **既有复用资产**：
   - `backend/studio/storyboard_store.py` 已实现 `create_render` / `get_render` / `list_renders` / `update_render_status`（均走白名单与 `_project` 归属校验）。
   - `backend/studio/store.py` 的 `delete_project` 已按外键安全顺序硬删 `studio_renders` 并拦截 `studio_renders.status IN ('queued','running')`，且已将 `studio:<project_id>` 写入 `upload_cleanup_queue`。本批**无需改动** `store.py` 或 `database.py`。
   - `backend/studio/casting.py` 的 `_JOBS_FILTER` 为 `((kind IN ('image','tts') AND item_id IS NOT NULL) OR (kind='brain' AND task IN (?,?)))`，因此 `kind='tts', item_id=None` 的配音任务天然与 `②定妆` 状态和轮询彻底隔离。
   - `backend/studio/audio.py` 已提供 `process_voice(raw, *, input_format, fx, target_lufs, true_peak=-1.5)`。
   - `backend/studio/director_kb/stats.py` 已提供 `accumulate(owner, shots_by_scene_type)`（每次调用代表一集，因此必须由 `assembly_jobs.py` 按 `storyboard_id` 幂等保护，避免重渲重复计集）。
   - `backend/song/store.py` 定义了 `song_projects` 与 `song_versions`（`owner_username`, `status`, `audio_rel_path`, `duration_s`）；`backend/song/media.py` 提供 `safe_audio_path(rel_path)` 严格防逃逸。
   - `frontend/components/studio/StudioAssetAudio.tsx` 已实现带鉴权 blob 拉取与 `audio/*` 格式校验（因此后端 `storage.asset_file_response` 须支持按 `meta.mime_type` 返回准确 `media_type`）。
   - `frontend/components/studio/ShotCard.tsx:46` 与 `StoryboardShotCard.tsx:368` 直接通过 `<video controls preload="metadata" src={studioAssetUrl(assetId)} />` 播放（后端 `/studio/assets/{aid}/file` 与 `/studio/renders/{id}/download` 走 cookie 鉴权与 Range）。
3. **本机 `ffmpeg 8.1.2` 与字体实测**：
   - 支持编码器：`libx264`、`aac`、`mov_text`、`srt`、`webvtt`。
   - 支持滤镜：`acrossfade`、`afade`、`aloop`、`amix`、`anullsrc`、`aresample`、`asetpts`、`atrim`、`concat`、`fade`、`fps`、`loudnorm`、`overlay`、`pad`、`scale`、`setpts`、`tpad`、`trim`、`volume`、`xfade`。
   - **未编译 `libass`（无 `subtitles`/`ass` 滤镜）与 `libfreetype`（无 `drawtext` 滤镜）**。因此硬字幕必须走 **Pillow PNG 透明字幕条 + `ffmpeg overlay=x=0:y=H-h:enable='between(t,s,e)'`**，零 `libass`/`drawtext` 依赖。
   - 本机 Pillow 可加载中文字体：`/System/Library/Fonts/STHeiti Light.ttc`、`/System/Library/Fonts/STHeiti Medium.ttc`、`/System/Library/Fonts/Hiragino Sans GB.ttc`、`/System/Library/Fonts/Supplemental/Songti.ttc`、`/System/Library/Fonts/Supplemental/Arial Unicode.ttf`（Linux 备选 `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc`、`/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc`、`/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc`、`/usr/share/fonts/truetype/wqy/wqy-microhei.ttc`）。
4. **路由与测试基线**：
   - `/studio` 当前实测 **93 条**路由（本批新增 **12 条**，总计 **105 条**）。
   - 全仓测试中精确断言 `len(mounted) == 93` 的只有 `backend/tests/test_phase_b2_storyboard.py:1837`。
   - Python 解释器：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`；前端 `node_modules` 已 APFS 克隆到本工作树。
   - GitHub CI 运行 Node 20，因此所有新测试均**不得**硬编码 Node 22 专属参数 `--no-experimental-strip-types`。

**反驳与停下规则**：你实测到的事实优先于本规格的断言，不符就停下来说明。只有影响「实现什么」（规格矛盾、无法实现）才停；只影响「怎么实现 / 怎么验证」的自行决定并写明理由；任何情况不回滚已完成的工作。

---

## 1. 产品目标与使用场景

点亮短片工作室 `StudioWorkbench` 的最后一个阶段页签 **`⑤成片`**，打通从「已批准分镜 + 镜头视频」到「可选角色配音 → BGM 配乐（联动写歌工坊或本地上传）→ 字幕（硬/软/无）→ 本地 `ffmpeg` 免费异步合成（`¥0.00`）→ 在线播放与 MP4/SRT 下载 → WO3e 节奏统计幂等闭环」的完整生产链路。

---

## 2. 安全、工程红线与文件白名单

### 2.1 红线
- **严禁**读取、打印、回显或写入任何 `.env` / `.env.local` 或真实 API Key。
- **严禁**执行 `git commit`、`git push`、`git checkout`、`uv`、`npm install` 或修改 `frontend/package-lock.json`。
- **严禁**修改任何受保护文件：`backend/tools/image_generation.py`、`backend/routers/chat.py`、`backend/studio/director_kb/cards/**`、`CLAUDE.md`、`backend/studio/store.py`、`backend/database.py`、`frontend/components/studio/{CastingStage,CastingQuoteDialog,QuoteDialog,StoryboardStage,StoryboardShotCard,StoryboardQuoteDialog}.tsx`。
- **严禁**修改除 `backend/tests/test_phase_b2_storyboard.py`（仅 L1837 路由子集演进例外）之外的任何既有测试文件。
- **零加粗铁律**：所有新增/修改 `.tsx` 严禁出现 `font-bold`、`font-semibold`、`font-medium`、`font-weight` ≥ 600、`<b>`、`<strong>`；视觉层次仅靠字号大小与灰度深浅区分。
- **付费与越权安全**：
  - 本地 `ffmpeg` 合成免费（`¥0.00`），不写入 `studio_quotes` / 不扣 `spend` 额度。
  - 可选角色配音严格执行「先报价 → 15 分钟有效 → 单次确认原子预留 → 绝不自动重试，超时/断连/5xx 落 `uncertain`」。
  - 所有 `/studio/*` 接口均走 `Depends(studio_user)` + `_guarded` + `PRIVATE_HEADERS`；非本人项目/分镜/镜头/渲染/歌曲/BGM 素材一律返回 `404`。
  - 所有本地路径一律通过 `storage.resolve_path` / `song.media.safe_audio_path` 防止 `..` 与符号链接逃逸；`ffmpeg` / `ffprobe` 调用加 `-nostdin`、本地文件协议白名单（`-protocol_whitelist file,pipe` 对 `ffprobe`）、超时 kill 与取消事件 kill。
- **不引入新 pip 或 npm 依赖**。

### 2.2 精确文件白名单（16 文件）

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

---

## 3. 四代理详细设计契约

### 3.1 Agent A — 渲染与音视频执行层
（任务说明须含：禁止调用 `subagent` / `subagent_fork` / `workflow`）

1. **`backend/studio/storage.py`**（保留所有既有函数语义不变）：
   - `asset_file_response(asset)`: 读取 `meta = asset.get("meta") or {}`（兼容字符串 JSON `asset.get("meta_json")`）；若 `meta.get("mime_type")` 为非空字符串，调用 `FileResponse(path, media_type=mime_type, headers=PRIVATE_HEADERS)`；否则保持原样 `FileResponse(path, headers=PRIVATE_HEADERS)`。
   - 新增常量：
     - `MAX_BGM_BYTES = 50 * 1024 * 1024`
     - `BGM_EXTENSIONS = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".flac": "audio/flac"}`
   - 新增 `save_render_video(project_id: str, render_id: str, src_path: Path) -> dict`：
     - 先 `metadata = probe_video(Path(src_path))` 校验为合法视频；
     - 流式计算文件 `sha256` 与 `bytes`（不超过 `MAX_VIDEO_BYTES`），原子写入 `<pid>/renders/<render_id>-<sha8>.mp4`（使用 `_component` 与 `_parent` 防止目录逃逸）；
     - 返回 `{"rel_path": rel_path, "sha256": digest, "bytes": total, **metadata, "meta": {"mime_type": "video/mp4"}}`。
   - 新增 `save_subtitle(project_id: str, render_id: str, srt_text: str) -> dict`：
     - 以 UTF-8 原子写入 `<pid>/renders/<render_id>.srt`（使用 `_component` 与 `_parent`）；
     - 返回 `{"rel_path": rel_path, "sha256": digest, "bytes": len(payload)}`。
   - 新增 `inspect_and_save_bgm(project_id: str, data: bytes, filename: str | None) -> dict`：
     - 校验 `data` 非空且 `<= MAX_BGM_BYTES`（否则抛 `HTTPException(422, ...)`）。
     - 校验文件扩展名（取 `Path(filename or "").suffix.lower()`，仅允许 `BGM_EXTENSIONS` 白名单；未知/缺失扩展名抛 `HTTPException(422, "配乐仅支持 MP3、WAV、M4A、OGG 或 FLAC 音频")`）。
     - 写临时文件并调用 `probe_audio(temp_path)` 校验有效音频流（抛 `DownloadError` 时转为 `HTTPException(422, "音频文件无效或不包含有效音轨")`）。
     - 调用 `save_audio(project_id, data, ext=ext)` 原子落盘，清理临时名（只保留安全 `Path(filename).name[:120]`），返回：
       `{"kind": "audio", "source": "upload", "role": "bgm", "rel_path": saved["rel_path"], "sha256": saved["sha256"], "bytes": saved["bytes"], "duration_s": audio_meta["duration_s"], "has_audio": 1, "meta": {"mime_type": BGM_EXTENSIONS[ext], "sample_rate": audio_meta["sample_rate"], "channels": audio_meta["channels"], "filename": safe_name}}`。

2. **`backend/studio/casting_jobs.py`**：
   - 在 `_run_tts(job, token)` 开头增加：
     ```python
     params = job.get("params") or {}
     if params.get("purpose") == "dubbing":
         return await _run_dubbing_tts(job, token)
     ```
     既有定妆试听逻辑保持一字不变。
   - 新增 `async def _run_dubbing_tts(job: dict, token: str) -> bool`：
     - 校验 `shot_id = params.get("shot_id")`、`storyboard_id = params.get("storyboard_id")`、`spec = params.get("spec") or {}`、`text = params.get("text") or ""`、`line_index = int(params.get("line_index", 0))`（`>= 0`）；缺必填抛 `PreflightError`。
     - 在读连接中核查 `studio_projects(archived=0)` 与 `studio_shots(id=shot_id, storyboard_id=storyboard_id, owner=job["owner"], project_id=job["project_id"])` 存在；缺失抛 `PreflightError`。
     - 复用 `_synthesize_cosy` / `_synthesize_doubao` / `_synthesize_edge` 合成原始音频（参数构造异常转 `PreflightError`），再用 `_process_voice(raw.audio, input_format=raw.audio_format, fx=spec.get("fx"), target_lufs=-16.0 if spec.get("role", "dialogue") == "dialogue" else -18.0)` 处理。
     - 单次 `BEGIN IMMEDIATE` 写事务内完成提交（回滚时若文件未被其他资产引用则 `_discard_file`）：
       - 复核 `studio_projects(archived=0)` 与 `current_job["status"] == "running"` 且 `run_token == token`；
       - 计算 `MAX(version_no) + 1`（条件 `owner=? AND item_id=shot_id AND role='dub'`）；
       - 调用 `_save_audio(job["project_id"], processed.wav)` 落盘并创建 `studio_assets`（`kind="audio", source="generated", item_id=shot_id, version_no=version_no, role="dub", duration_s=processed.duration_s, has_audio=1, meta={"shot_id": shot_id, "storyboard_id": storyboard_id, "line_index": line_index, "speaker": params.get("speaker") or "", "speaker_item_id": params.get("speaker_item_id"), "role": spec.get("role") or "dialogue", "text": text, "spec": spec, "duration_s": processed.duration_s, "measured_lufs": processed.measured_lufs, "sample_rate": processed.sample_rate, "mime_type": "audio/wav", "selected": True}`）；
       - 同一事务将旧的同 `(owner, project_id, item_id=shot_id, role='dub')` 且 `meta["line_index"] == line_index` 且 `id != asset["id"]` 的资产 `meta_json["selected"]` 改为 `False`；
       - 调用 `transition(db, current_job, "running", {"status": "succeeded", "result_asset_id": asset["id"]}, run_token=token)`。

3. **`backend/studio/render_engine.py`**（新建）：
   - 常量与异常：
     - `RESOLUTIONS = {"16:9": {"720P": (1280, 720), "1080P": (1920, 1080)}, "9:16": {"720P": (720, 1280), "1080P": (1080, 1920)}}`
     - `SUBTITLE_STYLES = ("default", "cinematic", "soft", "none")`
     - `TRANSITIONS = ("cut", "crossfade")`
     - `CJK_FONT_CANDIDATES`: macOS 5 个实测路径 + 常见 Linux Noto/WenQuanYi CJK 路径。
     - `class RenderError(RuntimeError)`（含 `.code` 与 `.message`）
     - `class RenderCancelledError(RenderError)`（`code="cancelled"`）
     - `@dataclass class RenderClip`（`shot_no: int`, `video_path: Path`, `edit_duration_s: float`, `dub_paths: list[Path] = field(default_factory=list)`, `dialogue_lines: list[dict] = field(default_factory=list)`）
     - `@dataclass class RenderResult`（`video_path: Path`, `duration_s: float`, `width: int`, `height: int`, `fps: float`, `has_audio: bool`, `srt_text: str`, `vtt_text: str`, `effective_subtitle_style: str`, `warnings: list[str]`）
   - 可 monkeypatch 钩子：
     - `async def _spawn(args: list[str]) -> asyncio.subprocess.Process`
     - `def _find_cjk_font() -> Path | None`
   - 纯函数：
     - `compute_timeline(clips, *, transition="cut", transition_s=0.3) -> list[dict]`：返回每镜 `{"shot_no", "start_s", "end_s", "duration_s", "fade_out_s"}`。若 `transition == "crossfade"` 且 `len(clips) >= 2`，计算 `eff_fade = min(float(transition_s), min(c_dur for c_dur in durs) / 3.0)`（`< 0.05` 时退化为硬切），精确扣减相邻段重叠 `eff_fade`，返回连续无负值时间轴。
     - `build_subtitle_cues(shots, timeline, overrides=None) -> list[dict]`：若 `overrides` 为非空列表，按 `start_s`/`end_s`/`text` 校验规范化；否则按每镜 `dialogue_lines` 的非空 `text` 按字符比例均分本镜 `[start_s, end_s]`（留 `0.05s` 安全边界不跨界），每条含 `{"index", "start_s", "end_s", "text", "speaker"}`。
     - `format_srt(cues) -> str`（`HH:MM:SS,mmm --> HH:MM:SS,mmm`）、`format_vtt(cues) -> str`（`WEBVTT\n\n` + `HH:MM:SS.mmm --> HH:MM:SS.mmm`）、`srt_to_vtt(srt_text: str) -> str`。
     - `render_subtitle_strip_png(text: str, *, width: int, height: int, style: str, font_path: Path, out_path: Path) -> Path`：使用 Pillow 按 `width * 0.86` 自动折行（最多 2 行，超长尾部加 `…`），生成宽 `width`、底部安全距 `int(height * 0.06)` 的透明 RGBA PNG（`default`: 圆角半透明深底条 `rgba(0,0,0,155)` + 白字轻描边；`cinematic`: 无底条 + 轻阴影白字）。
   - 主函数 `async def render_episode(*, clips, aspect="16:9", resolution="720P", fps=24, transition="cut", transition_s=0.3, include_shot_audio=True, shot_audio_volume=1.0, include_dubbing=True, dubbing_volume=1.0, bgm_path=None, bgm_volume=0.18, bgm_loop=True, subtitle_style="default", subtitle_cues=None, work_dir: Path, cancel_event: asyncio.Event | None = None, timeout_s: float = 300.0) -> RenderResult`：
     - 校验 `clips` 非空、`aspect`/`resolution`/`subtitle_style`/`transition` 合法；检查 `shutil.which("ffmpeg")`。
     - `_run_ffmpeg(args, cancel_event=cancel_event, timeout_s=timeout_s)`：每 0.05s 竞速 `proc.communicate()` 与 `cancel_event.wait()`，收到取消或超时立即 `proc.kill()` + `await proc.wait()`，分别抛 `RenderCancelledError` 或 `RenderError("render_timeout", ...)`；非 0 退出抛 `RenderError("ffmpeg_failed", tail)`。
     - 对每个 `clip` 先调用 `storage.probe_video(clip.video_path)` 探测真实时长与 `has_audio`；实际裁切时长 `cut_dur = min(float(clip.edit_duration_s), actual_dur)`（若 `actual_dur + 0.1 < clip.edit_duration_s` 则追加 warning）；将每段预处理为统一 `W×H` / `fps` / `yuv420p` / `setsar=1` / `48000 Hz stereo`（`include_shot_audio=False` 或无音轨时补 `anullsrc`；有音轨且 `shot_audio_volume != 1.0` 时套 `volume=`）。
     - 根据 `compute_timeline` 拼接视频与原声轨（`cut` 用 `concat=n=N:v=1:a=1`；多镜 `crossfade` 链式 `xfade=transition=fade:duration={eff_fade}:offset={offset}` 与 `acrossfade=d={eff_fade}`）。
     - 三轨混音：
       - 若 `include_dubbing` 且存在有效 `dub_paths`，用 `storage.probe_audio` 确认时长（超出本镜 `duration_s + 0.25` 记 warning 不硬裁或柔和延长），用 `adelay={ms}|{ms}` + `volume={dubbing_volume}` 对齐本镜 `start_s` 混入；
       - 若提供 `bgm_path`：根据 `bgm_loop` 加 `-stream_loop -1`，`atrim=0:{total_dur}` + `asetpts=PTS-STARTPTS` + `volume={bgm_volume}` + 首尾淡入淡出（`fade = min(1.0, total_dur / 4.0)`）；
       - 使用 `amix=inputs=K:duration=first:dropout_transition=0:normalize=0`（注意用基准全长静音/原声作为第 0 输入，确保成片总时长精准不截断）；
       - 仅在至少存在非静音音轨（原声且 `include_shot_audio` 或有 dub 或有 bgm）时执行两遍 `loudnorm=I=-16:TP=-1.5:LRA=11`（遇 `input_i` 非有限值则自动跳过 loudnorm 回退原混音轨，绝不崩）。
     - 字幕处理：
       - 若 `subtitle_style != "none"` 且 `cues` 非空，生成 `srt_text` 与 `vtt_text`；
       - 若 `subtitle_style in ("default", "cinematic")`：调 `_find_cjk_font()`；无字体则降级 `effective_style = "soft"` 并追加 `"当前运行环境未找到中文字体，已降级为软字幕轨并保留 SRT/VTT 下载"`；有字体则逐条渲染 PNG 字幕条并按 `overlay=x=0:y=H-h:enable='between(t,s,e)'` 烧录（如字幕条过多 > 25 条，分批每批 15 条叠加防命令行超长）。
       - 封装最终 MP4：`libx264 -preset veryfast -crf 20 -pix_fmt yuv420p` + `aac -b:a 192k -ar 48000 -ac 2` + 非 `none` 且有字幕时挂 `-i sub.srt -c:s mov_text -metadata:s:s:0 language=zho` + `-movflags +faststart`，然后 `probe_video` 返回 `RenderResult`。

4. **`backend/studio/assembly_jobs.py`**（新建）：
   - 进程内按 event loop 维护 `_SEMAPHORES`（每 loop `asyncio.Semaphore(1)`）、`_ACTIVE`（`render_id -> Task`）、`_CANCEL_EVENTS`（`render_id -> asyncio.Event`）。
   - `schedule_render(render_id: str) -> None`：在当前 running loop 挂起 `create_background_task(execute_render(render_id), label=f"studio-render-{render_id}")` 并登记 `_CANCEL_EVENTS`。
   - `async def cancel_render(render_id: str, owner: str) -> dict`：
     - 读取并校验归属（`storyboard_store.get_render`）；
     - `queued` → 直接更新 `status="cancelled"` 并设 `cancel_event`；
     - `running` → 设 `cancel_event`（等待执行器清理并落 `cancelled`，此处同步返回最新状态并标记 `cancel_requested: True`）；
     - 已终态 → 原样返回或抛 `409`（`status` 已为终态）。推荐抛 `HTTPException(409, "渲染已结束，无法取消")`。
   - `async def execute_render(render_id: str) -> bool`：
     - 读取 `studio_renders` 行（必须存在且 `status == "queued"`，否则 return `False`）；
     - 获取每 loop `Semaphore(1)`，CAS `queued -> running`；再次检查是否已被提前取消。
     - 读取 `studio_storyboards`、`studio_shots`、各镜视频素材（`storage.resolve_asset_path`）、选定配音素材（`role="dub"`, `meta["selected"] is not False`，按 `line_index` 排序）、可选 BGM 路径（`song` 走 `song.media.safe_audio_path` 并校验 `owner_username == owner`；`upload` 走 `store.get_asset` + `resolve_asset_path`）。
     - 建临时工作目录 `tempfile.TemporaryDirectory(prefix="fiona-render-")`，调用 `render_engine.render_episode(...)`。
     - 成功：原子保存成片视频（`storage.save_render_video`）入库 `studio_assets(kind="video", source="generated", item_id=render_id, version_no=1, role="render", ...)`；若有非空 `srt_text` 保存字幕（`storage.save_subtitle`）设 `subtitle_asset_id = f"srt:{render_id}"`、`params["subtitle_rel_path"]`；写 `params["warnings"]`、`params["effective_subtitle_style"]`、`params["resolution"]`、`params["transition"]`、`params["stats_recorded"] = False`；调用 `storyboard_store.update_render_status(render_id, owner, status="succeeded", video_asset_id=asset["id"], subtitle_asset_id=..., duration_s=result.duration_s, params=params)`。
     - **WO3e 节奏统计幂等闭环**（事务提交成片之后）：查询同 `storyboard_id` 下所有 `status='succeeded'` 的渲染，若无任何记录 `params.stats_recorded is True`，且 `scene_type = (storyboard.get("tags") or {}).get("scene_type")` 属于 `director_kb.schema.CONTENT_SCENE_TYPES`，调用 `await director_kb.stats.accumulate(owner, {scene_type: shots})`；成功则更新当前渲染 `params["stats_recorded"] = True`；失败仅往 `params["warnings"]` 追加一条提示并写日志，绝不回滚成片！
     - 捕获 `RenderCancelledError` → 落 `cancelled`（`error_code="cancelled"`）；捕获 `RenderError` → 落 `failed`（`error_code`, `error_message`）；捕获 `asyncio.CancelledError` → `shield` 落 `cancelled` 并 re-raise；捕获其他异常 → 落 `failed`（`error_code="render_failed"`, `error_message="本地合成失败，请稍后重试"`）。

5. **`backend/studio/recovery.py`**：
   - 新增 `async def _recover_renders() -> None`：检查 `studio_renders` 表存在（不存在则 return），将所有 `status IN ('queued','running')` 更新为 `status='failed', error_code='restart_interrupted', error_message='服务重启导致本地合成中断，可重新免费合成', finished_at=now, updated_at=now`。
   - 在 `recover_studio_jobs()` 末尾调用 `await _recover_renders()`。

---

### 3.2 Agent B — 成片业务编排、路由与 B2 断言演进
（任务说明须含：禁止调用 `subagent` / `subagent_fork` / `workflow`）

1. **`backend/studio/assembly.py`**（新建）：
   所有函数均通过 `store._project` / `storyboard_store` 校验 `owner` 归属与项目未归档，越权/不存在一律抛 `HTTPException(404, "Not Found")`。
   - `list_overview(pid: str, owner: str) -> dict`：返回 `{"aspect", "episodes": [...]}`，每集含 `episode_no, title, est_seconds, storyboard_status, shot_count, video_count, approved, dub_line_count, dubbed_count, render_count, latest_render`。
   - `get_episode_assembly(pid: str, owner: str, episode_no: int) -> dict`：校验分集存在（否则 `404`），返回：
     - `episode`（`no, id, title, est_seconds`）
     - `aspect`、`setup`
     - `storyboard`（无则 `None`；有则含基础元数据 + `shots`，每镜附 `dubs` 列表（`role='dub'` 资产，含 `id, version_no, line_index, speaker, text, duration_s, selected, created_at`）、`dub_jobs`、`dialogue_lines`、`video_asset_id`）
     - `ready_to_render`（bool：`storyboard.status == "approved"` 且至少 1 镜且每镜有有效 `video_asset_id`）
     - `all_videos_ready`（bool：有分镜且至少 1 镜且每镜有有效 `video_asset_id`）
     - `missing_video_shots`（缺视频的 `shot_no` 列表）
     - `missing_voice_characters`（有台词且有 `speaker_item_id` 但 `studio_items.spec_json["voice"]` 为空的角色 `[{id, name}]`）
     - `uploaded_bgms`（本项目未归档 `kind='audio', role='bgm'` 资产列表）
     - `renders`（最新在前，含 `id, status, bgm_source, bgm_ref_id, bgm_volume, subtitle_style, subtitle_asset_id, video_asset_id, duration_s, error_code, error_message, params, created_at, finished_at`）
     - `active_render`（当前 `queued`/`running` 渲染或 `None`）
     - `inflight`（bool：`bool(active_render)` 或存在针对本分镜 `queued`/`submitting`/`submitted`/`running` 的 `kind='tts'` 配音任务）
   - `quote_dubbing(storyboard_id: str, owner: str, *, shot_ids: list[str] | None = None, overwrite: bool = False) -> dict`：
     - 校验分镜归属；筛选目标镜头（指定 `shot_ids` 则校验全部属该分镜）。
     - 收集所有含非空 `text` 的 `dialogue_lines`；跳过已有选中配音且 `not overwrite` 的行；查 `speaker_item_id` 对应 `studio_items.spec_json["voice"]`（无 `speaker_item_id` 或无 `voice` 的角色汇总报 `HTTPException(409, "以下角色尚未在「②定妆」中配置声线：...")`）；若无任何待配台词抛 `HTTPException(409, "没有需要生成的台词配音")`。
     - 逐条校验 `spec`（复用 `casting_jobs.lookup_voice` / `valid_fx`），用 `pricing.estimate_speech(len(text), engine)` 计价；调用 `spend.check_quote_budget`；写入 `studio_quotes`（`items_json = {"kind": "assembly_dubbing", "storyboard_id": storyboard_id, "items": [...]}`，15 分钟有效期），返回公开报价 `{id, kind: "assembly_dubbing", items, total, currency: "CNY", expires_at}`。
   - `start_dubbing(storyboard_id: str, owner: str, quote_id: str) -> dict`：
     - `BEGIN IMMEDIATE` 原子校验报价归属、未确认、未过期、`kind == "assembly_dubbing"`、`storyboard_id` 一致；复核 `spend.check_quote_budget`；将报价置 `confirmed`；
     - 调用 `casting_jobs.prepare_jobs(db, project, owner, kind="tts", media_provider=entry["spec"]["engine"], quote_id=quote_id, entries=entries)`（注意每条 `item_id=None`, `params={"purpose": "dubbing", "storyboard_id": storyboard_id, "shot_id": ..., "line_index": ..., "speaker": ..., "speaker_item_id": ..., "text": ..., "spec": ...}`；若 `prepare_jobs` 内部对 `media_provider` 有限制请先读 `prepare_jobs` 源码核对，确保按引擎分组或逐条创建 `tts` 任务且 `item_id=None`）；
     - 提交后 `casting_jobs.schedule_jobs(jobs)`，返回最新 `get_episode_assembly`。
   - `select_dubbing(shot_id: str, owner: str, *, asset_id: str | None, line_index: int = 0) -> dict`：
     - 校验 `shot_id` 归属；在写事务中：
       - 若 `asset_id is None`：将该镜头该 `line_index` 的所有 `role='dub'` 资产 `meta["selected"]` 设为 `False`（静音跳过）；
       - 否则校验 `asset_id` 归属本项目、`kind=='audio'`、`role=='dub'`、`item_id==shot_id`、`not archived`（否则 `404`），仅将该资产 `meta["selected"] = True`，同 `line_index` 其他版本设 `False`。
     - 返回更新后的该镜头配音列表。
   - `list_bgm_songs(pid: str, owner: str) -> list[dict]`：
     - 先 `_project` 校验项目归属；查 `sqlite_master` 确认 `song_versions` 与 `song_projects` 表存在（不存在返回 `[]`）。
     - 查询 `v.owner_username = ? AND v.status = 'succeeded' AND v.audio_rel_path IS NOT NULL` 联表 `song_projects.title`（最新 50 条），经 `song.media.safe_audio_path(row["audio_rel_path"])` 校验且 `path.is_file()` 才列入返回 `[{id, project_id, title, duration_s, created_at}]`（**绝不暴露本地路径或他人歌曲**）。
   - `upload_bgm(pid: str, owner: str, data: bytes, filename: str | None) -> dict`：
     - 校验项目存在未归档；`storage.inspect_and_save_bgm` 校验落盘后在写事务中入库 `studio_assets`（`source="upload", role="bgm"`），回滚时若未被引用则 `discard_file`；返回不含 `rel_path` 的公开素材 dict。
   - `create_render(storyboard_id: str, owner: str, body: dict) -> dict`：
     - 校验 `storyboard` 存在且 `status == "approved"`（否则 `409`「请先批准本集分镜再合成成片」）、至少 1 镜、每镜 `video_asset_id` 存在未归档（否则 `409` 列缺视频镜号）。
     - 若 `bgm_source == "song"`：校验 `bgm_ref_id` 非空，查 `song_versions WHERE id=? AND owner_username=? AND status='succeeded'`（不存在/非本人/表不存在一律 `404`）且 `safe_audio_path` 指向真实文件（否则 `404`）。
     - 若 `bgm_source == "upload"`：校验 `bgm_ref_id` 非空，调用 `store.get_asset(bgm_ref_id, owner)` 且 `asset["project_id"] == sb["project_id"]`、`asset["kind"] == "audio"`（否则 `404`）。
     - 事务内检查同 `storyboard_id` 是否已有 `status IN ('queued','running')` 的渲染（若有抛 `409`「本集已有渲染任务正在进行，请等待完成或先取消」）；调用 `storyboard_store.create_render` 落库（`params` 含 `resolution, transition, transition_s, bgm_loop, include_shot_audio, shot_audio_volume, include_dubbing, dubbing_volume, subtitle_overrides, warnings: []`）。
     - 提交后调用 `assembly_jobs.schedule_render(render["id"])`，返回渲染记录 dict。
   - `get_render(render_id: str, owner: str) -> dict`、`cancel_render(render_id: str, owner: str) -> dict`（转调 `assembly_jobs.cancel_render`）。
   - `render_download_response(render_id: str, owner: str) -> FileResponse`：校验归属、`status == "succeeded"`、`video_asset_id` 存在且未归档，经 `storage.resolve_asset_path` 返回 `FileResponse(path, media_type="video/mp4", filename=f"episode-{render['episode_no']}-{render['id'][:8]}.mp4", headers=PRIVATE_HEADERS)`（否则 `404`）。
   - `render_subtitle_response(render_id: str, owner: str, fmt: str = "srt") -> Response`：校验归属、`status == "succeeded"`、`params["subtitle_rel_path"]` 存在并经 `storage.resolve_path` 读取 UTF-8 文本；`fmt == "vtt"` 时调用 `render_engine.srt_to_vtt` 返回 `media_type="text/vtt; charset=utf-8"`，否则 `media_type="text/plain; charset=utf-8"`，均带 `PRIVATE_HEADERS`（无字幕/文件缺失返 `404`）。

2. **`backend/routers/studio/_common.py`**：新增 Pydantic `extra="forbid"` 请求模型：`AssemblyDubbingQuoteBody`、`AssemblyDubbingSelectBody`、`AssemblyRenderCreateBody`。
3. **`backend/routers/studio/assembly.py`**（新建）：挂载全部 **12 条**路由（见执行摘要表格，全走 `Depends(studio_user)` + `_guarded`；`POST /projects/{pid}/bgm/upload` 读取上限 `storage.MAX_BGM_BYTES + 1` 并关闭 `UploadFile`）。
4. **`backend/routers/studio/__init__.py`**：导入并 `router.include_router(assembly.router)`。
5. **`backend/tests/test_phase_b2_storyboard.py`**（**唯一授权修改的既有测试文件，仅修改 L1828–1842 附近**）：
   - 保留 `assert len(NEW_STORYBOARD_ROUTES) == 15` 与 `assert NEW_STORYBOARD_ROUTES <= mounted`；
   - 新增精确校验 `storyboard_router.router`（加 `/studio` 前缀）的路由集合精确等于 `NEW_STORYBOARD_ROUTES`（防止 B2 路由回归）；
   - 将 `assert len(mounted) == 93` 改为 `assert len(mounted) >= 93`（由 B3 新测试精确锁定 `105`）。

---

### 3.3 Agent C — 前端 `⑤成片` 舞台
（任务说明须含：禁止调用 `subagent` / `subagent_fork` / `workflow`）

1. **`frontend/lib/studio-assembly.ts`**（新建）：
   - 完整 TS 类型：`AssemblyOverview`、`AssemblyEpisodeOverview`、`AssemblyDetail`、`AssemblyShot`、`AssemblyDubAsset`、`AssemblyBgmSong`、`AssemblyBgmAsset`、`AssemblyRender`、`AssemblyDubbingQuote`、`AssemblyRenderCreateInput` 等。
   - 12 个请求/URL 函数：`getAssemblyOverview`、`getEpisodeAssembly`、`quoteAssemblyDubbing`、`startAssemblyDubbing`、`selectShotDubbing`、`listAssemblyBgmSongs`、`uploadAssemblyBgm`、`createAssemblyRender`、`getAssemblyRender`、`cancelAssemblyRender`、`assemblyDownloadUrl`、`assemblySubtitleUrl`。
   - 中文状态/样式标签、`assemblyInflight(detail)` 判定函数。
   - 注意：`uploadAssemblyBgm` 用 `FormData` 上传文件（不要手动设置 `Content-Type` header，让浏览器自动带 boundary）；请求一律走 `apiJson` / `API_BASE`。
2. **`frontend/components/studio/AssemblyQuoteDialog.tsx`**（新建）：
   - 复用 `./BreakdownDialog` 与 `./QuoteDialog` 的 `quoteRemainingSeconds`；展示每句台词配音明细、预估人民币总价、15 分钟倒计时、「确认生成配音」/「取消」按钮；**严禁加粗**。
3. **`frontend/components/studio/AssemblyStage.tsx`**（新建）：
   - Props：`{ project: StudioProject; owner: string; busy?: boolean; onBusyChange?: (busy: boolean) => void; onChanged?: () => Promise<void>; onSelectStage?: (index: number) => void }`。
   - 严格使用 `useAccountRequest(owner)` 防止切换账号后异步回写串号。
   - 分集条：显示每集标题、分镜状态、视频就绪数（`video_count/shot_count`）、配音数、渲染数；点击切换当前集。
   - 前置门禁：
     - 无分镜或缺视频 → 展示中文指引 + 「前往 ③分镜」按钮（`onSelectStage?.(2)`）；
     - `all_videos_ready && !ready_to_render` → 提示尚未批准分镜，并提供页内「批准分镜」按钮（调 `approveStoryboard`）与「前往 ③分镜」。
   - 时间线镜头列表：按 `shot_no` 展示剪辑时长、台词文本、已选配音试听（复用 `StudioAssetAudio`）、版本切换与「静音跳过」按钮（`selectShotDubbing(shotId, null, lineIndex)`）。
   - 可选角色配音区：默认可跳过（清晰说明「直接使用视频原声或无台词时可跳过，不花钱」）；若有缺失声线的角色，列出角色名并提供「前往 ②定妆」按钮（`onSelectStage?.(1)`）；提供「报价生成配音」按钮（含「重新生成已有配音」勾选项，打开 `AssemblyQuoteDialog`）。
   - 合成设置区（`¥0.00`）：
     - BGM 三选一（`none` 无配乐 / `song` 写歌工坊歌曲下拉 / `upload` 上传本地音频 ≤ 50MB + 已上传列表下拉）；音量滑块（`0%–100%`，默认 `18%`）+ 循环开关；
     - 字幕样式 4 选 1（`default` 默认硬字幕 / `cinematic` 电影极简硬字幕 / `soft` 软字幕 / `none` 无字幕）；
     - 转场（`cut` 硬切 / `crossfade` 0.3s 叠化）、清晰度（`720P` / `1080P`）、视频原声开关与音量、角色配音开关与音量；
     - 主按钮「免费合成成片（¥0.00）」；有在途渲染时显示进度状态与「取消合成」按钮。
   - 成片预览与下载区：
     - `<video controls preload="metadata" src={studioAssetUrl(activeRender.video_asset_id)}>`，非 `none` 字幕时挂 `<track kind="subtitles" srcLang="zh" label="中文字幕" src={assemblySubtitleUrl(activeRender.id, "vtt")} default />`；
     - 「下载 MP4 成片」与「下载 SRT 字幕」链接（使用 `<a>` 指向 `assemblyDownloadUrl` / `assemblySubtitleUrl`）；
     - 显示 `params.warnings` 提示（例如降级软字幕）；历史版本列表支持一键切换预览。
   - 轮询纪律：仅当 `assemblyInflight(detail)` 为 `true` 时开启 5 秒可见性感知 `setTimeout` 轮询（隐藏页面暂停、终态即停、操作中跳过）。
   - **严禁任何加粗**（不得出现 `font-bold`/`font-semibold`/`font-medium`/`<b>`/`<strong>`/`font-weight >= 600`）。
4. **`frontend/components/studio/StudioWorkbench.tsx`**：
   - 导入 `AssemblyStage`，仅替换 `index === 4` 的 `<EmptyState>这一阶段将在后续版本开放</EmptyState>` 为 `{stage === 4 && <AssemblyStage project={project} owner={owner} busy={busy} onBusyChange={setComposerBusy} onChanged={changed} onSelectStage={selectStage} />}`。保持阶段 0/1/2/3 与默认页签行为完全不变。

---

### 3.4 Agent D — 验收测试与报告（等待 A + B + C 全部完成后串行执行）
（任务说明须含：禁止调用 `subagent` / `subagent_fork` / `workflow`）

1. **`backend/tests/test_phase_b3_assembly.py`**（纯离线、零真实付费请求、零读 `.env`、零 git 历史依赖、不硬编码 `--no-experimental-strip-types`）：
   - `T1`：挂载全部 12 条新路由 + `/studio` 总路由 `== 105` + `studio_jobs == 48` 列 + `studio_assets == 19` 列 + `studio_renders == 19` 列 + 他人访问全部 12 条路由均返回 `404`。
   - `T2`：可选角色配音闭环：缺声线角色返回 `409` → 报价 → 过期/重复确认拒绝 → 原子确认 → `kind='tts', item_id=None` 执行与 `casting.state()['jobs']` 隔离 → `role='dub'` 版本递增、`select_dubbing` 切换与静音跳过、`asset_file_response` 带 `audio/wav`。
   - `T3`：BGM 联动：创建真实临时 `song_projects`/`song_versions` 与音频文件，验证 `GET /bgm/songs` 仅返回本人 `succeeded` 有效歌曲、跨账号 `song_version_id` 发起渲染返 `404`；上传非白名单扩展名/假音频返 `422`，合法 WAV 上传入库 `role='bgm'`。
   - `T4`：字幕引擎纯函数：`compute_timeline` 硬切与叠化重叠扣减、`format_srt`/`format_vtt`/`srt_to_vtt` 时间戳格式、Pillow 字幕条 PNG 生成（非空且尺寸正确）、`_find_cjk_font` 返回 `None` 时自动降级 `soft` + `warnings`。
   - `T5`：渲染任务闭环：
     - 门禁：未批准分镜渲染返 `409`、同分镜并发渲染返 `409`、运行中渲染阻断 `DELETE /studio/projects/{pid}` 返 `409`；
     - 假进程：取消运行中渲染 kill 进程落 `cancelled`、超时 kill 进程落 `failed`、`_recover_renders()` 将重启滞留 `queued`/`running` 落 `failed(restart_interrupted)`；
     - 真实 `ffmpeg` 端到端冒烟（`if shutil.which("ffmpeg")`）：用 `ffmpeg` 生成 2 段 1 秒真实测试小 MP4（1 带音轨 1 静音）与 1 段真实 WAV BGM，跑通真实 `execute_render`（覆盖 `default` 硬字幕或软字幕降级、`crossfade`、`dub` 混音、`bgm` 循环）→ `probe_video` 确认有效 MP4 且带音轨与字幕 → 验证 `/download`（`200 video/mp4`）、`/subtitle?format=srt`、`/subtitle?format=vtt`。
   - `T6`：WO3e 节奏统计幂等：同一分镜首次成片 `succeeded` 调用 `director_kb.stats.accumulate`（`episodes == 1`）；同分镜再次重渲成片 `succeeded` 不重复计集（`episodes` 仍为 `1`）。
   - `T7`：前端纯 JS 仿真（复用 `test_novel_p2_r1.DRIVER`，缺 `node_modules` 或 `node` 自动 `skip`，绝不硬编码 `--no-experimental-strip-types`）：验证 `StudioWorkbench` 切到 `⑤成片` 挂载 `AssemblyStage`、仅 `inflight=true` 开启 5 秒轮询、隐藏页面停轮询、切集/BGM 三选一/提交渲染/配音报价弹窗请求形状正确。
   - `T8`：静态零加粗红线扫描 `AssemblyStage.tsx`、`AssemblyQuoteDialog.tsx`、`StudioWorkbench.tsx` 确认 0 粗体命中（无 `font-bold` / `font-semibold` / `font-medium` / `font-weight >= 600` / `<b>` / `<strong>`）。
2. **`docs/tasks/2026-12-23-phase-b3-assembly/03-report.md`**：开头列 4 代理并行拆分表，包含变更总结五项（修改/新增文件清单、实现功能、与规格逐项对应、测试输出摘要、未完成或需人工确认项）。

---

## 4. 主控验收命令（沙箱外独立复跑）

1. `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b3_assembly.py tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_*.py tests/test_empty_states_studio.py`
2. `cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_b3_assembly.py tests/test_phase_b2_storyboard.py tests/test_phase_b1_studio_prep.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py tests/test_empty_states_studio.py`
3. `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -n auto --dist worksteal -q && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q .`
4. `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`
5. 6 项 `/tmp` 隔离变异测试（`M1` 歌曲 BGM 跨账号、`M2` 未批准分镜门禁、`M3` 节奏统计幂等、`M4` 配音与定妆隔离、`M5` 重启渲染恢复、`M6` 无字体软字幕降级）全部必须 `rc=1` 击杀。
