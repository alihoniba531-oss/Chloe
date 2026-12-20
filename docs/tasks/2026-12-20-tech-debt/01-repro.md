# 01 · 复现与现状记录 — Fiona / Chloe 技术债清理（2026-12-20）

- 基线提交：`45eadb3`（`main`）
- 隔离工作树：`/Users/yangjing/Desktop/ai-workspace/.worktrees/fiona-tech-debt-20261220`（分支 `fix/tech-debt-2026-12-20`）
- 调查档位：丙档（高风险权限 + 依赖安全 + CI 配置，直接实测复现）

## 1. `/uploads` 私有图片与隐藏文件越权漏洞

### 根因
1. **大小写形似名绕过（macOS APFS 等大小写不敏感文件系统）**
   - `backend/main.py:281` 的 `private_chat_image` 使用区分大小写的 `startswith(("generated_", "reference_", ".generated_", ".reference_"))`。
   - `GENERATED_<32hex>.png`、`Reference_<32hex>.png` 等变体落入普通上传分支；在大小写不敏感卷上，`StaticFiles` 打开的正是同一私有文件。
   - 11-03 的未提交补丁（`.worktrees/fiona-uploads-case-bypass`）只修这一条，且未合入 `main`。
2. **`%3F` / `%23` 路径截断绕过（与文件系统无关，全平台均受影响）**
   - `backend/main.py` 全部 4 处路径判断均使用 `request.url.path`（L181、L262、L349、L358）。
   - Starlette 在构造 `URL(scope)` 时遇到路径中的字面 `?` 或 `#`（来自 `%3F`/`%23` 解码后）会截断 `url.path`，于是 `/uploads/%3F/../generated_<32hex>.png` 的 `request.url.path` 变成 `"/uploads/"`，`private_chat_image` 与 `hidden_upload` 全为 `False`。
   - 而 `Mount` 与 `StaticFiles.get_path(scope)` 直接读取 `get_route_path(scope)`（即 `scope["path"]`）并执行 `normpath(join(...))`，因此仍精准返回真实私有图片或隐藏临时文件（`.upload_secret123`、`.generated_tmp123`）。
   - 同理，`private_song_responses` 与 `private_local_watch` 的 `request.url.path` 也存在一致的截断风险。

### 真实 uvicorn 修复前复现证据
脚本：`verify/repro_uploads_bypass.py`，完整输出见 `verify/01-repro-before-fix.txt`：
- `fs_case_insensitive_alias: True`
- `non_owner_leaks: 17`
- `hidden_leaks: 5`
- `owner_non_canonical_200: 4`
- `canonical_ok: true`
- `VERDICT: BYPASS_REPRODUCED`

关键泄露样本（`DEV_MODE=0` 生产形态下使用真实 JWT，`DEV_MODE=1` 下匿名同样直接 200 泄露）：
- `case_GENERATED_other` / `case_Reference_other`：`200` 泄露私有 PNG（无 `Cache-Control: no-store`）
- `qmark_gen_other`（`/uploads/%3F/../generated_...png`）：`200` 泄露私有 PNG
- `hash_gen_other`（`/uploads/%23/../generated_...png`）：`200` 泄露私有 PNG
- `qmark_ref_other`（`/uploads/%3F/../reference_...png`）：`200` 泄露私有参考图 PNG
- `qmark_hidden_other`（`/uploads/%3F/../.upload_secret123`）：`200` 泄露隐藏临时文件
- `hash_hidden_gen_other`（`/uploads/%23/../.generated_tmp123`）：`200` 泄露隐藏生成临时文件
- `double_slash_qmark_other`（`/uploads//%3F/../generated_...png`）：`200` 泄露私有 PNG

## 2. 前端生产依赖安全漏洞（`npm audit --omit=dev`）

2026-12-20 实测：
- 后端 `pip_audit -r requirements.txt`：`No known vulnerabilities found`（0 漏洞）
- 桌面端 `desktop/ npm audit --omit=dev`：`found 0 vulnerabilities`（0 漏洞）
- 前端 `frontend/ npm audit --omit=dev`：`meta: {'info': 0, 'low': 0, 'moderate': 2, 'high': 0, 'critical': 1, 'total': 3}`
  1. `cross-spawn` `7.0.6`（`critical`，经 `@react-three/drei -> cross-env` 与 `eslint` 带入；修复分支 `7.1.2` 等）
  2. `next` `16.4.3`（`moderate`，7 条公告，推荐升至 `16.5.3`；同时同步精确升级 `eslint-config-next` 至 `16.5.3`）
  3. `semver` `7.8.5`（`moderate`，经 `sharp` 可选依赖带入，ReDoS 公告；另有 dev 依赖 `semver 6.3.1` / `7.8.0`）
- 升级前 `next@16.4.3` 首次 `npm run build` 已触发 `SecurityFatalError` 升级提醒；第二次重试后构建成功。
- 升级前基线：`npm run lint` = `0 errors, 25 warnings`；`npx tsc --noEmit` = 0 错；`route_smoke.py`（17 条用例含 `/discuss`）已存 `/tmp/fiona-tech-debt/route-before.json`。

## 3. GitHub CI 后端作业超时

- `.github/workflows/quality.yml:30` 的 `backend` 作业 `timeout-minutes: 15`。
- 2026-11-16 推送 `45eadb3` 时，CI 跑到 99%（0 失败）因撞上 15 分钟上限被取消。拟放宽至 `25`。

## 4. 其他红线基线

- `CLAUDE.md` 当前大小：`69,219` 字节。既有测试 `backend/tests/test_discuss_docs.py:113` 与 `backend/tests/test_discuss_chat_docs.py:140` 均强制断言 `len(raw) <= 69_300`（仅剩 81 字节余量）。本次 `CLAUDE.md` 只允许等长替换 `16.4.3` → `16.5.3`（0 字节增量）。
- 后端最近一次全量测试基线（`45eadb3`）：`8990 passed, 0 failed, 0 skipped`（本次派单前子集 9 个相关文件实测 `245 passed`）。
