# 04 · 独立复核报告 — Fiona / Chloe 技术债清理（L2 高风险权限改动审查）

- 复核日期：2026-12-20
- 基线提交：`45eadb3`（`main`）
- 复核范围：隔离复核副本 `/Users/yangjing/.gemini/antigravity/brain/288936bf-2d8c-468d-9bb9-94940a811069/scratch/review-tech-debt`
- 验收准绳：`docs/tasks/2026-12-20-tech-debt/02-spec.md`

---

## 1. 总体结论

**总体结论：`PASS`**

- 必须修复项（Must-Fix）：**无**（0 项）
- 可选改进项（Optional）：3 项（均不构成安全漏洞或回归风险，不阻塞合入）

经代码逐行审计、攻击面穷举实测（含 macOS APFS 全量 `U+0001..U+10FFFF` Unicode 码位文件系统探测、真实 `uvicorn` 原始 HTTP 套接字攻击向量与 `--root-path` 场景、`HEAD`/`OPTIONS` 存在性侧信道探测）以及前后端测试/变异测试独立复跑，本次修改完全满足 `02-spec.md` 全部白名单、红线、安全边界与功能兼容要求。

---

## 2. 逐条规格验收核对表

### 2.1 白名单、保护文件与红线纪律（`02-spec.md` 硬规矩 §1–§4、验收 §5.1–§5.5）

| 核对项 | 规格要求 | 独立核查证据（命令与实测结果） | 判定 |
| --- | --- | --- | --- |
| 修改/新增文件白名单 | 仅允许修改 9 个指定跟踪文件 + 新增 `backend/tests/test_uploads_security_hardening.py` 及 `docs/tasks/2026-12-20-tech-debt/` 任务文档 | `git status --porcelain --untracked-files=all` 核实跟踪修改文件恰好为 9 个：`.github/workflows/quality.yml`、`CLAUDE.md`、`PLAN.md`、`README.md`、`backend/main.py`、`docs/ARCHITECTURE.md`、`frontend/README.md`、`frontend/package-lock.json`、`frontend/package.json`；新增业务测试文件仅 `backend/tests/test_uploads_security_hardening.py`。无 `.env*`、数据库迁移、`backend/requirements*.txt` 或其他源码改动。 | PASS |
| 既有后端测试零改动 | `git diff -- backend/tests/` 必须为空 | 实跑 `git diff -- backend/tests/ \| wc -c` 输出 `0`。既有测试与 `conftest.py` 一字未改。 | PASS |
| 新增测试自包含与规范 | 无静默 `skip`、无硬编码真实密钥、不依赖 `frontend/node_modules` 或 git 历史、自动清理临时文件 | 逐行审查 `backend/tests/test_uploads_security_hardening.py`（1080 行，共 17 个测试项）：0 处 `skip`/`skipif`/`xfail`；测试密钥均为明显占位值（`uploads-security-test-secret-0123456789abcdef` / `sk-fiona-ci-smoke-test-not-real`）；前端正则核对直接读取 `frontend/lib/generatedImages.ts` 文本且带 `is_file()` 保护，不触碰 `node_modules`；`uploads_env` 与 `uvicorn` 测试均使用 `tmp_path` / `TemporaryDirectory` 并在 `finally` 清理。 | PASS |
| 保护文件 `frontend/AGENTS.md` | 不得被 `next` 构建误改 | 实跑 `git status -- frontend/AGENTS.md` 干净无改动。 | PASS |
| `CLAUDE.md` 字节红线 | 仅等长替换 `16.4.3 -> 16.5.3`，总字节数 `<= 69,300`（精确保持 `69,219`） | 实跑 `wc -c CLAUDE.md` 输出 `69219 CLAUDE.md`；与 `HEAD:CLAUDE.md` 逐字节比对（`len=69219 -> 69219`），全文件仅在字节偏移 `489` 处有 1 个字节差异（`b'ext.js 16.4.3 App Ro'` -> `b'ext.js 16.5.3 App Ro'`）。 | PASS |

### 2.2 `backend/main.py` 安全架构与攻击者视角审查（`02-spec.md` §3、§4.A）

| 审查维度 | 规格与安全要求 | 代码与实测证据 | 判定 |
| --- | --- | --- | --- |
| ASGI `scope["path"]` / `root_path` / `get_route_path` 真实行为 | 统一使用 `starlette.routing.get_route_path(request.scope)`，消除 `request.url.path` 与路由层的不一致 | 在 `backend/.venv`（Starlette `1.3.1`、FastAPI `0.136.1`、Uvicorn `0.47.0`）核查源码：`Mount.matches` 与 `StaticFiles.get_path` 均调用 `get_route_path(scope)`。`main.py` 定义 `_request_route_path` 直接返回 `get_route_path(request.scope)`；全仓扫描 `backend/`（不含 `.venv`/`tests`）确认 `url.path` 残留为 **0 处**。另启动 `uvicorn --root-path /subapp` 实测：带 `root_path` 时鉴权中间件、`_GuardedUploadsStaticFiles` 与 `StaticFiles` 路径解析完全一致（旧 `request.url.path` 在 `--root-path` 下不会剥离前缀，新实现一并消除了该隐患）。 | PASS |
| `app.mount("/uploads", ...)` 移至 L303 后的路由匹配与顺序 | 挂载点移至 `_GuardedUploadsStaticFiles` 定义之后（L303），不得与 19 个业务 router 冲突或被遮蔽 | 加载 `main.app.routes`（共 209 条路由）逐条对 `path_regex` 进行交叉匹配检测：`Mount('/uploads')` 位于索引 `205`（`^/uploads/(?P<path>.*)$`），其余 208 条路由无任何一条匹配 `/uploads`、`/uploads/`、`/uploads/test.png` 或 `/uploads/a/b`（重叠路由数为 `[]`），且全应用除该 `Mount` 外无任何 `.*` 通配路由。 | PASS |
| URL 编码、双编码与特殊分隔符（`%3F`、`%23`、`%2e`、`%2f`、`%5c`、`%00`、`;` 等） | 彻底封堵 `%3F`/`%23` 截断绕过及路径穿越 | Uvicorn 对 `raw_path` 仅做一次百分号解码写入 `scope["path"]`，`StaticFiles.get_path` 不做二次解码。`_classify_upload_route_path` 正向要求单段文件名，显式拒绝空名、`/`、`\`、`?`、`#`、`< 0x20`、`0x7f`、`.`/`..`、`.` 前缀以及 `.` 或空格结尾。实测 `%3F/../`、`%23/../`、`//%3F/../`、`%253F/../`、`%252e%252e/`、`%5c..%5c`、`%00`、`%0a`、`;jsessionid=123`、`;x=1/../` 及扁平 `%3Ffoo`/`%23bar` 全部被拒（已登录 404 + `private, no-store`，匿名 401，绝不到达 `StaticFiles`）。编码规范小写字符（如 `generated_%31...png` 解码为规范名）仍正常走 `"private"` 归属校验，非 owner 返回 404、匿名返回 401。 | PASS |
| 大小写形似名、Unicode `casefold` 与 macOS APFS 文件系统边界 | 仅精确小写 `(?:generated\|reference)_[0-9a-f]{32}\.png` 归为 `"private"`，一切大小写形似名与隐藏文件一律拒绝 | 1) 全仓核查 `UPLOADS_DIR` 写入点（`tools/image_generation.py`、`utils/reference_images.py`、`utils/media.py`）：私有文件仅 `generated_<32hex>.png` 与 `reference_<32hex>.png`，临时文件仅 `.generated_*`、`.reference_*`、`.upload_*`（均以 `.` 开头，被 `name.startswith(".")` 拦截）。<br>2) `name.casefold().startswith(_PRIVATE_CHAT_PREFIXES)` 拦截所有大小写变体（含前缀大写、hex 大写、`.PNG` 大写扩展名）。<br>3) 在本机 macOS APFS（`fs_case_insensitive_alias: True`）实跑全量 `U+0001..U+10FFFF` Unicode 码位探测：前缀/中间忽略字符为 `[]`，单字符替换可命中私有/隐藏文件且被分类为 `"ordinary"` 的别名为 `{}`（0 漏网）。 | PASS |
| `DEV_MODE=1` 回环免鉴权范围收紧 | 仅 `upload_kind == "ordinary"` 可走 `DEV_MODE=1` 回环免鉴权；`private` 与 `rejected` 匿名访问均须返回 401 | `backend/main.py:341-344` 严格限定 `upload_kind == "ordinary"` 才免鉴权并写入 `request.scope[_UPLOADS_AUTH_SCOPE_KEY] = upload_path`；`rejected` 与 `private` 匿名访问均落入鉴权失败返回 `401`（与既有测试兼容），已登录访问 `rejected` 返回 `404 {"detail": "Not Found"}`。 | PASS |
| `HEAD`、`OPTIONS` 等 HTTP 方法与信息泄露（侧信道）检查 | 不因文件是否存在产生状态码/响应体差异 | 实测：<br>1) `HEAD /uploads/generated_...png`：owner 返回 `200`（空响应体、含 `Cache-Control: private, no-store`，带 `?download=1` 时含正确 `Content-Disposition`），非 owner 无论磁盘文件是否存在均由 `require_auth` 直接返回相同 `404`（含 `private, no-store`），匿名返回 `401`。<br>2) `OPTIONS /uploads/generated_...png`：带 `Origin` + `Access-Control-Request-Method` 时由 `CORSMiddleware` 统一返回相同预检 `200`；不带预检头时 `require_auth` 放行 `OPTIONS` 但**不写入** `_UPLOADS_AUTH_SCOPE_KEY`，到达 `_GuardedUploadsStaticFiles` 后在触碰磁盘前即统一返回 `404 {"detail": "Not Found"}` + `Cache-Control: private, no-store`。对存在与不存在的私有文件名响应完全一致，无存在性侧信道。<br>3) 非 `GET`/`HEAD` 方法（如 `POST`）对私有图非 owner 返回 404/401，对普通图由 `StaticFiles` 返回 `405`。 | PASS |
| 响应头 `Cache-Control` 与 `Content-Disposition` | 所有私有图成功与拒绝分支（404）、所有 `rejected` 分支及第二层守卫拒绝分支均带 `Cache-Control: private, no-store`；`?download=1` 带 RFC 5987 `Content-Disposition` | 核对 `main.py` L296（第二层 404）、L392（`rejected_upload` 404）、L395（`private_chat_image` 无权限 404）、L403（`private_chat_image` `call_next` 后置覆盖 200/304/404 等响应）均设置 `Cache-Control: private, no-store`；L404-408 在 `status_code == 200` 且 `download=1` 时设置 `attachment; filename*=UTF-8''<quoted_basename>`。 | PASS |
| 第二层纵深防御 `_GuardedUploadsStaticFiles` 与入口 `pop` | `require_auth` 入口清除外部注入标记；`_GuardedUploadsStaticFiles` 独立校验分类与精确 `canonical` 标记 | `main.py:323` 首行执行 `request.scope.pop(_UPLOADS_AUTH_SCOPE_KEY, None)`；`main.py:288-300` 在 `scope.get("type") == "http"` 时通过 `"/uploads" + get_route_path(scope)` 重新计算 `(kind, canonical)`，若 `kind not in ("private", "ordinary")` 或 `scope.get(_UPLOADS_AUTH_SCOPE_KEY) != canonical` 直接返回 404 JSON（`private, no-store`），`StaticFiles.lookup_path` 调用次数为 0。 | PASS |
| 跨中间件路径一致性 | `_handle_rate_limit_exceeded`、`require_auth`、`private_song_responses`、`private_local_watch` 全部改用 `_request_route_path` | 核对 `main.py` L183、L324、L415、L425 四处全部使用 `_request_route_path(request)`；测试验证 `/songs/%3F/status`、`/songs%3F/status`、`/local-watch/%3F/heartbeat`、`/local-watch%3F/heartbeat`、`/chat-model/test%3F/anything` 均与真实路由判定严格一致，无截断误判。 | PASS |

### 2.3 前端生产依赖升级与锁文件供应链审查（`02-spec.md` §4.B）

| 核对项 | 规格要求 | 独立核查证据 | 判定 |
| --- | --- | --- | --- |
| `frontend/package.json` 最小精确改动 | 仅 `next` 与 `eslint-config-next` 改为精确 `"16.5.3"`（无 `^`），无 `overrides` | `git diff -- frontend/package.json` 仅此 2 行变更；`overrides` / `resolutions` 均为 `None`。 | PASS |
| `frontend/package-lock.json` 供应链与漂移审计 | 无非官方源、无 typosquatting、无异常 `overrides`、无无关大版本漂移 | 写脚本与 `HEAD:frontend/package-lock.json` 全量比对：<br>- `lockfileVersion`: `3 -> 3`，`overrides`: `None`；<br>- 非 `https://registry.npmjs.org/` 的 `resolved` 地址：**0 个**（`[]`）；<br>- 删除包：**0 个**；<br>- 新增包：**12 个**，全部为 `next@16.5.3` 官方直接依赖 `@next/safe-image-optimization@0.0.5` 及其 11 个平台可选包（含官方 `freebsd-wasm` / `webcontainers-wasm` 可选目标）；<br>- 版本变更包：**46 个**，全部围绕三项修复目标及其紧耦合子包：`next` / `eslint-config-next` / `@next/env` / `@next/eslint-plugin-next` / `@next/swc-*`（`16.4.3 -> 16.5.3`）、`@swc/helpers`（`0.5.23 -> 0.5.24`）、`fastq`（`1.20.3 -> 1.20.5`）、`sharp` 及 `@img/sharp-*`（`0.35.5 -> 0.35.6`，libvips `1.3.4 -> 1.3.5`）、`cross-spawn`（`7.0.6 -> 7.1.2`）、`semver`（`sharp/node_modules/semver` `7.8.5 -> 7.8.6`、dev 侧 `7.8.0 -> 7.8.6`、`6.3.1 -> 6.3.2`）。无无关大版本漂移。<br>- 核查 `frontend/node_modules` 实际已安装版本：`next=16.5.3`、`eslint-config-next=16.5.3`、`cross-spawn=7.1.2`、`sharp=0.35.6`、`sharp/node_modules/semver=7.8.6`、`@next/safe-image-optimization=0.0.5`，与锁文件严格一致。 | PASS |
| 前端生产漏洞归零与静态门禁 | `npm audit --omit=dev` 0 漏洞；`lint` 0 errors 且 warnings ≤ 25；`tsc --noEmit` 退出 0；17 条路由冒烟前后逐字节一致 | 独立实跑（设 `npm_config_cache=/tmp/fiona-npm-cache`）：<br>- `npm audit --omit=dev`：`found 0 vulnerabilities`（退出码 0）；<br>- `npm run lint`：`0 errors, 25 warnings`（退出码 0）；<br>- `npx tsc --noEmit`：0 错误（退出码 0）；<br>- `.cache/review/route-before.json` 与 `route-after.json`：长度均为 `9,572` 字节，SHA-256 均为 `ee9fa4d14007ad0f02478d39bd7a37b9a923a02dff3068ad831c7d8bbea5143e`（逐字节完全一致），且核查内部 JSON 结构确认 `errors == []`、`cases` 共 17 条全部 `ok=True`（含 `/`、`/login`、`/history`、`/settings`、`/agents/abc`、`/novels/abc`、`/studio/abc`、`/discuss`、`/novels?embed=1`、`/api/health` 未登录/登录双态），非空集假绿。 | PASS |

### 2.4 CI 配置与 5 份文档同步审查（`02-spec.md` §4.C）

| 核对项 | 规格要求 | 独立核查证据 | 判定 |
| --- | --- | --- | --- |
| `.github/workflows/quality.yml` | 仅第 30 行 `backend` 作业 `timeout-minutes` 从 `15` 改为 `25`，YAML 合法 | 行数 `81 -> 81`，逐行比对仅第 30 行 `timeout-minutes: 15 -> 25`；用 `backend/.venv/bin/python` 执行 `yaml.safe_load` 通过，`parsed["jobs"]["backend"]["timeout-minutes"] == 25`。 | PASS |
| `README.md`、`CLAUDE.md`、`frontend/README.md` | 现行 `Next.js 16.4.3` 等长替换为 `Next.js 16.5.3`；不改历史记录 | 3 份文档均仅改动对应 1 行版本号；全仓检索跟踪文件中剩余 `16.4.3`，仅存在于 `PLAN.md:499,501`（2026-10-27 历史条目）与 `docs/tasks/2026-10-*`/`2026-11-*` 历史任务归档中，无任何现行文档遗漏，历史记录完好未动。 | PASS |
| `docs/ARCHITECTURE.md` | 在 `/uploads/` 安全边界段补充 ASGI 路由路径、扁平文件名与 `_GuardedUploadsStaticFiles` 说明，不改既有讨论群段落 | `git diff -- docs/ARCHITECTURE.md` 仅在 L316 新增 1 段（3 句）说明，上下文原文一字未动；`tests/test_discuss_docs.py` 与 `tests/test_discuss_chat_docs.py` 实跑全绿。 | PASS |
| `PLAN.md` | 文末追加 `## 2026-12-20：技术债清理...` 小节，不改历史条目、不编造未实跑数字 | 实测 `curr_plan.startswith(head_plan) == True`（前 559 行与 `HEAD` 逐字符一致），仅在末尾追加 8 行摘要，验证数字表述为“具体验证数字以最终门禁验收结果为准”。 | PASS |

### 2.5 独立复跑后端测试、真实 Uvicorn 复现与变异测试（`02-spec.md` §5.6）

| 验证项 | 独立执行命令 | 实测结果 | 判定 |
| --- | --- | --- | --- |
| 新增 `/uploads` 安全加固测试 | `cd backend && env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py` | `17 passed, 46 warnings in 6.04s`（0 failed, 0 skipped） | PASS |
| 既有文档/上传/鉴权 13 个测试文件子集 | `cd backend && env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_public_surface.py tests/test_dev_loopback.py tests/test_byok_pending_image_access.py tests/test_upload_metadata.py tests/test_chat_image_generation.py tests/test_chat_image_editing.py tests/test_image_generation.py tests/test_chat_external_references.py tests/test_reference_images.py tests/test_health_and_startup.py tests/test_db_txn_static.py tests/test_discuss_docs.py tests/test_discuss_chat_docs.py` | `453 passed, 46 warnings in 14.01s`（0 failed, 0 skipped） | PASS |
| 修复后真实 `uvicorn` 原始 HTTP 绕过复现脚本 | `cd backend && env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 DASHSCOPE_API_KEY=sk-test-placeholder-not-real .venv/bin/python ../docs/tasks/2026-12-20-tech-debt/verify/repro_uploads_bypass.py "$PWD"` | `fs_case_insensitive_alias: True`，`DEV_MODE=0` 与 `DEV_MODE=1` 下 `SUMMARY: {"non_owner_leaks": 0, "hidden_leaks": 0, "owner_non_canonical_200": 0, "canonical_ok": true}`，`VERDICT: ALL_BLOCKED`（退出码 0） | PASS |
| 15 项全量变异测试（防假绿核验） | `env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 backend/.venv/bin/python docs/tasks/2026-12-20-tech-debt/verify/mut_uploads_security.py "$PWD"` | `BASELINE rc=0 counts={'passed': 17, 'failed': 0, 'error': 0, 'skipped': 0}`；`M1`–`M15`（含曾返修补强的 `M5_drop_qmark_hash_check` `failed=3`）全部 `KILLED_BY_ASSERTION`：`SUMMARY: total=15 killed_by_assertion=15 survived=0 non_assert=0 anchor_missing=0`，`VERDICT: ALL_MUTATIONS_KILLED_BY_ASSERTION`（退出码 0） | PASS |
| 复核员附加对抗测试（`--root-path`、`HEAD`、`OPTIONS`、双编码、分号矩阵参数、全角/NUL） | 临时启动 `uvicorn main:app --root-path /subapp` 发送原始 `http.client` 请求 | `ADVERSARIAL_PROBES_PASSED`：所有 `HEAD`/`OPTIONS`/双编码/矩阵参数/`root_path` 边界全部符合预期，无任何字节泄露或侧信道。 | PASS |

---

## 3. 必须修复项（Must-Fix）

**无**。

---

## 4. 可选改进项（Optional）

以下观察项均不构成漏洞、不违反 `02-spec.md`，不阻塞本次合入，仅作后续演进留档：

1. **`_GuardedUploadsStaticFiles.__call__` 对非 `http` ASGI scope（如 `websocket`）的显式拒绝**：
   - 现状（严格按 `02-spec.md` §4.A.1 L164 实现）：仅在 `scope.get("type") == "http"` 分支做分类与授权标记校验，其余类型透传给 `super().__call__`。由于 `Mount.matches` 同时匹配 `http` 与 `websocket`，向 `/uploads/...` 发起 WebSocket 握手会进入 `StaticFiles.__call__`，由其首行 `assert scope["type"] == "http"` 抛 `AssertionError`（即便在 `python -O` 去断言模式下，也会在 `StaticFiles.get_response` 首行 `scope["method"]` 抛 `KeyError` 而不会触碰磁盘文件，无越权或泄露风险）。
   - 可选优化：未来若重构静态挂载，可在 `scope.get("type") != "http"` 时直接显式关闭连接（如对 `websocket` 发送 `{"type": "websocket.close", "code": 1000}`），避免后台日志出现未捕获 `AssertionError`/`KeyError`。
2. **前端开发期依赖（devDependencies）审计跟踪**：
   - 现状：`npm audit --omit=dev` 生产依赖漏洞已清零（`0 vulnerabilities`），完全达成规格目标；全量 `npm audit`（含 `devDependencies`）仍存在开发工具链（`@typescript-eslint/*`、`zod` 等）告警，按规格禁止在本次引入无关大版本升级或 `overrides`。
   - 可选优化：后续可在独立前端工具链维护任务中跟进 ESLint / TypeScript-ESLint 插件生态上游发布的新版本。
3. **私有图片断点续传（`206 Partial Content`）与下载头细节**：
   - 现状：`require_auth` 对所有 `private_chat_image` 响应无条件覆盖 `Cache-Control: private, no-store`（覆盖 `200`/`206`/`304`/`404`），缓存隐私保护完整；`?download=1` 的 `Content-Disposition` 仅在 `response.status_code == 200` 时附加（保留既有行为）。目前图片体积上限 ≤ 5MB，浏览器直接整文件拉取（`200`），行为完全正常。
