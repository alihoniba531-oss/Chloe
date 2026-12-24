# -*- coding: utf-8 -*-
"""Phase B3（WO5 ⑤成片完整闭环）离线验收测试。

全部离线：不读 .env*、不访问真实网络或 DNS、零真实付费请求、不依赖 git 历史；
数据库一律走 tmp_path 下的临时 SQLite 与临时工作室/写歌目录。前端仿真复用
test_novel_p2_r1.DRIVER，缺 node 或 typescript 时自动 skip，不硬编码
``--no-experimental-strip-types``。
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import math
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import uuid
import wave
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from PIL import Image
import pytest

from studio import (
    assembly_jobs, breakdown_plan, casting, casting_jobs, pricing, recovery, render_engine,
    spend, storage, store, storyboard_store,
)
from studio.audio import ProcessedAudio
from studio.director_kb import schema as kb_schema
from studio.director_kb import stats as kb_stats
from test_novel_p2_r1 import DRIVER


ROOT = Path(__file__).resolve().parents[2]

STYLE_CUSTOM = {
    "name": "水墨", "visual_style": "宣纸质感", "palette": "青灰",
    "camera": "固定机位", "lighting": "柔和侧光", "rationale": "含蓄",
}
DEFAULT_TAGS = {
    "scene_type": "dialogue", "position": "body", "pace": "mid", "emotion": "克制",
    "cast_count": 1, "realism": "photoreal", "setting": "interior", "sensitive": [],
}
DUBBING_TEXT = "有人吗？我推门走进旧院，看见桌上那封来信，心里忽然一紧，连忙回头望向门外。"
FONT_MISSING_WARNING = "当前运行环境未找到中文字体，已降级为软字幕轨并保留 SRT/VTT 下载"
STATS_FAILURE_WARNING = "节奏统计累计失败，不影响成片；可稍后重试或手动核对"

NEW_ASSEMBLY_ROUTES = {
    ("GET", "/studio/projects/{pid}/assembly"),
    ("GET", "/studio/projects/{pid}/episodes/{episode_no}/assembly"),
    ("POST", "/studio/storyboards/{storyboard_id}/dubbing/quote"),
    ("POST", "/studio/storyboards/{storyboard_id}/dubbing/start"),
    ("POST", "/studio/shots/{shot_id}/dubbing/select"),
    ("GET", "/studio/projects/{pid}/bgm/songs"),
    ("POST", "/studio/projects/{pid}/bgm/upload"),
    ("POST", "/studio/storyboards/{storyboard_id}/renders"),
    ("GET", "/studio/renders/{render_id}"),
    ("POST", "/studio/renders/{render_id}/cancel"),
    ("GET", "/studio/renders/{render_id}/download"),
    ("GET", "/studio/renders/{render_id}/subtitle"),
}
RENDER_PUBLIC_FIELDS = {
    "id", "storyboard_id", "project_id", "episode_no", "status", "bgm_source",
    "bgm_ref_id", "bgm_volume", "subtitle_style", "subtitle_asset_id", "video_asset_id",
    "duration_s", "error_code", "error_message", "params", "created_at", "updated_at",
    "finished_at",
}


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def run(coro):
    return asyncio.run(coro)


def raw_rows(db_path, sql, params=()):
    with sqlite3.connect(db_path) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(sql, params).fetchall()]


def make_wav_bytes(duration_s=0.4, rate=16000, frequency=440.0, amplitude=0.35):
    frames = max(1, int(round(duration_s * rate)))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        samples = bytearray()
        for index in range(frames):
            value = int(32767 * amplitude * math.sin(2 * math.pi * frequency * index / rate))
            samples.extend(struct.pack("<h", value))
        handle.writeframes(bytes(samples))
    return buffer.getvalue()


def make_test_mp4(path: Path, *, duration=1.0, with_audio=True, width=160, height=90, fps=12):
    args = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=0x334455:s={width}x{height}:r={fps}:d={duration}",
    ]
    if with_audio:
        args += [
            "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
            "-c:a", "aac", "-b:a", "96k",
        ]
    else:
        args += ["-an"]
    args += [
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p",
        "-t", str(duration), str(path),
    ]
    result = subprocess.run(args, capture_output=True, text=True, timeout=90, check=False)
    assert result.returncode == 0, result.stderr
    assert path.is_file() and path.stat().st_size > 0
    return path


def ffprobe_streams(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
         "-show_streams", "-show_format", "-of", "json", str(Path(path).resolve())],
        capture_output=True, text=True, timeout=60, check=True,
    )
    return json.loads(result.stdout)


def require_ffmpeg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg/ffprobe unavailable")


def require_ffprobe():
    if not shutil.which("ffprobe"):
        pytest.skip("ffprobe unavailable")


# ---------------------------------------------------------------------------
# 离线、临时库与账号夹具
# ---------------------------------------------------------------------------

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
def b3(client, monkeypatch, tmp_path):
    import auth
    import database

    monkeypatch.setenv("CHLOE_STUDIO", "1")
    monkeypatch.setenv("CHLOE_STUDIO_OWNERS", "owner,other")
    monkeypatch.setenv("CHLOE_STUDIO_REQUIRE_JWT", "1")
    monkeypatch.setenv("CHLOE_STUDIO_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("CHLOE_STUDIO_DAILY_CNY", "300")
    monkeypatch.setenv("CHLOE_STUDIO_MAX_QUOTE_CNY", "100")
    monkeypatch.setenv("CHLOE_STUDIO_BRAIN_MONTHLY_USD", "40")
    monkeypatch.setenv("CHLOE_STUDIO_BRAIN_DEFAULT", "qwen")
    monkeypatch.setenv("CHLOE_STUDIO_VISION_MODEL", "qwen3-vl-plus")
    monkeypatch.setenv("CHLOE_SONG_DIR", str(tmp_path / "songs"))
    (tmp_path / "songs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "studio").mkdir(parents=True, exist_ok=True)

    headers = {}
    for username in ("owner", "other", "outsider"):
        account = run(database.get_or_create_user(username))
        headers[username] = {
            "Authorization": f"Bearer {auth.create_token(username, account['session_version'])}"}

    state = {"scheduled_renders": [], "scheduled_casting": []}
    monkeypatch.setattr(assembly_jobs, "schedule_render",
                        lambda render_id: state["scheduled_renders"].append(render_id))
    monkeypatch.setattr(casting_jobs, "schedule_jobs",
                        lambda jobs: state["scheduled_casting"].extend(job["id"] for job in jobs))
    monkeypatch.setattr(casting_jobs, "_schedule",
                        lambda job_id: state["scheduled_casting"].append(job_id))
    return {
        "client": client, "headers": headers, "state": state, "tmp_path": tmp_path,
        "db_path": database.DB_PATH,
    }


# ---------------------------------------------------------------------------
# 种子数据
# ---------------------------------------------------------------------------

async def seed_project(owner="owner", title="成片项目", aspect="16:9", *,
                       episodes=2, items=("阿甲",)):
    project = await store.create_project(owner, title, aspect)
    pid = project["id"]
    bid = "bd-" + uuid.uuid4().hex[:12]
    now = store.utcnow()
    async with store.connection(transaction=True) as db:
        await db.execute(
            """INSERT INTO studio_breakdowns(id,project_id,owner,snapshot_no,provider,status,
               settings_json,import_json,synopsis_json,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (bid, pid, owner, 1, "qwen", "done", "{}", "{}",
             store._json({"logline": "旧院来信", "synopsis": "两集故事"}), now, now))
        await db.execute(
            """UPDATE studio_projects SET breakdown_id=?,snapshot_no=1,source_kind='paste',
               brain_provider=?,review_provider=? WHERE id=? AND owner=?""",
            (bid, "qwen", "qwen", pid, owner))
        for seq in range(1, episodes + 1):
            await db.execute(
                """INSERT INTO studio_units(breakdown_id,seq,label,chapter,scene_index,
                   location,summary,characters_json,est_seconds,change,start,end)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (bid, seq, f"第 {seq} 块", seq, 1, "旧院", "推门",
                 store._json(["阿甲"]), 120, "转折", (seq - 1) * 100, seq * 100))
        item_records = {}
        for index, name in enumerate(items, 1):
            bible_id = str(uuid.uuid4())
            item_id = str(uuid.uuid4())
            await db.execute(
                """INSERT INTO studio_bible(id,project_id,owner,breakdown_id,kind,name,
                   aliases_json,role,description,appearance,appearance_source,excerpt,
                   needs_author,episodes_json,first_unit,merged_into,archived,updated_at)
                   VALUES(?,?,?,?,?,?,'[]',?,?,?,'author','',0,?,?,NULL,0,?)""",
                (bible_id, pid, owner, bid, "character", name, "主角", "小镇邮差",
                 "短发、旧棉袄", store._json([1]), index, now))
            await db.execute(
                """INSERT INTO studio_items(id,project_id,owner,bible_id,kind,name,status,
                   spec_json,approved_asset_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,'pending',?,?,?,?)""",
                (item_id, pid, owner, bible_id, "character", name,
                 store._json({"voice": None}), None, now, now))
            item_records[name] = {"id": item_id, "bible_id": bible_id}
        await breakdown_plan.publish_plan(db, bid, [
            {"unit_from": number, "unit_to": number, "title": f"第 {number} 集",
             "change": "起", "hook": f"钩子{number}"}
            for number in range(1, episodes + 1)
        ])
    refreshed = await store.get_project(pid, owner)
    await breakdown_plan.approve(pid, owner, refreshed["plan_revision"])
    await casting.put_setup(pid, owner, resolution="480P", video_model="wan", language="zh")
    await casting.put_style(pid, owner, realism="photoreal", custom=dict(STYLE_CUSTOM))
    episodes_payload = await breakdown_plan.get_episodes(pid, owner)
    return {
        "project": await store.get_project(pid, owner), "pid": pid, "breakdown_id": bid,
        "episode_ids": {entry["no"]: entry["id"] for entry in episodes_payload["episodes"]},
        "items": item_records,
    }


def shot_definition(no, *, duration=2.5, dialogue_lines=None, video_asset_id=None,
                    status="video_ready"):
    return {
        "shot_no": no, "beat": f"节拍{no}", "shot_size": "中景", "angle": "平视",
        "camera": "固定机位", "action": "她推门走进旧院",
        "first_frame_prompt": "旧院门口", "video_prompt": "她推门走进旧院，镜头不动",
        "sound_intent": "风声", "edit_duration_s": duration, "gen_duration_s": 5,
        "asset_ids": [], "dialogue_lines": list(dialogue_lines or []),
        "sensitive": [], "basis": [], "status": status, "video_asset_id": video_asset_id,
    }


async def seed_video_asset(owner, pid, data: bytes, metadata: dict, **extra):
    root = storage.storage_root(create=True)
    rel_path = f"{pid}/videos/{uuid.uuid4().hex}.mp4"
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    fields = {
        "rel_path": rel_path, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
        "kind": "video", "source": "generated",
        "width": metadata.get("width"), "height": metadata.get("height"),
        "duration_s": metadata.get("duration_s"), "fps": metadata.get("fps"),
        "has_audio": int(bool(metadata.get("has_audio"))),
        "meta": {"mime_type": "video/mp4"},
    }
    fields.update(extra)
    return await store.create_asset(owner, pid, **fields)


async def seed_ready_storyboard(bundle, *, owner="owner", episode_no=1, approved=True,
                                shot_count=1, dialogue_text=None, tags=None,
                                video_datas=None, video_metas=None, edit_duration=1.0):
    pid = bundle["pid"]
    item_id = next(iter(bundle["items"].values()))["id"] if bundle["items"] else None
    lines = []
    if dialogue_text:
        lines = [{"speaker": "阿甲", "speaker_item_id": item_id, "text": dialogue_text,
                  "role": "dialogue", "direction": ""}]
    storyboard = await storyboard_store.upsert_storyboard(
        pid, owner, breakdown_id=bundle["breakdown_id"],
        episode_id=bundle["episode_ids"][episode_no], episode_no=episode_no,
        status="ready", video_model="wan",
        tags=dict(tags if tags is not None else DEFAULT_TAGS), lint=[])
    definitions = [
        shot_definition(index + 1, duration=edit_duration,
                        dialogue_lines=lines if dialogue_text else [])
        for index in range(shot_count)
    ]
    shots = await storyboard_store.replace_shots(storyboard["id"], owner, definitions)
    datas = list(video_datas) if video_datas is not None else [b"placeholder-video"] * shot_count
    default_meta = {"width": 160, "height": 90, "duration_s": edit_duration, "fps": 12,
                    "has_audio": False}
    metas = list(video_metas) if video_metas is not None else [default_meta] * shot_count
    assets = []
    for index, shot in enumerate(shots):
        data = datas[index] if index < len(datas) else datas[-1]
        meta = metas[index] if index < len(metas) else metas[-1]
        asset = await seed_video_asset(owner, pid, data, meta)
        await storyboard_store.update_shot(
            shot["id"], owner, video_asset_id=asset["id"], status="video_ready")
        assets.append(asset)
    if approved:
        async def approve_storyboard():
            async with store.connection(transaction=True) as db:
                await db.execute(
                    "UPDATE studio_storyboards SET status='approved', updated_at=? "
                    "WHERE id=? AND owner=?",
                    (store.utcnow(), storyboard["id"], owner))
        await approve_storyboard()
    storyboard = await storyboard_store.get_storyboard(storyboard["id"], owner)
    shots = await storyboard_store.list_shots(storyboard["id"], owner)
    return storyboard, shots, assets


async def seed_dub_asset(owner, pid, shot_id, wav_data: bytes, *, storyboard_id=None,
                         line_index=0, speaker="阿甲", text="你好", version_no=1,
                         selected=True, duration_s=0.4):
    saved = await asyncio.to_thread(storage.save_audio, pid, wav_data)
    return await store.create_asset(
        owner, pid, **saved, kind="audio", source="generated", role="dub",
        item_id=shot_id, version_no=version_no, duration_s=duration_s, has_audio=1,
        meta={
            "shot_id": shot_id, "storyboard_id": storyboard_id, "line_index": line_index,
            "speaker": speaker, "text": text, "role": "dialogue",
            "duration_s": duration_s, "measured_lufs": -16.0, "sample_rate": 16000,
            "mime_type": "audio/wav", "selected": selected,
        })


async def seed_succeeded_render(bundle, storyboard, video_asset_id, *, owner="owner",
                                subtitle_text="1\n00:00:00,000 --> 00:00:01,000\n你好\n"):
    pid = bundle["pid"]
    render = await storyboard_store.create_render(
        storyboard["id"], owner, status="queued", subtitle_style="default",
        bgm_source="none", bgm_volume=0.18, params={})
    saved_sub = await asyncio.to_thread(
        storage.save_subtitle, pid, render["id"], subtitle_text)
    updated = await storyboard_store.update_render_status(
        render["id"], owner, status="succeeded", video_asset_id=video_asset_id,
        subtitle_asset_id=f"srt:{render['id']}", duration_s=1.0,
        params={
            "warnings": [], "effective_subtitle_style": "soft", "resolution": "720P",
            "transition": "cut", "stats_recorded": False,
            "subtitle_rel_path": saved_sub["rel_path"],
        })
    return updated


def render_body(**overrides):
    body = {
        "bgm_source": "none", "bgm_ref_id": None, "bgm_volume": 0.18,
        "subtitle_style": "default", "resolution": "720P", "transition": "cut",
        "transition_s": 0.3, "bgm_loop": True, "include_shot_audio": True,
        "shot_audio_volume": 1.0, "include_dubbing": True, "dubbing_volume": 1.0,
        "subtitle_overrides": None,
    }
    body.update(overrides)
    return body


def set_item_voice(item_id, voice):
    async def update():
        async with store.connection(transaction=True) as db:
            await db.execute(
                "UPDATE studio_items SET spec_json=?, updated_at=? WHERE id=?",
                (store._json({"voice": voice}), store.utcnow(), item_id))
    run(update())


# ===========================================================================
# T1 路由、冻结列与越权
# ===========================================================================

def test_t1_routes_columns_and_cross_account_404(b3):
    client, headers, db_path = b3["client"], b3["headers"], b3["db_path"]
    owner_headers, other_headers = headers["owner"], headers["other"]

    from routers import studio as studio_router
    from routers.studio import assembly as assembly_router

    mounted = {
        (method, route.path)
        for route in studio_router.router.routes
        for method in route.methods
    }
    assert len(NEW_ASSEMBLY_ROUTES) == 12
    assert len(mounted) == 105
    assert NEW_ASSEMBLY_ROUTES <= mounted
    assembly_mounted = {
        (method, "/studio" + route.path)
        for route in assembly_router.router.routes
        for method in route.methods
    }
    assert assembly_mounted == NEW_ASSEMBLY_ROUTES

    def table_columns(table):
        with sqlite3.connect(db_path) as connection:
            return [row[1] for row in connection.execute(
                f"PRAGMA table_info({table})").fetchall()]
    assert len(table_columns("studio_jobs")) == 48
    assert len(table_columns("studio_assets")) == 19
    assert len(table_columns("studio_renders")) == 19
    assert len(table_columns("studio_storyboards")) == 18
    assert len(table_columns("studio_shots")) == 26

    bundle = run(seed_project(owner="owner", title="B3 路由项目", episodes=2))
    pid = bundle["pid"]
    storyboard, shots, videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=1, dialogue_text=None))
    shot = shots[0]
    render = run(seed_succeeded_render(
        bundle, storyboard, shot["video_asset_id"], owner="owner"))

    wav_data = make_wav_bytes(0.25)
    uploaded_bgm = client.post(
        f"/studio/projects/{pid}/bgm/upload", headers=owner_headers,
        files={"file": ("theme.wav", wav_data, "audio/wav")})
    assert uploaded_bgm.status_code == 200, uploaded_bgm.text
    bgm_id = uploaded_bgm.json()["id"]

    owner_detail = client.get(
        f"/studio/projects/{pid}/episodes/1/assembly", headers=owner_headers)
    assert owner_detail.status_code == 200, owner_detail.text
    detail = owner_detail.json()
    for key in ("ready_to_render", "all_videos_ready", "missing_video_shots",
                "missing_voice_characters", "uploaded_bgms", "renders",
                "active_render", "inflight"):
        assert key in detail
    assert detail["storyboard"]["shots"][0]["dubs"] == []
    assert detail["uploaded_bgms"][0]["id"] == bgm_id
    owner_render = client.get(f"/studio/renders/{render['id']}", headers=owner_headers)
    assert owner_render.status_code == 200, owner_render.text
    assert RENDER_PUBLIC_FIELDS <= set(owner_render.json())
    owner_songs = client.get(f"/studio/projects/{pid}/bgm/songs", headers=owner_headers)
    assert owner_songs.status_code == 200

    routes = [
        ("get", f"/studio/projects/{pid}/assembly", None),
        ("get", f"/studio/projects/{pid}/episodes/1/assembly", None),
        ("post", f"/studio/storyboards/{storyboard['id']}/dubbing/quote",
         {"shot_ids": None, "overwrite": False}),
        ("post", f"/studio/storyboards/{storyboard['id']}/dubbing/start",
         {"quote_id": "quote-x"}),
        ("post", f"/studio/shots/{shot['id']}/dubbing/select",
         {"asset_id": None, "line_index": 0}),
        ("get", f"/studio/projects/{pid}/bgm/songs", None),
        ("post", f"/studio/storyboards/{storyboard['id']}/renders", render_body()),
        ("get", f"/studio/renders/{render['id']}", None),
        ("post", f"/studio/renders/{render['id']}/cancel", None),
        ("get", f"/studio/renders/{render['id']}/download", None),
        ("get", f"/studio/renders/{render['id']}/subtitle?format=srt", None),
    ]
    assert len(routes) == 11
    for method, url, body in routes:
        call = getattr(client, method)
        response = call(url, headers=other_headers, json=body) if body is not None else call(
            url, headers=other_headers)
        assert response.status_code == 404, (method, url, response.status_code, response.text)
        assert response.headers.get("cache-control") == "private, no-store", (method, url)

    upload_other = client.post(
        f"/studio/projects/{pid}/bgm/upload", headers=other_headers,
        files={"file": ("theme.wav", wav_data, "audio/wav")})
    assert upload_other.status_code == 404, upload_other.text
    assert upload_other.headers.get("cache-control") == "private, no-store"

    outsider = client.get(f"/studio/projects/{pid}/assembly", headers=headers["outsider"])
    assert outsider.status_code == 404
    anonymous = client.get(f"/studio/projects/{pid}/assembly")
    assert anonymous.status_code == 404
    assert anonymous.headers.get("cache-control") == "private, no-store"


# ===========================================================================
# T2 可选角色配音闭环
# ===========================================================================

def _dubbing_voice_spec():
    return casting._validate_variant({
        "engine": "cosyvoice", "voice": "longxiaocheng_v2", "rate": 1.0, "pitch": 1.0,
        "fx": None, "role": "dialogue", "direction": None,
    })


def _expected_speech_est(text):
    return float(pricing.money(pricing.estimate_speech(len(text), "cosyvoice")["amount"]))


def test_t2_dubbing_voice_gate_quote_expiry_and_start(b3):
    client, headers, db_path = b3["client"], b3["headers"], b3["db_path"]
    owner = headers["owner"]
    bundle = run(seed_project(owner="owner", title="配音报价", episodes=2))
    storyboard, shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=1, dialogue_text=DUBBING_TEXT))
    shot = shots[0]
    item_id = bundle["items"]["阿甲"]["id"]

    missing = client.post(
        f"/studio/storyboards/{storyboard['id']}/dubbing/quote", headers=owner,
        json={"shot_ids": None, "overwrite": False})
    assert missing.status_code == 409, missing.text
    detail = missing.json()["detail"]
    assert "阿甲" in detail and "②定妆" in detail

    voice_spec = _dubbing_voice_spec()
    assert set(voice_spec) == {"engine", "voice", "rate", "pitch", "fx", "role", "direction"}
    set_item_voice(item_id, voice_spec)

    episode = client.get(
        f"/studio/projects/{bundle['pid']}/episodes/1/assembly", headers=owner)
    assert episode.status_code == 200, episode.text
    assert episode.json()["missing_voice_characters"] == []

    quoted = client.post(
        f"/studio/storyboards/{storyboard['id']}/dubbing/quote", headers=owner,
        json={"shot_ids": None, "overwrite": False})
    assert quoted.status_code == 200, quoted.text
    quote = quoted.json()
    assert quote["kind"] == "assembly_dubbing"
    assert quote["currency"] == "CNY"
    assert len(quote["items"]) == 1
    item = quote["items"][0]
    assert item["shot_id"] == shot["id"] and item["shot_no"] == 1
    assert item["line_index"] == 0 and item["speaker"] == "阿甲"
    assert item["text"] == DUBBING_TEXT and item["engine"] == "cosyvoice"
    expected_est = _expected_speech_est(DUBBING_TEXT)
    assert item["est"] == expected_est
    assert item["chars"] == len(DUBBING_TEXT) and item["currency"] == "CNY"
    assert quote["total"] == expected_est
    assert "spec" not in item
    expires_at = store.parse_time(quote["expires_at"])
    delta = expires_at - store.parse_time(store.utcnow())
    assert timedelta(minutes=14) < delta <= timedelta(minutes=15, seconds=5)
    quote_row = raw_rows(db_path, "SELECT * FROM studio_quotes WHERE id=?", (quote["id"],))[0]
    payload = json.loads(quote_row["items_json"])
    assert payload["kind"] == "assembly_dubbing"
    assert payload["storyboard_id"] == storyboard["id"]
    assert payload["items"][0]["spec"] == voice_spec
    assert Decimal(quote_row["total_max_cny"]) == pricing.money(expected_est)

    async def expire_quote(quote_id):
        async with store.connection(transaction=True) as db:
            await db.execute(
                "UPDATE studio_quotes SET expires_at=? WHERE id=?",
                ("2000-01-01T00:00:00+00:00", quote_id))

    run(expire_quote(quote["id"]))
    expired_start = client.post(
        f"/studio/storyboards/{storyboard['id']}/dubbing/start", headers=owner,
        json={"quote_id": quote["id"]})
    assert expired_start.status_code == 409, expired_start.text
    assert "过期" in expired_start.json()["detail"]

    second = client.post(
        f"/studio/storyboards/{storyboard['id']}/dubbing/quote", headers=owner,
        json={"shot_ids": None, "overwrite": False})
    assert second.status_code == 200, second.text
    second_quote = second.json()
    assert second_quote["id"] != quote["id"]
    started = client.post(
        f"/studio/storyboards/{storyboard['id']}/dubbing/start", headers=owner,
        json={"quote_id": second_quote["id"]})
    assert started.status_code == 200, started.text
    started_body = started.json()
    assert started_body["inflight"] is True
    assert started_body["storyboard"]["shots"][0]["dub_jobs"]
    duplicate = client.post(
        f"/studio/storyboards/{storyboard['id']}/dubbing/start", headers=owner,
        json={"quote_id": second_quote["id"]})
    assert duplicate.status_code == 409, duplicate.text

    quote_states = {
        row["id"]: row for row in raw_rows(db_path, "SELECT * FROM studio_quotes")}
    assert quote_states[quote["id"]]["status"] == "open"
    assert quote_states[quote["id"]]["confirmed_at"] is None
    assert quote_states[second_quote["id"]]["status"] == "confirmed"
    assert quote_states[second_quote["id"]]["confirmed_at"]
    jobs = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE kind='tts' ORDER BY created_at,id")
    assert len(jobs) == 1
    confirmed_job = jobs[0]
    assert confirmed_job["quote_id"] == second_quote["id"]
    assert confirmed_job["kind"] == "tts" and confirmed_job["item_id"] is None
    params = json.loads(confirmed_job["params_json"])
    assert params["purpose"] == "dubbing"
    assert params["storyboard_id"] == storyboard["id"]
    assert params["shot_id"] == shot["id"] and params["line_index"] == 0
    assert params["text"] == DUBBING_TEXT and params["spec"] == voice_spec
    assert confirmed_job["status"] == "queued"
    assert Decimal(confirmed_job["reserved_amount"]) == pricing.money(expected_est)
    assert Decimal(confirmed_job["reserved_cny"]) == pricing.money(expected_est)
    assert confirmed_job["actual_amount"] is None
    assert confirmed_job["confirmed_day"]
    assert confirmed_job["fingerprint"]
    assert len(confirmed_job["fingerprint"]) == 64


def test_t2_dubbing_execution_versions_select_mute_and_isolation(b3, monkeypatch):
    client, headers, db_path, state = (
        b3["client"], b3["headers"], b3["db_path"], b3["state"])
    owner = headers["owner"]
    bundle = run(seed_project(owner="owner", title="配音执行", episodes=2))
    storyboard, shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=1, dialogue_text=DUBBING_TEXT))
    shot = shots[0]
    item_id = bundle["items"]["阿甲"]["id"]
    voice_spec = _dubbing_voice_spec()
    set_item_voice(item_id, voice_spec)
    expected_est = _expected_speech_est(DUBBING_TEXT)
    processed_wav = make_wav_bytes(0.5, rate=16000)
    synth_calls = []
    processed_calls = []

    class RawAudio:
        def __init__(self, audio, audio_format="wav"):
            self.audio = audio
            self.audio_format = audio_format

    async def fake_cosy(text, *, voice, rate, pitch):
        synth_calls.append({"text": text, "voice": voice, "rate": rate, "pitch": pitch})
        return RawAudio(make_wav_bytes(0.5, rate=16000))

    async def fake_doubao(*args, **kwargs):
        raise AssertionError("不应调用豆包合成")

    async def fake_edge(*args, **kwargs):
        raise AssertionError("不应调用 edge 合成")

    async def fake_process(raw, *, input_format, fx, target_lufs):
        processed_calls.append({"input_format": input_format, "fx": fx,
                                "target_lufs": target_lufs, "bytes": raw})
        return ProcessedAudio(
            wav=processed_wav, sample_rate=16000, samples=8000, duration_s=0.5,
            measured_lufs=-16.0, true_peak=-1.5)

    monkeypatch.setattr(casting_jobs, "_synthesize_cosy", fake_cosy)
    monkeypatch.setattr(casting_jobs, "_synthesize_doubao", fake_doubao)
    monkeypatch.setattr(casting_jobs, "_synthesize_edge", fake_edge)
    monkeypatch.setattr(casting_jobs, "_process_voice", fake_process)

    def quote_and_start(overwrite=False):
        quoted = client.post(
            f"/studio/storyboards/{storyboard['id']}/dubbing/quote", headers=owner,
            json={"shot_ids": None, "overwrite": overwrite})
        assert quoted.status_code == 200, quoted.text
        quote = quoted.json()
        started = client.post(
            f"/studio/storyboards/{storyboard['id']}/dubbing/start", headers=owner,
            json={"quote_id": quote["id"]})
        assert started.status_code == 200, started.text
        row = raw_rows(
            db_path, "SELECT * FROM studio_jobs WHERE quote_id=? ORDER BY created_at,id",
            (quote["id"],))
        assert len(row) == 1
        return quote, row[0]

    first_quote, first_job = quote_and_start(False)
    assert first_job["kind"] == "tts" and first_job["item_id"] is None
    assert run(casting_jobs.execute(first_job["id"])) is True
    first_asset = raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE item_id=? AND role='dub'", (shot["id"],))
    assert len(first_asset) == 1
    first_asset = first_asset[0]
    first_meta = json.loads(first_asset["meta_json"])
    assert first_asset["kind"] == "audio" and first_asset["role"] == "dub"
    assert first_asset["item_id"] == shot["id"] and first_asset["version_no"] == 1
    assert first_asset["source"] == "generated" and first_asset["archived"] == 0
    assert first_meta["line_index"] == 0 and first_meta["speaker"] == "阿甲"
    assert first_meta["text"] == DUBBING_TEXT
    assert first_meta["storyboard_id"] == storyboard["id"]
    assert first_meta["mime_type"] == "audio/wav" and first_meta["selected"] is True
    assert float(first_asset["duration_s"]) == 0.5
    first_job_row = raw_rows(
        db_path, "SELECT * FROM studio_jobs WHERE id=?", (first_job["id"],))[0]
    assert first_job_row["status"] == "succeeded"
    assert first_job_row["result_asset_id"] == first_asset["id"]
    assert first_job_row["reserved_amount"] == "0"
    assert Decimal(first_job_row["actual_amount"]) == pricing.money(expected_est)
    assert len(synth_calls) == 1 and synth_calls[0]["text"] == DUBBING_TEXT
    assert len(processed_calls) == 1 and processed_calls[0]["target_lufs"] == -16.0

    audio_response = client.get(
        f"/studio/assets/{first_asset['id']}/file", headers=owner)
    assert audio_response.status_code == 200, audio_response.text
    assert audio_response.headers.get("content-type") == "audio/wav"
    assert audio_response.headers.get("cache-control") == "private, no-store"
    assert audio_response.content == processed_wav

    second_quote, second_job = quote_and_start(True)
    assert run(casting_jobs.execute(second_job["id"])) is True
    dub_assets = raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE item_id=? AND role='dub' "
        "ORDER BY version_no", (shot["id"],))
    assert [row["version_no"] for row in dub_assets] == [1, 2]
    metas = {row["id"]: json.loads(row["meta_json"]) for row in dub_assets}
    assert metas[first_asset["id"]]["selected"] is False
    second_asset = next(row for row in dub_assets if row["version_no"] == 2)
    assert metas[second_asset["id"]]["selected"] is True
    assert metas[second_asset["id"]]["line_index"] == 0
    assert metas[second_asset["id"]]["text"] == DUBBING_TEXT

    selected_old = client.post(
        f"/studio/shots/{shot['id']}/dubbing/select", headers=owner,
        json={"asset_id": first_asset["id"], "line_index": 0})
    assert selected_old.status_code == 200, selected_old.text
    returned = {entry["id"]: entry for entry in selected_old.json()}
    assert set(returned) == {first_asset["id"], second_asset["id"]}
    assert returned[first_asset["id"]]["selected"] is True
    assert returned[second_asset["id"]]["selected"] is False
    for entry in returned.values():
        assert {"id", "version_no", "line_index", "speaker", "text", "duration_s",
                "selected", "created_at"} <= set(entry)
    after_old = {
        row["id"]: json.loads(row["meta_json"])["selected"]
        for row in raw_rows(db_path, "SELECT * FROM studio_assets WHERE item_id=? AND role='dub'",
                            (shot["id"],))}
    assert after_old == {first_asset["id"]: True, second_asset["id"]: False}

    muted = client.post(
        f"/studio/shots/{shot['id']}/dubbing/select", headers=owner,
        json={"asset_id": None, "line_index": 0})
    assert muted.status_code == 200, muted.text
    muted_entries = {entry["id"]: entry for entry in muted.json()}
    assert muted_entries[first_asset["id"]]["selected"] is False
    assert muted_entries[second_asset["id"]]["selected"] is False
    after_mute = {
        row["id"]: json.loads(row["meta_json"])["selected"]
        for row in raw_rows(db_path, "SELECT * FROM studio_assets WHERE item_id=? AND role='dub'",
                            (shot["id"],))}
    assert after_mute == {first_asset["id"]: False, second_asset["id"]: False}
    episode = client.get(
        f"/studio/projects/{bundle['pid']}/episodes/1/assembly", headers=owner)
    assert episode.status_code == 200, episode.text
    dubs = episode.json()["storyboard"]["shots"][0]["dubs"]
    assert len(dubs) == 2 and all(entry["selected"] is False for entry in dubs)

    # 与 ②定妆彻底隔离：新建一条 item_id 非空的普通试听 TTS 任务作对照。
    entries = [{
        "item_id": item_id, "media_provider": "edge-tts", "reserved_amount": Decimal("0"),
        "params": {"item_id": item_id, "text": "试听", "spec": voice_spec},
    }]
    audition_jobs = run(casting_jobs.create_jobs(
        bundle["project"], "owner", kind="tts", media_provider="edge-tts",
        quote_id=None, entries=entries))
    assert len(audition_jobs) == 1
    state_obj = run(casting.state(bundle["pid"], "owner"))
    casting_job_ids = {entry["id"] for entry in state_obj["jobs"]}
    assert audition_jobs[0]["id"] in casting_job_ids
    assert first_job["id"] not in casting_job_ids
    assert second_job["id"] not in casting_job_ids
    assert first_job["id"] in state["scheduled_casting"]
    assert second_job["id"] in state["scheduled_casting"]


# ===========================================================================
# T3 BGM 联动与上传
# ===========================================================================

def _insert_song_rows(db_path, song_root):
    now = "2026-01-01 00:00:00"
    (song_root).mkdir(parents=True, exist_ok=True)
    (song_root / "owner_ok.wav").write_bytes(make_wav_bytes(0.3))
    (song_root / "owner_failed.wav").write_bytes(make_wav_bytes(0.3))
    (song_root / "other_ok.wav").write_bytes(make_wav_bytes(0.3))
    escape_file = song_root.parent / "escape.wav"
    escape_file.write_bytes(make_wav_bytes(0.3))
    projects = [
        ("songproj-owner", "owner", "晨光"),
        ("songproj-other", "other", "别人的歌"),
    ]
    versions = [
        ("song-owner-ok", "songproj-owner", "owner", "succeeded", "owner_ok.wav", 0.3),
        ("song-owner-failed", "songproj-owner", "owner", "failed", "owner_failed.wav", 0.3),
        ("song-owner-missing", "songproj-owner", "owner", "succeeded", "missing.wav", 0.3),
        ("song-owner-escape", "songproj-owner", "owner", "succeeded", "../escape.wav", 0.3),
        ("song-other-ok", "songproj-other", "other", "succeeded", "other_ok.wav", 0.3),
    ]
    with sqlite3.connect(db_path) as connection:
        for project_id, owner, title in projects:
            connection.execute(
                """INSERT INTO song_projects(id,owner_username,conversation_id,title,
                   created_at,updated_at) VALUES(?,?,?,?,?,?)""",
                (project_id, owner, f"conv-{project_id}", title, now, now))
        for index, (version_id, project_id, owner, status, rel_path, duration) in enumerate(versions):
            connection.execute(
                """INSERT INTO song_versions(id,project_id,owner_username,lyrics_revision,
                   provider,params_json,status,billing_state,idempotency_key,audio_rel_path,
                   duration_s,created_day,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (version_id, project_id, owner, 1, "volc", "{}", status, "settled",
                 f"idem-{index}", rel_path, duration, "2026-01-01", now, now))
    return {"owner_ok": "song-owner-ok", "owner_failed": "song-owner-failed",
            "owner_missing": "song-owner-missing", "owner_escape": "song-owner-escape",
            "other_ok": "song-other-ok"}


def test_t3_bgm_songs_listing_and_render_validation(b3):
    client, headers, db_path, tmp_path = (
        b3["client"], b3["headers"], b3["db_path"], b3["tmp_path"])
    owner = headers["owner"]
    song_root = tmp_path / "songs"
    songs = _insert_song_rows(db_path, song_root)

    bundle = run(seed_project(owner="owner", title="BGM 项目", episodes=2))
    pid = bundle["pid"]
    storyboard, shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=1, dialogue_text=None))

    listed = client.get(f"/studio/projects/{pid}/bgm/songs", headers=owner)
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert [entry["id"] for entry in payload] == [songs["owner_ok"]]
    entry = payload[0]
    assert set(entry) == {"id", "project_id", "title", "duration_s", "created_at"}
    assert entry["project_id"] == "songproj-owner"
    assert entry["title"] == "晨光"
    assert entry["duration_s"] == 0.3
    raw_text = listed.text
    assert "rel_path" not in raw_text and "audio_rel_path" not in raw_text
    assert "owner_ok.wav" not in raw_text
    assert str(song_root) not in raw_text
    assert str(tmp_path) not in raw_text

    invalid_refs = [
        songs["other_ok"], songs["owner_failed"], songs["owner_missing"],
        songs["owner_escape"], "song-does-not-exist",
    ]
    for ref_id in invalid_refs:
        response = client.post(
            f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
            json=render_body(bgm_source="song", bgm_ref_id=ref_id))
        assert response.status_code == 404, (ref_id, response.status_code, response.text)
    assert raw_rows(db_path, "SELECT * FROM studio_renders") == []

    created = client.post(
        f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
        json=render_body(bgm_source="song", bgm_ref_id=songs["owner_ok"], bgm_loop=True))
    assert created.status_code == 200, created.text
    render = created.json()
    assert render["status"] == "queued"
    assert render["bgm_source"] == "song" and render["bgm_ref_id"] == songs["owner_ok"]
    assert RENDER_PUBLIC_FIELDS <= set(render)
    rows = raw_rows(db_path, "SELECT * FROM studio_renders WHERE id=?", (render["id"],))
    assert len(rows) == 1 and rows[0]["status"] == "queued"


def test_t3_bgm_upload_rejects_bad_files_and_stores_wav(b3):
    client, headers, db_path, tmp_path = (
        b3["client"], b3["headers"], b3["db_path"], b3["tmp_path"])
    owner = headers["owner"]
    bundle = run(seed_project(owner="owner", title="配乐上传", episodes=2))
    pid = bundle["pid"]

    bad_ext = client.post(
        f"/studio/projects/{pid}/bgm/upload", headers=owner,
        files={"file": ("notes.txt", b"not audio", "text/plain")})
    assert bad_ext.status_code == 422, bad_ext.text
    assert "配乐仅支持" in bad_ext.json()["detail"]

    fake_wav = client.post(
        f"/studio/projects/{pid}/bgm/upload", headers=owner,
        files={"file": ("fake.wav", b"this is not a wav file", "audio/wav")})
    assert fake_wav.status_code == 422, fake_wav.text
    assert "音频文件无效" in fake_wav.json()["detail"]

    wav_data = make_wav_bytes(0.5, rate=16000)
    uploaded = client.post(
        f"/studio/projects/{pid}/bgm/upload", headers=owner,
        files={"file": ("theme.wav", wav_data, "audio/wav")})
    assert uploaded.status_code == 200, uploaded.text
    asset = uploaded.json()
    assert "rel_path" not in asset
    assert "rel_path" not in uploaded.text
    assert asset["kind"] == "audio" and asset["source"] == "upload"
    assert asset["role"] == "bgm" and asset["project_id"] == pid
    assert float(asset["duration_s"]) > 0
    assert asset["has_audio"] == 1
    assert asset["meta"]["mime_type"] == "audio/wav"
    assert asset["meta"]["filename"] == "theme.wav"

    row = raw_rows(db_path, "SELECT * FROM studio_assets WHERE id=?", (asset["id"],))[0]
    assert row["kind"] == "audio" and row["source"] == "upload" and row["role"] == "bgm"
    assert float(row["duration_s"]) > 0 and row["has_audio"] == 1
    meta = json.loads(row["meta_json"])
    assert meta["mime_type"] == "audio/wav" and meta["filename"] == "theme.wav"
    saved_path = storage.resolve_path(row["rel_path"])
    assert saved_path.is_file() and saved_path.read_bytes() == wav_data

    detail = client.get(f"/studio/projects/{pid}/episodes/1/assembly", headers=owner)
    assert detail.status_code == 200, detail.text
    uploaded_bgms = detail.json()["uploaded_bgms"]
    assert [entry["id"] for entry in uploaded_bgms] == [asset["id"]]
    assert uploaded_bgms[0]["meta"]["filename"] == "theme.wav"
    assert "rel_path" not in detail.text
    assert str(tmp_path) not in detail.text


# ===========================================================================
# T4 字幕引擎纯函数与降级
# ===========================================================================

def test_t4_compute_timeline_hard_cut_crossfade_and_validation():
    hard = render_engine.compute_timeline([
        render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=2.0),
        render_engine.RenderClip(shot_no=2, video_path=Path("b.mp4"), edit_duration_s=3.0),
    ])
    assert [entry["shot_no"] for entry in hard] == [1, 2]
    assert [entry["start_s"] for entry in hard] == pytest.approx([0.0, 2.0])
    assert [entry["end_s"] for entry in hard] == pytest.approx([2.0, 5.0])
    assert [entry["duration_s"] for entry in hard] == pytest.approx([2.0, 3.0])
    assert [entry["fade_out_s"] for entry in hard] == [0.0, 0.0]

    crossfade = render_engine.compute_timeline([
        render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=3.0),
        render_engine.RenderClip(shot_no=2, video_path=Path("b.mp4"), edit_duration_s=6.0),
        render_engine.RenderClip(shot_no=3, video_path=Path("c.mp4"), edit_duration_s=3.0),
    ], transition="crossfade", transition_s=0.6)
    # eff_fade = min(0.6, 3/3) = 0.6
    assert crossfade[0]["end_s"] == pytest.approx(3.0)
    assert crossfade[1]["start_s"] == pytest.approx(3.0 - 0.6)
    assert crossfade[1]["end_s"] == pytest.approx(3.0 - 0.6 + 6.0)
    assert crossfade[2]["start_s"] == pytest.approx(crossfade[1]["end_s"] - 0.6)
    assert crossfade[2]["end_s"] == pytest.approx(crossfade[1]["end_s"] - 0.6 + 3.0)
    assert max(entry["end_s"] for entry in crossfade) == pytest.approx(8.4 + 3.0 - 0.6)
    assert [entry["fade_out_s"] for entry in crossfade] == pytest.approx([0.6, 0.6, 0.0])
    assert all(entry["duration_s"] > 0 for entry in crossfade)
    for earlier, later in zip(crossfade, crossfade[1:]):
        assert later["start_s"] >= 0 and later["start_s"] < earlier["end_s"]

    # min_dur / 3 < 0.05 退化为硬切
    degraded_by_short = render_engine.compute_timeline([
        render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=0.12),
        render_engine.RenderClip(shot_no=2, video_path=Path("b.mp4"), edit_duration_s=0.12),
    ], transition="crossfade", transition_s=0.3)
    assert [entry["start_s"] for entry in degraded_by_short] == pytest.approx([0.0, 0.12])
    assert [entry["end_s"] for entry in degraded_by_short] == pytest.approx([0.12, 0.24])
    assert [entry["fade_out_s"] for entry in degraded_by_short] == [0.0, 0.0]

    # transition_s 过小同样退化硬切
    degraded_by_param = render_engine.compute_timeline([
        render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=2.0),
        render_engine.RenderClip(shot_no=2, video_path=Path("b.mp4"), edit_duration_s=2.0),
    ], transition="crossfade", transition_s=0.04)
    assert [entry["start_s"] for entry in degraded_by_param] == pytest.approx([0.0, 2.0])
    assert [entry["fade_out_s"] for entry in degraded_by_param] == [0.0, 0.0]

    single = render_engine.compute_timeline([
        render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=2.5),
    ], transition="crossfade", transition_s=0.3)
    assert single == [{"shot_no": 1, "start_s": 0.0, "end_s": 2.5,
                       "duration_s": 2.5, "fade_out_s": 0.0}]

    assert render_engine.compute_timeline([]) == []
    with pytest.raises(render_engine.RenderError) as invalid_transition:
        render_engine.compute_timeline([
            render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=1.0)],
            transition="wipe")
    assert invalid_transition.value.code == "invalid_transition"
    with pytest.raises(render_engine.RenderError) as invalid_duration:
        render_engine.compute_timeline([
            render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=0)],
        )
    assert invalid_duration.value.code == "invalid_clip"
    with pytest.raises(render_engine.RenderError) as invalid_crossfade:
        render_engine.compute_timeline([
            render_engine.RenderClip(shot_no=1, video_path=Path("a.mp4"), edit_duration_s=1.0),
            render_engine.RenderClip(shot_no=2, video_path=Path("b.mp4"), edit_duration_s=1.0),
        ], transition="crossfade", transition_s=float("nan"))
    assert invalid_crossfade.value.code == "invalid_transition"


def test_t4_build_subtitle_cues_proportion_overrides_and_empty():
    shots = [
        {"shot_no": 1, "dialogue_lines": [
            {"speaker": "阿甲", "text": "你好"},
            {"speaker": "阿乙", "text": "我回来了"},
        ]},
        {"shot_no": 2, "dialogue_lines": [
            {"speaker": "旁白", "text": "第一行\n第二行"},
            {"speaker": "旁白", "text": "   "},
        ]},
        {"shot_no": 3, "dialogue_lines": []},
    ]
    timeline = [
        {"shot_no": 1, "start_s": 0.0, "end_s": 4.0},
        {"shot_no": 2, "start_s": 4.0, "end_s": 7.0},
        {"shot_no": 3, "start_s": 7.0, "end_s": 8.0},
    ]
    cues = render_engine.build_subtitle_cues(shots, timeline)
    assert [cue["index"] for cue in cues] == [1, 2, 3]
    assert [cue["text"] for cue in cues] == ["你好", "我回来了", "第一行\n第二行"]
    assert [cue["speaker"] for cue in cues] == ["阿甲", "阿乙", "旁白"]
    # 第一镜内部边界 0.05s，按字符长度 2:4 分配 3.9s。
    assert cues[0]["start_s"] == pytest.approx(0.05)
    assert cues[0]["end_s"] == pytest.approx(0.05 + 3.9 / 3)
    assert cues[1]["start_s"] == pytest.approx(cues[0]["end_s"])
    assert cues[1]["end_s"] == pytest.approx(3.95)
    assert cues[2]["start_s"] == pytest.approx(4.05)
    assert cues[2]["end_s"] == pytest.approx(6.95)
    assert all(0.05 - 1e-9 <= cue["start_s"] <= cue["end_s"] <= 6.95 + 1e-9 for cue in cues)
    # 不跨镜：前两 cue 都在 0–4，第三 cue 在 4–7。
    assert all(0 <= cue["start_s"] and cue["end_s"] <= 4 for cue in cues[:2])
    assert 4 <= cues[2]["start_s"] and cues[2]["end_s"] <= 7

    overrides = [
        {"start_s": 2.0, "end_s": 3.0, "text": " 后一句 ", "speaker": " 阿乙 "},
        {"start_s": 0.5, "end_s": 1.0, "text": "先一句", "speaker": "阿甲"},
        {"start_s": -1, "end_s": 1.0, "text": "无效负时间"},
        {"start_s": 1.0, "end_s": 1.0, "text": "无效零时长"},
        {"start_s": 1.0, "end_s": 2.0, "text": "   "},
        "not-a-dict",
    ]
    normalized = render_engine.build_subtitle_cues(shots, timeline, overrides=overrides)
    assert [cue["index"] for cue in normalized] == [1, 2]
    assert normalized[0] == {"index": 1, "start_s": 0.5, "end_s": 1.0,
                             "text": "先一句", "speaker": "阿甲"}
    assert normalized[1] == {"index": 2, "start_s": 2.0, "end_s": 3.0,
                             "text": "后一句", "speaker": "阿乙"}
    # 空 overrides 列表回落到台词生成
    assert render_engine.build_subtitle_cues(shots[:1], timeline[:1], overrides=[]) == \
        render_engine.build_subtitle_cues(shots[:1], timeline[:1])
    assert render_engine.build_subtitle_cues([], []) == []
    assert render_engine.build_subtitle_cues(
        [{"shot_no": 1, "dialogue_lines_json": json.dumps([{"text": "JSON 台词", "speaker": "甲"}])}],
        [{"shot_no": 1, "start_s": 0.0, "end_s": 2.0}])[0]["text"] == "JSON 台词"
    short = render_engine.build_subtitle_cues(
        [{"shot_no": 1, "dialogue_lines": [{"text": "太短"}]}],
        [{"shot_no": 1, "start_s": 0.0, "end_s": 0.02}])
    assert len(short) == 1 and short[0]["start_s"] == pytest.approx(0.01)
    assert short[0]["end_s"] == pytest.approx(0.01)
    assert 0.0 <= short[0]["start_s"] <= short[0]["end_s"] <= 0.02


def test_t4_subtitle_timestamp_format_and_srt_to_vtt():
    cues = [
        {"index": 1, "start_s": 0, "end_s": 59.9996, "text": "第一句"},
        {"index": 2, "start_s": 59.9996, "end_s": 3661.234, "text": "第二句\n换行"},
    ]
    srt = render_engine.format_srt(cues)
    assert "00:00:00,000 --> 00:01:00,000" in srt
    assert "00:01:00,000 --> 01:01:01,234" in srt
    assert "第一句" in srt and "第二句\n换行" in srt
    assert srt.startswith("1\n") and "\n\n2\n" in srt
    assert render_engine.format_srt([]) == ""

    vtt = render_engine.format_vtt(cues)
    assert vtt.startswith("WEBVTT\n\n")
    assert "00:00:00.000 --> 00:01:00.000" in vtt
    assert "00:01:00.000 --> 01:01:01.234" in vtt
    assert not re.search(r"\d{2}:\d{2}:\d{2},\d{3}", vtt)
    assert render_engine.format_vtt([]) == "WEBVTT\n\n"

    converted = render_engine.srt_to_vtt(srt)
    assert converted.startswith("WEBVTT\n\n")
    assert "00:00:00.000 --> 00:01:00.000" in converted
    assert "00:01:00.000 --> 01:01:01.234" in converted
    assert not re.search(r"\d{2}:\d{2}:\d{2},\d{3}", converted)
    assert render_engine.srt_to_vtt("") == "WEBVTT\n\n"
    assert render_engine.srt_to_vtt("WEBVTT\n\n1\n00:00:00.000 --> 00:00:01.000\n已转换\n") == \
        "WEBVTT\n\n1\n00:00:00.000 --> 00:00:01.000\n已转换\n"
    assert "\ufeff" not in render_engine.srt_to_vtt("\ufeff" + srt)


def test_t4_render_subtitle_strip_png_styles_and_long_text(tmp_path):
    font_path = render_engine._find_cjk_font()
    if font_path is None:
        for candidate in render_engine.CJK_FONT_CANDIDATES:
            if Path(candidate).is_file():
                font_path = Path(candidate)
                break
    if font_path is None:
        pytest.skip("本机没有可用的中文字体")

    for style in ("default", "cinematic"):
        out_path = tmp_path / f"strip-{style}.png"
        returned = render_engine.render_subtitle_strip_png(
            "字幕测试：你好，世界", width=1280, height=720, style=style,
            font_path=font_path, out_path=out_path)
        assert returned == out_path
        assert out_path.is_file() and out_path.stat().st_size > 0
        with Image.open(out_path) as image:
            assert image.format == "PNG" and image.mode == "RGBA"
            assert image.width == 1280
            assert 0 < image.height <= 720
            alpha = image.getchannel("A")
            low, high = alpha.getextrema()
            assert low == 0, (style, low)
            assert high == 255, (style, high)
            # 底部安全区透明
            last_row = [alpha.getpixel((x, image.height - 1)) for x in range(0, 1280, 64)]
            assert all(value == 0 for value in last_row)
            colors = image.getcolors(maxcolors=image.width * image.height)
            assert colors and len(colors) > 1

    long_out = tmp_path / "strip-long.png"
    long_text = "这是一段非常非常长的中文字幕，用来验证两行折行与尾部省略号不会崩溃。" * 8
    render_engine.render_subtitle_strip_png(
        long_text, width=1280, height=720, style="default",
        font_path=font_path, out_path=long_out)
    with Image.open(long_out) as image:
        assert image.format == "PNG" and image.mode == "RGBA"
        assert image.width == 1280 and 0 < image.height <= 720
    multi_out = tmp_path / "strip-multi.png"
    render_engine.render_subtitle_strip_png(
        "第一行\n第二行\n第三行", width=640, height=360, style="cinematic",
        font_path=font_path, out_path=multi_out)
    with Image.open(multi_out) as image:
        assert image.width == 640 and 0 < image.height <= 360


def test_t4_render_episode_degrades_to_soft_without_font(monkeypatch, tmp_path):
    require_ffmpeg()
    source = make_test_mp4(tmp_path / "source.mp4", duration=0.5, with_audio=True,
                           width=160, height=90, fps=12)
    monkeypatch.setattr(render_engine, "_find_cjk_font", lambda: None)
    clip = render_engine.RenderClip(
        shot_no=1, video_path=source, edit_duration_s=0.5,
        dialogue_lines=[{"speaker": "阿甲", "text": "你好，世界"}])
    result = run(render_engine.render_episode(
        clips=[clip], aspect="16:9", resolution="720P", fps=12,
        subtitle_style="default", subtitle_cues=None,
        work_dir=tmp_path / "work", timeout_s=60.0))
    assert result.effective_subtitle_style == "soft"
    assert FONT_MISSING_WARNING == "当前运行环境未找到中文字体，已降级为软字幕轨并保留 SRT/VTT 下载"
    assert FONT_MISSING_WARNING in result.warnings
    assert result.srt_text and "-->" in result.srt_text and "你好，世界" in result.srt_text
    assert result.vtt_text.startswith("WEBVTT")
    assert result.video_path.is_file()
    meta = storage.probe_video(result.video_path)
    assert meta["width"] == 1280 and meta["height"] == 720
    assert meta["has_audio"] is True
    assert 0.3 <= result.duration_s <= 0.8
    streams = ffprobe_streams(result.video_path)["streams"]
    assert any(stream.get("codec_type") == "subtitle" for stream in streams)
    assert any(stream.get("codec_type") == "audio" for stream in streams)


def test_t4_render_episode_validation_errors(tmp_path):
    async def invalid_empty():
        await render_engine.render_episode(clips=[], work_dir=tmp_path / "empty")

    with pytest.raises(render_engine.RenderError) as excinfo:
        run(invalid_empty())
    assert excinfo.value.code == "invalid_clips"

    clip = render_engine.RenderClip(shot_no=1, video_path=tmp_path / "missing.mp4",
                                    edit_duration_s=1.0)

    async def invalid(kwargs):
        await render_engine.render_episode(clips=[clip], work_dir=tmp_path / "bad", **kwargs)

    for kwargs, expected in (
        ({"aspect": "1:1"}, "invalid_aspect"),
        ({"resolution": "4K"}, "invalid_resolution"),
        ({"transition": "wipe"}, "invalid_transition"),
        ({"subtitle_style": "fancy"}, "invalid_subtitle_style"),
        ({"bgm_volume": 2.0}, "invalid_volume"),
    ):
        with pytest.raises(render_engine.RenderError) as error:
            run(invalid(kwargs))
        assert error.value.code == expected


def test_t4_render_episode_default_burns_subtitles_when_font_available(monkeypatch, tmp_path):
    require_ffmpeg()
    font_path = render_engine._find_cjk_font()
    if font_path is None:
        pytest.skip("本机没有可用的中文字体")
    source = make_test_mp4(tmp_path / "source.mp4", duration=0.4, with_audio=False,
                           width=160, height=90, fps=8)
    clip = render_engine.RenderClip(
        shot_no=1, video_path=source, edit_duration_s=0.4,
        dialogue_lines=[{"speaker": "阿甲", "text": "硬字幕"}])
    result = run(render_engine.render_episode(
        clips=[clip], aspect="16:9", resolution="720P", fps=8,
        subtitle_style="default", subtitle_cues=None,
        work_dir=tmp_path / "work-burn", timeout_s=60.0))
    assert result.effective_subtitle_style == "default"
    assert FONT_MISSING_WARNING not in result.warnings
    assert result.srt_text and "硬字幕" in result.srt_text
    meta = storage.probe_video(result.video_path)
    assert meta["width"] == 1280 and meta["height"] == 720
    streams = ffprobe_streams(result.video_path)["streams"]
    assert any(stream.get("codec_type") == "subtitle" for stream in streams)


# ===========================================================================
# T5 渲染任务闭环
# ===========================================================================

class _HangingProcess:
    def __init__(self):
        self.killed = 0
        self.returncode = None

    async def communicate(self):
        await asyncio.Event().wait()
        return b"", b""

    def kill(self):
        self.killed += 1
        self.returncode = -9

    async def wait(self):
        return self.returncode


def _set_storyboard_status(storyboard_id, owner, status):
    async def update():
        async with store.connection(transaction=True) as db:
            await db.execute(
                "UPDATE studio_storyboards SET status=?, updated_at=? WHERE id=? AND owner=?",
                (status, store.utcnow(), storyboard_id, owner))
    run(update())


def test_t5_render_gates_concurrency_and_delete_conflict(b3):
    client, headers, db_path, state = (
        b3["client"], b3["headers"], b3["db_path"], b3["state"])
    owner = headers["owner"]
    bundle = run(seed_project(owner="owner", title="渲染门禁", episodes=1))
    pid = bundle["pid"]
    storyboard, shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=False, shot_count=1, dialogue_text=None))

    unapproved = client.post(
        f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
        json=render_body())
    assert unapproved.status_code == 409, unapproved.text
    assert "批准" in unapproved.json()["detail"]

    _set_storyboard_status(storyboard["id"], "owner", "approved")
    created = client.post(
        f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
        json=render_body(bgm_source="none", subtitle_style="soft", transition="crossfade",
                         transition_s=0.3, bgm_volume=0.18, bgm_loop=True))
    assert created.status_code == 200, created.text
    render = created.json()
    assert render["id"] in state["scheduled_renders"]
    assert set(render) == RENDER_PUBLIC_FIELDS
    assert render["status"] == "queued"
    assert render["storyboard_id"] == storyboard["id"]
    assert render["project_id"] == pid and render["episode_no"] == 1
    assert render["bgm_source"] == "none" and render["bgm_ref_id"] is None
    assert render["bgm_volume"] == 0.18 and render["subtitle_style"] == "soft"
    assert render["subtitle_asset_id"] is None and render["video_asset_id"] is None
    assert render["duration_s"] is None and render["error_code"] is None
    assert render["error_message"] is None and render["finished_at"] is None
    assert render["created_at"] and render["updated_at"]
    params = render["params"]
    for key in ("resolution", "transition", "transition_s", "bgm_loop",
                "include_shot_audio", "shot_audio_volume", "include_dubbing",
                "dubbing_volume", "subtitle_overrides", "warnings"):
        assert key in params
    assert params["resolution"] == "720P" and params["transition"] == "crossfade"
    assert params["transition_s"] == 0.3 and params["warnings"] == []
    assert state["scheduled_renders"] == [render["id"]]
    queued_row = raw_rows(
        db_path, "SELECT * FROM studio_renders WHERE id=?", (render["id"],))[0]
    assert queued_row["status"] == "queued"

    duplicate = client.post(
        f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
        json=render_body())
    assert duplicate.status_code == 409, duplicate.text
    assert "正在进行" in duplicate.json()["detail"]

    blocked_queued = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_queued.status_code == 409, blocked_queued.text
    assert "在途" in blocked_queued.json()["detail"]

    run(storyboard_store.update_render_status(render["id"], "owner", status="running"))
    blocked_running = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_running.status_code == 409, blocked_running.text
    assert "在途" in blocked_running.json()["detail"]

    run(storyboard_store.update_render_status(render["id"], "owner", status="cancelled"))
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    assert raw_rows(db_path, "SELECT * FROM studio_renders WHERE project_id=?", (pid,)) == []
    assert raw_rows(db_path, "SELECT archived FROM studio_projects WHERE id=?", (pid,))[0][
        "archived"] == 1

    bundle_b = run(seed_project(owner="owner", title="缺视频门禁", episodes=1))
    storyboard_b, shots_b, _ = run(seed_ready_storyboard(
        bundle_b, owner="owner", approved=True, shot_count=1, dialogue_text=None))
    run(storyboard_store.update_shot(shots_b[0]["id"], "owner", video_asset_id=None))
    missing_video = client.post(
        f"/studio/storyboards/{storyboard_b['id']}/renders", headers=owner,
        json=render_body())
    assert missing_video.status_code == 409, missing_video.text
    assert "还没有视频" in missing_video.json()["detail"]
    assert "第 1 镜" in missing_video.json()["detail"]


def test_t5_run_ffmpeg_cancel_and_timeout_fake_process(monkeypatch):
    async def cancel_scenario():
        spawned = []
        proc = _HangingProcess()

        async def fake_spawn(args):
            spawned.append(args)
            return proc

        monkeypatch.setattr(render_engine, "_spawn", fake_spawn)
        cancel_event = asyncio.Event()

        async def trigger():
            await asyncio.sleep(0.02)
            cancel_event.set()

        trigger_task = asyncio.create_task(trigger())
        with pytest.raises(render_engine.RenderCancelledError):
            await render_engine._run_ffmpeg(
                ["ffmpeg", "-nostdin", "-i", "missing"], cancel_event=cancel_event,
                timeout_s=5.0)
        await trigger_task
        assert len(spawned) == 1 and proc.killed == 1

    run(cancel_scenario())

    async def timeout_scenario():
        proc = _HangingProcess()

        async def fake_spawn(args):
            return proc

        monkeypatch.setattr(render_engine, "_spawn", fake_spawn)
        with pytest.raises(render_engine.RenderError) as excinfo:
            await render_engine._run_ffmpeg(
                ["ffmpeg", "-nostdin", "-i", "missing"], cancel_event=None, timeout_s=0.05)
        assert excinfo.value.code == "render_timeout"
        assert proc.killed == 1

    run(timeout_scenario())

    async def pre_cancelled_scenario():
        spawned = []

        async def fake_spawn(args):
            spawned.append(args)
            return _HangingProcess()

        monkeypatch.setattr(render_engine, "_spawn", fake_spawn)
        cancel_event = asyncio.Event()
        cancel_event.set()
        with pytest.raises(render_engine.RenderCancelledError):
            await render_engine._run_ffmpeg(
                ["ffmpeg", "-nostdin"], cancel_event=cancel_event, timeout_s=5.0)
        assert spawned == []

    run(pre_cancelled_scenario())


def test_t5_execute_render_cancel_kills_process_and_marks_cancelled(b3, monkeypatch, tmp_path):
    require_ffmpeg()
    client, headers, db_path = b3["client"], b3["headers"], b3["db_path"]
    owner = headers["owner"]
    source = make_test_mp4(tmp_path / "cancel-source.mp4", duration=0.4, with_audio=True,
                           width=160, height=90, fps=8)
    meta = storage.probe_video(source)
    data = source.read_bytes()
    bundle = run(seed_project(owner="owner", title="取消渲染", episodes=1))
    storyboard, _shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=1, dialogue_text="你好",
        video_datas=[data], video_metas=[meta], edit_duration=0.4))
    created = client.post(
        f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
        json=render_body(subtitle_style="soft"))
    assert created.status_code == 200, created.text
    render_id = created.json()["id"]

    async def scenario():
        spawned = asyncio.Event()
        procs = []

        class HangingProc(_HangingProcess):
            pass

        async def fake_spawn(args):
            proc = HangingProc()
            procs.append(proc)
            spawned.set()
            return proc

        monkeypatch.setattr(render_engine, "_spawn", fake_spawn)
        task = asyncio.create_task(assembly_jobs.execute_render(render_id))
        try:
            await asyncio.wait_for(spawned.wait(), timeout=10)
            cancelled = await assembly_jobs.cancel_render(render_id, "owner")
            assert cancelled["status"] == "running"
            assert cancelled.get("cancel_requested") is True
            assert await asyncio.wait_for(task, timeout=10) is False
        finally:
            if not task.done():
                task.cancel()
        assert len(procs) == 1 and procs[0].killed == 1

    run(scenario())
    row = raw_rows(db_path, "SELECT * FROM studio_renders WHERE id=?", (render_id,))[0]
    assert row["status"] == "cancelled"
    assert row["error_code"] == "cancelled"
    assert row["error_message"] == "本地合成已取消"
    assert row["finished_at"] and row["updated_at"]
    assert row["video_asset_id"] is None and row["duration_s"] is None
    assert raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE item_id=? AND role='render'",
        (render_id,)) == []


def test_t5_execute_render_timeout_marks_failed(b3, monkeypatch, tmp_path):
    require_ffmpeg()
    client, headers, db_path = b3["client"], b3["headers"], b3["db_path"]
    owner = headers["owner"]
    source = make_test_mp4(tmp_path / "timeout-source.mp4", duration=0.4, with_audio=False,
                           width=160, height=90, fps=8)
    meta = storage.probe_video(source)
    data = source.read_bytes()
    bundle = run(seed_project(owner="owner", title="超时渲染", episodes=1))
    storyboard, _shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=1, dialogue_text="你好",
        video_datas=[data], video_metas=[meta], edit_duration=0.4))
    created = client.post(
        f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
        json=render_body(subtitle_style="soft"))
    assert created.status_code == 200, created.text
    render_id = created.json()["id"]

    real_render_episode = render_engine.render_episode

    async def forced_timeout(**kwargs):
        kwargs["timeout_s"] = 0.001
        return await real_render_episode(**kwargs)

    monkeypatch.setattr(render_engine, "render_episode", forced_timeout)
    assert run(assembly_jobs.execute_render(render_id)) is False
    row = raw_rows(db_path, "SELECT * FROM studio_renders WHERE id=?", (render_id,))[0]
    assert row["status"] == "failed"
    assert row["status"] != "running"
    assert row["error_code"] == "render_timeout"
    assert row["error_message"]
    assert row["finished_at"] and row["updated_at"]
    assert row["video_asset_id"] is None
    assert raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE item_id=? AND role='render'",
        (render_id,)) == []


def test_t5_recover_renders_and_recover_studio_jobs(b3, monkeypatch, tmp_path):
    owner = b3["headers"]["owner"]
    db_path = b3["db_path"]
    bundle = run(seed_project(owner="owner", title="恢复渲染", episodes=1))
    storyboard, _shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=1, dialogue_text=None))

    async def create_rows():
        queued = await storyboard_store.create_render(
            storyboard["id"], "owner", status="queued", subtitle_style="default", params={})
        running = await storyboard_store.create_render(
            storyboard["id"], "owner", status="running", subtitle_style="default", params={})
        succeeded = await storyboard_store.create_render(
            storyboard["id"], "owner", status="succeeded", subtitle_style="default", params={})
        return queued["id"], running["id"], succeeded["id"]

    queued_id, running_id, succeeded_id = run(create_rows())
    run(recovery._recover_renders())
    rows = {row["id"]: row for row in raw_rows(db_path, "SELECT * FROM studio_renders")}
    for render_id in (queued_id, running_id):
        assert rows[render_id]["status"] == "failed"
        assert rows[render_id]["error_code"] == "restart_interrupted"
        assert rows[render_id]["error_message"] == "服务重启导致本地合成中断，可重新免费合成"
        assert rows[render_id]["finished_at"] and rows[render_id]["updated_at"]
    assert rows[succeeded_id]["status"] == "succeeded"
    assert rows[succeeded_id]["error_code"] is None

    async def reset_queued():
        async with store.connection(transaction=True) as db:
            await db.execute(
                "UPDATE studio_renders SET status='queued', error_code=NULL, "
                "error_message=NULL, finished_at=NULL WHERE id=?", (succeeded_id,))
    run(reset_queued())
    run(recovery.recover_studio_jobs())
    triggered = raw_rows(
        db_path, "SELECT * FROM studio_renders WHERE id=?", (succeeded_id,))[0]
    assert triggered["status"] == "failed"
    assert triggered["error_code"] == "restart_interrupted"
    assert triggered["error_message"] == "服务重启导致本地合成中断，可重新免费合成"
    assert triggered["finished_at"]

    import database
    no_jobs_db = tmp_path / "no-jobs.db"
    with sqlite3.connect(no_jobs_db) as connection:
        connection.execute(
            """CREATE TABLE studio_renders (
               id TEXT PRIMARY KEY, status TEXT, error_code TEXT, error_message TEXT,
               finished_at TEXT, updated_at TEXT)""")
        connection.execute("INSERT INTO studio_renders(id,status) VALUES('r-q','queued')")
        connection.execute("INSERT INTO studio_renders(id,status) VALUES('r-r','running')")
    with monkeypatch.context() as patch:
        patch.setattr(database, "DB_PATH", str(no_jobs_db))
        run(recovery.recover_studio_jobs())
    recovered = {row["id"]: row for row in raw_rows(no_jobs_db, "SELECT * FROM studio_renders")}
    for render_id in ("r-q", "r-r"):
        assert recovered[render_id]["status"] == "failed"
        assert recovered[render_id]["error_code"] == "restart_interrupted"
        assert recovered[render_id]["error_message"] == "服务重启导致本地合成中断，可重新免费合成"
        assert recovered[render_id]["finished_at"]

    empty_db = tmp_path / "empty-recovery.db"
    with monkeypatch.context() as patch:
        patch.setattr(database, "DB_PATH", str(empty_db))
        run(recovery.recover_studio_jobs())


def test_t5_real_ffmpeg_end_to_end_download_and_subtitles(b3, tmp_path):
    require_ffmpeg()
    client, headers, db_path = b3["client"], b3["headers"], b3["db_path"]
    owner = headers["owner"]

    video_with_audio = make_test_mp4(
        tmp_path / "shot-audio.mp4", duration=1.0, with_audio=True,
        width=160, height=90, fps=12)
    video_silent = make_test_mp4(
        tmp_path / "shot-silent.mp4", duration=1.0, with_audio=False,
        width=160, height=90, fps=12)
    meta_audio = storage.probe_video(video_with_audio)
    meta_silent = storage.probe_video(video_silent)
    assert meta_audio["has_audio"] is True and meta_silent["has_audio"] is False
    assert 0.8 <= meta_audio["duration_s"] <= 1.2

    bundle = run(seed_project(owner="owner", title="真实合成", episodes=1))
    pid = bundle["pid"]
    storyboard, shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=2, dialogue_text="你好，世界",
        tags={}, video_datas=[video_with_audio.read_bytes(), video_silent.read_bytes()],
        video_metas=[meta_audio, meta_silent], edit_duration=1.0))
    dub_asset = run(seed_dub_asset(
        "owner", pid, shots[0]["id"], make_wav_bytes(0.4, frequency=550.0),
        storyboard_id=storyboard["id"], line_index=0, speaker="阿甲", text="你好，世界",
        version_no=1, selected=True, duration_s=0.4))
    assert dub_asset["role"] == "dub"

    bgm_wav = make_wav_bytes(0.6, frequency=330.0)
    uploaded_bgm = client.post(
        f"/studio/projects/{pid}/bgm/upload", headers=owner,
        files={"file": ("bgm.wav", bgm_wav, "audio/wav")})
    assert uploaded_bgm.status_code == 200, uploaded_bgm.text
    bgm_id = uploaded_bgm.json()["id"]

    created = client.post(
        f"/studio/storyboards/{storyboard['id']}/renders", headers=owner,
        json=render_body(
            bgm_source="upload", bgm_ref_id=bgm_id, bgm_volume=0.18,
            subtitle_style="soft", resolution="720P", transition="crossfade",
            transition_s=0.3, bgm_loop=True, include_shot_audio=True,
            shot_audio_volume=1.0, include_dubbing=True, dubbing_volume=1.0,
            subtitle_overrides=None))
    assert created.status_code == 200, created.text
    render_id = created.json()["id"]
    assert created.json()["status"] == "queued"
    assert run(assembly_jobs.execute_render(render_id)) is True

    detail = client.get(f"/studio/renders/{render_id}", headers=owner)
    assert detail.status_code == 200, detail.text
    render = detail.json()
    assert RENDER_PUBLIC_FIELDS <= set(render)
    assert render["status"] == "succeeded"
    assert render["video_asset_id"] and render["duration_s"] > 0
    assert render["subtitle_asset_id"] == f"srt:{render_id}"
    assert render["error_code"] is None and render["finished_at"]
    params = render["params"]
    for key in ("warnings", "effective_subtitle_style", "resolution", "transition",
                "stats_recorded"):
        assert key in params
    assert isinstance(params["warnings"], list)
    assert params["effective_subtitle_style"] == "soft"
    assert params["resolution"] == "720P" and params["transition"] == "crossfade"
    assert params["stats_recorded"] in (True, False)
    assert params.get("subtitle_rel_path")

    asset_row = raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE id=?", (render["video_asset_id"],))[0]
    assert asset_row["kind"] == "video" and asset_row["role"] == "render"
    assert asset_row["item_id"] == render_id and asset_row["version_no"] == 1
    assert asset_row["source"] == "generated" and asset_row["archived"] == 0
    assert json.loads(asset_row["meta_json"])["mime_type"] == "video/mp4"
    render_path = storage.resolve_path(asset_row["rel_path"])
    assert render_path.is_file() and render_path.stat().st_size > 0
    meta = storage.probe_video(render_path)
    assert meta["width"] == 1280 and meta["height"] == 720
    assert meta["has_audio"] is True
    assert 1.3 <= float(render["duration_s"]) <= 2.0
    streams = ffprobe_streams(render_path)["streams"]
    assert any(stream.get("codec_type") == "subtitle" for stream in streams)
    assert any(stream.get("codec_type") == "audio" for stream in streams)

    downloaded = client.get(f"/studio/renders/{render_id}/download", headers=owner)
    assert downloaded.status_code == 200
    assert downloaded.headers.get("content-type", "").startswith("video/mp4")
    assert downloaded.headers.get("cache-control") == "private, no-store"
    assert len(downloaded.content) > 0
    assert b"ftyp" in downloaded.content[:64]
    assert downloaded.content == render_path.read_bytes()

    srt = client.get(f"/studio/renders/{render_id}/subtitle?format=srt", headers=owner)
    assert srt.status_code == 200, srt.text
    assert srt.headers.get("content-type", "").startswith("text/plain")
    assert srt.headers.get("cache-control") == "private, no-store"
    assert "-->" in srt.text and "你好，世界" in srt.text
    assert re.search(r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}", srt.text)

    vtt = client.get(f"/studio/renders/{render_id}/subtitle?format=vtt", headers=owner)
    assert vtt.status_code == 200, vtt.text
    assert vtt.headers.get("content-type", "").startswith("text/vtt")
    assert vtt.text.startswith("WEBVTT")
    assert "你好，世界" in vtt.text
    assert re.search(r"\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}", vtt.text)
    assert not re.search(r"\d{2}:\d{2}:\d{2},\d{3}", vtt.text)


# ===========================================================================
# T6 WO3e 节奏统计幂等
# ===========================================================================

def test_t6_stats_accumulate_idempotent_and_failure_keeps_render(b3, monkeypatch, tmp_path):
    require_ffmpeg()
    client, headers, db_path = b3["client"], b3["headers"], b3["db_path"]
    owner = headers["owner"]
    tiny = make_test_mp4(tmp_path / "stats.mp4", duration=0.4, with_audio=True,
                         width=160, height=90, fps=8)
    tiny_data = tiny.read_bytes()
    tiny_meta = storage.probe_video(tiny)

    async def fake_render_episode(*, work_dir, **kwargs):
        target = Path(work_dir) / "fake-render.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(tiny_data)
        return render_engine.RenderResult(
            video_path=target, duration_s=float(tiny_meta["duration_s"]),
            width=int(tiny_meta["width"]), height=int(tiny_meta["height"]),
            fps=float(tiny_meta.get("fps") or 8), has_audio=bool(tiny_meta.get("has_audio")),
            srt_text="", vtt_text="", effective_subtitle_style="none", warnings=[])

    monkeypatch.setattr(render_engine, "render_episode", fake_render_episode)
    calls = []
    real_accumulate = kb_stats.accumulate

    async def spy_accumulate(username, shots_by_scene_type):
        calls.append({
            "owner": username,
            "groups": {scene: [shot.get("id") for shot in shots]
                       for scene, shots in shots_by_scene_type.items()},
        })
        return await real_accumulate(username, shots_by_scene_type)

    monkeypatch.setattr(kb_stats, "accumulate", spy_accumulate)

    bundle = run(seed_project(owner="owner", title="节奏统计", episodes=1))
    _sb, shots, _videos = run(seed_ready_storyboard(
        bundle, owner="owner", approved=True, shot_count=2, dialogue_text="台词",
        tags={"scene_type": "dialogue"}, video_datas=[tiny_data, tiny_data],
        video_metas=[tiny_meta, tiny_meta], edit_duration=0.4))

    def create_render_for(storyboard_id):
        response = client.post(
            f"/studio/storyboards/{storyboard_id}/renders", headers=owner,
            json=render_body(subtitle_style="none"))
        assert response.status_code == 200, response.text
        return response.json()["id"]

    def stats_row():
        rows = raw_rows(
            db_path, "SELECT * FROM studio_stats WHERE owner='owner' AND scene_type='dialogue'")
        return rows[0] if rows else None

    first_id = create_render_for(_sb["id"])
    assert run(assembly_jobs.execute_render(first_id)) is True
    first = client.get(f"/studio/renders/{first_id}", headers=owner).json()
    assert first["status"] == "succeeded"
    assert first["params"]["stats_recorded"] is True
    assert len(calls) == 1 and calls[0]["owner"] == "owner"
    assert set(calls[0]["groups"]) == {"dialogue"}
    assert set(calls[0]["groups"]["dialogue"]) == {shot["id"] for shot in shots}
    assert len(calls[0]["groups"]["dialogue"]) == 2
    row = stats_row()
    assert row is not None and row["episodes"] == 1 and row["shots"] == 2
    assert "dialogue" in kb_schema.CONTENT_SCENE_TYPES

    second_id = create_render_for(_sb["id"])
    assert run(assembly_jobs.execute_render(second_id)) is True
    second = client.get(f"/studio/renders/{second_id}", headers=owner).json()
    assert second["status"] == "succeeded"
    assert len(calls) == 1
    row = stats_row()
    assert row["episodes"] == 1 and row["shots"] == 2
    assert raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE item_id=? AND role='render'",
        (second_id,))[0]["kind"] == "video"

    # 统计失败：成片仍成功，warnings 追加提示，stats_recorded 保持 False。
    bundle_fail = run(seed_project(owner="owner", title="统计失败", episodes=1))
    sb_fail, _shots_fail, _ = run(seed_ready_storyboard(
        bundle_fail, owner="owner", approved=True, shot_count=1, dialogue_text="台词",
        tags={"scene_type": "dialogue"}, video_datas=[tiny_data],
        video_metas=[tiny_meta], edit_duration=0.4))
    failed_calls = []

    async def failing_accumulate(username, shots_by_scene_type):
        failed_calls.append(username)
        raise RuntimeError("stats backend down")

    monkeypatch.setattr(kb_stats, "accumulate", failing_accumulate)
    third_id = create_render_for(sb_fail["id"])
    assert run(assembly_jobs.execute_render(third_id)) is True
    third = client.get(f"/studio/renders/{third_id}", headers=owner)
    assert third.status_code == 200, third.text
    third_body = third.json()
    assert third_body["status"] == "succeeded"
    assert third_body["video_asset_id"]
    assert third_body["params"]["stats_recorded"] is False
    assert STATS_FAILURE_WARNING in third_body["params"]["warnings"]
    assert failed_calls == ["owner"]
    stored = raw_rows(
        db_path, "SELECT params_json FROM studio_renders WHERE id=?", (third_id,))[0]
    stored_params = json.loads(stored["params_json"])
    assert stored_params["stats_recorded"] is False
    assert STATS_FAILURE_WARNING in stored_params["warnings"]
    row = stats_row()
    assert row["episodes"] == 1 and row["shots"] == 2


# ===========================================================================
# T7 前端纯 JS 仿真
# ===========================================================================

def probe_frontend(script):
    if not (ROOT / "frontend/node_modules/typescript/lib/typescript.js").is_file():
        pytest.skip("frontend dependencies unavailable: typescript")
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    result = subprocess.run(
        ["node", "-e", DRIVER + "\n(async()=>{\n" + script
         + "\n})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});", str(ROOT)],
        cwd=ROOT, capture_output=True, text=True, check=False, timeout=40,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "null")


JS_ASSEMBLY_HELPERS = r"""
const plain=node=>Array.isArray(node)?node.map(plain).join(''):node==null||typeof node==='boolean'?'':typeof node==='object'?plain(node.props?.children):String(node);
const buttons=(inst,text)=>all(inst.tree,n=>n.type==='button'&&plain(n).includes(text));
const pulses=()=>[...env.timers.values()].filter(t=>t.delay===5000).length;
const s={};
function install(routes){
 s.calls=[];s.requests=[];
 const core=async(url,init={})=>{
  const method=(init.method??'GET').toUpperCase();
  s.calls.push(method+' '+url);
  let body;let isFormData=false;let formEntries=[];
  if(typeof init.body==='string'&&init.body.length)body=JSON.parse(init.body);
  if(typeof FormData!=='undefined'&&init.body instanceof FormData){
   isFormData=true;
   for(const [key,value] of init.body.entries()){
    formEntries.push([key,typeof value==='string'?value:(value&&value.name?{name:value.name,type:value.type,size:value.size}:String(value))]);
   }
   body={formData:true,entries:formEntries};
  }
  s.requests.push({method,url,body,headers:init.headers??{},cache:init.cache,signal:init.signal,isFormData,formEntries});
  const path=url.split('?')[0];
  const handler=routes[method+' '+path]??routes[method+' *']??routes['* '+path]??routes['*'];
  if(!handler)return {ok:false,status:404,json:async()=>({detail:'Not Found'})};
  const value=typeof handler==='function'?await handler({url,method,body,init}):handler;
  if(value&&typeof value==='object'&&value.__status)return {ok:false,status:value.__status,json:async()=>({detail:value.detail||'请求失败'})};
  return {ok:true,status:200,json:async()=>clone(value),blob:async()=>new Blob([])};
 };
 auth.apiFetch=core;
 agents.apiJson=async(url,init={})=>{
  const response=await core(url,init);
  const data=await response.json().catch(()=>null);
  if(!response.ok){const detail=data?.detail??data?.error;throw new ApiError(typeof detail==='string'?detail:response.status===404?'内容不存在或暂未公开。':'请求未完成（'+response.status+'），请重试。',response.status);}
  if(data===null)throw new Error('服务器未返回完整数据，请重试。');
  return data;
 };
}
const project={id:'project',title:'成片项目',aspect:'16:9',brain_provider:'qwen',created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00',source_kind:null};
const stageProps=extra=>({project,owner:env.owner,busy:false,onBusyChange:()=>{},onChanged:async()=>{},onSelectStage:()=>{},...extra});
const LINE={speaker:'阿甲',speaker_item_id:'item-a',text:'有人吗',role:'dialogue',direction:''};
function makeShot(no,opts={}){
 return {id:opts.id??('shot-'+no),storyboard_id:opts.storyboard_id??'sb-1',shot_no:no,edit_duration_s:opts.edit_duration_s??2.5,
  dialogue_lines:opts.dialogue_lines??[LINE],dubs:opts.dubs??[],dub_jobs:opts.dub_jobs??[],status:opts.status??'video_ready',
  video_asset_id:opts.video_asset_id===undefined?('video-'+no):opts.video_asset_id};
}
function makeRender(id,opts={}){
 const params=opts.params??{resolution:opts.resolution??'720P',transition:opts.transition??'cut',transition_s:opts.transition_s??0.3,warnings:opts.warnings??[],effective_subtitle_style:opts.effective_subtitle_style??opts.subtitle_style??'soft',stats_recorded:opts.stats_recorded??true};
 return {id,storyboard_id:opts.storyboard_id??'sb-1',project_id:'project',episode_no:opts.episode_no??1,status:opts.status??'succeeded',
  bgm_source:opts.bgm_source??'none',bgm_ref_id:opts.bgm_ref_id??null,bgm_volume:opts.bgm_volume??0.18,
  subtitle_style:opts.subtitle_style??'soft',subtitle_asset_id:opts.subtitle_asset_id??null,
  video_asset_id:opts.video_asset_id===undefined?('video-'+id):opts.video_asset_id,
  duration_s:opts.duration_s===undefined?2:opts.duration_s,error_code:opts.error_code??null,error_message:opts.error_message??null,
  params,created_at:opts.created_at??'2026-01-01 00:00:00',updated_at:opts.updated_at??'2026-01-01 00:00:00',finished_at:opts.finished_at??null};
}
function makeDetail(opts={}){
 const shotList=opts.shots??(opts.missingVideos?[makeShot(1),makeShot(2,{video_asset_id:null})]:[makeShot(1),makeShot(2)]);
 const storyboard=opts.storyboard===false?null:{id:opts.storyboardId??'sb-1',status:opts.storyboardStatus??(opts.approved===false?'ready':'approved'),episode_no:1,aspect:'16:9',tags:{scene_type:'dialogue'},shots:shotList};
 return {episode:{no:1,id:'ep-1',title:opts.title??'第一集',est_seconds:120},aspect:'16:9',setup:null,storyboard,
  ready_to_render:opts.ready===undefined?true:opts.ready,all_videos_ready:opts.allVideos===undefined?true:opts.allVideos,
  missing_video_shots:opts.missingVideos??[],missing_voice_characters:opts.missingVoices??[],
  uploaded_bgms:opts.uploadedBgms??[],renders:opts.renders??[],active_render:opts.active_render??null,inflight:opts.inflight??false};
}
function makeOverview(opts={}){
 const all=[
  {episode_no:1,title:'第一集',est_seconds:120,storyboard_id:'sb-1',storyboard_status:'approved',shot_count:2,video_count:2,approved:true,dub_line_count:1,dubbed_count:0,render_count:0,latest_render:null},
  {episode_no:2,title:'第二集',est_seconds:90,storyboard_id:'sb-2',storyboard_status:'approved',shot_count:1,video_count:1,approved:true,dub_line_count:0,dubbed_count:0,render_count:0,latest_render:null}];
 return {aspect:'16:9',episodes:all.slice(0,opts.episodes??2)};
}
const baseRoutes=()=>({
 'GET /api/studio/projects/project/assembly':()=>s.overview??makeOverview(),
 'GET /api/studio/projects/project/bgm/songs':()=>s.songs??[],
 'GET /api/studio/projects/project/episodes/1/assembly':()=>s.detail1??makeDetail(),
 'GET /api/studio/projects/project/episodes/2/assembly':()=>s.detail2??makeDetail({shots:[makeShot(3)],ready:true,allVideos:true}),
 'GET /api/studio/projects/project/assets':()=>[]
});
"""


def test_t7_lib_assembly_request_shapes_and_helpers():
    assert probe_frontend(r"""
const lib=load('lib/studio-assembly.ts');
const requests=[];
const controller=new AbortController();
agents.apiJson=async(url,init={})=>{
 const method=(init.method??'GET').toUpperCase();
 let body;let isFormData=false;let formEntries=[];
 if(typeof init.body==='string'&&init.body.length)body=JSON.parse(init.body);
 if(typeof FormData!=='undefined'&&init.body instanceof FormData){
  isFormData=true;
  for(const [key,value] of init.body.entries())formEntries.push([key,typeof value==='string'?value:(value&&value.name?value.name:String(value))]);
  body={formData:true,entries:formEntries};
 }
 requests.push({method,url,body,headers:init.headers??{},isFormData,formEntries,cache:init.cache,signal:init.signal});
 return {id:'ok'};
};
const input={bgm_source:'song',bgm_ref_id:'song-1',bgm_volume:0.18,subtitle_style:'default',resolution:'720P',transition:'cut',transition_s:0.3,bgm_loop:true,include_shot_audio:true,shot_audio_volume:1,include_dubbing:true,dubbing_volume:1,subtitle_overrides:null};
const file=new File([new Uint8Array([1,2,3])],'bgm.wav',{type:'audio/wav'});
await lib.getAssemblyOverview('p 1',controller.signal);
await lib.getEpisodeAssembly('p 1',2,controller.signal);
await lib.quoteAssemblyDubbing('sb 1',{shot_ids:null,overwrite:true},controller.signal);
await lib.startAssemblyDubbing('sb 1','q 1',controller.signal);
await lib.selectShotDubbing('shot 1',null,2,controller.signal);
await lib.listAssemblyBgmSongs('p 1',controller.signal);
await lib.uploadAssemblyBgm('p 1',file,controller.signal);
await lib.createAssemblyRender('sb 1',input,controller.signal);
await lib.getAssemblyRender('r 1',controller.signal);
await lib.cancelAssemblyRender('r 1',controller.signal);
assert.equal(lib.assemblyDownloadUrl('r 1'),'/api/studio/renders/r%201/download');
assert.equal(lib.assemblySubtitleUrl('r 1','vtt'),'/api/studio/renders/r%201/subtitle?format=vtt');
assert.equal(lib.assemblySubtitleUrl('r 1'),'/api/studio/renders/r%201/subtitle?format=srt');
assert.equal(requests.length,10);
const header=(item,name)=>{const key=Object.keys(item.headers).find(k=>k.toLowerCase()===name);return key===undefined?undefined:item.headers[key];};
const expected=[
 ['GET','/api/studio/projects/p%201/assembly',undefined],
 ['GET','/api/studio/projects/p%201/episodes/2/assembly',undefined],
 ['POST','/api/studio/storyboards/sb%201/dubbing/quote',{shot_ids:null,overwrite:true}],
 ['POST','/api/studio/storyboards/sb%201/dubbing/start',{quote_id:'q 1'}],
 ['POST','/api/studio/shots/shot%201/dubbing/select',{asset_id:null,line_index:2}],
 ['GET','/api/studio/projects/p%201/bgm/songs',undefined],
 ['POST','/api/studio/projects/p%201/bgm/upload',undefined],
 ['POST','/api/studio/storyboards/sb%201/renders',input],
 ['GET','/api/studio/renders/r%201',undefined],
 ['POST','/api/studio/renders/r%201/cancel',undefined]];
expected.forEach(([method,url,body],index)=>{
 const item=requests[index];
 assert.equal(item.method,method,String(index));
 assert.equal(item.url,url,String(index));
 if(index===6){
  assert.equal(item.isFormData,true,String(index));
  assert.equal(header(item,'content-type'),undefined,String(index));
  assert.deepEqual(item.formEntries,[['file','bgm.wav']],String(index));
  assert.equal(item.body.formData,true,String(index));
 }else{
  assert.equal(item.isFormData,false,String(index));
  assert.deepEqual(item.body,body,String(index));
  if(method==='POST')assert.equal(header(item,'content-type'),'application/json',String(index));
  else assert.equal(header(item,'content-type'),undefined,String(index));
 }
 assert.equal(item.signal===controller.signal,true,String(index));
});
assert.equal(requests[0].cache,'no-store');
assert.equal(requests[1].cache,'no-store');
assert.equal(requests[5].cache,'no-store');
assert.equal(requests[8].cache,'no-store');
assert.equal(requests[2].cache,undefined);
assert.equal(requests[9].cache,undefined);
assert.equal(lib.assemblyStatusLabel('queued'),'排队中');
assert.equal(lib.assemblyStatusLabel('running'),'合成中');
assert.equal(lib.assemblyStatusLabel('succeeded'),'已完成');
assert.equal(lib.assemblyStatusLabel('failed'),'合成失败');
assert.equal(lib.assemblyStatusLabel('cancelled'),'已取消');
assert.equal(lib.assemblySubtitleStyleLabel('default'),'默认硬字幕');
assert.equal(lib.assemblySubtitleStyleLabel('cinematic'),'电影极简硬字幕');
assert.equal(lib.assemblySubtitleStyleLabel('soft'),'软字幕');
assert.equal(lib.assemblySubtitleStyleLabel('none'),'无字幕');
assert.equal(lib.assemblyBgmSourceLabel('none'),'无配乐');
assert.equal(lib.assemblyBgmSourceLabel('song'),'写歌工坊');
assert.equal(lib.assemblyBgmSourceLabel('upload'),'本地上传');
assert.equal(lib.assemblyTransitionLabel('cut'),'硬切');
assert.equal(lib.assemblyTransitionLabel('crossfade'),'叠化');
assert.equal(lib.assemblyResolutionLabel('720p'),'720P');
assert.equal(lib.assemblyResolutionLabel('1080P'),'1080P');
assert.equal(lib.assemblyErrorCodeLabel('restart_interrupted'),'服务重启导致本地合成中断，可重新免费合成');
assert(lib.assemblyErrorCodeLabel('render_timeout').includes('超时'));
assert(lib.assemblyErrorCodeLabel('ffmpeg_failed').includes('ffmpeg'));
assert.equal(lib.assemblyErrorCodeLabel('cancelled'),'合成已取消');
assert.equal(lib.formatAssemblyMoney(1.2),'¥1.2000');
assert.equal(lib.formatAssemblyMoney(0),'¥0.0000');
assert.equal(typeof lib.formatAssemblyDate('2026-01-01 00:00:00'),'string');
assert.equal(lib.assemblyInflight(null),false);
assert.equal(lib.assemblyInflight(undefined),false);
assert.equal(lib.assemblyInflight({inflight:true}),true);
assert.equal(lib.assemblyInflight({inflight:false,active_render:null,renders:[]}),false);
assert.equal(lib.assemblyInflight({inflight:false,active_render:{status:'running'},renders:[]}),true);
assert.equal(lib.assemblyInflight({inflight:false,active_render:{status:'queued'},renders:[]}),true);
assert.equal(lib.assemblyInflight({inflight:false,active_render:null,renders:[{status:'queued'}]}),true);
assert.equal(lib.assemblyInflight({inflight:false,active_render:null,renders:[{status:'running'}]}),true);
assert.equal(lib.assemblyInflight({inflight:false,active_render:{status:'succeeded'},renders:[{status:'succeeded'},{status:'failed'}]}),false);
process.stdout.write(JSON.stringify(true));
""") is True


def test_t7_workbench_tab_mounts_assembly_stage():
    assert probe_frontend(JS_ASSEMBLY_HELPERS + r"""
const access={enabled:true,caps:{daily_cny:100,max_quote_cny:20,brain_monthly_usd:40,brain_month_used_usd:0,inflight:{wan:1,seedance:1}},today:{committed_cny:0,remaining_cny:100}};
s.overview=makeOverview();s.songs=[];s.detail1=makeDetail();
install({...baseRoutes(),
 'GET /api/studio/access':access,
 'GET /api/studio/projects/project':project,
 'GET /api/studio/projects/project/jobs':[],
 'GET /api/studio/brain/providers':[{id:'claude',label:'Claude',available:false,reason:'未配置'},{id:'qwen',label:'千问',available:true,model:'qwen3.8-max'},{id:'deepseek',label:'DeepSeek',available:true,model:'deepseek-flash'}],
 'GET /api/studio/projects/project/review-provider':{review_provider:'qwen',brain_provider:'qwen',same_as_director:true}});
const page=mount(load('components/studio/StudioWorkbench.tsx').AccountStudioWorkbench,{id:'project',owner:env.owner,embedded:true});
await flush();
const tabs=()=>all(page.tree,n=>n.type==='button'&&n.props?.role==='tab');
assert.equal(tabs().length,5);
assert.equal(tabs()[3].props['aria-selected'],true);
assert(!named(page,'AssemblyStage'));
tabs()[4].props.onClick();await flush();
assert.equal(tabs()[4].props['aria-selected'],true);
const stageEl=named(page,'AssemblyStage');assert(stageEl);
assert.equal(stageEl.props.project.id,'project');
assert.equal(stageEl.props.owner,env.owner);
assert.equal(stageEl.props.busy,false);
assert.equal(typeof stageEl.props.onSelectStage,'function');
assert.equal(typeof stageEl.props.onChanged,'function');
assert.equal(typeof stageEl.props.onBusyChange,'function');
stageEl.props.onSelectStage(1);await flush();
assert.equal(tabs()[1].props['aria-selected'],true);
assert(named(page,'CastingStage'));
assert(!named(page,'AssemblyStage'));
tabs()[2].props.onClick();await flush();
assert.equal(tabs()[2].props['aria-selected'],true);
assert(named(page,'StoryboardStage'));
tabs()[3].props.onClick();await flush();
assert.equal(tabs()[3].props['aria-selected'],true);
assert(named(page,'ClipComposer'));
page.close();
process.stdout.write(JSON.stringify(true));
""") is True


def test_t7_assembly_stage_polling_visibility_and_episode_switch():
    assert probe_frontend(JS_ASSEMBLY_HELPERS + r"""
const Stage=load('components/studio/AssemblyStage.tsx').default;
s.overview=makeOverview();s.songs=[];
s.detail1=makeDetail({inflight:true,active_render:null,renders:[]});
s.detail2=makeDetail({shots:[makeShot(3)],ready:true,allVideos:true});
install(baseRoutes());
let stage=mount(Stage,stageProps());await flush();
const detailCalls=()=>s.calls.filter(x=>x==='GET /api/studio/projects/project/episodes/1/assembly').length;
assert.equal(s.calls.filter(x=>x==='GET /api/studio/projects/project/assembly').length,1);
assert.equal(s.calls.filter(x=>x==='GET /api/studio/projects/project/bgm/songs').length,1);
assert.equal(detailCalls(),1);
assert.equal(pulses(),1);
await timer(5000);
assert.equal(detailCalls(),2);
assert.equal(pulses(),1);
document.hidden=true;
for(const fn of env.listeners.get('visibilitychange')??[])fn();
await flush();
assert.equal(pulses(),0);
const beforeVisible=detailCalls();
document.hidden=false;
for(const fn of env.listeners.get('visibilitychange')??[])fn();
await flush();
assert.equal(pulses(),1);
assert.equal(detailCalls(),beforeVisible+1);
s.detail1=makeDetail({inflight:false,active_render:null,renders:[]});
await timer(5000);
assert.equal(pulses(),0);
assert.equal(detailCalls(),beforeVisible+2);
stage.close();
assert.equal(env.timers.size,0);

s.detail1=makeDetail({inflight:false,active_render:null,renders:[]});
install(baseRoutes());
stage=mount(Stage,stageProps());await flush();
assert.equal(pulses(),0);
stage.close();

s.detail1=makeDetail();
s.detail2=makeDetail({shots:[makeShot(3)],ready:true,allVideos:true});
install(baseRoutes());
stage=mount(Stage,stageProps());await flush();
const ep1=buttons(stage,'第 1 集')[0];const ep2=buttons(stage,'第 2 集')[0];
assert(ep1&&ep2);
assert.equal(ep1.props['aria-pressed'],true);
assert.equal(ep2.props['aria-pressed'],false);
assert(plain(stage.tree).includes('第 1 镜'));
assert(!plain(stage.tree).includes('第 3 镜'));
ep2.props.onClick();await flush();
assert.equal(s.calls.filter(x=>x==='GET /api/studio/projects/project/episodes/2/assembly').length,1);
assert.equal(buttons(stage,'第 2 集')[0].props['aria-pressed'],true);
assert.equal(buttons(stage,'第 1 集')[0].props['aria-pressed'],false);
assert(plain(stage.tree).includes('第 3 镜'));
assert(!plain(stage.tree).includes('第 1 镜'));
stage.close();
process.stdout.write(JSON.stringify(true));
""") is True


def test_t7_assembly_stage_gates_and_dubbing_quote_dialog():
    assert probe_frontend(JS_ASSEMBLY_HELPERS + r"""
const Stage=load('components/studio/AssemblyStage.tsx').default;
s.overview=makeOverview();s.songs=[];

// 1) 无分镜
s.detail1=makeDetail({storyboard:false,ready:false,allVideos:false,missingVideos:[]});
install(baseRoutes());
let stages=[];
let stage=mount(Stage,stageProps({onSelectStage:i=>stages.push(i)}));await flush();
assert(plain(stage.tree).includes('这一集还没有分镜'));
let go=buttons(stage,'前往 ③分镜')[0];assert(go);go.props.onClick();await flush();
assert.deepEqual(stages,[2]);
stage.close();

// 2) 缺视频
s.detail1=makeDetail({approved:true,ready:false,allVideos:false,missingVideos:[2]});
install(baseRoutes());
stages=[];
stage=mount(Stage,stageProps({onSelectStage:i=>stages.push(i)}));await flush();
assert(plain(stage.tree).includes('缺少视频的镜头：第 2 镜'));
go=buttons(stage,'前往 ③分镜')[0];assert(go);go.props.onClick();await flush();
assert.deepEqual(stages,[2]);
stage.close();

// 3) 全视频但未批准
s.detail1=makeDetail({approved:false,ready:false,allVideos:true});
install({...baseRoutes(),
 'POST /api/studio/storyboards/sb-1/approve':()=>{s.detail1=makeDetail({approved:true,ready:true,allVideos:true});return {storyboard:{id:'sb-1',status:'approved'}};}});
stages=[];
stage=mount(Stage,stageProps({onSelectStage:i=>stages.push(i)}));await flush();
assert(plain(stage.tree).includes('分镜尚未批准'));
assert(buttons(stage,'前往 ③分镜')[0]);
const approve=buttons(stage,'批准分镜')[0];assert(approve);approve.props.onClick();await flush();
const approveReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/approve');
assert(approveReq);
assert(plain(stage.tree).includes('分镜已批准'));
stage.close();

// 4) 缺声线角色
s.detail1=makeDetail({approved:true,ready:false,allVideos:true,missingVoices:[{id:'item-a',name:'阿甲'}]});
install(baseRoutes());
stages=[];
stage=mount(Stage,stageProps({onSelectStage:i=>stages.push(i)}));await flush();
assert(plain(stage.tree).includes('阿甲'));
assert(plain(stage.tree).includes('尚未在「②定妆」配置声线'));
assert(buttons(stage,'报价生成配音')[0].props.disabled);
const toCasting=buttons(stage,'前往 ②定妆')[0];assert(toCasting);toCasting.props.onClick();await flush();
assert.deepEqual(stages,[1]);
stage.close();

// 5) 配音报价弹窗与确认
s.detail1=makeDetail({approved:true,ready:true,allVideos:true});
const quote={id:'q-dub',kind:'assembly_dubbing',items:[
 {shot_id:'shot-1',shot_no:1,line_index:0,speaker:'阿甲',text:'有人吗',engine:'cosyvoice',est:0.01,currency:'CNY'},
 {shot_id:'shot-2',shot_no:2,line_index:0,speaker:'阿乙',text:'我回来了',engine:'cosyvoice',est:0.02,currency:'CNY'}],
 total:0.03,currency:'CNY',expires_at:new Date(Date.now()+15*60*1000).toISOString()};
let started=0;
install({...baseRoutes(),
 'POST /api/studio/storyboards/sb-1/dubbing/quote':()=>quote,
 'POST /api/studio/storyboards/sb-1/dubbing/start':()=>{started++;s.detail1=makeDetail({approved:true,ready:true,allVideos:true,inflight:true});return s.detail1;}});
stage=mount(Stage,stageProps());await flush();
const overwrite=id(stage,'重新生成已有配音');assert(overwrite);
overwrite.props.onChange({target:{checked:true}});await flush();
assert.equal(id(stage,'重新生成已有配音').props.checked,true);
const quoteBtn=buttons(stage,'报价生成配音')[0];assert(quoteBtn);assert(!quoteBtn.props.disabled);
quoteBtn.props.onClick();await flush();
const quoteReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/dubbing/quote');
assert(quoteReq);
assert.deepEqual(quoteReq.body,{shot_ids:null,overwrite:true});
const dialogEl=named(stage,'AssemblyQuoteDialog');assert(dialogEl);
assert.equal(dialogEl.props.quote.id,'q-dub');
const Dialog=load('components/studio/AssemblyQuoteDialog.tsx').default;
const dialog=mount(Dialog,dialogEl.props);await flush();
const bd=named(dialog,'BreakdownDialog');assert(bd);
assert.equal(bd.props.title,'确认角色配音报价');
assert.equal(bd.props.confirmLabel,'确认生成配音');
assert.equal(bd.props.disabled,false);
const dialogText=plain(dialog.tree);
assert(dialogText.includes('第 1 镜 · 第 1 句'));
assert(dialogText.includes('有人吗'));
assert(dialogText.includes('我回来了'));
assert(dialogText.includes('预估 ¥0.0100'));
assert(dialogText.includes('预估 ¥0.0200'));
assert(dialogText.includes('预估总价 ¥0.0300'));
assert(dialogText.includes('报价剩余有效时间'));
assert.equal([...env.timers.values()].filter(t=>t.delay===1000).length,1);
await bd.props.onConfirm();await flush();
const startReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/dubbing/start');
assert(startReq);
assert.deepEqual(startReq.body,{quote_id:'q-dub'});
assert.equal(started,1);
assert(!named(stage,'AssemblyQuoteDialog'));
dialog.close();
assert.equal([...env.timers.values()].filter(t=>t.delay===1000).length,0);
stage.close();
process.stdout.write(JSON.stringify(true));
""") is True


def test_t7_assembly_stage_bgm_upload_and_render_submit_shapes():
    assert probe_frontend(JS_ASSEMBLY_HELPERS + r"""
const Stage=load('components/studio/AssemblyStage.tsx').default;
s.overview=makeOverview();

// 1) none 默认提交
s.songs=[];s.detail1=makeDetail({approved:true,ready:true,allVideos:true});
install(baseRoutes());
let stage=mount(Stage,stageProps());await flush();
assert.equal(id(stage,'BGM 模式').props.value,'none');
assert(!id(stage,'BGM 歌曲'));
assert(!id(stage,'上传本地配乐'));
const submit=buttons(stage,'免费合成成片（¥0.00）')[0];assert(submit);assert(!submit.props.disabled);
submit.props.onClick();await flush();
let renderReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/renders');assert(renderReq);
assert.deepEqual(renderReq.body,{bgm_source:'none',bgm_ref_id:null,bgm_volume:0.18,subtitle_style:'default',resolution:'720P',transition:'cut',transition_s:0.3,bgm_loop:true,include_shot_audio:true,shot_audio_volume:1,include_dubbing:true,dubbing_volume:1,subtitle_overrides:null});
stage.close();

// 2) 写歌工坊歌曲 + 完整参数
s.songs=[{id:'song-1',project_id:'sp-1',title:'晨光',duration_s:60,created_at:'2026-01-01 00:00:00'}];
s.detail1=makeDetail({approved:true,ready:true,allVideos:true});
let renderPosts=0;
install({...baseRoutes(),
 'POST /api/studio/storyboards/sb-1/renders':()=>{renderPosts++;return makeRender('render-song',{status:'queued'});}});
stage=mount(Stage,stageProps());await flush();
id(stage,'BGM 模式').props.onChange({target:{value:'song'}});await flush();
let songSelect=id(stage,'BGM 歌曲');assert(songSelect);
assert(plain(songSelect).includes('晨光'));
songSelect.props.onChange({target:{value:'song-1'}});await flush();
assert.equal(id(stage,'BGM 歌曲').props.value,'song-1');
id(stage,'BGM 音量').props.onChange({target:{value:'25'}});await flush();
assert(plain(stage.tree).includes('BGM 音量 25%'));
id(stage,'字幕样式').props.onChange({target:{value:'cinematic'}});await flush();
id(stage,'转场').props.onChange({target:{value:'crossfade'}});await flush();
id(stage,'清晰度').props.onChange({target:{value:'720P'}});await flush();
id(stage,'视频原声').props.onChange({target:{checked:false}});await flush();
id(stage,'视频原声音量').props.onChange({target:{value:'80'}});await flush();
id(stage,'角色配音').props.onChange({target:{checked:true}});await flush();
id(stage,'角色配音音量').props.onChange({target:{value:'90'}});await flush();
id(stage,'循环配乐').props.onChange({target:{checked:true}});await flush();
buttons(stage,'免费合成成片（¥0.00）')[0].props.onClick();await flush();
renderReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/renders');assert(renderReq);
assert.deepEqual(renderReq.body,{bgm_source:'song',bgm_ref_id:'song-1',bgm_volume:0.25,subtitle_style:'cinematic',resolution:'720P',transition:'crossfade',transition_s:0.3,bgm_loop:true,include_shot_audio:false,shot_audio_volume:0.8,include_dubbing:true,dubbing_volume:0.9,subtitle_overrides:null});
assert.equal(renderPosts,1);
stage.close();

// 3) 本地上传：FormData 不手动设置 Content-Type，上传后自动选中
s.songs=[];s.detail1=makeDetail({approved:true,ready:true,allVideos:true,uploadedBgms:[]});
const uploadedAsset={id:'bgm-up-1',project_id:'project',kind:'audio',source:'upload',role:'bgm',duration_s:1.5,has_audio:1,meta:{filename:'bgm.wav',mime_type:'audio/wav'},created_at:'2026-01-01 00:00:00'};
install({...baseRoutes(),
 'POST /api/studio/projects/project/bgm/upload':()=>uploadedAsset,
 'POST /api/studio/storyboards/sb-1/renders':()=>makeRender('render-up',{status:'queued'})});
stage=mount(Stage,stageProps());await flush();
id(stage,'BGM 模式').props.onChange({target:{value:'upload'}});await flush();
assert(id(stage,'上传本地配乐'));
assert(id(stage,'已上传配乐'));
assert(plain(stage.tree).includes('还没有已上传配乐'));
const fileInput=id(stage,'上传本地配乐');
const file=new File([new Uint8Array([1,2,3])],'bgm.wav',{type:'audio/wav'});
fileInput.props.onChange({target:{files:[file]}});await flush();
const uploadReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/projects/project/bgm/upload');assert(uploadReq);
assert.equal(uploadReq.isFormData,true);
assert(!Object.keys(uploadReq.headers).some(key=>key.toLowerCase()==='content-type'));
assert.deepEqual(uploadReq.formEntries.map(([key,value])=>[key,value.name]),[['file','bgm.wav']]);
assert.equal(id(stage,'BGM 模式').props.value,'upload');
assert.equal(id(stage,'已上传配乐').props.value,'bgm-up-1');
assert(plain(stage.tree).includes('bgm.wav'));
buttons(stage,'免费合成成片（¥0.00）')[0].props.onClick();await flush();
renderReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/renders');assert(renderReq);
assert.equal(renderReq.body.bgm_source,'upload');
assert.equal(renderReq.body.bgm_ref_id,'bgm-up-1');
stage.close();

// 4) 切回 none 时 bgm_ref_id 为 null
id(stage,'BGM 模式');
s.songs=[];
s.detail1=makeDetail({approved:true,ready:true,allVideos:true});
install(baseRoutes());
stage=mount(Stage,stageProps());await flush();
id(stage,'BGM 模式').props.onChange({target:{value:'song'}});await flush();
id(stage,'BGM 模式').props.onChange({target:{value:'none'}});await flush();
buttons(stage,'免费合成成片（¥0.00）')[0].props.onClick();await flush();
renderReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/renders');assert(renderReq);
assert.equal(renderReq.body.bgm_source,'none');
assert.equal(renderReq.body.bgm_ref_id,null);
stage.close();
process.stdout.write(JSON.stringify(true));
""") is True


def test_t7_assembly_stage_preview_warnings_history_and_cancel():
    assert probe_frontend(JS_ASSEMBLY_HELPERS + r"""
const Stage=load('components/studio/AssemblyStage.tsx').default;
s.overview=makeOverview();s.songs=[];
const warning='当前运行环境未找到中文字体，已降级为软字幕轨并保留 SRT/VTT 下载';
const renderNew=makeRender('render-new',{status:'succeeded',subtitle_style:'soft',video_asset_id:'video-new',params:{resolution:'720P',transition:'cut',transition_s:0.3,warnings:[warning],effective_subtitle_style:'soft',stats_recorded:true}});
const renderOld=makeRender('render-old',{status:'succeeded',subtitle_style:'default',video_asset_id:'video-old',params:{resolution:'720P',transition:'crossfade',transition_s:0.3,warnings:[],effective_subtitle_style:'default',stats_recorded:true}});
s.detail1=makeDetail({approved:true,ready:true,allVideos:true,renders:[renderNew,renderOld]});
install(baseRoutes());
let stage=mount(Stage,stageProps());await flush();
let videos=all(stage.tree,n=>n.type==='video');
assert.equal(videos.length,1);
assert.equal(videos[0].props.src,'/api/studio/assets/video-new/file');
let tracks=all(stage.tree,n=>n.type==='track');
assert.equal(tracks.length,1);
assert.equal(tracks[0].props.kind,'subtitles');
assert.equal(tracks[0].props.src,'/api/studio/renders/render-new/subtitle?format=vtt');
assert.equal(tracks[0].props.srcLang,'zh');
assert.equal(tracks[0].props.label,'中文字幕');
assert.equal(tracks[0].props.default,true);
const links=all(stage.tree,n=>n.type==='a');
const download=links.find(a=>plain(a).includes('下载 MP4 成片'));assert(download);
assert.equal(download.props.href,'/api/studio/renders/render-new/download');
const srtLink=links.find(a=>plain(a).includes('下载 SRT 字幕'));assert(srtLink);
assert.equal(srtLink.props.href,'/api/studio/renders/render-new/subtitle?format=srt');
assert(plain(stage.tree).includes('合成提示'));
assert(plain(stage.tree).includes(warning));
const historyBtns=all(stage.tree,n=>n.type==='button'&&plain(n).includes('版 · 已完成'));
assert.equal(historyBtns.length,2);
const oldBtn=historyBtns.find(button=>plain(button).includes('第 2 版'));assert(oldBtn);
oldBtn.props.onClick();await flush();
videos=all(stage.tree,n=>n.type==='video');
assert.equal(videos[0].props.src,'/api/studio/assets/video-old/file');
tracks=all(stage.tree,n=>n.type==='track');
assert.equal(tracks[0].props.src,'/api/studio/renders/render-old/subtitle?format=vtt');
assert.equal(all(stage.tree,n=>n.type==='a'&&plain(n).includes('下载 MP4 成片'))[0].props.href,'/api/studio/renders/render-old/download');
stage.close();

// 无字幕样式：不挂 track、不提供 SRT 下载
const renderNone=makeRender('render-none',{status:'succeeded',subtitle_style:'none',video_asset_id:'video-none'});
s.detail1=makeDetail({approved:true,ready:true,allVideos:true,renders:[renderNone]});
install(baseRoutes());
stage=mount(Stage,stageProps());await flush();
assert.equal(all(stage.tree,n=>n.type==='track').length,0);
assert(!all(stage.tree,n=>n.type==='a'&&plain(n).includes('下载 SRT 字幕')).length);
assert.equal(all(stage.tree,n=>n.type==='a'&&plain(n).includes('下载 MP4 成片'))[0].props.href,'/api/studio/renders/render-none/download');
stage.close();

// 在途渲染进度与取消
const active=makeRender('render-run',{status:'running',subtitle_style:'soft',video_asset_id:null,params:{resolution:'720P',transition:'cut',transition_s:0.3,warnings:[],effective_subtitle_style:'soft',stats_recorded:false}});
s.detail1=makeDetail({approved:true,ready:true,allVideos:true,renders:[active],active_render:active,inflight:true});
install({...baseRoutes(),
 'POST /api/studio/renders/render-run/cancel':()=>{
  s.detail1=makeDetail({approved:true,ready:true,allVideos:true,renders:[makeRender('render-run',{status:'cancelled',subtitle_style:'soft',video_asset_id:null,params:{resolution:'720P',transition:'cut',transition_s:0.3,warnings:[],effective_subtitle_style:'soft',stats_recorded:false},finished_at:'2026-01-01 00:00:01'})],active_render:null,inflight:false});
  return s.detail1;
 }});
stage=mount(Stage,stageProps());await flush();
assert(plain(stage.tree).includes('本集正在合成'));
assert(plain(stage.tree).includes('合成中'));
const cancelBtn=buttons(stage,'取消合成')[0];assert(cancelBtn);cancelBtn.props.onClick();await flush();
const cancelReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/renders/render-run/cancel');assert(cancelReq);
assert(plain(stage.tree).includes('已取消'));
assert.equal(pulses(),0);
stage.close();
process.stdout.write(JSON.stringify(true));
""") is True


# ===========================================================================
# T8 静态零加粗红线扫描
# ===========================================================================

BOLD_GUARDED_TSX = (
    "frontend/components/studio/AssemblyStage.tsx",
    "frontend/components/studio/AssemblyQuoteDialog.tsx",
    "frontend/components/studio/StudioWorkbench.tsx",
)


def test_t8_static_no_bold_redline():
    for relative in BOLD_GUARDED_TSX:
        path = ROOT / relative
        assert path.is_file(), relative
        source = path.read_text(encoding="utf-8")
        assert source.strip(), relative
        assert not re.search(
            r"font-(?:bold|semibold|medium|extrabold|black)\b", source, re.I), relative
        assert not re.search(
            r"font-weight\s*[:=]\s*[\"']?(?:[6-9]\d\d|bold|bolder)\b", source, re.I), relative
        assert not re.search(
            r"fontWeight\s*[:=]\s*[\"']?(?:[6-9]\d\d|bold|bolder)\b", source, re.I), relative
        assert not re.search(r"</?(?:b|strong)(?:\s[^>]*)?>", source, re.I), relative
