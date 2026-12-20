# 03 · 实现报告 — Fiona / Chloe 技术债清理

- 日期：2026-12-20
- 工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-tech-debt-20261220`
- 分支：`fix/tech-debt-2026-12-20`（基线 `45eadb3`）
- 分级：L2（高风险权限改动）
- 主检出 `/Users/yangjing/Desktop/ai-workspace/Fiona` 全程未被触碰；未执行任何 Git 写操作；改动全部留在工作树。

## 拆分表（全部派出过的代理）

主代理只做拆分、派发、汇总、白名单核对、最终验证与撰写本文件；通过 workflow 工具在脚本中用 `parallel()` 同时派出 3 个代理，按文件不重叠拆分，每个任务说明自包含，并明确禁止调用 `subagent` / `subagent_fork` / `workflow`；未传 model / reasoning_effort 参数。三个代理均报告未调用子代理。

| 代理 | 负责文件（互不重叠） | 任务 | 状态 |
|---|---|---|---|
| Agent A | 修改 `backend/main.py`；新增 `backend/tests/test_uploads_security_hardening.py` | `backend/main.py` 路径与鉴权加固 + 新建 9 类安全回归测试 | 完成 |
| Agent B | 修改 `frontend/package.json`、`frontend/package-lock.json` | `next` / `eslint-config-next` 精确升至 16.5.3，定向更新 `cross-spawn` / `semver`，清零生产依赖审计并跑完全部前端验证与路由冒烟 | 完成 |
| Agent C | 修改 `.github/workflows/quality.yml`、`README.md`、`CLAUDE.md`、`frontend/README.md`、`docs/ARCHITECTURE.md`、`PLAN.md` | CI 后端超时 15→25，三处现行 Next.js 版本等长替换，补充架构说明与 PLAN 记录 | 完成 |

## 修改文件清单

修改（9 个）：

- `backend/main.py`
- `frontend/package.json`
- `frontend/package-lock.json`
- `.github/workflows/quality.yml`
- `README.md`
- `CLAUDE.md`
- `frontend/README.md`
- `docs/ARCHITECTURE.md`
- `PLAN.md`

新增（2 个）：

- `backend/tests/test_uploads_security_hardening.py`
- `docs/tasks/2026-12-20-tech-debt/03-impl.md`（本报告）

全部改动 ⊆ 规格白名单。受保护文件确认未改：`frontend/AGENTS.md`（`git status --porcelain -- frontend/AGENTS.md` 为空）、`backend/tests/` 既有文件（`git diff -- backend/tests/` 为空）、`docs/tasks/2026-12-20-tech-debt/` 下已有 `01-repro.md` / `02-spec.md` / `verify/`、`.env*`、`backend/requirements*.txt`、数据库/迁移；未新增数据表或迁移。`git status` 中 `docs/tasks/2026-12-20-tech-debt/01-repro.md`、`02-spec.md`、`verify/` 的未跟踪条目是工作树初始即存在的受保护文件，不是本次产物。

## 实现了什么

### 1. 后端 `/uploads` 鉴权加固（Agent A）

`backend/main.py`：

- 新增 `import re`、`from starlette.routing import get_route_path`。
- 在 `_API_DOCS_PREFIXES` 之后新增：
  - `_PRIVATE_CHAT_IMAGE_NAME = re.compile(r"(?:generated|reference)_[0-9a-f]{32}\.png")`、`_PRIVATE_CHAT_PREFIXES`、`_UPLOADS_AUTH_SCOPE_KEY = "_fiona_uploads_authorized_path"`。
  - `_request_route_path(request)` → `get_route_path(request.scope)`。
  - `_classify_upload_route_path(path)`：正向单段扁平文件名契约；非法/非扁平/裸 `/uploads` 等返回 `("rejected", None)`；精确规范私有名返回 `("private", canonical)`；`casefold()` 命中四类前缀但不匹配规范名返回 `("rejected", None)`；其余合法扁平名返回 `("ordinary", canonical)`。
  - `_GuardedUploadsStaticFiles(StaticFiles)`：`__call__` 对 `http` 复核 `full_path = "/uploads" + get_route_path(scope)`、分类为 `private`/`ordinary` 且 `scope[_UPLOADS_AUTH_SCOPE_KEY] == canonical`，否则直接 404 `{"detail": "Not Found"}` + `Cache-Control: private, no-store`，不调用 `super().__call__`。
- 挂载点改为 `app.mount("/uploads", _GuardedUploadsStaticFiles(directory=media.UPLOADS_DIR), name="uploads")`。因新类定义在 `_API_DOCS_PREFIXES` 之后（原挂载点在 L191，早于类定义会 `NameError`），挂载调用移至类定义之后。
- `main.py` 全部 4 处 `request.url.path`（`_handle_rate_limit_exceeded`、`require_auth`、`private_song_responses`、`private_local_watch`）均改为 `_request_route_path(request)`，全文 grep 无残留。
- `require_auth`：开头 `pop` 掉外部可能注入的 `_UPLOADS_AUTH_SCOPE_KEY`；使用 `_request_route_path`；DEV_MODE=1 回环免鉴权仅限 `ordinary` 并写入 canonical 授权标记；鉴权通过后 `rejected` 返回 404 `{"detail": "Not Found"}` + `private, no-store`；`private` 归属校验失败返回 404 `{"detail": "图片不存在或无权访问"}` + `private, no-store`；允许进入静态服务的 `private`/`ordinary` 写入 `request.scope[_UPLOADS_AUTH_SCOPE_KEY] = upload_path`；保留 `studio_path` / `/chat-model` 缓存头与 `private_chat_image` 的 `Cache-Control: private, no-store` 及 `?download=1` 的 `Content-Disposition`（`posixpath.basename(upload_path)`）。

`backend/tests/test_uploads_security_hardening.py`（17 项测试，自包含、不依赖 git 历史或 `frontend/node_modules`，结束时清理临时目录/文件）：

1. `test_case_variant_private_names_are_denied_everywhere`（DEV_MODE=1/0 × 7 种大小写形似名）：owner/other 404 `{"detail": "Not Found"}` + `private, no-store`，匿名 401，静态处理器 spy 零命中。
2. `test_canonical_private_images_enforce_owner_in_dev_and_production`（1/0）：规范 `generated_<32hex>.png` / `reference_<32hex>.png` owner 200（`image/png`、`no-store`、到达静态处理器；`?download=1` 同内容且 `Content-Disposition` 正确），other 404 `{"detail": "图片不存在或无权访问"}` + `no-store`，匿名 401，孤儿图 owner/other 404 且不达静态处理器。
3. `test_hidden_temporary_upload_names_are_rejected`（1/0）：`.GENERATED_tmp12345`、`.Reference_tmp12345`、`.upload_tmp12345` owner/other 404 + `no-store`，匿名 401，静态 spy 零命中。
4. `test_traversal_separator_and_non_flat_upload_paths_are_rejected`（1/0，raw ASGI 原始 scope path 绕过 httpx 规范化）：覆盖 `%3F/../`、`%23/../`、`//%3F/../`、`unused/%2e%2e/`、`./`、`//`、`subdir/`、`<gen>/`、`%5c..%5c`、尾点、尾空格、`%00`、`%0a`、裸 `/uploads` 与 `/uploads/`；已登录 404 `Not Found` + `no-store`，匿名 401，静态 spy 零命中，并断言解码原始路径进入 `_request_route_path`。
5. `test_real_uvicorn_raw_http_blocks_uploads_bypasses`：临时 DB/uploads/空 env、随机端口、真实 `uvicorn` 子进程 + `http.client` 原始 HTTP、真实 JWT；DEV_MODE=0/1 下验证 `%3F/../`、`%23/../`、`//%3F/../`、大小写形似名、隐藏临时文件、穿越等全部拦截、无私有/隐藏/普通文件字节泄露且无非规范 200；规范图与普通上传对照正常；`finally` 终止进程并清理临时目录，未 skip。
6. `test_private_image_regex_matches_generation_layer_and_frontend`：`_PRIVATE_CHAT_IMAGE_NAME` 与 `tools.image_generation._REFERENCE_IMAGE_PATH` 15 个样本匹配一致，并只读核对 `frontend/lib/generatedImages.ts` 正则字面量；`test_database_reference_validation_rejects_uppercase_private_names`：引用校验路径下 `database.save_message` 拒收大写/混合大小写私有引用名且不落库，规范小写可保存。
7. `test_ordinary_uploads_remain_public_in_dev_and_require_auth_in_production`（1/0）：普通 `<32hex>.png` 与 `existing.png`；DEV=1 匿名/他人 200 且字节一致；DEV=0 匿名 401、已登录 200。
8. `test_guarded_static_handler_direct_asgi_rejects_untrusted_scopes` + `test_require_auth_pops_injected_scope_key_and_blocks_forged_scope`：raw ASGI 直接调用 `_GuardedUploadsStaticFiles`，缺少/错误/伪造授权 key、`?`/`#` 截断、query string 拼接、子目录、大小写形似、尾点/尾空格/反斜杠、裸 `/uploads` 全部 404 + `private, no-store`，`lookup_path` spy 证明零磁盘读取，仅 canonical + key 匹配返回 200 正确字节；直接调用 `require_auth` 与 raw ASGI 注入验证入口 `pop` 伪造 key、OPTIONS 提前返回也清除、DEV 普通上传覆盖伪造 key、rejected/他人伪造仍 404、owner 错 key 被 canonical 替换、raw OPTIONS 注入 key 被清除后由第二层 404 且 `auth=None`。
9. `test_route_path_consistency_for_songs_and_local_watch` + `test_rate_limit_exceeded_handler_uses_route_path`：`/songs/%3F/status` 401 且含 `Cache-Control: private, no-store`（`/songs%3F/status` 不误判）；`FIONA_LOCAL_WATCH=0` 时 `/local-watch/%3F/heartbeat` 404 `{"detail": "Not Found"}` + `no-store`（`/local-watch%3F/heartbeat` 不误判）；`/chat-model/test` 与带尾斜杠限流响应保持 200 `{"ok": false, "message": "操作太频繁，请稍后再试"}` + `no-store`，截断路径不再走特殊 200 分支。

### 2. 前端生产依赖安全升级（Agent B）

- `frontend/package.json`：`next` 与 `eslint-config-next` 精确 `"16.4.3"` → `"16.5.3"`（无 `^`，其他依赖条目未变，无 `overrides`）。
- `frontend/package-lock.json`：`npm install --save-exact next@16.5.3 eslint-config-next@16.5.3` 后执行 `npm update cross-spawn semver`，再 `rm -rf node_modules .next && npm ci` 复装验证。锁文件仅发生以下变动（删除 0 项、无无关大版本漂移、无异常 wasm 注入；新增 12 项为 `next@16.5.3` 新直接依赖 `@next/safe-image-optimization@0.0.5` 及其官方声明的平台可选包）。

### 3. CI 后端超时与文档同步（Agent C）

- `.github/workflows/quality.yml`：仅第 30 行 `backend` 作业 `timeout-minutes: 15` → `timeout-minutes: 25`，其余行一字未动。
- `README.md:25`、`CLAUDE.md:8`、`frontend/README.md:3`：`Next.js 16.4.3` → `Next.js 16.5.3` 等长替换；`CLAUDE.md` 字节数仍为 `69219 <= 69300`；未修改 `PLAN.md:499,501` 历史条目和 `docs/tasks/` 旧记录。
- `docs/ARCHITECTURE.md`：在 L314 段落后新增一段 3 句说明：`backend/main.py` 路由与鉴权判定统一使用 ASGI 路由路径（`starlette.routing.get_route_path(request.scope)`）消除 `%3F`/`%23` 截断差异；`/uploads/` 仅放行单段扁平合法文件名，私有聊天图仅匹配精确小写规范名 `generated_<32位hex>.png` / `reference_<32位hex>.png`，大小写形似名、隐藏名、含分隔符/穿越/尾点尾空格的路径均返回 404（带 `Cache-Control: private, no-store`）；静态服务入口再由 `_GuardedUploadsStaticFiles` 二次复核授权标记。未改动任何既有句子/段落。
- `PLAN.md`：文末追加 `## 2026-12-20：技术债清理（/uploads 鉴权加固、前端生产依赖升级与 CI 后端时限）` 小节，简述三项修复与影响，验证数字写明「以最终门禁验收结果为准」，未改动现有历史条目。

## 与 §4 任务清单逐项对应

### §4.A 后端加固与新测试

| 条目 | 状态 | 证据/说明 |
|---|---|---|
| 4.A.1 `main.py` 新增 `import re`、`from starlette.routing import get_route_path` | 完成 | `git diff backend/main.py` |
| 4.A.1 `_API_DOCS_PREFIXES` 后新增常量、`_request_route_path`、`_classify_upload_route_path`、`_GuardedUploadsStaticFiles` | 完成 | 代码按规格语义；新类定义于 L245 起 |
| 4.A.1 挂载点改为 `_GuardedUploadsStaticFiles` | 完成 | L303；因类定义在后，挂载调用随之移至类定义后 |
| 4.A.1 全部 4 处 `request.url.path` 改为 `_request_route_path(request)` | 完成 | `grep -n "request\.url\.path" backend/main.py` 无输出 |
| 4.A.1 `require_auth` 入口 pop scope key、`_request_route_path`、分类器替换、DEV 仅 `ordinary`、rejected/private 404 与 no-store、授权标记、响应后处理保留 | 完成 | `backend/main.py` L321-409；新测试 1/3/4/8/9 覆盖 |
| 4.A.2 场景 1 大小写形似名（DEV 1/0，owner/other/anon，static spy，no-store） | 完成 | 17 项测试中的第 1 类（2 参数化用例） |
| 4.A.2 场景 2 规范 generated/reference（owner 200/下载头，other 404 指定文案，anon 401，孤儿 404） | 完成 | 第 2 类（2 参数化用例） |
| 4.A.2 场景 3 隐藏临时名（三类，双模式，no-store，static spy） | 完成 | 第 3 类（2 参数化用例） |
| 4.A.2 场景 4 分隔符/穿越/非扁平/控制字符/裸 uploads（双模式） | 完成 | 第 4 类（2 参数化用例，15 个目标） |
| 4.A.2 场景 5 真实 uvicorn 原始 HTTP socket 回归（双模式、临时 DB/uploads/env、无字节泄露、无 skip） | 完成 | 沙箱允许 127.0.0.1 监听，实际运行通过 |
| 4.A.2 场景 6 正则与跨层一致性（image_generation / database / frontend 正则只读核对） | 完成 | `test_private_image_regex_matches_generation_layer_and_frontend`、`test_database_reference_validation_rejects_uppercase_private_names` |
| 4.A.2 场景 7 普通上传保留（DEV 1/0） | 完成 | 第 7 类（2 参数化用例） |
| 4.A.2 场景 8 第二层 `_GuardedUploadsStaticFiles` 直接调用 + 入口 pop 伪造 key | 完成 | 第 8 类（2 项测试，raw ASGI + lookup_path spy） |
| 4.A.2 场景 9 `_request_route_path` 跨中间件一致性（songs / local-watch / chat-model 限流） | 完成 | 第 9 类（2 项测试） |
| 4.A.2 既有测试一字未改 | 完成 | `git diff -- backend/tests/` 为空 |

### §4.B 前端生产依赖安全升级

| 条目 | 状态 | 证据/说明 |
|---|---|---|
| 4.B.1 `npm_config_cache=/tmp/fiona-npm-cache` | 完成 | Agent B 全程设置；主代理复核时同样设置 |
| 4.B.2 `npm install --save-exact next@16.5.3 eslint-config-next@16.5.3`，仅两处精确版本变化 | 完成 | `git diff frontend/package.json` 仅两行 |
| 4.B.3 `npm update cross-spawn semver`，无 `--force`、无 `overrides`、审查锁文件 | 完成 | 见下方锁文件清单；无删除、无大版本漂移 |
| 4.B.4 `rm -rf node_modules .next && npm ci` | 完成 | exit 0（added 427 packages, audited 428） |
| 4.B.5 全部验证（audit --omit=dev、audit --audit-level=high、lint、tsc、build、AGENTS.md、route_smoke） | 完成 | 结果见 §5 |
| 4.B.6 整理锁文件全部变动包清单 | 完成 | 见下方「锁文件全部变动包清单」 |

### §4.C CI 后端超时放宽与文档同步

| 条目 | 状态 | 证据/说明 |
|---|---|---|
| 4.C.1 `.github/workflows/quality.yml` 仅第 30 行 15→25 | 完成 | `git diff` 仅该一行 |
| 4.C.2 三处现行 Next.js 版本等长替换，不动历史/旧记录 | 完成 | 三文件 `git diff --numstat` 均 `1 1`；`wc -c CLAUDE.md` = 69219 |
| 4.C.3 `docs/ARCHITECTURE.md` 新增 /uploads 安全边界说明，不改既有讨论群隐私/清理段落 | 完成 | `git diff` 仅新增 1 段；文档守卫测试通过 |
| 4.C.4 `PLAN.md` 文末追加指定标题小节，不改历史条目 | 完成 | `git diff` 仅文末新增 8 行 |

## §5 验收命令实际输出摘要

### 1. 工作树白名单与保护检查

- `git status --porcelain --untracked-files=all`：

  ```text
   M .github/workflows/quality.yml
   M CLAUDE.md
   M PLAN.md
   M README.md
   M backend/main.py
   M docs/ARCHITECTURE.md
   M frontend/README.md
   M frontend/package-lock.json
   M frontend/package.json
  ?? backend/tests/test_uploads_security_hardening.py
  ?? docs/tasks/2026-12-20-tech-debt/01-repro.md
  ?? docs/tasks/2026-12-20-tech-debt/02-spec.md
  ?? docs/tasks/2026-12-20-tech-debt/verify/01-repro-before-fix.txt
  ?? docs/tasks/2026-12-20-tech-debt/verify/repro_uploads_bypass.py
  ?? docs/tasks/2026-12-20-tech-debt/verify/route_smoke.py
  ```

  前 10 项为本次白名单改动/新增；后 5 项为初始即存在的任务目录受保护未跟踪文件，未修改。
- `git diff -- backend/tests/`：空（0 行，退出 0）。
- `wc -c CLAUDE.md`：`69219 CLAUDE.md`（`<= 69300`）。
- `git diff -- .github/workflows/quality.yml`：仅 `backend` 作业下 `- timeout-minutes: 15` / `+ timeout-minutes: 25`（第 30 行）。
- `git diff -- frontend/package.json`：仅 `"next": "16.4.3"` → `"16.5.3"` 与 `"eslint-config-next": "16.4.3"` → `"16.5.3"` 两行。
- `git status --porcelain -- frontend/AGENTS.md`：空（干净）。
- 未触碰 `.env*`、`backend/requirements*.txt`、数据库迁移；无新增表/迁移。

### 2. 后端测试与复现脚本

- 新测试（`backend/` 下，`env -u NO_PROXY -u no_proxy`）：

  ```text
  .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py
  .................                                                        [100%]
  17 passed, 46 warnings in 4.74s
  ```

  退出码 0；46 条为 slowapi 既有 `asyncio.iscoroutinefunction` DeprecationWarning。

- 文档守卫 + 上传/鉴权既有子集（命令同规格 §5.6）：

  ```text
  453 passed, 46 warnings in 13.38s
  ```

  退出码 0（含 `test_public_surface.py`、`test_dev_loopback.py`、`test_byok_pending_image_access.py`、`test_upload_metadata.py`、`test_chat_image_generation.py`、`test_chat_image_editing.py`、`test_image_generation.py`、`test_chat_external_references.py`、`test_reference_images.py`、`test_health_and_startup.py`、`test_db_txn_static.py`、`test_discuss_docs.py`、`test_discuss_chat_docs.py`）。

- 修复后复现脚本（沙箱允许 127.0.0.1 监听）：

  ```text
  env -u NO_PROXY -u no_proxy DASHSCOPE_API_KEY=sk-test-placeholder-not-real \
    .venv/bin/python ../docs/tasks/2026-12-20-tech-debt/verify/repro_uploads_bypass.py "$PWD"
  fs_case_insensitive_alias: True
  ...
  SUMMARY: {"non_owner_leaks": 0, "hidden_leaks": 0, "owner_non_canonical_200": 0, "canonical_ok": true}
  VERDICT: ALL_BLOCKED
  ```

  退出码 0。注意：若不提供 `DASHSCOPE_API_KEY`，脚本在 seed 子进程导入 `llm.py` 时以 `openai.OpenAIError: Missing credentials...` 退出 1（脚本未设置占位值，属既有行为；脚本为受保护文件未改，见「未完成 / 需人工确认」）。

### 3. 前端审计、lint、tsc、build 与路由冒烟

均在工作树 `frontend/` 下执行，`export npm_config_cache=/tmp/fiona-npm-cache`：

- `npm audit --omit=dev`：退出码 0，`found 0 vulnerabilities`。
- `npm audit --audit-level=high`：退出码 1，`8 vulnerabilities (7 moderate, 1 high)`（均为 dev-only：high 为 `zod <4.6.6`，moderate 为 `minimatch` 经 `@typescript-eslint/typescript-estree` 链传递）。
- `npm run lint`：退出码 0，`✖ 25 problems (0 errors, 25 warnings)`（与基线一致，无新增 warning）。
- `npx tsc --noEmit`：退出码 0，无输出。
- `FIONA_BACKEND_ORIGIN=http://127.0.0.1:8091 npm run build`：退出码 0；`▲ Next.js 16.5.3 (Turbopack)`、`✓ Compiled successfully in 122ms`、`Finished TypeScript in 729ms`、`Generating static pages ... (20/20)`；无 `Invalid next.config` / `Unrecognized key` / `SecurityFatalError`；无新增 deprecated 告警（仅既有 `Experiments (use with caution): proxyClientMaxBodySize: "25mb"` 提示，基线日志中同样存在）。
- `git status --porcelain -- frontend/AGENTS.md`：空；`next build` 未改写该文件。
- 路由冒烟：

  ```text
  env -u NO_PROXY -u no_proxy python3 ../docs/tasks/2026-12-20-tech-debt/verify/route_smoke.py \
    --frontend-dir "$PWD" --output /tmp/fiona-tech-debt/route-after.json \
    --frontend-port 3091 --backend-port 8091
  wrote 17 cases to /tmp/fiona-tech-debt/route-after.json
  ```

  退出码 0；`cmp /tmp/fiona-tech-debt/route-before.json /tmp/fiona-tech-debt/route-after.json` 退出码 0（逐字节一致）；两者 SHA-256 均为 `ee9fa4d14007ad0f02478d39bd7a37b9a923a02dff3068ad831c7d8bbea5143e`。运行后 3091/8091 端口无残留监听进程。

## 锁文件全部变动包清单

对比 `HEAD:frontend/package-lock.json` 与当前 `frontend/package-lock.json`（`lockfileVersion` 仍为 3；无 `overrides`；删除 0 项；版本变化 46 项 + 新增 12 项；另有根条目 `""` 的 `dependencies.next` 与 `devDependencies.eslint-config-next` 变为 `16.5.3`，以及 `node_modules/tslib` 仅新增 `"optional": true` 元数据，版本未变）。

### 版本变化（46 项，旧版本 → 新版本）

- 升级目标与 Next 工具链（13 项）：
  - `next`：`16.4.3 → 16.5.3`
  - `eslint-config-next`：`16.4.3 → 16.5.3`
  - `@next/env`：`16.4.3 → 16.5.3`
  - `@next/eslint-plugin-next`：`16.4.3 → 16.5.3`
  - `@next/swc-darwin-arm64`：`16.4.3 → 16.5.3`
  - `@next/swc-darwin-x64`：`16.4.3 → 16.5.3`
  - `@next/swc-linux-arm64-gnu`：`16.4.3 → 16.5.3`
  - `@next/swc-linux-arm64-musl`：`16.4.3 → 16.5.3`
  - `@next/swc-linux-x64-gnu`：`16.4.3 → 16.5.3`
  - `@next/swc-linux-x64-musl`：`16.4.3 → 16.5.3`
  - `@next/swc-win32-arm64-msvc`：`16.4.3 → 16.5.3`
  - `@next/swc-win32-x64-msvc`：`16.4.3 → 16.5.3`
  - `@swc/helpers`：`0.5.23 → 0.5.24`
- sharp 依赖组（27 项，next 16.5.3 要求 `sharp ^0.35.6`）：
  - `sharp`：`0.35.5 → 0.35.6`
  - `@img/sharp-darwin-arm64`：`0.35.5 → 0.35.6`
  - `@img/sharp-darwin-x64`：`0.35.5 → 0.35.6`
  - `@img/sharp-freebsd-wasm32`：`0.35.5 → 0.35.6`
  - `@img/sharp-linux-arm`：`0.35.5 → 0.35.6`
  - `@img/sharp-linux-arm64`：`0.35.5 → 0.35.6`
  - `@img/sharp-linux-ppc64`：`0.35.5 → 0.35.6`
  - `@img/sharp-linux-riscv64`：`0.35.5 → 0.35.6`
  - `@img/sharp-linux-s390x`：`0.35.5 → 0.35.6`
  - `@img/sharp-linux-x64`：`0.35.5 → 0.35.6`
  - `@img/sharp-linuxmusl-arm64`：`0.35.5 → 0.35.6`
  - `@img/sharp-linuxmusl-x64`：`0.35.5 → 0.35.6`
  - `@img/sharp-wasm32`：`0.35.5 → 0.35.6`
  - `@img/sharp-webcontainers-wasm32`：`0.35.5 → 0.35.6`
  - `@img/sharp-win32-arm64`：`0.35.5 → 0.35.6`
  - `@img/sharp-win32-ia32`：`0.35.5 → 0.35.6`
  - `@img/sharp-win32-x64`：`0.35.5 → 0.35.6`
  - `@img/sharp-libvips-darwin-arm64`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-darwin-x64`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linux-arm`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linux-arm64`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linux-ppc64`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linux-riscv64`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linux-s390x`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linux-x64`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linuxmusl-arm64`：`1.3.4 → 1.3.5`
  - `@img/sharp-libvips-linuxmusl-x64`：`1.3.4 → 1.3.5`
- 漏洞定向更新（5 项）：
  - `cross-spawn`：`7.0.6 → 7.1.2`
  - `sharp/node_modules/semver`：`7.8.5 → 7.8.6`
  - `semver`（根）：`6.3.1 → 6.3.2`
  - `@typescript-eslint/typescript-estree/node_modules/semver`：`7.8.0 → 7.8.6`
  - `is-bun-module/node_modules/semver`：`7.8.0 → 7.8.6`
- 其他传递依赖（1 项）：
  - `fastq`：`1.20.3 → 1.20.5`

### 新增（12 项）

- `@next/safe-image-optimization`：`0.0.5`
- `@next/safe-image-optimization-darwin-arm64`：`0.0.5`
- `@next/safe-image-optimization-darwin-x64`：`0.0.5`
- `@next/safe-image-optimization-freebsd-wasm`：`0.0.5`
- `@next/safe-image-optimization-linux-arm64-gnu`：`0.0.5`
- `@next/safe-image-optimization-linux-arm64-musl`：`0.0.5`
- `@next/safe-image-optimization-linux-riscv64-gnu`：`0.0.5`
- `@next/safe-image-optimization-linux-x64-gnu`：`0.0.5`
- `@next/safe-image-optimization-linux-x64-musl`：`0.0.5`
- `@next/safe-image-optimization-webcontainers-wasm`：`0.0.5`
- `@next/safe-image-optimization-win32-arm64-msvc`：`0.0.5`
- `@next/safe-image-optimization-win32-x64-msvc`：`0.0.5`

### 删除（0 项）

无。

## 未完成 / 需人工确认的地方

1. **复现脚本需环境有 `DASHSCOPE_API_KEY`**：`verify/repro_uploads_bypass.py` 的 seed 子进程导入后端 `llm.py`，在干净 shell 缺该变量时以 `openai.OpenAIError: Missing credentials...` 退出 1（脚本本身未设占位值，属既有行为；脚本在受保护目录未改）。带占位 `DASHSCOPE_API_KEY=sk-test-placeholder-not-real` 后实跑退出 0 且 `VERDICT: ALL_BLOCKED`；请主控/CI 在运行该脚本时提供该变量（或已有真实/占位配置）。
2. **`app.mount` 位置**：规格要求 `_GuardedUploadsStaticFiles` 定义在 `_API_DOCS_PREFIXES` 之后，而原 `app.mount` 位于其前，故挂载调用随类定义移到 `backend/main.py:303`（相对 `include_router` 顺序后移）。`/uploads` 无路由冲突，新测试、既有 453 项子集、真实 uvicorn 与复现脚本均通过；请复核 diff 时知悉。
3. **`database.save_message` 既有语义**：仅在 `require_image_reference` / `reference_image_paths` / `new_reference_image_paths` 分支用规范小写正则拒收大小写形似私有引用名；仅传 `image_path`（普通 assistant 图片）不经过该正则。本次白名单未改 `database.py`，测试按既有语义覆盖引用校验分支；静态访问层已对所有此类名称拒绝。
4. **锁文件新增闭包确认**：新增的 12 个 `@next/safe-image-optimization*`（含 `freebsd-wasm` / `webcontainers-wasm` 两个 wasm 平台可选包）经核对是 `next@16.5.3` 自身声明的依赖与可选依赖，非异常注入；另有 `sharp` 0.35.6 组、根/嵌套 `semver` 补丁、`fastq` 补丁等范围内更新。未使用 `overrides`，无删除、无无关大版本漂移；请主控确认可接受。
5. **全量 dev 审计仍非 0（非本次范围）**：`npm audit --audit-level=high` 为退出码 1、8 项 dev-only 漏洞（1 high `zod`、7 moderate `minimatch` 链）；规格要求的是 `npm audit --omit=dev` 归零（已达成 0 vulnerabilities），CI 该步骤仍保持 `continue-on-error: true`。
6. **未完成项**：无。沙箱允许 127.0.0.1 监听端口，真实 `uvicorn` 子进程测试、复现脚本与 `route_smoke.py` 均已在本机实跑并全部通过，无需主控补跑。
