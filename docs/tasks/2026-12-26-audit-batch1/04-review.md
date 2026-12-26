# Chloe 体检修复 Batch 1（CI / 安全 / 稳定性）独立复核报告

## 结论
**通过**

本次复核在隔离的 git worktree 副本（`/tmp/chloe-review-batch1`）内基于代码、规格文档（`docs/tasks/2026-12-26-audit-batch1/02-spec.md`）、审阅快照补丁（`review-snapshot.patch`）及独立实测结果完成。所有 5 项任务（Fix 1~5）均严格落盘并满足规格验收标准，白名单与既有基线测试 100% 完整，全量定向验证与 3 项变异验证均符合预期，未发现阻塞发布或必须返修的缺陷。

---

## 验收标准逐条核验

### 1. 白名单、基线测试完整性与硬约束
- **核查命令与结果**：
  - `git status --porcelain`（退出码 `0`）：
    - 修改（6 个，全部在规格白名单内）：`backend/database.py`、`backend/novel/runner.py`、`backend/rate_limit.py`、`backend/routers/voice.py`、`backend/utils/media.py`、`frontend/components/CommandPalette.tsx`
    - 新增代码/测试文件（1 个，在规格白名单内）：`backend/tests/test_audit_batch1_fixes.py`（另含任务目录 `docs/tasks/2026-12-26-audit-batch1/` 与复核环境软链 `backend/.venv`）
  - `git diff --name-only -- backend/tests/ frontend/tests/`（退出码 `0`，输出为空）：**未修改任何既有基线测试文件**。
  - `git diff --cached --name-only`（退出码 `0`，输出为空）；`git diff | diff -u docs/tasks/2026-12-26-audit-batch1/review-snapshot.patch -`（退出码 `0`，无差异）：当前工作副本改动与审阅快照逐字节一致。
  - 排除项检查：`backend/requirements.txt`、`backend/requirements.lock`、`.github/workflows/quality.yml` 均未出现在 `git status --porcelain` 与 `git diff --name-only` 中，确认零改动。
  - UI 字重检查：`grep -rnE "font-(semibold|bold|extrabold|black)|font-weight" frontend/components/CommandPalette.tsx` 无匹配，未引入任何粗体字重（`>= 600`）。
  - 测试隔离检查：通读 `backend/tests/test_audit_batch1_fixes.py`（568 行），仅使用进程内临时 SQLite 库与离线桩，不依赖 git 历史、仓库外文件或 `frontend/node_modules`。

### 2. Fix 1：`frontend/components/CommandPalette.tsx`（`新增-1`）
- **代码深查结论（通过）**：
  - 导出契约 100% 保持不变：`CommandPaletteDrawer`、`CommandPaletteConversation`、`CommandPaletteProps` 与默认导出 `CommandPalette(props: CommandPaletteProps)` 均未改动。
  - 外层 `CommandPalette` 在 `!props.open` 时直接 `return null;`，否则挂载内部组件 `CommandPaletteDialog`，使 `query`（`""`）与 `activeIndex`（`0`）在每次 `false -> true` 打开时通过重新挂载自然初始化。
  - `CommandPaletteDialog` 内仅保留 `useEffect(() => { inputRef.current?.focus(); }, []);`，彻底消除 `react-hooks/set-state-in-effect`。
  - 完整保留键盘导航（`Escape`、`ArrowDown`、`ArrowUp`、`Enter`）、中文 IME 组合态保护（`event.nativeEvent?.isComposing || event.nativeEvent?.keyCode === 229`）、ARIA 属性（`role="dialog"`、`aria-modal="true"`、`aria-label`、`role="listbox"`、`role="option"`、`aria-selected`）、文案与非粗体样式。
- **实测证据**：
  - `cd frontend && npm run lint -- --max-warnings=38`：退出码 **`0`**，输出 `✖ 26 problems (0 errors, 26 warnings)`，`CommandPalette.tsx` 为 0 error / 0 warning。
  - `cd frontend && npx tsc --noEmit`：退出码 **`0`**，无报错。

### 3. Fix 2：`backend/rate_limit.py`、`backend/routers/voice.py`、`backend/utils/media.py`（`B1-01`）
- **代码深查结论（通过）**：
  - `backend/rate_limit.py`：`peek_daily_cap(kind, user)` 在 `not daily_caps_enabled() or not limiter.enabled` 时返回 `None`；否则以相同 `_DailyLimitItem(amount)` 与 `("daily", kind, user, database._today_shanghai())` 键仅调用非消耗接口 `limiter.limiter.test(item, *identifiers, cost=1)`，超限时返回 `daily_cap_response(kind, amount)`（429）。
  - `backend/routers/voice.py`：
    - `asr_recognize_endpoint` 在 `ASR_MAX_SOURCE_BYTES` 检查后、进入 `_pcm_to_wav` / `_ffmpeg_to_wav` 前执行 `rate_limit.peek_daily_cap("asr", user)`，已耗尽时直接返回 429 且不触发转码。
    - 完整保留转码之后的 `DASHSCOPE_API_KEY` 检查与 `rate_limit.check_daily_cap("asr", user)`；实测转码失败或缺失 Key 均不消耗日额度。
    - `_ffmpeg_to_wav` 正确识别 6 种已知音频容器魔数（`RIFF..WAVE -> wav`、`\x1a\x45\xdf\xa3 -> matroska`、`OggS -> ogg`、`[4:8]==ftyp -> mov`、`fLaC -> flac`、`ID3` / `\xff\xfb|\xff\xf3|\xff\xf2 -> mp3`），`input_suffix == ".wav"` 时强制 `wav`。
    - 当 `input_demuxer is None` 时，在创建临时文件与调用 `subprocess.run` 前检查前 4096 字节（`lstrip().lower()`）的播放列表前缀与 URI 特征并抛 `ValueError("unsupported audio playlist or URI payload")`，同时不误伤 `b"fake webm/opus payload"`、`b"private invalid audio"` 等普通 ASCII 假数据且不在 `-i` 前注入 `-f`，兼容既有基线测试契约。
    - `argv` 在 `-i` 前始终携带 `-nostdin -y -protocol_whitelist file,pipe`，命中已知容器时紧贴 `-i` 前追加 `-f <input_demuxer>`。
  - `backend/utils/media.py`：`_strip_video_metadata` 映射 `mp4/mov -> mov`、`webm -> matroska`，在 `-i <source>` 前注入 `-protocol_whitelist file,pipe -f <input_demuxer>`，保留既有输出 `-f <container>`。
- **真实 `ffmpeg` 兼容性实测**：
  - 环境为 `/usr/bin/ffmpeg`（`ffmpeg version 6.1.1-3ubuntu5`），使用真实 `ffmpeg` 生成并转码 6 种音频容器（`wav`、`webm`、`ogg`、`m4a`、`flac`、`mp3`）调用 `_ffmpeg_to_wav`，以及 3 种视频容器（`mp4`、`mov`、`webm`）调用 `_strip_video_metadata`：退出码 **`0`**，全部成功输出有效结果（`AUDIO_OK` × 6、`VIDEO_OK` × 3），未发现真实 `ffmpeg` 参数兼容性隐患。

### 4. Fix 3：`backend/database.py`（`B2-02`）
- **代码深查结论（通过）**：
  - `_safe_migrate` 仅放行 `"duplicate column" in msg or "already exists" in msg` 两类幂等错误。
  - 其余异常仅打印脱敏日志 `[init_db] migrate failed type={type(e).__name__}`（不含异常正文）、防御性执行 `try: await db.rollback() except Exception: pass`、随后 `raise` 原始异常（回滚失败也不掩盖原错），彻底消除半迁移静默启动风险。

### 5. Fix 4：`backend/novel/runner.py`（`B2-05` + `新增-3`）
- **代码深查结论（通过）**：
  - **重入锁与死锁分析**：
    - 保留 `_operation_lock(novel_id)` 签名与实现，新增基于 `ContextVar`（`_held_operation_locks`）的 `_hold_operation_lock(novel_id)`，统一包裹 `editing_novel`、`start_novel`、`cancel_novel`。
    - `editing_novel -> cancel_novel`（`service.py:864-865`、`952-953`）：同任务重入命中 `novel_id in held` 直接放行，无死锁。
    - `_start_novel_locked` 中的 `await asyncio.gather(existing, return_exceptions=True)`：通读 `backend/novel/runner.py` 全部 676 行并全库检索所有调用点，确认 `_run()` 及下游 `_advance` / `_ensure_volume` / `_redo` / `_rearchive` 均不调用 `start_novel` / `cancel_novel` / `editing_novel` / `_hold_operation_lock`，不会与持锁的 `start_novel` 发生互等死锁。
    - 跨任务并发：不同并发任务（如并发 `cancel_novel` 与 `start_novel`）拥有独立 `ContextVar`，经 `_operation_lock(novel_id)` 正常串行化（关于子任务上下文拷贝的潜在演进点见下方“可优化项”）。
  - **取消安全性（`_run_write` 与 `release_claim`）**：
    - `_run_write(action)` 复用 `db_txn.drain(transaction())`，在独立屏蔽取消的任务内执行 `BEGIN IMMEDIATE` + `action(db)` + `commit`/`rollback`，避免写锁泄漏。
    - `_start_novel_locked` 在认领阶段捕获 `asyncio.CancelledError`、在创建与注册任务阶段捕获 `BaseException`，均先执行 `release_claim()`（经 `_run_write` 条件清理 `AND run_token=?`，内部吸收二次 `CancelledError` 与 `Exception` 并记录 warning 日志，不掩盖原始异常），若 `task` 已创建则同步摘除并取消后再 `raise`。
  - **`cancel_novel` 条件清理**：
    - 持锁先读 `observed_token`，再对归属同用户且非当前任务的 `TASKS[novel_id]` 执行同 loop / 跨 loop `cancel_and_drain()`，再调用 `NovelBilling(username, novel_id).refund_reserved()`。
    - 仅当 `observed_token` 非空时经 `_run_write` 执行 `UPDATE novels SET run_token=NULL WHERE id=? AND username=? AND run_token=?`；当 `observed_token` 为 `None` 时，依然完整执行残留任务 drain 与 refund，但不执行无条件清 `run_token` 的 `UPDATE`，避免误清并发路径新认领的 token。

### 6. 后端编译、全量定向回归与变异验证实测记录
| 验证项 | 执行命令 | 退出码 | 结果摘要 |
| --- | --- | --- | --- |
| 前端 ESLint | `cd frontend && npm run lint -- --max-warnings=38` | `0` | `26 problems (0 errors, 26 warnings)` |
| 前端 TypeScript | `cd frontend && npx tsc --noEmit` | `0` | 无输出，类型检查通过 |
| 后端字节码编译 | `cd backend && .venv/bin/python -m compileall -q .` | `0` | 全部模块编译通过 |
| 后端定向回归套件（11 文件） | `cd backend && .venv/bin/python -m pytest -n auto --dist worksteal -q tests/test_audit_batch1_fixes.py tests/test_qwen_asr.py tests/test_daily_caps.py tests/test_migrate_and_backup.py tests/test_novel_p1_runner.py tests/test_novel_v2_runner.py tests/test_write_cancel_paths.py tests/test_novel_p1_chaos.py tests/test_plaza_media_brands.py tests/test_upload_metadata.py tests/test_uploads_security_hardening.py` | `0` | **`304 passed`**（276 条 slowapi/Python 3.14 既有 deprecation warnings），耗时 47.57s |
| 真实 `ffmpeg` 兼容实测 | `DEV_MODE=1 .venv/bin/python -c ...`（6 音频 + 3 视频容器） | `0` | 9/9 真实容器转码与去元数据均成功 |
| 变异实验 1（Fix 2） | 临时注释 `voice.py` 中 `peek_daily_cap` 预检，运行 `pytest -q tests/test_audit_batch1_fixes.py -k "test_asr_quota_exhausted_rejects_before_conversion"` | `1`（预期变红） | 断言 `assert conversion_calls == []` 失败（实际调用了 `_ffmpeg_to_wav`），立即恢复 |
| 变异实验 2（Fix 4） | 临时去掉 `novel/runner.py` `cancel_novel` 中的 `AND run_token=?`，运行 `pytest -q tests/test_audit_batch1_fixes.py -k "test_cancel_novel_conditional_clear_preserves_replaced_token"` | `1`（预期变红） | 断言 `assert None == 'new-token'` 失败（误清了新 token），立即恢复 |
| 变异实验 3（Fix 3） | 临时注释 `database.py` `_safe_migrate` 中的 `raise`，运行 `pytest -q tests/test_audit_batch1_fixes.py -k "test_safe_migrate_rolls_back_and_reraises_other_errors"` | `1`（预期变红） | 3 个参数化用例均报 `DID NOT RAISE`，立即恢复 |
| 恢复后复验 | `git diff \| diff -u review-snapshot.patch -` + `pytest -n auto --dist worksteal -q tests/test_audit_batch1_fixes.py` | `0` | 补丁 100% 恢复原状，`28 passed` |

---

## 必须修复项
无

---

## 可优化项
1. **`backend/novel/runner.py` 子任务继承 `_held_operation_locks` 上下文的长期防呆**：
   - 在 `_start_novel_locked` 持锁期间调用 `create_background_task(_run(...))`，`asyncio.create_task` 会拷贝当前 `contextvars.Context`，导致后台 `_run` 任务在其整个生命周期内的 `_held_operation_locks.get()` 仍包含 `{novel_id}`（即使父任务 `start_novel` 已退出锁）。
   - 当前 `_run` 及其调用链均未调用 `start_novel` / `cancel_novel` / `editing_novel` / `_hold_operation_lock`，因此本批无运行时 bug 且严格符合规格设计；后续演进时建议在 `_run` 入口显式重置 `_held_operation_locks.set(frozenset())`，或改用“按 `asyncio.current_task()` 记录持锁者与重入计数”替代 `ContextVar`，彻底杜绝子任务误判持锁的风险。
2. **`backend/tests/test_audit_batch1_fixes.py` 音频魔数覆盖完整度**：
   - 当前参数化用例已按规格覆盖 `wav`、`matroska`、`ogg`、`mov` 4 种容器；后续可顺手补充 `flac`（`b"fLaC..."`）与 `mp3`（`b"ID3..."` / `b"\xff\xfb..."`）两条用例，覆盖 `_ffmpeg_to_wav` 全部分支。

---

## 给执行者的二次修改指令
无需返修
