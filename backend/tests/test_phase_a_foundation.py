# -*- coding: utf-8 -*-
"""Offline acceptance tests for Phase A foundation work (Agents A-E)."""
import asyncio
import base64
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import threading
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OWNER = "phase_a_owner"
OTHER = "phase_a_other"
CHAT_PATH_RE = re.compile(r"^/uploads/chat_[0-9a-f]{32}\.png$")


def _png_base64():
    output = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(output, "PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


def _body_at(source, marker):
    start = source.index(marker)
    opening = source.index("{", start + len(marker) - 1)
    depth = 1
    end = opening + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[opening + 1:end - 1]


@pytest.fixture
def uploads_env(tmp_path, monkeypatch):
    import main
    from utils import media

    directory = tmp_path / "phase-a-uploads"
    directory.mkdir()
    monkeypatch.setattr(media, "UPLOADS_DIR", str(directory))
    static = next(
        route.app for route in main.app.routes
        if getattr(route, "name", None) == "uploads"
    )
    assert isinstance(static, main._GuardedUploadsStaticFiles)
    monkeypatch.setattr(static, "directory", str(directory))
    monkeypatch.setattr(static, "all_directories", [str(directory)])
    return directory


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


def test_save_uploaded_image_uses_chat_prefix(tmp_path, monkeypatch):
    from utils import media

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(media, "UPLOADS_DIR", str(uploads))

    path, uri = media._save_uploaded_image(_png_base64())
    assert CHAT_PATH_RE.fullmatch(path), path
    saved = uploads / path.rsplit("/", 1)[1]
    assert saved.is_file()
    assert saved.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert uri.startswith("data:image/png;base64,")
    assert [item.name for item in uploads.iterdir()] == [saved.name]


@pytest.mark.parametrize("dev_mode", ["0", "1"])
def test_new_chat_image_ownership_and_variants(
    client, monkeypatch, accounts, uploads_env, dev_mode
):
    import database

    uploads = uploads_env
    name = f"chat_{'a1' * 16}.png"
    url = "/uploads/" + name
    payload = b"\x89PNG\r\n\x1a\n" + b"phase-a-new-chat-marker"
    (uploads / name).write_bytes(payload)

    async def seed():
        assert await database.save_message(
            OWNER, "assistant", "chat image", image_path=url
        ) is True

    asyncio.run(seed())
    monkeypatch.setenv("DEV_MODE", dev_mode)

    owner = client.get(url, headers=accounts[OWNER])
    assert owner.status_code == 200
    assert owner.content == payload
    assert owner.headers.get("cache-control") == "private, no-store"

    other = client.get(url, headers=accounts[OTHER])
    assert other.status_code == 404
    assert other.headers.get("cache-control") == "private, no-store"
    assert payload not in other.content

    anonymous = client.get(url)
    assert anonymous.status_code == 401
    assert payload not in anonymous.content

    variants = [f"CHAT_{'b1' * 16}.png", ".chat_tmp", "chat_short.png"]
    hidden = b"phase-a-rejected-upload-marker"
    for variant in variants:
        (uploads / variant).write_bytes(hidden)

    for variant in variants:
        variant_url = "/uploads/" + variant
        for actor in (OWNER, OTHER):
            response = client.get(variant_url, headers=accounts[actor])
            assert response.status_code == 404, (variant, actor, response.status_code)
            assert response.headers.get("cache-control") == "private, no-store"
            assert hidden not in response.content
            assert payload not in response.content
        anonymous = client.get(variant_url)
        assert anonymous.status_code == 401, (variant, anonymous.status_code)
        assert hidden not in anonymous.content


@pytest.mark.parametrize("dev_mode", ["0", "1"])
def test_legacy_bare_hex_chat_image_enforces_ownership_when_referenced(
    client, monkeypatch, accounts, uploads_env, dev_mode
):
    import database

    uploads = uploads_env
    referenced_name = f"{'c3' * 16}.png"
    unreferenced_name = f"{'d4' * 16}.png"
    referenced_url = "/uploads/" + referenced_name
    unreferenced_url = "/uploads/" + unreferenced_name
    referenced_payload = b"\x89PNG\r\n\x1a\n" + b"phase-a-legacy-referenced"
    unreferenced_payload = b"\x89PNG\r\n\x1a\n" + b"phase-a-legacy-ordinary"
    (uploads / referenced_name).write_bytes(referenced_payload)
    (uploads / unreferenced_name).write_bytes(unreferenced_payload)

    async def seed():
        assert await database.save_message(
            OWNER, "user", "legacy image", image_path=referenced_url
        ) is True

    asyncio.run(seed())
    monkeypatch.setenv("DEV_MODE", dev_mode)

    owner = client.get(referenced_url, headers=accounts[OWNER])
    assert owner.status_code == 200
    assert owner.content == referenced_payload
    assert owner.headers.get("cache-control") == "private, no-store"

    other = client.get(referenced_url, headers=accounts[OTHER])
    assert other.status_code == 404
    assert other.headers.get("cache-control") == "private, no-store"
    assert referenced_payload not in other.content

    anonymous = client.get(referenced_url)
    assert anonymous.status_code == 401
    assert referenced_payload not in anonymous.content

    # Case variants of referenced legacy bare-hex files must never reach
    # StaticFiles on case-insensitive filesystems (macOS APFS).
    upper_hex_name = referenced_name.upper().rsplit(".", 1)[0] + ".png"
    upper_ext_name = referenced_name.rsplit(".", 1)[0] + ".PNG"
    for variant_name in (upper_hex_name, upper_ext_name):
        variant_url = "/uploads/" + variant_name
        for actor in (OWNER, OTHER):
            response = client.get(variant_url, headers=accounts[actor])
            assert response.status_code == 404, (
                dev_mode, variant_name, actor, response.status_code,
            )
            assert response.headers.get("cache-control") == "private, no-store"
            assert response.json() == {"detail": "Not Found"}
            assert referenced_payload not in response.content
        anonymous_variant = client.get(variant_url)
        assert anonymous_variant.status_code == 401, (
            dev_mode, variant_name, anonymous_variant.status_code,
        )
        assert referenced_payload not in anonymous_variant.content

    # An unreferenced legacy bare-hex file stays compatible as an ordinary
    # upload: public for dev loopback, authenticated-only in production.
    ordinary = client.get(unreferenced_url)
    if dev_mode == "1":
        assert ordinary.status_code == 200
        assert ordinary.content == unreferenced_payload
    else:
        assert ordinary.status_code == 401
        assert unreferenced_payload not in ordinary.content
    for actor in (OWNER, OTHER):
        ordinary_authed = client.get(unreferenced_url, headers=accounts[actor])
        assert ordinary_authed.status_code == 200
        assert ordinary_authed.content == unreferenced_payload


def test_double_cancel_upload_waits_for_worker_and_cleans_temps(tmp_path, monkeypatch):
    from fastapi import UploadFile
    from utils import media

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(media, "UPLOADS_DIR", str(uploads))
    monkeypatch.setattr(media.shutil, "which", lambda _: "ffmpeg-test")
    video_stub = b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isom"

    for attempt in range(5):
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def slow(argv, **kwargs):
            Path(argv[-1]).write_bytes(b"half-written")
            started.set()
            try:
                assert release.wait(5)
                Path(argv[-1]).write_bytes(b"finished")
            finally:
                finished.set()

        monkeypatch.setattr(media.subprocess, "run", slow)

        async def scenario():
            task = asyncio.create_task(
                media._save_plaza_upload(UploadFile(io.BytesIO(video_stub)))
            )
            try:
                assert await asyncio.to_thread(started.wait, 5)
                task.cancel()
                await asyncio.sleep(0)
                task.cancel()
                # Let the loop deliver the second cancellation before the worker
                # is released: a single shielded wait finishes the task early,
                # while the retry loop must remain pending until the worker exits.
                await asyncio.sleep(0.02)
                assert not task.done()
                assert not finished.is_set()
                release.set()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert finished.is_set()
            finally:
                release.set()

        asyncio.run(scenario())
        leftovers = [item.name for item in uploads.iterdir()]
        assert leftovers == [], (attempt, leftovers)
        assert not any(item.name.startswith(".upload_") for item in uploads.iterdir())


def test_local_watch_r4_effect_is_plain_js_without_ts_generics():
    r4_source = Path(__file__).resolve().with_name(
        "test_local_watch_capture_frontend_r4.py"
    ).read_text(encoding="utf-8")
    assert (
        'effect = re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", effect)'
        in r4_source
    )
    source_path = ROOT / "frontend" / "components" / "LocalWatchSection.tsx"
    source = source_path.read_text(encoding="utf-8")
    timer = source.index("window.setInterval(")
    effect_start = source.rfind("useEffect(() => {", 0, timer)
    assert effect_start != -1
    effect = _body_at(source[effect_start:], "useEffect(() => {")
    assert "setInterval" in effect and "localWatchRequest" in effect
    effect = effect.replace("let active: AbortController | null", "let active")
    effect = re.sub(r"localWatchRequest<[^>]+>", "localWatchRequest", effect)
    assert "localWatchRequest<" not in effect

    node = shutil.which("node")
    if not node:
        pytest.skip("node is unavailable; pure JS parse check needs node")
    script = (
        "const body = " + json.dumps(effect) + ";\n"
        "new Function('return function(){\\n' + body + '\\n};');\n"
    )
    ver = subprocess.run(
        [node, "-p", "process.versions.node.split('.')[0]"],
        capture_output=True, text=True, timeout=15, check=True,
    )
    node_major = int(ver.stdout.strip())
    cmd = [node, "--no-experimental-strip-types", "-e", script] if node_major >= 22 else [node, "-e", script]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr


def test_backup_script_includes_songs_and_timeout(tmp_path):
    script = ROOT / "deploy" / "chloe-backup.sh"
    text = script.read_text(encoding="utf-8")
    assert ".timeout" in text

    sqlite_cli = shutil.which("sqlite3")
    if not sqlite_cli:
        pytest.skip("sqlite3 CLI is unavailable; backup integration needs it")

    source_db = tmp_path / "live.db"
    with sqlite3.connect(source_db) as db:
        db.execute("CREATE TABLE test_data (value TEXT)")
        db.execute("INSERT INTO test_data VALUES ('snapshot')")

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    (uploads / "sample.png").write_bytes(b"upload")
    studio = tmp_path / "studio"
    (studio / "project").mkdir(parents=True)
    (studio / "project" / "result.mp4").write_bytes(b"video")
    songs = tmp_path / "songs"
    (songs / "album").mkdir(parents=True)
    (songs / "ok.mp3").write_bytes(b"audio-one")
    (songs / "album" / "track.wav").write_bytes(b"audio-two")
    (songs / ".hidden.mp3").write_bytes(b"hidden")
    (songs / "incomplete.part").write_bytes(b"partial")
    (songs / "album" / ".secret").write_bytes(b"hidden-two")
    backups = tmp_path / "backups"
    backups.mkdir()

    env = os.environ.copy()
    for key in list(env):
        if key.startswith("CHLOE_"):
            env.pop(key)
    env.update(
        CHLOE_DB_PATH=str(source_db),
        CHLOE_UPLOADS_DIR=str(uploads),
        CHLOE_STUDIO_DIR=str(studio),
        CHLOE_SONG_DIR=str(songs),
        CHLOE_BACKUP_DIR=str(backups),
        CHLOE_BACKUP_RETENTION_DAYS="14",
    )
    result = subprocess.run(
        ["sh", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    song_archives = list(backups.glob("chloe-songs-*.tar.gz"))
    assert len(song_archives) == 1, [path.name for path in backups.iterdir()]
    archive_path = song_archives[0]
    assert stat.S_IMODE(archive_path.stat().st_mode) == 0o600
    with tarfile.open(archive_path) as archive:
        names = archive.getnames()
        assert "songs/ok.mp3" in names
        assert archive.extractfile("songs/ok.mp3").read() == b"audio-one"
        assert "songs/album/track.wav" in names
        assert archive.extractfile("songs/album/track.wav").read() == b"audio-two"
        assert not any(name.endswith(".part") for name in names), names
        assert not any(
            part.startswith(".") for name in names for part in name.split("/")
        ), names
    assert not list(backups.glob(".chloe-*"))

    backups_without_songs = tmp_path / "backups-without-songs"
    backups_without_songs.mkdir()
    missing_songs = tmp_path / "missing-songs"
    assert not missing_songs.exists()
    env_without_songs = {
        **env,
        "CHLOE_SONG_DIR": str(missing_songs),
        "CHLOE_BACKUP_DIR": str(backups_without_songs),
    }
    skipped = subprocess.run(
        ["sh", str(script)],
        env=env_without_songs,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert skipped.returncode == 0, skipped.stderr
    assert not list(backups_without_songs.glob("chloe-songs-*.tar.gz"))
    assert list(backups_without_songs.glob("chloe-db-*.sqlite3"))
    assert list(backups_without_songs.glob("chloe-uploads-*.tar.gz"))


def test_start_solo_dry_run_exposes_all_switches_without_secrets(tmp_path):
    script = ROOT / "scripts" / "start-solo.sh"
    assert script.is_file()
    keep = {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "USER", "SHELL"}
    env = {key: os.environ[key] for key in keep if key in os.environ}
    sentinels = {
        "DASHSCOPE_API_KEY": "sentinel-dashscope-api-key-value",
        "JWT_SECRET": "sentinel-jwt-secret-value",
        "VOLC_MUSIC_ACCESS_KEY": "sentinel-volc-music-key-value",
        "ANTHROPIC_API_KEY": "sentinel-anthropic-api-key-value",
    }
    env.update(sentinels)

    result = subprocess.run(
        ["bash", str(script), "--dry-run"],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    for switch in (
        "CHLOE_CLAUDE_AGENT",
        "CHLOE_CHAT_IMAGE_TOOL",
        "CHLOE_LOCAL_WATCH",
        "CHLOE_NOVEL",
        "CHLOE_STUDIO",
        "CHLOE_DISCUSS",
        "CHLOE_SONG_AGENT",
    ):
        assert f"{switch}=1" in output, switch
    assert "CHLOE_BACKEND_PORT=8010" in output
    assert "CHLOE_FRONTEND_PORT=3000" in output
    assert "API_KEY=" not in output
    assert "SECRET=" not in output
    for secret in sentinels.values():
        assert secret not in output


def test_no_bold_guardrails_and_claude_md_size():
    login = (ROOT / "frontend" / "app" / "login" / "page.tsx").read_text(encoding="utf-8")
    # Match a bold tag boundary; a literal "<b" substring would also match "<button".
    assert re.search(r"<b(?=[\s/>])", login) is None

    desktop_css = (ROOT / "desktop" / "dist" / "style.css").read_text(encoding="utf-8")
    assert re.search(r"font-weight\s*:\s*(?:600|700|bold)\b", desktop_css, re.I) is None

    globals_css = (ROOT / "frontend" / "app" / "globals.css").read_text(encoding="utf-8")
    base_layer = _body_at(globals_css, "@layer base")
    assert re.search(r"\bb\s*,\s*strong\b", base_layer)
    assert re.search(r"\bb\s*,\s*strong\s*\{\s*font-weight\s*:\s*400\s*;?\s*\}", base_layer)

    claude = ROOT / "CLAUDE.md"
    raw = claude.read_bytes()
    assert len(raw) <= 30000
    raw.decode("utf-8")
