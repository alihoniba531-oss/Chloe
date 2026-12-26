# -*- coding: utf-8 -*-
"""Batch 1 体检修复回归测试：CI/安全/稳定性。

仅使用进程内临时库与离线桩，不依赖 git 历史、仓库外文件或前端依赖。
"""
from __future__ import annotations

import asyncio
import base64
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import database
import rate_limit
from novel import runner
from novel.store_db import get_db
from utils.background_tasks import create_background_task as real_create_background_task


# ---------------------------------------------------------------------------
# 公共隔离
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_limiter():
    from rate_limit import limiter

    limiter.reset()
    yield
    limiter.reset()


# ---------------------------------------------------------------------------
# B1-01：voice.py / media.py / rate_limit.py
# ---------------------------------------------------------------------------


def _wav_magic() -> bytes:
    return b"RIFF\x00\x00\x00\x00WAVEfmt "


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (_wav_magic(), "wav"),
        (b"\x1a\x45\xdf\xa3webm-payload", "matroska"),
        (b"OggS\x00\x02payload", "ogg"),
        (b"\x00\x00\x00\x18ftypisompayload", "mov"),
    ],
    ids=["wav", "matroska", "ogg", "mov"],
)
def test_asr_ffmpeg_locks_protocols_and_known_demuxer(payload, expected, monkeypatch):
    from routers import voice

    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = list(argv)
        Path(argv[-1]).write_bytes(b"converted-wav")
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(voice.subprocess, "run", fake_run)
    monkeypatch.setattr(voice.shutil, "which", lambda name: "/test-bin/ffmpeg")

    assert voice._ffmpeg_to_wav(payload) == b"converted-wav"

    argv = captured["argv"]
    input_index = argv.index("-i")
    before_input = argv[:input_index]
    assert "-nostdin" in before_input
    assert "-y" in before_input
    assert "-protocol_whitelist" in before_input
    whitelist_index = argv.index("-protocol_whitelist")
    assert whitelist_index < input_index
    assert argv[whitelist_index + 1] == "file,pipe"
    assert argv[input_index - 2:input_index] == ["-f", expected]


def test_asr_ffmpeg_plain_ascii_payload_keeps_no_input_demuxer(monkeypatch):
    """基线契约：普通 ASCII 假数据不能被加上输入 -f，输出 -f wav 仍是首个 -f。"""
    from routers import voice

    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = list(argv)
        Path(argv[-1]).write_bytes(b"converted-wav")
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(voice.subprocess, "run", fake_run)
    monkeypatch.setattr(voice.shutil, "which", lambda name: "/test-bin/ffmpeg")

    assert voice._ffmpeg_to_wav(b"fake webm/opus payload") == b"converted-wav"

    argv = captured["argv"]
    input_index = argv.index("-i")
    assert "-f" not in argv[:input_index]
    assert argv[argv.index("-f") + 1] == "wav"


@pytest.mark.parametrize(
    "payload",
    [
        b"#EXTM3U\n#EXT-X-TARGETDURATION:1\n",
        b"ffconcat version 1.0\nfile 'a.webm'",
        b"prefix http://example.invalid/audio.webm",
        b"prefix file:///tmp/audio.webm",
        b"concat:/tmp/a.webm",
        b"  #extm3u\r\nleading space and case",
    ],
    ids=["m3u8", "ffconcat", "http", "file", "concat", "Normalized"],
)
def test_asr_ffmpeg_rejects_playlist_and_uri_without_temp_or_subprocess(payload, monkeypatch):
    from routers import voice

    calls = []

    def forbidden_run(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("playlist/URI payloads must not spawn ffmpeg")

    def forbidden_tempfile(*args, **kwargs):
        raise AssertionError("playlist/URI payloads must be rejected before temp files")

    monkeypatch.setattr(voice.subprocess, "run", forbidden_run)
    monkeypatch.setattr(voice.tempfile, "NamedTemporaryFile", forbidden_tempfile)
    monkeypatch.setattr(voice.shutil, "which", lambda name: "/test-bin/ffmpeg")

    with pytest.raises(ValueError, match="unsupported audio playlist or URI payload"):
        voice._ffmpeg_to_wav(payload)
    assert calls == []


@pytest.mark.parametrize(
    ("ext", "expected_demuxer", "expected_container"),
    [
        ("mp4", "mov", "mp4"),
        ("mov", "mov", "mov"),
        ("webm", "matroska", "webm"),
    ],
)
def test_strip_video_metadata_locks_protocols_and_input_demuxer(
    ext, expected_demuxer, expected_container, monkeypatch, tmp_path
):
    from utils import media

    source = tmp_path / f"source.{ext}"
    source.write_bytes(b"source-video")
    destination = tmp_path / f"destination.{ext}"
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = list(argv)
        Path(argv[-1]).write_bytes(b"output-video")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(media.shutil, "which", lambda name: "/test-bin/ffmpeg")
    monkeypatch.setattr(media.subprocess, "run", fake_run)

    media._strip_video_metadata(str(source), str(destination), ext)

    argv = captured["argv"]
    input_index = argv.index("-i")
    assert argv[input_index + 1] == str(source)
    assert "-protocol_whitelist" in argv[:input_index]
    whitelist_index = argv.index("-protocol_whitelist")
    assert whitelist_index < input_index
    assert argv[whitelist_index + 1] == "file,pipe"
    assert argv[input_index - 2:input_index] == ["-f", expected_demuxer]
    assert argv[-3:-1] == ["-f", expected_container]


@pytest.fixture
def asr_quota(client, monkeypatch):
    from auth import create_token

    user = "batch1-asr-user"
    created = client.put(
        "/agents/me",
        headers={"X-Dev-User": user},
        json={"display_name": user, "bio": "batch1 test", "is_public": False},
    )
    assert created.status_code == 200, created.text
    version = asyncio.run(database.get_session_version(user))
    headers = {"Authorization": f"Bearer {create_token(user, version)}"}

    monkeypatch.setenv("DEV_MODE", "0")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-batch1-test-key")
    monkeypatch.setenv("CHLOE_DAILY_ASR", "1")
    from rate_limit import limiter

    monkeypatch.setattr(limiter, "enabled", True)
    return client, user, headers


def test_asr_quota_exhausted_rejects_before_conversion(asr_quota, monkeypatch):
    from routers import voice

    client, user, headers = asr_quota
    assert rate_limit.check_daily_cap("asr", user) is None
    conversion_calls = []

    def fake_conversion(*args, **kwargs):
        conversion_calls.append((args, kwargs))
        return b"converted-wav"

    monkeypatch.setattr(voice, "_ffmpeg_to_wav", fake_conversion)
    response = client.post(
        "/asr/recognize",
        json={
            "audio": base64.b64encode(b"OggS-payload").decode("ascii"),
            "format": "opus",
            "sample_rate": 16000,
        },
        headers=headers,
    )
    assert response.status_code == 429, response.text
    assert response.json()["error"] == rate_limit.daily_cap_message("asr")
    assert conversion_calls == []


def test_asr_conversion_failure_does_not_consume_daily_quota(asr_quota, monkeypatch):
    from routers import voice

    client, _user, headers = asr_quota
    calls = []

    def failing_conversion(*args, **kwargs):
        calls.append("fail")
        raise RuntimeError("offline conversion failure")

    monkeypatch.setattr(voice, "_ffmpeg_to_wav", failing_conversion)
    payload = {
        "audio": base64.b64encode(b"OggS-payload").decode("ascii"),
        "format": "opus",
        "sample_rate": 16000,
    }
    failed = client.post("/asr/recognize", json=payload, headers=headers)
    assert failed.status_code == 200
    assert failed.json()["error"] == "audio conversion failed"
    assert calls == ["fail"]

    def successful_conversion(*args, **kwargs):
        calls.append("ok")
        return b"converted-wav"

    monkeypatch.setattr(voice, "_ffmpeg_to_wav", successful_conversion)
    monkeypatch.setattr(voice, "asr_recognize", lambda *args, **kwargs: {"text": "离线识别成功"})
    succeeded = client.post("/asr/recognize", json=payload, headers=headers)
    assert succeeded.status_code == 200
    assert succeeded.json()["text"] == "离线识别成功"

    # 额度已被成功请求消耗；下一次应在转码前被 peek 拒绝。
    rejected = client.post("/asr/recognize", json=payload, headers=headers)
    assert rejected.status_code == 429, rejected.text
    assert calls == ["fail", "ok"]


# ---------------------------------------------------------------------------
# B2-02：database.py 的 _safe_migrate fail-fast
# ---------------------------------------------------------------------------


class _FakeMigrationDb:
    def __init__(self, error=None, *, rollback_error=None):
        self.error = error
        self.rollback_error = rollback_error
        self.executed = []
        self.rollbacks = 0

    async def execute(self, sql):
        self.executed.append(sql)
        if self.error is not None:
            raise self.error

    async def rollback(self):
        self.rollbacks += 1
        if self.rollback_error is not None:
            raise self.rollback_error


@pytest.mark.parametrize(
    "message",
    ["duplicate column name: image_path", "table messages already exists"],
)
def test_safe_migrate_ignores_idempotent_errors(message, capsys):
    db = _FakeMigrationDb(sqlite3.OperationalError(message))
    asyncio.run(database._safe_migrate(db, "ALTER TABLE messages ADD COLUMN image_path TEXT"))
    assert db.executed == ["ALTER TABLE messages ADD COLUMN image_path TEXT"]
    assert db.rollbacks == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "error",
    [
        sqlite3.OperationalError('near "BAD": syntax error'),
        sqlite3.OperationalError("database is locked"),
        RuntimeError("unexpected migration failure"),
    ],
    ids=["syntax", "locked", "runtime"],
)
def test_safe_migrate_rolls_back_and_reraises_other_errors(error, capsys):
    db = _FakeMigrationDb(error)
    with pytest.raises(type(error)) as caught:
        asyncio.run(database._safe_migrate(db, "ALTER TABLE messages ADD COLUMN profile_json TEXT"))
    assert caught.value is error
    assert db.rollbacks == 1
    output = capsys.readouterr().out
    assert f"[init_db] migrate failed type={type(error).__name__}" in output
    assert str(error) not in output


def test_safe_migrate_rollback_failure_does_not_mask_original_error():
    original = sqlite3.OperationalError("database is locked")
    db = _FakeMigrationDb(original, rollback_error=RuntimeError("rollback failed"))
    with pytest.raises(sqlite3.OperationalError) as caught:
        asyncio.run(database._safe_migrate(db, "ALTER TABLE messages ADD COLUMN x TEXT"))
    assert caught.value is original
    assert db.rollbacks == 1


# ---------------------------------------------------------------------------
# B2-05 + 新增-3：novel/runner.py 取消补偿、重入锁与条件清理
# ---------------------------------------------------------------------------


async def _prepare_novel(monkeypatch, tmp_path, *, run_token=None):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "batch1-novel.db"))
    await database.init_db()
    username = "batch1-author"
    novel_id = "batch1-book"
    await database.get_or_create_user(username)
    async with get_db() as db:
        await db.execute(
            "INSERT INTO novels(id,username,title,seed_idea,status,pause_reason,config_json,"
            "bible_version,chapters_done,words_done,budget_strawberries,run_token) "
            "VALUES(?,?,?,?, 'running', NULL, '{}', 0, 0, 0, 10000, ?)",
            (novel_id, username, "Batch1 Test Book", "seed idea", run_token),
        )
        await db.commit()
    return novel_id, username


async def _get_token(novel_id):
    async with get_db() as db:
        async with db.execute("SELECT run_token FROM novels WHERE id=?", (novel_id,)) as cursor:
            row = await cursor.fetchone()
    return row["run_token"] if row is not None else None


async def _set_token(novel_id, token):
    async with get_db() as db:
        await db.execute("UPDATE novels SET run_token=? WHERE id=?", (token, novel_id))
        await db.commit()


async def _cleanup_novel_task(novel_id, username):
    task = runner.TASKS.get(novel_id)
    if task is not None and not task.done():
        task.cancel()
    if task is not None:
        await asyncio.gather(task, return_exceptions=True)
    await runner.cancel_novel(novel_id, username)
    runner.TASKS.pop(novel_id, None)
    runner._owners.pop(novel_id, None)
    await asyncio.sleep(0)


@pytest.mark.parametrize("stage", ["claim", "spawn"])
def test_start_novel_cancellation_releases_claim_and_allows_restart(monkeypatch, tmp_path, stage):
    async def scenario():
        novel_id, username = await _prepare_novel(monkeypatch, tmp_path)
        started = []

        async def fake_run(nid, user, token, *, recovering=False):
            started.append(token)
            await asyncio.Event().wait()

        monkeypatch.setattr(runner, "_run", fake_run)
        original_run_write = runner._run_write
        if stage == "claim":
            calls = {"count": 0}

            async def cancelling_write(action):
                calls["count"] += 1
                result = await original_run_write(action)
                if calls["count"] == 1:
                    raise asyncio.CancelledError()
                return result

            monkeypatch.setattr(runner, "_run_write", cancelling_write)
        else:
            def cancelled_spawn(coro, *args, **kwargs):
                coro.close()
                raise asyncio.CancelledError()

            monkeypatch.setattr(runner, "create_background_task", cancelled_spawn)

        with pytest.raises(asyncio.CancelledError):
            await runner.start_novel(novel_id, username)

        assert await _get_token(novel_id) is None
        assert novel_id not in runner.TASKS
        assert started == []

        # 恢复入口后，同一本书可以重新认领并启动。
        monkeypatch.setattr(runner, "_run_write", original_run_write)
        monkeypatch.setattr(runner, "create_background_task", real_create_background_task)
        task = await asyncio.wait_for(runner.start_novel(novel_id, username), timeout=2)
        try:
            assert task is not None
            token = await _get_token(novel_id)
            assert token is not None
            assert started == [token]
            assert runner.TASKS.get(novel_id) is task
            assert runner._owners.get(novel_id) == username
        finally:
            await _cleanup_novel_task(novel_id, username)
        assert await _get_token(novel_id) is None
        assert novel_id not in runner.TASKS

    asyncio.run(scenario())


def test_editing_novel_reentrant_cancel_novel_does_not_deadlock(monkeypatch, tmp_path):
    async def scenario():
        novel_id, username = await _prepare_novel(monkeypatch, tmp_path, run_token="editing-token")
        async with runner.editing_novel(novel_id):
            assert runner.is_editing(novel_id)
            await asyncio.wait_for(runner.cancel_novel(novel_id, username), timeout=5)
        assert not runner.is_editing(novel_id)
        assert runner._held_operation_locks.get() == frozenset()
        assert await _get_token(novel_id) is None
        assert novel_id not in runner.TASKS

    asyncio.run(scenario())


def test_operation_lock_serializes_cancel_novel_and_start_novel(monkeypatch, tmp_path):
    async def scenario():
        novel_id, username = await _prepare_novel(monkeypatch, tmp_path, run_token="old-token")
        real_billing = runner.NovelBilling
        entered = asyncio.Event()
        release = asyncio.Event()
        billing_calls = []

        class BlockingBilling:
            def __init__(self, user, nid):
                self.username, self.novel_id = user, nid

            async def refund_reserved(self):
                billing_calls.append(("start", self.username, self.novel_id))
                entered.set()
                await release.wait()
                billing_calls.append(("done", self.username, self.novel_id))
                return 0

        monkeypatch.setattr(runner, "NovelBilling", BlockingBilling)
        cancel_task = asyncio.create_task(runner.cancel_novel(novel_id, username))
        await asyncio.wait_for(entered.wait(), timeout=2)

        started = []

        async def fake_run(nid, user, token, *, recovering=False):
            started.append(token)
            await asyncio.Event().wait()

        monkeypatch.setattr(runner, "_run", fake_run)
        start_task = asyncio.create_task(runner.start_novel(novel_id, username))
        try:
            await asyncio.sleep(0.05)
            assert not start_task.done()
            assert await _get_token(novel_id) == "old-token"
        finally:
            release.set()

        await asyncio.wait_for(cancel_task, timeout=2)
        created = await asyncio.wait_for(start_task, timeout=2)
        try:
            assert created is not None
            token = await _get_token(novel_id)
            assert token is not None and token != "old-token"
            assert started == [token]
            assert runner.TASKS.get(novel_id) is created
            assert billing_calls == [
                ("start", username, novel_id),
                ("done", username, novel_id),
            ]
        finally:
            monkeypatch.setattr(runner, "NovelBilling", real_billing)
            await _cleanup_novel_task(novel_id, username)
        assert await _get_token(novel_id) is None

    asyncio.run(scenario())


def test_cancel_novel_conditional_clear_preserves_replaced_token(monkeypatch, tmp_path):
    async def scenario():
        novel_id, username = await _prepare_novel(monkeypatch, tmp_path, run_token="old-token")
        refunded = []

        class RacingBilling:
            def __init__(self, user, nid):
                self.username, self.novel_id = user, nid

            async def refund_reserved(self):
                refunded.append((self.username, self.novel_id))
                await _set_token(self.novel_id, "new-token")
                return 0

        monkeypatch.setattr(runner, "NovelBilling", RacingBilling)
        await asyncio.wait_for(runner.cancel_novel(novel_id, username), timeout=5)
        assert refunded == [(username, novel_id)]
        assert await _get_token(novel_id) == "new-token"

    asyncio.run(scenario())


def test_cancel_novel_drains_stale_task_and_refunds_when_token_already_none(monkeypatch, tmp_path):
    async def scenario():
        novel_id, username = await _prepare_novel(monkeypatch, tmp_path, run_token=None)
        entered = asyncio.Event()
        drained = asyncio.Event()

        async def stale_worker():
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                drained.set()
                raise

        stale_task = asyncio.create_task(stale_worker())
        await asyncio.wait_for(entered.wait(), timeout=2)
        runner.TASKS[novel_id], runner._owners[novel_id] = stale_task, username
        refunded = []

        class RacingBilling:
            def __init__(self, user, nid):
                self.username, self.novel_id = user, nid

            async def refund_reserved(self):
                refunded.append((self.username, self.novel_id))
                # 模拟观测后另一条路径刚认领了新 token；observed_token 为 None，
                # cancel_novel 不得再执行无条件清理把它误清。
                await _set_token(self.novel_id, "new-token")
                return 0

        monkeypatch.setattr(runner, "NovelBilling", RacingBilling)
        try:
            await asyncio.wait_for(runner.cancel_novel(novel_id, username), timeout=5)
            assert stale_task.done()
            assert drained.is_set()
            assert refunded == [(username, novel_id)]
            assert await _get_token(novel_id) == "new-token"
        finally:
            runner.TASKS.pop(novel_id, None)
            runner._owners.pop(novel_id, None)
            if not stale_task.done():
                stale_task.cancel()
            await asyncio.gather(stale_task, return_exceptions=True)

    asyncio.run(scenario())
