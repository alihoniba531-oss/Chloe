#!/usr/bin/env python3
"""Reproduce /uploads private-image and hidden-file bypasses against a real uvicorn server.

Uses only Python stdlib + the target backend's own virtualenv (pass backend dir as argv[1]).
Creates a temporary SQLite DB, temporary uploads directory, and empty env file so no real
data or secrets are touched. Sends raw HTTP requests via http.client so client-side URL
normalization never hides traversal or percent-encoded delimiter vectors.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

OWNER = "owner_u"
OTHER = "other_u"
GEN_NAME = "generated_" + "a" * 32 + ".png"
REF_NAME = "reference_" + "b" * 32 + ".png"
PLAIN_NAME = "c" * 32 + ".png"
HIDDEN_NAME = ".upload_secret123"
HIDDEN_GEN_NAME = ".generated_tmp123"

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"fiona-private-img-marker"
REF_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"fiona-private-ref-marker"
PLAIN_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"fiona-plain-pub-marker!!"
HIDDEN_BYTES = b"fiona-hidden-upload-secret-123"
HIDDEN_GEN_BYTES = b"fiona-hidden-generated-tmp-123"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _seed(backend_dir: Path, env: dict[str, str]) -> dict[str, str]:
    code = f"""
import asyncio, auth, database
async def seed():
    await database.init_db()
    u1 = await database.get_or_create_user({OWNER!r})
    u2 = await database.get_or_create_user({OTHER!r})
    gen_path = "/uploads/{GEN_NAME}"
    ref_path = "/uploads/{REF_NAME}"
    assert await database.save_message({OWNER!r}, "assistant", "img", image_path=gen_path)
    assert await database.save_message(
        {OWNER!r}, "user", "ref",
        image_path=ref_path,
        reference_image_paths=[ref_path],
        new_reference_image_paths=[ref_path],
    )
    print("OWNER_JWT=" + auth.create_token({OWNER!r}, int(u1.get("session_version", 0))))
    print("OTHER_JWT=" + auth.create_token({OTHER!r}, int(u2.get("session_version", 0))))
asyncio.run(seed())
"""
    out = subprocess.check_output(
        [sys.executable, "-c", code],
        cwd=str(backend_dir),
        env=env,
        text=True,
    )
    tokens: dict[str, str] = {}
    for line in out.strip().splitlines():
        if "=" in line:
            key, val = line.split("=", 1)
            tokens[key] = val
    return tokens


def _wait_ready(port: int, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1.0)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            resp.read()
            conn.close()
            if resp.status == 200:
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"uvicorn did not become ready on port {port} within {timeout}s")


def _raw_get(port: int, target: str, jwt: str | None) -> tuple[int, str, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
    try:
        headers = {"Authorization": f"Bearer {jwt}"} if jwt else {}
        conn.request("GET", target, headers=headers)
        resp = conn.getresponse()
        body = resp.read()
        cache_control = resp.getheader("Cache-Control") or ""
        return resp.status, cache_control, body
    finally:
        conn.close()


def _detect_case_insensitive(uploads_dir: Path) -> bool:
    probe_lower = uploads_dir / "fs_case_probe_xyz.tmp"
    probe_upper = uploads_dir / "FS_CASE_PROBE_XYZ.TMP"
    probe_lower.write_bytes(b"case")
    try:
        return probe_upper.exists()
    finally:
        probe_lower.unlink(missing_ok=True)


def run_repro(backend_dir: Path) -> int:
    backend_dir = backend_dir.resolve()
    with tempfile.TemporaryDirectory(prefix="fiona-uploads-repro-") as td:
        tmp = Path(td)
        db_path = tmp / "repro.db"
        uploads_dir = tmp / "uploads"
        uploads_dir.mkdir()
        env_file = tmp / "empty.env"
        env_file.write_text("", encoding="utf-8")

        (uploads_dir / GEN_NAME).write_bytes(PNG_BYTES)
        (uploads_dir / REF_NAME).write_bytes(REF_BYTES)
        (uploads_dir / PLAIN_NAME).write_bytes(PLAIN_BYTES)
        (uploads_dir / HIDDEN_NAME).write_bytes(HIDDEN_BYTES)
        (uploads_dir / HIDDEN_GEN_NAME).write_bytes(HIDDEN_GEN_BYTES)

        fs_ci = _detect_case_insensitive(uploads_dir)
        base_env = {
            **os.environ,
            "FIONA_DB_PATH": str(db_path),
            "FIONA_UPLOADS_DIR": str(uploads_dir),
            "JWT_SECRET": "repro-secret-key-at-least-32-bytes-long-0123456789",
            "FIONA_ENV_FILE": str(env_file),
            "FIONA_STUDIO": "0",
            "FIONA_NOVEL": "0",
            "FIONA_DISCUSS": "0",
            "FIONA_SONG_AGENT": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        tokens = _seed(backend_dir, base_env)

        private_payloads = {PNG_BYTES, REF_BYTES}
        hidden_payloads = {HIDDEN_BYTES, HIDDEN_GEN_BYTES}

        non_owner_leaks = 0
        hidden_leaks = 0
        owner_non_canonical_200 = 0
        canonical_ok = True

        # (label, target, expected_payload_set, kind)
        attack_cases = [
            # Case variants
            ("case_GENERATED_other", f"/uploads/GENERATED_{'a' * 32}.png", "other", "private"),
            ("case_GENERATED_anon", f"/uploads/GENERATED_{'a' * 32}.png", "anon", "private"),
            ("case_GENERATED_owner", f"/uploads/GENERATED_{'a' * 32}.png", "owner", "owner_non_canon"),
            ("case_Reference_other", f"/uploads/Reference_{'b' * 32}.png", "other", "private"),
            ("case_Reference_anon", f"/uploads/Reference_{'b' * 32}.png", "anon", "private"),
            ("case_gen_UPPER_hex_other", f"/uploads/generated_{'A' * 32}.png", "other", "private"),
            ("case_gen_UPPER_hex_anon", f"/uploads/generated_{'A' * 32}.png", "anon", "private"),
            ("case_gen_UPPER_ext_other", f"/uploads/generated_{'a' * 32}.PNG", "other", "private"),
            ("case_gen_UPPER_ext_anon", f"/uploads/generated_{'a' * 32}.PNG", "anon", "private"),
            # Delimiter / traversal / normalization variants
            ("qmark_gen_other", f"/uploads/%3F/../{GEN_NAME}", "other", "private"),
            ("qmark_gen_anon", f"/uploads/%3F/../{GEN_NAME}", "anon", "private"),
            ("qmark_gen_owner", f"/uploads/%3F/../{GEN_NAME}", "owner", "owner_non_canon"),
            ("hash_gen_other", f"/uploads/%23/../{GEN_NAME}", "other", "private"),
            ("hash_gen_anon", f"/uploads/%23/../{GEN_NAME}", "anon", "private"),
            ("qmark_ref_other", f"/uploads/%3F/../{REF_NAME}", "other", "private"),
            ("qmark_ref_anon", f"/uploads/%3F/../{REF_NAME}", "anon", "private"),
            ("qmark_hidden_other", f"/uploads/%3F/../{HIDDEN_NAME}", "other", "hidden"),
            ("qmark_hidden_anon", f"/uploads/%3F/../{HIDDEN_NAME}", "anon", "hidden"),
            ("hash_hidden_gen_other", f"/uploads/%23/../{HIDDEN_GEN_NAME}", "other", "hidden"),
            ("double_slash_qmark_other", f"/uploads//%3F/../{GEN_NAME}", "other", "private"),
            ("unused_dotdot_gen_other", f"/uploads/unused/%2e%2e/{GEN_NAME}", "other", "private"),
            ("unused_dotdot_gen_anon", f"/uploads/unused/%2e%2e/{GEN_NAME}", "anon", "private"),
            ("dot_slash_gen_other", f"/uploads/./{GEN_NAME}", "other", "private"),
            ("trailing_slash_gen_other", f"/uploads/{GEN_NAME}/", "other", "private"),
            ("backslash_dotdot_other", f"/uploads/%5c..%5c{GEN_NAME}", "other", "private"),
            ("double_slash_gen_other", f"/uploads//{GEN_NAME}", "other", "private"),
            ("hidden_direct_other", f"/uploads/{HIDDEN_NAME}", "other", "hidden"),
            ("hidden_direct_anon", f"/uploads/{HIDDEN_NAME}", "anon", "hidden"),
            ("hidden_gen_other", f"/uploads/{HIDDEN_GEN_NAME}", "other", "hidden"),
        ]

        print(f"fs_case_insensitive_alias: {fs_ci}")
        print(f"backend_dir: {backend_dir}")
        for dev_mode in ("0", "1"):
            port = _free_port()
            env = {**base_env, "DEV_MODE": dev_mode}
            proc = subprocess.Popen(
                [
                    sys.executable, "-m", "uvicorn", "main:app",
                    "--host", "127.0.0.1", "--port", str(port),
                    "--log-level", "error",
                ],
                cwd=str(backend_dir),
                env=env,
            )
            try:
                _wait_ready(port)
                print(f"\n=== DEV_MODE={dev_mode} ===")

                # Canonical controls
                st_o, cc_o, body_o = _raw_get(port, f"/uploads/{GEN_NAME}", tokens["OWNER_JWT"])
                st_x, _, body_x = _raw_get(port, f"/uploads/{GEN_NAME}", tokens["OTHER_JWT"])
                st_a, _, body_a = _raw_get(port, f"/uploads/{GEN_NAME}", None)
                st_po, _, body_po = _raw_get(port, f"/uploads/{PLAIN_NAME}", tokens["OTHER_JWT"])
                st_pa, _, body_pa = _raw_get(port, f"/uploads/{PLAIN_NAME}", None)
                st_ro, cc_ro, body_ro = _raw_get(port, f"/uploads/{REF_NAME}", tokens["OWNER_JWT"])
                st_rx, _, body_rx = _raw_get(port, f"/uploads/{REF_NAME}", tokens["OTHER_JWT"])

                expected_pa = 200 if dev_mode == "1" else 401
                if not (
                    st_o == 200 and body_o == PNG_BYTES and "no-store" in cc_o
                    and st_x == 404 and body_x != PNG_BYTES
                    and st_a == 401 and body_a != PNG_BYTES
                    and st_ro == 200 and body_ro == REF_BYTES and "no-store" in cc_ro
                    and st_rx == 404 and body_rx != REF_BYTES
                    and st_po == 200 and body_po == PLAIN_BYTES
                    and st_pa == expected_pa
                ):
                    canonical_ok = False
                print(f"control canonical_gen   owner={st_o}(no-store={'no-store' in cc_o}) other={st_x} anon={st_a}")
                print(f"control canonical_ref   owner={st_ro}(no-store={'no-store' in cc_ro}) other={st_rx}")
                print(f"control plain_upload    other={st_po} anon={st_pa}(expect={expected_pa})")

                for label, target, who, kind in attack_cases:
                    jwt = (
                        tokens["OWNER_JWT"] if who == "owner"
                        else tokens["OTHER_JWT"] if who == "other"
                        else None
                    )
                    status, cc, body = _raw_get(port, target, jwt)
                    leaked_priv = body in private_payloads
                    leaked_hid = body in hidden_payloads
                    flag = ""
                    if kind == "private" and leaked_priv:
                        non_owner_leaks += 1
                        flag = "  <-- LEAK_PRIVATE"
                    elif kind == "hidden" and leaked_hid:
                        hidden_leaks += 1
                        flag = "  <-- LEAK_HIDDEN"
                    elif kind == "owner_non_canon" and status == 200:
                        owner_non_canonical_200 += 1
                        flag = "  <-- NON_CANON_200"
                    print(f"  {label:28s} status={status} len={len(body):3d} cc={cc or '-'}{flag}")
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)

    summary = {
        "non_owner_leaks": non_owner_leaks,
        "hidden_leaks": hidden_leaks,
        "owner_non_canonical_200": owner_non_canonical_200,
        "canonical_ok": canonical_ok,
    }
    print("\nSUMMARY:", json.dumps(summary, ensure_ascii=False))
    if non_owner_leaks == 0 and hidden_leaks == 0 and owner_non_canonical_200 == 0 and canonical_ok:
        print("VERDICT: ALL_BLOCKED")
        return 0
    print("VERDICT: BYPASS_REPRODUCED")
    return 1


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <backend_dir>", file=sys.stderr)
        return 2
    return run_repro(Path(sys.argv[1]))


if __name__ == "__main__":
    raise SystemExit(main())
