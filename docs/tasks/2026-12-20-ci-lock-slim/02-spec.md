# 02 · 规格 — 路线 A 第一批：CI 止血提速、后端依赖锁定与废弃 3D 依赖清理

- 日期：2026-12-20 · 基线提交：`466fc626ef59760e4d8614354adea71e5d139e4e`（`main`）· 分级：**L2（CI / 依赖供应链 / 安全测试加固）**
- 工作树路径：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-ci-lock-slim-20261220`（分支 `fix/ci-lock-slim-2026-12-20`）
- 依赖已就绪：
  - `backend/.venv` 已安装与 CI 一致的锁定版本（`starlette==1.11.2`、`fastapi==0.136.1`、`uvicorn==0.47.0`、`pytest==9.2.0`、`pytest-xdist==3.9.0`）；
  - `frontend/node_modules` 已从主检出 APFS 克隆准备就绪（`Next.js 16.5.3`）。
- **严禁触碰主检出 `/Users/yangjing/Desktop/ai-workspace/Fiona` 及其中的 `.venv`、`node_modules` 或任何文件。**
- 复现与现状证据见同目录 `01-repro.md`。

## 给执行者的硬规矩（先读）

1. **白名单（只允许修改、新增或删除下列文件，其余任何文件一字不动、不得新建）**：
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
   - 新增：`docs/tasks/2026-12-20-ci-lock-slim/03-impl.md`（变更总结）
2. **严格禁区**：
   - 不得改动 `backend/main.py`、`backend/requirements.txt`、`CLAUDE.md`（保持 `69,219 <= 69,300` 字节）；
   - 不得改动 `frontend/AGENTS.md`（若 `next` 构建误改了它，不要擅自 checkout，立即停下报告）、`frontend/components/Earth3D.tsx`、`frontend/public/textures/`、`frontend/proxy.ts`；
   - 不得改动 `backend/tests/` 下除 `test_uploads_security_hardening.py` 之外的任何测试文件；
   - 不得改动 `README.md:319`（第三方素材声明）；
   - 不得改动 `test_discuss_docs.py` / `test_discuss_chat_docs.py` 锁定的隐私与清理句；
   - 不得改动 `PLAN.md` 任何既有历史条目。
3. **禁止 Git 写操作**：不要执行 `git commit`、`git add`、`git stash`、`git checkout`（切分支/丢改动）、`git reset`、`git push`。所有改动留在工作树等待主控门禁验收。
4. **用工作流（workflow 工具）并行**：在脚本里用 `parallel()` 同时运行 3 个 agent，按文件不重叠拆分；每个 agent 的任务说明必须自包含（看不到主对话），并明确写明**不得调用 subagent / subagent_fork / workflow**：
   - **Agent A**：只改 `backend/tests/test_uploads_security_hardening.py`（见 §3.A）。
   - **Agent B**：负责 `backend/requirements.lock`、`backend/requirements-dev.txt`、`.github/workflows/quality.yml`、`README.md`、`docs/DEPLOYMENT.md`、`PLAN.md`（见 §3.B）。
   - **Agent C**：负责删除 `frontend/components/SolarSystem3D.tsx`，修改 `frontend/package.json` 与 `frontend/package-lock.json`（见 §3.C）。
   主代理只做拆分、派发、汇总、白名单核对、汇总验证与撰写 `03-impl.md`；报告开头必须列拆分表，如实列出全部派出过的代理。agent 失败先读结果再决定，不许盲目重派。
5. **沙箱环境注意**：
   - 所有 npm 命令前设 `export npm_config_cache=/tmp/fiona-npm-cache`；
   - 所有 uv / pip 命令前设 `export UV_CACHE_DIR=/tmp/fiona-uv-cache PIP_CACHE_DIR=/tmp/fiona-pip-cache`；
   - 跑 pytest 时建议带 `env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1`（防 `[::1]` 解析报错）；
   - 若沙箱禁止监听端口或禁止出网，不要强行绕过，记录准确错误原文写入 `03-impl.md`，留给主控在沙箱外执行。
6. **何时停下来问**：
   - 你实测到的事实优先于本规格断言，不符就停下来说明；
   - 只有影响「实现什么」或遇到硬阻塞时才停下来汇报证据（不要回滚已完成工作）：
     1. 无法生成或读取 `backend/requirements.lock`（含无网且无法读取参考锁文件 `/tmp/fiona-starlette111-probe/requirements.lock`）；
     2. 卸载 6 个 3D 包后 `npm audit --omit=dev` 非 0、`lint` 新增 error 或 warning > 25、`tsc` 或 `build` 失败，或 `package-lock.json` 出现新增包 / `overrides` / 非 `registry.npmjs.org` 源；
     3. `test_uploads_security_hardening.py` 在 `starlette 1.11.2` 下仍出现非预期失败或需要修改 `backend/main.py` 才能通过。
7. **`03-impl.md` 必须包含**：拆分表、修改/新增/删除文件清单、与 §3 任务清单逐项对应、各命令实际输出摘要、`frontend/package-lock.json` 全部删除/变动包清单（数量、关键包旧版本→新版本、确认无新增包与无 `overrides`）、`backend/requirements.lock` 行数与关键包版本、未完成或需人工确认的地方。

---

## 1. 产品与工程目标

完成路线 A 第一批工程整理：
1. 修复 `backend/tests/test_uploads_security_hardening.py` 在 `starlette 1.11.2` 下的 3 条 CI 失败，同时保证在 `starlette 1.3.1` 与 `starlette 1.11.2` 双版本下均全绿且全部 15 项变异测试可靠击杀（`M1`–`M15`）。
2. 用 `backend/requirements.lock`（通用跨平台锁）和钉死版本的 `backend/requirements-dev.txt`（含 `pytest-xdist==3.9.0`）消除本地与 CI 后端依赖漂移。
3. 升级 `.github/workflows/quality.yml` 的 `backend` 作业：使用锁文件安装与审计、`pytest -n auto` 并行提速，并在测试前安装 `frontend/node_modules`，让此前在 CI 被静默跳过的 ~480+ 条前端契约测试真实运行。
4. 删除全仓无人引用的 `frontend/components/SolarSystem3D.tsx` 与 6 个废弃 3D 依赖包，减小前端安装体积与未来生产漏洞面，同时保持页面行为与构建零回归。

---

## 2. 现状事实（按基线 `466fc62` 核实）

- **`backend/tests/test_uploads_security_hardening.py`**：
  - L117–135：`_invoke_asgi` 里的 `receive()` 在第二次调用时立刻返回 `{"type": "http.disconnect"}`。在 `starlette 1.11.2` 的 `FileResponse.__call__` 中（`spec_version < (2, 4)`），发送文件期间会并发监听 `receive()`，收到 `http.disconnect` 即取消发送任务，导致响应体变成 `b''`（L901、L1010）。
  - L1062–1066：`test_rate_limit_exceeded_handler_uses_route_path` 断言 `request.url.path == "/chat-model/test"`，该断言依赖 Starlette 1.3.1 对 `%3F` 的截断 bug；Starlette 1.11.2 已修复为 `'/chat-model/test%3F/anything'`。
  - 在 `starlette 1.3.1` 和 `1.11.2` 中，带 `root_path="/subapp"` 时 `request.url.path` 均保留 `/subapp` 前缀，而 `starlette.routing.get_route_path(scope)` 会剥离 `/subapp` 前缀（返回 `/chat-model/test`、`/songs/status`、`/local-watch/heartbeat`、`/uploads/...`）。
- **`backend/requirements-dev.txt`** 当前内容：
  ```
  pytest
  httpx
  pip-audit==2.10.1
  ```
- **`.github/workflows/quality.yml`** `backend` 作业当前为：`setup-python@v5` 监听 `backend/requirements.txt` 与 `backend/requirements-dev.txt`、`pip install -r requirements.txt -r requirements-dev.txt`、`pytest -q`、`pip_audit -r requirements.txt --progress-spinner off`、`timeout-minutes: 25`，无 Node/`npm ci`。
- **`README.md` / `docs/DEPLOYMENT.md`**：
  - `README.md:79`：`python -m pip install -r requirements.txt -r requirements-dev.txt`
  - `README.md:274`：`python -m pip_audit -r requirements.txt --progress-spinner off`
  - `docs/DEPLOYMENT.md:139`：`.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt`
  - `docs/DEPLOYMENT.md:141`：`.venv/bin/python -m pip_audit -r requirements.txt --progress-spinner off`
  - `docs/DEPLOYMENT.md:578`：`.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt`
- **废弃 3D 文件与依赖**：`frontend/components/SolarSystem3D.tsx` 无人导入；`frontend/package.json` 中的 `three`、`@types/three`、`@react-three/fiber`、`@react-three/drei`、`@react-three/postprocessing`、`simplex-noise` 仅它使用（`simplex-noise` 全仓零引用）。`Earth3D.tsx` 仍被 `match/page.tsx` 引用且只用 CSS 背景图 `/textures/match_bg.jpg`，保留不动。

---

## 3. 执行者任务清单（3 路 `workflow parallel()`）

### 3.A 修复并增强 `test_uploads_security_hardening.py`（Agent A）

只允许修改 `backend/tests/test_uploads_security_hardening.py`：
1. 修复 `_invoke_asgi`（L117–135）：
   - 创建 `disconnect_event = asyncio.Event()`；
   - 第 1 次 `receive()` 返回 `{"type": "http.request", "body": b"", "more_body": False}`；
   - 第 2 次及后续 `receive()` 先 `await disconnect_event.wait()` 再返回 `{"type": "http.disconnect"}`（在 `finally:` 里不需要额外发事件；但为避免若将来某 handler 主动等待 disconnect 导致死锁，可在 `await app(scope, receive, send)` 结束后 `disconnect_event.set()`，同时因为 `app` 已返回，正常不会挂起——不要在 `app` 运行期间提前 set，因为 `FileResponse` 正是靠它不触发来完整发送响应体）。
   - 若担心单测异常导致 `FileResponse` 的内部 TaskGroup 挂住，确认 Starlette `FileResponse.__call__` 在 `stream_file()` 结束后会自行 `task_group.cancel_scope.cancel()` 取消等待 `receive()` 的协程。
2. 修复并增强 `test_rate_limit_exceeded_handler_uses_route_path`（L1048–1080）：
   - 删除依赖旧版 Starlette 截断 bug 的 `assert request.url.path == "/chat-model/test"`；
   - 保留 `truncated_target = "/chat-model/test%3F/anything"`、`assert main._request_route_path(request) == decoded` 及回退调用 `_rate_limit_exceeded_handler` 返回 429 的全部断言；
   - 新增 `root_path="/subapp"` 用例（覆盖 `/subapp/chat-model/test` 和 `/subapp/chat-model/test/`，通过 `_make_http_scope("POST", path, root_path="/subapp")` 构造）：
     - 断言 `request.url.path == path`（含 `/subapp` 前缀）；
     - 断言 `main._request_route_path(request)` 等于剥离 `/subapp` 后的路径；
     - 断言 `main._handle_rate_limit_exceeded(request, object())` 返回 `200`、JSON `{"ok": False, "message": "操作太频繁，请稍后再试"}`、`cache-control == "private, no-store"`。
     （确保在 Starlette `1.3.1` 与 `1.11.2` 下都能稳定击杀变异 `M15`。）
3. 增强 `test_route_path_consistency_for_songs_and_local_watch`（L1026–1046）：
   - 保留原有 `%3F` 用例；
   - 新增 `root_path="/subapp"` 用例：
     - `songs_sub = _invoke_asgi(client, main.app, _make_http_scope("GET", "/subapp/songs/status", root_path="/subapp"))` → 断言 `status_code == 401` 且 `cache-control == "private, no-store"`；
     - `monkeypatch.setenv("FIONA_LOCAL_WATCH", "0")` 下 `watch_sub = _invoke_asgi(client, main.app, _make_http_scope("GET", "/subapp/local-watch/heartbeat", root_path="/subapp"))` → 断言 `status_code == 404`、`json() == {"detail": "Not Found"}`、`cache-control == "private, no-store"`。
     （确保在 Starlette `1.3.1` 与 `1.11.2` 下都能稳定击杀变异 `M13` 与 `M14`。）
4. 在 `test_require_auth_pops_injected_scope_key_and_blocks_forged_scope`（或同文件新增 `test_uploads_root_path_isolation`）增加 `root_path="/subapp"` 隔离用例：
   - 确保 `static_spy` 清空且已播种 `GEN_NAME`（属 `OWNER`）；
   - `OTHER` 请求 `_make_http_scope("GET", f"/subapp{GEN_URL}", headers=accounts[OTHER], root_path="/subapp")` → 断言 `status_code == 404`、`json() == {"detail": "图片不存在或无权访问"}`、`cache-control == "private, no-store"`、`static_spy == []`；
   - `OWNER` 请求同 scope（改 `headers=accounts[OWNER]`）→ 断言 `status_code == 200`、`content == PRIVATE_BYTES`、`static_spy[-1]["auth"] == GEN_URL`；
   - `OTHER` 请求 `_make_http_scope("GET", f"/subapp/uploads/GENERATED_{GEN_HEX}.png", headers=accounts[OTHER], root_path="/subapp")` → 断言 `status_code == 404`、`json() == {"detail": "Not Found"}`、`cache-control == "private, no-store"`、`PRIVATE_BYTES not in content`、且 `static_spy` 未增加。
   （确保变异 `M1` 在 Starlette `1.3.1` 与 `1.11.2` 下都能可靠击杀。）
5. **自测**：在 `backend/` 下运行：
   `env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py`
   确认全部 passed、0 failed、0 skipped。

### 3.B 锁定后端依赖、升级 CI 工作流与同步文档（Agent B）

只允许新增 `backend/requirements.lock`，修改 `backend/requirements-dev.txt`、`.github/workflows/quality.yml`、`README.md`、`docs/DEPLOYMENT.md`、`PLAN.md`：
1. 生成 `backend/requirements.lock`：
   - 优先执行：
     `UV_CACHE_DIR=/tmp/fiona-uv-cache uv pip compile --universal --python-version 3.14 backend/requirements.txt -o backend/requirements.lock`
   - 若沙箱无网导致 `uv` 失败，检查 `/tmp/fiona-starlette111-probe/requirements.lock` 是否存在且其直接依赖完全匹配 `backend/requirements.txt`（并在报告中说明来源为预探针生成）；若不存在或无法校验则停下汇报。
   - 用 `backend/.venv/bin/python -m pip_audit -r backend/requirements.lock --progress-spinner off` 验证 0 漏洞（若沙箱无网记录错误信息留主控复跑）。
   - 核查 `requirements.lock` 中含 `starlette==1.11.2`、`fastapi==0.136.1`、`uvicorn==0.47.0` 及跨平台 marker（如 `sys_platform != 'win32'`）。
2. 更新 `backend/requirements-dev.txt` 为：
   ```
   pytest==9.2.0
   pytest-xdist==3.9.0
   httpx==0.29.0
   pip-audit==2.10.1
   ```
3. 修改 `.github/workflows/quality.yml`（只改 `backend` 作业，保持 `desktop-assets` 和 `frontend` 作业及 `backend.timeout-minutes: 25` 原样不动）：
   - 在 `actions/checkout@v4` 之后增加 Node 环境与前端依赖安装步骤（让 480+ 前端契约测试在 CI 中实际执行而非静默跳过）：
     ```yaml
           - uses: actions/setup-node@v4
             with:
               node-version: 20
               cache: npm
               cache-dependency-path: frontend/package-lock.json
           - name: Install frontend dependencies
             working-directory: frontend
             run: npm ci
     ```
   - `actions/setup-python@v5` 的 `cache-dependency-path` 改为：
     ```yaml
               cache-dependency-path: |
                 backend/requirements.lock
                 backend/requirements-dev.txt
     ```
   - `Install dependencies` 改为：
     `run: python -m pip install -r requirements.lock -r requirements-dev.txt`
   - `Tests` 改为：
     `run: python -m pytest -n auto -q`
   - `Vulnerability audit` 改为：
     `run: python -m pip_audit -r requirements.lock --progress-spinner off`
   - 用 `backend/.venv/bin/python -c "import yaml, pathlib; yaml.safe_load(pathlib.Path('.github/workflows/quality.yml').read_text())"` 验证 YAML 语法。
4. 同步文档（**严禁碰 `CLAUDE.md` 与 `README.md:319` 及隐私/清理锁定句**）：
   - `README.md:79`：将安装命令改为 `python -m pip install -r requirements.lock -r requirements-dev.txt`，并补充简短一句说明 `requirements.txt` 为直接依赖声明、`requirements.lock` 为跨平台锁文件（如升级直接依赖后使用 `uv pip compile --universal --python-version 3.14 backend/requirements.txt -o backend/requirements.lock` 更新）。
   - `README.md:274`：将审计命令改为 `python -m pip_audit -r requirements.lock --progress-spinner off`（并可同步将 L271 示例改为 `python -m pytest -n auto -q` 或保持兼容并注明支持 `-n auto`）。
   - `docs/DEPLOYMENT.md:139`、`docs/DEPLOYMENT.md:578`：改为 `.venv/bin/python -m pip install -r requirements.lock -r requirements-dev.txt`。
   - `docs/DEPLOYMENT.md:141`：改为 `.venv/bin/python -m pip_audit -r requirements.lock --progress-spinner off`。
   - `PLAN.md`：仅在文件末尾追加 `## 2026-12-20：CI 止血提速、后端依赖锁定与废弃 3D 依赖清理` 小节，简述三项调整（Starlette 1.11.2 兼容与双版本断言强化、`requirements.lock` + `requirements-dev.txt` + `pytest -n auto` + CI 补装 `frontend/node_modules`、删除 `SolarSystem3D.tsx` 及 6 个废弃 3D 包）；验证数字写明“具体验证数字以最终门禁验收结果为准”。

### 3.C 删除废弃 `SolarSystem3D.tsx` 与 6 个 3D 依赖包（Agent C）

只允许删除 `frontend/components/SolarSystem3D.tsx`，修改 `frontend/package.json` 与 `frontend/package-lock.json`：
1. 删除 `frontend/components/SolarSystem3D.tsx`（确认 `Earth3D.tsx`、`public/textures/` 完好不动）。
2. 在 `frontend/` 下设 `export npm_config_cache=/tmp/fiona-npm-cache`，运行：
   `npm uninstall three @types/three @react-three/fiber @react-three/drei @react-three/postprocessing simplex-noise`
3. 核查 `git diff -- frontend/package.json` 确认**仅删除这 6 个条目**，其余依赖版本原样不动。
4. 审查 `frontend/package-lock.json` diff：确认 `added == 0`、`overrides` 不存在、无非 `https://registry.npmjs.org/` 源、无无关包版本升级；统计被移除的包总数及关键包列表供 `03-impl.md`。
5. 清理并复装验证：`rm -rf node_modules .next && npm ci`。
6. 运行验证并记录输出摘要：
   - `npm audit --omit=dev`（必须退出 0，0 vulnerabilities）
   - `npm run lint`（必须 0 errors、warnings ≤ 25）
   - `npx tsc --noEmit`（必须退出 0）
   - `FIONA_BACKEND_ORIGIN=http://127.0.0.1:8092 npm run build`（必须退出 0）
   - 检查 `git status -- frontend/AGENTS.md` 必须干净。

---

## 4. 汇总与验收命令（主代理汇总后执行，输出摘要写入 `03-impl.md`）

1. `git status --porcelain --untracked-files=all`：确认严格 ⊆ 白名单。
2. `git diff -- backend/main.py backend/requirements.txt CLAUDE.md frontend/AGENTS.md`：确认为空。
3. `git diff -- backend/tests/ ':!backend/tests/test_uploads_security_hardening.py'`：确认为空。
4. `wc -c CLAUDE.md`：确认精确 `69219`。
5. 在 `backend/` 下（带 `env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1`）：
   - `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py`
   - `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_discuss_docs.py tests/test_discuss_chat_docs.py`
   - `.venv/bin/python -c "import yaml, pathlib; d=yaml.safe_load(pathlib.Path('../.github/workflows/quality.yml').read_text()); print('backend timeout:', d['jobs']['backend']['timeout-minutes'], 'steps:', [s.get('name', s.get('uses')) for s in d['jobs']['backend']['steps']])"`
6. 统计 `frontend/node_modules` 新体积（`du -sm frontend/node_modules`）写入 `03-impl.md`。
