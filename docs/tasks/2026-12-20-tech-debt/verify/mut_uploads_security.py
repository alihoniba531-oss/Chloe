#!/usr/bin/env python3
"""Mutation test for backend/main.py /uploads security hardening.

Operates on a temporary copy of backend/ so the source worktree is never mutated.
Separates assertion failures (killed_by_assertion) from errors/collection failures.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MUTATIONS: list[tuple[str, str, str]] = [
    (
        "M1_revert_request_url_path",
        "    return get_route_path(request.scope)",
        "    return request.url.path",
    ),
    (
        "M2_drop_casefold_lookalike_reject",
        '    if name.casefold().startswith(_PRIVATE_CHAT_PREFIXES):\n        return ("rejected", None)',
        '    if name.startswith(_PRIVATE_CHAT_PREFIXES):\n        return ("rejected", None)',
    ),
    (
        "M3_allow_rejected_in_dev_loopback",
        '    if (upload_kind == "ordinary"\n            and os.getenv("DEV_MODE", "0") == "1" and is_loopback_client(request)):',
        '    if (upload_kind in ("ordinary", "rejected")\n            and os.getenv("DEV_MODE", "0") == "1" and is_loopback_client(request)):',
    ),
    (
        "M4_allow_private_in_dev_loopback",
        '    if (upload_kind == "ordinary"\n            and os.getenv("DEV_MODE", "0") == "1" and is_loopback_client(request)):',
        '    if (upload_kind in ("ordinary", "private")\n            and os.getenv("DEV_MODE", "0") == "1" and is_loopback_client(request)):',
    ),
    (
        "M5_drop_qmark_hash_check",
        '        or "?" in name\n        or "#" in name\n',
        "",
    ),
    (
        "M6_drop_slash_check",
        '        or "/" in name\n',
        "",
    ),
    (
        "M7_drop_backslash_check",
        '        or "\\\\" in name\n',
        "",
    ),
    (
        "M8_drop_trailing_dot_space_check",
        '        or name.endswith((".", " "))\n',
        "",
    ),
    (
        "M9_drop_control_char_check",
        "        or any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in name)\n",
        "",
    ),
    (
        "M10_drop_guard_scope_key_check",
        '            if kind not in ("private", "ordinary") or scope.get(_UPLOADS_AUTH_SCOPE_KEY) != canonical:',
        '            if kind not in ("private", "ordinary"):',
    ),
    (
        "M11_drop_entry_pop_scope_key",
        "    request.scope.pop(_UPLOADS_AUTH_SCOPE_KEY, None)\n",
        "",
    ),
    (
        "M12_drop_rejected_no_store_header",
        '    if rejected_upload:\n        return JSONResponse(\n            {"detail": "Not Found"},\n            status_code=404,\n            headers={"Cache-Control": "private, no-store"},\n        )',
        '    if rejected_upload:\n        return JSONResponse(\n            {"detail": "Not Found"},\n            status_code=404,\n        )',
    ),
    (
        "M13_revert_song_middleware_url_path",
        '    route_path = _request_route_path(request)\n    is_song = route_path == "/songs" or route_path.startswith("/songs/")',
        '    is_song = request.url.path == "/songs" or request.url.path.startswith("/songs/")',
    ),
    (
        "M14_revert_local_watch_middleware_url_path",
        '    route_path = _request_route_path(request)\n    if route_path == "/local-watch" or route_path.startswith("/local-watch/"):',
        '    if request.url.path == "/local-watch" or request.url.path.startswith("/local-watch/"):',
    ),
    (
        "M15_revert_rate_limit_handler_url_path",
        '    if _request_route_path(request).rstrip("/") == "/chat-model/test":',
        '    if request.url.path.rstrip("/") == "/chat-model/test":',
    ),
]


def _parse_counts(output: str) -> dict[str, int]:
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for key in counts:
        matches = re.findall(rf"(\d+) {key}(?:s)?\b", output)
        if matches:
            counts[key] = int(matches[-1])
    return counts


def _run_pytest(python_bin: Path, backend_copy: Path) -> tuple[int, dict[str, int], str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("NO_PROXY", "no_proxy")
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [
            str(python_bin), "-m", "pytest", "-q", "--tb=no", "-p", "no:cacheprovider",
            "tests/test_uploads_security_hardening.py",
        ],
        cwd=str(backend_copy),
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode, _parse_counts(combined), combined


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <repo_root>", file=sys.stderr)
        return 2
    repo_root = Path(sys.argv[1]).resolve()
    backend_src = repo_root / "backend"
    python_bin = backend_src / ".venv" / "bin" / "python"
    if not python_bin.is_file():
        print(f"Missing python venv at {python_bin}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="fiona-mut-uploads-") as td:
        work = Path(td) / "repo"
        work.mkdir()
        # Copy minimal tree (backend without .venv/uploads/dbs + frontend/lib/generatedImages.ts)
        shutil.copytree(
            backend_src,
            work / "backend",
            ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "uploads", "*.db*", ".env*"),
        )
        gen_ts = repo_root / "frontend" / "lib" / "generatedImages.ts"
        if gen_ts.is_file():
            dst_ts = work / "frontend" / "lib" / "generatedImages.ts"
            dst_ts.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(gen_ts, dst_ts)

        backend_copy = work / "backend"
        main_py = backend_copy / "main.py"
        original = main_py.read_text(encoding="utf-8")

        base_rc, base_counts, base_out = _run_pytest(python_bin, backend_copy)
        print(f"BASELINE rc={base_rc} counts={base_counts}")
        if base_rc != 0 or base_counts["failed"] != 0 or base_counts["error"] != 0 or base_counts["skipped"] != 0:
            print(base_out)
            return 1

        killed = 0
        survived: list[str] = []
        non_assert: list[str] = []
        anchor_missing: list[str] = []

        for name, target, replacement in MUTATIONS:
            if original.count(target) != 1:
                print(f"  {name:42s} ANCHOR_COUNT={original.count(target)}")
                anchor_missing.append(name)
                continue
            mutated = original.replace(target, replacement, 1)
            main_py.write_text(mutated, encoding="utf-8")
            try:
                rc, counts, out = _run_pytest(python_bin, backend_copy)
            finally:
                main_py.write_text(original, encoding="utf-8")

            if counts["failed"] > 0 and counts["error"] == 0:
                killed += 1
                print(f"  {name:42s} KILLED_BY_ASSERTION failed={counts['failed']} passed={counts['passed']}")
            elif rc == 0:
                survived.append(name)
                print(f"  {name:42s} SURVIVED passed={counts['passed']}")
            else:
                non_assert.append(name)
                last_line = out.splitlines()[-1] if out.splitlines() else ""
                print(f"  {name:42s} NON_ASSERT_FAIL rc={rc} counts={counts} tail={last_line}")

        total = len(MUTATIONS)
        print(f"\nSUMMARY: total={total} killed_by_assertion={killed} survived={len(survived)} non_assert={len(non_assert)} anchor_missing={len(anchor_missing)}")
        if survived or non_assert or anchor_missing:
            if survived:
                print("SURVIVED:", survived)
            if non_assert:
                print("NON_ASSERT:", non_assert)
            if anchor_missing:
                print("ANCHOR_MISSING:", anchor_missing)
            return 1
        print("VERDICT: ALL_MUTATIONS_KILLED_BY_ASSERTION")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
