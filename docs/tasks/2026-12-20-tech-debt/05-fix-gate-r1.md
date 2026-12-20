# 05 · 门禁返修单 R1（不占复核返修轮次）— 补强 M5 `?`/`#` 无斜杠用例

## 背景

主控独立门禁已通过白名单、红线、真实 `uvicorn` 复现（`VERDICT: ALL_BLOCKED`）、前端 `npm audit --omit=dev`（0 漏洞）/ `lint` / `tsc` / `build` / 17 条路由冒烟逐字节一致、浅克隆无 `node_modules` 正负控、以及后端全量 pytest（`9007 passed, 0 failed, 0 skipped`）。

但在 15 处变异测试中，有 1 处变异存活：

- **`M5_drop_qmark_hash_check` SURVIVED（17 passed）**：删掉 `backend/main.py` 中 `_classify_upload_route_path` 的 `or "?" in name` 与 `or "#" in name` 两行后，所有 17 条测试仍全部通过。
- **原因**：现有测试里的 `%3F`/`%23` 目标都同时包含 `/`（如 `/uploads/%3F/../{GEN_NAME}`），因此删掉 `?`/`#` 检查后仍被 `or "/" in name` 兜住；直接调 `_GuardedUploadsStaticFiles` 里的 `qmark suffix in path` 又传入了不相等的 `GEN_URL` 作为授权 key，被 `scope.get(_UPLOADS_AUTH_SCOPE_KEY) != canonical` 兜住了。

## 允许改动的文件（严格白名单）

- 只允许修改：`backend/tests/test_uploads_security_hardening.py`
- 禁止修改 `backend/main.py`、任何既有测试文件、前端文件或任何其他文件。不要 commit / stash / checkout。

## 任务要求

在 `backend/tests/test_uploads_security_hardening.py` 中补充断言（不删除或弱化既有断言）：

1. 在 `test_traversal_separator_and_non_flat_upload_paths_are_rejected` 的 `targets`（或新增专用测试函数，二选一）中加入**不含 `/`、`\`、`.` 前缀、尾点或尾空格，仅含 `%3F` 或 `%23`** 的扁平目标，例如：
   - `f"/uploads/{PLAIN_NAME}%3Ffoo"`
   - `f"/uploads/{PLAIN_NAME}%23bar"`
   - 以及直接断言 `main._classify_upload_route_path(f"/uploads/{PLAIN_NAME}?foo") == ("rejected", None)` 与 `main._classify_upload_route_path(f"/uploads/{PLAIN_NAME}#bar") == ("rejected", None)`；
   - 在 `DEV_MODE=1` 与 `DEV_MODE=0` 下验证已登录 404（`{"detail": "Not Found"}`、`Cache-Control: private, no-store`）、匿名 401、`static_spy == []`。
2. 在 `test_guarded_static_handler_direct_asgi_rejects_untrusted_scopes` 的 `rejected_cases` 中加入 `key == full_path`（不含 `/`）的 `?` 与 `#` 用例：
   - `_static_scope(f"/uploads/{PLAIN_NAME}?foo", f"/uploads/{PLAIN_NAME}?foo")`
   - `_static_scope(f"/uploads/{PLAIN_NAME}#bar", f"/uploads/{PLAIN_NAME}#bar")`
   确保若删掉 `?`/`#` 检查，这两个用例会直接穿透 `_GuardedUploadsStaticFiles` 而断言失败。

## 自检

跑一次：
`cd backend && env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_uploads_security_hardening.py`

完成后简短回报修改位置与测试输出即可（不必改写 `03-impl.md`）。
