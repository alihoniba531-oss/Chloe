# -*- coding: utf-8 -*-
"""/uploads authorization hardening: ASGI route paths, flat-name classifier, guarded static handler."""
import asyncio
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

import pytest
from starlette.requests import Request


OWNER = "uploads_owner"
OTHER = "uploads_other"
GEN_HEX = "a" * 32
REF_HEX = "b" * 32
ORPHAN_HEX = "f" * 32
GEN_NAME = f"generated_{GEN_HEX}.png"
REF_NAME = f"reference_{REF_HEX}.png"
GEN_URL = f"/uploads/{GEN_NAME}"
REF_URL = f"/uploads/{REF_NAME}"
PLAIN_NAME = f"{'c' * 32}.png"
PLAIN_URL = f"/uploads/{PLAIN_NAME}"
EXISTING_NAME = "existing.png"

PRIVATE_BYTES = b"\x89PNG\r\n\x1a\n" + b"fiona-private-generated-marker"
REFERENCE_BYTES = b"\x89PNG\r\n\x1a\n" + b"fiona-private-reference-marker"
ORDINARY_BYTES = b"\x89PNG\r\n\x1a\n" + b"fiona-ordinary-upload-marker"
HIDDEN_BYTES = b"fiona-hidden-upload-secret-marker"
ORPHAN_BYTES = b"\x89PNG\r\n\x1a\n" + b"fiona-orphan-generated-marker"

_MISSING = object()


class _RawResponse:
    def __init__(self, messages):
        start = next((m for m in messages if m.get("type") == "http.response.start"), None)
        assert start is not None, messages
        self.status_code = start["status"]
        self.headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in start.get("headers", [])
        }
        self.content = b"".join(
            m.get("body", b"") for m in messages if m.get("type") == "http.response.body"
        )

    def json(self):
        return json.loads(self.content.decode("utf-8"))


def _encode_headers(headers):
    if not headers:
        return []
    if isinstance(headers, dict):
        headers = headers.items()
    return [
        (str(name).lower().encode("latin-1"), str(value).encode("latin-1"))
        for name, value in headers
    ]


def _make_http_scope(
    method,
    path,
    *,
    raw_path=None,
    query_string=b"",
    headers=None,
    client=("127.0.0.1", 50000),
    root_path="",
    extra=None,
):
    if raw_path is None:
        raw_path = path.encode("latin-1")
    if isinstance(query_string, str):
        query_string = query_string.encode("latin-1")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": raw_path,
        "query_string": query_string,
        "root_path": root_path,
        "headers": _encode_headers(headers),
        "client": client,
        "server": ("127.0.0.1", 80),
        "state": {},
    }
    if extra:
        scope.update(extra)
    return scope


def _raw_target_scope(method, target, *, headers=None, query_string=b"", extra=None):
    raw_path = target.encode("latin-1")
    return _make_http_scope(
        method,
        unquote(target),
        raw_path=raw_path,
        query_string=query_string,
        headers=headers,
        extra=extra,
    )


def _invoke_asgi(client, app, scope):
    async def invoke():
        messages = []
        delivered = False
        disconnect_event = asyncio.Event()

        async def receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await disconnect_event.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)

        try:
            await app(scope, receive, send)
        finally:
            # FileResponse listens for http.disconnect concurrently while streaming
            # (spec_version < 2.4); release the wait only after the app returns.
            disconnect_event.set()
        return messages

    return _RawResponse(client.portal.call(invoke))


def _raw_asgi_request(client, method, target, *, headers=None, query_string=b"", extra=None):
    import main

    scope = _raw_target_scope(
        method, target, headers=headers, query_string=query_string, extra=extra
    )
    return _invoke_asgi(client, main.app, scope)


def _static_scope(path, key=_MISSING, *, query_string=b"", method="GET"):
    import main

    extra = {main._UPLOADS_AUTH_SCOPE_KEY: key} if key is not _MISSING else None
    return _make_http_scope(
        method,
        path,
        raw_path=path.encode("utf-8"),
        query_string=query_string,
        root_path="/uploads",
        extra=extra,
    )


@pytest.fixture
def uploads_env(monkeypatch, tmp_path):
    import main
    from utils import media

    directory = tmp_path / "security-uploads"
    directory.mkdir()
    monkeypatch.setattr(media, "UPLOADS_DIR", str(directory))
    static = next(
        route.app for route in main.app.routes if getattr(route, "name", None) == "uploads"
    )
    assert isinstance(static, main._GuardedUploadsStaticFiles)
    monkeypatch.setattr(static, "directory", str(directory))
    monkeypatch.setattr(static, "all_directories", [str(directory)])
    try:
        yield directory, static
    finally:
        shutil.rmtree(directory, ignore_errors=True)


@pytest.fixture
def static_spy(monkeypatch):
    import main

    calls = []
    original = main._GuardedUploadsStaticFiles.__call__

    async def spy(self, scope, receive, send):
        calls.append(
            {
                "path": scope.get("path"),
                "root_path": scope.get("root_path"),
                "auth": scope.get(main._UPLOADS_AUTH_SCOPE_KEY),
            }
        )
        await original(self, scope, receive, send)

    monkeypatch.setattr(main._GuardedUploadsStaticFiles, "__call__", spy)
    return calls


@pytest.fixture
def accounts(client):
    import database
    from auth import create_token

    async def seed():
        await database.get_or_create_user(OWNER)
        await database.get_or_create_user(OTHER)
        return {
            username: create_token(
                username, int(await database.get_session_version(username))
            )
            for username in (OWNER, OTHER)
        }

    tokens = asyncio.run(seed())
    return {
        username: {"Authorization": f"Bearer {token}"}
        for username, token in tokens.items()
    }


def _seed_owned_images(username=OWNER):
    import database

    async def seed():
        assert await database.save_message(
            username, "assistant", "generated", image_path=GEN_URL
        ) is True
        assert await database.save_message(
            username,
            "user",
            "reference",
            image_path=REF_URL,
            reference_image_paths=[REF_URL],
            new_reference_image_paths=[REF_URL],
        ) is True

    asyncio.run(seed())


CASE_VARIANTS = [
    ("GENERATED_" + GEN_HEX + ".png", "generated"),
    ("Generated_" + GEN_HEX + ".png", "generated"),
    ("generated_" + GEN_HEX.upper() + ".png", "generated"),
    ("generated_" + GEN_HEX + ".PNG", "generated"),
    ("REFERENCE_" + REF_HEX + ".png", "reference"),
    ("Reference_" + REF_HEX + ".png", "reference"),
    ("GeNeRaTeD_" + GEN_HEX + ".png", "generated"),
]


@pytest.mark.parametrize("dev_mode", ["1", "0"])
def test_case_variant_private_names_are_denied_everywhere(
    client, monkeypatch, accounts, uploads_env, static_spy, dev_mode
):
    uploads, _static = uploads_env
    _seed_owned_images()
    (uploads / GEN_NAME).write_bytes(PRIVATE_BYTES)
    (uploads / REF_NAME).write_bytes(REFERENCE_BYTES)
    monkeypatch.setenv("DEV_MODE", dev_mode)

    for variant, family in CASE_VARIANTS:
        payload = PRIVATE_BYTES if family == "generated" else REFERENCE_BYTES
        (uploads / variant).write_bytes(payload)
        url = "/uploads/" + variant
        static_spy.clear()
        for actor in (OWNER, OTHER):
            response = client.get(url, headers=accounts[actor])
            assert response.status_code == 404, (variant, actor, response.status_code)
            assert response.json() == {"detail": "Not Found"}
            assert response.headers.get("cache-control") == "private, no-store"
            assert payload not in response.content
        anonymous = client.get(url)
        assert anonymous.status_code == 401, (variant, anonymous.status_code)
        assert payload not in anonymous.content
        assert static_spy == [], (variant, static_spy)


@pytest.mark.parametrize("dev_mode", ["1", "0"])
def test_canonical_private_images_enforce_owner_in_dev_and_production(
    client, monkeypatch, accounts, uploads_env, static_spy, dev_mode
):
    uploads, _static = uploads_env
    _seed_owned_images()
    (uploads / GEN_NAME).write_bytes(PRIVATE_BYTES)
    (uploads / REF_NAME).write_bytes(REFERENCE_BYTES)
    orphan_gen = f"generated_{ORPHAN_HEX}.png"
    orphan_ref = f"reference_{'e' * 32}.png"
    (uploads / orphan_gen).write_bytes(ORPHAN_BYTES)
    (uploads / orphan_ref).write_bytes(ORPHAN_BYTES)
    monkeypatch.setenv("DEV_MODE", dev_mode)

    for name, url, payload in (
        (GEN_NAME, GEN_URL, PRIVATE_BYTES),
        (REF_NAME, REF_URL, REFERENCE_BYTES),
    ):
        static_spy.clear()
        owner = client.get(url, headers=accounts[OWNER])
        assert owner.status_code == 200
        assert owner.content == payload
        assert owner.headers.get("content-type", "").startswith("image/png")
        assert owner.headers.get("cache-control") == "private, no-store"
        assert static_spy and static_spy[-1]["auth"] == url
        assert static_spy[-1]["path"].endswith("/" + name)

        download = client.get(url + "?download=1", headers=accounts[OWNER])
        assert download.status_code == 200 and download.content == payload
        assert download.headers.get("cache-control") == "private, no-store"
        assert download.headers.get("content-disposition") == (
            "attachment; filename*=UTF-8''" + name
        )

        hits_after_owner = len(static_spy)
        other = client.get(url, headers=accounts[OTHER])
        assert other.status_code == 404
        assert other.json() == {"detail": "图片不存在或无权访问"}
        assert other.headers.get("cache-control") == "private, no-store"
        assert payload not in other.content
        anonymous = client.get(url)
        assert anonymous.status_code == 401
        assert payload not in anonymous.content
        assert len(static_spy) == hits_after_owner

    static_spy.clear()
    for orphan in (orphan_gen, orphan_ref):
        url = "/uploads/" + orphan
        for actor in (OWNER, OTHER):
            response = client.get(url, headers=accounts[actor])
            assert response.status_code == 404
            assert response.json() == {"detail": "图片不存在或无权访问"}
            assert response.headers.get("cache-control") == "private, no-store"
            assert ORPHAN_BYTES not in response.content
        anonymous = client.get(url)
        assert anonymous.status_code == 401
    assert static_spy == []


@pytest.mark.parametrize("dev_mode", ["1", "0"])
def test_hidden_temporary_upload_names_are_rejected(
    client, monkeypatch, accounts, uploads_env, static_spy, dev_mode
):
    uploads, _static = uploads_env
    hidden_names = (".GENERATED_tmp12345", ".Reference_tmp12345", ".upload_tmp12345")
    for name in hidden_names:
        (uploads / name).write_bytes(HIDDEN_BYTES)
    monkeypatch.setenv("DEV_MODE", dev_mode)

    for name in hidden_names:
        url = "/uploads/" + name
        static_spy.clear()
        for actor in (OWNER, OTHER):
            response = client.get(url, headers=accounts[actor])
            assert response.status_code == 404, (name, actor, response.status_code)
            assert response.json() == {"detail": "Not Found"}
            assert response.headers.get("cache-control") == "private, no-store"
            assert HIDDEN_BYTES not in response.content
        anonymous = client.get(url)
        assert anonymous.status_code == 401, (name, anonymous.status_code)
        assert HIDDEN_BYTES not in anonymous.content
        assert static_spy == [], (name, static_spy)


@pytest.mark.parametrize("dev_mode", ["1", "0"])
def test_traversal_separator_and_non_flat_upload_paths_are_rejected(
    client, monkeypatch, accounts, uploads_env, static_spy, dev_mode
):
    import main

    uploads, _static = uploads_env
    _seed_owned_images()
    (uploads / GEN_NAME).write_bytes(PRIVATE_BYTES)
    (uploads / REF_NAME).write_bytes(REFERENCE_BYTES)
    (uploads / PLAIN_NAME).write_bytes(ORDINARY_BYTES)
    subdir = uploads / "subdir"
    subdir.mkdir()
    (subdir / "leak.txt").write_bytes(ORDINARY_BYTES)
    (subdir / GEN_NAME).write_bytes(PRIVATE_BYTES)
    monkeypatch.setenv("DEV_MODE", dev_mode)

    assert main._classify_upload_route_path("/uploads") == ("rejected", None)
    assert main._classify_upload_route_path("/uploads/") == ("rejected", None)
    assert main._classify_upload_route_path(
        f"/uploads/{PLAIN_NAME}?foo"
    ) == ("rejected", None)
    assert main._classify_upload_route_path(
        f"/uploads/{PLAIN_NAME}#bar"
    ) == ("rejected", None)

    targets = [
        f"/uploads/%3F/../{GEN_NAME}",
        f"/uploads/%23/../{GEN_NAME}",
        f"/uploads/{PLAIN_NAME}%3Ffoo",
        f"/uploads/{PLAIN_NAME}%23bar",
        f"/uploads//%3F/../{GEN_NAME}",
        f"/uploads/unused/%2e%2e/{GEN_NAME}",
        f"/uploads/./{GEN_NAME}",
        f"/uploads//{GEN_NAME}",
        "/uploads/subdir/",
        f"/uploads/{GEN_NAME}/",
        f"/uploads/%5c..%5c{GEN_NAME}",
        f"/uploads/{PLAIN_NAME}.",
        f"/uploads/{PLAIN_NAME}%20",
        f"/uploads/{PLAIN_NAME}%00",
        f"/uploads/{PLAIN_NAME}%0a",
        "/uploads",
        "/uploads/",
    ]

    original_route_path = main._request_route_path
    seen_paths = []

    def recording_route_path(request):
        value = original_route_path(request)
        seen_paths.append(value)
        return value

    monkeypatch.setattr(main, "_request_route_path", recording_route_path)
    for target in targets:
        decoded = unquote(target)
        static_spy.clear()
        seen_paths.clear()
        for actor in (OWNER, OTHER):
            response = _raw_asgi_request(client, "GET", target, headers=accounts[actor])
            assert response.status_code == 404, (target, actor, response.status_code)
            assert response.json() == {"detail": "Not Found"}
            assert response.headers.get("cache-control") == "private, no-store"
            assert PRIVATE_BYTES not in response.content
            assert ORDINARY_BYTES not in response.content
        anonymous = _raw_asgi_request(client, "GET", target)
        assert anonymous.status_code == 401, (target, anonymous.status_code)
        assert PRIVATE_BYTES not in anonymous.content
        assert ORDINARY_BYTES not in anonymous.content
        assert static_spy == [], (target, static_spy)
        assert decoded in seen_paths, (target, decoded, seen_paths)


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(port, process, log_path, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise AssertionError(f"uvicorn exited early rc={process.returncode}: {log}")
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1.0)
            try:
                conn.request("GET", "/health")
                response = conn.getresponse()
                response.read()
            finally:
                conn.close()
            if response.status == 200:
                return
        except OSError:
            time.sleep(0.1)
    raise AssertionError(f"uvicorn did not become ready on 127.0.0.1:{port}")


def _raw_get(port, target, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        conn.request("GET", target, headers=headers or {})
        response = conn.getresponse()
        body = response.read()
        headers_map = {key.lower(): value for key, value in response.getheaders()}
        return response.status, headers_map, body
    finally:
        conn.close()


def _seed_uvicorn_tokens(backend_dir, env):
    code = f"""
import asyncio, auth, database
async def seed():
    await database.init_db()
    owner = await database.get_or_create_user({OWNER!r})
    other = await database.get_or_create_user({OTHER!r})
    assert await database.save_message(
        {OWNER!r}, "assistant", "generated", image_path={GEN_URL!r}
    )
    assert await database.save_message(
        {OWNER!r}, "user", "reference", image_path={REF_URL!r},
        reference_image_paths=[{REF_URL!r}],
        new_reference_image_paths=[{REF_URL!r}],
    )
    print("OWNER_JWT=" + auth.create_token({OWNER!r}, int(owner["session_version"])))
    print("OTHER_JWT=" + auth.create_token({OTHER!r}, int(other["session_version"])))
asyncio.run(seed())
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    tokens = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            tokens[key] = value
    assert "OWNER_JWT" in tokens and "OTHER_JWT" in tokens
    return tokens


def test_real_uvicorn_raw_http_blocks_uploads_bypasses():
    backend_dir = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="fiona-uploads-security-") as td:
        tmp = Path(td)
        db_path = tmp / "server.db"
        uploads_dir = tmp / "uploads"
        uploads_dir.mkdir()
        studio_dir = tmp / "studio"
        studio_dir.mkdir()
        env_file = tmp / "empty.env"
        env_file.write_text("", encoding="utf-8")

        (uploads_dir / GEN_NAME).write_bytes(PRIVATE_BYTES)
        (uploads_dir / REF_NAME).write_bytes(REFERENCE_BYTES)
        (uploads_dir / PLAIN_NAME).write_bytes(ORDINARY_BYTES)
        (uploads_dir / f"GENERATED_{GEN_HEX}.png").write_bytes(PRIVATE_BYTES)
        (uploads_dir / f"Reference_{REF_HEX}.png").write_bytes(REFERENCE_BYTES)
        hidden_files = {
            ".upload_secret123": HIDDEN_BYTES,
            ".generated_tmp12345": HIDDEN_BYTES,
            ".Reference_tmp12345": HIDDEN_BYTES,
        }
        for name, payload in hidden_files.items():
            (uploads_dir / name).write_bytes(payload)

        base_env = {
            **os.environ,
            "FIONA_DB_PATH": str(db_path),
            "FIONA_UPLOADS_DIR": str(uploads_dir),
            "FIONA_ENV_FILE": str(env_file),
            "JWT_SECRET": "uploads-security-test-secret-0123456789abcdef",
            "DASHSCOPE_API_KEY": os.environ.get("DASHSCOPE_API_KEY")
            or "sk-fiona-ci-smoke-test-not-real",
            "FIONA_STUDIO": "0",
            "FIONA_STUDIO_DIR": str(studio_dir),
            "FIONA_STUDIO_OWNERS": "",
            "FIONA_NOVEL": "0",
            "FIONA_DISCUSS": "0",
            "FIONA_SONG_AGENT": "0",
            "FIONA_LOCAL_WATCH": "0",
            "FIONA_CRISIS_MODEL_ENABLED": "0",
            "FIONA_CHAT_IMAGE_TOOL": "0",
            "FIONA_CLAUDE_AGENT": "0",
            "FIONA_NOVEL_CHAT": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHON_DOTENV_DISABLED": "1",
        }
        base_env.pop("NO_PROXY", None)
        base_env.pop("no_proxy", None)
        tokens = _seed_uvicorn_tokens(backend_dir, {**base_env, "DEV_MODE": "0"})
        owner_auth = {"Authorization": f"Bearer {tokens['OWNER_JWT']}"}
        other_auth = {"Authorization": f"Bearer {tokens['OTHER_JWT']}"}

        attack_targets = [
            f"/uploads/%3F/../{GEN_NAME}",
            f"/uploads/%23/../{GEN_NAME}",
            f"/uploads//%3F/../{GEN_NAME}",
            f"/uploads/GENERATED_{GEN_HEX}.png",
            f"/uploads/Reference_{REF_HEX}.png",
            f"/uploads/REFERENCE_{REF_HEX}.png",
            f"/uploads/generated_{GEN_HEX.upper()}.png",
            f"/uploads/generated_{GEN_HEX}.PNG",
            "/uploads/.upload_secret123",
            "/uploads/.generated_tmp12345",
            "/uploads/.Reference_tmp12345",
            f"/uploads/%3F/../.upload_secret123",
            f"/uploads/%23/../.generated_tmp12345",
            f"/uploads/unused/%2e%2e/{GEN_NAME}",
            f"/uploads//{GEN_NAME}",
            f"/uploads/./{GEN_NAME}",
            f"/uploads/%5c..%5c{GEN_NAME}",
            f"/uploads/{PLAIN_NAME}.",
            f"/uploads/{PLAIN_NAME}%20",
        ]
        leaked_markers = (PRIVATE_BYTES, REFERENCE_BYTES, HIDDEN_BYTES, ORDINARY_BYTES)
        for dev_mode in ("0", "1"):
            port = _free_port()
            log_path = tmp / f"uvicorn-{dev_mode}.log"
            log_handle = open(log_path, "wb")
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--log-level",
                    "error",
                ],
                cwd=str(backend_dir),
                env={**base_env, "DEV_MODE": dev_mode},
                stdout=log_handle,
                stderr=subprocess.STDOUT,
            )
            try:
                _wait_ready(port, process, log_path)

                status, headers, body = _raw_get(port, GEN_URL, owner_auth)
                assert status == 200 and body == PRIVATE_BYTES, (dev_mode, GEN_URL)
                assert headers.get("cache-control") == "private, no-store"
                assert headers.get("content-type", "").startswith("image/png")
                status, headers, body = _raw_get(port, GEN_URL, other_auth)
                assert status == 404 and PRIVATE_BYTES not in body
                assert headers.get("cache-control") == "private, no-store"
                assert json.loads(body.decode("utf-8")) == {"detail": "图片不存在或无权访问"}
                status, _headers, body = _raw_get(port, GEN_URL)
                assert status == 401 and PRIVATE_BYTES not in body

                status, headers, body = _raw_get(port, REF_URL, owner_auth)
                assert status == 200 and body == REFERENCE_BYTES, (dev_mode, REF_URL)
                assert headers.get("cache-control") == "private, no-store"
                status, _headers, body = _raw_get(port, REF_URL, other_auth)
                assert status == 404 and REFERENCE_BYTES not in body
                status, _headers, body = _raw_get(port, REF_URL)
                assert status == 401 and REFERENCE_BYTES not in body

                status, _headers, body = _raw_get(port, PLAIN_URL, other_auth)
                assert status == 200 and body == ORDINARY_BYTES
                status, _headers, body = _raw_get(port, PLAIN_URL, owner_auth)
                assert status == 200 and body == ORDINARY_BYTES
                status, _headers, body = _raw_get(port, PLAIN_URL)
                if dev_mode == "1":
                    assert status == 200 and body == ORDINARY_BYTES
                else:
                    assert status == 401 and ORDINARY_BYTES not in body

                for target in attack_targets:
                    for label, auth in (
                        ("owner", owner_auth),
                        ("other", other_auth),
                        ("anon", None),
                    ):
                        status, headers, body = _raw_get(port, target, auth)
                        if label == "anon":
                            assert status == 401, (dev_mode, target, label, status)
                        else:
                            assert status == 404, (dev_mode, target, label, status)
                            assert headers.get("cache-control") == "private, no-store"
                            assert json.loads(body.decode("utf-8")) == {"detail": "Not Found"}
                        assert status != 200
                        for marker in leaked_markers:
                            assert marker not in body, (dev_mode, target, label)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                log_handle.close()


def test_private_image_regex_matches_generation_layer_and_frontend():
    import main
    from tools import image_generation

    samples = [
        GEN_NAME,
        REF_NAME,
        f"GENERATED_{GEN_HEX}.png",
        f"Reference_{REF_HEX}.png",
        f"generated_{GEN_HEX.upper()}.png",
        f"generated_{GEN_HEX}.PNG",
        f"generated_{'a' * 31}.png",
        f"generated_{'a' * 33}.png",
        f"generated_{'g' * 32}.png",
        f"generated_{GEN_HEX}.jpeg",
        f"generated_{GEN_HEX}.png.bak",
        f".generated_{GEN_HEX}.png",
        "existing.png",
        PLAIN_NAME,
        "",
    ]
    for name in samples:
        backend_match = main._PRIVATE_CHAT_IMAGE_NAME.fullmatch(name) is not None
        generation_match = (
            image_generation._REFERENCE_IMAGE_PATH.fullmatch("/uploads/" + name)
            is not None
        )
        assert backend_match == generation_match, name
        kind, canonical = main._classify_upload_route_path("/uploads/" + name)
        if backend_match:
            assert kind == "private" and canonical == "/uploads/" + name
        else:
            assert kind != "private"

    frontend = (
        Path(__file__).resolve().parents[2] / "frontend" / "lib" / "generatedImages.ts"
    )
    if frontend.is_file():
        text = frontend.read_text(encoding="utf-8")
        assert r"/^\/uploads\/(?:generated|reference)_[a-f0-9]{32}\.png$/" in text
        assert r"/^\/uploads\/generated_[a-f0-9]{32}\.png$/" in text


def test_database_reference_validation_rejects_uppercase_private_names(client):
    import database
    from agent_store import ResourceNotFound

    async def scenario():
        await database.get_or_create_user("uppercase_owner")
        upper_ref = f"/uploads/REFERENCE_{REF_HEX}.png"
        mixed_ref = f"/uploads/Reference_{REF_HEX}.png"
        for forged in (upper_ref, mixed_ref):
            with pytest.raises(ResourceNotFound):
                await database.save_message(
                    "uppercase_owner",
                    "user",
                    "forged",
                    image_path=forged,
                    require_image_reference=True,
                )
            with pytest.raises(ResourceNotFound):
                await database.save_message(
                    "uppercase_owner",
                    "user",
                    "forged",
                    image_path=forged,
                    reference_image_paths=[forged],
                    new_reference_image_paths=[forged],
                )
        allowed = await database.save_message(
            "uppercase_owner",
            "user",
            "valid",
            image_path=REF_URL,
            reference_image_paths=[REF_URL],
            new_reference_image_paths=[REF_URL],
        )
        assert allowed is True
        messages = await database.get_messages("uppercase_owner")
        recorded = [m.get("image_path") for m in messages]
        recorded.extend(
            path for m in messages for path in m.get("reference_image_paths", [])
        )
        assert upper_ref not in recorded and mixed_ref not in recorded

    asyncio.run(scenario())


@pytest.mark.parametrize("dev_mode", ["1", "0"])
def test_ordinary_uploads_remain_public_in_dev_and_require_auth_in_production(
    client, monkeypatch, accounts, uploads_env, static_spy, dev_mode
):
    uploads, _static = uploads_env
    (uploads / PLAIN_NAME).write_bytes(ORDINARY_BYTES)
    (uploads / EXISTING_NAME).write_bytes(ORDINARY_BYTES)
    monkeypatch.setenv("DEV_MODE", dev_mode)
    static_spy.clear()

    for name in (PLAIN_NAME, EXISTING_NAME):
        url = "/uploads/" + name
        if dev_mode == "1":
            anonymous = client.get(url)
            assert anonymous.status_code == 200 and anonymous.content == ORDINARY_BYTES
            dev_other = client.get(url, headers={"X-Dev-User": "ordinary_dev_viewer"})
            assert dev_other.status_code == 200 and dev_other.content == ORDINARY_BYTES
        else:
            anonymous = client.get(url)
            assert anonymous.status_code == 401
            assert ORDINARY_BYTES not in anonymous.content
        for actor in (OWNER, OTHER):
            response = client.get(url, headers=accounts[actor])
            assert response.status_code == 200, (dev_mode, name, actor)
            assert response.content == ORDINARY_BYTES
            assert response.headers.get("content-type", "").startswith("image/png")
    assert static_spy


def test_guarded_static_handler_direct_asgi_rejects_untrusted_scopes(
    client, monkeypatch, uploads_env
):
    from starlette.staticfiles import StaticFiles
    import main

    uploads, static = uploads_env
    (uploads / GEN_NAME).write_bytes(PRIVATE_BYTES)
    (uploads / REF_NAME).write_bytes(REFERENCE_BYTES)
    (uploads / EXISTING_NAME).write_bytes(ORDINARY_BYTES)
    subdir = uploads / "subdir"
    subdir.mkdir()
    (subdir / GEN_NAME).write_bytes(PRIVATE_BYTES)

    lookups = []
    original_lookup = StaticFiles.lookup_path

    def spy_lookup(self, path):
        lookups.append(path)
        return original_lookup(self, path)

    monkeypatch.setattr(StaticFiles, "lookup_path", spy_lookup)

    def request_static(scope):
        lookups.clear()
        return _invoke_asgi(client, static, scope)

    rejected_cases = [
        ("missing key private", _static_scope(GEN_URL)),
        ("missing key reference", _static_scope(REF_URL)),
        ("missing key ordinary", _static_scope("/uploads/" + EXISTING_NAME)),
        ("forged other key", _static_scope(GEN_URL, "/uploads/other.png")),
        (
            "forged traversal key",
            _static_scope(GEN_URL, f"/uploads/unused/../{GEN_NAME}"),
        ),
        ("forged trailing slash key", _static_scope(GEN_URL, GEN_URL + "/")),
        (
            "forged uppercase key",
            _static_scope(GEN_URL, f"/uploads/GENERATED_{GEN_HEX}.png"),
        ),
        (
            "qmark path with canonical key",
            _static_scope(f"/uploads/?/../{GEN_NAME}", GEN_URL),
        ),
        (
            "hash path with canonical key",
            _static_scope(f"/uploads/#/../{GEN_NAME}", GEN_URL),
        ),
        ("qmark suffix in path", _static_scope(GEN_URL + "?x", GEN_URL)),
        (
            "flat qmark path with matching key",
            _static_scope(f"/uploads/{PLAIN_NAME}?foo", f"/uploads/{PLAIN_NAME}?foo"),
        ),
        (
            "flat hash path with matching key",
            _static_scope(f"/uploads/{PLAIN_NAME}#bar", f"/uploads/{PLAIN_NAME}#bar"),
        ),
        (
            "query string joined",
            _static_scope("/uploads/", GEN_URL, query_string=f"/../{GEN_NAME}".encode()),
        ),
        (
            "subdir path",
            _static_scope(f"/uploads/subdir/{GEN_NAME}", f"/uploads/subdir/{GEN_NAME}"),
        ),
        ("subdir directory path", _static_scope("/uploads/subdir/", "/uploads/subdir/")),
        (
            "uppercase lookalike name",
            _static_scope(
                f"/uploads/GENERATED_{GEN_HEX}.png",
                f"/uploads/GENERATED_{GEN_HEX}.png",
            ),
        ),
        (
            "mixed-case reference name",
            _static_scope(
                f"/uploads/Reference_{REF_HEX}.png",
                f"/uploads/Reference_{REF_HEX}.png",
            ),
        ),
        (
            "tail dot",
            _static_scope(f"/uploads/{EXISTING_NAME}.", f"/uploads/{EXISTING_NAME}."),
        ),
        (
            "tail space",
            _static_scope(f"/uploads/{EXISTING_NAME} ", f"/uploads/{EXISTING_NAME} "),
        ),
        (
            "backslash path",
            _static_scope(f"/uploads/\\..\\{GEN_NAME}", GEN_URL),
        ),
        ("bare uploads", _static_scope("/uploads")),
        ("bare uploads slash", _static_scope("/uploads/", "/uploads/")),
    ]
    for label, scope in rejected_cases:
        response = request_static(scope)
        assert response.status_code == 404, (label, response.status_code, response.content)
        assert response.json() == {"detail": "Not Found"}, label
        assert response.headers.get("cache-control") == "private, no-store", label
        assert lookups == [], (label, lookups)
        assert PRIVATE_BYTES not in response.content, label
        assert REFERENCE_BYTES not in response.content, label
        assert ORDINARY_BYTES not in response.content, label

    allowed_cases = [
        (GEN_URL, GEN_NAME, PRIVATE_BYTES),
        (REF_URL, REF_NAME, REFERENCE_BYTES),
        ("/uploads/" + EXISTING_NAME, EXISTING_NAME, ORDINARY_BYTES),
    ]
    for url, filename, payload in allowed_cases:
        response = request_static(_static_scope(url, url))
        assert response.status_code == 200, (url, response.status_code, response.content)
        assert response.content == payload, url
        assert response.headers.get("content-type", "").startswith("image/png")
        assert len(lookups) == 1, (url, lookups)
        assert filename in lookups[0], (url, lookups)


def test_require_auth_pops_injected_scope_key_and_blocks_forged_scope(
    client, monkeypatch, accounts, uploads_env, static_spy
):
    import main
    from starlette.responses import JSONResponse

    uploads, _static = uploads_env
    _seed_owned_images()
    (uploads / GEN_NAME).write_bytes(PRIVATE_BYTES)
    (uploads / REF_NAME).write_bytes(REFERENCE_BYTES)
    (uploads / EXISTING_NAME).write_bytes(ORDINARY_BYTES)
    monkeypatch.setenv("DEV_MODE", "1")

    async def direct_middleware_scenarios():
        # OPTIONS returns early without binding a new upload path: forged key must be gone.
        scope = _make_http_scope(
            "OPTIONS",
            GEN_URL,
            extra={main._UPLOADS_AUTH_SCOPE_KEY: GEN_URL},
        )
        request = Request(scope)
        captured = {}

        async def call_next_option(req):
            captured["key"] = req.scope.get(main._UPLOADS_AUTH_SCOPE_KEY, _MISSING)
            return JSONResponse({"ok": True})

        response = await main.require_auth(request, call_next_option)
        assert response.status_code == 200
        assert captured["key"] is _MISSING
        assert main._UPLOADS_AUTH_SCOPE_KEY not in request.scope

        # A rejected path never calls the route and leaves no forged key behind.
        rejected_scope = _make_http_scope(
            "GET",
            f"/uploads/GENERATED_{GEN_HEX}.png",
            extra={main._UPLOADS_AUTH_SCOPE_KEY: GEN_URL},
        )
        rejected_request = Request(rejected_scope)
        called = False

        async def fail_next(_req):
            nonlocal called
            called = True
            return JSONResponse({"ok": True})

        rejected_response = await main.require_auth(rejected_request, fail_next)
        assert rejected_response.status_code == 401 and not called
        assert main._UPLOADS_AUTH_SCOPE_KEY not in rejected_request.scope

        # DEV loopback ordinary uploads overwrite a forged key with the exact canonical path.
        ordinary_scope = _make_http_scope(
            "GET",
            "/uploads/" + EXISTING_NAME,
            extra={main._UPLOADS_AUTH_SCOPE_KEY: "/uploads/evil.png"},
        )
        ordinary_request = Request(ordinary_scope)
        captured_ordinary = {}

        async def call_next_ordinary(req):
            captured_ordinary["key"] = req.scope.get(main._UPLOADS_AUTH_SCOPE_KEY)
            return JSONResponse({"ok": True})

        ordinary_response = await main.require_auth(
            ordinary_request, call_next_ordinary
        )
        assert ordinary_response.status_code == 200
        assert captured_ordinary["key"] == "/uploads/" + EXISTING_NAME

    client.portal.call(direct_middleware_scenarios)

    static_spy.clear()
    forged_canonical = _raw_asgi_request(
        client,
        "GET",
        GEN_URL,
        headers=accounts[OTHER],
        extra={main._UPLOADS_AUTH_SCOPE_KEY: GEN_URL},
    )
    assert forged_canonical.status_code == 404
    assert forged_canonical.json() == {"detail": "图片不存在或无权访问"}
    assert forged_canonical.headers.get("cache-control") == "private, no-store"
    assert static_spy == []

    forged_rejected = _raw_asgi_request(
        client,
        "GET",
        f"/uploads/%3F/../{GEN_NAME}",
        extra={main._UPLOADS_AUTH_SCOPE_KEY: GEN_URL},
    )
    assert forged_rejected.status_code == 401
    assert PRIVATE_BYTES not in forged_rejected.content
    assert static_spy == []

    static_spy.clear()
    owner_response = _raw_asgi_request(
        client,
        "GET",
        GEN_URL,
        headers=accounts[OWNER],
        extra={main._UPLOADS_AUTH_SCOPE_KEY: "/uploads/wrong.png"},
    )
    assert owner_response.status_code == 200
    assert owner_response.content == PRIVATE_BYTES
    assert static_spy and static_spy[-1]["auth"] == GEN_URL

    static_spy.clear()
    options_response = _raw_asgi_request(
        client,
        "OPTIONS",
        GEN_URL,
        extra={main._UPLOADS_AUTH_SCOPE_KEY: GEN_URL},
    )
    assert options_response.status_code == 404
    assert options_response.json() == {"detail": "Not Found"}
    assert options_response.headers.get("cache-control") == "private, no-store"
    assert static_spy and static_spy[-1]["auth"] is None


def test_uploads_root_path_isolation(client, accounts, uploads_env, static_spy):
    import main

    uploads, _static = uploads_env
    _seed_owned_images()
    (uploads / GEN_NAME).write_bytes(PRIVATE_BYTES)

    static_spy.clear()
    other_response = _invoke_asgi(
        client,
        main.app,
        _make_http_scope(
            "GET",
            f"/subapp{GEN_URL}",
            headers=accounts[OTHER],
            root_path="/subapp",
        ),
    )
    assert other_response.status_code == 404
    assert other_response.json() == {"detail": "图片不存在或无权访问"}
    assert other_response.headers.get("cache-control") == "private, no-store"
    assert static_spy == []

    owner_response = _invoke_asgi(
        client,
        main.app,
        _make_http_scope(
            "GET",
            f"/subapp{GEN_URL}",
            headers=accounts[OWNER],
            root_path="/subapp",
        ),
    )
    assert owner_response.status_code == 200
    assert owner_response.content == PRIVATE_BYTES
    assert static_spy and static_spy[-1]["auth"] == GEN_URL
    hits_after_owner = len(static_spy)

    rejected_response = _invoke_asgi(
        client,
        main.app,
        _make_http_scope(
            "GET",
            f"/subapp/uploads/GENERATED_{GEN_HEX}.png",
            headers=accounts[OTHER],
            root_path="/subapp",
        ),
    )
    assert rejected_response.status_code == 404
    assert rejected_response.json() == {"detail": "Not Found"}
    assert rejected_response.headers.get("cache-control") == "private, no-store"
    assert PRIVATE_BYTES not in rejected_response.content
    assert len(static_spy) == hits_after_owner


def test_route_path_consistency_for_songs_and_local_watch(client, monkeypatch):
    import main

    songs_response = _raw_asgi_request(client, "GET", "/songs/%3F/status")
    assert songs_response.status_code == 401
    assert songs_response.headers.get("cache-control") == "private, no-store"

    # request.url.path would truncate this to "/songs" and misclassify it as private songs.
    songs_truncated = _raw_asgi_request(client, "GET", "/songs%3F/status")
    assert songs_truncated.status_code == 401
    assert songs_truncated.headers.get("cache-control") is None

    songs_sub = _invoke_asgi(
        client,
        main.app,
        _make_http_scope("GET", "/subapp/songs/status", root_path="/subapp"),
    )
    assert songs_sub.status_code == 401
    assert songs_sub.headers.get("cache-control") == "private, no-store"

    monkeypatch.setenv("FIONA_LOCAL_WATCH", "0")
    watch_response = _raw_asgi_request(client, "GET", "/local-watch/%3F/heartbeat")
    assert watch_response.status_code == 404
    assert watch_response.json() == {"detail": "Not Found"}
    assert watch_response.headers.get("cache-control") == "private, no-store"

    # request.url.path would truncate this to "/local-watch" and treat it as watch traffic.
    watch_truncated = _raw_asgi_request(client, "GET", "/local-watch%3F/heartbeat")
    assert watch_truncated.status_code == 401
    assert watch_truncated.headers.get("cache-control") is None

    monkeypatch.setenv("FIONA_LOCAL_WATCH", "0")
    watch_sub = _invoke_asgi(
        client,
        main.app,
        _make_http_scope("GET", "/subapp/local-watch/heartbeat", root_path="/subapp"),
    )
    assert watch_sub.status_code == 404
    assert watch_sub.json() == {"detail": "Not Found"}
    assert watch_sub.headers.get("cache-control") == "private, no-store"


def test_rate_limit_exceeded_handler_uses_route_path(monkeypatch):
    import main
    from starlette.responses import JSONResponse

    for path in ("/chat-model/test", "/chat-model/test/"):
        request = Request(_make_http_scope("POST", path))
        response = main._handle_rate_limit_exceeded(request, object())
        assert response.status_code == 200
        assert json.loads(response.body) == {
            "ok": False,
            "message": "操作太频繁，请稍后再试",
        }
        assert response.headers.get("cache-control") == "private, no-store"

    for path in ("/subapp/chat-model/test", "/subapp/chat-model/test/"):
        request = Request(_make_http_scope("POST", path, root_path="/subapp"))
        assert request.url.path == path
        assert main._request_route_path(request) == path[len("/subapp"):]
        response = main._handle_rate_limit_exceeded(request, object())
        assert response.status_code == 200
        assert json.loads(response.body) == {
            "ok": False,
            "message": "操作太频繁，请稍后再试",
        }
        assert response.headers.get("cache-control") == "private, no-store"

    truncated_target = "/chat-model/test%3F/anything"
    decoded = unquote(truncated_target)
    request = Request(_raw_target_scope("POST", truncated_target))
    assert main._request_route_path(request) == decoded

    sentinel = JSONResponse({"error": "rate limited"}, status_code=429)
    calls = []

    def fallback(req, exc):
        calls.append((req, exc))
        return sentinel

    monkeypatch.setattr(main, "_rate_limit_exceeded_handler", fallback)
    exception = object()
    response = main._handle_rate_limit_exceeded(request, exception)
    assert calls == [(request, exception)]
    assert response is sentinel
    assert response.status_code == 429
