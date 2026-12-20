# 02 · 规格 — Fiona / Chloe 技术债清理（/uploads 鉴权加固 + 前端生产依赖升级 + CI 后端时限）

- 日期：2026-12-20 · 基线提交：`45eadb3`（`main`）· 分级：**L2（高风险权限改动）**
- 工作树路径：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-tech-debt-20261220`（分支 `fix/tech-debt-2026-12-20`）
- 依赖已就绪：`backend/.venv`（用 `.venv/bin/python`）与 `frontend/node_modules` 均已通过 APFS 克隆准备在工作树内。
- **严禁触碰主检出 `/Users/yangjing/Desktop/ai-workspace/Fiona` 及其中的 `.venv`、`node_modules` 或任何文件。**
- 复现与现状见同目录 `01-repro.md` 与 `verify/01-repro-before-fix.txt`（`VERDICT: BYPASS_REPRODUCED`，`non_owner_leaks: 17, hidden_leaks: 5, owner_non_canonical_200: 4`）。

## 给执行者的硬规矩（先读）

1. **白名单（只允许修改或新增下列文件，其余任何文件一字不动、不得新建）**：
   - 修改：`backend/main.py`
   - 新增：`backend/tests/test_uploads_security_hardening.py`
   - 修改：`frontend/package.json`
   - 修改：`frontend/package-lock.json`
   - 修改：`.github/workflows/quality.yml`
   - 修改：`README.md`
   - 修改：`CLAUDE.md`
   - 修改：`frontend/README.md`
   - 修改：`docs/ARCHITECTURE.md`
   - 修改：`PLAN.md`
   - 新增：`docs/tasks/2026-12-20-tech-debt/03-impl.md`（变更总结）
2. **既有测试一字不许改**：不得修改 `backend/tests/` 下任何既有文件（含 `conftest.py`）的输入、断言或夹具；新测试只写入 `backend/tests/test_uploads_security_hardening.py`。
3. **保护文件**：不得修改 `frontend/AGENTS.md`（如果 `next` 构建误改了它，立刻恢复原状或报告）；不得修改或删除 `docs/tasks/2026-12-20-tech-debt/` 下已有的 `01-repro.md`、`02-spec.md`、`verify/`。不得修改 `.env*`、不得新增数据库表或迁移、不得修改 `backend/requirements*.txt`、不得修改业务源码中的其他文件。
4. **禁止 Git 写操作**：不要执行 `git commit`、`git add`、`git stash`、`git checkout`（切分支/丢改动）、`git reset`、`git push`。所有改动留在当前工作树，等待主控门禁验收。
5. **用工作流（workflow 工具）并行**：在脚本里用 `parallel()` 同时运行 3 个 agent，按文件不重叠拆分，每个 agent 的任务说明必须自包含（因为它们看不到你的对话），并明确写明**不得调用 subagent / subagent_fork / workflow**：
   - **Agent A**：只负责 `backend/main.py` 与 `backend/tests/test_uploads_security_hardening.py`（见 §4.A）。
   - **Agent B**：只负责 `frontend/package.json` 与 `frontend/package-lock.json`（见 §4.B）。
   - **Agent C**：只负责 `.github/workflows/quality.yml`、`README.md`、`CLAUDE.md`、`frontend/README.md`、`docs/ARCHITECTURE.md`、`PLAN.md`（见 §4.C）。
   主代理只做拆分、派发、汇总、白名单核对、最终验证与撰写 `03-impl.md`；报告开头必须列拆分表，如实列出全部派出过的代理。agent 失败先读结果再决定，不许盲目重派。
6. **沙箱环境注意**：
   - 所有 npm 命令前必须设 `export npm_config_cache=/tmp/fiona-npm-cache`。
   - 跑 pytest 时建议带 `env -u NO_PROXY -u no_proxy`（防 `[::1]` 解析报错）。
   - 若沙箱禁止监听端口导致 `route_smoke.py` 或真实 `uvicorn` 子进程测试无法运行，照常写完代码与测试、把能跑的跑完，记录准确错误原文写入 `03-impl.md`，留给主控在沙箱外执行；这种情况不算停工理由。
7. **何时停下来问**：
   - 只有影响「实现什么」或遇到硬阻塞时才停下来并汇报证据（不要自己绕过、不要回滚已完成工作）：
     1. 规格自相矛盾，或你实测到的事实与规格不符（你实测到的事实优先于本规格断言）；
     2. 既有测试出现失败；
     3. 升级 `next@16.5.3` / `eslint-config-next@16.5.3` / `cross-spawn` / `semver` 后构建或 `tsc` 失败、`lint` 新增 error 或 warning 超过 25 个、`npm audit --omit=dev` 仍非 0 漏洞，或锁文件必须引入 `overrides` / 大面积无关依赖漂移才能清零；
     4. `route_smoke.py` 升级前后输出存在任何差异（若沙箱允许监听端口）。
8. **`03-impl.md` 必须包含**：拆分表、修改了哪些文件、实现了什么、与 §4 任务清单逐项对应、§5 各项验证命令的实际输出摘要、锁文件全部变动包清单（包名、旧版本→新版本、新增/删除）、未完成或需人工确认的地方。

---

## 1. 产品目标

一次打包清理 Chloe / Fiona 的三项技术债，且**所有正常用户可见行为保持不变**：
1. 彻底封堵 `/uploads` 私有聊天图片（`generated_*`、`reference_*`）和隐藏临时文件（`.*`）的两处越权绕过（大小写形似名 + `%3F`/`%23` 路径截断），并统一 `backend/main.py` 全部 4 处路径判断使用 ASGI 路由路径 + 双层纵深防御（中间件 + `StaticFiles` 子类）。
2. 升级前端生产依赖全部 3 项已知漏洞包（`next`/`eslint-config-next` 精确升至 `16.5.3`，更新 `cross-spawn` 与 `semver`），让 `npm audit --omit=dev` 归零（0 漏洞）。
3. 将 `.github/workflows/quality.yml` 中 `backend` 作业的 `timeout-minutes` 从 `15` 放宽到 `25`，避免后端测试贴线超时被取消。

---

## 2. 现状事实（主控已核实，行号按 `45eadb3`）

- **`backend/main.py`**：
  - L7-9：`import os` / `import posixpath` / `import time`（无 `import re`）。
  - L32：`from fastapi.staticfiles import StaticFiles`。
  - L181（`_handle_rate_limit_exceeded`）：`if request.url.path.rstrip("/") == "/chat-model/test":`
  - L191：`app.mount("/uploads", StaticFiles(directory=media.UPLOADS_DIR), name="uploads")`
  - L242：`_API_DOCS_PREFIXES = ("/docs", "/redoc", "/openapi.json")`
  - L260-343（`require_auth` 中间件）：L262 `path = request.url.path`；L275 `upload_path = posixpath.normpath("/" + path.lstrip("/"))`；L276-278 `hidden_upload`；L279-280 `OPTIONS` 预检；L281 `private_chat_image` 使用区分大小写的 `startswith(("generated_", "reference_", ".generated_", ".reference_"))`；L282-284 DEV 回环免鉴权放行；L328-331 鉴权后检查 `hidden_upload`（404 `{"detail": "Not Found"}`）与 `private_chat_image`（404 `{"detail": "图片不存在或无权访问"}`，`Cache-Control: private, no-store`）；L335-342 成功后对 `private_chat_image` 加 `Cache-Control: private, no-store` 及 `?download=1` 的 `Content-Disposition`。
  - L349（`private_song_responses`）：`is_song = request.url.path == "/songs" or request.url.path.startswith("/songs/")`
  - L358（`private_local_watch`）：`if request.url.path == "/local-watch" or request.url.path.startswith("/local-watch/"):`
- **Starlette 实测行为**：
  - `URL(scope)` 构造时，`scope["path"] == "/uploads/?/../generated_111.png"` 会使 `request.url.path == "/uploads/"`、`request.url.query == "/../generated_111.png"`；`"/uploads/#/../generated_111.png"` 会使 `request.url.path == "/uploads/"`。
  - `Mount.matches` 与 `StaticFiles.get_path` 使用 `starlette.routing.get_route_path(scope)` + `os.path.normpath(os.path.join(*route_path.split("/")))`，因此直接读到了 `generated_111.png` 或 `.upload_secret123`。
- **规范文件名四处定义（保持原样，不修改）**：
  - `backend/tools/image_generation.py:46` `_REFERENCE_IMAGE_PATH = re.compile(r"/uploads/((?:generated|reference)_[0-9a-f]{32}\.png)")`
  - `backend/utils/reference_images.py:118` `f"reference_{uuid.uuid4().hex}.png"`
  - `backend/database.py:640,648` `re.fullmatch(r"/uploads/(?:generated|reference)_[0-9a-f]{32}\.png", path)`
  - `frontend/lib/generatedImages.ts` `/^\/uploads\/(?:generated|reference)_[a-f0-9]{32}\.png$/`
- **既有 `/uploads` 用法与测试**：
  - 真实应用所有上传文件均扁平放在 `uploads/` 根目录（普通图 `<32hex>.<ext>`、广场媒体 `plaza_<hex>.<ext>`、临时文件 `.upload_*`/`.generated_*`/`.reference_*`），**无子目录需求**。
  - `backend/tests/conftest.py` 在收集阶段将 `FIONA_UPLOADS_DIR` 指到会话临时目录；`client` fixture 为 `DEV_MODE=1` 回环；`dev_headers = {"X-Dev-User": "smoke_tester"}`。
  - `backend/tests/test_byok_pending_image_access.py` 测试 `claim_pending_generated_image` + `GET /uploads/generated_<32hex>.png`。
  - `backend/tests/test_image_generation.py:862-873` 测试 `/uploads/existing.png`（DEV 回环 200）、`/uploads/unused/%2e%2e/{filename}`（401）、`/uploads//{filename}`（401）。
  - `backend/tests/test_chat_external_references.py:488-519` 测试规范名与 `.reference_`/`.generated_` 未提交临时名及 `/uploads/unused/%2e%2e/`（401）。
  - `backend/tests/test_dev_loopback.py:27` 测试远端访问 `/uploads/nonexistent.jpg`（401）。
- **前端基线（`45eadb3`）**：
  - `frontend/package.json`：`"next": "16.4.3"`（dependencies）、`"eslint-config-next": "16.4.3"`（devDependencies），均为精确版本。
  - `npm audit --omit=dev`：3 项漏洞（`cross-spawn 7.0.6` critical，`next 16.4.3` moderate，`semver 7.8.5` moderate）。
    - `cross-spawn 7.0.6` 的父范围：`@react-three/drei -> cross-env@7.0.3` 要求 `"cross-spawn": "^7.0.1"`；`eslint@9.39.4` 也引用 `cross-spawn@7.0.6`。registry 上存在 `7.1.2`（在 `^7.0.1` 范围内）。
    - `semver 7.8.5` 为 `sharp@0.35.5` 的 `optional` 依赖（`dev: false`）。
    - `next@16.5.3` 和 `eslint-config-next@16.5.3` 为目标修复版本（均精确钉死，不加 `^`）。
  - `npm run lint`：`0 errors, 25 warnings`；`npx tsc --noEmit`：0 错误。
  - `route_smoke.py` 升级前基线已存 `/tmp/fiona-tech-debt/route-before.json`（17 条用例）。
- **CI 与文档红线**：
  - `.github/workflows/quality.yml:30`：`backend` 作业为 `timeout-minutes: 15`。
  - `CLAUDE.md` 当前 `69,219` 字节；既有测试 `backend/tests/test_discuss_docs.py:113` 和 `backend/tests/test_discuss_chat_docs.py:140` 强制断言 `len(raw) <= 69_300`。**只允许将 `16.4.3` 等长替换为 `16.5.3`，不得增加 `CLAUDE.md` 任何字节。**
  - 当前 `16.4.3` 作为“现行事实”出现的位置：`README.md:25`、`CLAUDE.md:8`、`frontend/README.md:3`。（`PLAN.md:499,501` 是 2026-10-27 的历史条目，**不要修改**。）

---

## 3. 核心设计方案

1. **统一路由路径**：`main.py` 定义 `_request_route_path(request: Request) -> str` 返回 `get_route_path(request.scope)`，替换 `main.py` 全部 4 处 `request.url.path`，消除 `URL.path` 对 `%3F`/`%23` 的截断。
2. **正向扁平文件名分类器** `_classify_upload_route_path(path: str) -> tuple[str, str | None]`：
   - 仅接受单段、无斜杠/反斜杠、无 `?`/`#`、无控制字符、非 `.`/`..`、不以 `.` 开头、不以 `.` 或空格结尾的扁平文件名。
   - 精准 `fullmatch` `_PRIVATE_CHAT_IMAGE_NAME`（`(?:generated|reference)_[0-9a-f]{32}\.png`）→ `("private", f"/uploads/{name}")`。
   - `casefold()` 命中 `("generated_", "reference_", ".generated_", ".reference_")` 但不匹配规范正则 → `("rejected", None)`。
   - 其余合法扁平文件名 → `("ordinary", f"/uploads/{name}")`。
   - 一切不合法 `/uploads` 路径（裸 `/uploads`、`/uploads/`、`//`、`/./`、`/../`、子目录、`%3F`、`%23`、`\`、控制字符、尾点、尾空格等）→ `("rejected", None)`。
3. **双层纵深防御**：
   - 第一层（`require_auth`）：入口 `pop` 掉外部可能注入的 `_UPLOADS_AUTH_SCOPE_KEY`；`DEV_MODE=1` 回环免鉴权放行**仅限** `upload_kind == "ordinary"`；鉴权通过后 `rejected` 直接 404（带 `Cache-Control: private, no-store`）；`private` 校验归属失败直接 404（`{"detail": "图片不存在或无权访问"}`，带 `Cache-Control: private, no-store`）；允许进入静态服务的请求在 `request.scope[_UPLOADS_AUTH_SCOPE_KEY]` 写入精确的规范路径 `upload_path`。
   - 第二层（`_GuardedUploadsStaticFiles(StaticFiles)`）：覆写 `__call__`，对 `scope["type"] == "http"` 复核 `full_path = "/uploads" + get_route_path(scope)`、`kind in ("private", "ordinary")` 且 `scope.get(_UPLOADS_AUTH_SCOPE_KEY) == canonical`；任何一项不成立直接返回 404（`{"detail": "Not Found"}`，`Cache-Control: private, no-store`），绝不调用 `super().__call__`。

---

## 4. 执行者任务清单（按文件不重叠拆分，workflow `parallel()` 并发执行）

### 4.A 后端加固与新测试（Agent A：只动 `backend/main.py` 和新增 `backend/tests/test_uploads_security_hardening.py`）

1. **`backend/main.py`**：
   - 在 `import posixpath` 后新增 `import re`。
   - 从 `starlette.routing` 导入 `get_route_path`。
   - 在 `_API_DOCS_PREFIXES` 之后新增：
     ```python
     # A private chat image is only ever written under this exact lowercase name
     # (tools/image_generation.py, utils/reference_images.py, database.py, frontend
     # lib/generatedImages.ts). Anything that merely resembles it is refused below.
     _PRIVATE_CHAT_IMAGE_NAME = re.compile(r"(?:generated|reference)_[0-9a-f]{32}\.png")
     _PRIVATE_CHAT_PREFIXES = ("generated_", "reference_", ".generated_", ".reference_")
     _UPLOADS_AUTH_SCOPE_KEY = "_fiona_uploads_authorized_path"


     def _request_route_path(request: Request) -> str:
         """Return the exact ASGI route path used by Starlette Router/Mount/StaticFiles."""
         return get_route_path(request.scope)


     def _classify_upload_route_path(path: str) -> tuple[str, str | None]:
         """Classify /uploads requests using a positive flat-filename contract."""
         if path != "/uploads" and not path.startswith("/uploads/"):
             return ("not_upload", None)
         rel = path[len("/uploads"):]
         if not rel.startswith("/"):
             return ("rejected", None)
         name = rel[1:]
         if (
             not name
             or "/" in name
             or "\\" in name
             or "?" in name
             or "#" in name
             or any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in name)
             or name in (".", "..")
             or name.startswith(".")
             or name.endswith((".", " "))
         ):
             return ("rejected", None)
         canonical = f"/uploads/{name}"
         if _PRIVATE_CHAT_IMAGE_NAME.fullmatch(name) is not None:
             return ("private", canonical)
         if name.casefold().startswith(_PRIVATE_CHAT_PREFIXES):
             return ("rejected", None)
         return ("ordinary", canonical)


     class _GuardedUploadsStaticFiles(StaticFiles):
         """Defense-in-depth static handler that refuses unverified or non-canonical upload paths."""

         async def __call__(self, scope, receive, send) -> None:
             if scope.get("type") == "http":
                 full_path = "/uploads" + get_route_path(scope)
                 kind, canonical = _classify_upload_route_path(full_path)
                 if kind not in ("private", "ordinary") or scope.get(_UPLOADS_AUTH_SCOPE_KEY) != canonical:
                     response = JSONResponse(
                         {"detail": "Not Found"},
                         status_code=404,
                         headers={"Cache-Control": "private, no-store"},
                     )
                     await response(scope, receive, send)
                     return
             await super().__call__(scope, receive, send)
     ```
   - 挂载点改为：
     `app.mount("/uploads", _GuardedUploadsStaticFiles(directory=media.UPLOADS_DIR), name="uploads")`
   - `_handle_rate_limit_exceeded`、`private_song_responses`、`private_local_watch` 中全部 3 处 `request.url.path` 改为 `_request_route_path(request)`。
   - `require_auth`：
     - 函数开头先 `request.scope.pop(_UPLOADS_AUTH_SCOPE_KEY, None)`。
     - `path = _request_route_path(request)`。
     - 替换原 `upload_path`/`hidden_upload`/`private_chat_image` 与 DEV 回环放行段为：
       ```python
       upload_kind, upload_path = _classify_upload_route_path(path)
       if request.method == "OPTIONS" and not studio_path:  # CORS 预检
           return await call_next(request)
       private_chat_image = upload_kind == "private"
       rejected_upload = upload_kind == "rejected"
       if (upload_kind == "ordinary"
               and os.getenv("DEV_MODE", "0") == "1" and is_loopback_client(request)):
           request.scope[_UPLOADS_AUTH_SCOPE_KEY] = upload_path
           return await call_next(request)
       ```
     - 鉴权通过（`request.state.user = user`）之后：
       ```python
       if rejected_upload:
           return JSONResponse(
               {"detail": "Not Found"},
               status_code=404,
               headers={"Cache-Control": "private, no-store"},
           )
       if private_chat_image and not await _can_view_generated_image(user, upload_path):
           return JSONResponse(
               {"detail": "图片不存在或无权访问"},
               status_code=404,
               headers={"Cache-Control": "private, no-store"},
           )
       if upload_kind in ("private", "ordinary"):
           request.scope[_UPLOADS_AUTH_SCOPE_KEY] = upload_path
       ```
     - 保留原有响应后处理（`studio_path` / `/chat-model` 的 `Cache-Control`，以及 `private_chat_image` 的 `Cache-Control: private, no-store` 与 `?download=1` 的 `Content-Disposition`）。
     - **注意**：对 `rejected_upload` 不走 `DEV_MODE=1` 回环免鉴权，因此匿名访问仍返回 401（与原有隐藏文件/非规范私有图既有测试断言一致，如 `test_image_generation.py:872-873`、`test_chat_external_references.py:499`）。

2. **`backend/tests/test_uploads_security_hardening.py`**（新文件，自包含、不依赖 git 历史或 `frontend/node_modules`、结束时清理自己写入 `media.UPLOADS_DIR` 的文件）：
   - 覆盖以下全部场景（利用 `mount.app` spy 断言被拒请求**绝不**到达静态文件处理器，且响应头带 `Cache-Control: private, no-store`）：
     1. 大小写形似名变体（`GENERATED_...png`、`Generated_...png`、`generated_<UPPER>.png`、`generated_...PNG`、`REFERENCE_...png`、`Reference_...png`、`GeNeRaTeD_...png`）：在 `DEV_MODE=1` 与 `DEV_MODE=0`（真实 JWT）下，owner 与 other 均 404 `{"detail": "Not Found"}` 且带 `private, no-store`、anon 401、`static_hits == []`。
     2. 规范 `generated_<32hex>.png` 与 `reference_<32hex>.png`：owner 200（`image/png`、`no-store`、`?download=1` 含正确 `Content-Disposition`），other 404 `{"detail": "图片不存在或无权访问"}`（`no-store`），anon 401，孤儿图（未入库）owner 404。
     3. 隐藏临时名（`.GENERATED_tmp12345`、`.Reference_tmp12345`、`.upload_tmp12345`）：owner/other 404（`no-store`），anon 401，`static_hits == []`。
     4. 路径分隔符 / 穿越 / 非扁平名：`%3F/../`、`%23/../`、`//%3F/../`、`/uploads/unused/%2e%2e/`、`/uploads/./`、`/uploads//`、`/uploads/subdir/`、`/uploads/<gen>/`、`/uploads/%5c..%5c<gen>`、`/uploads/<plain>.`（尾点）、`/uploads/<plain>%20`（尾空格）、控制字符（如 `%00` / `%0a`）、裸 `/uploads` 与 `/uploads/`：在 `DEV_MODE=1` 与 `DEV_MODE=0` 下均拒绝（已登录 404 带 `no-store`，匿名 401，`static_hits == []`）。
     5. 真实 `uvicorn` 原始 HTTP socket 回归测试（使用临时 DB / 临时 uploads / 空 env file / 随机空闲端口 / `http.client.HTTPConnection`）：在 `DEV_MODE=0` 与 `DEV_MODE=1` 下验证 `%3F/../`、`%23/../`、`//%3F/../`、`GENERATED_...`、`Reference_...`、隐藏临时文件全部拦截、无字节泄露且无 `non_canon_200`；规范路径与普通上传对照正常。（若沙箱不允许绑定监听端口，需在 `03-impl.md` 明确记录错误并勿使用静默 `skip`。）
     6. 正则与跨层一致性：`_PRIVATE_CHAT_IMAGE_NAME` 与 `tools.image_generation._REFERENCE_IMAGE_PATH` 一致；`database.save_message` 拒收大写 `REFERENCE_...`；若 `frontend/lib/generatedImages.ts` 存在则核对正则字面量（若不存在则跳过该子检查或以独立函数读取——注意不依赖 `frontend/node_modules`）。
     7. 普通上传保留：`DEV_MODE=1` 回环下普通 `<32hex>.png` 匿名与他人都返回 200 且字节一致；`DEV_MODE=0` 下匿名 401、已登录 200。
     8. 第二层纵深防御 `_GuardedUploadsStaticFiles` 直接调用测试：构造 raw ASGI `scope`（绕过 `require_auth`），测试缺少 `_UPLOADS_AUTH_SCOPE_KEY`、伪造错误路径的 `_UPLOADS_AUTH_SCOPE_KEY`、`?`/`#` 截断路径、子目录路径、大小写形似路径、尾点/尾空格/反斜杠路径全部返回 404 + `private, no-store` 且不读取磁盘文件；仅当 `scope[_UPLOADS_AUTH_SCOPE_KEY] == canonical` 且路径合法时返回 200。另测外部通过 `require_auth` 伪造 `scope[_UPLOADS_AUTH_SCOPE_KEY]` 会被入口 `pop` 掉。
     9. `_request_route_path` 跨中间件一致性测试：`/songs/%3F/status`（验证响应含 `Cache-Control: private, no-store`）、`/local-watch/%3F/heartbeat`（`FIONA_LOCAL_WATCH=0` 时返回 404 `private, no-store`）、`/chat-model/test` 限流响应形态不变。

### 4.B 前端生产依赖安全升级（Agent B：只动 `frontend/package.json` 和 `frontend/package-lock.json`）

1. 在 `frontend/` 下设 `export npm_config_cache=/tmp/fiona-npm-cache`。
2. 精确升级 `next` 与 `eslint-config-next`：
   `npm install --save-exact next@16.5.3 eslint-config-next@16.5.3`
   （确认 `package.json` 中两者均为精确 `"16.5.3"`，不加 `^`，**其他任何依赖条目不得改动**。）
3. 运行 `npm audit --omit=dev` 检查残留漏洞，对 `cross-spawn` 与 `semver` 执行定向最小范围更新：
   `npm update cross-spawn semver`
   （禁止使用 `npm audit fix --force`；禁止添加 `overrides` 除非确认无其他解且先停下来报告用户；**审查 `git diff frontend/package-lock.json`** 确保只变更升级目标及其必要子依赖，不引入无关大版本漂移或异常 wasm 包。）
4. 清理并复装验证：`rm -rf node_modules .next && npm ci`。
5. 执行验证并保留原始摘要：
   - `npm audit --omit=dev`（必须退出 0，**0 vulnerabilities**）
   - `npm audit --audit-level=high`（仅记录结果）
   - `npm run lint`（必须 0 errors、warnings ≤ 25）
   - `npx tsc --noEmit`（必须退出 0）
   - `FIONA_BACKEND_ORIGIN=http://127.0.0.1:8091 npm run build`（必须退出 0，确认无 `Invalid next.config` / `Unrecognized key` / 新增 `deprecated` 告警，以及不再报 `SecurityFatalError`）
   - 核对 `git status -- frontend/AGENTS.md` 必须干净；若被 `next` 改写请立即停下报告或按要求处理（不擅自 git checkout 外部文件，交由主控处理）。
   - 跑路由冒烟（若沙箱允许监听端口）：
     `env -u NO_PROXY -u no_proxy python3 ../docs/tasks/2026-12-20-tech-debt/verify/route_smoke.py --frontend-dir "$PWD" --output /tmp/fiona-tech-debt/route-after.json --frontend-port 3091 --backend-port 8091`
     并与 `/tmp/fiona-tech-debt/route-before.json` 逐字节对比必须完全一致。
6. 整理 `frontend/package-lock.json` 中全部版本有变化、新增、删除的包清单供 `03-impl.md` 写入。

### 4.C CI 后端超时放宽与文档同步（Agent C：只动 `.github/workflows/quality.yml`、`README.md`、`CLAUDE.md`、`frontend/README.md`、`docs/ARCHITECTURE.md`、`PLAN.md`）

1. `.github/workflows/quality.yml`：仅把第 30 行 `backend` 作业下的 `timeout-minutes: 15` 改为 `timeout-minutes: 25`。其余行一字不动。
2. 全仓等长替换现行 Next.js 版本陈述（不改历史记录）：
   - `README.md:25`：`Next.js 16.4.3` → `Next.js 16.5.3`
   - `CLAUDE.md:8`：`Next.js 16.4.3` → `Next.js 16.5.3`（**严禁改动 `CLAUDE.md` 其他任何字符，确保字节数仍为 `69,219 <= 69,300`**）
   - `frontend/README.md:3`：`Next.js 16.4.3` → `Next.js 16.5.3`
   - **不要修改** `PLAN.md:499,501` 的历史条目和 `docs/tasks/` 下的旧记录。
3. `docs/ARCHITECTURE.md`：在 `/uploads/` 与安全边界相关段落（约 L314 附近或紧随其后）简洁补充 2-3 句说明：`main.py` 的路由与鉴权判定统一使用 ASGI 路由路径（`starlette.routing.get_route_path(request.scope)`），消除 `request.url.path` 对 `%3F`/`%23` 的截断差异；`/uploads/` 仅放行单段扁平合法文件名，私有聊天图仅匹配精确小写规范名 `generated_<32位hex>.png` / `reference_<32位hex>.png`，大小写形似名、隐藏名、含分隔符/穿越/尾点尾空格路径均返回 404（带 `Cache-Control: private, no-store`）；并通过 `_GuardedUploadsStaticFiles` 在静态服务入口二次复核授权标记。**不得改动 `docs/ARCHITECTURE.md` 中既有讨论群隐私/清理段落的原文**（有测试逐句锁定）。
4. `PLAN.md`：在文末追加 `## 2026-12-20：技术债清理（/uploads 鉴权加固、前端生产依赖升级与 CI 后端时限）` 小节，简述三项修复内容与影响（验证数字留占位符或写明“以最终门禁为准”，不要编造未实跑的数字；不要改动现有历史条目）。

---

## 5. 验收命令（主代理汇总完成后运行并把原始摘要写进 `03-impl.md`）

1. `git status --porcelain --untracked-files=all`：确认全部改动 ⊆ §白名单，无残留临时文件。
2. `git diff -- backend/tests/`：确认为空（既有测试一字未改）。
3. `wc -c CLAUDE.md`：确认 `<= 69300`（应精确为 `69219`）。
4. `git diff -- .github/workflows/quality.yml`：确认仅第 30 行 `15` → `25`。
5. `git diff -- frontend/package.json`：确认仅 `next` 与 `eslint-config-next` 变为 `"16.5.3"`。
6. 后端相关测试与全量检查（在 `backend/` 下，带 `env -u NO_PROXY -u no_proxy`）：
   - 新测试：`.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py`
   - 文档守卫 + 上传/鉴权既有子集：`.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_public_surface.py tests/test_dev_loopback.py tests/test_byok_pending_image_access.py tests/test_upload_metadata.py tests/test_chat_image_generation.py tests/test_chat_image_editing.py tests/test_image_generation.py tests/test_chat_external_references.py tests/test_reference_images.py tests/test_health_and_startup.py tests/test_db_txn_static.py tests/test_discuss_docs.py tests/test_discuss_chat_docs.py`
   - 修复后复现脚本（若沙箱允许监听端口）：`.venv/bin/python ../docs/tasks/2026-12-20-tech-debt/verify/repro_uploads_bypass.py "$PWD"`（期望退出 0、`VERDICT: ALL_BLOCKED`）。
7. 前端审计、lint、tsc、build、路由冒烟对比（由 Agent B 与主代理核对，摘要写入 `03-impl.md`）。
