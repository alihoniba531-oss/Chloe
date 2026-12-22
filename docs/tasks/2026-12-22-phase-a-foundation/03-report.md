# 03 交付报告：Chloe / Fiona 顺序演进 —— 抓手 A（地基清障 + 安全隔离 + 体验减脂 + 一键自用启动）

- 基线提交：`1460965891f4eb0eca649f1bf9a24dbccf1b4087`（分支 `feat/phase-a-foundation`）
- 工作目录：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-a`
- 验收状态：白名单内全部任务完成；R1 返修与 R2 返修均已合入；完整后端验收测试集 `396 passed, 0 failed, 0 skipped`；`test_phase_a_foundation.py` `10 passed`；`npx tsc --noEmit` 通过、ESLint `0 errors, 25 warnings`、`npm run build` 20/20 通过；`check-dist-assets` 通过；`git status` 仅含白名单文件与主控同步的 `frontend/package-lock.json`（16 修改、28 删除、3 新增，另含独立复核报告 `04-review.md`）。
- 流程状态：未执行 `git commit` 或 `git push`；未运行 `uv`、`npm install`，未读取任何真实 `.env` / `.env.local`。

## 1. 并行代理拆分表

| Agent | 职责 | 文件白名单 | 状态 |
| --- | --- | --- | --- |
| Agent A | 后端 CI 根因（取消竞态、r4 TS 泛型、ASR nodeid 膨胀）、`/uploads` 私聊图隔离、测试隔离 | 修改 `backend/utils/media.py`、`backend/main.py`、`backend/tests/test_local_watch_capture_frontend_r4.py`、`backend/tests/test_qwen_asr.py`、`backend/tests/conftest.py` | 已完成 |
| Agent B | 前端零加粗护栏、零引用死资产清理、性能止血（主页轮询/麦克风/缓存/浅比较） | 修改 `frontend/app/login/page.tsx`、`desktop/dist/style.css`、`frontend/app/globals.css`、`frontend/components/MessageText.tsx`、`frontend/components/ChatBubble.tsx`、`frontend/app/page.tsx`、`frontend/package.json`；删除 25 个零引用文件（见第 2 节） | 已完成 |
| Agent C | 运维脚本与备份加固、CI 并发调度、一键个人启动脚本、清理废弃脚本 | 修改 `deploy/fiona-backup.sh`、`.github/workflows/quality.yml`；新增 `scripts/start-solo.sh`（`chmod +x`）；删除 `backend/scripts/fix_matches.py`、`启动Chloe.bat`、`启动Chloe.ps1` | 已完成 |
| Agent D | `CLAUDE.md` 安全瘦身（保留 6 个受锁定小节与末尾标题顺序） | 修改 `CLAUDE.md` | 已完成 |
| Agent E | 独立离线验收测试与交付报告 | 新增 `backend/tests/test_phase_a_foundation.py`、`docs/tasks/2026-12-22-phase-a-foundation/03-report.md` | 已完成 |
| R1 返修 | 消除参考图空数组 useMemo 失效、稳定参考图选择回调、普通气泡忽略 `openNovelAt`/`openDiscussAt` 引用变化 | 修改 `frontend/app/page.tsx`、`frontend/components/ChatBubble.tsx` | 已完成 |
| R2 返修 | 修复 APFS 大小写绕过与 `M3` 假绿测试；同步报告状态 | 修改 `backend/main.py`、`backend/tests/test_phase_a_foundation.py`、`docs/tasks/2026-12-22-phase-a-foundation/03-report.md` | 已完成 |

## 2. 修改 / 新增 / 删除文件列表

实现交付物与 `git status --porcelain --untracked-files=all` 对齐：**16 个修改、28 个删除、3 个新增**。另有独立复核报告 `docs/tasks/2026-12-22-phase-a-foundation/04-review.md` 为复核产物，不计入上述实现交付物统计。无白名单外业务代码或配置改动。

### 修改（16）

- `.github/workflows/quality.yml`
- `CLAUDE.md`
- `backend/main.py`（含 R2 修复）
- `backend/tests/conftest.py`
- `backend/tests/test_local_watch_capture_frontend_r4.py`
- `backend/tests/test_qwen_asr.py`
- `backend/utils/media.py`
- `deploy/fiona-backup.sh`
- `desktop/dist/style.css`
- `frontend/app/globals.css`
- `frontend/app/login/page.tsx`
- `frontend/app/page.tsx`（含 R1 返修）
- `frontend/components/ChatBubble.tsx`（含 R1 返修）
- `frontend/components/MessageText.tsx`
- `frontend/package.json`
- `frontend/package-lock.json`（主控在沙箱外同步锁文件，仅移除 `@base-ui/react`、`class-variance-authority`、`tw-animate-css` 及无用传递依赖）

### 新增（3）

- `backend/tests/test_phase_a_foundation.py`（含 R2 增强）
- `docs/tasks/2026-12-22-phase-a-foundation/03-report.md`
- `scripts/start-solo.sh`（权限 `755`，`git status` 显示为 `?? scripts/` 下的未跟踪文件）

### 删除（28）

- `backend/scripts/fix_matches.py`
- `启动Chloe.bat`
- `启动Chloe.ps1`
- 前端零引用死文件 25 个：
  - `frontend/components/Earth3D.tsx`
  - `frontend/components/NewsCardContent.tsx`
  - `frontend/components/ui/avatar.tsx`
  - `frontend/components/ui/badge.tsx`
  - `frontend/components/ui/button.tsx`
  - `frontend/components/ui/input.tsx`
  - `frontend/components/ui/scroll-area.tsx`
  - `frontend/components/ui/separator.tsx`
  - `frontend/components/ui/textarea.tsx`
  - `frontend/public/textures/earth.jpg`
  - `frontend/public/textures/earth_clouds_2k.jpg`
  - `frontend/public/textures/earth_day_2k.jpg`
  - `frontend/public/textures/earth_night_2k.jpg`
  - `frontend/public/textures/earth_normal.jpg`
  - `frontend/public/textures/jupiter.jpg`
  - `frontend/public/textures/mars.jpg`
  - `frontend/public/textures/match_bg.jpg`
  - `frontend/public/textures/mercury.jpg`
  - `frontend/public/textures/milkyway.jpg`
  - `frontend/public/textures/neptune.jpg`
  - `frontend/public/textures/saturn.jpg`
  - `frontend/public/textures/saturn_ring.png`
  - `frontend/public/textures/sun.jpg`
  - `frontend/public/textures/uranus.jpg`
  - `frontend/public/textures/venus.jpg`

说明：其余既有测试、文档与配置、`.env*` 均未改动；`frontend/package-lock.json` 已由主控在沙箱外完成同步。

## 3. 实现摘要

### 3.1 后端：上传取消竞态、`/uploads` 私聊图隔离与测试隔离（Agent A + R2）

- `backend/utils/media.py`
  - `_process_upload_off_loop` 的 `except asyncio.CancelledError:` 改为在 `while not worker.done()` 中反复以 `anyio.CancelScope(shield=True)` + `asyncio.shield(worker)` 等待工作线程退出；重复的 `CancelledError` 继续等待，其他异常退出等待；工作线程完成后通过 `add_done_callback` 清理 source/destination 临时文件并 re-raise。修复了双次 `task.cancel()` 下上层 `finally`/事件循环先关闭、worker 仍写入并残留 `.upload_*` 的竞态。
  - `_save_uploaded_image` 生成的磁盘文件名从裸 `<32hex>.<ext>` 改为 `chat_<32hex>.<ext>`。
- `backend/main.py`
  - `_PRIVATE_CHAT_IMAGE_NAME` 加入 `chat_[0-9a-f]{32}\.(png|jpg|gif|webp)`；`_PRIVATE_CHAT_PREFIXES` 加入 `chat_`、`.chat_`；新增 `_LEGACY_BARE_CHAT_IMAGE_NAME`。
  - 新增 `_is_referenced_in_any_message(image_path)`，经 `utils.db_txn.connect` 调用 `database.message_references_image`。
  - **R2 大小写安全修复**：`_LEGACY_BARE_CHAT_IMAGE_NAME` 使用 `re.IGNORECASE` 大小写不敏感匹配；`require_auth` 对 `ordinary` 裸 `<32hex>.<ext>` 取 `basename`，以规范小写 `canonical_lower = /uploads/<basename.lower()>` 查询消息引用。若被引用且 `basename != basename.lower()`，置 `rejected_upload = True`（匿名 `401`；任何已登录用户含属主/他人 `404` + `Cache-Control: private, no-store`，不触碰 `StaticFiles`）；若被引用且为小写规范名，置 `private_chat_image = True`；未被引用则维持普通文件兼容。`DEV_MODE=1` 回环普通文件放行同时排除 `private_chat_image` 与 `rejected_upload`。
- 测试隔离与 CI 根因
  - `backend/tests/test_local_watch_capture_frontend_r4.py`：补充剥离 `localWatchRequest<...>` 泛型，修复 Node 20 下抽取出的 effect 语法错误（保留行为测试）。
  - `backend/tests/test_qwen_asr.py`：为 10MB 大字节数组参数化用例补 `ids=["empty", "missing-key", "over-base64-limit", "over-10mb-limit"]`，消除 73 MB pytest nodeid 膨胀。
  - `backend/tests/conftest.py`：新增 `FIONA_SONG_DIR` 隔离与目录创建，测试不会写入真实 `song_data/`。

### 3.2 前端：零加粗护栏、减脂清理、性能止血与 R1 返修（Agent B + R1）

- 零加粗：`frontend/app/login/page.tsx` 将 `<b className="readout">200</b>` 改为 `<span className="readout">200</span>`；`desktop/dist/style.css` 的 `#err h2` `font-weight: 600` 改为 `400`；`frontend/app/globals.css` 移除零引用的 `@import "tw-animate-css";`，并在 `@layer base` 增加 `b, strong { font-weight: 400; }` 全局护栏。
- 死资产与依赖：删除 `Earth3D.tsx`、`NewsCardContent.tsx`、7 个 `components/ui/*` 文件与 16 个 `public/textures/*` 文件；`frontend/package.json` 移除 `@base-ui/react`、`class-variance-authority`、`tw-animate-css` 三个零引用依赖，主控已在沙箱外同步 `frontend/package-lock.json`。
- 性能止血：
  - `frontend/components/MessageText.tsx` 使用 `useMemo` 缓存 `parseMessageMarkdown(text, { typing })`，保留契约测试要求的逐字子串。
  - `frontend/components/ChatBubble.tsx` 新增 `collectSongProjectIds` 与 `areChatBubblePropsEqual`，逐项用 `Object.is` 比较 props，并针对写歌卡按项目 ID 比较 `songCardCompact` 结果，`export default memo(ChatBubble, areChatBubblePropsEqual)` 止住按键全量重渲染。
  - `frontend/app/page.tsx` 保留 UTF-8 BOM 与全部锁定片段：补充 `useMemo` 导入；删除无用的 8 秒 `/match/pending` 轮询 effect 与挂载时预申请 `getUserMedia({ audio: true })`；用 `handleRetryImage = useCallback(...)` 提供稳定回调并保留 `handleSendRef.current = handleSend`。说明：直接把 `handleSendRef.current = handleSend;` 放在渲染路径会触发 Next 16 ESLint `react-hooks/refs` error，因此沿用 `handleSend` 定义之后已有的 `useEffect` 同步 ref，`handleRetryImage` 经 ref 调用最新 `handleSend`，功能等价且 lint 保持 0 error。
- **R1 返修**（仅 `frontend/app/page.tsx`、`frontend/components/ChatBubble.tsx`）：
  - 新增模块级 `EMPTY_REFERENCE_IMAGES`，`selectedReferenceImages` 改为 `useMemo`（依赖 `[referenceImages, username, currentConversation?.id]`），彻底消除无参考图时每次渲染产生新 `[]` 导致 `selectedReferenceImagePaths` 缓存失效与 ESLint `react-hooks/exhaustive-deps` 告警。
  - `handleSelectReferenceImage` 改为 `useCallback(..., [])` 稳定包装回调，`useEffect` 同步 `handleSelectReferenceImageRef` 指向最新实现；按键时不再重建引用，且不读取过期闭包。
  - `ChatBubble.tsx` 新增 `hasCardSubtype(message, subtypes)` 同时检查 `cardData` 与 `cards`；`areChatBubblePropsEqual` 仅在消息含 `novel_draft` / `novel_feedback` 时比较 `onOpenNovel`，仅在含 `discuss_task` / `discuss_note` 时比较 `onOpenDiscuss`，普通消息气泡忽略 `openNovelAt` / `openDiscussAt` 的按键引用变化。
  - R1 后 `npx tsc --noEmit` 通过、`eslint 0 errors, 25 warnings`、`npm run build` 静态页面 `20/20` 通过。

### 3.3 备份、CI 与一键个人启动（Agent C）

- `deploy/fiona-backup.sh`：新增 `FIONA_SONG_DIR`（默认 `/var/lib/fiona/songs`）、`fiona-songs-*.tar.gz` 临时/正式备份与清理逻辑；所有 `sqlite3` 在线调用加上 `-cmd '.timeout 30000'`；按 studio 相同模式用 `--exclude='.*' --exclude='*.part'` 打包 `songs/`，不改变 `uploads`/`studio` 原有 `tar` 调用形式与参数顺序；发布前 `chmod 600`；轮转与最终失败退出码检查纳入 `song_tar_status`；无 `FIONA_SONG_DIR` 目录时优雅跳过。
- `.github/workflows/quality.yml`：pytest 命令改为 `python -m pytest -n auto --dist worksteal -q`。
- `scripts/start-solo.sh`（新增，`755`）：POSIX `bash` + `set -euo pipefail`，从脚本位置解析仓库根；显式导出全部个人创作开关（Claude/生图工具/监控/小说/工作室/讨论群/写歌）与端口/数据路径默认值；支持 `--dry-run` / `--print-env`，只打印非敏感开关、路径、端口与待执行命令并 `exit 0`，绝不读取或打印 `.env*` 内容；正常启动通过 `trap cleanup EXIT INT TERM` 回收前后端子进程。
- 删除 `backend/scripts/fix_matches.py`、`启动Chloe.bat`、`启动Chloe.ps1`。

### 3.4 `CLAUDE.md` 安全瘦身（Agent D）

- 从 `69,219` 字节缩减至 `27,625` 字节（`<= 30,000`，UTF-8 解码正常）。
- 6 个受文档测试锁定的小节原文保留，`## 讨论群聊天互通（第三期）` 仍为最后一个二级标题；顶段修正过期表述并补充 `scripts/start-solo.sh` 入口；其余小节精简为入口索引，无本机绝对路径与废弃 `React Three Fiber` 提及。

### 3.5 R2 返修与测试强化

- **必须修复项 2（APFS 大小写绕过）**：`backend/main.py` 改为大小写不敏感匹配并以 canonical lower 路径查消息引用；被引用的非规范大小写变体归入 `rejected_upload`，在 `DEV_MODE=1` 回环放行前拦截，匿名 `401`，属主/他人 `404` + `Cache-Control: private, no-store`，不进入 `StaticFiles`；未引用裸 hash 文件保持普通上传兼容。
- **必须修复项 1（`M3` 假绿）**：`backend/tests/test_phase_a_foundation.py::test_double_cancel_upload_waits_for_worker_and_cleans_temps` 在第二次 `task.cancel()` 之后、`release.set()` 之前先 `await asyncio.sleep(0.02)` 让出事件循环，显式断言 `not task.done()` 与 `not finished.is_set()`；断言通过后才 `release.set()` 并 `pytest.raises(asyncio.CancelledError): await task`，移除 `await task` 后的 `asyncio.sleep(0)` 垫底，直接断言 `finished.is_set()` 及退出 `asyncio.run(scenario())` 后上传目录为空且无 `.upload_*` 残留。
- **存量裸 hash 测试增强**：`test_legacy_bare_hex_chat_image_enforces_ownership_when_referenced` 参数化 `DEV_MODE=0/1`，新增对大写 hex（`C3...C3.png`）与大写扩展名（`c3...c3.PNG`）变体的断言（匿名 `401`，属主/他人 `404` + `private, no-store` 且不泄露原图字节）；对未引用裸文件，`DEV_MODE=1` 匿名 `200`，`DEV_MODE=0` 匿名 `401`、已登录 `200`。
- **r4 联动断言**：`test_local_watch_r4_effect_is_plain_js_without_ts_generics` 新增断言，确认 `test_local_watch_capture_frontend_r4.py` 源码包含 `effect = re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", effect)`。

## 4. 任务清单 1–20 逐项对应

| 序号 | 任务 | 对应文件 / 结果 | 状态 |
| --- | --- | --- | --- |
| 1 | `media.py` 取消竞态循环等待 + `chat_` 前缀 | `backend/utils/media.py` | 完成 |
| 2 | `main.py` 新 `chat_` 与存量被引用裸 hex 私聊图隔离（含 R2 大小写变体修复） | `backend/main.py` | 完成 |
| 3 | r4 测试剥离 `localWatchRequest<...>` 泛型 | `backend/tests/test_local_watch_capture_frontend_r4.py` | 完成 |
| 4 | ASR 参数化补 `ids=["empty", ...]` | `backend/tests/test_qwen_asr.py` | 完成 |
| 5 | `conftest.py` 补 `FIONA_SONG_DIR` 隔离 | `backend/tests/conftest.py` | 完成 |
| 6 | `login/page.tsx` 加粗 `<b>` 改 `<span>` | `frontend/app/login/page.tsx` | 完成 |
| 7 | `desktop/dist/style.css` 去掉 `font-weight: 600` | `desktop/dist/style.css` | 完成 |
| 8 | `globals.css` 移除 `tw-animate-css` 并加 `@layer base` 零加粗护栏 | `frontend/app/globals.css` | 完成 |
| 9 | `MessageText.tsx` 加 `useMemo` 且保留锁定子串 | `frontend/components/MessageText.tsx` | 完成 |
| 10 | `ChatBubble.tsx` 浅比较 `memo` 与写歌卡项目 ID 比较（R1 再收敛 `onOpenNovel`/`onOpenDiscuss`） | `frontend/components/ChatBubble.tsx` | 完成 |
| 11 | `page.tsx` BOM 保留、删 8 秒轮询与挂载麦克风、`useMemo`、稳定 `onRetryImage`（R1 再修参考图缓存与选择回调） | `frontend/app/page.tsx` | 完成 |
| 12 | `package.json` 移除 3 个零引用依赖 | `frontend/package.json`；`frontend/package-lock.json` 已由主控同步 | 完成 |
| 13 | 删除 25 个零引用死文件 | 见第 2 节删除列表 | 完成 |
| 14 | `fiona-backup.sh` 新增 songs 备份与 `.timeout` | `deploy/fiona-backup.sh` | 完成 |
| 15 | `quality.yml` 增加 `--dist worksteal` | `.github/workflows/quality.yml` | 完成 |
| 16 | 新增 `scripts/start-solo.sh` 并 `chmod +x` | `scripts/start-solo.sh`（`755`） | 完成 |
| 17 | 删除 3 个废弃脚本 | `backend/scripts/fix_matches.py`、`启动Chloe.bat`、`启动Chloe.ps1` | 完成 |
| 18 | `CLAUDE.md` 瘦身至 `<= 30,000` 字节并保留锁定小节 | `CLAUDE.md`（`27,625` B） | 完成 |
| 19 | 新增独立离线验收测试 `test_phase_a_foundation.py`（T1–T8，R2 强化） | `backend/tests/test_phase_a_foundation.py`，10 个用例全部通过 | 完成 |
| 20 | 新增中文交付报告 `03-report.md`（R2 同步最终状态） | `docs/tasks/2026-12-22-phase-a-foundation/03-report.md` | 完成 |

### 19 号任务 T1–T8 测试覆盖说明

- `test_save_uploaded_image_uses_chat_prefix`：临时 `UPLOADS_DIR` 下调用 `media._save_uploaded_image`，断言返回路径匹配 `^/uploads/chat_[0-9a-f]{32}\.png$` 且落盘为 PNG、目录内无多余临时文件。
- `test_new_chat_image_ownership_and_variants`（`DEV_MODE=0/1` 两参数）：写入 `chat_<32hex>.png` 并由 `OWNER` 消息引用，断言 `OWNER` `200` + `Cache-Control: private, no-store`、`OTHER` `404` + `private, no-store`、匿名 `401`；`CHAT_<32hex>.png`、`.chat_tmp`、`chat_short.png` 对鉴权用户 `404` + `private, no-store`、匿名 `401`。
- `test_legacy_bare_hex_chat_image_enforces_ownership_when_referenced`（`DEV_MODE=0/1` 两参数）：存量裸 `<32hex>.png` 写入 `OWNER` 消息引用，断言规范小写路径下 `OWNER` `200` + `private, no-store`、`OTHER` `404` + `private, no-store`、匿名 `401`；大写 hex 与大写扩展名变体匿名 `401`、属主/他人 `404` + `private, no-store` 且不泄露原图字节；未引用裸 `<32hex>.png` 在 `DEV_MODE=1` 匿名 `200`，`DEV_MODE=0` 匿名 `401`、已登录 `200`。
- `test_double_cancel_upload_waits_for_worker_and_cleans_temps`：连续 5 次双次 `task.cancel()`（第一次 cancel → `await asyncio.sleep(0)` → 第二次 cancel → `await asyncio.sleep(0.02)` 后断言 `not task.done()` 且 `not finished.is_set()` → `release.set()` → `await task` 抛 `CancelledError` → `finished.is_set()`），验证取消后等待 worker 完成且上传目录为空、无 `.upload_*` 残留。
- `test_local_watch_r4_effect_is_plain_js_without_ts_generics`：先断言 `test_local_watch_capture_frontend_r4.py` 含泛型剥离行；按同款 `body_at` 规则抽取 `window.setInterval` 前最近 `useEffect`，按同款规则剥离 `let active` 注解与 `localWatchRequest<...>`，断言不含 `localWatchRequest<`，并用 `node --no-experimental-strip-types -e` 以 `new Function` 包裹做纯 JS 语法解析，`rc=0`（本机 Node v26.15.1）。
- `test_backup_script_includes_songs_and_timeout`：断言脚本含 `.timeout`；用临时 SQLite 库与临时 `uploads`/`studio`/`songs`/`backups` 运行 `sh deploy/fiona-backup.sh`，断言 `rc=0`，生成唯一 `fiona-songs-*.tar.gz` 且权限 `0600`，包含 `songs/ok.mp3` 与 `songs/album/track.wav`，排除 `.hidden.mp3`、`album/.secret` 与 `*.part`；再以不存在的 `FIONA_SONG_DIR` 运行，断言 `rc=0`、无 songs 包且 DB/uploads 包仍正常发布。
- `test_start_solo_dry_run_exposes_all_switches_without_secrets`：以仅保留 `PATH`/`HOME` 等必要变量并注入 `DASHSCOPE_API_KEY`、`JWT_SECRET`、`VOLC_MUSIC_ACCESS_KEY`、`ANTHROPIC_API_KEY` 哨兵值的副环境运行 `bash scripts/start-solo.sh --dry-run`，断言 `rc=0`、包含 7 个创作开关（`FIONA_CLAUDE_AGENT`、`FIONA_CHAT_IMAGE_TOOL`、`FIONA_LOCAL_WATCH`、`FIONA_NOVEL`、`FIONA_STUDIO`、`FIONA_DISCUSS`、`FIONA_SONG_AGENT`）及 `8010`/`3000`，不含 `API_KEY=`、`SECRET=` 与哨兵值；未读取真实 `.env*`。
- `test_no_bold_guardrails_and_claude_md_size`：断言 `login/page.tsx` 无加粗 `<b>` 标签（按 `<b(?=[\s/>])` 标签边界匹配，避免把合法 `<button>` 误判为 `<b`），`desktop/dist/style.css` 无 `font-weight: 600`/`700`/`bold`（允许空白差异），`globals.css` 的 `@layer base` 含 `b, strong { font-weight: 400; }`，`CLAUDE.md` UTF-8 字节数 `<= 30000`（实际 `27,625`）。

## 5. 测试与检查输出摘要

所有后端命令均在 `backend/` 目录使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest`，并带 `-p no:cacheprovider`。

1. 新增测试单独运行（R2 最终态）：
   - 命令：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_a_foundation.py`
   - 结果：`10 passed, 46 warnings in 1.52s`（0 failed / 0 skipped）
2. R2 指定回归测试命令：
   - 命令：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_phase_a_foundation.py tests/test_uploads_security_hardening.py tests/test_upload_metadata.py`
   - 结果：`102 passed, 46 warnings in 7.00s`（0 failed / 0 skipped）
3. 完整验收测试命令（21 个测试文件，R2 最终态）：
   - 命令：
     ```bash
     /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q \
       tests/test_phase_a_foundation.py \
       tests/test_uploads_security_hardening.py \
       tests/test_upload_metadata.py \
       tests/test_local_watch_capture_frontend_r4.py \
       tests/test_qwen_asr.py \
       tests/test_studio_backup.py \
       tests/test_migrate_and_backup.py \
       tests/test_chat_image_tool_docs.py \
       tests/test_claude_agent_docs.py \
       tests/test_local_watch_docs.py \
       tests/test_local_watch_capture_docs_r3.py \
       tests/test_discuss_docs.py \
       tests/test_discuss_chat_docs.py \
       tests/test_discuss_frontend_guards.py \
       tests/test_claude_agent_frontend.py \
       tests/test_claude_agent_r1_frontend.py \
       tests/test_discuss_chat_frontend.py \
       tests/test_song_frontend.py \
       tests/test_ui_polish_markdown.py \
       tests/test_component_language.py \
       tests/test_empty_states_match_profile.py
     ```
   - 结果：`396 passed, 46 warnings in 16.70s`（0 failed / 0 skipped；46 条 warnings 均为 `slowapi` 的 `asyncio.iscoroutinefunction` DeprecationWarning，来自 `Fiona/backend/.venv`，与本次改动无关）
4. R2 变异自测（临时 `mktemp -d` 拷贝，测后删除临时目录）：
   - `M2`：将临时副本 `backend/main.py` 中 `if await _is_referenced_in_any_message(canonical_lower):` 改为 `if False:`，运行 `test_phase_a_foundation.py -k legacy_bare_hex` → `2 failed`（DEV_MODE=0/1 两组均失败），`rc=1`。
   - `M3`：将临时副本 `backend/utils/media.py` 双次取消等待还原为无 `while` 循环的单次 `CancelScope(shield=True)` 等待，运行 `test_phase_a_foundation.py -k double_cancel` → `1 failed`（在 `assert not task.done()` 处确定性失败），`rc=1`。
   - 临时目录清理：`TEMP_REMOVED=YES`。
5. 独立复核/主控验证（含 R1）：
   - `cd frontend && npx tsc --noEmit`：通过（exit 0，0 errors）
   - `cd frontend && npm run lint -- --max-warnings=38`：通过（exit 0，0 errors，25 warnings <= 38）
   - `cd frontend && npm run build`：通过（Next.js 16.5.3 Turbopack，静态页面 20/20 全部生成）
   - `cd frontend && npm audit --audit-level=high --omit=dev`：通过（0 vulnerabilities）
   - 独立复核 23 个受影响测试文件：`450 passed, 0 failed, 0 skipped`；`NODE_OPTIONS=--no-experimental-strip-types` 下 r4 与 phase A 测试 `28 passed`；`test_qwen_asr.py` `17 passed`，`.pytest_cache/v/cache/nodeids` 为 `1,581 B`
   - `python -m compileall -q backend`：`rc=0`
6. Python 补充检查：
   - `frontend/app/page.tsx` 前 3 字节：`efbbbf`，BOM 完整；两处 SHA-256 锁定块与 `openNovelAt` / `openDiscussAt` / `onOpenDiscuss={openDiscussAt}` / `songCardCompact=...` 均保持
   - `CLAUDE.md` 字节数：`27,625 <= 30,000`，UTF-8 解码正常
   - `scripts/start-solo.sh` 权限：`-rwxr-xr-x`（`755`）
7. 桌面资源检查：
   - 命令：`node desktop/scripts/check-dist-assets.mjs`（仓库根，Node v26.15.1）
   - 结果：`PASS ./style.css: exists, not ignored by Git`、`PASS ./main.js: exists, not ignored by Git`、`Desktop dist assets check passed.`，`rc=0`
8. `git status --porcelain --untracked-files=all` 摘要：
   - 实现白名单：16 个 `M`（含 `frontend/package-lock.json`）+ 28 个 `D` + 3 个新增（`backend/tests/test_phase_a_foundation.py`、`docs/tasks/2026-12-22-phase-a-foundation/03-report.md`、`scripts/start-solo.sh`）；另有独立复核报告 `docs/tasks/2026-12-22-phase-a-foundation/04-review.md` 未计入实现交付物统计；无其他业务文件变更。
9. 说明：T8 中 `login/page.tsx` 含多个合法 `<button>`，字面子串 `<b` 会因 `<button` 误报；测试按规格意图使用标签边界正则 `r"<b(?=[\s/>])"` 断言不存在加粗标签，实现已改为 `<span>`。此项不是失败或遗留缺陷。

## 6. 未完成项 / 流程状态

- 本轮 R2 仅修改 `backend/main.py`、`backend/tests/test_phase_a_foundation.py`、`docs/tasks/2026-12-22-phase-a-foundation/03-report.md` 三个白名单文件，未触碰其他文件。
- 未执行 `git commit`、`git push`、`git checkout`；未执行 `npm install` 或 `uv`；未读取或打印真实 `.env` / `.env.local` 内容。
- `frontend/package-lock.json` 已由主控在沙箱外同步；前端 `npm run build`（20/20）、`npm audit --audit-level=high --omit=dev`（0 vulnerabilities）已由主控/独立复核验证通过。
- 2 项独立复核必须修复项（`M3` 假绿、APFS 大小写绕过）均已修复并通过变异自测与回归测试；无已知测试失败项。
- 最终合并、提交、推送与远端 CI 观察由主控在沙箱外执行。
