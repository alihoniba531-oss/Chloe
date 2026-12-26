# Chloe 体检修复 Batch 1（CI / 安全 / 稳定性）规格

## 1. 产品目标与背景
修复 Chloe（基准提交 `e83b4c0`，当前分支 `fix/audit-batch1-ci-security-stability`）体检报告中验证属实的首批 CI 阻塞与 P1 安全/稳定性缺陷：
1. 前端 ESLint CI 阻塞（`新增-1`）：`CommandPalette.tsx` 的 `react-hooks/set-state-in-effect` 报错。
2. 媒体转码安全与配额前置防护（`B1-01`）：`voice.py` / `media.py` / `rate_limit.py` 的 ffmpeg 协议白名单、已知容器正向 demuxer 锁定、非媒体清单/URI 拒绝、转码前非消耗性日额度预检。
3. 老库迁移失败静默吞错（`B2-02`）：`database.py` 的 `_safe_migrate` 非幂等异常必须回滚并向上抛出（fail-fast）。
4. 小说 Runner 取消竞态与重入锁（`B2-05` + `新增-3`）：`novel/runner.py` 的 `run_token` 取消安全认领与补偿释放、任务级可重入 `_operation_lock`、`cancel_novel` 串行化并按 `AND run_token=?` 条件清理。

### 明确排除项（Out of Scope，禁止改动）
- **`Pillow CVE-2026-137940`（`GHSA-rr9w-vmjp-9cg9`）**：2026-12-26 实测 PyPI 最新版本仍为 `13.0.0`，`pip_audit` 返回 `"fix_versions": []`；全库检索（排除 `.venv`、`__pycache__`、`tests`）确认 `ImageMath` / `tiff` / `TIFF` / `.tif` 零使用。本批**不修改** `backend/requirements.txt`、`backend/requirements.lock` 与 `.github/workflows/quality.yml`（不静默放宽 CI 漏洞门禁，留待用户拍板是否等待官方 `13.1.0` 或临时 ignore）。
- 不修改其他未列入白名单的文件；不修改 `test_novel_v2_runner.py::test_25_chapter_paid_fake_acceptance` 等任何既有基线测试。

## 2. 技术约束与硬规矩
1. **文件白名单（仅允许修改/新增以下 7 个文件）**：
   - 修改：`frontend/components/CommandPalette.tsx`
   - 修改：`backend/rate_limit.py`
   - 修改：`backend/routers/voice.py`
   - 修改：`backend/utils/media.py`
   - 修改：`backend/database.py`
   - 修改：`backend/novel/runner.py`
   - 新增：`backend/tests/test_audit_batch1_fixes.py`
2. **基线测试一字不许改**：不得修改任何既有测试文件的输入、断言、夹具或配置（包括 `test_daily_caps.py`、`test_qwen_asr.py`、`test_novel_v2_runner.py` 等）。所有新增测试一律写在 `backend/tests/test_audit_batch1_fixes.py`。
3. **测试隔离约束**：新增测试不得依赖 git 历史、不得读取仓库外文件、不得假定 `frontend/node_modules` 存在。
4. **UI 约束**：不得引入任何粗体字重（`font-weight >= 600`、`font-semibold`、`font-bold`）。
5. **停下来说明条件**：只有规格自相矛盾或无法实现时才停；你实测到的代码/运行事实优先于规格断言，不符就停下来说明；任何情况不得回滚已完成工作。
6. **最小改动原则**：沿用现有技术栈与代码风格，不做无关重构，不引入新依赖。

## 3. 并行拆分指令（必须严格遵守）
请主代理使用 **工作流（`workflow` 工具）并行**：在脚本里用 `parallel()` 同时运行 3 个按文件不重叠拆分的 agent，每个 agent 的任务说明必须自包含，并明确写明「不得调用 `subagent` / `subagent_fork` / `workflow`」：
- **Agent A**：仅修改 `frontend/components/CommandPalette.tsx`（Fix 1）。
- **Agent B**：仅修改 `backend/rate_limit.py`、`backend/routers/voice.py`、`backend/utils/media.py`（Fix 2）。
- **Agent C**：仅修改 `backend/database.py`、`backend/novel/runner.py`（Fix 3 & Fix 4）。

3 个并行 agent 全部完成后，主代理再核查白名单与接口契约，并编写新增测试文件 `backend/tests/test_audit_batch1_fixes.py`（也可单派 1 个 agent 写测试，但该 agent 只能写此新文件且同样禁止再派生）。主代理负责汇总、白名单检查、运行定向验证并输出报告。代理失败时先读结果再决定，不盲目重派。

最终报告开头必须列出**拆分表**（代理名 / 负责文件 / 状态），并按以下五项给出变更总结：
1. 修改/新增了哪些文件
2. 实现了哪些功能
3. 与任务清单（Fix 1~5）的逐项对应
4. 测试与校验结果
5. 未完成或需人工确认的地方

## 4. 逐项任务清单（自包含）

### Fix 1：`frontend/components/CommandPalette.tsx`（`新增-1` ESLint 报错）
- **现状**：`CommandPalette` 在 `useEffect` 内调用 `setQuery("")` 与 `setActiveIndex(0)`（约第 54–59 行），触发 `react-hooks/set-state-in-effect` ESLint 错误。
- **要求**：
  - 保持导出名 `CommandPalette`、props 接口 `CommandPaletteProps` 及所有导出类型 100% 不变。
  - 外层 `CommandPalette` 在 `!open` 时直接 `return null;`，否则渲染内部组件 `CommandPaletteDialog`（每次从 `false -> true` 重新挂载，天然以 `useState("")` 与 `useState(0)` 初始化）。
  - `CommandPaletteDialog` 的 `useEffect(() => { inputRef.current?.focus(); }, []);` 只做聚焦，绝不调用任何 `setState`。
  - 完整保留键盘导航、中文输入法组合态保护（`isComposing` / `keyCode === 229`）、ARIA 属性、文案及非粗体样式。

### Fix 2：`backend/rate_limit.py`、`backend/routers/voice.py`、`backend/utils/media.py`（`B1-01`）
- **`backend/rate_limit.py`**：
  - 在 `check_daily_cap` 旁新增 `peek_daily_cap(kind: str, user: str) -> JSONResponse | None`。
  - 若 `not daily_caps_enabled()` 或 `not limiter.enabled`，返回 `None`。
  - 否则构造 `amount = daily_cap(kind)`、`item = _DailyLimitItem(amount)`、`identifiers = ("daily", kind, user, database._today_shanghai())`，仅调用 `limiter.limiter.test(item, *identifiers, cost=1)`（**不得消耗额度**）；若超限（返回 `False`），返回 `daily_cap_response(kind, amount)`，否则返回 `None`。
- **`backend/routers/voice.py`**：
  - 在 `asr_recognize_endpoint` 中，完成 `len(audio_bytes) > ASR_MAX_SOURCE_BYTES` 检查后、进入 `_pcm_to_wav` / `_ffmpeg_to_wav` **之前**，调用：
    ```python
    rejected = rate_limit.peek_daily_cap("asr", user)
    if rejected is not None:
        return rejected
    ```
  - **必须保留**转码之后的 `DASHSCOPE_API_KEY` 检查与 `rate_limit.check_daily_cap("asr", user)`！原因：既有测试 `backend/tests/test_daily_caps.py:231-265` 断言 ffmpeg 转码失败或缺失 `DASHSCOPE_API_KEY` 时**不得消耗** ASR 日额度。
  - 在 `_ffmpeg_to_wav(audio_bytes: bytes, input_suffix: str = ".webm") -> bytes` 中：
    - 识别已知二进制音频容器魔数：
      - `audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE"` → `"wav"`
      - `audio_bytes.startswith(b"\x1a\x45\xdf\xa3")` → `"matroska"`
      - `audio_bytes.startswith(b"OggS")` → `"ogg"`
      - `len(audio_bytes) >= 8 and audio_bytes[4:8] == b"ftyp"` → `"mov"`
      - `audio_bytes.startswith(b"fLaC")` → `"flac"`
      - `audio_bytes.startswith(b"ID3")` 或（`len(audio_bytes) >= 2` 且前两字节为 `b"\xff\xfb"` / `b"\xff\xf3"` / `b"\xff\xf2"`） → `"mp3"`
    - 确定 `input_demuxer`：`if input_suffix == ".wav": input_demuxer = "wav"`，否则若魔数命中则为对应 demuxer，否则为 `None`。
    - 若 `input_demuxer is None`（未匹配到已知二进制容器魔数），在创建临时文件与调用 `subprocess.run` **之前**检查前 4096 字节（`head = audio_bytes[:4096].lstrip().lower()`）：
      - 若以以下任一前缀开头：`b"#extm3u"`、`b"ffconcat"`、`b"<?xml"`、`b"<mpd"`、`b"<asx"`、`b"[playlist]"`，
      - 或包含以下任一特征：`b"#ext-x-"`、`b"ffconcat version"`、`b"file://"`、`b"http://"`、`b"https://"`、`b"ftp://"`、`b"rtsp://"`、`b"concat:"`、`b"subfile:"`、`b"crypto:"`、`b"data:"`，
      - 则直接 `raise ValueError("unsupported audio playlist or URI payload")`。
    - **重要基线测试契约**：`backend/tests/test_qwen_asr.py:297,309,371` 会传入普通 ASCII 假数据 `b"fake webm/opus payload"`、`b"private invalid audio"`（未匹配魔数且不含上述清单/URI 特征）并断言 `argv[argv.index("-f") + 1] == "wav"`！因此 `input_demuxer is None` 且非清单/URI 的输入**必须**放行至 `subprocess.run`，且**不得**在 `-i` 之前插入 `-f`。
    - 构造 `subprocess.run` 的 `argv` 时：在 `"-i"` 之前**始终**包含 `"-nostdin", "-y", "-protocol_whitelist", "file,pipe"`；当 `input_demuxer is not None` 时，紧贴 `"-i"` 之前再追加 `"-f", input_demuxer`。
- **`backend/utils/media.py`**：
  - 在 `_strip_video_metadata(source: str, destination: str, ext: str) -> None` 中，设置 `input_demuxer = {"mp4": "mov", "mov": "mov", "webm": "matroska"}[ext]`（保留已有输出 `container = {"mp4": "mp4", "mov": "mov", "webm": "webm"}[ext]`）。
  - 在 `"-i", str(source)` 之前加入 `"-protocol_whitelist", "file,pipe", "-f", input_demuxer`。

### Fix 3：`backend/database.py`（`B2-02` `_safe_migrate` fail-fast）
- 在 `_safe_migrate(db, sql: str)`（约第 153–164 行）中：
  - 仅 `"duplicate column" in msg or "already exists" in msg` 继续静默 `return`。
  - 其他所有异常：打印脱敏日志 `print(f"[init_db] migrate failed type={type(e).__name__}")`，防御性尝试回滚（`try: await db.rollback(); except Exception: pass`），然后 `raise`，避免 `init_db()` 在半迁移状态下静默启动。

### Fix 4：`backend/novel/runner.py`（`B2-05` + `新增-3`）
- **现状与死锁陷阱**：`backend/novel/service.py` 在 `async with editing_novel(novel_id):`（已持有 `_operation_lock(novel_id)`）内部调用 `cancel_novel(novel_id, username)`（约第 864–865 行 `pause`、952–953 行 `edit_chapter`）；而 `service.delete`（979 行）、`cancel_user_tasks`（166 行）、`shutdown_novel_tasks`（173 行）、`service.upgrade_structure`（751 行）在未持有 `editing_novel` 时调用 `cancel_novel`。因此若直接让 `cancel_novel` 无重入地 `async with _operation_lock(novel_id):` 会导致死锁！
- **要求**：
  1. 新增任务级重入追踪：`from contextvars import ContextVar`，定义 `_held_operation_locks: ContextVar[frozenset[str]] = ContextVar("novel_held_operation_locks", default=frozenset())`。
  2. 保留 `_operation_lock(novel_id)` 函数签名与实现不变（兼容潜在测试 monkeypatch），新增：
     ```python
     @asynccontextmanager
     async def _hold_operation_lock(novel_id):
         held = _held_operation_locks.get()
         if novel_id in held:
             yield
             return
         async with _operation_lock(novel_id):
             token = _held_operation_locks.set(held | {novel_id})
             try:
                 yield
             finally:
                 _held_operation_locks.reset(token)
     ```
  3. 将 `editing_novel(novel_id)` 与 `start_novel(novel_id, username, ...)` 改为使用 `async with _hold_operation_lock(novel_id):`；在 `cancel_novel(novel_id, username)` 最外层包裹 `async with _hold_operation_lock(novel_id):`。派工前请确认 `_run()` 本身不会调用 `start_novel` / `cancel_novel` / `editing_novel`（避免与 `_start_novel_locked` 中的 `await asyncio.gather(existing, ...)` 互等）。
  4. 参照 `backend/discuss/runner.py:80-125` 与 `backend/utils/db_txn.py`，新增取消安全写事务辅助函数 `_run_write(action)`：用 `db_txn.drain` 包裹 `get_db()` + `BEGIN IMMEDIATE` + `await action(db)` + `await db.commit()`。
  5. 在 `_start_novel_locked` 中：
     - 将 `run_token` 的 `SELECT` 检查与 `UPDATE novels SET run_token=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND username=?` 放进 `await _run_write(claim_token)`。
     - 定义 `release_claim()`：经 `_run_write` 执行 `UPDATE novels SET run_token=NULL WHERE id=? AND username=? AND run_token=?`，内部防御性捕获 `asyncio.CancelledError`（打 warning 日志不掩盖原取消）与 `Exception`（打 warning 日志含 `type(error).__name__`）。
     - 若认领阶段抛 `asyncio.CancelledError`，先 `await release_claim()` 再 `raise`。
     - 若认领成功（`claimed is not None`）但在后台任务完成创建与写入 `TASKS[novel_id]` 之前抛任何 `BaseException`（含 `CancelledError`），先 `await release_claim()`（且若 `task` 已创建但未注册则取消它）再 `raise`。
  6. 在 `cancel_novel(novel_id, username)`（已持有 `_hold_operation_lock(novel_id)`）中：
     - 先查库读取当前 `observed_token`（`SELECT run_token FROM novels WHERE id=? AND username=?`）。
     - 若 `TASKS.get(novel_id)` 存在、归属 `username` 且非当前任务，沿用现有同 loop / 跨 loop `cancel_and_drain()` 逻辑等待其结束。
     - 调用 `await NovelBilling(username, novel_id).refund_reserved()`。
     - 若 `observed_token` 不为空，经 `_run_write` 按条件清理：`UPDATE novels SET run_token=NULL WHERE id=? AND username=? AND run_token=?`（参数 `(novel_id, username, observed_token)`）；若 `observed_token` 为 `None`，不执行无条件清 `run_token` 的 `UPDATE`，避免误清其他并发路径刚认领的新 token。
     - 注意：如果 `cancel_novel` 在调用时数据库中 `run_token` 为 `None` 但 `TASKS` 仍残留旧任务，drain + refund 仍须照常执行。

### Fix 5：新增回归测试 `backend/tests/test_audit_batch1_fixes.py`
覆盖以下全部可变异测试点（不修改任何既有测试）：
1. **`B1-01`（`voice.py` / `media.py` / `rate_limit.py`）**：
   - `_ffmpeg_to_wav` 的 `argv` 在 `-i` 之前必含 `-nostdin`、`-protocol_whitelist`、`file,pipe`；对 `RIFF..WAVE`、`b"\x1a\x45\xdf\xa3"`、`b"OggS"`、`ftyp`（偏移 4..8）分别断言 `-i` 之前含 `-f wav` / `-f matroska` / `-f ogg` / `-f mov`。
   - `_ffmpeg_to_wav` 在传入 `#EXTM3U`、`ffconcat version 1.0`、含 `http://`、含 `file://`、`concat:` 等载荷时抛 `ValueError`，且 monkeypatch 的 `subprocess.run` **调用次数 == 0**。
   - `_strip_video_metadata` 对 `mp4` / `mov` / `webm` 的 `argv` 在 `-i` 之前必含 `-protocol_whitelist`、`file,pipe` 以及对应 `-f mov` / `-f mov` / `-f matroska`。
   - `asr_recognize_endpoint`（经 `TestClient` 或路由调用，参考 `test_daily_caps.py` 的隔离方式）：当日 ASR 配额已耗尽时，返回 `429` 且 monkeypatch 的 `_ffmpeg_to_wav` **调用次数 == 0**；配额未耗尽但 `_ffmpeg_to_wav` 抛错时，返回 `audio conversion failed` 且仍**不消耗**日额度（后续一次成功请求仍返回 200）。
2. **`B2-02`（`database.py`）**：
   - `_safe_migrate` 对 `duplicate column name` 和 `already exists` 的 `OperationalError` 静默通过。
   - `_safe_migrate` 对其他错误（如 `syntax error` / `database is locked` / `RuntimeError`）会调用 `db.rollback()` 并向上 `raise`；确认不吞错。
3. **`B2-05` + `新增-3`（`novel/runner.py`）**：
   - 模拟 `start_novel` 认领 `run_token` 时/后触发 `CancelledError`：验证 `novels.run_token` 被补偿置为 `NULL`，且随后再次调用 `start_novel` 能成功认领启动。
   - 在 `async with runner.editing_novel(novel_id):` 内调用 `await runner.cancel_novel(novel_id, username)`（带合理 `asyncio.wait_for(..., timeout=5)`）：验证不死锁、正常返回。
   - 模拟并发：当 `cancel_novel` 尚未释放或观测到旧 `observed_token` 时，验证：① 非重入调用与 `start_novel` 经 `_operation_lock` 串行化；② 若 `novels.run_token` 在观测后被替换为 `new-token`，条件 `UPDATE ... AND run_token=?` 不会把 `new-token` 误清为 `NULL`。

## 5. 验收命令（主代理执行并汇报真实输出与退出码）
- 前端（`cd frontend`）：`npm run lint -- --max-warnings=38`（退出码 0，0 errors）与 `npx tsc --noEmit`（退出码 0）。
- 后端（`cd backend`）：
  - `.venv/bin/python -m compileall -q .`
  - `.venv/bin/pytest -q tests/test_audit_batch1_fixes.py tests/test_qwen_asr.py tests/test_daily_caps.py tests/test_migrate_and_backup.py tests/test_novel_p1_runner.py tests/test_novel_v2_runner.py tests/test_write_cancel_paths.py tests/test_novel_p1_chaos.py tests/test_plaza_media_brands.py tests/test_upload_metadata.py tests/test_uploads_security_hardening.py`
- 白名单校验：`git status --porcelain` 与 `git diff --name-only -- backend/tests/ frontend/tests/`（后者必须为空）。
