# 04 · 独立复核报告（L2 审查）— 路线 A 第一批：CI 止血提速、后端依赖锁定与废弃 3D 依赖清理

- **复核时间**：本机美东 `2026-12-20 12:44 EST (UTC-0500)` / 北京时间 `2026-12-21 01:44 CST (UTC+0800)`
- **基线提交**：`466fc626ef59760e4d8614354adea71e5d139e4e`（`main`）
- **验收准绳**：`docs/tasks/2026-12-20-ci-lock-slim/02-spec.md` + `docs/tasks/2026-12-20-ci-lock-slim/05-fix-gate-r1.md`
- **工作树 Diff 校验**：实测 `git diff` SHA-256 为 `388610b6123fab82a82070e62872445a957eac293b34ba32b09a54f57afd720e`，与 `.cache/review/diff.patch` 逐字节完全一致。

---

## 1. 总体结论

**判定：`PASS`**

经在隔离复核副本内对全部变更代码、锁文件、CI 工作流、文档红线进行逐行审查，并独立复跑后端单测、15 项安全变异测试、依赖一致性与漏洞审计、前端依赖审计/Lint/TypeScript 类型检查及 17 条路由冒烟前后快照比对，所有验收项均满足 `02-spec.md` 与 `05-fix-gate-r1.md` 要求，**无任何必须修复项（Must-Fix）**。

---

## 2. 逐条规格验收核对表

| 编号 | 规格来源与验收要求 | 判定 | 独立核验方法与实测证据 |
| --- | --- | --- | --- |
| 01 | **白名单核查**（`02-spec.md` 硬规矩 1 + `05-fix-gate-r1.md` 扩白名单） | PASS | `git status --porcelain --untracked-files=all` 与 `git diff --name-status` 核实：已跟踪变更仅 10 个文件（`.github/workflows/quality.yml`、`PLAN.md`、`README.md`、`backend/requirements-dev.txt`、`backend/tests/test_studio_casting_jobs.py` [R1 授权]、`backend/tests/test_uploads_security_hardening.py`、`docs/DEPLOYMENT.md`、`frontend/components/SolarSystem3D.tsx` [删除]、`frontend/package-lock.json`、`frontend/package.json`），新增业务锁文件仅 `backend/requirements.lock`，其余未跟踪文件均为 `docs/tasks/2026-12-20-ci-lock-slim/*` 与 `.cache/review/*` 复核证据，严格 ⊆ 授权白名单。 |
| 02 | **严格禁区核查**（`02-spec.md` 硬规矩 2 + `05-fix-gate-r1.md`） | PASS | `git diff -- backend/main.py backend/requirements.txt CLAUDE.md frontend/AGENTS.md frontend/components/Earth3D.tsx frontend/public/textures frontend/proxy.ts backend/studio` 输出为空；`git diff -- backend/tests/ ':!backend/tests/test_uploads_security_hardening.py' ':!backend/tests/test_studio_casting_jobs.py'` 输出为空；`wc -c CLAUDE.md` 精确为 `69219` 字节（`<= 69300`）。 |
| 03 | **§3.A.1** `_invoke_asgi` 修复 `http.disconnect` 过早触发问题，符合 ASGI 3.0 语义且无挂起/吞异常风险 | PASS | 代码审查 L117–143 并对照 `starlette==1.11.2` 的 `FileResponse.__call__` 与 `BaseHTTPMiddleware.__call__` 源码：首次 `receive()` 返回 `http.request`（`more_body: False`），后续 `receive()` 先 `await disconnect_event.wait()`，符合 ASGI 3.0 连接保持活跃期的阻塞规范；`FileResponse` 在 `stream_file()` 完成后自行调用 `task_group.cancel_scope.cancel()` 取消监听协程，外层 `try ... finally: disconnect_event.set()` 不含 `except`（异常原样上抛、不吞异常）并在 `app()` 返回后兜底置位（无死锁/挂起风险）。 |
| 04 | **§3.A.2** `test_rate_limit_exceeded_handler_uses_route_path` 移除旧版截断 bug 断言并新增 `root_path="/subapp"` 双路径断言，击杀 `M15` | PASS | 代码审查 L1130–1173：已移除依赖 Starlette 1.3.1 `%3F` 截断 bug 的 `assert request.url.path == "/chat-model/test"`，完整保留 `truncated_target` 与回退 `_rate_limit_exceeded_handler` 返回 429 断言；新增 `/subapp/chat-model/test` 与 `/subapp/chat-model/test/`（`root_path="/subapp"`）断言 `request.url.path == path`、`main._request_route_path(request)` 剥离前缀、返回 `200` + `{"ok": False, "message": "操作太频繁，请稍后再试"}` + `cache-control == "private, no-store"`。实跑变异 `M15` 稳定 `KILLED_BY_ASSERTION`（`failed=1`）。 |
| 05 | **§3.A.3** `test_route_path_consistency_for_songs_and_local_watch` 保留 `%3F` 用例并新增 `root_path="/subapp"` 用例，击杀 `M13` / `M14` | PASS | 代码审查 L1088–1128：原 `%3F` 用例完整保留；新增 `/subapp/songs/status`（断言 `401` + `private, no-store`）与 `FIONA_LOCAL_WATCH=0` 下 `/subapp/local-watch/heartbeat`（断言 `404` + `{"detail": "Not Found"}` + `private, no-store`）。实跑变异 `M13`、`M14` 在双版本下均稳定 `KILLED_BY_ASSERTION`（各 `failed=1`）。 |
| 06 | **§3.A.4** 新增 `test_uploads_root_path_isolation` 验证 `root_path="/subapp"` 下跨账号隔离、属主读取与大写形似名拦截，击杀 `M1` | PASS | 代码审查 L1033–1085：清空 `static_spy` 并播种 `GEN_NAME` 后，验证 `OTHER` 返回 `404` `{"detail": "图片不存在或无权访问"}` + `private, no-store` + `static_spy == []`；`OWNER` 返回 `200` + `content == PRIVATE_BYTES` + `static_spy[-1]["auth"] == GEN_URL`；`OTHER` 请求 `/subapp/uploads/GENERATED_{GEN_HEX}.png` 返回 `404` `{"detail": "Not Found"}` + `private, no-store` + 不泄露 `PRIVATE_BYTES` + `len(static_spy)` 未增加。实跑变异 `M1` 稳定 `KILLED_BY_ASSERTION`（`1.11.2` 下 `failed=6`，`1.3.1` 下 `failed=5`）。 |
| 07 | **§3.A.5 & 变异门禁** 独立复跑 `test_uploads_security_hardening.py` 与 `mut_uploads_security.py` | PASS | 独立实跑 `pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py` → `18 passed, 46 warnings in 9.16s`（0 failed, 0 skipped）；独立实跑 `mut_uploads_security.py "$REVIEW"` → `BASELINE 18 passed`、`total=15 killed_by_assertion=15 survived=0 non_assert=0 anchor_missing=0`（`VERDICT: ALL_MUTATIONS_KILLED_BY_ASSERTION`），并与 `.cache/review/01-mutations-starlette-1.11.2.txt`、`02-mutations-starlette-1.3.1.txt` 双版本输出核对一致。 |
| 08 | **R1 门禁返修**（`05-fix-gate-r1.md`）`test_studio_casting_jobs.py` 消除并行等待竞态且不削弱既有断言 | PASS | 代码审查 L531–554：仅改动 L541–544 等待循环（从轮询内存回调 `if paid["calls"]["image"]:` 改为轮询 SQLite 状态 `if (await job_row(job["id"]))["status"] == "succeeded":`，上限 `200 * 0.01s`）；L545–549 的 4 条断言逐字未动。独立实跑串行 `30 passed in 0.52s`，`-n 4` 并行 `30 passed in 1.64s`（0 failed, 0 skipped）。 |
| 09 | **§3.B.1** `backend/requirements.lock` 完整覆盖 `requirements.txt`、跨平台 marker 正确、0 已知漏洞 | PASS | 编程逐项校验：`requirements.txt` 全部 20 项直接依赖及 `uvicorn[standard]==0.47.0` 全部 9 项标准 extra 均在 `requirements.lock`（192 行、64 个锁定包）中匹配版本约束（含 `starlette==1.11.2`、`fastapi==0.136.1`、`uvicorn==0.47.0`、`anyio==4.16.0`、`httpx==0.29.0`）；含 `win32`（`colorama`、`uvloop`）、`emscripten`（`httpcore2`、`httpx2-jsfetch`、`truststore`）、`PyPy`（`cffi`、`pycparser`、`uvloop`）、`cygwin`（`uvloop`）共 7 条跨平台 marker。独立实跑 `pip check` → `No broken requirements found.`；`pip_audit -r requirements.lock --progress-spinner off` → `No known vulnerabilities found`。 |
| 10 | **§3.B.2** `backend/requirements-dev.txt` 精确钉死 4 个开发依赖版本 | PASS | 核对文件内容精确为 `pytest==9.2.0`、`pytest-xdist==3.9.0`、`httpx==0.29.0`、`pip-audit==2.10.1`。 |
| 11 | **§3.B.3** `.github/workflows/quality.yml` 仅改 `backend` 作业、Node + `npm ci` 路径正确、并行测试与锁文件审计 | PASS | PyYAML 解析通过；`desktop-assets` 与 `frontend` 作业零改动；`backend.timeout-minutes` 保持 `25`；`actions/setup-node@v4`（`node-version: 20`、`cache: npm`、`cache-dependency-path: frontend/package-lock.json`）与 `actions/setup-python@v5`（`cache-dependency-path` 指向 `backend/requirements.lock` 与 `backend/requirements-dev.txt`）均相对仓库根目录解析；`Install frontend dependencies` 显式设置步级 `working-directory: frontend` 正确覆盖 job 级 `defaults.run.working-directory: backend`；`Install dependencies`、`Tests`（`python -m pytest -n auto -q`）、`Vulnerability audit`（`pip_audit -r requirements.lock --progress-spinner off`）均在 `backend` 下执行。 |
| 12 | **§3.B.4 & 文档门禁** `README.md`、`docs/DEPLOYMENT.md`、`PLAN.md` 同步且不触碰锁定隐私句/第三方声明/历史条目 | PASS | `README.md`（L79、L83、L273、L276）与 `docs/DEPLOYMENT.md`（L139、L141、L578）命令已同步为 `requirements.lock`（及 `README.md` `pytest -n auto -q` 和 `uv pip compile` 更新说明）；`README.md:321`（原 L319）第三方素材声明逐字完好；`PLAN.md` 仅在末尾追加 `## 2026-12-20：CI 止血提速、后端依赖锁定与废弃 3D 依赖清理`，历史条目一字未动。独立实跑 `tests/test_discuss_docs.py` 与 `tests/test_discuss_chat_docs.py` → `48 passed in 0.06s`。 |
| 13 | **§3.C.1–4** 删除 `SolarSystem3D.tsx` 与 6 个 3D 依赖包，全仓无残留代码引用，`package-lock.json` 干净合规 | PASS | 全仓扫描确认源码与测试中 `SolarSystem3D`、`@react-three`、`simplex-noise`、`three`、`@types/three` 零残留导入/引用；`Earth3D.tsx`、`public/textures/`（16 个文件）、`proxy.ts`、`frontend/AGENTS.md` 完好未动；`frontend/package.json` 仅删除 6 个 3D 包；`frontend/package-lock.json` 包条目由 513 减至 455（含根项 `""` 由 514 减至 456），`added=0`、`removed=58`、`ver_changes=0`、`overrides=None`、无非 `https://registry.npmjs.org/` 源；8 个既有包仅元数据由生产可达转为 `dev: true` / `devOptional: true`（原因合法，详下 §3.4）。`du -sm frontend/node_modules` 实测 `523 MB`。 |
| 14 | **§3.C.6 & 路由冒烟** 前端 `npm audit --omit=dev`、`lint`、`tsc` 与 17 条路由冒烟一致性 | PASS | 独立实跑：`npm audit --omit=dev` → `found 0 vulnerabilities`（rc=0）；`npm run lint` → `0 errors, 25 warnings`（rc=0，`<= 25`）；`npx tsc --noEmit` → rc=0（且运行后工作树无新增脏文件）。核对 `.cache/review/route-before.json` 与 `route-after.json`：长度均为 `9,572` 字节，SHA-256 同为 `ee9fa4d14007ad0f02478d39bd7a37b9a923a02dff3068ad831c7d8bbea5143e`（逐字节完全一致），17 条路由用例全部状态码/重定向/安全响应头符合预期且 `errors=[]`。 |

---

## 3. 重点审查细节说明

### 3.1 `_invoke_asgi` 的 ASGI 3.0 语义与新断言可靠性
1. **活跃连接 `receive()` 阻塞语义**：在 ASGI 3.0 HTTP 规范中，当客户端请求体已通过 `{"type": "http.request", "body": b"", "more_body": False}` 发送完毕且连接仍处于打开等待响应状态时，服务端后续调用 `await receive()` 必须挂起等待客户端断开事件，而非立刻返回 `http.disconnect`。`starlette==1.11.2` 的 `FileResponse.__call__` 在 `spec_version < (2, 4)`（测试中为 `"2.3"`）时会启动 `task_group` 并发执行 `stream_file()` 与 `while True: await receive()`；旧版 `_invoke_asgi` 第二次调用立即返回 `http.disconnect` 会触发 `task_group.cancel_scope.cancel()` 中途掐断文件流，导致响应体为空 `b""`。
2. **无挂起、无吞异常验证**：新版 `_invoke_asgi` 使用 `disconnect_event = asyncio.Event()` 挂起第 2 次及后续 `receive()`。正常路径下 `FileResponse` / `BaseHTTPMiddleware` 在响应流结束后主动通过 `cancel_scope.cancel()` 取消 `receive()` 协程；异常或同步返回路径下外层 `try: await app(...) finally: disconnect_event.set()` 无 `except` 捕获，异常会原样传播，且 `finally` 保证事件最终置位，不存在死锁或吞异常风险。
3. **双版本击杀能力**：旧版 `M13` / `M14` / `M15` 依赖 `%3F` 在 Starlette `1.3.1` 中被 `request.url.path` 截断的旧行为来区分 `request.url.path` 与 `get_route_path(scope)`；Starlette `1.11.2` 修复该截断后，仅靠 `%3F` 已无法区分二者。新增的 `root_path="/subapp"` 用例利用了 ASGI 标准不变量——`request.url.path` 始终保留 `root_path` 前缀（如 `/subapp/songs/status`），而 `get_route_path(scope)` 剥离 `root_path`（返回 `/songs/status`）——从而在 Starlette `1.3.1` 与 `1.11.2` 双版本下均能确定性击杀 `M1`、`M13`、`M14`、`M15`。

### 3.2 `test_studio_casting_jobs.py`（R1 返修）竞态分析
- `test_execute_never_posts_twice_and_dispatch_is_idempotent` 测的是并发两次 `dispatch_queued()` 只触发一次付费生图调用、任务终态为 `succeeded`，且终态后再次 `execute(job["id"])` 返回 `False` 不二次扣费。
- 原 L541–544 轮询 `paid["calls"]["image"]` 非空即跳出循环，但假桩记录 `paid["calls"]["image"]` 发生在后台任务将 `status = "succeeded"` 提交至 SQLite 之前；在 18 worker 满载并行下主协程抢先执行 L546 查询数据库会偶发读到提交前状态。
- R1 仅将 L541–544 改为轮询 `(await job_row(job["id"]))["status"] == "succeeded"`（上限 `200 * 0.01s = 2.0s`），若后台任务卡死或失败仍会在 2 秒后由 L546 真实断言报错，L545–549 的 4 条核心业务断言未做任何弱化。

### 3.3 `.github/workflows/quality.yml` 工作目录与缓存路径核查
- `jobs.backend.defaults.run.working-directory: backend` 在 GitHub Actions 规范中仅作为未声明步级 `working-directory` 的 `run:` 步骤的默认值：
  - 对 `uses: actions/setup-node@v4` 与 `uses: actions/setup-python@v5` 不生效，两者的 `cache-dependency-path`（`frontend/package-lock.json` 与 `backend/requirements.lock` + `backend/requirements-dev.txt`）均基于 `$GITHUB_WORKSPACE`（仓库根目录）解析，与下方 `frontend` 作业写法完全一致；
  - `Install frontend dependencies` 步骤显式声明 `working-directory: frontend`，在 GitHub Actions 中会**覆盖**（而非拼接）`defaults.run.working-directory`，实际执行目录为 `$GITHUB_WORKSPACE/frontend`，`npm ci` 可准确读取 `frontend/package.json` 与 `frontend/package-lock.json`；
  - 后续 `Install dependencies`、`Tests`、`Compile check`、`Dependency consistency`、`Vulnerability audit` 均未声明步级 `working-directory`，回退使用 `backend`，并在 `../frontend/node_modules` 已就绪的前提下并行执行全部后端测试与前端契约测试。

### 3.4 `frontend/package-lock.json` 8 项元数据变动合理性说明
对比 `HEAD:frontend/package-lock.json` 与当前锁文件，留存的 455 个第三方包版本号、`resolved` 地址与 `integrity` 哈希 **100% 零变化**，仅有 8 个包发生 `dev` / `devOptional` 标记收紧：
1. `cross-spawn`、`isexe`、`path-key`、`shebang-command`、`shebang-regex`、`which`（6 个包新增 `"dev": true`）：此前生产依赖 `@react-three/drei` 直接依赖 `cross-env@^7.0.3`（进而依赖 `cross-spawn` 及其 5 个子包），导致该链条被标记为生产依赖；卸载 `@react-three/drei` 后，该链条仅由开发依赖 `eslint` 引用，故 npm 自动将其归回纯开发依赖（`"dev": true`），进一步缩小了生产安装面。
2. `@types/react`、`csstype`（2 个包新增 `"devOptional": true`）：此前生产依赖 `@react-three/fiber` 依赖 `its-fine -> @types/react-reconciler`，后者将 `@types/react` 声明为非可选 `peerDependencies`；卸载 `@react-three/fiber` 后，`@types/react`（及其子依赖 `csstype`）仅作为顶层 `devDependencies` 及生产包的可选 peer（`peerDependenciesMeta.optional: true`）存在，符合 npm lockfile v3 对 `devOptional: true` 的标准定义。

---

## 4. 必须修复项（Must-Fix）

**无。**

---

## 5. 可选改进项（Optional）

1. **技术栈概览文字后续可同步移除 `React Three Fiber`**：全仓检索发现 `README.md:25` 与 `frontend/README.md:3` 的技术栈简介表格/首段仍写有 `React Three Fiber`（无任何单测锁定该词条）。本次执行者严格遵守文件白名单与章节修改范围未触碰这两处是正确的；建议在后续文档整理批次顺手移除该词条（注意继续保留 `README.md:321` 与 `THIRD_PARTY_NOTICES.md` 中关于 `frontend/public/textures/` 既有纹理素材的许可证声明）。
2. **部署手册验证命令说明**：`docs/DEPLOYMENT.md:140, 579` 中的服务器部署自检仍保持串行 `.venv/bin/python -m pytest -q`，对小内存生产实例更稳妥；后续如需缩短线上发布停机/验证窗口，可在注释中补充多核机器可使用 `-n 2` 或 `-n auto`。
3. **上游 `slowapi` Python 3.14 弃用警告留档**：`slowapi==0.1.10`（`slowapi/extension.py:720`）调用了已弃用的 `asyncio.iscoroutinefunction`（计划在 Python 3.16 移除），测试运行时会产生 `DeprecationWarning`；当前 Python 3.14 下功能正常，后续升级 Python 3.16 前可跟进上游版本。
