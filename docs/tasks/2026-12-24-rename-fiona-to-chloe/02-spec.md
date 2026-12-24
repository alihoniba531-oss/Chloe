# 02 规格说明书：全仓取消 Fiona 命名、全面更名为 Chloe（Stage 1）

- 日期：2026-12-24（美东 EST / 北京 CST）
- 分支：`refactor/rename-fiona-to-chloe`
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/chloe-rename`
- 基线提交：`758557b0f9aea26c66c7c9b6836c679713b0fd77`
- 分级：L3（全仓命名重构，涉及 115 个环境变量、Cookie、加密 AAD/Key ID、前端存储键、桌面端、macOS 监听端、部署脚本、顶层文档与 146 份测试；4 项边界已由用户拍板）

> **并行执行硬规矩（dsh 必须遵守）**
> 本单**必须**使用工作流（`workflow` 工具）并行：先在脚本里用 `parallel()` **同时并发运行 Agent A、Agent B、Agent C、Agent D**（严格按文件不重叠拆分），待四者全部完成后再**串行运行 Agent E**（编写 `test_rename_chloe_identity.py`、执行全仓零残留扫描修复与输出 `03-report.md`）。每个代理的任务说明必须自包含（子代理看不到主会话），且每个代理必须明写：**不得调用 `subagent` / `subagent_fork` / `workflow`**。主代理只做拆分、派发、汇总、白名单检查、门禁自检与报告整理；最终报告开头必须列出完整拆分表。

---

## 0. 用户已拍板的 4 项边界与现状事实

1. **彻底清空 `FIONA_*`**：全仓活跃代码、脚本、文档、测试一律改用 `CHLOE_*` / `chloe_*` / `chloe-*` / `Chloe`；**后端不保留 `FIONA_*` 环境变量兜底回退**。仅在 `frontend/lib/auth.ts` 新增**一次性幂等迁移函数 `migrateLegacyStorageKeys()`**，把老浏览器 `localStorage` 里残留的旧前缀键无感迁到 `chloe*` 并删除旧键（防止老用户掉登录或丢设置）。
2. **本机目录与 `.env.local` 留待 Stage 2**：本工作树阶段**严禁**移动/修改 `/Users/yangjing/Desktop/ai-workspace/Fiona/` 主仓、**严禁**读取或修改 `.env` / `.env.local`、**严禁**修改 `chloe-agent-rsi/` 等兄弟目录。这些由主控在用户验收本工作树并拍板「上线」后统一执行。
3. **保留历史归档不动**：**严禁修改** `docs/tasks/` 下任何既有 483 份历史归档文件（仅允许新建本任务目录 `docs/tasks/2026-12-24-rename-fiona-to-chloe/{02-spec.md,03-report.md,04-review.md}`）。
4. **桌面端与 macOS 监听端一并改名**：`desktop/` 与 `watcher-mac/` 全部改为 Chloe；本机实测 `swift 6.4.2` 可直接运行 `swift test`，本机无 `cargo`（因此 `desktop/src-tauri/` 须格外谨慎手工核对 Rust 语法、模块名与配置一致性）。
5. **现状基线（`758557b`）**：
   - Python 解释器：`/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`（只读使用，严禁运行 `uv` 或修改 `.venv`）
   - 前端 `node_modules` 已 APFS 克隆到工作树；GitHub CI 使用 Node 20，新测试**不得**硬编码 `--no-experimental-strip-types`。
   - `CLAUDE.md` 当前 `27,625` 字节（须保持 `<= 30,000` 字节且完整保留所有受锁小节与末尾标题顺序）。
   - `scripts/start-solo.sh` 默认数据库与上传目录值仍保留 `$REPO_ROOT/backend/local-avatar.db` 与 `$REPO_ROOT/backend/uploads/local-avatar`（仅环境变量名改为 `CHLOE_DB_PATH`、`CHLOE_UPLOADS_DIR` 等，保护本机真实数据路径）。
   - 本仓 `backend/local-avatar.db` 与 `backend/fiona.db` 均不存在 `user_chat_models` 表（无存量 BYOK 密文），因此 `byok/crypto.py` 的 `key-id` / `aad` 标签可直接彻底更名为 `chloe:` 前缀。
   - **重要**：测试与代码中若有 `git grep` 检测，不要把 GitHub 仓库地址（本仓活跃文档中无 `alihoniba531-oss/Fiona.git`）误造出来。

**反驳与停下规则**：你实测到的事实优先于本规格的断言，不符就停下来说明。只有影响「实现什么」（规格矛盾、无法实现）才停；只影响「怎么实现 / 怎么验证」的自行决定并写明理由；任何情况不回滚已完成的工作。

---

## 1. 全仓统一命名映射表（A / B / C / D / E 必须一字不差遵守）

| 类别 | 旧命名 | 新命名 |
| --- | --- | --- |
| 环境变量前缀（全部 115 个及动态前缀） | `FIONA_*`（如 `FIONA_STUDIO_PRICE_*`、`FIONA_DAILY_*`） | `CHLOE_*`（如 `CHLOE_STUDIO_PRICE_*`、`CHLOE_DAILY_*`） |
| 认证 Cookie | `fiona_token` | `chloe_token` |
| Dev JWT 默认密钥 | `fiona-dev-secret-change-in-prod-xxxxx` | `chloe-dev-secret-change-in-prod-xxxxx` |
| BYOK 加密域分隔 | `b"fiona:byok:key-id:v1"` / `f"fiona:byok:v1\|..."` | `b"chloe:byok:key-id:v1"` / `f"chloe:byok:v1\|..."` |
| 匿名化域分隔 / 广场哈希前缀 | `b"fiona:pseudonym:v1"` / `"fiona_plaza_"` | `b"chloe:pseudonym:v1"` / `"chloe_plaza_"` |
| 默认 SQLite 文件名 | `fiona.db` | `chloe.db` |
| 备份文件/临时目录前缀 | `fiona-db-*`、`fiona-uploads-*`、`fiona-studio-*`、`fiona-songs-*`、`.fiona-*`、`fiona-migration-`、`fiona-voice-`、`fiona-render-` | `chloe-db-*`、`chloe-uploads-*`、`chloe-studio-*`、`chloe-songs-*`、`.chloe-*`、`chloe-migration-`、`chloe-voice-`、`chloe-render-` |
| 线程池/UA/UID/私有属性 | `fiona-chat`、`fiona-byok`、`fiona-byok-dns`、`fiona-dns`、`fiona-slow`、`fiona-studio`、`fiona-assistant/0.1`、`_fiona_dev_select_clamped`、`_fiona_active_connection`、`_fiona_deadline_timer` | `chloe-chat`、`chloe-byok`、`chloe-byok-dns`、`chloe-dns`、`chloe-slow`、`chloe-studio`、`chloe-assistant/0.1`、`_chloe_dev_select_clamped`、`_chloe_active_connection`、`_chloe_deadline_timer` |
| 前端 localStorage 固定键 | `fiona_user`、`fiona_balance`、`fiona_image_model`、`fiona_chat_model_rev` | `chloe_user`、`chloe_balance`、`chloe_image_model`、`chloe_chat_model_rev` |
| 前端 localStorage 前缀键 | `fiona.desk.v1:`、`fiona_conversation:`、`fiona_cost_hint_seen:`、`fiona_local_watch_notifications:` | `chloe.desk.v1:`、`chloe_conversation:`、`chloe_cost_hint_seen:`、`chloe_local_watch_notifications:` |
| 前端事件 / postMessage / 通知 tag | `fiona-user-changed`、`fiona-studio-close`、`fiona-novel-close`、`fiona-novel-open-settings`、`fiona-discuss-close`、`fiona-local-watch-`、`fiona-studio-` | `chloe-user-changed`、`chloe-studio-close`、`chloe-novel-close`、`chloe-novel-open-settings`、`chloe-discuss-close`、`chloe-local-watch-`、`chloe-studio-` |
| 本机配置路径与服务器部署路径 | `~/.fiona/watcher.token`、`/etc/fiona/fiona.env`、`/opt/fiona/deploy/fiona-backup.sh`、`/var/lib/fiona`、`/var/backups/fiona`、`User=fiona`、`Group=fiona` | `~/.chloe/watcher.token`、`/etc/chloe/chloe.env`、`/opt/chloe/deploy/chloe-backup.sh`、`/var/lib/chloe`、`/var/backups/chloe`、`User=chloe`、`Group=chloe` |
| 部署脚本文件名 | `deploy/fiona-backup.{sh,service,timer}` | `deploy/chloe-backup.{sh,service,timer}` |
| 桌面端文件名与包名 | `desktop/fiona.config.example.json`、`fiona.config.json`、`fiona-desktop`、`fiona_desktop_lib`、`fiona_data_dir`、`com.fiona.desktop`、`fiona-desktop-msi`、`fiona-desktop-exe` | `desktop/chloe.config.example.json`、`chloe.config.json`、`chloe-desktop`、`chloe_desktop_lib`、`chloe_data_dir`、`com.chloe.desktop`、`chloe-desktop-msi`、`chloe-desktop-exe` |
| macOS 监听端目录、包与标识符 | `FionaWatcher`、`FionaWatcherCore`、`FionaWatcherCoreTests`、`FionaWatcherCaptureStatusTests`、`fiona-watcher`、`FionaWatcherMain`、`com.fiona.watcher.plist.example`、`com.fiona.watcher` | `ChloeWatcher`、`ChloeWatcherCore`、`ChloeWatcherCoreTests`、`ChloeWatcherCaptureStatusTests`、`chloe-watcher`、`ChloeWatcherMain`、`com.chloe.watcher.plist.example`、`com.chloe.watcher` |
| 品牌展示文案与默认 AIGC 出品方 | `Fiona` / `fiona`（含 `DEFAULT_AIGC_PRODUCER = "Fiona"`、`Fiona · 本机提醒`、`Fiona · 工作室提醒`） | `Chloe` / `chloe`（`DEFAULT_AIGC_PRODUCER = "Chloe"`、`Chloe · 本机提醒`、`Chloe · 工作室提醒`） |
| 顶层 README 中的本机示例路径 | `/Users/yangjing/Desktop/ai-workspace/Fiona/...` | `/Users/yangjing/Desktop/ai-workspace/Chloe/...` |

*(注：若在代码中遇到 `Fiona` 与 `fiona` 并存的通用中文提示词，如 `你是 Fiona 平台上的 AI 分身`，统一改为 `你是 Chloe 平台上的 AI 分身`；严禁出现 `FionaChloe` 或错误大小写拼写。)*

---

## 2. 安全与工程红线

- **严禁**读取、打印或修改 `.env` / `.env.local` 或任何真实 API Key。
- **严禁**执行 `git commit`、`git push`、`git checkout`、`uv`、`npm install` 或修改 `frontend/package-lock.json`、`backend/requirements.lock`（允许 `git mv` 仅用于重命名规格内文件/目录）。
- **严禁**修改 `docs/tasks/` 下任何既有历史归档文件。
- **严禁**引入粗体（`font-bold` / `font-semibold` / `font-medium` / `font-weight >= 600` / `<b>` / `<strong>`）。
- **严禁**删减测试或削弱既有断言强度。
- `deploy/chloe-backup.sh`、`scripts/start-solo.sh` 必须保留可执行权限（`chmod +x`）。

---

## 3. 五代理严格不重叠拆分与详细任务说明

### Agent A — 后端生产代码与 `.env.example`
- **独占范围**：`backend/` 下全部非 `backend/tests/`、非 `backend/novel/README.md` 的文件（含 `backend/.env.example`）。
- **任务**：
  1. 按 §1 映射表全面替换全部约 59 份后端生产文件与 `.env.example` 中的 `FIONA_*`、`fiona_*`、`fiona-*`、`fiona:`、`fiona.db`、`_fiona_*`、`Fiona` → 对应 `CHLOE` / `Chloe` / `chloe` 命名。
  2. 核对 `backend/studio/pricing.py` 的 `brain_price_env` 动态前缀返回 `"CHLOE_STUDIO_PRICE_"`。
  3. 核对 `backend/main.py`、`backend/auth_dep.py`、`backend/routers/auth.py`、`backend/routers/me.py` 全部统一使用 `"chloe_token"`。
  4. 核对 `backend/byok/crypto.py`、`backend/utils/pseudonym.py`、`backend/song/config.py` 全部统一使用 `chloe:` / `"Chloe"`。
  5. 确认完成后用 `grep -rni fiona backend --exclude-dir=tests --exclude-dir=__pycache__ --exclude-dir=.venv --exclude-dir=uploads --exclude-dir=studio_data --exclude='*.db*' --exclude='.env' --exclude='.env.local' --exclude='README.md'` 返回零命中。
  6. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent B — 前端、桌面端与 macOS 监听端
- **独占范围**：`frontend/`、`desktop/`、`watcher-mac/`。
- **任务**：
  1. **`frontend/`**：
     - 按 §1 映射表全面替换全部命中文件（含 `frontend/README.md`、`frontend/next.config.ts`、`frontend/app/shadcn-tailwind.css`、`frontend/app/page.tsx`、`frontend/components/**`、`frontend/lib/**`），注意 `frontend/app/page.tsx` 若含 UTF-8 BOM 请保留原编码格式！
     - 在 `frontend/lib/auth.ts` 新增并导出一次性幂等迁移函数 `migrateLegacyStorageKeys()`（在 `ensureAccountIdentity()` 和 `getUsername()` 浏览器端执行前调用）：
       - 使用模块级变量 `let legacyStorageMigrated = false;`（同时当测试环境切换 `localStorage` 时可显式直接调用 `migrateLegacyStorageKeys()` 强制迁移——不要因为测试反复调用导致第二次跳过，或者只在函数里直接扫描并迁移：实际上 `localStorage.length` 很小（通常 <30 键），但为兼顾生产性能和测试，可按固定键表 `LEGACY_FIXED_KEYS` + 遍历 `localStorage.key(i)` 匹配 `LEGACY_PREFIX_MAP`；如果 `typeof window === "undefined"` 或 `typeof localStorage === "undefined"` 直接返回；使用 `try/catch` 保护无痕模式 `localStorage` 异常！）；
       - 为避免被「零残留」检查误报，允许在 `frontend/lib/auth.ts` 的 `migrateLegacyStorageKeys()` 块内集中声明旧前缀映射常量（例如 `const LEGACY_PREFIX = "fi" + "ona"` 或直接保留清晰字面量并在白名单注释标明 `// 仅用于一次性迁移老浏览器 localStorage`，推荐**直接清晰字面量**并限定集中在该函数/映射表中，方便人类审计，同时 `test_rename_chloe_identity.py` 精确允许该映射区！）。
       - 固定键映射：`fiona_user`→`chloe_user`、`fiona_balance`→`chloe_balance`、`fiona_image_model`→`chloe_image_model`、`fiona_chat_model_rev`→`chloe_chat_model_rev`；
       - 前缀映射：`fiona.desk.v1:`→`chloe.desk.v1:`、`fiona_conversation:`→`chloe_conversation:`、`fiona_cost_hint_seen:`→`chloe_cost_hint_seen:`、`fiona_local_watch_notifications:`→`chloe_local_watch_notifications:`；
       - 迁移规则：**若目标 `chloe*` 键尚不存在（`localStorage.getItem(newKey) === null`）则写入旧值，然后无论目标是否已存在都删除旧键 `localStorage.removeItem(oldKey)`**；严禁删除或修改非匹配键！
     - 检查所有修改的前端文件**零粗体命中**。
  2. **`desktop/`**：
     - `git mv desktop/fiona.config.example.json desktop/chloe.config.example.json`；
     - 按 §1 映射表更新 `desktop/package.json`、`desktop/package-lock.json`（仅 `"name": "chloe-desktop"` 两处）、`desktop/src-tauri/Cargo.toml`、`desktop/src-tauri/src/main.rs`、`desktop/src-tauri/src/lib.rs`（注意 `Cargo.toml` 的 `[lib] name = "chloe_desktop_lib"` 与 `main.rs` 的 `chloe_desktop_lib::run()` 严格一致，函数名 `chloe_data_dir()`、配置目录 `"chloe"`、配置文件 `"chloe.config.json"` 全部一致！）、`desktop/src-tauri/tauri.conf.json`（`"identifier": "com.chloe.desktop"`）、`desktop/src-tauri/permissions/open-url.toml`、`desktop/dist/main.js`、`desktop/dev.ps1`、`desktop/setup.ps1`、`desktop/README.md`。
  3. **`watcher-mac/`**：
     - 使用 `git mv` 重命名目录与文件：
       - `watcher-mac/Sources/FionaWatcherCore` → `watcher-mac/Sources/ChloeWatcherCore`
       - `watcher-mac/Sources/fiona-watcher` → `watcher-mac/Sources/chloe-watcher`
       - `watcher-mac/Tests/FionaWatcherCoreTests` → `watcher-mac/Tests/ChloeWatcherCoreTests`
       - `watcher-mac/launchd/com.fiona.watcher.plist.example` → `watcher-mac/launchd/com.chloe.watcher.plist.example`
     - 更新 `Package.swift`、全部 `.swift` 文件（含 `CaptureStatusTests/`）、`watcher-mac/README.md`、`com.chloe.watcher.plist.example`；
     - 执行 `cd watcher-mac && rm -rf .build && swift test` 确认全部通过（若沙箱编译缓存受限，设 `CLANG_MODULE_CACHE_PATH` / `SWIFTPM_MODULECACHE_OVERRIDE` 指向 `.build/cache` 并加 `--cache-path .build/swiftpm-cache --disable-sandbox`）。
  4. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent C — 部署、脚本、CI、`.gitignore` 与顶层文档
- **独占范围**：`deploy/`、`scripts/`、`start.ps1`、`.github/`、`.gitignore`、`README.md`、`CLAUDE.md`、`PLAN.md`、`docs/ARCHITECTURE.md`、`docs/DEPLOYMENT.md`、`docs/CYBER_AVATAR_PLATFORM.md`、`backend/novel/README.md`。
- **任务**：
  1. `git mv` 重命名：
     - `deploy/fiona-backup.sh` → `deploy/chloe-backup.sh`（保持 `+x`）
     - `deploy/fiona-backup.service` → `deploy/chloe-backup.service`
     - `deploy/fiona-backup.timer` → `deploy/chloe-backup.timer`
     并更新三个文件内全部变量、路径、服务名、备份前缀与临时目录前缀为 `CHLOE_*` / `chloe` / `chloe-*` / `.chloe-*`。
  2. 更新 `scripts/start-solo.sh`（全部 `FIONA_*` → `CHLOE_*`，保留 `$REPO_ROOT/backend/local-avatar.db` 和 `$REPO_ROOT/backend/uploads/local-avatar` 默认值且保持 `+x`）、`start.ps1`、`.github/SECURITY.md`、`.github/workflows/build-windows-desktop.yml`、`.gitignore`。
  3. 更新全部 7 份顶层文档（`README.md`、`CLAUDE.md`、`PLAN.md`、`docs/ARCHITECTURE.md`、`docs/DEPLOYMENT.md`、`docs/CYBER_AVATAR_PLATFORM.md`、`backend/novel/README.md`）；确保 `CLAUDE.md` 仍 `<= 30,000` 字节，所有标题顺序与受锁小节完整保留。
  4. 确认 `git grep -ni fiona -- deploy/ scripts/ start.ps1 .github/ .gitignore README.md CLAUDE.md PLAN.md docs/ARCHITECTURE.md docs/DEPLOYMENT.md docs/CYBER_AVATAR_PLATFORM.md backend/novel/README.md` 零命中。
  5. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent D — 后端 146 份既有测试文件命名同步更新
- **独占范围**：`backend/tests/` 下全部既有文件（不含新建的 `test_rename_chloe_identity.py`）。
- **任务**：
  1. 按 §1 映射表批量且精准地同步全部既有测试文件中的 `FIONA_*`、`fiona_*`、`fiona-*`、`fiona:`、`fiona.db`、`fiona.config.json`、`fiona.desk.v1:`、`deploy/fiona-backup.sh`、`.fiona-*`、`~/.fiona/`、`Fiona` → 对应 `CHLOE` / `Chloe` / `chloe` 命名。
  2. 注意特殊文件：
     - `test_phase_a_foundation.py`（备份脚本路径与 `chloe-db-*` / `chloe-uploads-*` / `chloe-songs-*` / `.chloe-*`、`scripts/start-solo.sh`）
     - `test_phase_c1_domestic_agent.py` / `test_phase_c2_intent_policy.py` / `test_phase_b1_studio_prep.py` / `test_phase_b2_storyboard.py` / `test_phase_b3_assembly.py`
     - `test_studio_*.py`、`test_song_*.py`、`test_novel_*.py`、`test_discuss_*.py`、`test_byok_*.py`、`test_local_watch*.py`、`test_empty_states_*.py`、`conftest.py` 等全部 146 个命中文件。
  3. **严禁删减测试用例、严禁放宽断言强度、严禁修改 `docs/tasks/`**。
  4. 完成后确认 `grep -rni fiona backend/tests --exclude-dir=__pycache__` 零命中。
  5. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

### Agent E — 串行收口：验收测试、全仓残留清零与报告（待 A/B/C/D 全部完成后执行）
- **独占范围**：新增 `backend/tests/test_rename_chloe_identity.py` 与 `docs/tasks/2026-12-24-rename-fiona-to-chloe/03-report.md`（若发现 A/B/C/D 遗漏的极少数零星残留或测试失败，允许直接精准修齐）。
- **任务**：
  1. 编写 `backend/tests/test_rename_chloe_identity.py`（纯离线、零外网、零 git 历史依赖、不读 `.env`/仓外文件、不硬编码 `--no-experimental-strip-types`）：
     - `test_no_active_fiona_filenames_or_content`：遍历仓库根目录（排除 `.git`、`docs/tasks`、`.venv`、`node_modules`、`.next`、`.build`、`__pycache__`、`uploads`、`studio_data`、`*.db*`、`.env*`、常见二进制后缀、`test_rename_chloe_identity.py` 自身；且对 `frontend/lib/auth.ts` 仅允许 `migrateLegacyStorageKeys` 映射表所在区间出现旧键字面量，其余行严禁出现 `fiona`），断言零文件名命中、零正文残留命中！
     - `test_frontend_legacy_storage_migration`：使用 `test_novel_p2_r1.DRIVER`（缺 `node`/`node_modules` 时 `skip`），验证 `migrateLegacyStorageKeys()` 把 4 个固定旧键和 4 类前缀旧键迁移到 `chloe*` 并删除旧键、目标键已存在时不覆盖、非匹配键不动、重复执行幂等、`localStorage` 抛异常时不崩溃。
     - `test_backend_chloe_identity_contracts`：验证 `CHLOE_BYOK_SECRET` 加密/解密与 `chloe:byok:v1|` 域分离、`utils.pseudonym.anonymous_id` 使用 `chloe:pseudonym:v1`、`song.config.DEFAULT_AIGC_PRODUCER == "Chloe"`、`deploy/chloe-backup.sh` 存在可执行、`scripts/start-solo.sh` 存在可执行且含 `CHLOE_SOLO_USER` 不含 `FIONA_`、`CLAUDE.md` 字节数 `<= 30000`、`auth.SECRET_KEY` 不含 `fiona`、`routers/auth.py` 写 `chloe_token` Cookie。
  2. 先跑 `backend/tests/test_rename_chloe_identity.py`、`test_phase_a_foundation.py` 和相关失败定位测试（若有残留立即修齐）。
  3. 撰写中文交付报告 `docs/tasks/2026-12-24-rename-fiona-to-chloe/03-report.md`，开头列 5 代理拆分表 + 变更总结五项（修改/新增/重命名文件清单、实现功能、与规格逐项对应、测试输出摘要、待 Stage 2 执行项：本地目录 `Fiona/ → Chloe/`、重建 `.venv`、迁移 `.env.local` 键名、更新兄弟沙箱引用与 GitHub 网页改名）。
  4. **禁止调用 `subagent` / `subagent_fork` / `workflow`**。

---

## 4. 主控验收命令（沙箱外独立复跑）

1. `git diff --name-only main -- docs/tasks/`（必须为空）
2. `git ls-files | grep -i fiona | grep -v '^docs/tasks/'`（必须为空）
3. `git grep -ni fiona -- ':!docs/tasks/' ':!frontend/lib/auth.ts' ':!backend/tests/test_rename_chloe_identity.py'`（必须为空）
4. `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -n auto --dist worksteal -q`（必须 `>= 9,131 passed, 0 failed, 0 skipped`）
5. `cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py tests/test_phase_a_foundation.py tests/test_phase_b1_studio_prep.py tests/test_phase_b2_storyboard.py tests/test_phase_b3_assembly.py tests/test_phase_c1_domestic_agent.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py tests/test_empty_states_studio.py`（必须 `0 failed, 0 skipped`）
6. `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q backend`
7. `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build`
8. `node desktop/scripts/check-dist-assets.mjs`
9. `cd watcher-mac && rm -rf .build && swift test`
