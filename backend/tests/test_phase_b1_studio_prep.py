# -*- coding: utf-8 -*-
"""Chloe / Chloe 抓手 B1（WO4-prep 短片工作室底座）离线验收测试。

全部离线：不读 .env*、不访问真实网络、不依赖仓库外文件；需要数据库的用例
一律 monkeypatch 到 tmp_path 下的临时 SQLite。
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import copy
from decimal import Decimal
from enum import Enum
import io
import json
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import types
from pathlib import Path

import httpx
from fastapi import HTTPException
from PIL import Image
import pytest

from studio import breakdown_plan, spend, storage, store, storyboard_store
from studio import brain_tasks, casting
from studio.brain_schema import schema_errors
from studio.director_kb import lint as kb_lint, stats as kb_stats
from studio.providers import image_seedream, tts_cosy
from studio.providers.media_errors import MediaCallError
from test_novel_p2_r1 import DRIVER


ROOT = Path(__file__).resolve().parents[2]


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _offline_network_guard(monkeypatch):
    """本文件不在 test_studio_* 命名空间内，自行拦住非回环网络与 DNS。"""
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def loopback(host):
        if isinstance(host, bytes):
            host = host.decode("ascii", errors="replace")
        return isinstance(host, str) and host.lower() in {"127.0.0.1", "::1", "localhost"}

    def guarded_connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not (
                isinstance(address, tuple) and address and loopback(address[0])):
            raise AssertionError("离线验收禁止真实网络连接")
        return original_connect(self, address)

    def guarded_connect_ex(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not (
                isinstance(address, tuple) and address and loopback(address[0])):
            raise AssertionError("离线验收禁止真实网络连接")
        return original_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        original = getattr(socket, name)

        def guarded(host, *args, _original=original, **kwargs):
            if not loopback(host):
                raise AssertionError("离线验收禁止真实 DNS 查询")
            return _original(host, *args, **kwargs)

        monkeypatch.setattr(socket, name, guarded)


@pytest.fixture
def temp_backend_db(tmp_path, monkeypatch):
    import database
    db_path = tmp_path / "b1.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    run(database.init_db())
    run(database.get_or_create_user("owner"))
    run(database.get_or_create_user("other"))
    return db_path


@pytest.fixture
def studio_api(client, monkeypatch, tmp_path):
    import database
    from auth import create_token
    monkeypatch.setenv("CHLOE_STUDIO", "1")
    monkeypatch.setenv("CHLOE_STUDIO_OWNERS", "owner,other")
    monkeypatch.setenv("CHLOE_STUDIO_REQUIRE_JWT", "1")
    monkeypatch.setenv("CHLOE_STUDIO_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("CHLOE_STUDIO_DAILY_CNY", "300")
    monkeypatch.setenv("CHLOE_STUDIO_MAX_QUOTE_CNY", "100")
    monkeypatch.setenv("CHLOE_STUDIO_BRAIN_MONTHLY_USD", "40")
    headers = {}
    for username in ("owner", "other", "outsider"):
        account = run(database.get_or_create_user(username))
        headers[username] = {
            "Authorization": f"Bearer {create_token(username, account['session_version'])}"}
    return client, headers, tmp_path, database.DB_PATH


def db_rows(db_path, query, params=()):
    with sqlite3.connect(db_path) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(query, params).fetchall()]


def png_bytes(mode="RGB", size=(256, 256), color="#405060", **save_options):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format="PNG", **save_options)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# T1：路由子包导出、新增路由与原有 75 条路由无遗漏
# ---------------------------------------------------------------------------

OLD_STUDIO_ROUTES = {
    ("GET", "/studio/access"),
    ("GET", "/studio/brain/providers"),
    ("PATCH", "/studio/projects/{pid}"),
    ("POST", "/studio/projects/{pid}/breakdown/quote"),
    ("POST", "/studio/projects/{pid}/breakdown/start"),
    ("POST", "/studio/projects/{pid}/breakdown/continue/quote"),
    ("POST", "/studio/projects/{pid}/breakdown/continue/start"),
    ("GET", "/studio/projects/{pid}/breakdown"),
    ("PATCH", "/studio/projects/{pid}/breakdown"),
    ("PATCH", "/studio/projects/{pid}/breakdown/synopsis"),
    ("POST", "/studio/breakdowns/{bid}/chunks/{cid}/retry/quote"),
    ("POST", "/studio/breakdowns/{bid}/chunks/{cid}/retry"),
    ("POST", "/studio/breakdowns/{bid}/cancel"),
    ("GET", "/studio/projects/{pid}/bible"),
    ("PATCH", "/studio/bible/{item_id}"),
    ("POST", "/studio/bible/merge"),
    ("POST", "/studio/bible"),
    ("DELETE", "/studio/bible/{item_id}"),
    ("GET", "/studio/projects/{pid}/episodes"),
    ("POST", "/studio/projects/{pid}/episodes/ops"),
    ("POST", "/studio/projects/{pid}/episodes/approve"),
    ("GET", "/studio/projects/{pid}/breakdown/export"),
    ("POST", "/studio/projects/{pid}/brain/quote"),
    ("POST", "/studio/projects/{pid}/brain/trial"),
    ("GET", "/studio/projects/{pid}/brain/groups/{group_id}"),
    ("GET", "/studio/kb/cards"),
    ("GET", "/studio/kb/cards/{card_id}"),
    ("GET", "/studio/kb/exemplars"),
    ("PATCH", "/studio/kb/exemplars/{exemplar_id}"),
    ("GET", "/studio/kb/stats"),
    ("POST", "/studio/projects/{pid}/kb/trial/quote"),
    ("POST", "/studio/projects/{pid}/kb/trial/start"),
    ("GET", "/studio/projects/{pid}/kb/trials/{trial_id}"),
    ("GET", "/studio/projects/{pid}/review-provider"),
    ("PATCH", "/studio/projects/{pid}/review-provider"),
    ("GET", "/studio/sources/novels"),
    ("GET", "/studio/sources/novels/search"),
    ("GET", "/studio/sources/exchanges"),
    ("POST", "/studio/projects/from-novel"),
    ("POST", "/studio/projects/from-text"),
    ("POST", "/studio/projects/from-exchange"),
    ("GET", "/studio/projects/{pid}/source"),
    ("POST", "/studio/projects/{pid}/source/sync"),
    ("POST", "/studio/projects"),
    ("GET", "/studio/projects"),
    ("GET", "/studio/projects/{pid}"),
    ("GET", "/studio/projects/{pid}/assets"),
    ("GET", "/studio/notices"),
    ("POST", "/studio/projects/{pid}/assets"),
    ("POST", "/studio/projects/{pid}/clips/quote"),
    ("POST", "/studio/quotes/{qid}/confirm"),
    ("GET", "/studio/projects/{pid}/jobs"),
    ("GET", "/studio/jobs/{jid}"),
    ("POST", "/studio/jobs/{jid}/cancel"),
    ("POST", "/studio/jobs/{jid}/recheck"),
    ("POST", "/studio/jobs/{jid}/link-task"),
    ("POST", "/studio/jobs/{jid}/release"),
    ("GET", "/studio/assets/{aid}/file"),
    ("GET", "/studio/projects/{pid}/casting"),
    ("PUT", "/studio/projects/{pid}/casting/setup"),
    ("POST", "/studio/projects/{pid}/casting/style/quote"),
    ("POST", "/studio/projects/{pid}/casting/style/start"),
    ("PUT", "/studio/projects/{pid}/casting/style"),
    ("POST", "/studio/projects/{pid}/casting/looks/quote"),
    ("POST", "/studio/projects/{pid}/casting/looks/start"),
    ("PATCH", "/studio/casting/items/{item_id}"),
    ("POST", "/studio/casting/items/{item_id}/approve"),
    ("POST", "/studio/casting/items/{item_id}/skip"),
    ("POST", "/studio/casting/items/{item_id}/reopen"),
    ("POST", "/studio/casting/items/{item_id}/voice/approve"),
    ("POST", "/studio/casting/assets/{asset_id}/archive"),
    ("POST", "/studio/projects/{pid}/casting/sheets/quote"),
    ("POST", "/studio/projects/{pid}/casting/sheets/start"),
    ("POST", "/studio/projects/{pid}/casting/voices/audition"),
    ("GET", "/studio/casting/voice-catalog"),
}

NEW_STUDIO_ROUTES = {
    ("DELETE", "/studio/projects/{pid}"),
    ("GET", "/studio/projects/{pid}/episodes/{episode_no}/g1"),
    ("GET", "/studio/projects/{pid}/casting/episodes-readiness"),
}


def test_t1_studio_router_package_exports_and_complete_route_set():
    from routers import studio as studio_router

    assert hasattr(studio_router, "router")
    for name in ("_public_asset", "_public_job", "_guarded"):
        assert hasattr(studio_router, name), name
        assert callable(getattr(studio_router, name))
    assert studio_router._public_asset({"id": "a", "rel_path": "x/y.png"}) == {"id": "a"}
    assert studio_router._public_job(
        {"id": "j", "result_url": "https://secret", "run_token": "tok"}) == {"id": "j"}

    mounted = {
        (method, route.path)
        for route in studio_router.router.routes
        for method in route.methods
    }
    assert len(OLD_STUDIO_ROUTES) == 75
    assert OLD_STUDIO_ROUTES <= mounted, OLD_STUDIO_ROUTES - mounted
    assert NEW_STUDIO_ROUTES <= mounted
    from routers.studio import breakdown as _b1_breakdown, casting as _b1_casting, clips as _b1_clips, kb as _b1_kb, projects as _b1_projects

    b1_mounted = {
        (method, route.path if route.path.startswith("/studio") else f"/studio{route.path}")
        for module in (_b1_projects, _b1_breakdown, _b1_casting, _b1_kb, _b1_clips)
        for route in module.router.routes
        for method in route.methods
    }
    assert b1_mounted == OLD_STUDIO_ROUTES | NEW_STUDIO_ROUTES
    assert len(mounted) >= 78

    import main
    app_routes = {
        (method, route.path)
        for route in main.app.routes
        for method in (getattr(route, "methods", None) or set())
    }
    assert mounted <= app_routes


# ---------------------------------------------------------------------------
# T2：三张新表/索引、studio_jobs 48 列、storyboard_store 全 CRUD、删号级联
# ---------------------------------------------------------------------------

EXPECTED_NEW_TABLES = {"studio_storyboards", "studio_shots", "studio_renders"}
EXPECTED_NEW_INDEXES = {
    "idx_studio_storyboards_project",
    "idx_studio_shots_storyboard",
    "idx_studio_shots_project",
    "idx_studio_renders_storyboard",
    "idx_studio_renders_project",
}


def _assert_new_schema(db_path):
    with sqlite3.connect(db_path) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        indexes = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
        job_columns = connection.execute("PRAGMA table_info(studio_jobs)").fetchall()
    assert EXPECTED_NEW_TABLES <= tables
    assert EXPECTED_NEW_INDEXES <= indexes
    assert len(job_columns) == 48


def test_t2_ddl_and_init_db_create_new_tables_indexes_and_keep_48_job_columns(
        tmp_path, temp_backend_db):
    ddl_db = tmp_path / "ddl-only.db"
    with sqlite3.connect(ddl_db) as connection:
        for statement in store.STUDIO_TABLES_DDL:
            connection.execute(statement)
        connection.commit()
    _assert_new_schema(ddl_db)
    _assert_new_schema(str(temp_backend_db))


def test_t2_storyboard_store_crud_json_decoding_and_cross_user_isolation(temp_backend_db):
    async def scenario():
        async def expect_404(awaitable):
            with pytest.raises(HTTPException) as caught:
                await awaitable
            assert caught.value.status_code == 404

        project = await store.create_project("owner", "分镜项目", "16:9")
        other_project = await store.create_project("other", "他人项目", "16:9")

        storyboard = await storyboard_store.upsert_storyboard(
            project["id"], "owner", breakdown_id="bd-1", episode_id="ep-1", episode_no=1,
            tags={"mood": "雨"}, lint=[{"rule_id": "x", "level": "info"}],
            review={"verdict": "ok"}, brain_job_id="job-1")
        assert storyboard["revision"] == 1
        assert storyboard["aspect"] == "16:9"
        assert storyboard["status"] == "draft"
        assert storyboard["tags"] == {"mood": "雨"}
        assert storyboard["lint"] == [{"rule_id": "x", "level": "info"}]
        assert storyboard["review"] == {"verdict": "ok"}
        assert json.loads(storyboard["tags_json"]) == {"mood": "雨"}

        updated = await storyboard_store.upsert_storyboard(
            project["id"], "owner", breakdown_id="bd-1", episode_id="ep-1", episode_no=1,
            template_id="tpl-1", deviations="压缩一镜", status="ready", tags={"mood": "晴"})
        assert updated["id"] == storyboard["id"]
        assert updated["revision"] == 2
        assert updated["template_id"] == "tpl-1"
        assert updated["deviations"] == "压缩一镜"
        assert updated["status"] == "ready"
        assert updated["tags"] == {"mood": "晴"}
        # 未提供的字段在更新时保持原值。
        assert updated["lint"] == [{"rule_id": "x", "level": "info"}]
        assert updated["review"] == {"verdict": "ok"}
        assert updated["brain_job_id"] == "job-1"

        assert await storyboard_store.get_storyboard(storyboard["id"], "owner") == updated
        assert await storyboard_store.get_storyboard_by_episode(
            project["id"], "owner", "bd-1", 1) == updated

        second = await storyboard_store.upsert_storyboard(
            project["id"], "owner", breakdown_id="bd-1", episode_id="ep-2", episode_no=2)
        listed = await storyboard_store.list_storyboards(project["id"], "owner")
        assert [item["episode_no"] for item in listed] == [1, 2]
        assert await storyboard_store.list_storyboards(
            project["id"], "owner", breakdown_id="bd-1") == listed
        assert await storyboard_store.list_storyboards(project["id"], "owner", breakdown_id="other") == []
        with pytest.raises(HTTPException) as bad_filter:
            await storyboard_store.list_storyboards(project["id"], "owner", breakdown_id="")
        assert bad_filter.value.status_code == 422

        shots = await storyboard_store.replace_shots(storyboard["id"], "owner", [
            {
                "no": 1, "beat": "开门", "shot_size": "远景", "camera": "固定机位",
                "edit_duration_s": 2.5, "gen_duration_s": 4,
                "asset_ids": ["a1", "a2"],
                "dialogue_lines": [{
                    "speaker": "阿甲", "speaker_item_id": None, "text": "你好",
                    "role": "dialogue", "direction": "轻声"}],
                "sensitive": ["structure"], "basis": ["card-1"],
            },
            {"shot_no": 2, "beat": "关门", "edit_duration_s": 3.0, "gen_duration_s": 5},
        ])
        assert [shot["shot_no"] for shot in shots] == [1, 2]
        first = shots[0]
        assert first["asset_ids"] == ["a1", "a2"]
        assert json.loads(first["asset_ids_json"]) == ["a1", "a2"]
        assert first["dialogue_lines"][0]["speaker"] == "阿甲"
        assert json.loads(first["dialogue_lines_json"]) == first["dialogue_lines"]
        assert first["sensitive"] == ["structure"]
        assert first["basis"] == ["card-1"]
        assert await storyboard_store.list_shots(storyboard["id"], "owner") == shots
        assert await storyboard_store.get_shot(first["id"], "owner") == first

        modified = await storyboard_store.update_shot(
            first["id"], "owner", beat="改", status="keyframe_ready",
            asset_ids=["a3"],
            dialogue_lines=[{
                "speaker": "阿甲", "speaker_item_id": "item-1", "text": "改词",
                "role": "dialogue", "direction": ""}],
            keyframe_asset_id="kf-asset")
        assert modified["beat"] == "改"
        assert modified["status"] == "keyframe_ready"
        assert modified["asset_ids"] == ["a3"]
        assert modified["dialogue_lines"][0]["text"] == "改词"
        assert modified["keyframe_asset_id"] == "kf-asset"
        assert modified["shot_no"] == 1 and modified["storyboard_id"] == storyboard["id"]
        with pytest.raises(HTTPException) as protected_shot:
            await storyboard_store.update_shot(first["id"], "owner", shot_no=9)
        assert protected_shot.value.status_code == 422

        # replace_shots 是整组替换。
        replaced = await storyboard_store.replace_shots(storyboard["id"], "owner", [
            {"shot_no": 3, "beat": "唯一镜头", "edit_duration_s": 4.0, "gen_duration_s": 6},
        ])
        assert [shot["shot_no"] for shot in replaced] == [3]
        assert len(await storyboard_store.list_shots(storyboard["id"], "owner")) == 1
        with pytest.raises(HTTPException) as missing_shot:
            await storyboard_store.get_shot(first["id"], "owner")
        assert missing_shot.value.status_code == 404

        render = await storyboard_store.create_render(
            storyboard["id"], "owner", status="queued", bgm_source="song",
            bgm_ref_id="song-1", bgm_volume=0.25, params={"fade": 0.2})
        assert render["episode_no"] == 1
        assert render["status"] == "queued"
        assert render["bgm_source"] == "song" and render["bgm_ref_id"] == "song-1"
        assert render["params"] == {"fade": 0.2}
        assert render["finished_at"] is None
        assert await storyboard_store.get_render(render["id"], "owner") == render
        assert await storyboard_store.list_renders(storyboard["id"], "owner") == [render]
        assert await storyboard_store.list_renders(
            storyboard["id"], "owner", status="queued") == [render]
        assert await storyboard_store.list_renders(
            storyboard["id"], "owner", status="succeeded") == []

        running = await storyboard_store.update_render_status(
            render["id"], "owner", status="running")
        assert running["status"] == "running" and running["finished_at"] is None
        finished = await storyboard_store.update_render_status(
            render["id"], "owner", status="succeeded", duration_s=12.5,
            params={"fade": 0.5})
        assert finished["status"] == "succeeded"
        assert finished["finished_at"] is not None
        assert finished["duration_s"] == 12.5
        assert finished["params"] == {"fade": 0.5}

        # 跨用户与跨项目：所有入口一律 404。
        await expect_404(storyboard_store.upsert_storyboard(
            project["id"], "other", breakdown_id="bd-x", episode_id="ep-x", episode_no=1))
        await expect_404(storyboard_store.upsert_storyboard(
            other_project["id"], "owner", breakdown_id="bd-x", episode_id="ep-x", episode_no=1))
        await expect_404(storyboard_store.get_storyboard(storyboard["id"], "other"))
        await expect_404(storyboard_store.get_storyboard_by_episode(
            project["id"], "other", "bd-1", 1))
        await expect_404(storyboard_store.list_storyboards(project["id"], "other"))
        await expect_404(storyboard_store.replace_shots(storyboard["id"], "other", []))
        await expect_404(storyboard_store.list_shots(storyboard["id"], "other"))
        await expect_404(storyboard_store.get_shot(replaced[0]["id"], "other"))
        await expect_404(storyboard_store.update_shot(
            replaced[0]["id"], "other", beat="不该成功"))
        await expect_404(storyboard_store.create_render(storyboard["id"], "other"))
        await expect_404(storyboard_store.get_render(render["id"], "other"))
        await expect_404(storyboard_store.list_renders(storyboard["id"], "other"))
        await expect_404(storyboard_store.update_render_status(
            render["id"], "other", status="failed"))
        # 跨项目同 owner 不可读写他人项目/分镜。
        await expect_404(storyboard_store.get_storyboard(second["id"], "owner2"))
        assert second["owner"] == "owner"

    run(scenario())


def test_t2_delete_account_data_cascades_new_tables_with_foreign_keys_on(
        temp_backend_db, monkeypatch):
    import database
    from utils import db_txn

    async def seed():
        project = await store.create_project("owner", "删号项目", "16:9")
        storyboard = await storyboard_store.upsert_storyboard(
            project["id"], "owner", breakdown_id="bd-del", episode_id="ep-del", episode_no=1)
        await storyboard_store.replace_shots(storyboard["id"], "owner", [
            {"no": 1, "beat": "镜头", "edit_duration_s": 2.0, "gen_duration_s": 4},
        ])
        await storyboard_store.create_render(storyboard["id"], "owner")
        other_project = await store.create_project("other", "保留项目", "9:16")
        other_storyboard = await storyboard_store.upsert_storyboard(
            other_project["id"], "other", breakdown_id="bd-other",
            episode_id="ep-other", episode_no=1)
        await storyboard_store.replace_shots(other_storyboard["id"], "other", [
            {"no": 1, "edit_duration_s": 2.0, "gen_duration_s": 4},
        ])
        await storyboard_store.create_render(other_storyboard["id"], "other")
        return project, other_project

    project, other_project = run(seed())
    original_connect = db_txn.connect

    @contextlib.asynccontextmanager
    async def fk_on_connect(*args, **kwargs):
        async with original_connect(*args, **kwargs) as db:
            # 必须在 BEGIN IMMEDIATE 之前打开，否则 SQLite 会忽略该 PRAGMA。
            await db.execute("PRAGMA foreign_keys=ON")
            async with db.execute("PRAGMA foreign_keys") as cursor:
                value = (await cursor.fetchone())[0]
            assert value == 1
            yield db

    monkeypatch.setattr(db_txn, "connect", fk_on_connect)
    summary = run(database.delete_account_data("owner"))
    assert summary["deleted"] is True
    assert f"studio:{project['id']}" in summary["upload_paths"]

    db_path = str(temp_backend_db)
    for table in ("studio_projects", "studio_storyboards", "studio_shots", "studio_renders"):
        assert db_rows(db_path, f"SELECT id FROM {table} WHERE owner=?", ("owner",)) == []
    assert db_rows(db_path, "SELECT id FROM users WHERE username=?", ("owner",)) == []
    assert len(db_rows(db_path, "SELECT id FROM studio_storyboards WHERE owner=?",
                       ("other",))) == 1
    assert len(db_rows(db_path, "SELECT id FROM studio_shots WHERE owner=?",
                       ("other",))) == 1
    assert len(db_rows(db_path, "SELECT id FROM studio_renders WHERE owner=?",
                       ("other",))) == 1
    assert db_rows(db_path, "SELECT id FROM studio_projects WHERE id=?",
                   (other_project["id"],)) != []
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


# ---------------------------------------------------------------------------
# T3：Seedream 5.5 默认模型、模型优先级、画幅尺寸、PNG 去透明、聊天生图未变
# ---------------------------------------------------------------------------

def test_t3_seedream_model_priority_size_validation_and_keyframe_aspect(monkeypatch):
    assert image_seedream.DEFAULT_MODEL == "doubao-seedream-5-5-261028"
    assert image_seedream.ASPECT_SIZES == {"16:9": "2560x1440", "9:16": "1440x2560"}
    assert image_seedream.size_for_aspect("16:9") == "2560x1440"
    assert image_seedream.size_for_aspect("9:16") == "1440x2560"
    for aspect in ("1:1", "4:3", "", None, 16):
        with pytest.raises(MediaCallError) as caught:
            image_seedream.size_for_aspect(aspect)
        assert caught.value.status == "failed"
        assert caught.value.code == "invalid_size"

    monkeypatch.setenv("ARK_API_KEY", "offline-ark-key")
    monkeypatch.delenv("CHLOE_STUDIO_SEEDREAM_MODEL", raising=False)
    monkeypatch.delenv("SEEDREAM_IMAGE_MODEL", raising=False)

    sheet_png = png_bytes("RGB", (2560, 1440))
    payload = {"data": [{"b64_json": base64.b64encode(sheet_png).decode("ascii")}]}
    seen = []

    def handler(request):
        seen.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)

    default_result = run(image_seedream.generate_sheet(
        "默认模型", size="2560x1440", reference_images=[], transport=transport))
    assert seen[-1]["model"] == image_seedream.DEFAULT_MODEL
    assert default_result.model == image_seedream.DEFAULT_MODEL

    monkeypatch.setenv("SEEDREAM_IMAGE_MODEL", "legacy-image-model")
    run(image_seedream.generate_sheet(
        "聊天模型环境", size="2560x1440", reference_images=[], transport=transport))
    assert seen[-1]["model"] == "legacy-image-model"

    monkeypatch.setenv("CHLOE_STUDIO_SEEDREAM_MODEL", "studio-seedream-model")
    run(image_seedream.generate_sheet(
        "工作室环境", size="2560x1440", reference_images=[], transport=transport))
    assert seen[-1]["model"] == "studio-seedream-model"

    run(image_seedream.generate_sheet(
        "显式参数", size="2560x1440", reference_images=[], model="explicit-model",
        transport=transport))
    assert seen[-1]["model"] == "explicit-model"

    monkeypatch.setenv("CHLOE_STUDIO_SEEDREAM_MODEL", "   ")
    run(image_seedream.generate_sheet(
        "空白工作室环境回退", size="2560x1440", reference_images=[], transport=transport))
    assert seen[-1]["model"] == "legacy-image-model"

    with pytest.raises(MediaCallError) as bad_size:
        image_seedream._parse_size("5120x2880")
    assert bad_size.value.status == "failed" and bad_size.value.code == "invalid_size"
    calls = []

    def forbid(request):
        calls.append(request)
        raise AssertionError("非法尺寸不应发请求")

    with pytest.raises(MediaCallError) as no_request:
        run(image_seedream.generate_sheet(
            "超大尺寸", size="5120x2880", reference_images=[],
            transport=httpx.MockTransport(forbid)))
    assert no_request.value.status == "failed"
    assert no_request.value.code == "invalid_size"
    assert calls == []

    keyframe_png = png_bytes("RGB", (1440, 2560))
    keyframe_payload = {"data": [{"b64_json": base64.b64encode(keyframe_png).decode("ascii")}]}
    keyframe_bodies = []

    def keyframe_handler(request):
        keyframe_bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json=keyframe_payload)

    result = run(image_seedream.generate_keyframe(
        "9:16 关键帧", aspect="9:16", reference_images=[],
        transport=httpx.MockTransport(keyframe_handler)))
    assert keyframe_bodies[0]["size"] == "1440x2560"
    assert keyframe_bodies[0]["model"] == "legacy-image-model"
    assert (result.width, result.height) == (1440, 2560)
    assert len(keyframe_bodies) == 1


def test_t3_png_transparency_removed_rgb_preserved_and_validates_wan(
        tmp_path, monkeypatch):
    monkeypatch.setenv("CHLOE_STUDIO_DIR", str(tmp_path / "studio"))

    rgb = png_bytes("RGB", (256, 256), "#405060")
    decoded_rgb = image_seedream._decode_png(
        {"data": [{"b64_json": base64.b64encode(rgb).decode("ascii")}]}, 256, 256)
    assert decoded_rgb == rgb

    rgba = png_bytes("RGBA", (256, 256), (200, 30, 30, 120))
    decoded_rgba = image_seedream._decode_png(
        {"data": [{"b64_json": base64.b64encode(rgba).decode("ascii")}]}, 256, 256)
    assert decoded_rgba != rgba
    rgba_meta = storage.inspect_image(decoded_rgba)
    assert rgba_meta["meta"]["has_alpha"] is False
    with Image.open(io.BytesIO(decoded_rgba)) as image:
        assert image.mode == "RGB"
        assert image.size == (256, 256)

    palette = Image.new("P", (256, 256), 0)
    palette.putpalette([255, 0, 0, 0, 255, 0] + [0, 0, 0] * 254)
    paletted_buffer = io.BytesIO()
    palette.save(paletted_buffer, format="PNG", transparency=0)
    paletted_transparent = paletted_buffer.getvalue()
    with Image.open(io.BytesIO(paletted_transparent)) as image:
        assert "transparency" in image.info  # 夹具确实是含透明色板的 P 模式 PNG。
    decoded_paletted = image_seedream._decode_png(
        {"data": [{"b64_json": base64.b64encode(paletted_transparent).decode("ascii")}]}, 256, 256)
    assert decoded_paletted != paletted_transparent
    assert storage.inspect_image(decoded_paletted)["meta"]["has_alpha"] is False
    with Image.open(io.BytesIO(decoded_paletted)) as image:
        assert image.mode == "RGB"

    for data in (decoded_rgba, decoded_paletted):
        metadata = storage.inspect_image(data)
        saved = storage.save_image("b1proj", data, metadata)
        storage.validate_wan_image({"rel_path": saved["rel_path"]})
    # 对照：未去透明的 RGBA 仍会被万相首帧校验拒绝。
    original_rgba_meta = storage.inspect_image(rgba)
    saved_original = storage.save_image("b1proj", rgba, original_rgba_meta)
    with pytest.raises(HTTPException) as rejected:
        storage.validate_wan_image({"rel_path": saved_original["rel_path"]})
    assert rejected.value.status_code == 422


def test_t3_chat_image_generation_seedream_default_unchanged():
    from tools import image_generation

    assert image_generation.DEFAULT_IMAGE_MODEL == "qwen-image-3.0"
    seedream = image_generation._IMAGE_MODELS["seedream-5.0-flash"]
    assert seedream.default_model == "doubao-seedream-5-0-flash-260915"
    assert not seedream.default_model.startswith("doubao-seedream-5-5")
    source = (ROOT / "backend/tools/image_generation.py").read_text(encoding="utf-8")
    assert "doubao-seedream-5-5" not in source
    assert "doubao-seedream-5-0-flash-260915" in source


# ---------------------------------------------------------------------------
# T4：tts_cosy 并发不再串行 + 成功/异常路径恢复全局 dashscope.api_key
# ---------------------------------------------------------------------------

class _FakeAudioFormat(str, Enum):
    WAV_48000HZ_MONO_16BIT = "WAV_48000HZ_MONO_16BIT"


def _install_fake_dashscope(monkeypatch, initial_key):
    dashscope = types.ModuleType("dashscope")
    audio = types.ModuleType("dashscope.audio")
    tts = types.ModuleType("dashscope.audio.tts_v2")
    tts.AudioFormat = _FakeAudioFormat
    audio.tts_v2 = tts
    dashscope.audio = audio
    dashscope.api_key = initial_key
    monkeypatch.setitem(sys.modules, "dashscope", dashscope)
    monkeypatch.setitem(sys.modules, "dashscope.audio", audio)
    monkeypatch.setitem(sys.modules, "dashscope.audio.tts_v2", tts)
    return dashscope


def test_t4_tts_cosy_concurrent_call_barrier_and_key_restore(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-dashscope-key")
    sentinel = "sentinel-before-concurrency"
    dashscope = _install_fake_dashscope(monkeypatch, sentinel)

    barrier = threading.Barrier(2, timeout=2.0)
    constructed_keys = []
    synthesizers = []

    class ConcurrentFactory:
        def __call__(self, **params):
            constructed_keys.append(dashscope.api_key)
            callback = params["callback"]

            class FakeSynthesizer:
                def __init__(self):
                    self.closed = False

                def call(self, text, timeout_millis=None):
                    # 若 call() 被模块级锁串行化，第二个线程永远到不了这里，会超时破障。
                    barrier.wait()
                    callback.on_data(("audio:" + text).encode("utf-8"))
                    callback.on_complete()

                def close(self):
                    self.closed = True

            synthesizer = FakeSynthesizer()
            synthesizers.append(synthesizer)
            return synthesizer

    factory = ConcurrentFactory()

    async def concurrently():
        return await asyncio.gather(
            tts_cosy.synthesize_cosy(
                "甲", voice="longxiaocheng_v2", rate=1.0, pitch=1.0,
                synthesizer_factory=factory),
            tts_cosy.synthesize_cosy(
                "乙", voice="longxiaocheng_v2", rate=1.0, pitch=1.0,
                synthesizer_factory=factory),
        )

    results = run(concurrently())
    assert [result.audio for result in results] == [b"audio:\xe7\x94\xb2", b"audio:\xe4\xb9\x99"]
    assert constructed_keys == ["offline-dashscope-key", "offline-dashscope-key"]
    assert dashscope.api_key == sentinel
    assert len(synthesizers) == 2 and all(item.closed for item in synthesizers)
    assert tts_cosy._API_KEY_LOCK.acquire(timeout=0.5)
    tts_cosy._API_KEY_LOCK.release()

    # 异常路径：call() 抛错时仍恢复全局 key，并按 MediaCallError 传播。
    class ProviderRejected(Exception):
        status_code = 429

    failed_synthesizers = []

    class FailingFactory:
        def __call__(self, **params):
            assert dashscope.api_key == "offline-dashscope-key"

            class FailingSynthesizer:
                def __init__(self):
                    self.closed = False

                def call(self, text, timeout_millis=None):
                    raise ProviderRejected("upstream rejected")

                def close(self):
                    self.closed = True

            synthesizer = FailingSynthesizer()
            failed_synthesizers.append(synthesizer)
            return synthesizer

    with pytest.raises(MediaCallError) as caught:
        run(tts_cosy.synthesize_cosy(
            "失败", voice="longxiaocheng_v2", rate=1.0, pitch=1.0,
            synthesizer_factory=FailingFactory()))
    assert caught.value.status == "rejected"
    assert isinstance(caught.value, MediaCallError)
    assert dashscope.api_key == sentinel
    assert len(failed_synthesizers) == 1 and failed_synthesizers[0].closed is True
    assert tts_cosy._API_KEY_LOCK.acquire(timeout=0.5)
    tts_cosy._API_KEY_LOCK.release()


# ---------------------------------------------------------------------------
# T5：SHOT_PLAN/EPISODE 分镜 schema、硬约束、normalize_shot、lint 与 stats
# ---------------------------------------------------------------------------

def _old_shot():
    return {
        "no": 1, "beat": "推门", "shot_size": "远景", "angle": "平视",
        "camera": "固定机位", "action": "推门", "first_frame_prompt": "旧院门口",
        "video_prompt": "她推开门", "dialogue": "有人吗", "sound_intent": "风声",
        "duration_s": 4.5, "sensitive": [], "basis": [],
    }


def _new_shot(**overrides):
    shot = {
        "no": 1, "beat": "推门", "shot_size": "远景", "angle": "平视",
        "camera": "固定机位", "action": "推门", "first_frame_prompt": "旧院门口",
        "video_prompt": "她推开门", "dialogue": "有人吗",
        "dialogue_lines": [{
            "speaker": "阿甲", "speaker_item_id": "item-a", "text": "有人吗",
            "role": "dialogue", "direction": ""}],
        "sound_intent": "风声", "edit_duration_s": 2.5, "gen_duration_s": 5,
        "asset_ids": ["item-a"], "sensitive": [], "basis": ["card-1"],
    }
    shot.update(overrides)
    return shot


def test_t5_shot_plan_schemas_hard_errors_and_normalize():
    old_output = {"template_id": None, "deviations": "", "shots": [_old_shot()]}
    assert schema_errors(old_output, brain_tasks.SHOT_PLAN_SCHEMA) == []
    assert schema_errors(old_output, brain_tasks.EPISODE_SHOT_PLAN_SCHEMA)
    assert brain_tasks.TASKS["episode_shot_plan"].schema is brain_tasks.EPISODE_SHOT_PLAN_SCHEMA
    assert brain_tasks.TASKS["episode_shot_plan"].max_tokens == 12000

    valid_output = {"template_id": None, "deviations": "", "shots": [_new_shot()]}
    assert schema_errors(valid_output, brain_tasks.EPISODE_SHOT_PLAN_SCHEMA) == []
    for missing in ("no", "beat", "shot_size", "angle", "camera", "action",
                    "first_frame_prompt", "video_prompt", "dialogue", "dialogue_lines",
                    "sound_intent", "edit_duration_s", "gen_duration_s", "asset_ids",
                    "sensitive", "basis"):
        broken = copy.deepcopy(valid_output)
        broken["shots"][0].pop(missing)
        assert schema_errors(broken, brain_tasks.EPISODE_SHOT_PLAN_SCHEMA), missing

    inputs = {"available_asset_ids": ["item-a", "item-b"], "kb_text": "知识库素材"}
    assert brain_tasks.task_hard_errors("episode_shot_plan", valid_output, inputs) == []
    assert brain_tasks.task_hard_errors(
        "episode_shot_plan", valid_output, {"available_asset_ids": ["item-a", "item-b"]}) == []

    disordered = {"template_id": None, "deviations": "",
                  "shots": [_new_shot(no=2), _new_shot(no=1)]}
    errors = brain_tasks.task_hard_errors("episode_shot_plan", disordered, inputs)
    assert any("$.shots[0].no" in error for error in errors)
    assert any("$.shots[1].no" in error for error in errors)

    short_gen = {"template_id": None, "deviations": "",
                 "shots": [_new_shot(edit_duration_s=6, gen_duration_s=4)]}
    errors = brain_tasks.task_hard_errors("episode_shot_plan", short_gen, inputs)
    assert any("gen_duration_s 必须大于等于 edit_duration_s" in error for error in errors)

    bad_assets = {"template_id": None, "deviations": "",
                  "shots": [_new_shot(asset_ids=["unknown-asset"])]}
    errors = brain_tasks.task_hard_errors("episode_shot_plan", bad_assets, inputs)
    assert any("$.shots[0].asset_ids[0]" in error for error in errors)

    bad_speaker = {"template_id": None, "deviations": "", "shots": [_new_shot(
        dialogue_lines=[{
            "speaker": "阿甲", "speaker_item_id": "unknown-item", "text": "你好",
            "role": "dialogue", "direction": ""}])]}
    errors = brain_tasks.task_hard_errors("episode_shot_plan", bad_speaker, inputs)
    assert any("$.shots[0].dialogue_lines[0].speaker_item_id" in error for error in errors)

    missing_basis = {"template_id": None, "deviations": "", "shots": [_new_shot(basis=[])]}
    errors = brain_tasks.task_hard_errors("episode_shot_plan", missing_basis, inputs)
    assert any("$.shots[0].basis" in error for error in errors)

    # normalize_shot：旧结构 duration_s -> edit/gen，并合成 dialogue_lines。
    legacy = {"no": 1, "duration_s": 3.2, "dialogue": "  你好  "}
    normalized_legacy = brain_tasks.normalize_shot(legacy)
    assert normalized_legacy["edit_duration_s"] == 3.2
    assert normalized_legacy["gen_duration_s"] == 4
    assert normalized_legacy["asset_ids"] == []
    assert normalized_legacy["dialogue_lines"] == [{
        "speaker": "", "speaker_item_id": None, "text": "你好",
        "role": "dialogue", "direction": "",
    }]
    assert "edit_duration_s" not in legacy and "dialogue_lines" not in legacy
    empty_dialogue = brain_tasks.normalize_shot({"no": 2, "duration_s": 5.2, "dialogue": "   "})
    assert empty_dialogue["edit_duration_s"] == 5.2
    assert empty_dialogue["gen_duration_s"] == 6
    assert empty_dialogue["dialogue_lines"] == []

    modern_input = _new_shot(duration_s=99)
    modern_snapshot = copy.deepcopy(modern_input)
    normalized_modern = brain_tasks.normalize_shot(modern_input)
    assert normalized_modern["edit_duration_s"] == 2.5
    assert normalized_modern["gen_duration_s"] == 5
    assert normalized_modern["asset_ids"] == ["item-a"]
    assert normalized_modern["dialogue_lines"] == modern_input["dialogue_lines"]
    assert modern_input == modern_snapshot


def test_t5_lint_shot_duration_rules(monkeypatch):
    monkeypatch.setattr(kb_lint, "_model_cards", lambda: ())
    monkeypatch.setattr(kb_lint, "_negative_cards", lambda: ())
    tags = {
        "scene_type": "dialogue", "position": "body", "pace": "mid",
        "emotion": "克制", "cast_count": 2, "realism": "photoreal",
        "setting": "interior", "sensitive": [],
    }
    base = {
        "no": 1, "shot_size": "远景", "camera": "固定机位",
        "first_frame_prompt": "空镜", "video_prompt": "空镜", "action": "推门",
        "sensitive": [],
    }

    def findings(shot):
        return {item["rule_id"]: item for item in kb_lint.lint_shots(
            [shot], video_model="wan", tags=tags)}

    normal = findings({**base, "edit_duration_s": 2.5, "gen_duration_s": 5})
    assert "short-generation" not in normal
    assert "gen-shorter-than-edit" not in normal

    short = findings({**base, "edit_duration_s": 2.5, "gen_duration_s": 3})
    assert short["short-generation"]["level"] == "info"
    assert short["short-generation"]["message"] == (
        "生成时长 3 秒低于 4 秒下限；请按至少 4 秒生成，再按镜长裁切")
    assert "gen-shorter-than-edit" not in short

    shorter_than_edit = findings({**base, "edit_duration_s": 6, "gen_duration_s": 4})
    assert "short-generation" not in shorter_than_edit
    assert shorter_than_edit["gen-shorter-than-edit"]["level"] == "warn"
    assert shorter_than_edit["gen-shorter-than-edit"]["message"] == (
        "生成时长 4 秒小于剪辑时长 6 秒，成片裁切时画面长度不足")

    legacy = findings({**base, "duration_s": 3.2})
    assert legacy["short-generation"]["level"] == "info"
    assert legacy["short-generation"]["message"] == (
        "生成时长 3.2 秒低于 4 秒下限；请按至少 4 秒生成，再按镜长裁切")
    assert "gen-shorter-than-edit" not in legacy


def test_t5_stats_accumulate_prefers_edit_duration(temp_backend_db):
    shots = [
        {"shot_size": "远景", "camera": "固定机位", "edit_duration_s": 2.0, "duration_s": 10.0},
        {"shot_size": "中景", "camera": "固定机位", "edit_duration_s": 6.0, "duration_s": 3.0},
        {"shot_size": "近景", "camera": "固定机位", "duration_s": 4.0},
    ]
    run(kb_stats.accumulate("owner", {"dialogue": shots}))
    rows = run(store.list_stats("owner"))
    assert len(rows) == 1
    row = rows[0]
    assert row["scene_type"] == "dialogue"
    assert row["episodes"] == 1 and row["shots"] == 3
    assert row["avg_shot_s"] == pytest.approx(4.0)
    assert row["shot_size"] == {"远景": 1, "中景": 1, "近景": 1}
    assert row["camera"] == {"固定机位": 3}


# ---------------------------------------------------------------------------
# T6：按集 G1 就绪度（真实 get_episodes，不替换分集读取）
# ---------------------------------------------------------------------------

def test_t6_episode_g1_readiness_and_casting_state_shape(studio_api):
    client, headers, _tmp_path, db_path = studio_api
    owner = headers["owner"]

    created = client.post("/studio/projects", headers=owner,
                          json={"title": "两集项目", "aspect": "16:9"})
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    async def seed_plan():
        async with store.connection(transaction=True) as db:
            now = store.utcnow()
            await db.execute(
                """INSERT INTO studio_breakdowns(id,project_id,owner,snapshot_no,provider,status,
                   settings_json,import_json,synopsis_json,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                ("bd-t6", pid, "owner", 1, "qwen", "done", "{}", "{}",
                 store._json({"logline": "旧院来信", "synopsis": "两集故事"}),
                 now, now))
            await db.execute(
                "UPDATE studio_projects SET breakdown_id=?,snapshot_no=1,source_kind='paste' "
                "WHERE id=? AND owner='owner'", ("bd-t6", pid))
            for seq, character in ((1, "阿甲"), (2, "阿乙")):
                await db.execute(
                    """INSERT INTO studio_units(breakdown_id,seq,label,chapter,scene_index,
                       location,summary,characters_json,est_seconds,change,start,end)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    ("bd-t6", seq, "第 %d 块" % seq, seq, 1, "旧院", "推门",
                     store._json([character]), 100, "转折", (seq - 1) * 100, seq * 100))
            bible_rows = (
                ("bible-a", "character", "阿甲", "主角", 1),
                ("bible-b", "character", "阿乙", "配角", 1),
                ("bible-c", "location", "旧院", "", None),
            )
            for bible_id, kind, name, role, first_unit in bible_rows:
                await db.execute(
                    """INSERT INTO studio_bible(id,project_id,owner,breakdown_id,kind,name,
                       aliases_json,role,description,appearance,appearance_source,excerpt,
                       needs_author,episodes_json,first_unit,merged_into,archived,updated_at)
                       VALUES(?,?,?,?,?,?,'[]',?,?,?,'author','',0,'[]',?,NULL,0,?)""",
                    (bible_id, pid, "owner", "bd-t6", kind, name, role, "说明", "外形",
                     first_unit, now))
            await breakdown_plan.publish_plan(db, "bd-t6", [
                {"unit_from": 1, "unit_to": 1, "title": "第一集", "change": "起", "hook": "钩子一"},
                {"unit_from": 2, "unit_to": 2, "title": "第二集", "change": "承", "hook": "钩子二"},
            ])
        return {
            row["id"]: json.loads(row["episodes_json"])
            for row in db_rows(db_path,
                               "SELECT id, episodes_json FROM studio_bible WHERE project_id=? "
                               "AND owner='owner'", (pid,))
        }

    bible_episodes = run(seed_plan())
    assert bible_episodes == {"bible-a": [1], "bible-b": [2], "bible-c": [1, 2]}

    episodes_before = client.get(f"/studio/projects/{pid}/episodes", headers=owner)
    assert episodes_before.status_code == 200
    assert episodes_before.json()["g0_approved"] is False
    assert [episode["no"] for episode in episodes_before.json()["episodes"]] == [1, 2]

    approved = client.post(f"/studio/projects/{pid}/episodes/approve", headers=owner,
                           json={"expected_revision": 1})
    assert approved.status_code == 200, approved.text
    plan = approved.json()
    assert plan["g0_approved"] is True
    assert [episode["title"] for episode in plan["episodes"]] == ["第一集", "第二集"]

    setup = client.put(f"/studio/projects/{pid}/casting/setup", headers=owner,
                       json={"resolution": "480P", "video_model": "wan", "language": "zh"})
    assert setup.status_code == 200, setup.text
    style = client.put(f"/studio/projects/{pid}/casting/style", headers=owner,
                       json={"realism": "photoreal", "custom": {
                           "name": "水墨", "visual_style": "宣纸质感", "palette": "青灰",
                           "camera": "固定机位", "lighting": "柔和侧光", "rationale": "含蓄"}})
    assert style.status_code == 200, style.text

    state = client.get(f"/studio/projects/{pid}/casting", headers=owner)
    assert state.status_code == 200
    items_by_bible = {item["bible_id"]: item for item in state.json()["items"]}
    assert set(items_by_bible) == {"bible-a", "bible-b", "bible-c"}

    async def add_sheet_assets(item_ids):
        asset_ids = {}
        async with store.connection(transaction=True) as db:
            now = store.utcnow()
            for index, item_id in enumerate(item_ids):
                asset_id = f"sheet-asset-{index}"
                await db.execute(
                    """INSERT INTO studio_assets(id,project_id,owner,kind,source,rel_path,
                       sha256,bytes,width,height,meta_json,archived,item_id,version_no,role,
                       created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (asset_id, pid, "owner", "image", "generated", f"test/{asset_id}.png",
                     (str(index) * 64)[:64], 100, 256, 256, "{}", 0, item_id, 1, "sheet", now))
                asset_ids[item_id] = asset_id
        return asset_ids

    item_ids = {bible_id: items_by_bible[bible_id]["id"] for bible_id in items_by_bible}
    assets = run(add_sheet_assets([item_ids["bible-a"], item_ids["bible-c"]]))
    for bible_id, asset_id in (("bible-a", assets[item_ids["bible-a"]]),
                               ("bible-c", assets[item_ids["bible-c"]])):
        response = client.post(f"/studio/casting/items/{item_ids[bible_id]}/approve",
                               headers=owner, json={"asset_id": asset_id})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "approved"

    episode_one = client.get(f"/studio/projects/{pid}/episodes/1/g1", headers=owner)
    assert episode_one.status_code == 200, episode_one.text
    one = episode_one.json()
    assert set(one) == {
        "episode_no", "episode_id", "episode_title", "g0_approved", "setup_confirmed",
        "style_chosen", "keyframe_size", "ready", "total", "approved", "skipped",
        "pending", "pending_items", "missing_voices", "items",
    }
    assert one["episode_no"] == 1
    assert one["episode_id"] == plan["episodes"][0]["id"]
    assert one["episode_title"] == "第一集"
    assert one["g0_approved"] is True and one["setup_confirmed"] is True
    assert one["style_chosen"] is True
    assert one["keyframe_size"] == "2560x1440"
    assert one["ready"] is True
    assert (one["total"], one["approved"], one["skipped"], one["pending"]) == (2, 2, 0, 0)
    assert one["pending_items"] == []
    assert one["missing_voices"] == [{"id": item_ids["bible-a"], "name": "阿甲"}]
    assert {item["id"] for item in one["items"]} == {
        item_ids["bible-a"], item_ids["bible-c"]}
    assert {item["status"] for item in one["items"]} == {"approved"}

    episode_two = client.get(f"/studio/projects/{pid}/episodes/2/g1", headers=owner)
    assert episode_two.status_code == 200, episode_two.text
    two = episode_two.json()
    assert two["episode_no"] == 2
    assert two["episode_title"] == "第二集"
    assert two["ready"] is False
    assert (two["total"], two["approved"], two["skipped"], two["pending"]) == (2, 1, 0, 1)
    assert two["pending_items"] == [
        {"id": item_ids["bible-b"], "name": "阿乙", "kind": "character"}]
    assert two["missing_voices"] == [{"id": item_ids["bible-b"], "name": "阿乙"}]
    assert {item["id"] for item in two["items"]} == {
        item_ids["bible-b"], item_ids["bible-c"]}

    readiness = client.get(f"/studio/projects/{pid}/casting/episodes-readiness", headers=owner)
    assert readiness.status_code == 200, readiness.text
    body = readiness.json()
    assert set(body) == {"g0_approved", "setup_confirmed", "style_chosen", "episodes"}
    assert body["g0_approved"] is True
    assert body["setup_confirmed"] is True
    assert body["style_chosen"] is True
    assert body["episodes"] == [one, two]

    missing = client.get(f"/studio/projects/{pid}/episodes/99/g1", headers=owner)
    assert missing.status_code == 404
    assert missing.json()["detail"] == "分集不存在"
    assert missing.headers["cache-control"] == "private, no-store"
    invalid = client.get(f"/studio/projects/{pid}/episodes/0/g1", headers=owner)
    assert invalid.status_code == 422

    casting_state = client.get(f"/studio/projects/{pid}/casting", headers=owner)
    assert casting_state.status_code == 200
    casting_body = casting_state.json()
    assert set(casting_body) == {
        "g0_approved", "setup", "style", "items", "g1", "jobs", "prices"}
    assert set(casting_body["g1"]) == {"approved", "total", "done", "skipped"}
    assert casting_body["g1"] == {"approved": False, "total": 3, "done": 2, "skipped": 0}
    assert set(casting_body["setup"]) == {
        "aspect", "resolution", "video_model", "language", "sheet_size", "confirmed_at"}
    assert casting_body["setup"]["aspect"] == "16:9"
    assert casting_body["setup"]["resolution"] == "480P"
    assert casting_body["setup"]["video_model"] == "wan"
    assert casting_body["setup"]["language"] == "zh"
    assert casting_body["setup"]["sheet_size"] == "2560x1440"
    assert casting_body["setup"]["confirmed_at"]


# ---------------------------------------------------------------------------
# T7：DELETE /studio/projects/{pid} 删除门禁、清理与账本/案例保留
# ---------------------------------------------------------------------------

def test_t7_delete_project_conflicts_cleanup_and_preserved_ledgers(studio_api):
    client, headers, tmp_path, db_path = studio_api
    owner = headers["owner"]
    studio_dir = tmp_path / "studio"

    created = client.post("/studio/projects", headers=owner,
                          json={"title": "待删项目", "aspect": "16:9"})
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    other_project = client.post("/studio/projects", headers=headers["other"],
                                json={"title": "保留项目", "aspect": "9:16"})
    assert other_project.status_code == 201
    other_pid = other_project.json()["id"]

    image = png_bytes("RGB", (320, 240))
    uploaded = client.post(f"/studio/projects/{pid}/assets", headers=owner,
                           files={"file": ("frame.png", image, "image/png")})
    assert uploaded.status_code == 201, uploaded.text
    asset_id = uploaded.json()["id"]
    assert client.get(f"/studio/assets/{asset_id}/file", headers=owner).content == image
    assert (studio_dir / pid).is_dir()

    day = spend.shanghai_day()
    month = spend.shanghai_month()
    now = store.utcnow()

    async def seed_ledgers_and_work():
        async with store.connection(transaction=True) as db:
            for quote_id in ("quote-cny", "quote-brain", "quote-active"):
                await db.execute(
                    """INSERT INTO studio_quotes(id,project_id,owner,items_json,total_min_cny,
                       total_max_cny,params_hash,status,created_at,expires_at)
                       VALUES(?,?,?,'[]','0.70000000','0.70000000',?,'confirmed',?,?)""",
                    (quote_id, pid, "owner", quote_id, now, now))
            job_columns = (
                "id,project_id,owner,kind,provider,model,params_json,fingerprint,quote_id,"
                "quote_item_id,status,est_min_cny,est_max_cny,reserved_cny,actual_cny,"
                "confirmed_day,created_at,updated_at,finished_at,currency,reserved_amount,"
                "actual_amount,confirmed_month,brain_provider,task,result_asset_id")
            await db.execute(
                f"INSERT INTO studio_jobs({job_columns}) VALUES("
                + ",".join("?" for _ in range(26)) + ")",
                ("job-cny", pid, "owner", "i2v", "wan", "wan3.0-video", "{}", "fp-j1",
                 "quote-cny", "qi-j1", "downloaded", "0.30000000", "0.70000000",
                 "0.70000000", "0.50000000", day, now, now, now, "CNY", None, None, None,
                 None, None, asset_id))
            await db.execute(
                f"INSERT INTO studio_jobs({job_columns}) VALUES("
                + ",".join("?" for _ in range(26)) + ")",
                ("job-brain", pid, "owner", "brain", "wan", "claude-sonnet-5-5", "{}",
                 "fp-j2", "quote-brain", "qi-j2", "succeeded", "0", "0", "0", None, day,
                 now, now, now, "USD", "0.00000000", "0.12000000", month, "claude",
                 "read_through", None))
            await db.execute(
                f"INSERT INTO studio_jobs({job_columns}) VALUES("
                + ",".join("?" for _ in range(26)) + ")",
                ("job-active", pid, "owner", "i2v", "wan", "wan3.0-video", "{}", "fp-j3",
                 "quote-active", "qi-j3", "queued", "0.30000000", "0.70000000",
                 "0.70000000", None, day, now, now, None, "CNY", None, None, None, None,
                 None, None))
        await store.create_exemplar(
            "owner", project_id=pid, scene_type="dialogue",
            shot={"no": 1, "shot_size": "远景"}, reason="保留案例", source="studio")

    run(seed_ledgers_and_work())

    async def set_active_status(status):
        async with store.connection(transaction=True) as db:
            await db.execute("UPDATE studio_jobs SET status=?,updated_at=? WHERE id=?",
                             (status, store.utcnow(), "job-active"))

    # 在途/待核对任务一律 409，且项目保持可读。
    for status in ("queued", "running", "uncertain"):
        run(set_active_status(status))
        conflict = client.delete(f"/studio/projects/{pid}", headers=owner)
        assert conflict.status_code == 409, (status, conflict.text)
        assert "在途" in conflict.json()["detail"]
        assert conflict.headers["cache-control"] == "private, no-store"
        assert client.get(f"/studio/projects/{pid}", headers=owner).status_code == 200
    run(set_active_status("released"))

    storyboard = run(storyboard_store.upsert_storyboard(
        pid, "owner", breakdown_id="bd-t7", episode_id="ep-t7", episode_no=1))
    render = run(storyboard_store.create_render(storyboard["id"], "owner"))
    render = run(storyboard_store.update_render_status(
        render["id"], "owner", status="running"))
    assert render["status"] == "running"
    render_conflict = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert render_conflict.status_code == 409
    assert "在途" in render_conflict.json()["detail"]
    run(storyboard_store.update_render_status(render["id"], "owner", status="cancelled"))

    # 归属与鉴权：他人、未开通账号与匿名调用均为 404 + 私密缓存头。
    for actor in ("other", "outsider"):
        denied = client.delete(f"/studio/projects/{pid}", headers=headers[actor])
        assert denied.status_code == 404, actor
        assert denied.headers["cache-control"] == "private, no-store"
    anonymous = client.delete(f"/studio/projects/{pid}")
    assert anonymous.status_code == 404
    assert anonymous.headers["cache-control"] == "private, no-store"
    assert client.get(f"/studio/projects/{pid}", headers=owner).status_code == 200

    jobs_before = db_rows(
        db_path, "SELECT * FROM studio_jobs WHERE project_id=? AND owner=? ORDER BY id",
        (pid, "owner"))
    quotes_before = db_rows(
        db_path, "SELECT * FROM studio_quotes WHERE project_id=? AND owner=? ORDER BY id",
        (pid, "owner"))
    exemplars_before = db_rows(
        db_path, "SELECT * FROM studio_exemplars WHERE owner=? ORDER BY id", ("owner",))
    today_before = run(spend.today())
    brain_before = run(spend.brain_month_used("owner"))
    assert today_before["committed_cny"] == pytest.approx(0.5)
    assert brain_before == Decimal("0.12000000")
    assert len(jobs_before) == 3 and len(quotes_before) == 3 and len(exemplars_before) == 1

    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {
        "deleted": True, "project_id": pid, "files_cleaned": True}
    assert deleted.headers["cache-control"] == "private, no-store"
    assert not (studio_dir / pid).exists()

    projects_after = client.get("/studio/projects", headers=owner)
    assert projects_after.status_code == 200
    assert pid not in [item["id"] for item in projects_after.json()]
    other_list = client.get("/studio/projects", headers=headers["other"]).json()
    assert other_pid in [item["id"] for item in other_list]

    hidden = client.get(f"/studio/projects/{pid}", headers=owner)
    assert hidden.status_code == 404
    assert hidden.headers["cache-control"] == "private, no-store"
    hidden_asset = client.get(f"/studio/assets/{asset_id}/file", headers=owner)
    assert hidden_asset.status_code == 404
    assert hidden_asset.headers["cache-control"] == "private, no-store"

    assert db_rows(db_path, "SELECT archived FROM studio_projects WHERE id=?", (pid,)) == [
        {"archived": 1}]
    assert db_rows(db_path, "SELECT archived FROM studio_assets WHERE id=?", (asset_id,)) == [
        {"archived": 1}]
    for table in ("studio_storyboards", "studio_shots", "studio_renders"):
        assert db_rows(db_path, f"SELECT id FROM {table} WHERE project_id=?", (pid,)) == []
    assert db_rows(db_path, "SELECT path FROM upload_cleanup_queue WHERE path=?",
                   (f"studio:{pid}",)) == []

    assert db_rows(
        db_path, "SELECT * FROM studio_jobs WHERE project_id=? AND owner=? ORDER BY id",
        (pid, "owner")) == jobs_before
    assert db_rows(
        db_path, "SELECT * FROM studio_quotes WHERE project_id=? AND owner=? ORDER BY id",
        (pid, "owner")) == quotes_before
    assert db_rows(
        db_path, "SELECT * FROM studio_exemplars WHERE owner=? ORDER BY id",
        ("owner",)) == exemplars_before
    assert run(spend.today()) == today_before
    assert run(spend.brain_month_used("owner")) == brain_before


# ---------------------------------------------------------------------------
# T8：StudioShelf 两步删除离线 Node 探针 + 源码零加粗
# ---------------------------------------------------------------------------

STUDIO_DRIVER = DRIVER.replace("if(url==='/api/novels')", """if(url==='/api/studio/access')data=env.access;
 else if(method==='DELETE'&&url==='/api/studio/projects/project'){env.deleted=(env.deleted||0)+1;env.projects=[];data={deleted:true,project_id:'project',files_cleaned:true};}
 else if(url==='/api/studio/projects/project')data=env.project;
 else if(url==='/api/studio/projects/project/jobs')data=env.jobs;
 else if(url==='/api/studio/projects')data=env.projects;
 else if(url==='/api/novels')""")


def probe_frontend(script):
    if not (ROOT / "frontend/node_modules/typescript/lib/typescript.js").is_file():
        pytest.skip("frontend dependencies unavailable: typescript")
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    result = subprocess.run(
        ["node", "-e", STUDIO_DRIVER + "\n(async()=>{\n" + script
         + "\n})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});", str(ROOT)],
        cwd=ROOT, capture_output=True, text=True, check=False, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "null")


SHELF_SETUP = r"""
env.access={enabled:true,caps:{daily_cny:100,max_quote_cny:20,inflight:{wan:1,seedance:1}},today:{committed_cny:2,remaining_cny:98}};
env.project={id:'project',title:'试拍',aspect:'16:9',created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00'};
env.projects=[env.project];
env.jobs=[];
env.deleted=0;
"""


def test_t8_studio_shelf_two_step_delete_and_conflict_error():
    assert probe_frontend(SHELF_SETUP + r"""
const lib=load('lib/studio.ts');
let captured=null;
const originalApi=agents.apiJson;
agents.apiJson=async(url,init)=>{captured={url,method:init.method,signal:init.signal};return {deleted:true,project_id:'a/b',files_cleaned:true};};
const controller=new AbortController();
const deletedResult=await lib.deleteStudioProject('a/b',controller.signal);
assert.deepEqual(deletedResult,{deleted:true,project_id:'a/b',files_cleaned:true});
assert.equal(captured.url,'/api/studio/projects/a%2Fb');
assert.equal(captured.method,'DELETE');
assert.equal(captured.signal,controller.signal);
agents.apiJson=originalApi;

const byText=(page,text)=>all(page.tree,n=>n.type==='button'&&typeof n.props?.children==='string'&&n.props.children===text);
const buttonsDelete=page=>env.calls.filter(x=>x.startsWith('DELETE ')).length;
env.search='';
let shelf=await screen('components/studio/StudioShelf.tsx');
const cards=all(shelf.tree,n=>n.props?.className==='ceramic-card flex min-w-0 flex-col rounded-2xl p-5');
assert.equal(cards.length,1);
const links=all(shelf.tree,n=>n.props?.href==='/studio/project'&&n.props?.className==='block min-w-0 flex-1');
assert.equal(links.length,1);
assert.equal(byText(shelf,'删除').length,1);
assert.equal(byText(shelf,'确认删除').length,0);
assert.equal(byText(shelf,'取消').length,0);
assert.equal(buttonsDelete(shelf),0);

byText(shelf,'删除')[0].props.onClick();await flush();
assert.equal(buttonsDelete(shelf),0);
assert.equal(byText(shelf,'删除').length,0);
assert.equal(byText(shelf,'确认删除').length,1);
assert.equal(byText(shelf,'取消').length,1);
assert.equal(byText(shelf,'确认删除')[0].props.type,'button');
assert.equal(byText(shelf,'取消')[0].props.type,'button');

byText(shelf,'取消')[0].props.onClick();await flush();
assert.equal(buttonsDelete(shelf),0);
assert.equal(byText(shelf,'删除').length,1);
assert.equal(byText(shelf,'确认删除').length,0);
assert.equal(byText(shelf,'取消').length,0);

const accessBefore=env.calls.filter(x=>x==='GET /api/studio/access').length;
const projectsBefore=env.calls.filter(x=>x==='GET /api/studio/projects').length;
byText(shelf,'删除')[0].props.onClick();await flush();
byText(shelf,'确认删除')[0].props.onClick();await flush();
assert.equal(buttonsDelete(shelf),1);
assert.equal(env.calls.filter(x=>x==='GET /api/studio/access').length,accessBefore+1);
assert.equal(env.calls.filter(x=>x==='GET /api/studio/projects').length,projectsBefore+1);
assert.equal(byText(shelf,'确认删除').length,0);
assert.equal(byText(shelf,'取消').length,0);
assert.equal(named(shelf,'StudioBudget').props.access.today.remaining_cny,98);
assert(!all(shelf.tree,n=>n.props?.href==='/studio/project').length);
shelf.close();

env.failures.set('DELETE /api/studio/projects/project',{status:409,message:'项目仍有在途或待核对任务，请先等待完成、取消或释放后再删除'});
env.calls=[];env.projects=[env.project];env.deleted=0;
shelf=await screen('components/studio/StudioShelf.tsx');
const accessBeforeFail=env.calls.filter(x=>x==='GET /api/studio/access').length;
const projectsBeforeFail=env.calls.filter(x=>x==='GET /api/studio/projects').length;
byText(shelf,'删除')[0].props.onClick();await flush();
byText(shelf,'确认删除')[0].props.onClick();await flush();
assert.equal(buttonsDelete(shelf),1);
assert.equal(env.calls.filter(x=>x==='GET /api/studio/access').length,accessBeforeFail);
assert.equal(env.calls.filter(x=>x==='GET /api/studio/projects').length,projectsBeforeFail);
const notice=named(shelf,'ErrorNotice');
assert(notice);
assert(notice.props.message.includes('项目仍有在途或待核对任务，请先等待完成、取消或释放后再删除'));
shelf.close();
process.stdout.write(JSON.stringify(true));
""") is True


def test_t8_studio_shelf_zero_bold_and_error_path_source_guard():
    source = (ROOT / "frontend/components/studio/StudioShelf.tsx").read_text(encoding="utf-8")
    for token in ("font-semibold", "font-bold", "font-extrabold", "font-black",
                  "font-medium", "<b>", "<b ", "</b>", "<strong", "</strong>"):
        assert token not in source, token
    assert not re.search(r"font-weight\s*:\s*(?:[6-9]\d\d|bold)", source, re.I)
    assert not re.search(r"fontWeight\s*:\s*(?:[6-9]\d\d|bold)", source)
    assert "throw cause;" in source
    assert "await refresh();" in source
    assert "setConfirmDeleteId(null);" in source
    assert "const deleteStudioProject = (id: string, signal?: AbortSignal) =>" in (
        ROOT / "frontend/lib/studio.ts").read_text(encoding="utf-8")
