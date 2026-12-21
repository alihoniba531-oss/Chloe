# 05 · 门禁返修单 R1 — 修复 `test_studio_casting_jobs.py` 并行竞态

## 背景
主控在沙箱外执行全量并行测试 `pytest -n auto -q -p no:cacheprovider`（18 worker，总耗时 `89.15s`）时，仅 1 条既有测试因等待条件竞态偶发失败：
`tests/test_studio_casting_jobs.py::test_execute_never_posts_twice_and_dispatch_is_idempotent`（L546 `assert (await job_row(job["id"]))["status"] == "succeeded"`，单跑 `1 passed in 0.22s`）。

原因：L541–544 只轮询内存回调 `if paid["calls"]["image"]: break` 就立即退出，在多进程高负载下后台任务可能刚记录完 image 调用、尚未向 SQLite 提交 `status = "succeeded"`。

## 白名单与禁区（严格遵守）
- **唯一允许修改的文件**：`backend/tests/test_studio_casting_jobs.py`（仅 `test_execute_never_posts_twice_and_dispatch_is_idempotent` 的 L541–544 等待循环）。
- **严禁修改任何其他文件**（不得改动 `backend/main.py`、`backend/studio/`、`backend/tests/test_uploads_security_hardening.py`、`CLAUDE.md`、`frontend/` 或其他任何文件）。
- **不得修改 L545–549 的 4 条既有断言**，不得执行任何 Git 写操作。
- 无需派生子代理，直接由主代理完成此 4 行修改与单文件验证。

## 修改要求
将 `backend/tests/test_studio_casting_jobs.py` 中 `test_execute_never_posts_twice_and_dispatch_is_idempotent` 的 L541–544：
```python
            for _ in range(50):
                if paid["calls"]["image"]:
                    break
                await asyncio.sleep(0.01)
```
改为等待数据库状态提交完成：
```python
            for _ in range(200):
                if (await job_row(job["id"]))["status"] == "succeeded":
                    break
                await asyncio.sleep(0.01)
```

## 自测要求
在 `backend/` 下执行：
`env -u NO_PROXY -u no_proxy PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_studio_casting_jobs.py`
确认全部 passed、0 failed、0 skipped；最后回报 `git diff -- backend/tests/test_studio_casting_jobs.py` 与测试输出。
