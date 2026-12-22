# 04b 二轮独立复核报告：Chloe / Fiona 抓手 A（R2 返修及全量回归核验）

- **最终结论**：`PASS`（首轮复核 `04-review.md` 指出的 **2 项必须修复项**均已彻底修复并通过隔离变异测试验证；本轮 **必须修复项：0 项**）
- **复核时间**：本机美东时间 `2026-12-22 14:04:37 EST (UTC-0500)` / 北京时间 `2026-12-23 03:04:37 CST (UTC+0800)`
- **复核目录**：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-a-review-r2`
- **基线提交**：`151e306f07e86c81522716c996ab2be345a31994`
- **变更快照**：`.cache/review/diff.patch`（SHA-256：`c7a7979b9a058c52bd212cb8621d74abe56bdc64c8fbb43810a3db2ca8a7de50`）
- **复核纪律核验**：全程只读使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`；未运行 `uv`、`git commit`、`git push`、`npm install`；未读取任何 `.env` / `.env.local`；未触碰主仓库 `/Users/yangjing/Desktop/ai-workspace/Fiona` 或实现工作树 `/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-phase-a`；复核副本除新增本报告 `04b-review.md` 外未修改任何业务代码或测试文件。

---

## 1. 快照一致性与文件白名单核验

1. **变更快照逐字节一致性（通过）**：
   - `.cache/review/diff.patch` 实测 SHA-256 为 `c7a7979b9a058c52bd212cb8621d74abe56bdc64c8fbb43810a3db2ca8a7de50`，与预期哈希完全一致。
   - `git diff --binary 151e306f07e86c81522716c996ab2be345a31994` 实测 SHA-256 同为 `c7a7979b9a058c52bd212cb8621d74abe56bdc64c8fbb43810a3db2ca8a7de50`，`cmp -s` 逐字节比对一致（`BYTE_IDENTICAL=YES`）。
2. **文件白名单与变更计数核验（通过）**：
   - `git status --porcelain --untracked-files=all`（排除 `.cache/review/diff.patch`、首轮复核报告 `04-review.md` 及本报告 `04b-review.md`）严格仅含权威规格 `02-spec.md` §2 白名单文件 + 主控同步的 `frontend/package-lock.json`：
     - **修改（16）**：`.github/workflows/quality.yml`、`CLAUDE.md`、`backend/main.py`、`backend/tests/conftest.py`、`backend/tests/test_local_watch_capture_frontend_r4.py`、`backend/tests/test_qwen_asr.py`、`backend/utils/media.py`、`deploy/fiona-backup.sh`、`desktop/dist/style.css`、`frontend/app/globals.css`、`frontend/app/login/page.tsx`、`frontend/app/page.tsx`、`frontend/components/ChatBubble.tsx`、`frontend/components/MessageText.tsx`、`frontend/package.json`、`frontend/package-lock.json`。
     - **删除（28）**：`backend/scripts/fix_matches.py`、`启动Chloe.bat`、`启动Chloe.ps1`、`frontend/components/Earth3D.tsx`、`frontend/components/NewsCardContent.tsx`、7 个 `frontend/components/ui/*.tsx`、16 个 `frontend/public/textures/*`。
     - **新增（3）**：`backend/tests/test_phase_a_foundation.py`、`docs/tasks/2026-12-22-phase-a-foundation/03-report.md`、`scripts/start-solo.sh`（权限 `0755`）。

---

## 2. R2 返修逐行审阅（对照 `04-review.md` 必须修复项与优化项）

### 2.1 必须修复项 2 复核：`backend/main.py` 存量裸 `<32hex>.<ext>` 私聊图 APFS 大小写变体防护
- **正则与规范化查询（L253–255、L353–372）**：
  - `_LEGACY_BARE_CHAT_IMAGE_NAME` 已改为 `re.compile(r"[0-9a-f]{32}\.(?:png|jpg|gif|webp)", re.IGNORECASE)`，覆盖全部历史 `_MIME_SNIFF` 可能生成的 4 种图像扩展名（`png`、`jpg`、`gif`、`webp`）及任意十六进制/扩展名大小写组合。
  - 在 `require_auth` 中对 `upload_kind == "ordinary"` 的扁平文件名提取 `basename = posixpath.basename(upload_path)`，一旦匹配 `_LEGACY_BARE_CHAT_IMAGE_NAME.fullmatch(basename)`，统一以规范小写路径 `canonical_lower = f"/uploads/{basename.lower()}"` 调用 `await _is_referenced_in_any_message(canonical_lower)`。
  - **被引用且非规范小写（`basename != basename.lower()`）**：置 `rejected_upload = True`。L369–372 的 `DEV_MODE=1` 回环免鉴权快车道已显式限定 `not private_chat_image and not rejected_upload`，因此非规范大小写变体绝不跳过鉴权：匿名请求在 L408 返回 `401`；任何已认证用户（含属主、其他账号及 `DEV_MODE=1` 下的 `X-Dev-User`）在 L416 立即返回 `404`（`{"detail": "Not Found"}` + `Cache-Control: private, no-store`），既不写入 `_UPLOADS_AUTH_SCOPE_KEY`，也不触达 `_GuardedUploadsStaticFiles`。
  - **被引用且为规范小写（`basename == basename.lower()`）**：置 `private_chat_image = True`，复用既有属主校验 `_can_view_generated_image`、`Cache-Control: private, no-store` 与 `?download=1` 下载头逻辑。
  - **未被任何 `messages` 引用**：不改变 `ordinary` 判定，100% 兼容 `test_uploads_security_hardening.py` 中的 `PLAIN_NAME` 普通上传契约。
- **扩展 APFS 变体对抗核查（零漏网）**：
  1. 在隔离临时副本中对 `png`/`jpg`/`gif`/`webp` 四种存量私聊图逐一构造混合大小写 hex（如 `1A2B3C4D1a2b3c4d...`）、混合大小写扩展名（`.PnG`/`.JpG`/`.GiF`/`.WeBp`）、全大写变体，覆盖 `DEV_MODE=0/1`、`GET`/`HEAD`、匿名/属主/他号/`X-Dev-User`，实测全部符合契约且零原图字节泄露（`APFS_EXTENDED_VARIANTS_OK=YES`）。
  2. 在本机 macOS APFS 临时目录遍历测试全部非 ASCII Unicode 码位（`U+0080`–`U+10FFFF`）替换裸 `<32hex>.png` 字符后的文件系统命中情况，实测 `APFS_NON_ASCII_MATCHES: []`（零非 ASCII 字符等价命中），不存在 Unicode NFD/casefold 绕过窗口。

### 2.2 必须修复项 1 及测试增强复核：`backend/tests/test_phase_a_foundation.py`
- **`test_double_cancel_upload_waits_for_worker_and_cleans_temps`（L224–276，彻底消除假绿）**：
  - 在第二次 `task.cancel()`（L258）之后、**`release.set()`（L265）之前**，先执行 `await asyncio.sleep(0.02)` 让事件循环充分投递第二次取消，随后显式断言 `assert not task.done()`（L263）与 `assert not finished.is_set()`（L264）。
  - 断言通过后才调用 `release.set()` 放行工作线程，并移除了首轮 `await task` 之后人为垫底的两次 `await asyncio.sleep(0)`，直接在 `asyncio.run(scenario())` 关闭事件循环后校验 `uploads` 目录为空且无 `.upload_*` 残留。
  - 经变异 `M3` 实测验证：还原 `media.py` 为单次 `CancelScope(shield=True)` 等待后，测试在 `0.15s` 内于 L263 `assert not task.done()` 处 **100% 确定性失败**。
- **`test_legacy_bare_hex_chat_image_enforces_ownership_when_referenced`（L151–222）**：
  - 已补充 `@pytest.mark.parametrize("dev_mode", ["0", "1"])`（借助 `conftest.py` 的 `127.0.0.1` 回环客户端真实覆盖回环快车道）。
  - 完整覆盖：规范小写路径属主 `200` + `private, no-store`、他号 `404` + `private, no-store`、匿名 `401`；大写 hex（`C3...C3.png`）与大写扩展名（`c3...c3.PNG`）变体匿名 `401`、属主与他号 `404`（`{"detail": "Not Found"}` + `private, no-store` 且无原图字节泄露）；未引用裸 `<32hex>.png` 在 `DEV_MODE=1` 匿名 `200`、`DEV_MODE=0` 匿名 `401` / 已登录 `200`。
- **`test_local_watch_r4_effect_is_plain_js_without_ts_generics`（L278–312）**：
  - 新增 L279–285 对 `test_local_watch_capture_frontend_r4.py` 源码的直接联动断言，确保泛型剥离语句 `effect = re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", effect)` 存在于 `r4` 测试文件本身，再用 `node --no-experimental-strip-types -e` 验证纯 JS 语法可解析。

### 2.3 交付报告同步复核：`docs/tasks/2026-12-22-phase-a-foundation/03-report.md`
- 已完整更新并纳入主控同步的 `frontend/package-lock.json`（文件统计对齐为 **16 修改、28 删除、3 新增**）、R1 返修细节（`page.tsx` 与 `ChatBubble.tsx`）、R2 返修细节（APFS 大小写防护、`M3` 时序断言增强）、`test_phase_a_foundation.py` `10 passed`、21 文件验收测试集 `396 passed`、前端 `tsc`/`eslint`（25 warnings）/`npm run build`（20/20）/`npm audit`（0 vulnerabilities）等实测结果。

---

## 3. 独立实测输出摘要

| 检查项 | 执行命令 / 方式 | 实测结果 |
| --- | --- | --- |
| 后端核心与受影响测试集（23 个测试文件） | `Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q`（含 `test_phase_a_foundation.py`、`test_uploads_security_hardening.py`、`test_upload_metadata.py`、`test_local_watch_capture_frontend_r4.py`、`test_qwen_asr.py`、`test_studio_backup.py`、`test_migrate_and_backup.py`、全部 7 个 `CLAUDE.md` 文档测试、`test_claude_agent_frontend.py`、`test_claude_agent_r1_frontend.py`、`test_discuss_chat_frontend.py`、`test_desk_contract_frontend.py`、`test_novel_chat_create_frontend.py`、`test_song_frontend.py`、`test_ui_polish_markdown.py`、`test_component_language.py`、`test_empty_states_match_profile.py`） | **`451 passed, 0 failed, 0 skipped`**（19.40s） |
| Node 20 纯 JS 语法兼容验证 | `NODE_OPTIONS=--no-experimental-strip-types Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_local_watch_capture_frontend_r4.py tests/test_phase_a_foundation.py` | **`29 passed, 0 failed, 0 skipped`**（2.47s） |
| `test_qwen_asr.py` 单跑与 `nodeids` 体积 | `Fiona/backend/.venv/bin/python -m pytest -o cache_dir=$TMP_CACHE -q tests/test_qwen_asr.py` + `wc -c $TMP_CACHE/v/cache/nodeids` | **`17 passed, 0 failed, 0 skipped`**；`nodeids` 体积 **`1,581 B`**（`< 10 KB`） |
| 后端字节码编译检查 | `Fiona/backend/.venv/bin/python -m compileall -q backend` | **`rc=0`**（零错误） |
| 前端 ESLint 检查 | `cd frontend && npm run lint -- --max-warnings=38` | **`0 errors, 25 warnings`**（`<= 38`） |
| 前端 TypeScript 类型检查 | `cd frontend && npx tsc --noEmit` | **`rc=0`**（0 errors） |
| 前端生产构建 | `cd frontend && npm run build` | **通过**（Next.js 16.5.3 Turbopack，静态页面 `20/20` 全部生成） |
| 前端生产依赖安全审计 | `cd frontend && npm audit --audit-level=high --omit=dev` | **`found 0 vulnerabilities`** |
| 桌面静态产物检查 | `node desktop/scripts/check-dist-assets.mjs` | **`PASS ./style.css`、`PASS ./main.js`、`rc=0`** |
| `page.tsx` BOM 与 `CLAUDE.md` 锁定核验 | Python 逐字节比对 `page.tsx[:3]` 与 `git show 151e306f07e86c81522716c996ab2be345a31994:CLAUDE.md` 的 6 个受锁小节 | `page.tsx` BOM 为 **`efbbbf`**；`CLAUDE.md` 为 **`27,625 B`**（`<= 30,000 B`），6 个锁定小节全部 **`exact=True`** 一字未改，`## 讨论群界面（第二期）` `425 B <= 700 B`，末尾 `## ` 标题仍为 `## 讨论群聊天互通（第三期）` |

---

## 4. 隔离临时副本 6 项变异测试表（`M1`–`M5` 含 `M2b`）

全部 6 项变异均在 `mktemp -d` + `cp -cR` 创建的隔离临时副本中执行；每次变异前均通过 Python `assert` 校验目标字符串唯一命中且变异内容已落盘写入，测后校验逐字节还原并在退出时销毁临时目录（`TMP_ROOT_REMOVED=YES`），复核目录零污染。

| 编号 | 变异目标与操作（均经 Python `assert` 校验命中落盘） | 触发测试 | 预期结果 | 实测结果 | 判定 |
| --- | --- | --- | --- | --- | --- |
| `M1` | `backend/main.py`：移除 `_PRIVATE_CHAT_IMAGE_NAME` 中的 `chat_[0-9a-f]{32}\.(?:png\|jpg\|gif\|webp)` 分支 | `test_phase_a_foundation.py -k new_chat_image` | 必红 | **`2 failed`（`rc=1`）**：`DEV_MODE=0/1` 下 `owner.status_code` 为 `404 != 200` | **通过（已拦截）** |
| `M2` | `backend/main.py`：将 `if await _is_referenced_in_any_message(canonical_lower):` 改为 `if False:` | `test_phase_a_foundation.py -k legacy_bare_hex` | 必红 | **`2 failed`（`rc=1`）**：`DEV_MODE=0/1` 下 `owner.headers.get("cache-control")` 为 `None != 'private, no-store'` | **通过（已拦截）** |
| `M2b` | `backend/main.py`：移除 `_LEGACY_BARE_CHAT_IMAGE_NAME` 的 `re.IGNORECASE` 且将 `if basename != basename.lower():` 改为 `if False:` | `test_phase_a_foundation.py -k legacy_bare_hex` | 必红（大小写变体断言失败） | **`2 failed`（`rc=1`）**：`DEV_MODE=0/1` 下请求 `C3C3...C3.png` 返回 `200 != 404` 触发断言失败 | **通过（已拦截）** |
| `M3` | `backend/utils/media.py`：还原 `_process_upload_off_loop` 为无 `while` 循环的单次 `CancelScope(shield=True)` 等待 | `test_phase_a_foundation.py -k double_cancel` | 必红（在 `assert not task.done()` 处确定性失败） | **`1 failed`（`rc=1`，0.15s）**：于 `test_phase_a_foundation.py:263` `assert not task.done()` 处确定性抛 `AssertionError: assert not True` | **通过（已拦截）** |
| `M4` | `frontend/app/login/page.tsx`：将 `<span className="readout">200</span>` 改回 `<b className="readout">200</b>` | `test_phase_a_foundation.py -k no_bold` | 必红 | **`1 failed`（`rc=1`）**：`re.search(r"<b(?=[\s/>])", login)` 命中 `<b` 失败 | **通过（已拦截）** |
| `M5` | `deploy/fiona-backup.sh`：将 `if [ -d "$song_dir" ]; then` 改为 `if false; then` | `test_phase_a_foundation.py -k backup_script` | 必红 | **`1 failed`（`rc=1`）**：`len(song_archives)` 为 `0 != 1` 失败 | **通过（已拦截）** |

---

## 5. 必须修复项

**无（0 项）**。首轮 `04-review.md` 所列 2 项必须修复项均已高质量闭环。

---

## 6. 可优化建议（非阻塞，不构成合入阻碍）

1. **`03-report.md` §5 第 5 条引用数字说明**：`03-report.md` L214 保留了首轮复核时的 23 文件通过数引用（`450 passed` / `28 passed`）；由于 R2 为 `test_legacy_bare_hex_chat_image_enforces_ownership_when_referenced` 增加了 `DEV_MODE=0/1` 双参数化，当前 23 文件与 `NODE_OPTIONS=--no-experimental-strip-types` 实测通过数已分别增至 `451 passed` 与 `29 passed`（报告同节第 1、3 条已正确更新为 `10 passed` 与 `396 passed`）。
2. **`scripts/start-solo.sh` 子进程异常退出码透传**：当前末尾保活循环在任一子进程提前异常退出（如端口冲突）后会触发 `cleanup` 并以 `0` 退出；后续迭代可在检测到子进程先退出时 `wait "$exited_pid"` 透传非零状态码。
3. **`deploy/fiona-backup.sh` 补充 `songs` 打包失败降级单测**：后续可参照 `test_studio_backup.py` 增加一条对 `songs` 注入 `tar` 非零返回值的单测，锁定旧 `fiona-songs-*.tar.gz` 保留与总退出码 `1` 的降级分支。
