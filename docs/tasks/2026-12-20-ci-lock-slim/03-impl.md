# 03 · 实施记录 — CI 止血提速、后端依赖锁定与废弃 3D 依赖清理

- 日期：2026-12-20
- 基线提交：`466fc626ef59760e4d8614354adea71e5d139e4e`（`main`）
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-ci-lock-slim-20261220`（分支 `fix/ci-lock-slim-2026-12-20`）
- 执行方式：主代理通过 `workflow` 工具在一个脚本内用 `parallel()` 同时派出 3 个自包含子代理，按文件不重叠拆分；未传 `model` / `reasoning_effort`，未另派其他代理。所有改动均留在工作树，未执行任何 Git 写操作，未触碰主检出 `Fiona`。

## 拆分表

| 代理 | 负责文件（互不重叠） | 任务 | 结果 |
|---|---|---|---|
| Agent A | `backend/tests/test_uploads_security_hardening.py` | §3.A Starlette 1.11.2 兼容、root_path 断言增强、自测与 M1–M15 变异核验 | 完成，18 passed / 0 failed / 0 skipped；M1–M15 全部 `KILLED_BY_ASSERTION` |
| Agent B | `backend/requirements.lock`、`backend/requirements-dev.txt`、`.github/workflows/quality.yml`、`README.md`、`docs/DEPLOYMENT.md`、`PLAN.md` | §3.B 通用跨平台锁、钉死 dev 依赖、CI 升级与文档同步 | 完成，锁文件 192 行 / 64 包，audit 0 漏洞，YAML 通过 |
| Agent C | `frontend/components/SolarSystem3D.tsx`、`frontend/package.json`、`frontend/package-lock.json` | §3.C 删除废弃 3D 组件与 6 个依赖，清理复装并验证 | 完成，移除 58 个 lock 包条目，生产 audit 0 漏洞，lint/tsc/build 通过 |

> 主代理仅做拆分、派发、汇总、白名单核对、汇总验证与本记录的撰写。

## 修改 / 新增 / 删除文件清单

- 修改：`backend/tests/test_uploads_security_hardening.py`
- 新增：`backend/requirements.lock`
- 修改：`backend/requirements-dev.txt`
- 修改：`.github/workflows/quality.yml`
- 修改：`README.md`
- 修改：`docs/DEPLOYMENT.md`
- 修改：`PLAN.md`
- 删除：`frontend/components/SolarSystem3D.tsx`
- 修改：`frontend/package.json`
- 修改：`frontend/package-lock.json`
- 新增：`docs/tasks/2026-12-20-ci-lock-slim/03-impl.md`（本文件）

说明：`docs/tasks/2026-12-20-ci-lock-slim/01-repro.md` 与 `02-spec.md` 在开工前已是未跟踪的输入文档，全程未修改、未删除。白名单外无任何文件被修改、新增或删除。

## 与 §3 任务清单逐项对应

### §3.A Agent A — `backend/tests/test_uploads_security_hardening.py`

1. **修复 `_invoke_asgi`**：新增 `disconnect_event = asyncio.Event()`；首次 `receive()` 返回 `{"type": "http.request", "body": b"", "more_body": False}`；第二次及后续先 `await disconnect_event.wait()` 再返回 `{"type": "http.disconnect"}`；在 `try/finally` 中仅当 `await app(scope, receive, send)` 返回后才 `disconnect_event.set()`，运行期间不提前置位，避免 Starlette 1.11.2 `FileResponse.__call__`（`spec_version < (2, 4)`）并发监听 `receive()` 时取消发送导致响应体为空。已核对 Starlette 1.11.2 源码：`stream_file()` 结束后会取消 task group，不会因等待事件挂住。
2. **修复并增强 `test_rate_limit_exceeded_handler_uses_route_path`**：删除依赖 Starlette 1.3.1 `%3F` 截断 bug 的 `assert request.url.path == "/chat-model/test"`；保留 `truncated_target = "/chat-model/test%3F/anything"`、`main._request_route_path(request) == decoded` 与回退 `_rate_limit_exceeded_handler` 返回 429 的全部断言；新增 `root_path="/subapp"` 对 `/subapp/chat-model/test` 与 `/subapp/chat-model/test/` 的用例，断言 `request.url.path == path`、`_request_route_path` 剥离 `/subapp` 前缀、`_handle_rate_limit_exceeded(request, object())` 返回 200、JSON `{"ok": false, "message": "操作太频繁，请稍后再试"}`、`cache-control == "private, no-store"`（稳定击杀 M15）。
3. **增强 `test_route_path_consistency_for_songs_and_local_watch`**：保留原 `%3F` 用例；新增 `/subapp/songs/status`（`root_path="/subapp"`）→ 401 且 `cache-control == "private, no-store"`（M13）；设置 `FIONA_LOCAL_WATCH=0` 后新增 `/subapp/local-watch/heartbeat`（`root_path="/subapp"`）→ 404、`{"detail": "Not Found"}`、`cache-control == "private, no-store"`（M14）。
4. **新增 `test_uploads_root_path_isolation`**：清空 `static_spy`、播种属 `OWNER` 的 `GEN_NAME` 并写入 `PRIVATE_BYTES`。`OTHER` 访问 `/subapp{GEN_URL}` → 404、`{"detail": "图片不存在或无权访问"}`、`cache-control == "private, no-store"`、`static_spy == []`；`OWNER` 同 scope → 200、`content == PRIVATE_BYTES`、`static_spy[-1]["auth"] == GEN_URL`；`OTHER` 访问 `/subapp/uploads/GENERATED_{GEN_HEX}.png` → 404、`{"detail": "Not Found"}`、`cache-control == "private, no-store"`、`PRIVATE_BYTES not in content`、`static_spy` 不增加（稳定击杀 M1）。
5. **自测**：
   - 依赖版本：`.venv/bin/python -c "import starlette, fastapi, httpx; print(starlette.__version__, fastapi.__version__, httpx.__version__)"` → `1.11.2 0.136.1 0.29.0`
   - 命令：`env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py`
   - 结果：`18 passed, 46 warnings in 8.73s`（0 failed，0 skipped；原有 17 条 + 新增 1 条）
   - 变异脚本（Agent A 在临时副本运行既有只读脚本 `docs/tasks/2026-12-20-tech-debt/verify/mut_uploads_security.py`）：`BASELINE rc=0 counts={'passed': 18, 'failed': 0, 'error': 0, 'skipped': 0}`；M1–M15 全部 `KILLED_BY_ASSERTION`（失败断言数 M1=6、M2=6、M3=6、M4=4、M5=3、M6=4、M7=3、M8=4、M9=2、M10=2、M11=1、M12=8、M13=1、M14=1、M15=1）；`SUMMARY: total=15 killed_by_assertion=15 survived=0 non_assert=0 anchor_missing=0`；`VERDICT: ALL_MUTATIONS_KILLED_BY_ASSERTION`。
   - 未修改 `backend/main.py`。

### §3.B Agent B — 依赖锁定、CI 与文档

1. **`backend/requirements.lock`**：
   - 生成方式：从仓库根目录执行 `UV_CACHE_DIR=/tmp/fiona-uv-cache PIP_CACHE_DIR=/tmp/fiona-pip-cache uv pip compile --universal --python-version 3.14 backend/requirements.txt -o backend/requirements.lock`，输出 `Resolved 64 packages in 1.70s`，exit 0（uv 直接生成，非探针复制）。与 `/tmp/fiona-starlette111-probe/requirements.lock` 对比，依赖及版本完全一致，仅注释中的路径前缀不同。
   - 规模：**192 行、64 个包**；`backend/requirements.txt` 的全部 20 项直接依赖均在锁文件中满足。
   - 关键包版本：`starlette==1.11.2`、`fastapi==0.136.1`、`uvicorn==0.47.0`、`anyio==4.16.0`、`httpx==0.29.0`、`pydantic==2.13.4`、`pydantic-core==2.46.4`、`aiohttp==3.14.5`、`openai==2.37.0`、`anthropic==1.12.1`、`dashscope==1.25.18`、`cryptography==50.0.0`、`edge-tts==7.3.1`、`slowapi==0.1.10`、`requests==2.34.2`、`urllib3==2.8.1`、`websockets==17.4`、`python-dotenv==1.2.2`、`pyyaml==6.0.5`、`typing-extensions==4.16.0`。
   - 跨平台 marker：`colorama==0.4.6 ; sys_platform == 'win32'`、`uvloop==0.24.0 ; platform_python_implementation != 'PyPy' and sys_platform != 'cygwin' and sys_platform != 'win32'`、`httpcore2==2.18.1 ; sys_platform != 'emscripten'`、`httpx2-jsfetch==1.0 ; sys_platform == 'emscripten'`、`truststore==0.10.5 ; sys_platform != 'emscripten'`（共 5 行含 `sys_platform`）。
   - 审计：`UV_CACHE_DIR=/tmp/fiona-uv-cache PIP_CACHE_DIR=/tmp/fiona-pip-cache backend/.venv/bin/python -m pip_audit -r backend/requirements.lock --progress-spinner off` → `No known vulnerabilities found`，exit 0。主代理复跑同样 exit 0（仅额外出现 pip 缓存目录不可写而自动禁用的 warning）。
2. **`backend/requirements-dev.txt`**：精确改为以下 4 行：`pytest==9.2.0`、`pytest-xdist==3.9.0`、`httpx==0.29.0`、`pip-audit==2.10.1`。
3. **`.github/workflows/quality.yml`**：仅改 `backend` 作业；`desktop-assets`、`frontend` 未动，`backend.timeout-minutes` 仍为 25。
   - `actions/checkout@v4` 后新增 `actions/setup-node@v4`（`node-version: 20`、`cache: npm`、`cache-dependency-path: frontend/package-lock.json`）和 `Install frontend dependencies`（`working-directory: frontend`、`run: npm ci`）。
   - `setup-python@v5` 的 `cache-dependency-path` 改为 `backend/requirements.lock` + `backend/requirements-dev.txt`。
   - `Install dependencies` → `python -m pip install -r requirements.lock -r requirements-dev.txt`；`Tests` → `python -m pytest -n auto -q`；`Vulnerability audit` → `python -m pip_audit -r requirements.lock --progress-spinner off`。
   - YAML 验证命令通过；解析出的 backend 步骤顺序：`actions/checkout@v4` → `actions/setup-node@v4` → `Install frontend dependencies` → `actions/setup-python@v5` → `Install dependencies` → `Tests` → `Compile check` → `Dependency consistency` → `Vulnerability audit`。
4. **文档同步**：
   - `README.md`：原 L79 安装命令改为 `python -m pip install -r requirements.lock -r requirements-dev.txt`，并补充 `requirements.txt` 为直接依赖声明、`requirements.lock` 为跨平台锁文件及 `uv pip compile --universal --python-version 3.14 backend/requirements.txt -o backend/requirements.lock` 更新说明；原 L271 示例改为 `python -m pytest -n auto -q`；原 L274 审计改为 `python -m pip_audit -r requirements.lock --progress-spinner off`。原 L319 第三方素材声明内容逐字未变（因新增 2 行现位于 L321）。
   - `docs/DEPLOYMENT.md`：原 L139、L578 改为 `.venv/bin/python -m pip install -r requirements.lock -r requirements-dev.txt`；原 L141 改为 `.venv/bin/python -m pip_audit -r requirements.lock --progress-spinner off`。
   - `PLAN.md`：仅在末尾追加 `## 2026-12-20：CI 止血提速、后端依赖锁定与废弃 3D 依赖清理` 小节（共 +8 行），简述三项调整并三处写明“具体验证数字以最终门禁验收结果为准”，未改任何既有历史条目。
   - 锁定隐私/清理句测试：`env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_discuss_docs.py tests/test_discuss_chat_docs.py` → `48 passed in 0.07s`。

### §3.C Agent C — 删除废弃 3D 组件与依赖

1. 删除 `frontend/components/SolarSystem3D.tsx`（254 行）；全仓源码对 `SolarSystem3D`、`@react-three/*`、`simplex-noise`、`three` 的引用为 0。`frontend/components/Earth3D.tsx`（sha256 `5686ae683b7e5783a04650867b9c894d6ec29d7a0faff98cb05ce48260124be2`）、`frontend/public/textures/`（16 个文件哈希一致）、`frontend/proxy.ts` 均完好未动。
2. `frontend/` 下执行 `npm uninstall three @types/three @react-three/fiber @react-three/drei @react-three/postprocessing simplex-noise`（`npm_config_cache=/tmp/fiona-npm-cache`）→ exit 0，`removed 58 packages, and audited 370 packages in 4s`。
3. `git diff -- frontend/package.json`：仅删除 6 条 `dependencies`（`@react-three/drei ^10.7.7`、`@react-three/fiber ^9.6.1`、`@react-three/postprocessing ^3.0.4`、`@types/three ^0.184.1`、`simplex-noise ^4.0.3`、`three ^0.184.0`），其余 9 条 `dependencies` 与 8 条 `devDependencies` 条目和版本逐字未变。
4. `frontend/package-lock.json` 审查（主代理脚本复核一致）：
   - `lockfileVersion` 3；`packages` 条目 **514 → 456**；**新增 added = 0**；**移除 58 个条目**；**无 `overrides` 字段**（旧、新均无）；非 `https://registry.npmjs.org/` 来源条目 = 0（旧、新均为 0）；共同条目无版本升级、无 `resolved` / `integrity` 变更；447 个共同条目逐字段完全未变。
   - 根包 `packages[""]` 仅删除上述 6 条 `dependencies`，其余依赖与 `devDependencies` 未变。
   - 关键包旧版本→新版本：`three 0.184.0 → 已移除`；`@types/three 0.184.1 → 已移除`；`@react-three/fiber 9.6.1 → 已移除`；`@react-three/drei 10.7.7 → 已移除`；`@react-three/postprocessing 3.0.4 → 已移除`；`simplex-noise 4.0.3 → 已移除`。
   - 仅 metadata 变动的 8 个包（版本未变，均无新版本）：`@types/react@19.2.14` 增加 `devOptional: true`；`csstype@3.2.3` 增加 `devOptional: true`；`cross-spawn@7.1.2`、`isexe@2.0.0`、`path-key@3.1.1`、`shebang-command@2.0.0`、`shebang-regex@3.0.0`、`which@2.0.2` 各增加 `dev: true`。
   - **删除的 58 个 lock 条目完整清单**：

| # | lockfile key | 版本 |
|---:|---|---|
| 1 | `node_modules/@dimforge/rapier3d-compat` | 0.12.0 |
| 2 | `node_modules/@mediapipe/tasks-vision` | 0.10.17 |
| 3 | `node_modules/@monogrid/gainmap-js` | 3.4.0 |
| 4 | `node_modules/@react-three/drei` | 10.7.7 |
| 5 | `node_modules/@react-three/fiber` | 9.6.1 |
| 6 | `node_modules/@react-three/postprocessing` | 3.0.4 |
| 7 | `node_modules/@react-three/postprocessing/node_modules/maath` | 0.6.0 |
| 8 | `node_modules/@tweenjs/tween.js` | 23.1.3 |
| 9 | `node_modules/@types/draco3d` | 1.4.10 |
| 10 | `node_modules/@types/offscreencanvas` | 2019.7.3 |
| 11 | `node_modules/@types/react-reconciler` | 0.28.9 |
| 12 | `node_modules/@types/stats.js` | 0.17.4 |
| 13 | `node_modules/@types/three` | 0.184.1 |
| 14 | `node_modules/@types/webxr` | 0.5.24 |
| 15 | `node_modules/@use-gesture/core` | 10.3.1 |
| 16 | `node_modules/@use-gesture/react` | 10.3.1 |
| 17 | `node_modules/base64-js` | 1.5.1 |
| 18 | `node_modules/bidi-js` | 1.0.3 |
| 19 | `node_modules/buffer` | 6.0.3 |
| 20 | `node_modules/camera-controls` | 3.1.0 |
| 21 | `node_modules/cross-env` | 7.0.3 |
| 22 | `node_modules/detect-gpu` | 5.0.70 |
| 23 | `node_modules/draco3d` | 1.5.7 |
| 24 | `node_modules/fflate` | 0.8.3 |
| 25 | `node_modules/glsl-noise` | 0.0.0 |
| 26 | `node_modules/hls.js` | 1.6.16 |
| 27 | `node_modules/ieee754` | 1.2.1 |
| 28 | `node_modules/immediate` | 3.0.6 |
| 29 | `node_modules/its-fine` | 2.0.0 |
| 30 | `node_modules/lie` | 3.3.0 |
| 31 | `node_modules/maath` | 0.10.8 |
| 32 | `node_modules/meshline` | 3.3.1 |
| 33 | `node_modules/meshoptimizer` | 1.1.1 |
| 34 | `node_modules/n8ao` | 1.10.1 |
| 35 | `node_modules/postprocessing` | 6.39.1 |
| 36 | `node_modules/potpack` | 1.0.2 |
| 37 | `node_modules/promise-worker-transferable` | 1.0.4 |
| 38 | `node_modules/promise-worker-transferable/node_modules/is-promise` | 2.2.2 |
| 39 | `node_modules/react-use-measure` | 2.1.7 |
| 40 | `node_modules/require-from-string` | 2.0.2 |
| 41 | `node_modules/simplex-noise` | 4.0.3 |
| 42 | `node_modules/stats-gl` | 2.4.2 |
| 43 | `node_modules/stats-gl/node_modules/three` | 0.170.0 |
| 44 | `node_modules/stats.js` | 0.17.0 |
| 45 | `node_modules/suspend-react` | 0.1.3 |
| 46 | `node_modules/three` | 0.184.0 |
| 47 | `node_modules/three-mesh-bvh` | 0.8.3 |
| 48 | `node_modules/three-stdlib` | 2.36.1 |
| 49 | `node_modules/three-stdlib/node_modules/fflate` | 0.6.11 |
| 50 | `node_modules/troika-three-text` | 0.52.4 |
| 51 | `node_modules/troika-three-utils` | 0.52.4 |
| 52 | `node_modules/troika-worker-utils` | 0.52.0 |
| 53 | `node_modules/tunnel-rat` | 0.1.2 |
| 54 | `node_modules/tunnel-rat/node_modules/zustand` | 4.5.7 |
| 55 | `node_modules/utility-types` | 3.11.0 |
| 56 | `node_modules/webgl-constants` | 1.1.1 |
| 57 | `node_modules/webgl-sdf-generator` | 1.1.1 |
| 58 | `node_modules/zustand` | 5.0.13 |

5. 清理并复装：`rm -rf node_modules .next && npm ci` → exit 0，`added 369 packages, and audited 370 packages in 27s`（全量含 dev 审计仍报告 8 vulnerabilities：7 moderate、1 high；生产依赖审计见下）。
6. 验证命令实际输出摘要：
   - `npm audit --omit=dev` → exit 0，`found 0 vulnerabilities`（主代理复跑一致）。
   - `npm run lint` → exit 0，`✖ 25 problems (0 errors, 25 warnings)`（warnings 25 ≤ 25）。
   - `npx tsc --noEmit` → exit 0，无错误输出。
   - `FIONA_BACKEND_ORIGIN=http://127.0.0.1:8092 npm run build` → exit 0；Next.js 16.5.3 Turbopack：`Compiled successfully in 1025ms`、TypeScript `2.6s`、`Generating static pages (20/20)`、20 条路由全部生成；stderr 仅 Node `DEP0205` deprecation warning。
   - `git status --porcelain -- frontend/AGENTS.md` → 空；`git diff -- frontend/AGENTS.md` 为空。
   - `du -sm frontend/node_modules`：基线 695 MB → **536 MB**（减少 159 MB，约 -22.9%）。

## 主代理汇总验证命令与输出摘要

1. `git status --porcelain --untracked-files=all`（写入本文件后）：仅白名单内 9 项变更（`M`/`D`）、新增 `backend/requirements.lock` 与本文件 `03-impl.md`，以及开工前已存在的未跟踪输入文档 `01-repro.md`、`02-spec.md`；无白名单外改动。
2. `git diff -- backend/main.py backend/requirements.txt CLAUDE.md frontend/AGENTS.md` → 空。
3. `git diff -- backend/tests/ ':!backend/tests/test_uploads_security_hardening.py'` → 空。
4. `wc -c CLAUDE.md` → `69219`（精确匹配 69,219 字节）。
5. `env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py`（在 `backend/`）→ `18 passed, 46 warnings in 8.73s`。
6. `env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_discuss_docs.py tests/test_discuss_chat_docs.py`（在 `backend/`）→ `48 passed in 0.07s`。
7. `backend/.venv/bin/python -c "import yaml, pathlib; d=yaml.safe_load(pathlib.Path('.github/workflows/quality.yml').read_text()); print('backend timeout:', d['jobs']['backend']['timeout-minutes'], 'steps:', [s.get('name', s.get('uses')) for s in d['jobs']['backend']['steps']])"` → `backend timeout: 25 steps: ['actions/checkout@v4', 'actions/setup-node@v4', 'Install frontend dependencies', 'actions/setup-python@v5', 'Install dependencies', 'Tests', 'Compile check', 'Dependency consistency', 'Vulnerability audit']`。
8. `du -sm frontend/node_modules` → `536`。
9. 额外主代理复核：`backend/.venv/bin/python -m pip check` → `No broken requirements found.`；`pip_audit -r backend/requirements.lock --progress-spinner off` → `No known vulnerabilities found`；`git diff --check` → 无输出；受保护文件 `git diff --stat -- backend/main.py backend/requirements.txt CLAUDE.md frontend/AGENTS.md frontend/components/Earth3D.tsx frontend/proxy.ts frontend/public/textures/` → 空。

## 未完成或需人工确认

1. **Starlette 1.3.1 双版本实测**：本工作树 `backend/.venv` 仅为 Starlette 1.11.2，主检出 `Fiona/.venv` 按硬规矩不可触碰，因此未在本机运行 1.3.1。新增断言不依赖 1.3.1 的 `%3F` 截断 bug，并依据 `01-repro.md` 已核实的双版本 `root_path` 行为编写（1.11.2 下 18 passed；M1–M15 全部击杀）；建议主控在 Starlette 1.3.1 环境复跑 `test_uploads_security_hardening.py` 确认。
2. **全量套件与 CI 实跑**：本轮执行了 §4 指定的定向测试、文档锁定句测试、YAML 解析、依赖审计与前端 lint/tsc/build；未在工作树运行完整 9000+ 条 `pytest -n auto` 全量套件，完整门禁与沙箱外 CI 由主控验收（`PLAN.md` 已写明“具体验证数字以最终门禁验收结果为准”）。
3. **前端 dev 依赖审计提示**：`npm ci` 的全量审计（含 dev）报告 8 vulnerabilities（7 moderate、1 high）；`npm audit --omit=dev` 为 0 vulnerabilities，满足规格硬门槛。若主控要求全量 dev 依赖也为 0 需另行安排，不在本次白名单与任务范围内。
4. 未发现其他阻塞；后端 `.venv` 未重装，锁定组合的干净安装由 CI/主控门禁再验证。
