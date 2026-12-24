# 04 独立复核报告：全仓取消旧命名、全面更名为 Chloe（Stage 1）

- 复核时间：2026-12-24 10:36 EST（美东）/ 2026-12-24 23:36 CST（北京）
- 复核对象：`/Users/yangjing/Desktop/ai-workspace/.worktrees/review-chloe-rename`
- 基线提交：`758557b0f9aea26c66c7c9b6836c679713b0fd77`
- 待审补丁 SHA-256：`c444288ec739c42afdb49bcb8a4b9d685b283f8ad1f3321384e3690fdac09250`
- 复核级别：L3 全新上下文独立复核（`Gemini 4 Neon`）
- 复核输入：`.review/02-spec.md`、`.review/diff.patch`、`.review/03-report.md`（仅作待核线索）；未触碰 `chloe-rename` 工作树与 `Fiona` 主仓（仅只读调用后者 `.venv/bin/python`），未读取任何真实 `.env` / `.env.local`。

## 一、最终结论：**`PASS`**

本次全仓命名重构补丁**无任何必须修复的代码或规范缺陷**，满足 `02-spec.md` 全部红线、命名映射表与安全边界：

- 266 逻辑文件（`-M30`：`251 M + 14 R + 1 A`；默认 `-M` 因 `deploy/fiona-backup.service` 相似度 36% 拆作 `D+A`，故 `git diff --name-only` 输出 267 条）全部为机械命名替换与规格要求的兼容性代码/测试，零意外语义改动、零大小写错配、零混拼/拼错、零测试删减或断言削弱。
- 门禁 1、2、3、4、5、6、8、9 全部独立复跑通过；门禁 7 中 `npx tsc --noEmit` 与 `npm run lint -- --max-warnings=38`（0 errors，25 warnings）通过，`npm run build`（默认 Turbopack）在当前复核副本内因 `frontend/node_modules` 为指向外部路径 `.../chloe-rename/frontend/node_modules` 的符号链接被 Turbopack root 安全机制拒绝而退出 1；补充执行 `npx next build --webpack` 编译成功（20/20 静态页面，exit 0）。该项属于**复核副本环境软链限制，非代码缺陷**，建议主控在含实体/APFS 克隆 `node_modules` 的工作树中确认默认 Turbopack `npm run build`。
- Rust/Tauri 桌面端与 CI 工作流已完成逐行人工精读与 Python 结构化交叉核验，零断链、零语法/配置不一致；因本机无 `cargo`，Rust 编译与 Windows `.msi`/`.exe` 打包仍待 Windows CI 验证。
- 7 项独立变异实验（含加密域、广场旧兼容前缀、前端防覆盖与异常处理、本机默认数据路径、备份路径与中文旧译名扫描）**7/7 全部被击杀（exit 1）**。

---

## 二、9 项门禁与额外检查逐条核验表

> 防假绿说明：门禁 1–3 均先核对目标集合非空（计数 > 0），所有退出码直接取目标命令本身、不经管道掩盖。门禁 4 与 5 执行期间已用 `mktemp -d` + `trap` 将 `.review/` 临时移出工作树并在结束后立即移回。

| 门禁 / 检查项 | 独立实测命令 | 前置计数 / 关键输出 | 退出码 | 结论 |
| --- | --- | --- | --- | --- |
| 补丁基线校验 | `git diff --binary 758557b... \| shasum -a 256` | `c444288ec739c42afdb49bcb8a4b9d685b283f8ad1f3321384e3690fdac09250`（与待审哈希完全一致） | 0 | PASS |
| 门禁 1：`docs/tasks/` 不动 | `git ls-files docs/tasks/ \| wc -l`；`git diff --name-only 758557b... -- docs/tasks/` | `tracked_docs_tasks_count=1549`（> 0）；diff 输出为空 | 0 | PASS |
| 门禁 2：文件路径零残留 + 重命名核对 | `git ls-files \| grep -i chloe \| wc -l`；`git ls-files \| grep -i fiona \| grep -v '^docs/tasks/'`；`git diff --name-status -M30 758557b...` | `chloe_ls_files_count=16`（> 0）；`fiona` 命中为空；确认 14 对 `R`（含 `R036 deploy/fiona-backup.service -> deploy/chloe-backup.service`、`R083` `sh`、`R057` `timer`、`R050` `chloe.config.example.json`、`watcher-mac/` 下 10 文件）+ `A backend/tests/test_rename_chloe_identity.py` | 0 | PASS |
| 门禁 3：正文零残留 + `auth.ts` 精确白名单 | `git grep -i chloe \| wc -l`；`git grep -ni fiona -- ':!docs/tasks/' ':!frontend/lib/auth.ts' ':!backend/tests/test_rename_chloe_identity.py'`；`git grep -n '菲欧娜' -- ':!docs/tasks/' ':!backend/tests/test_rename_chloe_identity.py'`；`git grep -ni fiona -- frontend/lib/auth.ts` | `chloe_grep_count=2429`（> 0）；`fiona` 与 `菲欧娜` 白名单外均为 0 命中；`frontend/lib/auth.ts` 中 `fiona` 仅出现在第 6–9、13–16 行（位于第 3–59 行 `BEGIN`/`END legacy storage migration compatibility` 区块内） | 0 | PASS |
| 门禁 4：后端全量 `pytest` | 移出 `.review/` 后 `cd backend && /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -n auto --dist worksteal -q` | **`9134 passed, 864 warnings in 105.86s (0:01:45)`**（0 failed，0 skipped；满足 `>= 9,131`；warnings 为既有 `slowapi`/`pypinyin` DeprecationWarning） | 0 | PASS |
| 门禁 5：10 文件套件（`NODE_OPTIONS=--no-experimental-strip-types`） | 移出 `.review/` 后 `cd backend && NODE_OPTIONS=--no-experimental-strip-types ...pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py ... tests/test_empty_states_studio.py` | **`194 passed, 46 warnings in 32.18s`**（0 failed，0 skipped） | 0 | PASS |
| 门禁 6：后端字节码编译 | `python -m compileall -q backend` | 无报错输出 | 0 | PASS |
| 门禁 7：前端 `tsc` / `lint` / `build` | `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=38 && npm run build` | `tsc`: 通过；`eslint --max-warnings=38`: **0 errors, 25 warnings**（≤ 38）；`next build`（Turbopack）: **失败**——`Could not find the Next.js package`（原因：复核副本 `frontend/node_modules -> /Users/yangjing/Desktop/ai-workspace/.worktrees/chloe-rename/frontend/node_modules` 符号链接指向工作树 root 外，Turbopack 拒绝非 hermetic 解析）。补充 `npx next build --webpack`: `Compiled successfully in 3.0s`，`20/20` 静态页面完成，`webpack_build_exit=0`（已清理 `.next`） | 默认命令 1（补充 webpack 0） | 环境软链受阻（代码无缺陷；建议实机目录确认 Turbopack） |
| 门禁 8：桌面端静态资源校验 | `node desktop/scripts/check-dist-assets.mjs` | `PASS ./style.css`、`PASS ./main.js`、`Desktop dist assets check passed.` | 0 | PASS |
| 门禁 9：macOS 监听端 `swift test`（纯净 env） | `cd watcher-mac && rm -rf .build && env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME="$HOME" TMPDIR="$TMPDIR" swift test` | 构建完成（19.50s）；**`9 tests in 4 suites passed`**（含 CoreGraphics 中英文 Vision OCR 测试 0.236s）+ **`13 tests in 2 suites passed`**（合计 **22/22 通过**）；结束后已 `rm -rf .build` | 0 | PASS |
| 额外：`CLAUDE.md` 字节数与标题顺序 | `wc -c CLAUDE.md`；对比 `git show BASE:CLAUDE.md` 与当前 `^#+` 标题 | `27625` 字节（`<= 30000`）；15 个标题层级与顺序完全保留（仅首行变为 `# Chloe / Chloe 开发上下文`，见可优化项） | 0 | PASS |
| 额外：脚本权限与语法 | `ls -la`；`sh -n deploy/chloe-backup.sh`；`bash -n scripts/start-solo.sh`；`./scripts/start-solo.sh --dry-run` | 均为 `-rwxr-xr-x@`；`sh -n`/`bash -n` 均 exit 0；`--dry-run` exit 0 且默认保留 `backend/local-avatar.db`、`backend/uploads/local-avatar` | 0 | PASS |
| 额外：锁文件约束 | `git diff --name-only BASE -- frontend/package-lock.json backend/requirements.lock`；`git diff BASE -- desktop/package-lock.json` | `frontend/package-lock.json` 与 `backend/requirements.lock` diff 为空；`desktop/package-lock.json` 仅改 2 处 `"name": "chloe-desktop"` | 0 | PASS |
| 额外：前端零粗体红线 | `git diff BASE -- frontend/ \| grep -E '^\+[^+]' \| grep -E 'font-bold\|font-semibold\|font-medium\|font-weight\|fontWeight\|<b>\|<strong>'` | `ZERO_BOLD_HITS` | 0 | PASS |
| 额外：`frontend/app/page.tsx` UTF-8 BOM | Python 比对基线与工作树首 3 字节 | `base_has_bom= True new_has_bom= True` | 0 | PASS |
| 额外：拼写错误 / 混拼 / 大小写一致性 | 正则 `git grep` 扫描 `fionachloe`、`chloefiona`、`CHLOE_[a-z]`、`chloe_[A-Z]`、`fion`、`CLHOE`/`CHOLE`/`CHLOE-`、中文变体；diff 逐行大小写比对 | 全部 0 命中；`Case mismatches: 0` | 0 | PASS |
| 额外：全仓非机械 diff 排查 | Python 规范化 `fiona→chloe`、`菲欧娜→chloe` 后比对全仓全部 hunk | 除 3 处 `菲欧娜`→`Chloe` 前后加空格（`desktop/dist/index.html`、`desktop/src-tauri/src/lib.rs`、`frontend/public/sw.js`）外（以及已单独精读的 `frontend/lib/auth.ts`），**0 处非机械改动**；`backend/` 内 **0 处非机械改动**（注：`analyze.py` 3 处为脚本里大小写 `Chloe` 替换所致） | 0 | PASS |
| 额外：测试删减 / 断言削弱 | 统计 `backend/tests/`（排除新建文件）的 `def test_` 与 `assert ` 增减行数 | `removed_def_test=0`、`added_def_test=0`、`removed_assert=71`、`added_assert=71`（均为旧名→新名等量替换） | 0 | PASS |

---

## 三、强制 Rust / Tauri 桌面端与 CI 人工逐行审查结论

本机无 `cargo`，已对全部 13 个指定文件及辅助配置文件（`desktop/src-tauri/build.rs`、`desktop/src-tauri/capabilities/{default,remote-links}.json`、`desktop/.gitignore`、`desktop/README.md`）完成逐行人工精读与 Python（`tomllib`/`json`/词法括号平衡）交叉核验：

1. **包名与入口一致性（PASS）**：
   - `desktop/src-tauri/Cargo.toml`：`[package] name = "chloe-desktop"`、`authors = ["chloe"]`、`[lib] name = "chloe_desktop_lib"`、`crate-type = ["staticlib", "cdylib", "rlib"]`、`edition = "2021"`。
   - `desktop/src-tauri/src/main.rs`：调用 `chloe_desktop_lib::run()`，与 `[lib] name` 精确一致。
   - `desktop/package.json` 与 `desktop/package-lock.json`（root 与 `packages[""]` 两处）：均为 `"chloe-desktop"`。
2. **Rust 语法与逻辑完整性（PASS）**：
   - `desktop/src-tauri/src/lib.rs`（全 525 行）：括号/花括号/方括号词法平衡 `remaining=0, err=None`（`main.rs` 亦然）；字符串转义、`#[cfg(...)]`、`#[tauri::command]`、生命周期、import、`format!` 占位符、单元测试 `url_tests` 均无语法或语义破损。
   - 5 个 Tauri 命令（`open_logs_dir`、`open_url`、`open_url_in_app`、`probe_backend`、`startup_diagnostics`）在 `lib.rs`（定义与 `generate_handler!`）、`build.rs`、`permissions/open-url.toml` 与 `capabilities/{default,remote-links}.json` 四处集合完全一致，无遗漏或错拼。
   - `chloe_data_dir()` 定义 1 处、调用 4 处（`spawn_tunnel`、`write_startup_log`、`open_logs_dir` 等），无旧 `fiona_data_dir` 残留；Windows 下为 `%APPDATA%\chloe`，非 Windows 下为 `$HOME/.config/chloe`。
   - `find_config()` dev 路径为 `CARGO_MANIFEST_DIR/../chloe.config.json`，安装版路径为 `%APPDATA%\chloe\config.json`，兜底路径为 `exe.ancestors().take(4)/chloe.config.json`，与 `desktop/chloe.config.example.json`、`desktop/.gitignore`、`desktop/dev.ps1`、`desktop/setup.ps1`、`desktop/dist/main.js`、`desktop/README.md` 完全一致。
   - `open_url_in_app` 标题为 `"外部页面 · Chloe"`；`startup_diagnostics` 注释与 `desktop/dist/index.html` 的 `<title>Chloe</title>` / `加载 Chloe 中...` 一致。
3. **Tauri 配置与资源（PASS）**：
   - `desktop/src-tauri/tauri.conf.json`：`"productName": "Chloe"`、`"identifier": "com.chloe.desktop"`、`"targets": ["msi", "nsis"]`、`capabilities: ["default", "remote-links"]`；5 个图标文件全部存在；`frontendDist`（`../dist`）及 `index.html`/`main.js` 均存在。
   - `PUBLIC_TARGET = "https://madchloechat.online"` 与 `capabilities/remote-links.json` 白名单为基线原有域名（非本次误改）。
4. **Windows CI 工作流（PASS）**：
   - `.github/workflows/build-windows-desktop.yml`：`working-directory: desktop`、`node scripts/check-dist-assets.mjs`、`workspaces: desktop/src-tauri`、`npm ci`、`cargo test --manifest-path src-tauri/Cargo.toml`、`npm run build`。
   - 产物上传名 `chloe-desktop-msi`（路径 `desktop/src-tauri/target/release/bundle/msi/*.msi`，`if-no-files-found: error`）与 `chloe-desktop-exe`（路径 `desktop/src-tauri/target/release/bundle/nsis/*.exe`，`if-no-files-found: warn`），与 `desktop/README.md` 和 `tauri.conf.json` 完全对齐。
5. **跨平台待验证**：本机无 `cargo`，需在 Windows/Rust CI 跑通实际编译与打包验证。

---

## 四、重点代码深审与 `test_rename_chloe_identity.py` 防假绿评估

### 1. `frontend/lib/auth.ts`
- **白名单区块**：仅 lines 3–59 位于 `// BEGIN legacy storage migration compatibility` 与 `// END legacy storage migration compatibility` 之间，集中声明 4 个固定旧键与 4 类前缀旧键；经核对基线 `git grep -ni fiona BASE -- frontend/`，无任何遗漏的旧 `localStorage` 键。
- **幂等与防覆盖**：`migrateEntry()` 在 `oldValue === null` 时直接跳过；仅当 `localStorage.getItem(newKey) === null` 时写入旧值（目标已存在包括空串 `""` 时不覆盖），随后无论如何删除 `oldKey`；非匹配键完全不动；4 类前缀互不为彼此前缀，`find()` 无歧义。
- **调用链与异常吞吐**：`ensureAccountIdentity()`、`getUsername()`、`getBalance()` 均在读取前调用 `migrateLegacyStorageKeys()`；`typeof window === "undefined"` 与 `typeof localStorage === "undefined"` 安全早退；外层 `try/catch` 吞掉无痕模式或配额异常（已在 M7 验证去掉即崩溃失败）。
- **代码质量小观察（非阻断）**：`let legacyStorageMigrated = false;` 与 `previouslyMigrated`（`void previouslyMigrated;`）为无实际短路作用的死状态（注释已说明是为确保测试替换 `localStorage` 后无参再调用仍能迁移）。在浏览器正常键数量（<30）下每次扫描开销可忽略，但可在后续清理时移除死变量。

### 2. 后端身份、加密、Cookie、计费与部署
- `backend/byok/crypto.py`：使用 `CHLOE_BYOK_SECRET` / `CHLOE_BYOK_SECRET_PREVIOUS`，`key_id` 使用 `b"chloe:byok:key-id:v1"`，`_aad` 使用 `f"chloe:byok:v1|{username}|{provider}|{base_url or ''}"`，旧域彻底隔离。
- `backend/utils/pseudonym.py` 与 `backend/database.py`：`anonymous_id()` 使用 `b"chloe:pseudonym:v1"`；`database.py` 两处旧兼容 MD5 前缀均为 `"chloe_plaza_"`（第 456、994 行），无残留 `fiona_plaza_`；默认 DB 文件名为 `chloe.db`。
- `backend/auth.py`、`backend/routers/auth.py`、`backend/auth_dep.py`、`backend/main.py`、`backend/routers/me.py`、`frontend/proxy.ts`、`frontend/lib/auth.ts`：全链路统一 `chloe_token` Cookie；开发默认密钥为 `chloe-dev-secret-change-in-prod-xxxxx`。
- `backend/studio/pricing.py`：`brain_price_env()` 返回 `"CHLOE_STUDIO_PRICE_" + ...`；`PRICE_*_ENV` 均为 `CHLOE_STUDIO_PRICE_*`。
- `backend/song/config.py`：`DEFAULT_AIGC_PRODUCER == "Chloe"`，全部环境变量均为 `CHLOE_*`。
- `deploy/chloe-backup.{sh,service,timer}`：变量与路径统一为 `CHLOE_*`、`/etc/chloe/chloe.env`、`/opt/chloe/deploy/chloe-backup.sh`、`User=chloe`、`Group=chloe`、`/var/lib/chloe`、`/var/backups/chloe`、`chloe-backup.service`、`chloe-db-*`/`chloe-uploads-*`/`chloe-studio-*`/`chloe-songs-*`/`.chloe-*`。
- `scripts/start-solo.sh`：全部变量改为 `CHLOE_*`，保留本机真实数据默认路径 `$REPO_ROOT/backend/local-avatar.db` 与 `$REPO_ROOT/backend/uploads/local-avatar`，保留 `+x` 与 `--dry-run`。

### 3. `backend/tests/test_rename_chloe_identity.py` 防假绿评估
- **真实有效性**：未硬编码 `--no-experimental-strip-types`（Gate 4 在未设置该环境变量下同样运行通过）；不依赖 git 历史、外网或真实 `.env`；Node 测试内执行真实 `assert.equal` / `assert.doesNotThrow` 校验并返回 JSON；文件扫描显式 `assert auth_checked` 防止空扫描假绿。
- **与 `03-report.md` 的差异核实（非阻断）**：
  1. `03-report.md` 称门禁 2 在原沙箱因无法写索引仍有 14 条旧路径；在本次已暂存的复核副本中，14 对重命名与新增测试均已入索引，门禁 2 实测通过。
  2. `03-report.md` 称 Swift OCR 测试在原沙箱遇到缓存/Vision 限制；本次纯净 `env -i` 复跑 22/22 一次通过（OCR 0.236s）。
- **轻微可增强边界（非阻断）**：
  1. `_is_excluded_file()` 使用 `if ".db" in lower: return True`，偏宽（若将来出现 `foo.db.py` 会被跳过；当前仓库跟踪文件无命中 `\.db`）。
  2. `_auth_marker_block_violations()` 跳过 `BEGIN`/`END` 区块内全部内容，未限制区块内仅能含映射表字面量（当前人工已核实 lines 3–59 干净）。
  3. `test_backend_chloe_identity_contracts()` 仅源码断言了 `backend/routers/auth.py` 中的 `chloe_token`（人工已核实 `auth_dep.py`、`main.py`、`routers/me.py`、`frontend/proxy.ts`、`frontend/lib/auth.ts` 全部一致）。

---

## 五、独立变异实验明细（7/7 击杀）

> 每次变异后立即执行 `git checkout -- <file>` 还原，全部完成后已核验补丁 SHA-256 不变。

| 编号 | 变异文件与改动 | 运行测试 | 实际失败断言与退出码 | 击杀 |
| --- | --- | --- | --- | --- |
| M1 | `backend/utils/pseudonym.py`：`b"chloe:pseudonym:v1"` → `b"chloe:pseudonym:v2"` | `pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py -k test_backend_chloe_identity_contracts` | `AssertionError: assert 'f2a15acf6d07' == '0e3f386d250e'`，`exit=1` | 是 |
| M2 | `backend/database.py`：两处 `"chloe_plaza_"` → `"other_plaza_"` | 同上 | `assert '"chloe_plaza_"' in ...`，`exit=1` | 是 |
| M3 | `frontend/lib/auth.ts`：去掉 `if (localStorage.getItem(newKey) === null)` 允许覆盖已有目标键 | `pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py -k test_frontend_legacy_storage_migration` | `AssertionError: Expected 'old-fixed-fiona_user' === 'new-fixed-chloe_user'`，`exit=1` | 是 |
| M4 | `scripts/start-solo.sh`：`backend/local-avatar.db` → `backend/chloe.db` | `pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py -k test_backend_chloe_identity_contracts` | `assert 'backend/local-avatar.db' in ...`，`exit=1` | 是 |
| M5 | `deploy/chloe-backup.service`：`/var/backups/chloe` → `/var/backups/legacy` | 同上 | `AssertionError: /var/backups/chloe`，`exit=1` | 是 |
| M6 | 移出 `.review/` 后向 `README.md` 末尾追加 `测试注入菲欧娜` | `pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py -k test_no_active_fiona_filenames_or_content` | `AssertionError: README.md:444: 测试注入菲欧娜`，`exit=1` | 是 |
| M7 | `frontend/lib/auth.ts`：移除 `migrateLegacyStorageKeys()` 的 `try/catch` | `pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py -k test_frontend_legacy_storage_migration` | `AssertionError: Got unwanted exception: throwing getItem`，`exit=1` | 是 |

---

## 六、必须修复项与可优化项

### 必须修复项
- **无**。

### 可优化项（非阻断，可留待后续小整理或 Stage 2）
1. **重复标题文案**：`README.md`、`CLAUDE.md`、`backend/.env.example` 原先的 `Fiona / Chloe` 经机械替换后变成 `# Chloe / Chloe`、`# Chloe / Chloe 开发上下文`、`# Chloe / Chloe 后端环境变量模板`，建议后续顺手简化为单名 `Chloe`。
2. **`frontend/lib/auth.ts` 死状态变量**：`legacyStorageMigrated` 与 `void previouslyMigrated` 无实际短路行为，后续可精简或澄清注释。
3. **`test_rename_chloe_identity.py` 小加固**：将 `if ".db" in lower:` 收紧为匹配 `.db` 后缀（如 `re.search(r"\.db($|-wal$|-shm$|-journal$|\.bak)", lower)`），并可选增加对 `backend/auth_dep.py`、`backend/main.py`、`backend/routers/me.py` 中 `chloe_token` 的一致性断言。
4. **外部环境待确认项**：
   - 在含实体/APFS 克隆 `node_modules`（非跨目录符号链接）的工作树中补跑一次默认 Turbopack `npm run build`；
   - 本机无 `cargo`，桌面端 Rust 编译与 `.msi`/`.exe` 产物待 Windows CI 验证；
   - Stage 2（主仓 `Fiona/ → Chloe/` 目录改名、重建 `.venv`、迁移真实 `.env.local` 键名、兄弟沙箱与 GitHub 网页仓库改名）仍须由用户拍板后执行。

---

## 七、复核结束清理与 SHA-256 校验

- 所有变异文件已通过 `git checkout -- <file>` 完全还原；
- `watcher-mac/.build` 已删除（不存在）；
- `frontend/.next`（webpack 补充构建产物）已删除（不存在）；
- `.review/` 已完整归位并写入本报告；
- 最终补丁哈希校验：`git diff --binary 758557b0f9aea26c66c7c9b6836c679713b0fd77 | shasum -a 256` 输出 **`c444288ec739c42afdb49bcb8a4b9d685b283f8ad1f3321384e3690fdac09250`**，与初始值完全一致；未跟踪文件为空（排除 `.review/`）。
