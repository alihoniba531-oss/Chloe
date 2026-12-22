# 04 独立复核报告：Chloe / Fiona 抓手 A（地基清障 + 安全隔离 + 体验减脂 + 一键自用启动，含 R1 返修）

- **最终结论**：`FAIL`（存在 **2 项必须修复项**：1 项必红变异测试 `M3` 假绿未拦截、1 项存量裸 `<32hex>.<ext>` 私聊图在 macOS 大小写不敏感文件系统下的大小写变体鉴权绕过）
- **复核时间**：本机美东时间 `2026-12-22 13:50:44 EST (UTC-0500)` / 北京时间 `2026-12-23 02:50:44 CST (UTC+0800)`
- **复核目录**：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-a-review`
- **基线提交**：`151e306f07e86c81522716c996ab2be345a31994`
- **变更快照**：`.cache/review/diff.patch`（SHA-256：`e24f3a03ce0398aff4a0c980ecd2f00e12bca8ffe05ab2f4bc72dd34173af1d9`）
- **复核纪律核验**：全程只读使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`；未运行 `uv`、`git commit`、`git push`；未读取任何真实 `.env` / `.env.local`；未触碰主仓库或实现工作树；复核副本除新增本报告 `04-review.md` 外未改动任何业务代码或测试文件。

---

## 1. 快照一致性与文件白名单核验

1. **变更快照逐字节一致性（通过）**：
   - `.cache/review/diff.patch` 实测 SHA-256 为 `e24f3a03ce0398aff4a0c980ecd2f00e12bca8ffe05ab2f4bc72dd34173af1d9`，与预期值完全一致。
   - `git diff --binary 151e306f07e86c81522716c996ab2be345a31994` 实测 SHA-256 同为 `e24f3a03ce0398aff4a0c980ecd2f00e12bca8ffe05ab2f4bc72dd34173af1d9`，`cmp -s` 逐字节比对一致（`BYTE_EXACT_MATCH=YES`）。
2. **文件白名单与状态统计（通过）**：
   - `git status --porcelain --untracked-files=all`（排除 `.cache/review/diff.patch`）严格仅含 `02-spec.md` §2 白名单文件 + 主控沙箱外同步的 `frontend/package-lock.json`：
     - **删除（28）**：`backend/scripts/fix_matches.py`、`启动Chloe.bat`、`启动Chloe.ps1`、`frontend/components/Earth3D.tsx`、`frontend/components/NewsCardContent.tsx`、7 个 `frontend/components/ui/*.tsx`、16 个 `frontend/public/textures/*`。
     - **新增（3）**：`backend/tests/test_phase_a_foundation.py`、`docs/tasks/2026-12-22-phase-a-foundation/03-report.md`、`scripts/start-solo.sh`（权限 `0755`）。
     - **修改（16）**：`.github/workflows/quality.yml`、`CLAUDE.md`、`backend/main.py`、`backend/tests/conftest.py`、`backend/tests/test_local_watch_capture_frontend_r4.py`、`backend/tests/test_qwen_asr.py`、`backend/utils/media.py`、`deploy/fiona-backup.sh`、`desktop/dist/style.css`、`frontend/app/globals.css`、`frontend/app/login/page.tsx`、`frontend/app/page.tsx`、`frontend/components/ChatBubble.tsx`、`frontend/components/MessageText.tsx`、`frontend/package.json`、`frontend/package-lock.json`。
   - `frontend/package-lock.json` 审计：仅移除 `@base-ui/react`、`class-variance-authority`、`tw-animate-css` 及其无用传递依赖（`@floating-ui/*`、`reselect`、`@base-ui/utils` 等 11 项），无异常新增外部依赖包。

---

## 2. 关键代码与 R1 返修逐项审阅

### 2.1 `backend/main.py` 与 `backend/utils/media.py`
- **新私聊上传命名与前缀拒绝（通过）**：
  - `media._save_uploaded_image` 已改为生成 `chat_<32hex>.<ext>`（仅允许魔数嗅探出的 `png|jpg|gif|webp`），经 `.upload_*` 临时文件写入后 `os.replace` 原子落盘。
  - `main._PRIVATE_CHAT_IMAGE_NAME` 已纳入 `chat_[0-9a-f]{32}\.(?:png|jpg|gif|webp)`，`_PRIVATE_CHAT_PREFIXES` 已纳入 `"chat_"` 与 `".chat_"`。对于 `CHAT_<32hex>.png`、`.chat_tmp`、`chat_short.png`、`chat_<32hex>.svg` 等变体，`_classify_upload_route_path` 均返回 `("rejected", None)`，匿名返回 `401`、已登录用户返回 `404` + `Cache-Control: private, no-store`，不进入 `StaticFiles`。
- **上传双次取消等待循环（生产代码通过，但对应验收测试假绿，见 §5 必须修复项 1）**：
  - `media._process_upload_off_loop` 在 `except asyncio.CancelledError:` 中改为 `while not worker.done():` 循环套 `with anyio.CancelScope(shield=True): await asyncio.shield(worker)`，捕获重复 `CancelledError` 时 `continue` 直至工作线程退出，再注册 `worker.add_done_callback` 清理 `source`/`destination` 并重新抛出 `CancelledError`，实现逻辑正确。
- **存量被 `messages` 引用的裸 `<32hex>.<ext>` 保护（规范小写路径通过，但大小写变体在 macOS 下存在鉴权绕过，见 §5 必须修复项 2）**：
  - 对规范小写请求 `/uploads/<32小写hex>.<小写ext>`：在 `DEV_MODE=1` 回环普通文件放行前检查 `_LEGACY_BARE_CHAT_IMAGE_NAME.fullmatch(...)` 与 `await _is_referenced_in_any_message(upload_path)`，命中时置 `private_chat_image = True`，确保属主 `200` + `Cache-Control: private, no-store`、他人 `404` + `private, no-store`、匿名 `401`；未被 `messages` 引用的裸 `<32hex>.png` 保持普通文件兼容。
  - **漏洞缺陷**：裸 `<32hex>.<ext>` 没有前缀，当请求路径改为大写十六进制或大写扩展名（如 `/uploads/C3C3...C3.png` 或 `/uploads/c3c3...c3.PNG`）时，既不命中 `_PRIVATE_CHAT_PREFIXES` 拒绝分支，也不命中仅限小写的 `_LEGACY_BARE_CHAT_IMAGE_NAME`，落入 `ordinary` 分支；在 macOS 默认大小写不敏感 APFS 文件系统上，`StaticFiles` 直接打开磁盘上的小写私聊原图并以 `200 OK` 返回（`DEV_MODE=1` 回环下匿名与他人均直接可读；`DEV_MODE=0` 下其他已登录用户也可越权读取，且无 `Cache-Control: private, no-store`）。详见 §5 必须修复项 2。

### 2.2 `test_local_watch_capture_frontend_r4.py`、`test_qwen_asr.py`、`conftest.py`
- **最小外科修改核验（通过）**：
  - `test_local_watch_capture_frontend_r4.py`：仅新增 1 行 `effect = re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", effect)`，未改动任何测试场景输入或断言，在 `NODE_OPTIONS=--no-experimental-strip-types` 下全部通过。
  - `test_qwen_asr.py`：仅在 `test_qwen_asr_rejects_invalid_input_without_calling_sdk` 的 `@pytest.mark.parametrize` 补充 `ids=["empty", "missing-key", "over-base64-limit", "over-10mb-limit"]`，10 MB 测试输入与断言原封未动；单跑后 `.pytest_cache/v/cache/nodeids` 从 92 MB 降至 **1,581 B**（`< 10 KB`）。
  - `conftest.py`：仅补充 `os.environ["FIONA_SONG_DIR"] = str(_isolated_root / "songs")` 及目录创建，完全隔离写歌测试产物。

### 2.3 `frontend/app/page.tsx`、`ChatBubble.tsx`、`MessageText.tsx`（含 R1 返修）
- **锁定块与契约守护核验（通过）**：
  - `frontend/app/page.tsx` 前 3 字节为 `efbbbf`（UTF-8 BOM 完整保留）。
  - 两处受测试 SHA-256 锁定的流式与异常处理代码段分字未动（`test_claude_agent_frontend.py`、`test_claude_agent_r1_frontend.py`、`test_discuss_chat_frontend.py` 全部通过）。
  - `openNovelAt`（3 处）、`openDiscussAt`（2 处）、`onOpenDiscuss={openDiscussAt}`（1 处）、`songCardCompact={projectId => lastSongCardMessageId.get(projectId) !== msg.id}`（1 处）逐字保留。
  - 无用的 8 秒 `/match/pending` 轮询与挂载时 `navigator.mediaDevices.getUserMedia({ audio: true })` 已删除，`synthRef.current = window.speechSynthesis` 保留。
- **R1 返修缓存与 `areChatBubblePropsEqual` 状态更新完整性核验（通过）**：
  - `page.tsx` 提取模块级常量 `EMPTY_REFERENCE_IMAGES = []`，配合 `selectedReferenceImages = useMemo(...)` 与 `selectedReferenceImagePaths = useMemo(...)`，彻底消除了无参考图时每次按键生成新空数组引用导致全量气泡重渲染的问题。
  - `handleSelectReferenceImage` 与 `handleRetryImage` 均改为 `useCallback(..., [])` 稳定引用，并通过 `useEffect` 同步 `handleSelectReferenceImageRef` / `handleSendRef`（`handleSendRef` 类型已同步扩展支持 `imageRetry?: ImageGenerationRetry`），既保证回调引用跨渲染恒定，又不会读到过期闭包。
  - `ChatBubble.tsx` 中 `areChatBubblePropsEqual` 逐项核对：
    1. 首行即检查 `!Object.is(prev.message, next.message)`，因此任何消息正文流式增长、生图状态变更、卡片新增或卡片子类型切换（写歌卡 / 小说卡 / 讨论群卡）都会因为 `message` 对象引用更新而第一时间重渲染，绝不漏更新。
    2. 当 `prev.message` 或 `next.message` 含 `novel_draft` / `novel_feedback` 时比对 `Object.is(prev.onOpenNovel, next.onOpenNovel)`；含 `discuss_task` / `discuss_note` 时比对 `Object.is(prev.onOpenDiscuss, next.onOpenDiscuss)`。这既防止了 `discussAllowed` 等异步权限状态就绪后讨论群/小说卡片持有旧 `openDiscussAt`/`openNovelAt` 闭包，又使所有普通文字/图片/天气/搜索/工作室/写歌气泡免受 `openNovelAt`/`openDiscussAt` 内联函数引用变化影响。
    3. 对写歌卡提取去重项目 ID 列表 `collectSongProjectIds`，由于 `page.tsx` 中 `lastSongCardMessageIds(messages)` 每次渲染均构造全新不可变 `Map`，当后续新增（或删除）同 `project_id` 的写歌卡时，旧气泡的 `Boolean(prev.songCardCompact?.(id))` 与 `Boolean(next.songCardCompact?.(id))` 必然不等并返回 `false` 触发折叠/展开切换；而在普通输入框打字时两者相等返回 `true`，不产生重渲染。
- **`MessageText.tsx`（通过）**：
  - `const blocks = useMemo(() => parseMessageMarkdown(text, { typing }), [text, typing]);` 缓存解析结果，同时完整保留契约测试要求的逐字子串 `"parseMessageMarkdown(text, { typing })"`。

### 2.4 `deploy/fiona-backup.sh`、`scripts/start-solo.sh`、`.github/workflows/quality.yml`
- **`deploy/fiona-backup.sh`（通过）**：
  - 全部 3 处 `sqlite3` 调用均已加上 `-cmd '.timeout 30000'`。
  - `songs` 打包采用与 `studio` 一致的子 shell + 软链 staging + `COPYFILE_DISABLE=1 tar -czhf "$song_temp" --exclude='.*' --exclude='*.part' -C "$media_stage" songs`，未改动 `uploads` 与 `studio` 原有 `tar` 参数顺序（`test_studio_backup.py` 4 组失败注入用例全部通过）。
  - 发布前执行 `chmod 600`；仅在 `song_tar_status -eq 0` 时轮转历史 `fiona-songs-*.tar.gz`；失败时保留旧 `songs` 备份并以退出码 `1` 告警结束；`FIONA_SONG_DIR` 不存在时优雅跳过。
- **`scripts/start-solo.sh`（通过）**：
  - 具备 `0755` 可执行权限，`set -euo pipefail`，从任意工作目录调用均可正确定位 `REPO_ROOT`。
  - 完整导出 Claude 智能体、聊天生图工具、本机监控、小说工坊、短片工作室、讨论群、写歌智能体等全部个人开关与默认端口（`8010` / `3000`）。
  - 仅通过 `[ -f "$REPO_ROOT/backend/.env.local" ]` 判断是否向 `uvicorn` 追加 `--env-file .env.local`，全程不读取、不打印任何 `.env*` 内容；`--dry-run` / `--print-env` 安全输出非敏感执行计划后退出 `0`。
- **`.github/workflows/quality.yml`（通过）**：
  - 后端测试命令已改为 `python -m pytest -n auto --dist worksteal -q`。

### 2.5 `CLAUDE.md` 与前端零加粗护栏
- **`CLAUDE.md`（通过）**：
  - 总字节数 `27,625` B（`<= 30,000` B，UTF-8 解码正常）。
  - 与基线 `151e306f07e86c81522716c996ab2be345a31994:CLAUDE.md` 逐节逐字节比对：6 个受锁小节（`## Claude 智能体模式`、`## 聊天模型调用生图工具`、`## 本机监控（2026-10-11）`、`## 讨论群（第一期）`、`## 讨论群界面（第二期）` [425 B `<= 700` B]、`## 讨论群聊天互通（第三期）`）全部 `exact=True` 一字未改。
  - `## 讨论群聊天互通（第三期）` 保持为全文最后一个 `## ` 二级标题；全文无任何 `/Users/`、`/home/` 等本机绝对路径，无废弃 `React Three Fiber` 表述。
- **零加粗修复与护栏（通过）**：
  - `frontend/app/login/page.tsx:246` `<b className="readout">200</b>` 已改为 `<span className="readout">200</span>`。
  - `desktop/dist/style.css:22` `#err h2` 的 `font-weight: 600` 已改为 `font-weight: 400`。
  - `frontend/app/globals.css` 已移除零引用的 `@import "tw-animate-css";`，并在 `@layer base` 增加 `b, strong { font-weight: 400; }`；全仓扫描 `frontend/app`、`frontend/components`、`desktop/dist` 确认零 `font-semibold`/`font-bold` 类名与零 `font-weight >= 600` 样式。

### 2.6 `backend/tests/test_phase_a_foundation.py` 断言质量审查
- 9 个测试用例（8 个测试函数，其中 `test_new_chat_image_ownership_and_variants` 含 `DEV_MODE=0/1` 两组参数）均实际执行且 `0 skipped`。
- **发现 1 处假绿缺陷**：`test_double_cancel_upload_waits_for_worker_and_cleans_temps` 在第二次 `task.cancel()` 后、尚未 `await task` 让事件循环推进取消逻辑前就立即调用了 `release.set()`，并在 `await task` 后额外执行了两次 `await asyncio.sleep(0)`，导致回退 `media.py` 循环修复（变异 `M3`）后测试依然通过（详见 §4 与 §5 必须修复项 1）。

---

## 3. 独立实测输出摘要

| 检查项 | 执行命令 / 方式 | 实测结果 |
| --- | --- | --- |
| 后端核心与受影响测试集（23 个测试文件） | `Fiona/backend/.venv/bin/python -m pytest -q`（含 `test_phase_a_foundation.py`、`test_uploads_security_hardening.py`、`test_upload_metadata.py`、`test_local_watch_capture_frontend_r4.py`、`test_qwen_asr.py`、`test_studio_backup.py`、`test_migrate_and_backup.py`、7 个 `CLAUDE.md` 文档测试、`test_claude_agent_frontend.py`、`test_claude_agent_r1_frontend.py`、`test_discuss_chat_frontend.py`、`test_desk_contract_frontend.py`、`test_novel_chat_create_frontend.py`、`test_song_frontend.py`、`test_ui_polish_markdown.py`、`test_component_language.py`、`test_empty_states_match_profile.py`） | **`450 passed, 0 failed, 0 skipped`**（17.81s） |
| Node 20 纯 JS 语法兼容验证 | `NODE_OPTIONS=--no-experimental-strip-types Fiona/backend/.venv/bin/python -m pytest -q tests/test_local_watch_capture_frontend_r4.py tests/test_phase_a_foundation.py` | **`28 passed, 0 failed, 0 skipped`**（1.94s） |
| `test_qwen_asr.py` 单跑与 `nodeids` 体积 | `Fiona/backend/.venv/bin/python -m pytest --cache-clear -q tests/test_qwen_asr.py` + `wc -c .pytest_cache/v/cache/nodeids` | **`17 passed, 0 failed, 0 skipped`**；`nodeids` 大小 **`1,581 B`**（`< 10 KB`） |
| 后端字节码编译检查 | `Fiona/backend/.venv/bin/python -m compileall -q backend` | **`rc=0`**（无输出、零错误） |
| 前端 ESLint 检查 | `cd frontend && npm run lint -- --max-warnings=38` | **`0 errors, 25 warnings`**（`<= 25`） |
| 前端 TypeScript 类型检查 | `cd frontend && npx tsc --noEmit` | **`rc=0`**（0 errors） |
| 前端生产构建 | `cd frontend && npm run build` | **通过**（Next.js 16.5.3 Turbopack，静态页面 `20/20` 全部生成） |
| 前端生产依赖安全审计 | `cd frontend && npm audit --audit-level=high --omit=dev` | **`found 0 vulnerabilities`** |
| 桌面静态产物检查 | `node desktop/scripts/check-dist-assets.mjs` | **`PASS ./style.css`、`PASS ./main.js`、`rc=0`** |

---

## 4. 隔离临时副本变异测试表（`M1`–`M5`）

全部变异测试均在 `mktemp -d` 创建、经 `cp -cR` 克隆的临时目录内独立执行，并在脚本退出时由 `trap 'rm -rf "$TMP_ROOT"' EXIT` 完全销毁，复核工作树零污染。

| 编号 | 变异目标与操作 | 触发测试 | 预期结果 | 实测结果 | 判定 |
| --- | --- | --- | --- | --- | --- |
| `M1` | `backend/main.py`：移除 `_PRIVATE_CHAT_IMAGE_NAME` 中的 `chat_` 正则分支 | `test_phase_a_foundation.py -k new_chat_image` | 必红（失败） | **`2 failed`（`rc=1`）**：`DEV_MODE=0/1` 下 `owner.status_code` 为 `404 != 200`（被 `_PRIVATE_CHAT_PREFIXES` 兜底拒访） | 符合预期（已拦截） |
| `M2` | `backend/main.py`：将 `and await _is_referenced_in_any_message(upload_path)` 改为 `and False` | `test_phase_a_foundation.py -k legacy_bare_hex` | 必红（失败） | **`1 failed`（`rc=1`）**：`owner.headers.get("cache-control")` 为 `None != 'private, no-store'` | 符合预期（已拦截） |
| `M3` | `backend/utils/media.py`：将 `_process_upload_off_loop` 还原为无 `while` 循环的单次 `CancelScope(shield=True)` 等待 | `test_phase_a_foundation.py -k double_cancel`（并附测 `test_upload_metadata.py -k cancelled_upload_waits_for_worker`） | **必红（失败）** | **`1 passed`（`rc=0`，未变红！）**（两套测试均 `1 passed`） | **不通过（假绿漏检）** |
| `M4` | `frontend/app/login/page.tsx`：将 `<span className="readout">200</span>` 改回 `<b className="readout">200</b>` | `test_phase_a_foundation.py -k no_bold` | 必红（失败） | **`1 failed`（`rc=1`）**：`re.search(r"<b(?=[\s/>])", login)` 命中 `<b` 断言失败 | 符合预期（已拦截） |
| `M5` | `deploy/fiona-backup.sh`：将 `if [ -d "$song_dir" ]; then` 改为 `if false; then` | `test_phase_a_foundation.py -k backup_script` | 必红（失败） | **`1 failed`（`rc=1`）**：`len(song_archives)` 为 `0 != 1` | 符合预期（已拦截） |

---

## 5. 必须修复项（共 2 项，均位于既有白名单文件内）

### 必须修复项 1：消除 `test_double_cancel_upload_waits_for_worker_and_cleans_temps` 的时序假绿，确保变异 `M3` 100% 必红
- **涉及文件**：`backend/tests/test_phase_a_foundation.py`（L195–241）
- **根因分析**：
  1. 当前测试在第二次 `task.cancel()`（L228）之后、尚未通过 `await` 让事件循环恢复 `task` 处理第二次取消前，立刻在 L229 同步调用了 `release.set()`。后台工作线程 `slow` 立即被唤醒并在极短时间内完成写入与 `finished.set()`，导致即使在 `M3`（无 `while not worker.done():` 循环、`task` 在第二次取消时提前退出）下，`assert finished.is_set()` 依然因多核线程调度抢先完成而侥幸为真。
  2. 同时 L234–235 在 `await task` 之后额外执行了两次 `await asyncio.sleep(0)`，人为延长了事件循环寿命，替提前退出的 `_save_plaza_upload` 兜底运行了 `worker.add_done_callback` 清理临时文件，掩盖了事件循环关闭前残留 `.upload_*` 的故障。
- **修复要求**：
  1. 在第二次 `task.cancel()` 之后、**`release.set()` 之前**，先让出事件循环多个 tick（例如连续 `await asyncio.sleep(0)` 或 `await asyncio.sleep(0.02)`），直接断言 **`assert not task.done()`** 与 **`assert not finished.is_set()`**。在无 `while` 循环的 `M3` 下，第二次 `task.cancel()` 会使 `task` 立即以 `CancelledError` 结束，`assert not task.done()` 将 **100% 确定性失败**，彻底摆脱对 CPU 负载和线程调度竞态的依赖。
  2. 断言 `not task.done()` 通过后，再调用 `release.set()`（可在 `slow()` 的 `release.wait(5)` 返回后保留短暂写入耗时后再 `Path(argv[-1]).write_bytes(b"finished")`），随后 `with pytest.raises(asyncio.CancelledError): await task`，并去掉 `await task` 之后人为垫底的 `await asyncio.sleep(0)`，直接验证 `assert finished.is_set()` 且退出 `asyncio.run(scenario())` 后 `uploads` 目录无任何 `.upload_*` 残留。

### 必须修复项 2：堵住存量裸 `<32hex>.<ext>` 私聊图在大小写不敏感文件系统（macOS APFS）上的大小写变体鉴权绕过
- **涉及文件**：`backend/main.py`（L253、L351–364）与 `backend/tests/test_phase_a_foundation.py`（L151–193）
- **实测复现证据**：
  在隔离临时环境中写入属主 `owner_u` 消息引用的存量私聊图 `/uploads/c3c3...c3.png` 后，请求大写十六进制 `/uploads/C3C3...C3.png` 或大写扩展名 `/uploads/c3c3...c3.PNG`，实测结果如下：
  ```text
  DEV_MODE=0 c3c3...c3.png: anon=401(leak=False) other=404(leak=False,cc=private, no-store) owner=200(cc=private, no-store)
  DEV_MODE=0 C3C3...C3.png: anon=401(leak=False) other=200(leak=True,cc=None)               owner=200(cc=None)
  DEV_MODE=0 c3c3...c3.PNG: anon=401(leak=False) other=200(leak=True,cc=None)               owner=200(cc=None)
  DEV_MODE=1 c3c3...c3.png: anon=401(leak=False) other=404(leak=False,cc=private, no-store) owner=200(cc=private, no-store)
  DEV_MODE=1 C3C3...C3.png: anon=200(leak=True)  other=200(leak=True,cc=None)               owner=200(cc=None)
  DEV_MODE=1 c3c3...c3.PNG: anon=200(leak=True)  other=200(leak=True,cc=None)               owner=200(cc=None)
  ```
- **根因分析**：
  `generated_`、`reference_`、`chat_` 的大小写变体之所以在 macOS 下安全（见 `test_uploads_security_hardening.py::test_case_variant_private_names_are_denied_everywhere`），是因为 `name.casefold().startswith(_PRIVATE_CHAT_PREFIXES)` 将一切非精确小写的带前缀变体归为 `"rejected"`。而本机磁盘上的 475 张存量裸 `<32hex>.png` 私聊图没有前缀，且 `_LEGACY_BARE_CHAT_IMAGE_NAME` 仅匹配小写 `[0-9a-f]` 与小写扩展名；一旦 URL 中任意十六进制字符或扩展名改为大写，`private_chat_image` 仍为 `False`，在 `DEV_MODE=1`（`scripts/start-solo.sh` 默认模式）回环下匿名直接返回 `200` 原图字节，在 `DEV_MODE=0` 下其他登录账号 `other_u` 也能以 `200` 越权读取原图且缺失 `Cache-Control: private, no-store`。
- **修复要求**：
  1. 在 `backend/main.py` 中对裸 `<32hex>.<ext>` 采用大小写不敏感匹配（如 `re.compile(r"[0-9a-f]{32}\.(?:png|jpg|gif|webp)", re.IGNORECASE)`），取 `basename = posixpath.basename(upload_path)` 并以规范小写路径 `canonical_lower = f"/uploads/{basename.lower()}"` 查询 `await _is_referenced_in_any_message(canonical_lower)`：
     - 若被任意 `messages` 引用且 `basename != basename.lower()`（非规范大小写变体）：将 `rejected_upload = True`（并确保 `DEV_MODE=1` 回环放行条件包含 `not rejected_upload`），使匿名请求返回 `401`、任何已登录用户（含属主与他人）返回 `404` + `Cache-Control: private, no-store`，与 `test_uploads_security_hardening.py` 的大小写变体拒绝契约保持完全一致；
     - 若被任意 `messages` 引用且 `basename == basename.lower()`：置 `private_chat_image = True`；
     - 若未被任何 `messages` 引用：维持 `ordinary` 普通文件兼容，不影响 `test_uploads_security_hardening.py` 中的 `PLAIN_NAME`。
  2. 在 `backend/tests/test_phase_a_foundation.py::test_legacy_bare_hex_chat_image_enforces_ownership_when_referenced` 中补充对 `DEV_MODE="0"` 与 `DEV_MODE="1"` 下大写 hex / 大写扩展名变体（如 `C3...C3.png`、`c3...c3.PNG`）的断言，确认匿名 `401`、属主与他人均为 `404` + `Cache-Control: private, no-store` 且响应体不含私聊图字节。

---

## 6. 可优化建议（非阻塞）

1. **`test_local_watch_r4_effect_is_plain_js_without_ts_generics` 直接联动 `r4` 测试文件**：
   当前 `test_phase_a_foundation.py` 在自身内部复制了一遍 `re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", effect)` 再调 `node --no-experimental-strip-types`。建议同时断言或直接调用 `test_local_watch_capture_frontend_r4.settings_runner`（在 `NODE_OPTIONS=--no-experimental-strip-types` 子进程或直接导入下），防止未来误删 `test_local_watch_capture_frontend_r4.py` 中的泛型剥离行时 `test_phase_a_foundation.py` 自身无法感知。
2. **`scripts/start-solo.sh` 子进程异常退出码透传**：
   `scripts/start-solo.sh` 末尾 `while kill -0 "$BACKEND_PID" ... && kill -0 "$FRONTEND_PID" ...` 在任一子进程启动失败（如端口已被占用）退出后，循环正常结束并以退出码 `0` 退出。建议在循环结束后对已退出的子进程执行 `wait "$pid"` 并透传非零退出码，便于调用方识别启动异常。
3. **同步更新 `03-report.md` 的 R1 / R2 状态记录**：
   当前 `03-report.md` 仍停留在 R1 返修与锁文件同步之前的快照（记录为 15 个修改文件、`package-lock.json` 未同步、`npm run build` 未执行、26 条 lint warnings，且未记载 `ChatBubble.tsx` / `page.tsx` 的 R1 返修细节）。建议在完成上述 2 项修复时同步更新 `03-report.md`，使交付档案与最终工作树完全对齐。
4. **`deploy/fiona-backup.sh` 补充 `songs` 打包失败降级单测**：
   `test_phase_a_foundation.py` 已覆盖 `songs` 正常打包、`0600` 权限、点文件/`*.part` 排除与目录缺失跳过；可参照 `test_studio_backup.py` 补一个 stub `tar` 对 `songs` 返回非零退出码的断言，验证旧 `fiona-songs-*.tar.gz` 保留且脚本总退出码为 `1`。
