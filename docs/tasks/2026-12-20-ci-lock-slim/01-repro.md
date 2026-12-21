# 01 · 复现与现状证据 — CI 止血提速、后端依赖锁定与废弃 3D 依赖清理

- 日期：2026-12-20 · 基线提交：`466fc626ef59760e4d8614354adea71e5d139e4e`（`main`）
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-ci-lock-slim-20261220`（分支 `fix/ci-lock-slim-2026-12-20`）

## 1. GitHub CI Run `50626067876` 失败证据

- `frontend`：通过（`2m11s`）
- `desktop-assets`：通过（`10s`）
- `backend`：失败（`17m0s`），测试汇总：`3 failed, 8500 passed, 489 skipped, 48 warnings in 990.50s (0:16:30)`
- 失败的 3 条用例全部位于 `backend/tests/test_uploads_security_hardening.py`：
  1. `test_guarded_static_handler_direct_asgi_rejects_untrusted_scopes`（L901）：`AssertionError: assert b'' == b'\x89PNG\r\n...erated-marker'`
  2. `test_require_auth_pops_injected_scope_key_and_blocks_forged_scope`（L1010）：`AssertionError: assert b'' == b'\x89PNG\r\n...erated-marker'`
  3. `test_rate_limit_exceeded_handler_uses_route_path`（L1065）：`AssertionError: assert '/chat-model/test%3F/anything' == '/chat-model/test'`

## 2. 依赖漂移与 Starlette `1.3.1` vs `1.11.2` 差异实测

- `backend/requirements.txt` 未钉死 `starlette` 版本，本机主检出 `.venv` 为 `starlette==1.3.1`，CI Linux 拉取了 `starlette==1.11.2`。
- 使用 `uv pip compile --universal --python-version 3.14 backend/requirements.txt -o /tmp/fiona-starlette111-probe/requirements.lock` 生成的锁文件（192 行）解析到 `starlette==1.11.2`、`anyio==4.16.0`、`httpx==0.29.0`、`fastapi==0.136.1`、`uvicorn==0.47.0`、`pydantic==2.13.4`，`pip_audit -r requirements.lock --progress-spinner off` 报 `No known vulnerabilities found`。
- 在临时环境（`starlette==1.11.2`）下本地复现：
  - `tests/test_uploads_security_hardening.py` 立即复现 `test_guarded_static_handler_direct_asgi_rejects_untrusted_scopes` 与 `test_rate_limit_exceeded_handler_uses_route_path` 失败（`2 failed, 15 passed in 13.23s`）；
  - `FileResponse.__call__` 在 `scope_type == "http"` 且 `spec_version < (2, 4)` 时并发监听 `receive()`，收到 `{"type": "http.disconnect"}` 即取消发送任务；`test_uploads_security_hardening.py` 的 `_invoke_asgi` 在第 2 次 `receive()` 立即返回 `http.disconnect`，触发竞态导致响应体为空 `b''`；
  - `URL(scope).path` 在 `starlette==1.11.2` 上对 `path="/chat-model/test?/anything"` 返回 `'/chat-model/test%3F/anything'`（上游已不再截断），但带 `root_path="/subapp"` 时 `request.url.path` 仍返回 `'/subapp/chat-model/test'`，而 `starlette.routing.get_route_path(scope)` 返回 `'/chat-model/test'`。
- 在临时环境（`starlette==1.11.2`）下使用 `pytest -n 4 -q -p no:cacheprovider --ignore=tests/test_uploads_security_hardening.py` 实测：`8990 passed, 192 warnings in 166.68s (0:02:46)`（对比此前串行 592s，提速约 3.5 倍）。

## 3. CI 静默跳过 489 条测试原因

- `backend/tests/` 下有 55 个测试文件调用 Node 与 `frontend/node_modules` 验证前端契约；
- `.github/workflows/quality.yml` 的 `backend` 作业未安装 Node / `frontend/node_modules`，因此上述前端契约测试在 CI 上被跳过（共 489 条 `skipped`）。

## 4. 废弃 3D 依赖核查事实

- 全仓源码（`frontend/app`、`frontend/components`、`frontend/lib`、`backend/tests`、`docs/ARCHITECTURE.md`、`CLAUDE.md`）核查确认：
  - `frontend/components/SolarSystem3D.tsx`（254 行）未被任何页面或组件导入；
  - `simplex-noise` 全仓零引用；
  - `three`、`@react-three/fiber`、`@react-three/drei`、`@react-three/postprocessing`（及 `@types/three`）仅被未使用的 `SolarSystem3D.tsx` 引用；
  - `frontend/components/Earth3D.tsx` 早已改为纯静态 CSS 背景图（`/textures/match_bg.jpg`），仍被 `match/page.tsx` 引用，**不可删除**；`frontend/public/textures/` 保留不动；
  - 清理前 `frontend/node_modules` 体积为 `695` MB（`du -sm`）。

## 5. 文档红线事实

- `CLAUDE.md` 当前 `69,219` 字节（距测试红线 `69,300` 字节仅余 81 字节），本次**严禁改动 `CLAUDE.md`**。
- `README.md:79`、`README.md:274`、`docs/DEPLOYMENT.md:139,141,578` 含 `requirements.txt` 安装/审计命令；`README.md:319` 为第三方素材许可证说明，本次不修改。
- 无既有测试检查 `quality.yml` 或 `requirements*.txt`。
