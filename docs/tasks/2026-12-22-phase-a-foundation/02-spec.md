# 02 规格：Chloe / Fiona 顺序演进 —— 抓手 A（地基清障 + 安全隔离 + 体验减脂 + 一键自用启动）

- 分级：L2（按风险升级：涉及 `/uploads` 私有聊天图鉴权隔离、备份脚本与 CI 门禁）
- 基线提交：`1460965891f4eb0eca649f1bf9a24dbccf1b4087`（分支 `feat/phase-a-foundation`）
- 工作目录：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-a`
- 后端 Python：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`（只读使用，**严禁**运行 `uv` 或修改 `.venv`）

## 1. 目标

按个人超级创作工作台（路线 A）的第一站，一次性清掉阻塞 CI 与日常自用体验的地基债务：
1. 修复 GitHub CI Run `50736971423` 的全部 **9 条失败**（8 条 Node 20 语法错 + 1 条 Python 3.14 上传取消竞态）；
2. 消除 73 MB 巨型 pytest nodeid 膨胀，给 CI 加上 `--dist worksteal`，并在 `conftest.py` 补齐 `FIONA_SONG_DIR` 隔离；
3. 加固私聊上传原图命名（新上传改为 `chat_<32hex>.<ext>`）并保护磁盘上 475 张存量裸 `<32hex>.<ext>` 历史私聊图，确保属主可看、他人 `404`、匿名 `401`（含 `DEV_MODE=1` 回环）且带 `Cache-Control: private, no-store`，同时兼容未写入 `messages` 的普通测试文件；
4. 清掉 2 处违反「界面文字不加粗」铁律的漏网（`login/page.tsx` 与 `desktop/dist/style.css`），并在 `globals.css` `@layer base` 加全局护栏；
5. 前端减脂与性能止血：清理零引用死资产（8.5 MB `textures/`、`Earth3D.tsx`、`NewsCardContent.tsx`、7 个未用 `components/ui/*`、3 个零引用依赖），删除 `page.tsx` 无用 8 秒 `/match/pending` 轮询与挂载时弹窗申请麦克风，为 `MessageText` 与 `ChatBubble` 加缓存/浅比较止住按键全量重渲染；
6. 补齐 `deploy/fiona-backup.sh` 对 `FIONA_SONG_DIR` 的备份与 `sqlite3` `.timeout`，删除 3 个废弃脚本，新增仓库内一键个人全开启动脚本 `scripts/start-solo.sh`；
7. 将 `CLAUDE.md` 安全瘦身至 `<= 30,000` 字节（不改任何既有文档契约测试，完整保留 6 个受锁小节与末尾标题顺序）。

## 2. 严格白名单（仅允许修改 / 新增 / 删除以下文件）

### Agent A（后端 CI 根因 + `/uploads` 私聊图隔离 + 测试隔离）
1. `backend/utils/media.py`（修改）
2. `backend/main.py`（修改）
3. `backend/tests/test_local_watch_capture_frontend_r4.py`（修改，仅 1 行 TS 泛型剥离）
4. `backend/tests/test_qwen_asr.py`（修改，仅补 `ids=[...]`）
5. `backend/tests/conftest.py`（修改，仅补 `FIONA_SONG_DIR` 隔离）

### Agent B（前端零加粗 + 死资产清理 + 性能止血）
6. `frontend/app/login/page.tsx`（修改）
7. `desktop/dist/style.css`（修改）
8. `frontend/app/globals.css`（修改）
9. `frontend/components/MessageText.tsx`（修改）
10. `frontend/components/ChatBubble.tsx`（修改）
11. `frontend/app/page.tsx`（外科手术式修改，保留 UTF-8 BOM 与所有锁定段）
12. `frontend/package.json`（修改，仅移除 3 个零引用依赖；`package-lock.json` 留给主控在沙箱外同步）
13. 删除零引用死文件：
    - `frontend/components/Earth3D.tsx`
    - `frontend/components/NewsCardContent.tsx`
    - `frontend/components/ui/avatar.tsx`
    - `frontend/components/ui/badge.tsx`
    - `frontend/components/ui/button.tsx`
    - `frontend/components/ui/input.tsx`
    - `frontend/components/ui/scroll-area.tsx`
    - `frontend/components/ui/separator.tsx`
    - `frontend/components/ui/textarea.tsx`
    - `frontend/public/textures/` 下全部 16 个文件（`earth.jpg`, `earth_clouds_2k.jpg`, `earth_day_2k.jpg`, `earth_night_2k.jpg`, `earth_normal.jpg`, `jupiter.jpg`, `mars.jpg`, `match_bg.jpg`, `mercury.jpg`, `milkyway.jpg`, `neptune.jpg`, `saturn.jpg`, `saturn_ring.png`, `sun.jpg`, `uranus.jpg`, `venus.jpg`）

### Agent C（运维脚本、备份加固、清理废弃脚本与一键启动）
14. `deploy/fiona-backup.sh`（修改）
15. `.github/workflows/quality.yml`（修改）
16. `scripts/start-solo.sh`（新增，须 `chmod +x`）
17. 删除废弃脚本：
    - `backend/scripts/fix_matches.py`
    - `启动Chloe.bat`
    - `启动Chloe.ps1`

### Agent D（`CLAUDE.md` 安全瘦身）
18. `CLAUDE.md`（修改）

### Agent E（独立测试与交付报告，在 A–D 完成后执行）
19. `backend/tests/test_phase_a_foundation.py`（新增）
20. `docs/tasks/2026-12-22-phase-a-foundation/03-report.md`（新增）

**严禁改动白名单之外的任何文件**（尤其不得改动其余 317 份既有测试文件、`frontend/package-lock.json`、`backend/requirements*.lock/txt`、`README.md`、`PLAN.md`、`docs/ARCHITECTURE.md`、`docs/DEPLOYMENT.md`、`backend/database.py`、`backend/services/chat_service.py`、`frontend/components/PwaRegister.tsx`、`frontend/app/layout.tsx` 等）。

## 3. 现状事实（已亲自核对）

- `backend/utils/media.py`：
  - L207–230 `_process_upload_off_loop` 在 `except asyncio.CancelledError:` 中仅执行一次 `with anyio.CancelScope(shield=True): await asyncio.shield(worker)`；遇到第二次 `task.cancel()` 时直接退出并提前触发上层 `finally` 或关闭事件循环，导致 Linux Python `3.14.11` + `-n auto` 下 `test_upload_metadata.py:324-348` 失败并残留 `.upload_*`。
  - L352 `_save_uploaded_image` 当前为 `fname = f"{_uuid.uuid4().hex}.{ext}"`（磁盘 `backend/uploads/` 存量 475 张均为裸 `<32hex>.png`）。
- `backend/main.py`：
  - L247 `_PRIVATE_CHAT_IMAGE_NAME = re.compile(r"(?:generated|reference)_[0-9a-f]{32}\.png")`
  - L248 `_PRIVATE_CHAT_PREFIXES = ("generated_", "reference_", ".generated_", ".reference_")`
  - L336 `upload_kind, upload_path = _classify_upload_route_path(path)`
  - L339 `private_chat_image = upload_kind == "private"`
  - L341–344 当 `upload_kind == "ordinary" and DEV_MODE == "1" and is_loopback_client(request)` 时直接放行不鉴权。
  - L394–408 对 `private_chat_image` 调 `_can_view_generated_image(user, upload_path)` 并设置 `Cache-Control: private, no-store`（及下载头）。
  - 注意：`backend/tests/test_uploads_security_hardening.py` 中 `PLAIN_NAME = "c"*32 + ".png"` **没有**写入 `messages` 表，并断言它在 `DEV_MODE=1` 时匿名 `200`、其他用户 `200`！因此历史裸 `<32hex>.<ext>` 必须按「是否在 `messages` 表中被引用」区分。
  - `backend/database.py` 已有 `async def message_references_image(db, image_path: str, *, username: str | None = None, conversation_id: str | None = None) -> bool`。
- `backend/tests/test_local_watch_capture_frontend_r4.py`：
  - L58 `effect = effect.replace("let active: AbortController | null", "let active")`
  - L59 `refresh = re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", refresh)`
  - `frontend/components/LocalWatchSection.tsx:122` 在 `effect` 内含 `localWatchRequest<LocalWatchRule[]>("/rules", ...)`，导致 Node 20 报 `SyntaxError`（本机 Node 26 默认开启 TS 剥离掩盖了该错误）。
- `backend/tests/test_qwen_asr.py`：
  - L146–154 的 `test_qwen_asr_rejects_invalid_input_without_calling_sdk` 未设 `ids=`，两条 10MB 字节数组生成了 41.9 MB + 31.5 MB = 73.4 MB 的 nodeid，把 `.pytest_cache/v/cache/nodeids` 撑到 92 MB。
- `backend/tests/conftest.py`：
  - L26–30 已隔离 `FIONA_DB_PATH`、`FIONA_UPLOADS_DIR`、`FIONA_STUDIO_DIR`，缺少 `FIONA_SONG_DIR`。
- `frontend/app/login/page.tsx`：L246 含 `<b className="readout">200</b>`（未命中 `.readout b` 选择器，实际渲染 `font-weight: 700`）。
- `desktop/dist/style.css`：L22 `#err h2 { color: #f87171; margin: 0 0 12px; font-size: 16px; font-weight: 600; }`。
- `frontend/app/globals.css`：L2 `@import "tw-animate-css";`（全仓零 `animate-in`/`fade-in` 等引用）；L306–317 为 `@layer base { ... }`。
- `frontend/components/MessageText.tsx`：L182 为 `const blocks = parseMessageMarkdown(text, { typing });`。契约测试 `backend/tests/test_ui_polish_markdown.py:331` 要求源码保留逐字子串 `"parseMessageMarkdown(text, { typing })"`！
- `frontend/components/ChatBubble.tsx`：L136–147 `ChatCard` 对 `card.subtype === "song_project"` 读取 `card.project_id` 并调用 `songCardCompact?.(projectId)`；L491 为 `export default memo(ChatBubble);`。
- `frontend/app/page.tsx`：
  - 开头带 UTF-8 BOM（`ef bb bf`），被 `test_discuss_chat_frontend.py:96` 锁定！
  - `// 旅行规划卡：` 至 `          if (data.done)` 区间被 `test_claude_agent_frontend.py:117` 与 `test_discuss_chat_frontend.py:113` 用 SHA-256（`e0718e4916e73ad0b697656069e77abaff73b6473c6a5dbe0af97c892c42b0ce`）锁定！
  - `} catch (err) {` 至 `} finally {` 区间（位于 `let generatingImage =` 之后）被 `test_claude_agent_r1_frontend.py:137` 用 SHA-256（`ea57ba31491623f9fe06288a0d83553db7c8ca6fa925b0a4e1de2b295e7a70cf`）锁定！
  - `songCardCompact={projectId => lastSongCardMessageId.get(projectId) !== msg.id}` 被 `test_song_frontend.py:65` 逐字锁定！
  - `onOpenDiscuss={openDiscussAt}` 被 `test_discuss_chat_frontend.py:363` 锁定恰好出现一次！
  - L3 导入 `{ useState, useRef, useEffect, useCallback }`（未导入 `useMemo`）；L788–789 声明 `pendingMatches` / `cardPositions`；L924–964 每 8 秒轮询 `/match/pending`；L967–973 挂载时调 `navigator.mediaDevices.getUserMedia({ audio: true })`；L1860 `const selectedReferenceImagePaths = selectedReferenceImages.map(...)`；L2748 `onRetryImage={request => { void handleSend(request.prompt, request); }}`。
- `deploy/fiona-backup.sh`：
  - 第 118 行按 `fiona-db-*.sqlite3`、`fiona-uploads-*.tar.gz` 轮转，第 121 行按 `fiona-studio-*.tar.gz` 轮转；
  - `backend/tests/test_studio_backup.py` 会用 stub `tar` 读取最后一个参数判断 `[ "$archive_root" = studio ]` 来注入失败，因此新增 `songs` 打包**必须**不改变 `uploads` 和 `studio` 各自的 `tar ... -C "$media_stage" <name>` 调用形式与参数顺序！
- `CLAUDE.md`（当前 `69,219 B`）：
  - 7 个文档测试读取它，锁定 6 个小节：`## Claude 智能体模式`、`## 聊天模型调用生图工具`、`## 本机监控（2026-10-11）`、`## 讨论群（第一期）`、`## 讨论群界面（第二期）`（`<= 700` 字节）、`## 讨论群聊天互通（第三期）`（必须永远是最后一个 `## ` 二级标题！）。
  - 其余 12 个小节合计 `~56 KB`（仅 `## 短片工作室 WO1–WO3e` 就占 `22.7 KB`）。
  - 特别注意 `test_chat_image_tool_docs.py`、`test_claude_agent_docs.py`、`test_local_watch_docs.py`、`test_local_watch_capture_docs_r3.py`、`test_discuss_docs.py`、`test_discuss_chat_docs.py`、`test_discuss_frontend_guards.py`：禁止在 `CLAUDE.md` 写入本机绝对路径（如 `/Users/...`、`/home/...`），必须保留上述 6 个锁定小节的**原文**一字不动。
- `.github/workflows/quality.yml` L54：`run: python -m pytest -n auto -q`。

## 4. 任务清单（按并行代理分工）

### Agent A
1. **`backend/utils/media.py`**：
   - `_process_upload_off_loop` 的 `except asyncio.CancelledError:` 改为：
     ```python
     except asyncio.CancelledError:
         # Anyio cancellation keeps firing at every await unless shielded.
         # Keep waiting until the worker thread exits so callers never unlink
         # or close the event loop while the worker is still writing.
         while not worker.done():
             try:
                 with anyio.CancelScope(shield=True):
                     await asyncio.shield(worker)
             except asyncio.CancelledError:
                 continue
             except Exception:
                 break
         worker.add_done_callback(lambda _: (_unlink_upload(source), _unlink_upload(destination)))
         raise
     ```
   - `_save_uploaded_image` 将 `fname = f"{_uuid.uuid4().hex}.{ext}"` 改为 `fname = f"chat_{_uuid.uuid4().hex}.{ext}"`。
2. **`backend/main.py`**：
   - `_PRIVATE_CHAT_IMAGE_NAME = re.compile(r"(?:(?:generated|reference)_[0-9a-f]{32}\.png|chat_[0-9a-f]{32}\.(?:png|jpg|gif|webp))")`
   - `_PRIVATE_CHAT_PREFIXES = ("generated_", "reference_", "chat_", ".generated_", ".reference_", ".chat_")`
   - `_LEGACY_BARE_CHAT_IMAGE_NAME = re.compile(r"[0-9a-f]{32}\.(?:png|jpg|gif|webp)")`
   - 新增：
     ```python
     async def _is_referenced_in_any_message(image_path: str) -> bool:
         import database

         async with db_txn.connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
             return await database.message_references_image(db, image_path)
     ```
   - 在 `require_auth` 中、`upload_kind, upload_path = _classify_upload_route_path(path)` 之后、L341 `DEV_MODE=1` 回环放行判断之前：
     ```python
     private_chat_image = upload_kind == "private"
     if (
         not private_chat_image
         and upload_kind == "ordinary"
         and upload_path is not None
         and _LEGACY_BARE_CHAT_IMAGE_NAME.fullmatch(posixpath.basename(upload_path)) is not None
         and await _is_referenced_in_any_message(upload_path)
     ):
         private_chat_image = True
     rejected_upload = upload_kind == "rejected"
     if (upload_kind == "ordinary" and not private_chat_image
             and os.getenv("DEV_MODE", "0") == "1" and is_loopback_client(request)):
         request.scope[_UPLOADS_AUTH_SCOPE_KEY] = upload_path
         return await call_next(request)
     ```
   - 确保后续 `private_chat_image` 的归属校验（L394）、`Cache-Control: private, no-store`（L401–403）和下载头（L404–408）都复用该布尔变量，覆盖新 `chat_` 与存量被消息引用的裸 `<32hex>.<ext>`。
   - **重要**：`_classify_upload_route_path` 对未引用裸 `<32hex>.png` 仍返回 `("ordinary", canonical)`；对 `CHAT_<32hex>.png`、`.chat_tmp`、`chat_invalid.png`、`chat_<32hex>.svg` 等一律返回 `("rejected", None)`。
3. **`backend/tests/test_local_watch_capture_frontend_r4.py`**：
   - 在 L58 下方补充：`effect = re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", effect)`。
4. **`backend/tests/test_qwen_asr.py`**：
   - 给 `test_qwen_asr_rejects_invalid_input_without_calling_sdk` 的 `@pytest.mark.parametrize` 补 `ids=["empty", "missing-key", "over-base64-limit", "over-10mb-limit"]`。不改输入或断言。
5. **`backend/tests/conftest.py`**：
   - 在 `FIONA_STUDIO_DIR` 旁增加：
     ```python
     os.environ["FIONA_SONG_DIR"] = str(_isolated_root / "songs")
     (_isolated_root / "songs").mkdir()
     ```

### Agent B
6. **`frontend/app/login/page.tsx`**：L246 `<b className="readout">200</b>` → `<span className="readout">200</span>`。
7. **`desktop/dist/style.css`**：L22 `font-weight: 600;` → `font-weight: 400;`。
8. **`frontend/app/globals.css`**：
   - 删除 L2 `@import "tw-animate-css";`；
   - 在 `@layer base` 内加入 `b, strong { font-weight: 400; }`。
9. **`frontend/components/MessageText.tsx`**：
   - `import { Fragment, useMemo, type JSX } from "react";`
   - L182 改为 `const blocks = useMemo(() => parseMessageMarkdown(text, { typing }), [text, typing]);`（必须保留逐字子串 `parseMessageMarkdown(text, { typing })`）。
10. **`frontend/components/ChatBubble.tsx`**：
    - 编写 `function collectSongProjectIds(message: Message): string[]`，从 `message.cardData` 与 `message.cards` 中收集 `card?.subtype === "song_project" && card.project_id` 的去重 ID 列表。
    - 编写 `function areChatBubblePropsEqual(prev: ChatBubbleProps, next: ChatBubbleProps): boolean`：
      - 逐项用 `Object.is` 比较 `message`、`agentName`、`speaking`、`speakDisabled`、`imageRetryDisabled`、`onDelete`、`onSpeak`、`onStopSpeak`、`onConfirmTts`、`onDeclineTts`、`onRetryImage`、`onEditImage`、`onCompose`、`onOpenNovel`、`onOpenDiscuss`、`selectedReferenceImagePaths`；
      - 对 `songCardCompact`：先比较 `prevIds` 与 `nextIds`（无写歌卡时直接忽略 `songCardCompact` 函数引用变化，返回 `true`）；有写歌卡时逐个比较 `Boolean(prev.songCardCompact?.(id)) === Boolean(next.songCardCompact?.(id))`。
    - L491 改为 `export default memo(ChatBubble, areChatBubblePropsEqual);`。
11. **`frontend/app/page.tsx`**（**务必用保留 UTF-8 BOM 的方式读写，修改完验证前 3 字节仍是 `efbbbf`！**）：
    - L3 补充 `useMemo`；
    - 删除 L924–964 无用的 8 秒 `/match/pending` 轮询 `useEffect`（如 `setPendingMatches`/`setCardPositions` 因此触发 unused warning，保留原 state 仅去掉未使用 setter 或确认 lint warning 总数 `<= 38`）；
    - 删除 L969–972 挂载时预申请麦克风的 `navigator.mediaDevices.getUserMedia({ audio: true })`（保留 `synthRef.current = window.speechSynthesis;`）；
    - 将 L1860 `selectedReferenceImagePaths` 用 `useMemo(() => selectedReferenceImages.map(image => image.source.image_path ?? \`local:${image.id}\`), [selectedReferenceImages]);` 包裹；
    - 为 `<ChatBubble onRetryImage=... />` 增加稳定回调：在 `handleSend` 定义之后用 `handleSendRef.current = handleSend;` + `const handleRetryImage = useCallback((request: ImageGenerationRetry) => { void handleSendRef.current(request.prompt, request); }, []);`，把 L2748 改为 `onRetryImage={handleRetryImage}`（保持 `songCardCompact={projectId => lastSongCardMessageId.get(projectId) !== msg.id}` 和 `onOpenDiscuss={openDiscussAt}` 原样不动！）。
12. **`frontend/package.json`**：移除 `dependencies` 中的 `@base-ui/react`、`class-variance-authority`、`tw-animate-css`。
13. 删除白名单中列出的 25 个零引用死文件（`Earth3D.tsx`、`NewsCardContent.tsx`、7 个 `components/ui/*`、16 个 `public/textures/*`）。

### Agent C
14. **`deploy/fiona-backup.sh`**：
    - 新增 `song_dir=${FIONA_SONG_DIR:-/var/lib/fiona/songs}`、`song_backup=$backup_dir/fiona-songs-$stamp.tar.gz`、`song_temp=$backup_dir/.fiona-songs-$stamp.tmp`、`song_tar_status=0`；
    - `cleanup` 同步删除 `$song_temp` 与未发布时的 `$song_backup`；
    - 所有 `sqlite3` 在线调用加上 `-cmd '.timeout 30000'`；
    - 参照 `studio_dir` 的隔离打包与失败降级模式新增 `if [ -d "$song_dir" ]; then ... ln -s "$song_dir" "$media_stage/songs" && COPYFILE_DISABLE=1 tar -czhf "$song_temp" --exclude='.*' --exclude='*.part' -C "$media_stage" songs ... fi`（保持 `uploads` 与 `studio` 各自的打包命令与参数顺序不变）；
    - 发布时（`case "$tar_status"` 的 `0`/`1` 分支）若 `[ -f "$song_temp" ]` 则 `chmod 600 "$song_temp"` 并 `mv "$song_temp" "$song_backup"`；
    - 轮转时若 `[ "$song_tar_status" -eq 0 ]` 则清理过期的 `fiona-songs-*.tar.gz`；
    - 末尾退出码检查加上 `|| [ "$song_tar_status" -ne 0 ]`。
15. **`.github/workflows/quality.yml`**：L54 `python -m pytest -n auto -q` → `python -m pytest -n auto --dist worksteal -q`。
16. **`scripts/start-solo.sh`**（`chmod +x`）：
    - POSIX `bash`（`set -euo pipefail`），通过脚本位置自动解析仓库根 `REPO_ROOT`；
    - 显式 `export` 全部个人创作开关（可用调用方环境变量覆盖）：
      - `DEV_MODE="${DEV_MODE:-1}"`
      - `FIONA_SOLO_USER="${FIONA_SOLO_USER:-tester}"`
      - `FIONA_BACKEND_PORT="${FIONA_BACKEND_PORT:-8010}"`
      - `FIONA_FRONTEND_PORT="${FIONA_FRONTEND_PORT:-3000}"`
      - `FIONA_DB_PATH="${FIONA_DB_PATH:-$REPO_ROOT/backend/local-avatar.db}"`
      - `FIONA_UPLOADS_DIR="${FIONA_UPLOADS_DIR:-$REPO_ROOT/backend/uploads/local-avatar}"`
      - `FIONA_CLAUDE_AGENT="${FIONA_CLAUDE_AGENT:-1}"`
      - `FIONA_CHAT_IMAGE_TOOL="${FIONA_CHAT_IMAGE_TOOL:-1}"`
      - `FIONA_LOCAL_WATCH="${FIONA_LOCAL_WATCH:-1}"`
      - `FIONA_NOVEL="${FIONA_NOVEL:-1}"`
      - `FIONA_NOVEL_USERS="${FIONA_NOVEL_USERS:-$FIONA_SOLO_USER}"`
      - `FIONA_NOVEL_CHAT="${FIONA_NOVEL_CHAT:-1}"`
      - `FIONA_NOVEL_CHAT_CREATE="${FIONA_NOVEL_CHAT_CREATE:-1}"`
      - `FIONA_NOVEL_CHAT_FEEDBACK="${FIONA_NOVEL_CHAT_FEEDBACK:-1}"`
      - `FIONA_STUDIO="${FIONA_STUDIO:-1}"`
      - `FIONA_STUDIO_OWNERS="${FIONA_STUDIO_OWNERS:-$FIONA_SOLO_USER}"`
      - `FIONA_STUDIO_REQUIRE_JWT="${FIONA_STUDIO_REQUIRE_JWT:-0}"`
      - `FIONA_DISCUSS="${FIONA_DISCUSS:-1}"`
      - `FIONA_DISCUSS_USERS="${FIONA_DISCUSS_USERS:-$FIONA_SOLO_USER}"`
      - `FIONA_DISCUSS_CHAT="${FIONA_DISCUSS_CHAT:-1}"`
      - `FIONA_DISCUSS_CHAT_CARDS="${FIONA_DISCUSS_CHAT_CARDS:-1}"`
      - `FIONA_SONG_AGENT="${FIONA_SONG_AGENT:-1}"`
      - `FIONA_SONG_USERS="${FIONA_SONG_USERS:-$FIONA_SOLO_USER}"`
      - `FIONA_BACKEND_ORIGIN="http://127.0.0.1:${FIONA_BACKEND_PORT}"`
    - 后端命令：`$PYTHON_BIN -m uvicorn main:app --host 127.0.0.1 --port "$FIONA_BACKEND_PORT"`（若 `backend/.env.local` 存在则加 `--env-file .env.local`；绝不读取或打印 `.env*` 内容）；`PYTHON_BIN` 优先 `$REPO_ROOT/backend/.venv/bin/python`，否则 `python3`。
    - 前端命令：`npm run dev -- -p "$FIONA_FRONTEND_PORT"`（工作目录 `$REPO_ROOT/frontend`）。
    - 支持 `--dry-run` / `--print-env`：只打印非敏感开关、路径、端口与将要执行的命令并 `exit 0`（绝不读取 `.env*`、不启动进程）；正常启动用 `trap cleanup EXIT INT TERM` 干净回收前后端子进程。
17. 删除 `backend/scripts/fix_matches.py`、`启动Chloe.bat`、`启动Chloe.ps1`。

### Agent D
18. **`CLAUDE.md`**：
    - **原字不动**保留以下 6 个受测试锁定的小节：
      1. `## Claude 智能体模式`
      2. `## 聊天模型调用生图工具`
      3. `## 本机监控（2026-10-11）`
      4. `## 讨论群（第一期）`
      5. `## 讨论群界面（第二期）`（`<= 700` 字节）
      6. `## 讨论群聊天互通（第三期）`（**必须保持为文件最后一个 `## ` 二级标题**）
    - 修正顶段：去掉「分身互聊尚未实现」等过期说法，说明分身互聊、小说工坊、讨论群、短片工作室（WO1–WO3e）、写歌智能体均已落地（个人一键启动：`scripts/start-solo.sh`）。
    - 精简其余未锁定小节为清晰的入口索引（指向 `docs/ARCHITECTURE.md`、`docs/DEPLOYMENT.md`、`PLAN.md`），去掉废弃 `React Three Fiber` 提及；确保全文不含任何本机绝对路径（如 `/Users/`），总大小 **`<= 30,000` 字节**。

### Agent E（待 A–D 全部完成后执行）
19. **`backend/tests/test_phase_a_foundation.py`**（新增，无外部依赖、离线隔离）：
    - `test_save_uploaded_image_uses_chat_prefix`：调用 `media._save_uploaded_image` 验证返回 `/uploads/chat_<32hex>.png`；
    - `test_new_chat_image_ownership_and_variants`：`chat_<32hex>.png` 被属主消息引用时，属主 `200` + `Cache-Control: private, no-store`，他号 `404` + `no-store`，匿名（`DEV_MODE=0` 与 `DEV_MODE=1`）`401`；`CHAT_<32hex>.png`、`.chat_tmp`、`chat_short.png` 均 `404` + `no-store`；
    - `test_legacy_bare_hex_chat_image_enforces_ownership_when_referenced`：存量裸 `<32hex>.png` 写入 `OWNER` 消息后，即使 `DEV_MODE=1` 回环下：属主 `200` + `no-store`，他号 `404` + `no-store`，匿名 `401`；未被引用的另一张裸 `<32hex>.png` 在 `DEV_MODE=1` 下维持普通文件兼容；
    - `test_double_cancel_upload_waits_for_worker_and_cleans_temps`：连跑 5 次双次 `task.cancel()`，断言 worker 已完成且上传目录为空（无残留 `.upload_*`）；
    - `test_local_watch_r4_effect_is_plain_js_without_ts_generics`：直接检查 `LocalWatchSection.tsx` 抽取出的 `effect` 在按 `test_local_watch_capture_frontend_r4.py` 同款规则剥离后不含 `localWatchRequest<` 且可通过 `node --no-experimental-strip-types -e` 纯 JS 语法解析（若本机有 `node`）；
    - `test_backup_script_includes_songs_and_timeout`：离线验证 `deploy/fiona-backup.sh` 含 `.timeout`；在临时目录同时建 `uploads`/`studio`/`songs` 时生成 `0600` 权限 `fiona-songs-*.tar.gz` 并排除 `.*` 与 `*.part`；无 `FIONA_SONG_DIR` 时仍 `rc=0` 优雅跳过；
    - `test_start_solo_dry_run_exposes_all_switches_without_secrets`：运行 `bash scripts/start-solo.sh --dry-run`，断言 `rc=0`、输出包含全部 7 个创作开关与默认端口 `8010`/`3000`，且不含 `API_KEY=` 或 `SECRET=`；
    - `test_no_bold_guardrails_and_claude_md_size`：断言 `frontend/app/login/page.tsx` 不含 `<b`，`desktop/dist/style.css` 不含 `font-weight: 600`/`700`/`bold`，`frontend/app/globals.css` 含 `b, strong` 与 `font-weight: 400`，且 `CLAUDE.md` UTF-8 字节数 `<= 30000`。
20. **`docs/tasks/2026-12-22-phase-a-foundation/03-report.md`**（新增）：完整包含并行代理拆分表、修改/新增/删除文件列表、实现摘要、与任务逐项对应、测试与检查输出摘要、未完成项（如 `package-lock.json` 同步、独立复核、合并推送均由主控处理）。

## 5. 并行派发与执行纪律

- 请使用 **`workflow` 并行拆分 Agents A、B、C、D**（四个子代理的文件列表严格互不重叠），全部完成后再派 **Agent E** 编写 `test_phase_a_foundation.py`、跑验证命令并写入 `03-report.md`。
- 跑后端测试一律使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest`（不要用系统 python 或 `uv`）。
- **禁止**执行 `git commit`、`git push`、`git checkout`、`npm install`（联网）、读取 `.env`/`.env.local` 或修改白名单外文件。
- 实测事实优先于规格断言；发现规格矛盾或无法实现时立即停下说明，不要猜改。

## 6. 验收标准（执行者跑完后报告）

1. 相关测试全部通过：`test_phase_a_foundation.py`、`test_uploads_security_hardening.py`、`test_upload_metadata.py`、`test_local_watch_capture_frontend_r4.py`、`test_qwen_asr.py`、`test_studio_backup.py`、`test_migrate_and_backup.py`、全部 7 个 `CLAUDE.md` 文档测试、`test_claude_agent_frontend.py`、`test_claude_agent_r1_frontend.py`、`test_discuss_chat_frontend.py`、`test_song_frontend.py`、`test_ui_polish_markdown.py`、`test_component_language.py`、`test_empty_states_match_profile.py` 均为 `0 failed`、`0 skipped`（Node 可用环境下）。
2. `frontend/app/page.tsx` 前 3 字节为 `efbbbf`；`node desktop/scripts/check-dist-assets.mjs` 通过。
3. `git status --porcelain` 仅含上述白名单文件，无其他改动。
4. `CLAUDE.md` 字节数 `<= 30,000`，`scripts/start-solo.sh` 具备可执行权限。
