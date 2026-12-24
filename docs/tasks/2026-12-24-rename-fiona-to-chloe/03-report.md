# 03 交付报告：全仓取消旧命名、全面更名为 Chloe（Stage 1）

- 日期：2026-12-24（美东 EST / 北京 CST）
- 分支：`refactor/rename-fiona-to-chloe`
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/chloe-rename`
- 基线提交：`758557b0f9aea26c66c7c9b6836c679713b0fd77`
- 执行方式：Agent A / B / C / D 按文件不重叠并行完成后，Agent E 串行收口（新增验收测试、零残留扫描与修复、本报告）。

## 一、五代理拆分表

| 代理 | 独占范围 | 任务摘要 |
| --- | --- | --- |
| Agent A | `backend/` 下全部非 `backend/tests/`、非 `backend/novel/README.md` 的文件（含 `backend/.env.example`） | 按统一映射表替换后端生产代码与 `.env.example` 中的旧环境变量前缀、默认 SQLite 文件名、备份/临时目录前缀、线程池/UA/私有属性、品牌文案与 `Fiona` 文本；核对动态前缀 `CHLOE_STUDIO_PRICE_`、`chloe_token` Cookie、BYOK 与匿名化加密域、默认 AIGC 出品方；完成零残留自查。 |
| Agent B | `frontend/`、`desktop/`、`watcher-mac/` | 前端替换旧 localStorage 键、事件/postMessage/通知 tag、请求头与品牌文案，并在 `frontend/lib/auth.ts` 新增一次性幂等迁移函数 `migrateLegacyStorageKeys()` 及精确标记区块；桌面端重命名配置模板并统一包名、Rust 库名、配置目录/文件、Tauri 标识符与打包产物名；macOS 监听端重命名包、模块、可执行目标、测试目录与 launchd plist 标识，并更新文档与脚本。 |
| Agent C | `deploy/`、`scripts/`、`start.ps1`、`.github/`、`.gitignore`、`README.md`、`CLAUDE.md`、`PLAN.md`、`docs/ARCHITECTURE.md`、`docs/DEPLOYMENT.md`、`docs/CYBER_AVATAR_PLATFORM.md`、`backend/novel/README.md`；并按主控扩展兼顾 `THIRD_PARTY_NOTICES.md` | 重命名 `deploy/chloe-backup.{sh,service,timer}` 并更新路径、服务账号、备份与临时文件前缀，保留脚本可执行位；更新个人启动脚本 `scripts/start-solo.sh`（保留本机数据默认路径）与 Windows 启动脚本、安全文档、桌面构建工作流、`.gitignore`；同步 7 份顶层/架构/部署文档，并将 `THIRD_PARTY_NOTICES.md` 中的品牌名改为 Chloe，保持 `CLAUDE.md` 不超过 30,000 字节。 |
| Agent D | `backend/tests/` 下全部既有文件（不含新建的 `test_rename_chloe_identity.py`） | 同步 146 份既有测试与夹具（含 `conftest.py` 与 15 份 studio JSON 夹具）中的旧环境变量、Cookie、SQLite 文件名、备份/临时前缀、部署脚本路径、桌面/监听端标识、品牌文案与旧 localStorage 键，未删减用例、未降低断言强度、未改动 `docs/tasks/`。 |
| Agent E | 新增 `backend/tests/test_rename_chloe_identity.py` 与 `docs/tasks/2026-12-24-rename-fiona-to-chloe/03-report.md`；对 A/B/C/D 的极少数零星遗漏做精准修齐 | 编写三项离线验收测试（零文件名/正文残留、前端旧 localStorage 迁移、后端 Chloe 身份契约）；执行指定 pytest 套件与全仓扫描；精准补齐 5 个活跃文件中 8 处中文旧译名“菲欧娜”为 Chloe（`backend/analyze.py` 3 处、`backend/.env.example` 1 处、`desktop/dist/index.html` 2 处、`desktop/src-tauri/src/lib.rs` 1 处、`frontend/public/sw.js` 1 处），并在测试中加入中文旧译名扫描；撰写本报告。 |

## 二、变更总结

### 1. 修改 / 新增 / 重命名文件清单

统计口径：相对 `main` 的 Git 变更共 280 条路径 = **251 个修改（M）** + **14 个删除（D，全部为重命名前的旧路径）** + **15 个新增（未跟踪，含 14 个重命名目标与 1 个验收测试）**；按最终工作树有效文件计共 266 个（251 修改 + 15 新增/重命名目标）。任务目录中的 `02-spec.md` 为执行前已有规格文件、`03-report.md` 为本报告，均不计入代码改动。由于沙箱不能写入主仓 `.git/worktrees/chloe-rename/index.lock`，A/B/C/D 的指定重命名均通过工作树普通 `mv` 完成：**重命名已完成但 Git 索引未暂存**，在沙箱外执行 `git add -A`（或等效）后 `git ls-files` 与 `git diff --name-status -M main` 才会显示为 `R`。

#### 1.1 重命名（14 对，旧路径 → 新路径）

- `deploy/fiona-backup.sh` → `deploy/chloe-backup.sh`（保持可执行位 `0755`）
- `deploy/fiona-backup.service` → `deploy/chloe-backup.service`
- `deploy/fiona-backup.timer` → `deploy/chloe-backup.timer`
- `desktop/fiona.config.example.json` → `desktop/chloe.config.example.json`
- `watcher-mac/Sources/FionaWatcherCore/CaptureStatus.swift` → `watcher-mac/Sources/ChloeWatcherCore/CaptureStatus.swift`
- `watcher-mac/Sources/FionaWatcherCore/LineProcessing.swift` → `watcher-mac/Sources/ChloeWatcherCore/LineProcessing.swift`
- `watcher-mac/Sources/FionaWatcherCore/OCR.swift` → `watcher-mac/Sources/ChloeWatcherCore/OCR.swift`
- `watcher-mac/Sources/FionaWatcherCore/Scheduling.swift` → `watcher-mac/Sources/ChloeWatcherCore/Scheduling.swift`
- `watcher-mac/Sources/FionaWatcherCore/Watcher.swift` → `watcher-mac/Sources/ChloeWatcherCore/Watcher.swift`
- `watcher-mac/Sources/fiona-watcher/main.swift` → `watcher-mac/Sources/chloe-watcher/main.swift`
- `watcher-mac/Tests/FionaWatcherCoreTests/test_local_watch_logic.swift` → `watcher-mac/Tests/ChloeWatcherCoreTests/test_local_watch_logic.swift`
- `watcher-mac/Tests/FionaWatcherCoreTests/test_local_watch_ocr.swift` → `watcher-mac/Tests/ChloeWatcherCoreTests/test_local_watch_ocr.swift`
- `watcher-mac/Tests/FionaWatcherCoreTests/test_local_watch_scheduling.swift` → `watcher-mac/Tests/ChloeWatcherCoreTests/test_local_watch_scheduling.swift`
- `watcher-mac/launchd/com.fiona.watcher.plist.example` → `watcher-mac/launchd/com.chloe.watcher.plist.example`

#### 1.2 新增（1 个代码文件）

- `backend/tests/test_rename_chloe_identity.py`

#### 1.3 修改（251 个，按区域完整列出）

顶层、CI 与启动脚本（8 个）：

```text
.github/SECURITY.md
.github/workflows/build-windows-desktop.yml
.gitignore
CLAUDE.md
PLAN.md
README.md
THIRD_PARTY_NOTICES.md
scripts/start-solo.sh
```

`docs/`（3 个）：

```text
docs/ARCHITECTURE.md
docs/CYBER_AVATAR_PLATFORM.md
docs/DEPLOYMENT.md
```

`frontend/`（18 个）：

```text
frontend/README.md
frontend/app/page.tsx
frontend/app/shadcn-tailwind.css
frontend/components/LocalWatchSection.tsx
frontend/components/Sidebar.tsx
frontend/components/discuss/DiscussShell.tsx
frontend/components/novel/NovelShell.tsx
frontend/components/novel/NovelWorkbench.tsx
frontend/components/studio/StudioShell.tsx
frontend/lib/auth.ts
frontend/lib/chatModel.ts
frontend/lib/desk.ts
frontend/lib/localWatch.ts
frontend/lib/useAccountIdentity.ts
frontend/lib/useConversations.ts
frontend/next.config.ts
frontend/proxy.ts
frontend/public/sw.js
```

`desktop/`（13 个修改 + 1 个重命名目标已在 1.1 列出）：

```text
desktop/.gitignore
desktop/README.md
desktop/dev.ps1
desktop/dist/index.html
desktop/dist/main.js
desktop/package-lock.json
desktop/package.json
desktop/setup.ps1
desktop/src-tauri/Cargo.toml
desktop/src-tauri/permissions/open-url.toml
desktop/src-tauri/src/lib.rs
desktop/src-tauri/src/main.rs
desktop/src-tauri/tauri.conf.json
```

`watcher-mac/`（4 个修改 + 10 个重命名目标已在 1.1 列出）：

```text
watcher-mac/CaptureStatusTests/test_local_watch_capture_recovery_r4.swift
watcher-mac/CaptureStatusTests/test_local_watch_capture_status.swift
watcher-mac/Package.swift
watcher-mac/README.md
```

`backend/` 非测试生产文件（59 个）：

```text
backend/.env.example
backend/admin_env.py
backend/analyze.py
backend/auth.py
backend/auth_dep.py
backend/byok/client.py
backend/byok/crypto.py
backend/byok/providers.py
backend/byok/store.py
backend/byok/url_safety.py
backend/crisis_model.py
backend/database.py
backend/discuss/billing.py
backend/discuss/config.py
backend/discuss/roles.py
backend/intent_router.py
backend/llm.py
backend/main.py
backend/manage_invites.py
backend/manage_strawberries.py
backend/migrate.py
backend/mode_switcher.py
backend/novel/README.md
backend/novel/billing.py
backend/novel/runner.py
backend/persona.py
backend/rate_limit.py
backend/routers/auth.py
backend/routers/discuss.py
backend/routers/local_watch.py
backend/routers/me.py
backend/routers/novel.py
backend/scripts/eval_crisis_model.py
backend/scripts/strip_upload_metadata.py
backend/scripts/studio_brain_eval.py
backend/seed_invites.py
backend/services/chat_service.py
backend/services/claude_agent.py
backend/services/domestic_agent.py
backend/services/exchange_service.py
backend/song/config.py
backend/song/media.py
backend/song/store.py
backend/studio/assembly_jobs.py
backend/studio/audio.py
backend/studio/brain.py
backend/studio/casting_jobs.py
backend/studio/config.py
backend/studio/pricing.py
backend/studio/providers/image_seedream.py
backend/studio/providers/tts_doubao.py
backend/studio/sources.py
backend/tools/amap_mcp.py
backend/tools/route.py
backend/utils/dotenv_config.py
backend/utils/media.py
backend/utils/pseudonym.py
backend/utils/safe_http.py
backend/utils/slow_pool.py
```

`backend/tests/` 既有测试与夹具（146 个）：

```text
backend/tests/conftest.py
backend/tests/fixtures/studio/brain-20261016-131042.json
backend/tests/fixtures/studio/brain-20261016-131155.json
backend/tests/fixtures/studio/brain-20261016-131229.json
backend/tests/fixtures/studio/brain-20261016-131240.json
backend/tests/fixtures/studio/brain-20261016-131241.json
backend/tests/fixtures/studio/breakdown-20261016-131320.json
backend/tests/fixtures/studio/breakdown-20261016-131406.json
backend/tests/fixtures/studio/breakdown-20261016-131435.json
backend/tests/fixtures/studio/cosyvoice-20261016-131013.json
backend/tests/fixtures/studio/edge-tts-20261016-131017.json
backend/tests/fixtures/studio/seedance-20261016-131134.json
backend/tests/fixtures/studio/seedream-20261016-130936.json
backend/tests/fixtures/studio/seedream-20261016-130949.json
backend/tests/fixtures/studio/seedream-20261016-131010.json
backend/tests/fixtures/studio/wan-20261016-131032.json
backend/tests/test_amap_mcp.py
backend/tests/test_auth_sessions.py
backend/tests/test_beta_admin_scripts.py
backend/tests/test_beta_session_revival.py
backend/tests/test_beta_test_isolation.py
backend/tests/test_byok_api.py
backend/tests/test_byok_chat.py
backend/tests/test_byok_client.py
backend/tests/test_byok_effort.py
backend/tests/test_byok_heartbeat.py
backend/tests/test_byok_image_tool.py
backend/tests/test_byok_planner_r1.py
backend/tests/test_byok_store.py
backend/tests/test_byok_url_safety.py
backend/tests/test_chat_branches.py
backend/tests/test_chat_image_tool.py
backend/tests/test_chat_image_tool_docs.py
backend/tests/test_chat_image_tool_frontend.py
backend/tests/test_chat_vision_model.py
backend/tests/test_claude_agent_client.py
backend/tests/test_claude_agent_docs.py
backend/tests/test_claude_agent_integration.py
backend/tests/test_claude_agent_routing.py
backend/tests/test_claude_agent_runtime.py
backend/tests/test_client_ip_trust.py
backend/tests/test_context_slot_state.py
backend/tests/test_crisis_model.py
backend/tests/test_daily_caps.py
backend/tests/test_desk_contract_frontend.py
backend/tests/test_desk_dock_races_frontend.py
backend/tests/test_desk_logic_frontend.py
backend/tests/test_dev_loopback.py
backend/tests/test_discuss_api.py
backend/tests/test_discuss_billing.py
backend/tests/test_discuss_chat_cards_api.py
backend/tests/test_discuss_chat_claude.py
backend/tests/test_discuss_chat_db.py
backend/tests/test_discuss_chat_docs.py
backend/tests/test_discuss_chat_off_turn.py
backend/tests/test_discuss_chat_platform.py
backend/tests/test_discuss_chat_switches.py
backend/tests/test_discuss_docs.py
backend/tests/test_discuss_frontend_navigation.py
backend/tests/test_discuss_runner.py
backend/tests/test_discuss_ui_api.py
backend/tests/test_early_env_loading.py
backend/tests/test_exchange_isolation.py
backend/tests/test_health_and_startup.py
backend/tests/test_image_generation.py
backend/tests/test_image_planner.py
backend/tests/test_local_watch_backend.py
backend/tests/test_local_watch_backend_r2.py
backend/tests/test_local_watch_capture_backend_r3.py
backend/tests/test_local_watch_capture_backend_r4.py
backend/tests/test_local_watch_docs.py
backend/tests/test_local_watch_frontend.py
backend/tests/test_local_watch_integration.py
backend/tests/test_local_watch_service.py
backend/tests/test_local_watch_swift_capture_r3.py
backend/tests/test_local_watch_swift_initialization.py
backend/tests/test_local_watch_swift_recovery_r4.py
backend/tests/test_local_watch_swift_testing.py
backend/tests/test_migrate_and_backup.py
backend/tests/test_novel_chat.py
backend/tests/test_novel_chat_create.py
backend/tests/test_novel_chat_feedback.py
backend/tests/test_novel_p1_api.py
backend/tests/test_novel_p1_billing.py
backend/tests/test_novel_p1_chaos.py
backend/tests/test_novel_p1_runner.py
backend/tests/test_novel_p21_fix_r1_runner.py
backend/tests/test_novel_p21_service.py
backend/tests/test_novel_p2_api.py
backend/tests/test_novel_r3_alternative_records.py
backend/tests/test_novel_v2_api.py
backend/tests/test_phase_a_foundation.py
backend/tests/test_phase_b1_studio_prep.py
backend/tests/test_phase_b2_storyboard.py
backend/tests/test_phase_b3_assembly.py
backend/tests/test_phase_c1_domestic_agent.py
backend/tests/test_plaza_security.py
backend/tests/test_song_agent_tools.py
backend/tests/test_song_config.py
backend/tests/test_song_frontend.py
backend/tests/test_song_jobs.py
backend/tests/test_song_lyrics_check.py
backend/tests/test_song_media.py
backend/tests/test_song_routes.py
backend/tests/test_song_store.py
backend/tests/test_song_volc.py
backend/tests/test_studio_api.py
backend/tests/test_studio_backup.py
backend/tests/test_studio_brain_budget_api.py
backend/tests/test_studio_brain_core.py
backend/tests/test_studio_brain_orchestration.py
backend/tests/test_studio_brain_r1_provider.py
backend/tests/test_studio_brain_r2_eval.py
backend/tests/test_studio_brain_r2_pricing.py
backend/tests/test_studio_brain_r2_provider.py
backend/tests/test_studio_breakdown_budget.py
backend/tests/test_studio_breakdown_integration.py
backend/tests/test_studio_breakdown_pipeline.py
backend/tests/test_studio_breakdown_plan.py
backend/tests/test_studio_breakdown_r1_integration.py
backend/tests/test_studio_casting_api.py
backend/tests/test_studio_casting_integration.py
backend/tests/test_studio_casting_jobs.py
backend/tests/test_studio_casting_recovery.py
backend/tests/test_studio_cross_review.py
backend/tests/test_studio_deepseek_model.py
backend/tests/test_studio_frontend_components.py
backend/tests/test_studio_frontend_navigation.py
backend/tests/test_studio_frontend_shell.py
backend/tests/test_studio_integration.py
backend/tests/test_studio_kb_api.py
backend/tests/test_studio_media_audio.py
backend/tests/test_studio_media_tts_doubao.py
backend/tests/test_studio_scheduler.py
backend/tests/test_studio_serial_continue.py
backend/tests/test_studio_sources.py
backend/tests/test_studio_sources_readonly_integration.py
backend/tests/test_studio_storage.py
backend/tests/test_studio_store.py
backend/tests/test_studio_wo2_backend.py
backend/tests/test_tts_webkit_prewarm.py
backend/tests/test_ui_closeout_cost_hint.py
backend/tests/test_upload_metadata.py
backend/tests/test_uploads_security_hardening.py
backend/tests/test_weather_daily_cap.py
backend/tests/test_write_cancel_paths_misc.py
```

### 2. 实现功能概要

- **环境变量与默认值**：全仓 `FIONA_*`（含 `CHLOE_STUDIO_PRICE_*`、`CHLOE_DAILY_*` 等动态前缀）统一替换为 `CHLOE_*`，`backend/.env.example` 模板同步；后端不保留旧环境变量兜底。默认 SQLite 文件名改为 `chloe.db`；备份/临时目录前缀统一为 `chloe-db-*`、`chloe-uploads-*`、`chloe-studio-*`、`chloe-songs-*`、`.chloe-*`、`chloe-migration-*`、`chloe-voice-*`、`chloe-render-*`。
- **鉴权、加密域与匿名化**：认证 Cookie 统一为 `chloe_token`；开发模式默认 JWT 密钥改为 `chloe-dev-secret-change-in-prod-xxxxx`；BYOK 使用 `b"chloe:byok:key-id:v1"` 与 `f"chloe:byok:v1|..."` 域分隔；匿名化使用 `b"chloe:pseudonym:v1"`，广场旧兼容 MD5 哈希前缀为 `chloe_plaza_`；`backend/song/config.py` 的 `DEFAULT_AIGC_PRODUCER = "Chloe"`。
- **前端与本地存储迁移**：`frontend/lib/auth.ts` 在精确的 `// BEGIN legacy storage migration compatibility` / `// END legacy storage migration compatibility` 区块内集中保留旧 localStorage 字面量，并导出幂等 `migrateLegacyStorageKeys()`：迁移 4 个固定旧键与 4 类前缀旧键到对应 `chloe*` 键，目标键已存在时不覆盖但仍删除旧键，非匹配键不动，重复执行和在替换/重置 `localStorage` 后无参直接调用均可继续迁移，`getItem`/`setItem`/`removeItem`/`key`/`length` 抛异常时 `try/catch` 静默跳过不崩溃；`ensureAccountIdentity()`、`getUsername()`、`getBalance()` 执行前调用迁移。其余前端使用新的 `chloe*` 键、事件 tag（`chloe-user-changed`、`chloe-studio-close`、`chloe-novel-close`、`chloe-novel-open-settings`、`chloe-discuss-close`、`chloe-local-watch-*`、`chloe-studio-*`）与通知 tag。
- **桌面端**：`desktop/chloe.config.example.json` 重命名完成；`desktop/package.json` 与 `desktop/package-lock.json` 包名改为 `chloe-desktop`（锁文件仅这两处 name）；`Cargo.toml` 库名 `chloe_desktop_lib` 与 `main.rs::chloe_desktop_lib::run()` 一致；`chloe_data_dir()`、配置目录/文件名 `chloe`/`chloe.config.json`、Tauri 标识符 `com.chloe.desktop`、打包产物 `chloe-desktop-msi`/`chloe-desktop-exe` 同步；`desktop/dist/index.html` 标题与加载文案改为 Chloe，`desktop/dist/main.js` 与脚本/文档同步。
- **macOS 监听端**：目录与模块 `ChloeWatcherCore`、`ChloeWatcherCoreTests`、`ChloeWatcherCaptureStatusTests`、`ChloeWatcherMain`，可执行目标 `chloe-watcher`，包名 `ChloeWatcher`，launchd 标签与示例 plist 改为 `com.chloe.watcher` / `com.chloe.watcher.plist.example`；Swift 源码、测试与 README 同步。
- **部署、脚本、CI 与文档**：`deploy/chloe-backup.{sh,service,timer}` 路径统一为 `/etc/chloe/chloe.env`、`/opt/chloe/deploy/chloe-backup.sh`、`User=chloe`、`Group=chloe`、`/var/lib/chloe`、`/var/backups/chloe`，脚本保留可执行位；`scripts/start-solo.sh` 全部使用 `CHLOE_*` 并保留默认数据路径 `$REPO_ROOT/backend/local-avatar.db` 与 `$REPO_ROOT/backend/uploads/local-avatar`，保留可执行位；`start.ps1`、`.github/`、`.gitignore`、7 份顶层与架构/部署文档、`THIRD_PARTY_NOTICES.md` 同步更新；顶层 README 本机示例路径改为 `ai-workspace/Chloe/...`；`CLAUDE.md` 保持 27,625 字节（`<= 30,000`）。
- **中文旧译名清理**：Agent E 精准替换 5 个活跃文件中 8 处“菲欧娜”为 Chloe（`backend/analyze.py` 3 处、`backend/.env.example` 1 处、`desktop/dist/index.html` 2 处、`desktop/src-tauri/src/lib.rs` 1 处、`frontend/public/sw.js` 1 处），并在验收测试中加入中文旧译名扫描，活跃树零残留。
- **测试同步与新增验收测试**：146 份既有测试/夹具按映射表同步命名；新增 `backend/tests/test_rename_chloe_identity.py`，包含：
  1. `test_no_active_fiona_filenames_or_content`：不调用 git，遍历工作树（排除 `.git`、`docs/tasks`、`.venv`、`node_modules`、`.next`、`.build`、`__pycache__`、`uploads`、`studio_data`、`.pytest_cache`、`*.db*`、真实 `.env*`、二进制后缀及测试自身；纳入 `backend/.env.example`），断言文件名/目录名与正文零旧命名；仅允许 `frontend/lib/auth.ts` 精确标记区块内出现旧字面量，区块外任何行均失败；同时扫描中文旧译名。
  2. `test_frontend_legacy_storage_migration`：复用 `test_novel_p2_r1.DRIVER` 与 Node + `frontend/node_modules/typescript`（缺依赖时 `pytest.skip`，不硬编码 `--no-experimental-strip-types`），用 Node `assert` 覆盖固定键、前缀键、目标已存在不覆盖、非匹配键保留、幂等、切换/重置 mock localStorage 后无参再调用、五种 `localStorage` 方法/长度异常不崩溃，最后输出 JSON。
  3. `test_backend_chloe_identity_contracts`：只读离线验证 `CHLOE_BYOK_SECRET` 加解密往返与 `chloe:byok:v1|` AAD/`chloe:byok:key-id:v1` key-id 域分离（旧域无法解密、旧 key-id 被拒且要求重新填写）、`utils.pseudonym.anonymous_id` 的 `chloe:pseudonym:v1` 域与 `chloe_plaza_` 旧哈希前缀、`DEFAULT_AIGC_PRODUCER == "Chloe"`、`deploy/chloe-backup.sh` 存在可执行及 service/timer 的 chloe 路径、`scripts/start-solo.sh` 存在可执行含 `CHLOE_SOLO_USER` 不含 `FIONA_` 且保留本机数据默认路径、`CLAUDE.md <= 30000` 字节、`auth.SECRET_KEY` 不含旧名、`routers/auth.py` 写 `chloe_token` Cookie 且不含旧 Cookie 名。

### 3. 与规格逐项对应

- **§0 四项边界**：
  1. 彻底清空旧环境变量前缀：后端无旧变量兜底；活跃树仅 `frontend/lib/auth.ts` 精确标记区块保留旧 localStorage 迁移字面量，其余零旧命名残留（见测试与扫描）。
  2. 本机目录与 `.env.local` 留待 Stage 2：未移动/修改 `/Users/yangjing/Desktop/ai-workspace/Fiona/` 主仓，未读取/打印/修改 `.env` 或 `.env.local`，未触碰 `chloe-agent-rsi` 等兄弟目录，仅授权修改 `backend/.env.example`。
  3. 历史归档不动：`git diff --name-only main -- docs/tasks/` 为空；仅新增本任务目录内报告（`02-spec.md` 为原有输入，未改动既有 483 份历史归档）。
  4. 桌面端与监听端同步改名：`desktop/` 与 `watcher-mac/` 已完成命名替换；本机无 `cargo`，未编译 Rust，已人工核对 `Cargo.toml`/`main.rs`/`lib.rs`/`tauri.conf.json` 一致性；Swift 端已实际构建运行测试（沙箱内 OCR 测试见下方环境说明）。
  - 基线事实核对：Python 只读使用 `/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python`，未执行 `uv`、未修改 `.venv`；验收测试未硬编码 `--no-experimental-strip-types`；`CLAUDE.md` 为 27,625 字节；`scripts/start-solo.sh` 保留 `$REPO_ROOT/backend/local-avatar.db` 与 `$REPO_ROOT/backend/uploads/local-avatar`；BYOK key-id/AAD 标签直接切到 `chloe:`；未新增任何 GitHub 仓库地址。
- **§1 统一命名映射表**：逐行覆盖全部项——环境变量前缀与动态前缀、Cookie `chloe_token`、开发 JWT 默认密钥、BYOK 加密域分隔、匿名化域分隔与广场旧哈希前缀 `chloe_plaza_`、默认 SQLite 文件名 `chloe.db`、备份/临时目录前缀、线程池/UA/UID/私有属性、前端 localStorage 固定键与前缀键、前端事件/postMessage/通知 tag、本机配置与服务器部署路径/User/Group、部署脚本文件名、桌面端文件名与包名/标识符、macOS 监听端包/目录/目标/标识符、品牌展示文案与 `DEFAULT_AIGC_PRODUCER = "Chloe"`、README 本机示例路径、其他残留大小写对应替换（全仓无新旧名称错误拼接或错误大小写拼写）。中文旧译名也已统一清理。
- **§2 安全与工程红线**：未读取/打印/修改真实 `.env`/`.env.local`；未执行 `git commit`/`git push`/`git checkout`/`uv`/`npm install`；未修改 `frontend/package-lock.json` 与 `backend/requirements.lock`（`git diff --name-only main` 为空），`desktop/package-lock.json` 仅 2 处包名 name；未修改 `docs/tasks/` 既有归档；未在改动中引入粗体（`git diff main` 新增行无 `font-bold`/`font-semibold`/`font-medium`/`font-weight`/`fontWeight`/`<b>`/`<strong>`）；未删减测试或削弱断言；`deploy/chloe-backup.sh` 与 `scripts/start-solo.sh` 保持可执行。
- **§3 五代理任务**：A/B/C/D 独占范围与交付内容见拆分表；Agent C 按主控扩展兼顾 `THIRD_PARTY_NOTICES.md`；Agent E 完成三项验收测试、测试运行、零残留收口、5 个文件中文旧译名补齐与本报告。
- **§4 主控验收门禁（当前本地状态）**：
  1. `git diff --name-only main -- docs/tasks/` → 空（通过）。
  2. `git ls-files | grep -i fiona | grep -v '^docs/tasks/'` → 当前仍输出 14 个旧路径：**重命名完成但索引未暂存**，需主控在沙箱外执行 `git add -A`（或等效）后才会归零并显示 `R`。
  3. `git grep --untracked -ni fiona -- ':!docs/tasks/' ':!frontend/lib/auth.ts' ':!backend/tests/test_rename_chloe_identity.py'` → 空（通过）；中文旧译名扫描同样为空。
  4. 全量 `pytest -n auto --dist worksteal -q` → **9134 passed, 0 failed, 0 skipped**（864 warnings，101.37s，exit 0；满足 >= 9,131 passed 要求；新增验收测试 3 项）。
  5. 指定 10 文件测试套件 → 194 passed，0 failed，0 skipped（通过）。
  6. `python -m compileall -q backend` → 通过。
  7. 前端 `npx tsc --noEmit` → exit 0；`npm run lint -- --max-warnings=38` → 0 errors、25 warnings（≤ 38）；`npm run build` → 构建成功（全部通过）。
  8. `node desktop/scripts/check-dist-assets.mjs` → 通过。
  9. Swift `test`：沙箱内默认无参命令因系统模块缓存目录不可写而被拦截；按规格允许的缓存重定向并配合工作区 `CFFIXED_USER_HOME`/`TMPDIR` 后 **22/22 全部通过**（9 tests in 4 suites + 13 tests in 2 suites）。精确无参 `rm -rf .build && swift test` 仍需在沙箱外复跑，理由见下节环境说明。

### 4. 测试输出摘要

1. 验收测试与 Phase A 基础测试：

```text
cd backend && NODE_OPTIONS=--no-experimental-strip-types /Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m pytest -p no:cacheprovider -q tests/test_rename_chloe_identity.py tests/test_phase_a_foundation.py
13 passed, 46 warnings in 1.86s
```

2. 指定 10 文件相关定位套件（含验收测试）：

```text
tests/test_rename_chloe_identity.py tests/test_phase_a_foundation.py tests/test_phase_b1_studio_prep.py tests/test_phase_b2_storyboard.py tests/test_phase_b3_assembly.py tests/test_phase_c1_domestic_agent.py tests/test_studio_frontend_shell.py tests/test_studio_casting_frontend.py tests/test_studio_kb_frontend.py tests/test_empty_states_studio.py
194 passed, 46 warnings in 29.35s
```

（0 failed，0 skipped；warnings 为 `slowapi` 的 `asyncio.iscoroutinefunction` DeprecationWarning，与本次改动无关。）

3. 额外命名相关回归测试（文档契约、广场、写歌、鉴权、Agent 意图策略、备份、BYOK 存储）：

```text
tests/test_chat_image_tool_docs.py tests/test_claude_agent_docs.py tests/test_discuss_docs.py tests/test_discuss_chat_docs.py tests/test_local_watch_docs.py tests/test_local_watch_capture_docs_r3.py tests/test_plaza_security.py tests/test_song_config.py tests/test_auth_sessions.py tests/test_phase_c2_agent_intent_policy.py tests/test_studio_backup.py tests/test_byok_store.py
163 passed, 46 warnings in 3.03s
```

4. 全仓零残留扫描（使用 `--untracked` 覆盖工作树新文件）：

```text
git grep --untracked -ni fiona -- ':!docs/tasks/' ':!frontend/lib/auth.ts' ':!backend/tests/test_rename_chloe_identity.py'   # 空
git grep --untracked -n "菲欧娜" -- ':!docs/tasks/' ':!backend/tests/test_rename_chloe_identity.py'                        # 空
find . ... -iname '*fiona*'（排除 .git/node_modules/.build/docs/tasks）                                                   # 空
git diff --name-only main -- docs/tasks/                                                                                   # 空
git diff --name-only main -- frontend/package-lock.json backend/requirements.lock                                         # 空
```

`git ls-files | grep -i fiona | grep -v '^docs/tasks/'` 仍有 14 条旧索引路径，原因与待主控操作见第 1 节与第 5 节。

5. 语法、资源与类型检查：

```text
/Users/yangjing/Desktop/ai-workspace/Fiona/backend/.venv/bin/python -m compileall -q backend     # 通过
node desktop/scripts/check-dist-assets.mjs                                                       # PASS ./style.css, PASS ./main.js, Desktop dist assets check passed.
cd frontend && npx tsc --noEmit                                                                  # exit 0
./scripts/start-solo.sh --dry-run                                                                # exit 0，仅输出非敏感开关；CHLOE_SOLO_USER=tester，默认路径保留 backend/local-avatar.db 与 backend/uploads/local-avatar
bash -n scripts/start-solo.sh && sh -n deploy/chloe-backup.sh                                    # 语法通过
```

6. Swift 监听端本地构建/测试环境说明（主控已独立复跑）：

- 精确无参命令 `cd watcher-mac && rm -rf .build && swift test` 在沙箱内被拒绝写入 `/var/folders/.../C/clang/ModuleCache`（`SwiftShims` 编译失败），无法完成构建；这是沙箱文件访问限制，不是代码错误。
- 按规格允许的缓存重定向执行：
  `CLANG_MODULE_CACHE_PATH=$PWD/.build/cache SWIFTPM_MODULECACHE_OVERRIDE=$PWD/.build/cache swift test --cache-path .build/swiftpm-cache --disable-sandbox`
  构建成功；默认沙箱环境下 `ChloeWatcherCaptureStatusTests` 13/13 通过、`ChloeWatcherCoreTests` 8/9，仅 `testRecognizesChineseAndEnglishDrawnByCoreGraphics` 调用 Vision OCR 返回 `.unknownError`。
- 再将 `CFFIXED_USER_HOME` 与 `TMPDIR` 指向工作区内临时目录并以 `--skip-build` 运行：`LocalWatchOCRTests` 12.867s 通过（9 tests in 4 suites），`ChloeWatcherCaptureStatusTests` 与 `ChloeWatcherCaptureRecoveryR4Tests` 通过（13 tests in 2 suites），**合计 22/22 通过、exit 0**；临时缓存目录已清理。该 OCR 测试逻辑与基线一致，仅模块名随监听端重命名，失败源于沙箱内 Vision 服务/缓存限制；在沙箱外按门禁 9 精确复跑预期可直接通过。

7. 主控独立复跑汇总：门禁 1、3、4、5、6、7、8 通过；门禁 9 在规格允许的沙箱缓存重定向下 22/22 通过；门禁 2 仅因沙箱无法写主仓 Git 索引而未显示新路径，需在沙箱外暂存后复核。本机无 `cargo`，桌面端 Rust 编译与 Windows CI 留待外部环境验证。

### 5. 待 Stage 2 执行项与 Stage 1 未触碰范围

**待 Stage 2 / 主控执行：**

1. **Git 索引与提交**：在沙箱外执行 `git add -A`（或等效操作）以登记 14 对重命名和 15 个新增文件，使 `git ls-files | grep -i fiona | grep -v '^docs/tasks/'` 为空并让 `git diff --name-status -M main` 显示 `R`；随后按主控流程提交，并按需在沙箱外复跑精确无参 `swift test` 与 Windows 桌面 CI（全量 pytest、10 文件套件、前端 lint/build 与桌面资源检查已在沙箱内通过）。
2. **本地目录改名**：将本机主仓库目录 `/Users/yangjing/Desktop/ai-workspace/Fiona/` 改名为 `Chloe/`（当前工作树中的示例路径已按规格指向 `Chloe`，但主仓目录尚未移动）。
3. **Python 虚拟环境**：在 `Chloe/` 改名后重建/迁移 `backend/.venv`（本阶段只读使用原 `Fiona/backend/.venv`，未修改）。
4. **环境文件键名迁移**：将本机真实 `.env` / `.env.local` 中的旧环境变量键名批量改为 `CHLOE_*`（本阶段严格未读取/修改真实环境文件，仅更新 `backend/.env.example`）。
5. **外部引用与仓库改名**：更新 `chloe-agent-rsi` 等兄弟沙箱、脚本或外部工具中对 `Fiona/` 目录、旧环境变量、旧 Cookie、旧数据文件名的引用；在 GitHub 网页完成仓库改名并确认 CI/克隆地址。
6. **桌面端与监听端后续验证**：本机无 `cargo`，需在 Windows/Rust CI 环境验证桌面端构建与打包产物名；在沙箱外复跑 `swift test` 门禁并排查 Vision OCR 沙箱环境限制；本机旧浏览器 localStorage 旧键在首次加载新版前端时由 `migrateLegacyStorageKeys()` 自动迁移并删除旧键。

**Stage 1 未触碰范围：**

- 未触碰 `/Users/yangjing/Desktop/ai-workspace/Fiona/` 主仓工作区与源码，未触碰 `chloe-agent-rsi` 等兄弟目录。
- 未读取、打印或修改任何真实 `.env` / `.env.local` 或真实 API Key；仅修改 `backend/.env.example` 模板。
- 未修改 `docs/tasks/` 下任何既有历史归档文件；未修改 `frontend/package-lock.json`、`backend/requirements.lock`；未修改只读虚拟环境 `.venv`。
- 未执行 `git commit`、`git push`、`git checkout`、`uv`、`npm install`；未暂存/提交任何文件（重命名仅通过工作树 `mv` 完成）。
- 未改动本机真实数据库/上传目录内容；`scripts/start-solo.sh` 默认本机数据路径保持 `backend/local-avatar.db` 与 `backend/uploads/local-avatar` 不变。
- 未越界实施 Stage 2 的目录改名、`.venv` 重建、真实 `.env.local` 键名迁移与外部仓库联动。
