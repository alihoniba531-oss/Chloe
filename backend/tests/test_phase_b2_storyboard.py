# -*- coding: utf-8 -*-
"""Chloe / Fiona 抓手 B2（WO4 ③分镜完整闭环）离线验收测试。

全部离线：不读 .env*、不访问真实网络、零真实付费请求；需要数据库的用例
一律 monkeypatch 到 tmp_path 下的临时 SQLite 与临时工作室目录。
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import io
import json
import re
import shutil
import socket
import sqlite3
import subprocess
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from PIL import Image
import pytest

from studio import (
    brain, brain_jobs, brain_tasks, breakdown_plan, casting, casting_jobs, cross_review,
    kb_trial, pricing, recovery, spend, storage, store, storyboard, storyboard_jobs,
    storyboard_store,
)
from studio.director_kb import lint as kb_lint
from studio.providers import image_seedream
from test_novel_p2_r1 import DRIVER


ROOT = Path(__file__).resolve().parents[2]

TAGS_BODY = {
    "scene_type": "dialogue", "position": "body", "pace": "mid", "emotion": "克制",
    "cast_count": 2, "realism": "photoreal", "setting": "interior", "sensitive": [],
}
DEFAULT_TAGS = {**TAGS_BODY}
STYLE_CUSTOM = {
    "name": "水墨", "visual_style": "宣纸质感", "palette": "青灰",
    "camera": "固定机位", "lighting": "柔和侧光", "rationale": "含蓄",
}


def run(coro):
    return asyncio.run(coro)


def raw_rows(db_path, sql, params=()):
    with sqlite3.connect(db_path) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(sql, params).fetchall()]


def png_bytes(mode="RGB", size=(256, 256), color="#405060", **save_options):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format="PNG", **save_options)
    return buffer.getvalue()


def plan_shot(no, *, asset_ids=None, speaker_id=None, **overrides):
    assets = [value for value in (asset_ids or []) if isinstance(value, str)]
    lines = []
    if speaker_id:
        lines = [{
            "speaker": "阿甲", "speaker_item_id": speaker_id, "text": "有人吗",
            "role": "dialogue", "direction": "",
        }]
    shot = {
        "no": no, "beat": f"节拍{no}", "shot_size": "中景", "angle": "平视",
        "camera": "固定机位", "action": "她推门走进旧院",
        "first_frame_prompt": "旧院门口，她侧身推门，侧向平视",
        "video_prompt": "她推门走进旧院，镜头不动",
        "dialogue": "有人吗" if lines else "",
        "dialogue_lines": lines,
        "sound_intent": "风声", "edit_duration_s": 2.5, "gen_duration_s": 5,
        "asset_ids": assets, "sensitive": [], "basis": [],
    }
    shot.update(overrides)
    return shot


def make_shot(no, *, edit=2.5, gen=5, asset_ids=None, **overrides):
    shot = {
        "shot_no": no, "beat": f"节拍{no}", "shot_size": "中景", "angle": "平视",
        "camera": "固定机位", "action": "她推门走进旧院",
        "first_frame_prompt": "旧院门口，她侧身推门，侧向平视",
        "video_prompt": "她推门走进旧院，镜头不动",
        "sound_intent": "风声", "edit_duration_s": edit, "gen_duration_s": gen,
        "asset_ids": list(asset_ids or []), "dialogue_lines": [],
        "sensitive": [], "basis": [], "status": "draft",
    }
    shot.update(overrides)
    return shot


REVIEW_OUTPUT = {
    "verdict": "issues", "summary": "第 2 镜可更克制。",
    "issues": [
        {"severity": "must", "kind": "storyboard", "where": "第 1 镜",
         "source_ref": "第 1 段", "problem": "动作偏多", "suggestion": "删一个动作"},
        {"severity": "should", "kind": "continuity", "where": "第 2 镜",
         "source_ref": None, "problem": "视线方向变化", "suggestion": "补视线衔接"},
    ],
}
FRAME_QC_OUTPUT = {
    "structure": {"passed": True, "notes": "结构稳定"},
    "materials": {"passed": True, "notes": "材质清楚"},
    "physics": {"passed": False, "notes": "手臂比例偏长"},
    "realistic_frontal_face": {"passed": True, "notes": "未见正脸风险"},
}
USAGE = {"input_tokens": 1200, "output_tokens": 300,
         "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
MODEL_FOR = {"claude": "claude-sonnet-5-5", "qwen": "qwen3.8-max", "deepseek": "deepseek-v4-pro"}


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
def b2(client, monkeypatch, tmp_path):
    import auth
    import database

    monkeypatch.setenv("FIONA_STUDIO", "1")
    monkeypatch.setenv("FIONA_STUDIO_OWNERS", "owner,other")
    monkeypatch.setenv("FIONA_STUDIO_REQUIRE_JWT", "1")
    monkeypatch.setenv("FIONA_STUDIO_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("FIONA_STUDIO_DAILY_CNY", "300")
    monkeypatch.setenv("FIONA_STUDIO_MAX_QUOTE_CNY", "100")
    monkeypatch.setenv("FIONA_STUDIO_BRAIN_MONTHLY_USD", "40")
    monkeypatch.setenv("FIONA_STUDIO_BRAIN_DEFAULT", "qwen")
    monkeypatch.setenv("FIONA_STUDIO_VISION_MODEL", "qwen3-vl-plus")

    headers = {}
    for username in ("owner", "other", "outsider"):
        account = run(database.get_or_create_user(username))
        headers[username] = {
            "Authorization": f"Bearer {auth.create_token(username, account['session_version'])}"}

    state = {
        "providers": {
            provider: {"id": provider, "label": provider.capitalize(), "available": True,
                       "model": model}
            for provider, model in MODEL_FOR.items()
        },
        "calls": [], "behaviors": {},
        "scheduled_plan": [], "scheduled_regen": [],
        "scheduled_image": [], "scheduled_brain": [], "materials": [],
    }

    def default_behavior(provider, model, task, inputs, images, repair):
        if task == "episode_shot_plan":
            ids = [value for value in (inputs.get("available_asset_ids") or [])
                   if isinstance(value, str)]
            asset = ids[0] if ids else None
            basis = ["scene-dialogue"] if inputs.get("kb_text") else []
            if inputs.get("single_shot") is True:
                target = inputs.get("target_shot") or {}
                shot = plan_shot(
                    1, asset_ids=[asset] if asset else [], speaker_id=asset, basis=basis,
                    shot_size=target.get("shot_size") or "中景",
                    angle=target.get("angle") or "平视",
                    camera=target.get("camera") or "固定机位",
                    action=target.get("action") or "她推门走进旧院",
                    first_frame_prompt=target.get("first_frame_prompt") or "旧院门口",
                    video_prompt=target.get("video_prompt") or "她推门走进旧院，镜头不动",
                    edit_duration_s=target.get("edit_duration_s") or 2.5,
                    gen_duration_s=target.get("gen_duration_s") or 5,
                )
                return {"template_id": "scene-dialogue" if inputs.get("kb_text") else None,
                        "deviations": "", "shots": [shot]}
            first = plan_shot(1, asset_ids=[asset] if asset else [],
                              speaker_id=asset, basis=basis,
                              first_frame_prompt="旧院门口，她直视镜头推门")
            second = plan_shot(2, asset_ids=[asset] if asset else [],
                               speaker_id=asset, basis=basis)
            return {"template_id": "scene-dialogue" if inputs.get("kb_text") else None,
                    "deviations": "", "shots": [first, second]}
        if task == "cross_review":
            return REVIEW_OUTPUT
        if task == "frame_qc":
            return FRAME_QC_OUTPUT
        raise AssertionError(f"未模拟的导演任务: {task}")

    class FakeAdapter:
        def __init__(self, provider, model):
            self.provider = provider
            self.model = model

        async def call(self, task, inputs, images=None, repair=None):
            state["calls"].append({
                "provider": self.provider, "model": self.model, "task": task,
                "inputs": inputs, "images": images, "repair": repair,
            })
            behavior = state["behaviors"].get(task, default_behavior)
            result = behavior(self.provider, self.model, task, inputs, images, repair)
            if inspect.isawaitable(result):
                result = await result
            if isinstance(result, BaseException):
                raise result
            if isinstance(result, brain.BrainReply):
                return result
            return brain.BrainReply(
                json.dumps(result, ensure_ascii=False), dict(USAGE), self.model, "stop", 0.05)

    async def provider_options(username):
        return [dict(option) for option in state["providers"].values()]

    async def get_provider(provider, username, images=None):
        return FakeAdapter(provider, MODEL_FOR.get(provider, provider))

    def select_materials(tags, video_model, owner=None):
        text = "【scene-dialogue】固定空间里交换台词。\n【grammar-shot-size】先中景后近景。"
        state["materials"].append({
            "tags": dict(tags), "video_model": video_model, "owner": owner, "text": text})
        return {
            "template": {"id": "scene-" + tags["scene_type"]},
            "card_ids": ["scene-" + tags["scene_type"], "grammar-shot-size"],
            "text": text, "chars": len(text),
        }

    monkeypatch.setattr(brain, "provider_options", provider_options)
    monkeypatch.setattr(brain, "get_provider", get_provider)
    monkeypatch.setattr(kb_trial, "_select_materials", select_materials)
    monkeypatch.setattr(kb_lint, "_model_cards", lambda: ())
    monkeypatch.setattr(kb_lint, "_negative_cards", lambda: ())
    monkeypatch.setattr(storyboard_jobs, "schedule_plan",
                        lambda qid: state["scheduled_plan"].append(qid))
    monkeypatch.setattr(storyboard_jobs, "schedule_shot_regen",
                        lambda qid: state["scheduled_regen"].append(qid))
    monkeypatch.setattr(casting_jobs, "_schedule",
                        lambda jid: state["scheduled_image"].append(jid))
    monkeypatch.setattr(brain_jobs, "_schedule",
                        lambda jid: state["scheduled_brain"].append(jid))

    return {
        "client": client, "headers": headers, "state": state, "tmp_path": tmp_path,
        "db_path": database.DB_PATH,
    }


def auth(b2, name="owner"):
    return b2["headers"][name]


# ---------------------------------------------------------------------------
# 测试数据夹具
# ---------------------------------------------------------------------------

async def save_project_image(owner, pid, *, data=None, role="sheet", item_id=None,
                             version_no=1, meta=None):
    payload = data if data is not None else png_bytes("RGB", (512, 512))
    metadata = await asyncio.to_thread(storage.inspect_image, payload)
    saved = await asyncio.to_thread(storage.save_image, pid, payload, metadata)
    asset = await store.create_asset(
        owner, pid, rel_path=saved["rel_path"], sha256=saved["sha256"],
        bytes=saved["bytes"], width=saved["width"], height=saved["height"],
        kind="image", source="generated", role=role, item_id=item_id,
        version_no=version_no, meta=meta if meta is not None else saved["meta"])
    return asset


async def seed_ready_project(*, owner="owner", title="分镜项目", aspect="16:9",
                             brain_provider="qwen", review_provider="qwen"):
    project = await store.create_project(owner, title, aspect)
    pid = project["id"]
    bid = "bd-" + uuid.uuid4().hex[:12]
    now = store.utcnow()
    bible_specs = (
        ("阿甲", "character", "主角", "小镇邮差", "短发、旧棉袄", 1, 1),
        ("旧院", "location", "", "旧院门口", "", 1, 1),
        ("阿乙", "character", "配角", "船工", "瘦高、斗笠", 2, 2),
        ("渡口", "location", "", "渡口", "", 2, 2),
    )
    bible_ids = {}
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
            (bid, brain_provider, review_provider, pid, owner))
        for seq, character in ((1, "阿甲"), (2, "阿乙")):
            await db.execute(
                """INSERT INTO studio_units(breakdown_id,seq,label,chapter,scene_index,
                   location,summary,characters_json,est_seconds,change,start,end)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (bid, seq, f"第 {seq} 块", seq, 1, "旧院" if seq == 1 else "渡口",
                 "推门", store._json([character]), 100, "转折",
                 (seq - 1) * 100, seq * 100))
        for name, kind, role, desc, appearance, episode, first_unit in bible_specs:
            bible_id = str(uuid.uuid4())
            bible_ids[name] = bible_id
            await db.execute(
                """INSERT INTO studio_bible(id,project_id,owner,breakdown_id,kind,name,
                   aliases_json,role,description,appearance,appearance_source,excerpt,
                   needs_author,episodes_json,first_unit,merged_into,archived,updated_at)
                   VALUES(?,?,?,?,?,?,'[]',?,?,?,'author','',0,?,?,NULL,0,?)""",
                (bible_id, pid, owner, bid, kind, name, role, desc, appearance,
                 store._json([episode]), first_unit, now))
        await breakdown_plan.publish_plan(db, bid, [
            {"unit_from": 1, "unit_to": 1, "title": "第一集", "change": "起", "hook": "钩子一"},
            {"unit_from": 2, "unit_to": 2, "title": "第二集", "change": "承", "hook": "钩子二"},
        ])
    refreshed = await store.get_project(pid, owner)
    await breakdown_plan.approve(pid, owner, refreshed["plan_revision"])
    await casting.put_setup(pid, owner, resolution="480P", video_model="wan", language="zh")
    await casting.put_style(pid, owner, realism="photoreal", custom=dict(STYLE_CUSTOM))
    async with store.connection() as db:
        item_rows = await store._many(
            db, """SELECT id,bible_id,kind,name FROM studio_items
            WHERE project_id=? AND owner=? ORDER BY kind,name,id""", (pid, owner))
    name_by_bible = {bible_ids[name]: name for name in bible_ids}
    items = {}
    for row in item_rows:
        name = name_by_bible.get(row["bible_id"], row["name"])
        asset = await save_project_image(
            owner, pid, role="sheet", item_id=row["id"], version_no=1,
            meta={"note": name})
        await casting.approve_item(row["id"], owner, asset["id"])
        items[name] = {
            "id": row["id"], "bible_id": row["bible_id"], "kind": row["kind"],
            "approved_asset_id": asset["id"], "asset": asset,
        }
    episodes = await breakdown_plan.get_episodes(pid, owner)
    return {
        "project": await store.get_project(pid, owner), "pid": pid,
        "breakdown_id": bid,
        "episode_ids": {entry["no"]: entry["id"] for entry in episodes["episodes"]},
        "items": items, "bible_ids": bible_ids,
    }


async def seed_storyboard(bundle, *, owner="owner", episode_no=1, aspect=None,
                          video_model="wan", shots=None, tags=None, status="ready",
                          lint=None):
    pid = bundle["pid"]
    storyboard_row = await storyboard_store.upsert_storyboard(
        pid, owner, breakdown_id=bundle["breakdown_id"],
        episode_id=bundle["episode_ids"][episode_no], episode_no=episode_no,
        status=status, aspect=aspect, video_model=video_model,
        tags=dict(tags or DEFAULT_TAGS), lint=list(lint or []))
    saved_shots = []
    if shots is not None:
        saved_shots = await storyboard_store.replace_shots(
            storyboard_row["id"], owner, shots)
    storyboard_row = await storyboard_store.get_storyboard(storyboard_row["id"], owner)
    return storyboard_row, saved_shots


async def attach_keyframe(owner, pid, shot_id, *, version_no=1, data=None, meta=None):
    asset = await save_project_image(
        owner, pid, data=data or png_bytes("RGB", (512, 512)), role="keyframe",
        item_id=shot_id, version_no=version_no,
        meta=meta if meta is not None else {"shot_id": shot_id, "prompt": "seed"})
    await storyboard_store.update_shot(
        shot_id, owner, keyframe_asset_id=asset["id"], status="keyframe_ready")
    return asset


def set_quote_expired(quote_id):
    async def expire():
        async with store.connection(transaction=True) as db:
            await db.execute("UPDATE studio_quotes SET expires_at=? WHERE id=?",
                             ("2000-01-01T00:00:00+00:00", quote_id))
    run(expire())


def assert_uncertain_conflict(response):
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert any(token in detail for token in ("结果不确定", "核对账单", "释放")), detail


def assert_released_job(db_path, job_id):
    row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_id,))[0]
    assert row["status"] == "released", row
    assert Decimal(row["reserved_amount"]) == 0
    assert Decimal(row["reserved_cny"]) == 0


def post_release_job(client, headers, job_id):
    return client.post(f"/studio/jobs/{job_id}/release", headers=headers,
                       json={"not_charged": True})


# ---------------------------------------------------------------------------
# T1 硬校验与提示词
# ---------------------------------------------------------------------------

def test_t1_hard_validation_and_episode_shot_plan_prompt():
    empty_assets_input = {"available_asset_ids": [], "single_shot": False}
    shot = plan_shot(1, asset_ids=["item-x"], speaker_id="item-x")
    errors = brain_tasks.task_hard_errors(
        "episode_shot_plan", {"shots": [shot]}, empty_assets_input)
    assert any("asset_ids[0]" in error for error in errors), errors
    assert any("dialogue_lines[0].speaker_item_id" in error for error in errors), errors
    assert len(errors) == 2, errors

    clean_shot = plan_shot(1, asset_ids=[], speaker_id=None)
    assert brain_tasks.task_hard_errors(
        "episode_shot_plan", {"shots": [clean_shot]}, empty_assets_input) == []
    # 未提供 available_asset_ids 时保持向后兼容，不做白名单拦截。
    assert brain_tasks.task_hard_errors(
        "episode_shot_plan", {"shots": [shot]}, {}) == []

    single_inputs = {"available_asset_ids": [], "single_shot": True}
    zero_errors = brain_tasks.task_hard_errors(
        "episode_shot_plan", {"shots": []}, single_inputs)
    assert any("单镜重拆时必须只输出 1 个镜头" in error for error in zero_errors)
    two_errors = brain_tasks.task_hard_errors(
        "episode_shot_plan", {"shots": [clean_shot, plan_shot(2)]}, single_inputs)
    assert two_errors == ["$.shots 单镜重拆时必须只输出 1 个镜头"]
    assert brain_tasks.task_hard_errors(
        "episode_shot_plan", {"shots": [clean_shot]}, single_inputs) == []

    reply = brain.BrainReply(
        json.dumps({"template_id": None, "deviations": "",
                    "shots": [clean_shot, plan_shot(2)]}, ensure_ascii=False),
        dict(USAGE), "qwen3.8-max", "stop", 0.05)
    with pytest.raises(brain.InvalidBrainOutput) as caught:
        brain.validate_reply("episode_shot_plan", reply, single_inputs)
    assert any("单镜重拆时必须只输出 1 个镜头" in error for error in caught.value.errors)

    prompt = brain_tasks.task_prompt("episode_shot_plan")
    for token in ("单镜重拆模式", "single_shot: true", "target_shot", "prev_shot",
                  "next_shot", "author_instruction", "只输出 1 个替换镜头",
                  "`no` 必须为 `1`", "available_asset_ids"):
        assert token in prompt, token
    prompt_file = (ROOT / "backend/studio/prompts/episode_shot_plan.md").read_text(
        encoding="utf-8")
    assert "## 单镜重拆模式" in prompt_file


# ---------------------------------------------------------------------------
# T2 整集拆镜 + 交叉审核 + USD 月额度 + 失败保旧 + 恢复
# ---------------------------------------------------------------------------

def test_t2_plan_quote_start_review_ledger_and_failure_preserves_shots(b2):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(
        owner="owner", title="整集拆镜", brain_provider="claude", review_provider="claude"))
    pid = bundle["pid"]
    available_ids = [bundle["items"][name]["id"] for name in ("阿甲", "旧院")]
    body = {"tags": TAGS_BODY, "target_seconds": 45, "video_model": "wan",
            "use_kb": True, "use_review": True}

    quoted = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                         headers=owner, json=body)
    assert quoted.status_code == 200, quoted.text
    quote = quoted.json()
    assert quote["kind"] == "storyboard_plan"
    assert quote["currency"] == "USD" and quote["total"] is not None and quote["total"] > 0
    assert quote["totals"]["USD"] > 0 and quote["totals"]["CNY"] == 0
    assert [line["name"] for line in quote["items"]] == ["整集拆镜", "交叉审核"]
    assert {line["currency"] for line in quote["items"]} == {"USD"}
    assert quote["meta"]["provider"] == "claude"
    assert quote["meta"]["model"] == "claude-sonnet-5-5"
    assert quote["meta"]["use_review"] is True
    assert quote["meta"]["materials"]["card_ids"] == ["scene-dialogue", "grammar-shot-size"]
    assert quote["meta"]["materials"]["chars"] > 0
    assert quote["expires_at"]
    stored_quote = raw_rows(db_path, "SELECT * FROM studio_quotes WHERE id=?", (quote["id"],))[0]
    assert stored_quote["status"] == "open"
    payload = json.loads(stored_quote["items_json"])
    assert payload["kind"] == "storyboard_plan" and payload["episode_no"] == 1
    assert payload["inputs"]["available_asset_ids"] == available_ids
    assert payload["inputs"]["kb_text"]

    # 通用确认接口不能误确认字典形状的分镜报价。
    generic = client.post(f"/studio/quotes/{quote['id']}/confirm", headers=owner)
    assert generic.status_code == 409
    assert raw_rows(db_path, "SELECT status FROM studio_quotes WHERE id=?",
                    (quote["id"],))[0]["status"] == "open"

    started = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/start",
                          headers=owner, json={"quote_id": quote["id"]})
    assert started.status_code == 200, started.text
    detail = started.json()
    assert detail["inflight"] is True
    assert detail["storyboard"]["status"] == "generating"
    assert detail["storyboard"]["shots"] == []
    assert detail["active_plan_job"]["status"] == "queued"
    assert detail["active_review_job"]["status"] == "queued"
    assert state["scheduled_plan"] == [quote["id"]]

    quote_row = raw_rows(db_path, "SELECT * FROM studio_quotes WHERE id=?", (quote["id"],))[0]
    assert quote_row["status"] == "confirmed" and quote_row["confirmed_at"]
    confirmed_payload = json.loads(quote_row["items_json"])
    shot_job_id = confirmed_payload["shot_job_id"]
    review_job_id = confirmed_payload["review_job_id"]
    sb_id = confirmed_payload["storyboard_id"]
    assert shot_job_id and review_job_id and sb_id
    jobs = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE quote_id=? ORDER BY kind",
                    (quote["id"],))
    assert {(row["kind"], row["status"], row["currency"]) for row in jobs} == {
        ("sb_shot", "queued", "USD"), ("sb_review", "queued", "USD")}
    shot_job = next(row for row in jobs if row["id"] == shot_job_id)
    review_job = next(row for row in jobs if row["id"] == review_job_id)
    assert shot_job["task"] == "episode_shot_plan" and shot_job["brain_provider"] == "claude"
    assert review_job["task"] == "cross_review" and review_job["brain_provider"] == "claude"
    assert Decimal(shot_job["reserved_amount"]) > 0
    assert Decimal(review_job["reserved_amount"]) > 0
    assert Decimal(shot_job["reserved_cny"]) == 0 and Decimal(review_job["reserved_cny"]) == 0
    assert shot_job["confirmed_month"] == spend.shanghai_month()
    reserved_total = pricing.money(
        Decimal(shot_job["reserved_amount"]) + Decimal(review_job["reserved_amount"]))
    assert run(spend.brain_month_used("owner")) == reserved_total

    # 确认一次、有在途任务时拒绝再次报价，以及过期报价拒绝。
    again = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/start",
                        headers=owner, json={"quote_id": quote["id"]})
    assert again.status_code == 409 and "只能确认一次" in again.json()["detail"]
    inflight_quote = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                                 headers=owner, json=body)
    assert inflight_quote.status_code == 409 and "在途" in inflight_quote.json()["detail"]

    expired_quote = client.post(f"/studio/projects/{pid}/episodes/2/storyboard/quote",
                                headers=owner, json=body)
    assert expired_quote.status_code == 200, expired_quote.text
    expired_id = expired_quote.json()["id"]
    set_quote_expired(expired_id)
    expired_start = client.post(f"/studio/projects/{pid}/episodes/2/storyboard/start",
                                headers=owner, json={"quote_id": expired_id})
    assert expired_start.status_code == 409 and "过期" in expired_start.json()["detail"]

    run(storyboard_jobs.run_plan(quote["id"]))

    sb_row = raw_rows(db_path, "SELECT * FROM studio_storyboards WHERE id=?", (sb_id,))[0]
    assert sb_row["status"] == "ready"
    assert sb_row["template_id"] == "scene-dialogue"
    assert sb_row["deviations"] == ""
    assert sb_row["brain_job_id"] == shot_job_id
    lint = json.loads(sb_row["lint_json"])
    assert isinstance(lint, list)
    assert any(entry.get("shot_no") == 1 and entry.get("rule_id") == "looking-at-camera"
               and entry.get("level") == "warn" for entry in lint), lint
    review = json.loads(sb_row["review_json"])
    assert review["provider"] == "claude" and review["model"] == "claude-sonnet-5-5"
    assert review["status"] == "succeeded" and review["verdict"] == "issues"
    assert [issue["severity"] for issue in review["issues"]] == ["must", "should"]
    shots = raw_rows(db_path, "SELECT * FROM studio_shots WHERE storyboard_id=? ORDER BY shot_no",
                     (sb_id,))
    assert [row["shot_no"] for row in shots] == [1, 2]
    assert json.loads(shots[0]["asset_ids_json"]) == [available_ids[0]]
    assert json.loads(shots[0]["dialogue_lines_json"])[0]["speaker_item_id"] == available_ids[0]
    assert shots[0]["status"] == "draft"

    final_jobs = {row["id"]: row for row in raw_rows(
        db_path, "SELECT * FROM studio_jobs WHERE quote_id=?", (quote["id"],))}
    final_shot_job = final_jobs[shot_job_id]
    final_review_job = final_jobs[review_job_id]
    assert final_shot_job["kind"] == "brain" and final_shot_job["task"] == "episode_shot_plan"
    assert final_shot_job["status"] == "succeeded"
    assert final_review_job["kind"] == "brain" and final_review_job["task"] == "cross_review"
    assert final_review_job["status"] == "succeeded"
    assert Decimal(final_shot_job["actual_amount"]) > 0
    assert Decimal(final_review_job["actual_amount"]) > 0
    assert Decimal(final_shot_job["reserved_amount"]) == 0
    assert Decimal(final_review_job["reserved_amount"]) == 0
    used_after = run(spend.brain_month_used("owner"))
    assert used_after == pricing.money(
        Decimal(final_shot_job["actual_amount"]) + Decimal(final_review_job["actual_amount"]))
    assert [call["task"] for call in state["calls"]] == ["episode_shot_plan", "cross_review"]
    assert all(call["provider"] == "claude" for call in state["calls"])

    fetched = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert fetched.status_code == 200
    fetched_body = fetched.json()
    assert fetched_body["inflight"] is False
    assert fetched_body["storyboard"]["status"] == "ready"
    assert fetched_body["storyboard"]["review"]["verdict"] == "issues"
    assert [shot["shot_no"] for shot in fetched_body["storyboard"]["shots"]] == [1, 2]
    assert fetched_body["storyboard"]["lint"] == lint

    # 失败保旧：旧镜头与旧素材保留，审核占位被取消并清零预留，月额度不增加。
    old_shots = raw_rows(db_path, "SELECT * FROM studio_shots WHERE storyboard_id=? ORDER BY shot_no",
                         (sb_id,))
    used_before_failure = run(spend.brain_month_used("owner"))
    failed_quote = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                               headers=owner, json=body)
    assert failed_quote.status_code == 200, failed_quote.text
    failed_quote_id = failed_quote.json()["id"]
    failed_start = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/start",
                               headers=owner, json={"quote_id": failed_quote_id})
    assert failed_start.status_code == 200, failed_start.text
    failed_payload = json.loads(raw_rows(
        db_path, "SELECT items_json FROM studio_quotes WHERE id=?", (failed_quote_id,))[0]["items_json"])
    failed_shot_job_id = failed_payload["shot_job_id"]
    failed_review_job_id = failed_payload["review_job_id"]
    state["behaviors"]["episode_shot_plan"] = (
        lambda provider, model, task, inputs, images, repair:
        brain.BrainProviderError("rejected", "upstream_rejected", "导演调用被拒绝，未扣费"))
    run(storyboard_jobs.run_plan(failed_quote_id))
    state["behaviors"].pop("episode_shot_plan", None)

    failure_jobs = {row["id"]: row for row in raw_rows(
        db_path, "SELECT * FROM studio_jobs WHERE quote_id=?", (failed_quote_id,))}
    assert failure_jobs[failed_shot_job_id]["status"] == "rejected"
    assert Decimal(failure_jobs[failed_shot_job_id]["reserved_amount"]) == 0
    assert Decimal(failure_jobs[failed_shot_job_id]["reserved_cny"]) == 0
    cancelled_review = failure_jobs[failed_review_job_id]
    assert cancelled_review["status"] == "cancelled"
    assert cancelled_review["error_code"] == "review_not_needed"
    assert Decimal(cancelled_review["reserved_amount"]) == 0
    assert Decimal(cancelled_review["reserved_cny"]) == 0
    assert raw_rows(db_path, "SELECT status FROM studio_storyboards WHERE id=?",
                    (sb_id,))[0]["status"] == "failed"
    preserved_shots = raw_rows(
        db_path, "SELECT * FROM studio_shots WHERE storyboard_id=? ORDER BY shot_no", (sb_id,))
    assert preserved_shots == old_shots
    assert run(spend.brain_month_used("owner")) == used_before_failure
    assert [call["task"] for call in state["calls"]].count("cross_review") == 1


def test_t2_recovery_resumes_confirmed_quotes_and_cancels_archived(b2, monkeypatch):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)

    live_plan = run(seed_ready_project(owner="owner", title="恢复整集"))
    live_pid = live_plan["pid"]
    quoted = client.post(f"/studio/projects/{live_pid}/episodes/1/storyboard/quote",
                         headers=owner, json={"tags": TAGS_BODY})
    assert quoted.status_code == 200, quoted.text
    plan_qid = quoted.json()["id"]
    started = client.post(f"/studio/projects/{live_pid}/episodes/1/storyboard/start",
                          headers=owner, json={"quote_id": plan_qid})
    assert started.status_code == 200, started.text

    live_regen = run(seed_ready_project(owner="owner", title="恢复单镜"))
    regen_pid = live_regen["pid"]
    regen_sb, regen_shots = run(seed_storyboard(live_regen, shots=[
        make_shot(2, asset_ids=[live_regen["items"]["阿甲"]["id"]])]))
    regen_quote = client.post(f"/studio/shots/{regen_shots[0]['id']}/regenerate/quote",
                              headers=owner, json={"instruction": "动作更克制"})
    assert regen_quote.status_code == 200, regen_quote.text
    regen_qid = regen_quote.json()["id"]
    regen_start = client.post(f"/studio/shots/{regen_shots[0]['id']}/regenerate/start",
                              headers=owner, json={"quote_id": regen_qid})
    assert regen_start.status_code == 200, regen_start.text

    archived = run(seed_ready_project(owner="owner", title="归档项目"))
    archived_pid = archived["pid"]
    archived_quote = client.post(f"/studio/projects/{archived_pid}/episodes/1/storyboard/quote",
                                 headers=owner, json={"tags": TAGS_BODY})
    assert archived_quote.status_code == 200, archived_quote.text
    archived_qid = archived_quote.json()["id"]
    archived_start = client.post(f"/studio/projects/{archived_pid}/episodes/1/storyboard/start",
                                 headers=owner, json={"quote_id": archived_qid})
    assert archived_start.status_code == 200, archived_start.text
    async def archive_project():
        async with store.connection(transaction=True) as db:
            await db.execute("UPDATE studio_projects SET archived=1 WHERE id=? AND owner=?",
                             (archived_pid, "owner"))
    run(archive_project())

    state["scheduled_plan"].clear()
    state["scheduled_regen"].clear()
    run(recovery._recover_storyboards())
    assert state["scheduled_plan"] == [plan_qid]
    assert state["scheduled_regen"] == [regen_qid]
    live_jobs = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE quote_id=? ORDER BY kind",
                         (plan_qid,))
    assert {row["kind"] for row in live_jobs} == {"sb_shot", "sb_review"}
    assert all(row["status"] == "queued" for row in live_jobs)
    assert all(Decimal(row["reserved_amount"]) > 0 for row in live_jobs)
    regen_jobs = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE quote_id=?", (regen_qid,))
    assert len(regen_jobs) == 1 and regen_jobs[0]["status"] == "queued"
    archived_jobs = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE quote_id=? ORDER BY kind",
                             (archived_qid,))
    assert {row["kind"] for row in archived_jobs} == {"sb_shot", "sb_review"}
    for row in archived_jobs:
        assert row["status"] == "cancelled" and row["error_code"] == "project_archived"
        assert Decimal(row["reserved_amount"]) == 0 and Decimal(row["reserved_cny"]) == 0
    assert raw_rows(db_path, "SELECT status FROM studio_quotes WHERE id=?",
                    (archived_qid,))[0]["status"] == "confirmed"

    # 关闭开关时不调度，但也不会误发请求。
    b2["state"]["scheduled_plan"].clear()
    b2["state"]["scheduled_regen"].clear()
    monkeypatch.setenv("FIONA_STUDIO", "0")
    run(recovery._recover_storyboards())
    assert state["scheduled_plan"] == [] and state["scheduled_regen"] == []


# ---------------------------------------------------------------------------
# T3 人工微调 + 单镜重拆
# ---------------------------------------------------------------------------

def test_t3_patch_shot_validation_and_lint_persistence(b2):
    client, db_path = b2["client"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title="微调项目"))
    pid = bundle["pid"]
    other = run(seed_ready_project(owner="owner", title="别的项目"))
    cross_item_id = other["items"]["阿甲"]["id"]
    char_id = bundle["items"]["阿甲"]["id"]
    location_id = bundle["items"]["旧院"]["id"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1, asset_ids=[char_id]),
        make_shot(2, asset_ids=[char_id]),
    ]))
    shot1, shot2 = shots

    pending_bible = "bible-pending-" + uuid.uuid4().hex[:8]
    orphan_bible = "bible-orphan-" + uuid.uuid4().hex[:8]

    async def add_extra_items():
        now = store.utcnow()
        async with store.connection(transaction=True) as db:
            for bible_id, kind, name in ((pending_bible, "character", "待定新人"),
                                         (orphan_bible, "prop", "旧物")):
                await db.execute(
                    """INSERT INTO studio_bible(id,project_id,owner,breakdown_id,kind,name,
                       aliases_json,role,description,appearance,appearance_source,excerpt,
                       needs_author,episodes_json,first_unit,merged_into,archived,updated_at)
                       VALUES(?,?,?,?,?,?,'[]','','','','none','',0,'[1]',1,NULL,0,?)""",
                    (bible_id, pid, "owner", bundle["breakdown_id"], kind, name, now))
        await casting.state(pid, "owner")
        async with store.connection(transaction=True) as db:
            await db.execute("UPDATE studio_bible SET archived=1 WHERE id=? AND owner=?",
                             (orphan_bible, "owner"))
    run(add_extra_items())
    extra_items = raw_rows(db_path, "SELECT id,bible_id FROM studio_items WHERE project_id=?",
                           (pid,))
    pending_item_id = next(row["id"] for row in extra_items if row["bible_id"] == pending_bible)
    orphan_item_id = next(row["id"] for row in extra_items if row["bible_id"] == orphan_bible)

    def patch(shot_id=shot1["id"], **fields):
        return client.patch(f"/studio/shots/{shot_id}", headers=owner, json=fields)

    assert patch(edit_duration_s=4, gen_duration_s=3).status_code == 422
    assert patch(edit_duration_s=2.5, gen_duration_s=2).status_code == 422
    assert patch(shot_no=9).status_code == 422
    assert patch(foo=1).status_code == 422

    for bad_assets in ([cross_item_id], [orphan_item_id], [pending_item_id]):
        response = patch(asset_ids=bad_assets)
        assert response.status_code == 422, (bad_assets, response.text)

    valid_assets = patch(asset_ids=[char_id, location_id])
    assert valid_assets.status_code == 200, valid_assets.text
    valid_body = valid_assets.json()
    assert valid_body["shot"]["asset_ids"] == [char_id, location_id]
    assert isinstance(valid_body["lint"], list)
    assert json.loads(raw_rows(db_path, "SELECT asset_ids_json FROM studio_shots WHERE id=?",
                               (shot1["id"],))[0]["asset_ids_json"]) == [char_id, location_id]

    for status in ("keyframe_ready", "video_ready", "approved"):
        response = patch(status=status)
        assert response.status_code == 409, (status, response.text)
    assert "关键帧" in patch(status="keyframe_ready").json()["detail"]
    assert "视频" in patch(status="video_ready").json()["detail"]

    keyframe = run(attach_keyframe("owner", pid, shot1["id"]))
    ready_response = patch(status="keyframe_ready")
    assert ready_response.status_code == 200, ready_response.text
    assert ready_response.json()["shot"]["status"] == "keyframe_ready"
    assert patch(status="video_ready").status_code == 409
    assert patch(status="approved").status_code == 409

    async def attach_video():
        await storyboard_store.update_shot(shot1["id"], "owner", video_asset_id="video-asset-1")
    run(attach_video())
    video_response = patch(status="video_ready")
    assert video_response.status_code == 200
    assert video_response.json()["shot"]["status"] == "video_ready"
    approved_response = patch(status="approved")
    assert approved_response.status_code == 200
    assert approved_response.json()["shot"]["status"] == "approved"

    lint_response = patch(shot2["id"], video_prompt="她直视镜头走过来")
    assert lint_response.status_code == 200, lint_response.text
    lint = lint_response.json()["lint"]
    assert any(entry.get("shot_no") == 2 and entry.get("rule_id") == "looking-at-camera"
               and entry.get("level") == "warn" for entry in lint), lint
    stored_lint = json.loads(raw_rows(
        db_path, "SELECT lint_json FROM studio_storyboards WHERE id=?", (sb["id"],))[0]["lint_json"])
    assert stored_lint == lint


def test_t3_single_shot_regen_clears_refs_preserves_assets_and_failure_keeps_shot(b2):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title="单镜重拆"))
    pid = bundle["pid"]
    char_id = bundle["items"]["阿甲"]["id"]
    location_id = bundle["items"]["旧院"]["id"]
    sb, shots = run(seed_storyboard(
        bundle,
        shots=[make_shot(1, asset_ids=[char_id]), make_shot(2, asset_ids=[char_id])],
        lint=[{"shot_no": 2, "rule_id": "old-rule", "level": "warn", "message": "旧提示"}],
    ))
    shot1, shot2 = shots
    old_keyframe = run(save_project_image(
        "owner", pid, role="keyframe", item_id=shot2["id"], version_no=1,
        meta={"shot_id": shot2["id"], "prompt": "旧关键帧"}))

    async def mark_old_refs():
        await storyboard_store.update_shot(
            shot2["id"], "owner", keyframe_asset_id=old_keyframe["id"],
            keyframe_job_id="old-kf-job", video_asset_id="old-video-asset",
            video_job_id="old-video-job", status="video_ready")
    run(mark_old_refs())
    assets_before = raw_rows(
        db_path, "SELECT id,kind,role,item_id,version_no,rel_path,archived,meta_json "
        "FROM studio_assets WHERE project_id=? ORDER BY id", (pid,))
    assert any(row["id"] == old_keyframe["id"] for row in assets_before)

    bad_instruction = client.post(
        f"/studio/shots/{shot2['id']}/regenerate/quote", headers=owner,
        json={"instruction": "   "})
    assert bad_instruction.status_code == 422
    too_long = client.post(
        f"/studio/shots/{shot2['id']}/regenerate/quote", headers=owner,
        json={"instruction": "长" * 1001})
    assert too_long.status_code == 422

    quoted = client.post(f"/studio/shots/{shot2['id']}/regenerate/quote", headers=owner,
                         json={"instruction": "改成固定机位，动作更克制"})
    assert quoted.status_code == 200, quoted.text
    quote = quoted.json()
    assert quote["kind"] == "storyboard_shot_regen" and quote["currency"] == "CNY"
    assert [line["name"] for line in quote["items"]] == ["单镜重拆"]
    assert quote["meta"]["shot_id"] == shot2["id"] and quote["meta"]["shot_no"] == 2
    quote_payload = json.loads(raw_rows(
        db_path, "SELECT items_json FROM studio_quotes WHERE id=?", (quote["id"],))[0]["items_json"])
    inputs = quote_payload["inputs"]
    assert inputs["single_shot"] is True
    assert inputs["target_shot"]["id"] == shot2["id"]
    assert inputs["prev_shot"]["id"] == shot1["id"] and inputs["next_shot"] is None
    assert inputs["author_instruction"] == "改成固定机位，动作更克制"
    assert set(inputs["available_asset_ids"]) == {char_id, location_id}
    assert inputs["kb_text"]

    started = client.post(f"/studio/shots/{shot2['id']}/regenerate/start", headers=owner,
                          json={"quote_id": quote["id"]})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    assert state["scheduled_regen"] == [quote["id"]]
    job_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE quote_id=?", (quote["id"],))[0]
    assert job_row["kind"] == "sb_shot" and job_row["status"] == "queued"
    assert job_row["task"] == "episode_shot_plan"
    assert Decimal(job_row["reserved_amount"]) > 0
    again = client.post(f"/studio/shots/{shot2['id']}/regenerate/start", headers=owner,
                        json={"quote_id": quote["id"]})
    assert again.status_code == 409 and "只能确认一次" in again.json()["detail"]

    def regen_handler(provider, model, task, inputs, images, repair):
        assert inputs.get("single_shot") is True
        assert inputs.get("target_shot", {}).get("id") == shot2["id"]
        return {"template_id": "scene-dialogue", "deviations": "", "shots": [plan_shot(
            1, asset_ids=[char_id], speaker_id=char_id, basis=["scene-dialogue"],
            beat="新节拍", action="她侧身靠在门边",
            first_frame_prompt="旧院门口，她直视镜头，侧向平视",
            video_prompt="她侧身靠在门边，镜头不动")]}
    state["behaviors"]["episode_shot_plan"] = regen_handler
    run(storyboard_jobs.run_shot_regen(quote["id"]))
    state["behaviors"].pop("episode_shot_plan", None)

    async def load_shot():
        return await storyboard_store.get_shot(shot2["id"], "owner")
    updated_shot = run(load_shot())
    assert updated_shot["id"] == shot2["id"]
    assert updated_shot["shot_no"] == 2
    assert updated_shot["beat"] == "新节拍"
    assert updated_shot["action"] == "她侧身靠在门边"
    assert updated_shot["edit_duration_s"] == 2.5 and updated_shot["gen_duration_s"] == 5
    assert updated_shot["keyframe_asset_id"] is None
    assert updated_shot["keyframe_job_id"] is None
    assert updated_shot["video_asset_id"] is None
    assert updated_shot["video_job_id"] is None
    assert updated_shot["status"] == "draft"
    assert updated_shot["asset_ids"] == [char_id]
    assert updated_shot["dialogue_lines"][0]["speaker_item_id"] == char_id

    assets_after = raw_rows(
        db_path, "SELECT id,kind,role,item_id,version_no,rel_path,archived,meta_json "
        "FROM studio_assets WHERE project_id=? ORDER BY id", (pid,))
    for row in assets_before:
        assert row in assets_after

    lint = json.loads(raw_rows(
        db_path, "SELECT lint_json FROM studio_storyboards WHERE id=?", (sb["id"],))[0]["lint_json"])
    assert not any(entry.get("rule_id") == "old-rule" for entry in lint)
    assert any(entry.get("shot_no") == 2 and entry.get("rule_id") == "looking-at-camera"
               for entry in lint), lint
    job_final = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_row["id"],))[0]
    assert job_final["kind"] == "brain" and job_final["task"] == "episode_shot_plan"
    assert job_final["status"] == "succeeded"

    # 单镜重拆失败时不改动原镜头，只记录任务终态。
    failed_quote_resp = client.post(
        f"/studio/shots/{shot2['id']}/regenerate/quote", headers=owner,
        json={"instruction": "再克制一点"})
    assert failed_quote_resp.status_code == 200, failed_quote_resp.text
    failed_qid = failed_quote_resp.json()["id"]
    failed_start = client.post(f"/studio/shots/{shot2['id']}/regenerate/start", headers=owner,
                               json={"quote_id": failed_qid})
    assert failed_start.status_code == 200, failed_start.text
    failed_job = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE quote_id=?", (failed_qid,))[0]
    shot_snapshot = raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?", (shot2["id"],))[0]
    lint_snapshot = raw_rows(
        db_path, "SELECT lint_json FROM studio_storyboards WHERE id=?", (sb["id"],))[0]["lint_json"]
    assets_snapshot = raw_rows(
        db_path, "SELECT id FROM studio_assets WHERE project_id=? ORDER BY id", (pid,))
    state["behaviors"]["episode_shot_plan"] = (
        lambda provider, model, task, inputs, images, repair:
        brain.BrainProviderError("rejected", "upstream_rejected", "导演调用被拒绝，未扣费"))
    run(storyboard_jobs.run_shot_regen(failed_qid))
    state["behaviors"].pop("episode_shot_plan", None)
    failed_final = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (failed_job["id"],))[0]
    assert failed_final["status"] == "rejected"
    assert Decimal(failed_final["reserved_amount"]) == 0
    assert raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?", (shot2["id"],))[0] == shot_snapshot
    assert raw_rows(db_path, "SELECT lint_json FROM studio_storyboards WHERE id=?",
                    (sb["id"],))[0]["lint_json"] == lint_snapshot
    assert raw_rows(db_path, "SELECT id FROM studio_assets WHERE project_id=? ORDER BY id",
                    (pid,)) == assets_snapshot


# ---------------------------------------------------------------------------
# T4 Seedream 5.5 关键帧 + 画幅 + 定妆隔离
# ---------------------------------------------------------------------------

def test_t4_keyframe_aspects_references_versions_selection_and_casting_isolation(b2, monkeypatch):
    client, state, db_path, tmp_path = (
        b2["client"], b2["state"], b2["db_path"], b2["tmp_path"])
    owner = auth(b2)
    captured = []

    class FakeGenResult:
        def __init__(self, png, width, height, model=image_seedream.DEFAULT_MODEL):
            self.png = png
            self.width = width
            self.height = height
            self.model = model

    async def fake_generate(prompt, *, aspect, reference_images):
        captured.append({
            "prompt": prompt, "aspect": aspect, "reference_images": list(reference_images)})
        width, height = {"16:9": (2560, 1440), "9:16": (1440, 2560)}[aspect]
        return FakeGenResult(png_bytes("RGB", (width, height)), width, height)

    monkeypatch.setattr(casting_jobs, "_generate_keyframe", fake_generate)
    frame_qc_calls = {"count": 0}

    async def forbidden_frame_qc(*args, **kwargs):
        frame_qc_calls["count"] += 1
        raise AssertionError("关键帧路径不得自动调用 frame_qc")

    monkeypatch.setattr(storyboard, "quote_frame_qc", forbidden_frame_qc)
    monkeypatch.setattr(storyboard, "start_frame_qc", forbidden_frame_qc)

    bundle = run(seed_ready_project(owner="owner", title="横屏关键帧"))
    pid = bundle["pid"]
    item_ids = {name: bundle["items"][name]["id"] for name in bundle["items"]}
    approved = {name: bundle["items"][name]["approved_asset_id"] for name in bundle["items"]}
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1, asset_ids=[item_ids["阿甲"]]),
        make_shot(2, asset_ids=[
            item_ids["阿甲"], item_ids["阿甲"], item_ids["旧院"],
            item_ids["阿乙"], item_ids["渡口"]]),
        make_shot(3, asset_ids=[item_ids["旧院"]]),
    ]))
    shot1, shot2, shot3 = shots

    quoted = client.post(f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
                         json={"items": [{"shot_id": shot1["id"], "versions": 2}]})
    assert quoted.status_code == 200, quoted.text
    quote = quoted.json()
    assert quote["kind"] == "storyboard_keyframes" and quote["currency"] == "CNY"
    assert quote["aspect"] == "16:9" and quote["keyframe_size"] == "2560x1440"
    assert quote["meta"]["aspect"] == "16:9" and quote["meta"]["keyframe_size"] == "2560x1440"
    assert quote["items"][0]["versions"] == 2
    assert quote["items"][0]["reference_asset_ids"] == [approved["阿甲"]]
    assert quote["items"][0]["est"] == pytest.approx(0.6)
    assert quote["total"] == pytest.approx(0.6)

    before_jobs = len(state["scheduled_image"])
    started = client.post(f"/studio/storyboards/{sb['id']}/keyframes/start", headers=owner,
                          json={"quote_id": quote["id"]})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    still_queued = state["scheduled_image"][before_jobs:]
    assert len(still_queued) == 2
    job_rows = [raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (jid,))[0]
                for jid in still_queued]
    for row in job_rows:
        assert row["kind"] == "image" and row["item_id"] is None
        assert row["media_provider"] == "seedream" and row["status"] == "queued"
        params = json.loads(row["params_json"])
        assert params["purpose"] == "keyframe"
        assert params["shot_id"] == shot1["id"] and params["storyboard_id"] == sb["id"]
        assert params["aspect"] == "16:9"
        assert params["reference_asset_ids"] == [approved["阿甲"]]
        assert Decimal(row["reserved_amount"]) == Decimal("0.3")
    again = client.post(f"/studio/storyboards/{sb['id']}/keyframes/start", headers=owner,
                        json={"quote_id": quote["id"]})
    assert again.status_code == 409 and "只能确认一次" in again.json()["detail"]

    for job_id in still_queued:
        assert run(casting_jobs.execute(job_id)) is True
    assert len(captured) == 2
    for entry in captured:
        assert entry["aspect"] == "16:9"
        assert len(entry["reference_images"]) == 1
        assert entry["reference_images"][0].startswith(b"\x89PNG\r\n\x1a\n")
        assert "单幅电影首帧画面" in entry["prompt"]

    keyframe_rows = raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE project_id=? AND role='keyframe' "
                 "AND item_id=? ORDER BY version_no", (pid, shot1["id"]))
    assert [row["version_no"] for row in keyframe_rows] == [1, 2]
    assert all((row["width"], row["height"]) == (2560, 1440) for row in keyframe_rows)
    assert all(row["archived"] == 0 for row in keyframe_rows)
    for row in keyframe_rows:
        meta = json.loads(row["meta_json"])
        assert meta["shot_id"] == shot1["id"] and meta["storyboard_id"] == sb["id"]
        assert meta["aspect"] == "16:9" and meta["size"] == "2560x1440"
        assert meta["model"] == image_seedream.DEFAULT_MODEL
        assert meta["reference_asset_ids"] == [approved["阿甲"]]
        assert "prompt" in meta
        assert (tmp_path / "studio" / row["rel_path"]).is_file()
    finished_jobs = [raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (jid,))[0]
                     for jid in still_queued]
    assert {row["status"] for row in finished_jobs} == {"succeeded"}
    assert {row["result_asset_id"] for row in finished_jobs} == {row["id"] for row in keyframe_rows}
    assert all(Decimal(row["reserved_amount"]) == 0 for row in finished_jobs)

    async def shot_row(shot_id):
        return await storyboard_store.get_shot(shot_id, "owner")
    shot1_row = run(shot_row(shot1["id"]))
    assert shot1_row["keyframe_asset_id"] == keyframe_rows[1]["id"]
    assert shot1_row["status"] == "keyframe_ready"
    assert shot1_row["keyframe_job_id"] is not None

    # 4 个已定妆条目的 approved_asset_id 自动挂载并去重，再加可选上一镜关键帧后超过 4 张时截断。
    quoted2 = client.post(f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
                          json={"items": [{
                              "shot_id": shot2["id"], "versions": 1,
                              "use_prev_keyframe": True, "extra_prompt": "雨夜"}]})
    assert quoted2.status_code == 200, quoted2.text
    quote2 = quoted2.json()
    line2 = quote2["items"][0]
    assert line2["use_prev_keyframe"] is True and line2["references_truncated"] is True
    assert line2["reference_asset_ids"] == [
        approved["阿甲"], approved["旧院"], approved["阿乙"], approved["渡口"]]
    assert quote2["meta"]["references_truncated"] is True
    before2 = len(state["scheduled_image"])
    start2 = client.post(f"/studio/storyboards/{sb['id']}/keyframes/start", headers=owner,
                         json={"quote_id": quote2["id"]})
    assert start2.status_code == 200, start2.text
    shot2_jobs = state["scheduled_image"][before2:]
    assert len(shot2_jobs) == 1
    assert run(casting_jobs.execute(shot2_jobs[0])) is True
    assert captured[-1]["aspect"] == "16:9"
    assert len(captured[-1]["reference_images"]) == 4
    shot2_row = run(shot_row(shot2["id"]))
    shot2_keyframe_id = shot2_row["keyframe_asset_id"]
    assert shot2_row["status"] == "keyframe_ready"
    # 上一镜关键帧存在时，不超过 4 张的引用会实际并入。
    quoted3 = client.post(f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
                          json={"items": [{
                              "shot_id": shot3["id"], "versions": 1,
                              "use_prev_keyframe": True}]})
    assert quoted3.status_code == 200, quoted3.text
    line3 = quoted3.json()["items"][0]
    assert line3["references_truncated"] is False
    assert line3["reference_asset_ids"] == [approved["旧院"], shot2_keyframe_id]

    selected = client.post(f"/studio/shots/{shot1['id']}/keyframe/select", headers=owner,
                           json={"asset_id": keyframe_rows[0]["id"]})
    assert selected.status_code == 200, selected.text
    assert selected.json()["keyframe_asset_id"] == keyframe_rows[0]["id"]
    assert selected.json()["status"] == "keyframe_ready"
    bad_sheet = client.post(f"/studio/shots/{shot1['id']}/keyframe/select", headers=owner,
                            json={"asset_id": approved["阿甲"]})
    assert bad_sheet.status_code == 404
    bad_shot = client.post(f"/studio/shots/{shot1['id']}/keyframe/select", headers=owner,
                           json={"asset_id": shot2_keyframe_id})
    assert bad_shot.status_code == 404

    # /casting 响应形状不变，且 jobs 不包含 item_id IS NULL 的关键帧任务。
    casting_response = client.get(f"/studio/projects/{pid}/casting", headers=owner)
    assert casting_response.status_code == 200, casting_response.text
    casting_body = casting_response.json()
    assert set(casting_body) == {
        "g0_approved", "setup", "style", "items", "g1", "jobs", "prices"}
    assert set(casting_body["g1"]) == {"approved", "total", "done", "skipped"}
    assert set(casting_body["setup"]) == {
        "aspect", "resolution", "video_model", "language", "sheet_size", "confirmed_at"}
    all_jobs = raw_rows(db_path, "SELECT id,params_json FROM studio_jobs WHERE project_id=? AND owner=?",
                        (pid, "owner"))
    keyframe_job_ids = {
        row["id"] for row in all_jobs
        if json.loads(row["params_json"]).get("purpose") == "keyframe"}
    assert keyframe_job_ids and set(state["scheduled_image"]) >= keyframe_job_ids
    assert casting_body["jobs"] == []

    # 关键帧完成后零自动 frame_qc。
    assert frame_qc_calls["count"] == 0
    assert raw_rows(db_path, "SELECT id FROM studio_jobs WHERE task='frame_qc'") == []
    assert all(call["task"] != "frame_qc" for call in state["calls"])

    # 9:16 画幅传 1440x2560。
    bundle9 = run(seed_ready_project(owner="owner", title="竖屏关键帧", aspect="9:16"))
    sb9, shots9 = run(seed_storyboard(bundle9, shots=[
        make_shot(1, asset_ids=[bundle9["items"]["阿甲"]["id"]])]))
    quoted9 = client.post(f"/studio/storyboards/{sb9['id']}/keyframes/quote", headers=owner,
                          json={"items": [{"shot_id": shots9[0]["id"], "versions": 1}]})
    assert quoted9.status_code == 200, quoted9.text
    quote9 = quoted9.json()
    assert quote9["aspect"] == "9:16" and quote9["keyframe_size"] == "1440x2560"
    assert quote9["meta"]["aspect"] == "9:16" and quote9["meta"]["keyframe_size"] == "1440x2560"
    before9 = len(state["scheduled_image"])
    start9 = client.post(f"/studio/storyboards/{sb9['id']}/keyframes/start", headers=owner,
                         json={"quote_id": quote9["id"]})
    assert start9.status_code == 200, start9.text
    jobs9 = state["scheduled_image"][before9:]
    assert len(jobs9) == 1
    assert run(casting_jobs.execute(jobs9[0])) is True
    assert captured[-1]["aspect"] == "9:16"
    assets9 = raw_rows(
        db_path, "SELECT * FROM studio_assets WHERE project_id=? AND role='keyframe' AND item_id=?",
        (bundle9["pid"], shots9[0]["id"]))
    assert len(assets9) == 1
    assert (assets9[0]["width"], assets9[0]["height"]) == (1440, 2560)
    meta9 = json.loads(assets9[0]["meta_json"])
    assert meta9["aspect"] == "9:16" and meta9["size"] == "1440x2560"


# ---------------------------------------------------------------------------
# T5 按需 frame_qc
# ---------------------------------------------------------------------------

def test_t5_frame_qc_qwen_and_claude_quotes_background_meta(b2):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title="看图质检"))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1), make_shot(2), make_shot(3)]))
    keyframes = {}
    for shot in shots[:2]:
        asset = run(attach_keyframe(
            "owner", pid, shot["id"],
            meta={"shot_id": shot["id"], "prompt": f"p-{shot['shot_no']}"}))
        keyframes[shot["id"]] = asset["id"]

    quoted = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                         json={"shot_ids": [shots[0]["id"], shots[1]["id"]]})
    assert quoted.status_code == 200, quoted.text
    quote = quoted.json()
    assert quote["kind"] == "storyboard_frame_qc"
    assert quote["provider"] == "qwen" and quote["model"] == "qwen3-vl-plus"
    assert quote["meta"] == {"provider": "qwen", "model": "qwen3-vl-plus"}
    assert quote["currency"] == "CNY" and quote["totals"]["CNY"] > 0
    assert quote["totals"]["USD"] == 0
    assert [line["name"] for line in quote["items"]] == ["第 1 镜看图质检", "第 2 镜看图质检"]
    assert all(line["currency"] == "CNY" and line["provider"] == "qwen"
               and line["model"] == "qwen3-vl-plus" for line in quote["items"])
    assert quote["expires_at"]

    before = len(state["scheduled_brain"])
    started = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/start", headers=owner,
                          json={"quote_id": quote["id"]})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    job_ids = state["scheduled_brain"][before:]
    assert len(job_ids) == 2
    jobs = {jid: raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (jid,))[0]
            for jid in job_ids}
    for job_id, row in jobs.items():
        assert row["kind"] == "brain" and row["task"] == "frame_qc"
        assert row["status"] == "queued" and row["currency"] == "CNY"
        assert row["brain_provider"] == "qwen" and row["model"] == "qwen3-vl-plus"
        assert Decimal(row["reserved_amount"]) > 0 and Decimal(row["reserved_cny"]) > 0
        params = json.loads(row["params_json"])
        shot_id = params["shot_id"]
        assert params["image_asset_ids"] == [keyframes[shot_id]]
        assert params["keyframe_asset_id"] == keyframes[shot_id]
        assert params["storyboard_id"] == sb["id"]
        assert params["inputs"]["shot_id"] == shot_id
    again = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/start", headers=owner,
                        json={"quote_id": quote["id"]})
    assert again.status_code == 409 and "只能确认一次" in again.json()["detail"]
    inflight_quote = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                                 json={"shot_ids": [shots[0]["id"]]})
    assert inflight_quote.status_code == 409 and "正在看图质检" in inflight_quote.json()["detail"]

    def qwen_behavior(provider, model, task, inputs, images, repair):
        return brain.BrainReply(
            json.dumps(FRAME_QC_OUTPUT, ensure_ascii=False), dict(USAGE),
            model, "stop", 0.05, ["视觉模型提示"])
    state["behaviors"]["frame_qc"] = qwen_behavior
    calls_before = len(state["calls"])
    for job_id in job_ids:
        run(brain_jobs._background(job_id))
    frame_calls = state["calls"][calls_before:]
    assert len(frame_calls) == 2
    for call in frame_calls:
        assert call["provider"] == "qwen" and call["model"] == "qwen3-vl-plus"
        images = call["images"]
        assert isinstance(images, list) and len(images) == 1
        assert isinstance(images[0], Path) and images[0].is_file()
        assert images[0].read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    state["behaviors"].pop("frame_qc", None)

    for job_id, row in jobs.items():
        final = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_id,))[0]
        assert final["status"] == "succeeded" and Decimal(final["reserved_amount"]) == 0
        assert Decimal(final["actual_cny"]) > 0
    assert run(spend.brain_month_used("owner")) == Decimal(0)

    for shot in shots[:2]:
        asset_row = raw_rows(db_path, "SELECT * FROM studio_assets WHERE id=?",
                             (keyframes[shot["id"]],))[0]
        meta = json.loads(asset_row["meta_json"])
        assert meta["prompt"] == f"p-{shot['shot_no']}"
        qc = meta["frame_qc"]
        assert set(qc) == {"job_id", "model", "output", "warnings", "checked_at"}
        assert qc["job_id"] in job_ids and qc["model"] == "qwen3-vl-plus"
        assert set(qc["output"]) == {
            "structure", "materials", "physics", "realistic_frontal_face"}
        assert qc["output"]["physics"] == {"passed": False, "notes": "手臂比例偏长"}
        assert qc["output"]["structure"]["passed"] is True
        assert isinstance(qc["warnings"], list) and "视觉模型提示" in qc["warnings"]
        assert qc["checked_at"]
    detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["inflight"] is False
    by_no = {shot["shot_no"]: shot for shot in detail_body["storyboard"]["shots"]}
    for number in (1, 2):
        shot = by_no[number]
        asset_row = raw_rows(db_path, "SELECT meta_json FROM studio_assets WHERE id=?",
                             (keyframes[shot["id"]],))[0]
        assert shot["frame_qc"] == json.loads(asset_row["meta_json"])["frame_qc"]
        assert shot["qc_job"]["status"] == "succeeded"

    async def set_brain_provider(provider):
        async with store.connection(transaction=True) as db:
            await db.execute(
                "UPDATE studio_projects SET brain_provider=? WHERE id=? AND owner=?",
                (provider, pid, "owner"))
    run(set_brain_provider("claude"))

    claude_quote_resp = client.post(
        f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
        json={"shot_ids": [shots[0]["id"]]})
    assert claude_quote_resp.status_code == 200, claude_quote_resp.text
    claude_quote = claude_quote_resp.json()
    assert claude_quote["provider"] == "claude"
    assert claude_quote["model"] == "claude-sonnet-5-5"
    assert claude_quote["currency"] == "USD" and claude_quote["totals"]["USD"] > 0
    assert claude_quote["totals"]["CNY"] == 0
    assert {line["currency"] for line in claude_quote["items"]} == {"USD"}
    before_claude = len(state["scheduled_brain"])
    claude_start = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/start", headers=owner,
                               json={"quote_id": claude_quote["id"]})
    assert claude_start.status_code == 200, claude_start.text
    claude_job_id = state["scheduled_brain"][before_claude]
    claude_job = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (claude_job_id,))[0]
    assert claude_job["kind"] == "brain" and claude_job["task"] == "frame_qc"
    assert claude_job["currency"] == "USD" and claude_job["brain_provider"] == "claude"
    assert claude_job["model"] == "claude-sonnet-5-5"
    assert Decimal(claude_job["reserved_amount"]) > 0
    assert Decimal(claude_job["reserved_cny"]) == 0

    claude_output = {
        "structure": {"passed": True, "notes": "Claude 检查结构"},
        "materials": {"passed": True, "notes": "材质一致"},
        "physics": {"passed": True, "notes": "物理合理"},
        "realistic_frontal_face": {"passed": True, "notes": "无正脸"},
    }

    def claude_behavior(provider, model, task, inputs, images, repair):
        return brain.BrainReply(
            json.dumps(claude_output, ensure_ascii=False), dict(USAGE),
            model, "stop", 0.05, ["claude提示"])
    state["behaviors"]["frame_qc"] = claude_behavior
    calls_before_claude = len(state["calls"])
    run(brain_jobs._background(claude_job_id))
    state["behaviors"].pop("frame_qc", None)
    claude_calls = state["calls"][calls_before_claude:]
    assert len(claude_calls) == 1
    assert claude_calls[0]["provider"] == "claude"
    assert claude_calls[0]["model"] == "claude-sonnet-5-5"
    assert isinstance(claude_calls[0]["images"], list)
    assert isinstance(claude_calls[0]["images"][0], Path)
    assert claude_calls[0]["images"][0].is_file()

    claude_final = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (claude_job_id,))[0]
    assert claude_final["status"] == "succeeded"
    assert Decimal(claude_final["reserved_amount"]) == 0
    used = run(spend.brain_month_used("owner"))
    assert used == pricing.money(Decimal(claude_final["actual_amount"])) and used > 0
    claude_meta = json.loads(raw_rows(
        db_path, "SELECT meta_json FROM studio_assets WHERE id=?",
        (keyframes[shots[0]["id"]],))[0]["meta_json"])
    qc = claude_meta["frame_qc"]
    assert qc["job_id"] == claude_job_id and qc["model"] == "claude-sonnet-5-5"
    assert qc["output"] == claude_output
    assert qc["warnings"] == ["claude提示"]
    assert claude_meta["prompt"] == "p-1"

    # Claude BYOK 不可用时拒绝报价。
    state["providers"]["claude"]["available"] = False
    state["providers"]["claude"]["reason"] = "Claude BYOK 尚未启用"
    unavailable = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                              json={"shot_ids": [shots[1]["id"]]})
    assert unavailable.status_code == 409 and "Claude BYOK" in unavailable.json()["detail"]
    state["providers"]["claude"]["available"] = True
    state["providers"]["claude"].pop("reason", None)


def test_t5_frame_qc_rejects_missing_cross_project_archived_and_releases_holds(b2):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title="质检校验"))
    pid = bundle["pid"]
    other_bundle = run(seed_ready_project(owner="owner", title="他项目"))
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1), make_shot(2), make_shot(3)]))
    shot_valid, shot_missing, shot_archived = shots
    keyframe_valid = run(attach_keyframe("owner", pid, shot_valid["id"]))
    keyframe_archived = run(attach_keyframe("owner", pid, shot_archived["id"]))
    other_project_asset = run(save_project_image(
        "owner", other_bundle["pid"], role="keyframe",
        item_id="other-project-shot-" + uuid.uuid4().hex[:8], version_no=1))

    async def ensure_other_owner():
        other_project = await store.create_project("other", "他人项目", "16:9")
        return await save_project_image(
            "other", other_project["id"], role="keyframe",
            item_id="other-owner-shot-" + uuid.uuid4().hex[:8], version_no=1)
    other_owner_asset = run(ensure_other_owner())

    quotes_before = len(raw_rows(db_path, "SELECT id FROM studio_quotes"))
    missing = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                          json={"shot_ids": [shot_missing["id"]]})
    assert missing.status_code == 409 and "还没有关键帧" in missing.json()["detail"]
    assert len(raw_rows(db_path, "SELECT id FROM studio_quotes")) == quotes_before

    async def archive_asset(asset_id, archived=1):
        async with store.connection(transaction=True) as db:
            await db.execute("UPDATE studio_assets SET archived=? WHERE id=? AND owner=?",
                             (archived, asset_id, "owner"))
    run(archive_asset(keyframe_archived["id"], 1))
    archived_quote = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                                 json={"shot_ids": [shot_archived["id"]]})
    assert archived_quote.status_code == 409
    assert "关键帧已失效" in archived_quote.json()["detail"]
    assert len(raw_rows(db_path, "SELECT id FROM studio_quotes")) == quotes_before

    async def bind_keyframe(shot_id, asset_id):
        await storyboard_store.update_shot(shot_id, "owner", keyframe_asset_id=asset_id)
    cross_quote = None
    run(bind_keyframe(shot_valid["id"], other_project_asset["id"]))
    cross_quote = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                              json={"shot_ids": [shot_valid["id"]]})
    assert cross_quote.status_code == 409 and "关键帧已失效" in cross_quote.json()["detail"]
    assert len(raw_rows(db_path, "SELECT id FROM studio_quotes")) == quotes_before
    run(bind_keyframe(shot_valid["id"], keyframe_valid["id"]))

    def start_qc_job(shot_id):
        before = len(state["scheduled_brain"])
        quoted = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                             json={"shot_ids": [shot_id]})
        assert quoted.status_code == 200, quoted.text
        quote_id = quoted.json()["id"]
        started = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/start", headers=owner,
                              json={"quote_id": quote_id})
        assert started.status_code == 200, started.text
        new_jobs = state["scheduled_brain"][before:]
        assert len(new_jobs) == 1
        return new_jobs[0]

    async def mutate_job_images(job_id, asset_ids):
        async with store.connection(transaction=True) as db:
            row = await store._one(db, "SELECT params_json FROM studio_jobs WHERE id=?", (job_id,))
            params = json.loads(row["params_json"])
            params["image_asset_ids"] = list(asset_ids)
            params["keyframe_asset_id"] = asset_ids[0]
            await db.execute("UPDATE studio_jobs SET params_json=? WHERE id=?",
                             (store._json(params), job_id))

    def assert_rejected_and_released(job_id, keyframe_asset_id):
        row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_id,))[0]
        assert row["status"] == "rejected" and row["error_code"] == "input_unavailable"
        assert Decimal(row["reserved_amount"]) == 0
        assert Decimal(row["reserved_cny"]) == 0
        assert Decimal(row["actual_amount"]) == 0
        meta = json.loads(raw_rows(
            db_path, "SELECT meta_json FROM studio_assets WHERE id=?",
            (keyframe_asset_id,))[0]["meta_json"])
        assert "frame_qc" not in meta

    for asset_ids in ([other_project_asset["id"]], [other_owner_asset["id"]]):
        job_id = start_qc_job(shot_valid["id"])
        queued = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_id,))[0]
        assert Decimal(queued["reserved_amount"]) > 0 and Decimal(queued["reserved_cny"]) > 0
        run(mutate_job_images(job_id, asset_ids))
        calls_before = len(state["calls"])
        run(brain_jobs._background(job_id))
        assert len(state["calls"]) == calls_before
        assert_rejected_and_released(job_id, keyframe_valid["id"])

    job_id = start_qc_job(shot_valid["id"])
    run(archive_asset(keyframe_valid["id"], 1))
    calls_before = len(state["calls"])
    run(brain_jobs._background(job_id))
    assert len(state["calls"]) == calls_before
    assert_rejected_and_released(job_id, keyframe_valid["id"])
    run(archive_asset(keyframe_valid["id"], 0))


# ---------------------------------------------------------------------------
# T6 批量视频 + finish_download 原子回写 + 批准分镜
# ---------------------------------------------------------------------------

def test_t6_video_quote_validation_keyframe_wan_duration_and_prompt(b2, monkeypatch):
    client, db_path = b2["client"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title="视频报价"))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1, gen=4, video_prompt="她推门走进旧院，镜头不动"),
        make_shot(2, gen=3, video_prompt="她推门走进旧院，镜头不动"),
        make_shot(3, gen=4, video_prompt="她推门走进旧院，镜头不动"),
        make_shot(4, gen=4, video_prompt="她推门走进旧院，镜头不动"),
        make_shot(5, gen=4, video_prompt="她推门走进旧院，镜头不动"),
        make_shot(6, gen=4, video_prompt="   "),
    ]))
    shot_ok, shot_short, shot_rgba, shot_small, shot_missing, shot_empty = shots
    keyframe_ok = run(attach_keyframe("owner", pid, shot_ok["id"]))
    run(attach_keyframe("owner", pid, shot_short["id"]))
    keyframe_rgba = run(attach_keyframe(
        "owner", pid, shot_rgba["id"], data=png_bytes("RGBA", (512, 512), (200, 30, 30, 120))))
    keyframe_small = run(attach_keyframe(
        "owner", pid, shot_small["id"], data=png_bytes("RGB", (100, 100))))
    run(attach_keyframe("owner", pid, shot_empty["id"]))

    validated = []
    original_validate = storage.validate_wan_image

    def spy_validate(asset):
        validated.append(asset["id"])
        return original_validate(asset)

    monkeypatch.setattr(storage, "validate_wan_image", spy_validate)

    missing = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                          json={"shot_ids": [shot_missing["id"]], "provider": "wan",
                                "resolution": "480P", "audio": True})
    assert missing.status_code == 409 and "还没有关键帧" in missing.json()["detail"]

    transparent = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                              json={"shot_ids": [shot_rgba["id"]], "provider": "wan",
                                    "resolution": "480P", "audio": True})
    assert transparent.status_code == 422
    assert "透明" in transparent.json()["detail"]
    assert validated[-1] == keyframe_rgba["id"]

    too_small = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                            json={"shot_ids": [shot_small["id"]], "provider": "wan",
                                  "resolution": "480P", "audio": True})
    assert too_small.status_code == 422
    assert "240–8000" in too_small.json()["detail"]
    assert validated[-1] == keyframe_small["id"]

    validated.clear()
    quoted = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                         json={"shot_ids": [shot_ok["id"]], "provider": "wan",
                               "resolution": "480P", "audio": True})
    assert quoted.status_code == 200, quoted.text
    quote = quoted.json()
    assert quote["kind"] == "storyboard_videos" and quote["currency"] == "CNY"
    assert quote["meta"] == {"provider": "wan", "resolution": "480P", "audio": True}
    assert quote["provider"] == "wan" and quote["resolution"] == "480P"
    assert quote["audio"] is True
    assert quote["totals"]["CNY"] == pytest.approx(quote["items"][0]["est"])
    line = quote["items"][0]
    assert line["name"] == "第 1 镜视频" and line["shot_no"] == 1
    assert line["provider"] == "wan" and line["model"] == "wan3.0-video"
    assert line["resolution"] == "480P" and line["duration"] == 4 and line["audio"] is True
    assert line["est_min_cny"] < line["est_max_cny"]
    assert validated == [keyframe_ok["id"]]
    stored = raw_rows(db_path, "SELECT * FROM studio_quotes WHERE id=?", (quote["id"],))[0]
    payload = json.loads(stored["items_json"])
    assert payload["kind"] == "storyboard_videos" and payload["provider"] == "wan"
    assert payload["items"][0]["params"]["first_frame_asset_id"] == keyframe_ok["id"]
    assert payload["items"][0]["params"]["duration"] == 4
    assert payload["items"][0]["params"]["resolution"] == "480P"

    validated.clear()
    seedance = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                           json={"shot_ids": [shot_ok["id"]], "provider": "seedance",
                                 "resolution": "720P", "audio": False})
    assert seedance.status_code == 200, seedance.text
    seedance_quote = seedance.json()
    assert seedance_quote["provider"] == "seedance"
    assert seedance_quote["resolution"] == "720P" and seedance_quote["audio"] is False
    seedance_line = seedance_quote["items"][0]
    assert seedance_line["model"] == pricing.DEFAULT_SEEDANCE_MODEL
    assert seedance_line["resolution"] == "720p" and seedance_line["audio"] is False
    assert validated == []

    short_seedance = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                                 json={"shot_ids": [shot_short["id"]], "provider": "seedance",
                                       "resolution": "480P", "audio": True})
    assert short_seedance.status_code == 422
    assert "至少需要 4 秒" in short_seedance.json()["detail"]
    short_wan = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                            json={"shot_ids": [shot_short["id"]], "provider": "wan",
                                  "resolution": "480P", "audio": True})
    assert short_wan.status_code == 200, short_wan.text
    assert short_wan.json()["items"][0]["duration"] == 3

    with sqlite3.connect(db_path) as connection:
        connection.execute("PRAGMA ignore_check_constraints=ON")
        connection.execute("UPDATE studio_shots SET gen_duration_s=1 WHERE id=?",
                           (shot_short["id"],))
        connection.commit()
    try:
        below_wan = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                                json={"shot_ids": [shot_short["id"]], "provider": "wan",
                                      "resolution": "480P", "audio": True})
        assert below_wan.status_code == 422
        assert "至少需要 2 秒" in below_wan.json()["detail"]
    finally:
        with sqlite3.connect(db_path) as connection:
            connection.execute("UPDATE studio_shots SET gen_duration_s=3 WHERE id=?",
                               (shot_short["id"],))
            connection.commit()

    empty = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                        json={"shot_ids": [shot_empty["id"]], "provider": "wan",
                              "resolution": "480P", "audio": True})
    assert empty.status_code == 422
    assert "视频提示词为空或超过 2000 字" in empty.json()["detail"]


def test_t6_video_start_finish_download_atomic_and_approve_storyboard(b2, monkeypatch):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title="批量视频"))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1, asset_ids=[bundle["items"]["阿甲"]["id"]]),
        make_shot(2, asset_ids=[bundle["items"]["旧院"]["id"]]),
    ]))
    shot1, shot2 = shots
    keyframe1 = run(attach_keyframe("owner", pid, shot1["id"]))
    keyframe2 = run(attach_keyframe("owner", pid, shot2["id"]))
    alt_keyframe = run(save_project_image(
        "owner", pid, role="keyframe", item_id=shot1["id"], version_no=2,
        meta={"shot_id": shot1["id"], "prompt": "备用关键帧"}))

    mismatch_quote = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                                 json={"shot_ids": [shot1["id"]], "provider": "wan",
                                       "resolution": "480P", "audio": True})
    assert mismatch_quote.status_code == 200, mismatch_quote.text
    mismatch_id = mismatch_quote.json()["id"]

    async def bind_keyframe(shot_id, asset_id):
        await storyboard_store.update_shot(shot_id, "owner", keyframe_asset_id=asset_id)
    run(bind_keyframe(shot1["id"], alt_keyframe["id"]))
    mismatch_start = client.post(f"/studio/storyboards/{sb['id']}/videos/start", headers=owner,
                                 json={"quote_id": mismatch_id})
    assert mismatch_start.status_code == 409
    assert "关键帧已变化" in mismatch_start.json()["detail"]
    assert raw_rows(db_path, "SELECT status FROM studio_quotes WHERE id=?",
                    (mismatch_id,))[0]["status"] == "open"
    run(bind_keyframe(shot1["id"], keyframe1["id"]))

    early_approve = client.post(f"/studio/storyboards/{sb['id']}/approve", headers=owner)
    assert early_approve.status_code == 409
    early_detail = early_approve.json()["detail"]
    assert "第 1 镜" in early_detail and "第 2 镜" in early_detail

    quoted = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                         json={"shot_ids": [shot1["id"], shot2["id"]], "provider": "wan",
                               "resolution": "480P", "audio": True})
    assert quoted.status_code == 200, quoted.text
    quote = quoted.json()
    assert [line["name"] for line in quote["items"]] == ["第 1 镜视频", "第 2 镜视频"]
    assert [line["shot_no"] for line in quote["items"]] == [1, 2]
    assert quote["totals"]["CNY"] == pytest.approx(
        sum(line["est"] for line in quote["items"]))
    quote_payload = json.loads(raw_rows(
        db_path, "SELECT items_json FROM studio_quotes WHERE id=?", (quote["id"],))[0]["items_json"])
    payload_items = quote_payload["items"]
    assert len(payload_items) == 2

    started = client.post(f"/studio/storyboards/{sb['id']}/videos/start", headers=owner,
                          json={"quote_id": quote["id"]})
    assert started.status_code == 200, started.text
    detail = started.json()
    assert detail["inflight"] is True
    assert [shot["video_job"]["status"] for shot in detail["storyboard"]["shots"]] == [
        "queued", "queued"]
    job_rows = {}
    for shot in (shot1, shot2):
        shot_row = raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?", (shot["id"],))[0]
        assert shot_row["video_job_id"]
        job = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?",
                       (shot_row["video_job_id"],))[0]
        job_rows[shot["id"]] = job
    assert job_rows[shot1["id"]]["id"] != job_rows[shot2["id"]]["id"]
    payload_by_shot = {item["shot_id"]: item for item in payload_items}
    for shot in (shot1, shot2):
        job = job_rows[shot["id"]]
        item = payload_by_shot[shot["id"]]
        assert job["kind"] == "i2v" and job["status"] == "queued"
        assert job["provider"] == "wan" and job["model"] == "wan3.0-video"
        assert job["currency"] == "CNY"
        params = json.loads(job["params_json"])
        assert params == item["params"]
        expected_fp = hashlib.sha256(store._json(
            {"params": params, "quote_item_id": job["quote_item_id"]}).encode()).hexdigest()
        assert job["fingerprint"] == expected_fp
        assert job["quote_id"] == quote["id"]
        assert job["quote_item_id"] == item["id"]
        assert job["confirmed_day"] == spend.shanghai_day(job["created_at"])
        expected_max = pricing.money(item["est_max_cny"])
        assert Decimal(job["reserved_cny"]) == expected_max
        assert Decimal(job["est_max_cny"]) == expected_max
        assert Decimal(job["est_min_cny"]) == pricing.money(item["est_min_cny"])

    again = client.post(f"/studio/storyboards/{sb['id']}/videos/start", headers=owner,
                        json={"quote_id": quote["id"]})
    assert again.status_code == 409 and "只能确认一次" in again.json()["detail"]
    inflight_quote = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                                 json={"shot_ids": [shot1["id"]], "provider": "wan",
                                       "resolution": "480P", "audio": True})
    assert inflight_quote.status_code == 409 and "已有在途视频任务" in inflight_quote.json()["detail"]

    job1_id = job_rows[shot1["id"]]["id"]
    job2_id = job_rows[shot2["id"]]["id"]

    async def advance_job(job_id):
        token = "tok-" + job_id[:8]
        assert await store.cas_job(job_id, "queued", {
            "status": "submitting", "run_token": token})
        assert await store.cas_job(job_id, "submitting", {
            "status": "submitted", "task_id": "task-" + job_id[:8]}, run_token=token)
        assert await store.cas_job(job_id, "submitted", {
            "status": "running"}, run_token=token)
        assert await store.cas_job(job_id, "running", {
            "status": "succeeded", "usage_json": {"duration": 4, "SR": "480P"}},
            run_token=token)
    run(advance_job(job1_id))
    run(advance_job(job2_id))
    for job_id in (job1_id, job2_id):
        row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_id,))[0]
        assert row["status"] == "succeeded" and row["result_asset_id"] is None

    # i2v 上游成功但尚未 finish_download 落盘（result_asset_id 为空）仍属自动在途：
    # 详情必须返回 inflight=True，且不得允许再次报价视频或单镜重拆覆盖原任务。
    downloading = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert downloading.status_code == 200, downloading.text
    downloading_body = downloading.json()
    assert downloading_body["inflight"] is True
    assert {shot["video_job"]["status"] for shot in downloading_body["storyboard"]["shots"]} == {
        "succeeded"}
    video_conflict = client.post(
        f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
        json={"shot_ids": [shot1["id"]], "provider": "wan", "resolution": "480P", "audio": True})
    assert video_conflict.status_code == 409, video_conflict.text
    assert "在途视频任务" in video_conflict.json()["detail"]
    regen_conflict = client.post(
        f"/studio/shots/{shot1['id']}/regenerate/quote", headers=owner,
        json={"instruction": "改成固定机位"})
    assert regen_conflict.status_code == 409, regen_conflict.text
    assert "在途" in regen_conflict.json()["detail"]

    def video_metadata(job_id):
        return {
            "rel_path": f"{pid}/videos/{job_id}.mp4",
            "sha256": hashlib.sha256(job_id.encode()).hexdigest(),
            "bytes": 2048, "width": 1280, "height": 720, "duration_s": 4.0,
            "fps": 24, "has_audio": 1, "meta": {"filename": "clip.mp4"},
        }

    asset_count_before = len(raw_rows(
        db_path, "SELECT id FROM studio_assets WHERE project_id=?", (pid,)))
    original_create_asset = store._create_asset

    async def boom(*args, **kwargs):
        raise RuntimeError("模拟写入失败")
    monkeypatch.setattr(store, "_create_asset", boom)
    with pytest.raises(RuntimeError):
        run(store.finish_download(job1_id, video_metadata(job1_id)))
    monkeypatch.setattr(store, "_create_asset", original_create_asset)
    rolled_back_job = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job1_id,))[0]
    assert rolled_back_job["status"] == "succeeded" and rolled_back_job["result_asset_id"] is None
    rolled_back_shot = raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?",
                                (shot1["id"],))[0]
    assert rolled_back_shot["video_asset_id"] is None
    assert len(raw_rows(db_path, "SELECT id FROM studio_assets WHERE project_id=?",
                        (pid,))) == asset_count_before

    async def set_shot_status(shot_id, status):
        async with store.connection(transaction=True) as db:
            await db.execute(
                "UPDATE studio_shots SET status=? WHERE id=? AND owner=?",
                (status, shot_id, "owner"))
    run(set_shot_status(shot2["id"], "approved"))

    assert run(store.finish_download(job1_id, video_metadata(job1_id))) is True
    job1_final = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job1_id,))[0]
    assert job1_final["status"] == "downloaded" and job1_final["result_asset_id"]
    assert Decimal(job1_final["actual_cny"]) == pricing.money(Decimal("1.2"))
    video1 = raw_rows(db_path, "SELECT * FROM studio_assets WHERE id=?",
                      (job1_final["result_asset_id"],))[0]
    assert video1["kind"] == "video" and video1["source"] == "generated"
    assert video1["archived"] == 0 and video1["rel_path"] == video_metadata(job1_id)["rel_path"]
    shot1_after_1 = raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?",
                             (shot1["id"],))[0]
    assert shot1_after_1["video_asset_id"] == video1["id"]
    assert shot1_after_1["status"] == "video_ready"
    mid_download = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert mid_download.status_code == 200, mid_download.text
    assert mid_download.json()["inflight"] is True
    shot2_before = raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?",
                            (shot2["id"],))[0]
    assert shot2_before["status"] == "approved" and shot2_before["video_asset_id"] is None

    assert run(store.finish_download(job2_id, video_metadata(job2_id))) is True
    job2_final = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job2_id,))[0]
    assert job2_final["status"] == "downloaded" and job2_final["result_asset_id"]
    shot2_after = raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?",
                           (shot2["id"],))[0]
    assert shot2_after["video_asset_id"] == job2_final["result_asset_id"]
    assert shot2_after["status"] == "approved"
    finished = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert finished.status_code == 200, finished.text
    finished_body = finished.json()
    assert finished_body["inflight"] is False
    finished_shots = {shot["id"]: shot for shot in finished_body["storyboard"]["shots"]}
    assert finished_shots[shot1["id"]]["video_asset_id"] == job1_final["result_asset_id"]
    assert finished_shots[shot2["id"]]["video_asset_id"] == job2_final["result_asset_id"]
    assert run(store.finish_download(job1_id, video_metadata(job1_id))) is False

    approved = client.post(f"/studio/storyboards/{sb['id']}/approve", headers=owner)
    assert approved.status_code == 200, approved.text
    approved_body = approved.json()
    assert approved_body["storyboard"]["status"] == "approved"
    assert raw_rows(db_path, "SELECT status FROM studio_storyboards WHERE id=?",
                    (sb["id"],))[0]["status"] == "approved"
    for shot in approved_body["storyboard"]["shots"]:
        assert shot["video_asset_id"] and shot["video_job"]["status"] == "downloaded"


# ---------------------------------------------------------------------------
# T7 越权、跨项目、删号与并发安全
# ---------------------------------------------------------------------------

NEW_STORYBOARD_ROUTES = {
    ("GET", "/studio/projects/{pid}/storyboards"),
    ("GET", "/studio/projects/{pid}/episodes/{episode_no}/storyboard"),
    ("POST", "/studio/projects/{pid}/episodes/{episode_no}/storyboard/quote"),
    ("POST", "/studio/projects/{pid}/episodes/{episode_no}/storyboard/start"),
    ("PATCH", "/studio/shots/{shot_id}"),
    ("POST", "/studio/shots/{shot_id}/regenerate/quote"),
    ("POST", "/studio/shots/{shot_id}/regenerate/start"),
    ("POST", "/studio/shots/{shot_id}/keyframe/select"),
    ("POST", "/studio/storyboards/{storyboard_id}/keyframes/quote"),
    ("POST", "/studio/storyboards/{storyboard_id}/keyframes/start"),
    ("POST", "/studio/storyboards/{storyboard_id}/frame-qc/quote"),
    ("POST", "/studio/storyboards/{storyboard_id}/frame-qc/start"),
    ("POST", "/studio/storyboards/{storyboard_id}/videos/quote"),
    ("POST", "/studio/storyboards/{storyboard_id}/videos/start"),
    ("POST", "/studio/storyboards/{storyboard_id}/approve"),
}


def test_t7_authz_route_set_columns_delete_conflict_and_cross_project(b2):
    client, db_path = b2["client"], b2["db_path"]
    owner = auth(b2)
    other_headers = auth(b2, "other")

    from routers import studio as studio_router
    from routers.studio import storyboard as storyboard_router
    mounted = {
        (method, route.path)
        for route in studio_router.router.routes
        for method in route.methods
    }
    assert len(NEW_STORYBOARD_ROUTES) == 15
    assert len(mounted) >= 93
    assert NEW_STORYBOARD_ROUTES <= mounted
    storyboard_mounted = {
        (method, "/studio" + route.path)
        for route in storyboard_router.router.routes
        for method in route.methods
    }
    assert storyboard_mounted == NEW_STORYBOARD_ROUTES

    def table_columns(table):
        with sqlite3.connect(db_path) as connection:
            return [row[1] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()]
    assert len(table_columns("studio_jobs")) == 48

    bundle = run(seed_ready_project(owner="owner", title="主项目"))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1, asset_ids=[bundle["items"]["阿甲"]["id"]]),
        make_shot(2, asset_ids=[bundle["items"]["阿甲"]["id"]]),
    ]))
    shot1, shot2 = shots
    keyframe1 = run(attach_keyframe("owner", pid, shot1["id"]))
    run(attach_keyframe("owner", pid, shot2["id"]))

    bundle_b = run(seed_ready_project(owner="owner", title="第二个项目"))
    sb_b, shots_b = run(seed_storyboard(bundle_b, shots=[
        make_shot(1, asset_ids=[bundle_b["items"]["阿甲"]["id"]])]))
    shot_b = shots_b[0]
    keyframe_b = run(attach_keyframe("owner", bundle_b["pid"], shot_b["id"]))
    other_item_id = bundle_b["items"]["阿甲"]["id"]

    # 另一账号访问全部 15 条新路由一律 404，且请求体合法。
    routes = [
        ("get", f"/studio/projects/{pid}/storyboards", None),
        ("get", f"/studio/projects/{pid}/episodes/1/storyboard", None),
        ("post", f"/studio/projects/{pid}/episodes/1/storyboard/quote",
         {"tags": TAGS_BODY}),
        ("post", f"/studio/projects/{pid}/episodes/1/storyboard/start", {"quote_id": "quote-x"}),
        ("patch", f"/studio/shots/{shot1['id']}", {"beat": "改"}),
        ("post", f"/studio/shots/{shot1['id']}/regenerate/quote",
         {"instruction": "改成固定机位"}),
        ("post", f"/studio/shots/{shot1['id']}/regenerate/start", {"quote_id": "quote-x"}),
        ("post", f"/studio/shots/{shot1['id']}/keyframe/select",
         {"asset_id": keyframe1["id"]}),
        ("post", f"/studio/storyboards/{sb['id']}/keyframes/quote",
         {"items": [{"shot_id": shot1["id"], "versions": 1}]}),
        ("post", f"/studio/storyboards/{sb['id']}/keyframes/start", {"quote_id": "quote-x"}),
        ("post", f"/studio/storyboards/{sb['id']}/frame-qc/quote",
         {"shot_ids": [shot1["id"]]}),
        ("post", f"/studio/storyboards/{sb['id']}/frame-qc/start", {"quote_id": "quote-x"}),
        ("post", f"/studio/storyboards/{sb['id']}/videos/quote",
         {"shot_ids": [shot1["id"]], "provider": "wan", "resolution": "480P", "audio": True}),
        ("post", f"/studio/storyboards/{sb['id']}/videos/start", {"quote_id": "quote-x"}),
        ("post", f"/studio/storyboards/{sb['id']}/approve", None),
    ]
    assert len(routes) == 15
    for method, url, body in routes:
        call = getattr(client, method)
        response = call(url, headers=other_headers, json=body) if body is not None else call(
            url, headers=other_headers)
        assert response.status_code == 404, (method, url, response.status_code, response.text)
        assert response.headers.get("cache-control") == "private, no-store"
    outsider = client.get(f"/studio/projects/{pid}/storyboards",
                          headers=auth(b2, "outsider"))
    assert outsider.status_code == 404
    anonymous = client.get(f"/studio/projects/{pid}/storyboards")
    assert anonymous.status_code == 404

    # 跨项目 asset_id / shot_id 均被拒绝。
    cross_assets = client.patch(f"/studio/shots/{shot1['id']}", headers=owner,
                                json={"asset_ids": [other_item_id]})
    assert cross_assets.status_code == 422
    cross_shot_quote = client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot_b["id"], "versions": 1}]})
    assert cross_shot_quote.status_code == 404
    cross_ref_quote = client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{
            "shot_id": shot1["id"], "versions": 1,
            "reference_asset_ids": [keyframe_b["id"]]}]})
    assert cross_ref_quote.status_code == 404
    cross_qc = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
                           json={"shot_ids": [shot_b["id"]]})
    assert cross_qc.status_code == 404
    cross_video = client.post(f"/studio/storyboards/{sb['id']}/videos/quote", headers=owner,
                              json={"shot_ids": [shot_b["id"]], "provider": "wan",
                                    "resolution": "480P", "audio": True})
    assert cross_video.status_code == 404
    cross_select = client.post(f"/studio/shots/{shot1['id']}/keyframe/select", headers=owner,
                               json={"asset_id": keyframe_b["id"]})
    assert cross_select.status_code == 404
    regen_b = client.post(f"/studio/shots/{shot_b['id']}/regenerate/quote", headers=owner,
                          json={"instruction": "动作更克制"})
    assert regen_b.status_code == 200, regen_b.text
    cross_regen_start = client.post(f"/studio/shots/{shot1['id']}/regenerate/start", headers=owner,
                                    json={"quote_id": regen_b.json()["id"]})
    assert cross_regen_start.status_code == 404

    # 存在在途分镜任务时不能删除项目。
    bundle_c = run(seed_ready_project(owner="owner", title="待删项目"))
    pid_c = bundle_c["pid"]
    quoted = client.post(f"/studio/projects/{pid_c}/episodes/1/storyboard/quote",
                         headers=owner, json={"tags": TAGS_BODY})
    assert quoted.status_code == 200, quoted.text
    started = client.post(f"/studio/projects/{pid_c}/episodes/1/storyboard/start",
                          headers=owner, json={"quote_id": quoted.json()["id"]})
    assert started.status_code == 200, started.text
    blocked = client.delete(f"/studio/projects/{pid_c}", headers=owner)
    assert blocked.status_code == 409 and "在途" in blocked.json()["detail"]
    assert client.get(f"/studio/projects/{pid_c}", headers=owner).status_code == 200


# ---------------------------------------------------------------------------
# T8 前端纯 JS 仿真
# ---------------------------------------------------------------------------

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


def test_t8_lib_request_shapes_and_helpers():
    assert probe_frontend(r"""
const lib=load('lib/studio-storyboard.ts');
const requests=[];
const controller=new AbortController();
agents.apiJson=async(url,init={})=>{
 requests.push({method:(init.method??'GET').toUpperCase(),url,body:init.body?JSON.parse(init.body):undefined,signal:init.signal,headers:init.headers});
 return {id:'ok'};
};
const planBody={tags:{scene_type:'dialogue',position:'body',pace:'mid',emotion:'克制',cast_count:2,realism:'photoreal',setting:'interior',sensitive:['material']},target_seconds:30,video_model:'wan',use_kb:true,use_review:false};
await lib.getStoryboardOverview('p 1',controller.signal);
await lib.getEpisodeStoryboard('p 1',2);
await lib.quoteStoryboardPlan('p 1',2,planBody);
await lib.startStoryboardPlan('p 1',2,'q 1');
const patchFields={beat:'新节拍',gen_duration_s:5,asset_ids:['item-a']};
await lib.patchStoryboardShot('s 1',patchFields);
await lib.quoteStoryboardShotRegen('s 1',{instruction:'改成固定机位',use_kb:false});
await lib.startStoryboardShotRegen('s 1','q 1');
await lib.selectStoryboardKeyframe('s 1','a 1');
const keyItems=[{shot_id:'s 1',versions:2,use_prev_keyframe:true,extra_prompt:'雨夜'}];
await lib.quoteStoryboardKeyframes('sb 1',keyItems);
await lib.startStoryboardKeyframes('sb 1','q 1');
await lib.quoteStoryboardFrameQc('sb 1',['s 1']);
await lib.startStoryboardFrameQc('sb 1','q 1');
const videoBody={shot_ids:['s 1','s 2'],provider:'seedance',resolution:'720P',audio:false};
await lib.quoteStoryboardVideos('sb 1',videoBody);
await lib.startStoryboardVideos('sb 1','q 1');
await lib.approveStoryboard('sb 1',controller.signal);
assert.equal(requests.length,15);
const expected=[
 ['GET','/api/studio/projects/p%201/storyboards',undefined,true],
 ['GET','/api/studio/projects/p%201/episodes/2/storyboard',undefined,false],
 ['POST','/api/studio/projects/p%201/episodes/2/storyboard/quote',planBody,false],
 ['POST','/api/studio/projects/p%201/episodes/2/storyboard/start',{quote_id:'q 1'},false],
 ['PATCH','/api/studio/shots/s%201',patchFields,false],
 ['POST','/api/studio/shots/s%201/regenerate/quote',{instruction:'改成固定机位',use_kb:false},false],
 ['POST','/api/studio/shots/s%201/regenerate/start',{quote_id:'q 1'},false],
 ['POST','/api/studio/shots/s%201/keyframe/select',{asset_id:'a 1'},false],
 ['POST','/api/studio/storyboards/sb%201/keyframes/quote',{items:keyItems},false],
 ['POST','/api/studio/storyboards/sb%201/keyframes/start',{quote_id:'q 1'},false],
 ['POST','/api/studio/storyboards/sb%201/frame-qc/quote',{shot_ids:['s 1']},false],
 ['POST','/api/studio/storyboards/sb%201/frame-qc/start',{quote_id:'q 1'},false],
 ['POST','/api/studio/storyboards/sb%201/videos/quote',videoBody,false],
 ['POST','/api/studio/storyboards/sb%201/videos/start',{quote_id:'q 1'},false],
 ['POST','/api/studio/storyboards/sb%201/approve',undefined,true]];
expected.forEach(([method,url,body,hasSignal],index)=>{
 const item=requests[index];
 assert.equal(item.method,method,index);
 assert.equal(item.url,url,index);
 assert.deepEqual(item.body,body,index);
 assert.equal(item.signal===controller.signal,hasSignal,index);
 if(method==='POST'&&body!==undefined)assert.equal(item.headers['Content-Type']??item.headers['content-type'],'application/json');
 if(method==='PATCH')assert.equal(item.headers['Content-Type']??item.headers['content-type'],'application/json');
});
assert.equal(lib.storyboardInflight(null),false);
assert.equal(lib.storyboardInflight({inflight:false}),false);
assert.equal(lib.storyboardInflight({inflight:true}),true);
assert.equal(lib.formatStoryboardMoney(1.2,'CNY'),'¥1.2000');
assert.equal(lib.formatStoryboardMoney(1.2,'USD'),'$1.2000');
assert.equal(lib.storyboardKeyframeModelLabel('16:9'),'Seedream 5.5 · 2560×1440');
assert.equal(lib.storyboardKeyframeModelLabel('9:16'),'Seedream 5.5 · 1440×2560');
assert.equal(lib.storyboardQuoteKindLabel('storyboard_frame_qc'),'看图质检');
assert.equal(lib.storyboardStatusLabel('ready'),'已生成');
assert.equal(lib.storyboardShotStatusLabel('keyframe_ready'),'关键帧就绪');
assert.equal(lib.storyboardJobStatusLabel('uncertain'),'结果不确定');
assert.equal(lib.storyboardReviewVerdictLabel('issues'),'有问题');
assert.equal(lib.storyboardSceneTypeLabel('dialogue'),'对话（两人静态）');
assert.equal(lib.FrameQcFieldLabels.length,4);
assert.equal(lib.storyboardFrameQcOutput({output:{structure:{passed:true},materials:{passed:false}}}).materials.passed,false);
assert.equal(lib.storyboardFrameQcOutput({structure:{passed:true}}).structure.passed,true);
assert.equal(lib.storyboardDialogueText({dialogue_lines:[{speaker:'阿甲',text:'你好',direction:'轻声'},'旁白']}),'阿甲：你好（轻声）\n旁白');
const mixed={id:'q',kind:'storyboard_plan',items:[{name:'拆镜',est:0.5,currency:'USD',unit:0.5,versions:1},{name:'审核',est:0.2,currency:'CNY',unit:0.2,versions:1}],total:null,currency:'mixed',totals:{CNY:0.2,USD:0.5},expires_at:'2099-01-01T00:00:00Z'};
assert.equal(lib.storyboardQuoteTotalText(mixed),'¥0.2000 + $0.5000');
assert.equal(lib.storyboardQuoteLineLabel(mixed.items[0],mixed),'1 版 × $0.5000 = $0.5000');
assert.equal(lib.storyboardQuoteLineCurrency(mixed.items[1],mixed),'CNY');
assert.equal(lib.storyboardKeyframeSizeLabel('9:16'),'1440×2560');
process.stdout.write(JSON.stringify(true));
""") is True


def test_t8_workbench_storyboard_stage_polling_episode_quote_gate():
    assert probe_frontend(r"""
const Stage=load('components/studio/StoryboardStage.tsx').default;
const project={id:'project',title:'分镜项目',aspect:'16:9',brain_provider:'qwen',created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00'};
const TAGSET={scene_type:'dialogue',position:'body',pace:'mid',emotion:'',cast_count:1,realism:'photoreal',setting:'interior',sensitive:[]};
const planQuote={id:'q-plan',kind:'storyboard_plan',items:[{item_id:'shot_plan',name:'整集拆镜',versions:1,unit:0.5,est:0.5,currency:'USD'},{item_id:'cross_review',name:'交叉审核',versions:1,unit:0.2,est:0.2,currency:'CNY'}],total:null,currency:'mixed',totals:{CNY:0.2,USD:0.5},expires_at:'2099-01-01T00:00:00Z',meta:{}};
const plain=node=>Array.isArray(node)?node.map(plain).join(''):node==null||typeof node==='boolean'?'':typeof node==='object'?plain(node.props?.children):String(node);
const buttons=(inst,text)=>all(inst.tree,n=>n.type==='button'&&plain(n).includes(text));
const pulses=()=>[...env.timers.values()].filter(t=>t.delay===5000).length;
function g1(ready,pendingItems=[],episodeNo=1){return {episode_no:episodeNo,episode_id:'ep-'+episodeNo,episode_title:'第'+episodeNo+'集',g0_approved:true,setup_confirmed:true,style_chosen:true,keyframe_size:'2560x1440',ready,total:2,approved:ready?2:0,skipped:0,pending:ready?0:pendingItems.length,pending_items:pendingItems,missing_voices:[],items:[]};}
function makeShot(no){return {id:'shot-'+no,storyboard_id:'sb-1',project_id:'project',owner:env.owner,shot_no:no,beat:'节拍'+no,shot_size:'中景',angle:'平视',camera:'固定机位',action:'她推门',first_frame_prompt:'旧院门口',video_prompt:'她推门',sound_intent:'风声',edit_duration_s:2.5,gen_duration_s:5,asset_ids:['item-a'],dialogue_lines:[],sensitive:[],basis:[],keyframe_asset_id:null,keyframe_job_id:null,video_asset_id:null,video_job_id:null,status:'draft',keyframes:[],keyframe_job:null,video_job:null,qc_job:null,frame_qc:null};}
function makeOverview(opts={}){return {g0_approved:opts.g0??true,setup_confirmed:opts.setup??true,style_chosen:opts.style??true,aspect:'16:9',episodes:[{episode_no:1,title:'第一集',est_seconds:120,g1:g1(opts.g1Ready??true,opts.pendingItems??[],1),storyboard:{id:'sb-1',status:'ready',shot_count:2,keyframe_count:0,video_count:0,lint_warn_count:1,updated_at:'2026-01-01 00:00:00',revision:1}},{episode_no:2,title:'第二集',est_seconds:90,g1:g1(true,[],2),storyboard:null}]};}
function makeDetail(episodeNo,opts={}){const isOne=episodeNo===1;return {episode:{no:episodeNo,id:'ep-'+episodeNo,title:isOne?'第一集':'第二集',est_seconds:isOne?120:90,source_range:'第 '+episodeNo+' 块'},g1:g1(opts.ready??true,opts.pendingItems??[],episodeNo),setup:{aspect:'16:9',resolution:'480P',video_model:'wan',language:'zh',sheet_size:'2560x1440',confirmed_at:'2026-01-01 00:00:00'},aspect:'16:9',keyframe_size:'2560x1440',review_provider:'qwen',brain_provider:'qwen',available_items:[{id:'item-a',bible_id:'bible-a',kind:'character',name:'阿甲',approved_asset_id:'asset-a'}],storyboard:isOne&&opts.withStoryboard!==false?{id:'sb-1',project_id:'project',owner:env.owner,breakdown_id:'bd',episode_id:'ep-1',episode_no:1,status:'ready',template_id:'scene-dialogue',deviations:'',video_model:'wan',aspect:'16:9',tags:TAGSET,lint:[{shot_no:1,rule_id:'looking-at-camera',level:'warn',message:'视线应落在对手上'}],review:{provider:'qwen',model:'qwen3.8-max',status:'succeeded',verdict:'ok',summary:'通过',issues:[]},brain_job_id:'job-1',revision:1,created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00',shots:opts.shots??[makeShot(1),makeShot(2)]}:null,active_plan_job:null,active_review_job:null,inflight:opts.inflight??false};}
const s={};
function install(routes){
 s.calls=[];s.requests=[];
 const core=async(url,init={})=>{
  const method=(init.method??'GET').toUpperCase();
  s.calls.push(method+' '+url);
  let body;if(typeof init.body==='string'&&init.body.length)body=JSON.parse(init.body);
  s.requests.push({method,url,body,signal:init.signal});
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
const stageProps=extra=>({project,owner:env.owner,busy:false,onBusyChange:()=>{},onChanged:async()=>{},onSelectStage:()=>{},...extra});

// 1) 仅 inflight===true 开启 5 秒轮询，隐藏页面停轮询，终态停止，且无 inflight 不开轮询。
s.overview=makeOverview();s.detail1=makeDetail(1,{inflight:true});
const baseRoutes={
 'GET /api/studio/projects/project/storyboards':()=>s.overview,
 'GET /api/studio/projects/project/episodes/1/storyboard':()=>s.detail1,
 'GET /api/studio/projects/project/episodes/2/storyboard':()=>makeDetail(2)};
install(baseRoutes);
let busyChanges=[],stageChanges=[],changed=0;
const props=stageProps({onBusyChange:v=>busyChanges.push(v),onChanged:async()=>{changed++;},onSelectStage:i=>stageChanges.push(i)});
let stage=mount(Stage,props);await flush();
const detail1Calls=()=>s.calls.filter(x=>x==='GET /api/studio/projects/project/episodes/1/storyboard').length;
assert.equal(s.calls.filter(x=>x==='GET /api/studio/projects/project/storyboards').length,1);
assert.equal(detail1Calls(),1);
assert.equal(all(stage.tree,n=>n.type?.name==='StoryboardShotCard').length,2);
assert(plain(stage.tree).includes('第 1 集分镜'));
assert.equal(pulses(),1);
await timer(5000);
assert.equal(detail1Calls(),2);assert.equal(pulses(),1);
document.hidden=true;for(const fn of env.listeners.get('visibilitychange')??[])fn();
assert.equal(pulses(),0);
document.hidden=false;for(const fn of env.listeners.get('visibilitychange')??[])fn();await flush();
assert.equal(detail1Calls(),3);assert.equal(pulses(),1);
s.detail1.inflight=false;
await timer(5000);
assert.equal(detail1Calls(),4);assert.equal(pulses(),0);
stage.close();
s.detail1=makeDetail(1,{inflight:false});install(baseRoutes);
stage=mount(Stage,stageProps());await flush();assert.equal(pulses(),0);stage.close();

// 2) 切换分集。
s.overview=makeOverview();s.detail1=makeDetail(1);install(baseRoutes);
stage=mount(Stage,stageProps());await flush();
const ep2Btn=buttons(stage,'第 2 集')[0];assert(ep2Btn);
ep2Btn.props.onClick();await flush();
assert.equal(s.calls.filter(x=>x==='GET /api/studio/projects/project/episodes/2/storyboard').length,1);
assert(plain(stage.tree).includes('这一集还没有分镜'));
assert.equal(buttons(stage,'第 2 集')[0].props['aria-pressed'],true);
stage.close();

// 3) 报价弹窗流程。
s.overview=makeOverview();s.detail1=makeDetail(1,{inflight:false});
install({...baseRoutes,
 'POST /api/studio/projects/project/episodes/1/storyboard/quote':()=>planQuote,
 'POST /api/studio/projects/project/episodes/1/storyboard/start':()=>makeDetail(1,{inflight:true})});
let changed3=0,busy3=[];
stage=mount(Stage,stageProps({onChanged:async()=>{changed3++;},onBusyChange:v=>busy3.push(v)}));await flush();
const quoteBtn=buttons(stage,'报价拆镜')[0];assert(quoteBtn);assert(!quoteBtn.props.disabled);
quoteBtn.props.onClick();await flush();
const quoteReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/projects/project/episodes/1/storyboard/quote');assert(quoteReq);
assert.deepEqual(quoteReq.body.tags,{scene_type:'dialogue',position:'body',pace:'mid',emotion:'',cast_count:1,realism:'photoreal',setting:'interior',sensitive:[]});
assert.equal(quoteReq.body.target_seconds,120);assert.equal(quoteReq.body.video_model,'wan');
assert.equal(quoteReq.body.use_kb,true);assert.equal(quoteReq.body.use_review,true);
const dialog=named(stage,'StoryboardQuoteDialog');assert(dialog);assert.equal(dialog.props.quote.id,'q-plan');
const changedBeforeConfirm=changed3;
await dialog.props.onConfirm();await flush();
const startReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/projects/project/episodes/1/storyboard/start');assert(startReq);
assert.deepEqual(startReq.body,{quote_id:'q-plan'});
assert(!named(stage,'StoryboardQuoteDialog'));
assert(changed3>changedBeforeConfirm);
assert(busy3.includes(true)&&busy3.includes(false));
buttons(stage,'报价拆镜')[0].props.onClick();await flush();
const dialog2=named(stage,'StoryboardQuoteDialog');assert(dialog2);dialog2.props.onClose();await flush();
assert(!named(stage,'StoryboardQuoteDialog'));
stage.close();

// 4) 门禁跳转。
const pendingItems=[{id:'i1',name:'阿甲',kind:'character'},{id:'i2',name:'阿乙',kind:'character'}];
install({
 'GET /api/studio/projects/project/storyboards':()=>makeOverview({g0:false,setup:false,style:false,g1Ready:false,pendingItems}),
 'GET /api/studio/projects/project/episodes/1/storyboard':()=>makeDetail(1,{ready:false,pendingItems})});
let stages=[];
stage=mount(Stage,stageProps({onSelectStage:i=>stages.push(i)}));await flush();
const gateText=plain(stage.tree);
assert(gateText.includes('前置门禁尚未满足'));
assert(gateText.includes('待定妆条目：阿甲、阿乙'));
const toCasting=buttons(stage,'前往②定妆')[0];assert(toCasting);toCasting.props.onClick();await flush();
assert.deepEqual(stages,[1]);
const toClips=buttons(stage,'前往④镜头')[0];assert(toClips);toClips.props.onClick();
assert.deepEqual(stages,[1,3]);
assert(buttons(stage,'报价拆镜')[0].props.disabled);
stage.close();

// 5) StudioWorkbench 切到 ③分镜挂载 StoryboardStage，并透传阶段切换。
const access={enabled:true,caps:{daily_cny:100,max_quote_cny:20,brain_monthly_usd:40,brain_month_used_usd:0,inflight:{wan:1,seedance:1}},today:{committed_cny:0,remaining_cny:100}};
const wbProject={id:'project',title:'分镜测试',aspect:'16:9',brain_provider:'qwen',created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00',source_kind:null};
install({
 'GET /api/studio/access':access,
 'GET /api/studio/projects/project':wbProject,
 'GET /api/studio/projects/project/jobs':[],
 'GET /api/studio/brain/providers':[{id:'claude',label:'Claude',available:false,reason:'未配置'},{id:'qwen',label:'千问',available:true,model:'qwen3.8-max'},{id:'deepseek',label:'DeepSeek',available:true,model:'deepseek-flash'}],
 'GET /api/studio/projects/project/review-provider':{review_provider:'qwen',brain_provider:'qwen',same_as_director:true},
 'GET /api/studio/projects/project/storyboards':makeOverview(),
 'GET /api/studio/projects/project/episodes/1/storyboard':makeDetail(1)});
const page=mount(load('components/studio/StudioWorkbench.tsx').AccountStudioWorkbench,{id:'project',owner:env.owner,embedded:true});await flush();
const tabs=()=>all(page.tree,n=>n.type==='button'&&n.props?.role==='tab');
assert.equal(tabs().length,5);
assert.equal(tabs()[3].props['aria-selected'],true);
tabs()[2].props.onClick();await flush();
assert.equal(tabs()[2].props['aria-selected'],true);
const stageEl=named(page,'StoryboardStage');assert(stageEl);
assert.equal(stageEl.props.project.id,'project');
assert.equal(stageEl.props.owner,env.owner);
assert.equal(typeof stageEl.props.onSelectStage,'function');
stageEl.props.onSelectStage(1);await flush();
assert.equal(tabs()[1].props['aria-selected'],true);
assert(named(page,'CastingStage'));
tabs()[2].props.onClick();await flush();
named(page,'StoryboardStage').props.onSelectStage(3);await flush();
assert.equal(tabs()[3].props['aria-selected'],true);
assert(named(page,'ClipComposer'));
page.close();
process.stdout.write(JSON.stringify(true));
""") is True


def test_t8_storyboard_quote_dialog_components_translations_and_confirm():
    assert probe_frontend(r"""
const Dialog=load('components/studio/StoryboardQuoteDialog.tsx').default;
const plain=node=>Array.isArray(node)?node.map(plain).join(''):node==null||typeof node==='boolean'?'':typeof node==='object'?plain(node.props?.children):String(node);
const future='2099-01-01T00:00:00Z',past='2000-01-01T00:00:00Z';
const mixedPlan={id:'q-plan',kind:'storyboard_plan',items:[
 {item_id:'shot_plan',name:'整集拆镜',versions:1,unit:0.5,est:0.5,currency:'USD'},
 {item_id:'cross_review',name:'交叉审核',versions:1,unit:0.2,est:0.2,currency:'CNY'}],
 total:null,currency:'mixed',totals:{CNY:0.2,USD:0.5},expires_at:future,meta:{}};
let confirmed=0,closed=0;
let dialog=mount(Dialog,{quote:mixedPlan,model:'qwen',busy:false,onConfirm:async()=>{confirmed++;},onClose:()=>{closed++;}});
let body=plain(dialog.tree);
assert.equal(named(dialog,'BreakdownDialog').props.title,'确认整集拆镜报价');
assert(body.includes('报价类型：整集拆镜'));
assert(body.includes('模型：qwen'));
assert(body.includes('1 版 × $0.5000 = $0.5000'));
assert(body.includes('1 版 × ¥0.2000 = ¥0.2000'));
assert(body.includes('合计 ¥0.2000 + $0.5000'));
assert(body.includes('人民币与美元分开计价'));
assert(body.includes('15 分钟'));
assert(body.includes('报价剩余有效时间'));
const wrap=()=>named(dialog,'BreakdownDialog');
assert(wrap());
assert.equal(wrap().props.title,'确认整集拆镜报价');
assert.equal(wrap().props.confirmLabel,'确认拆镜');
assert.equal(wrap().props.disabled,false);
assert.equal(wrap().props.busy,false);
await wrap().props.onConfirm();
assert.equal(confirmed,1);
wrap().props.onClose();
assert.equal(closed,1);
dialog.close();

const keyQuote={id:'q-kf',kind:'storyboard_keyframes',items:[
 {item_id:'keyframe:s1',name:'第 1 镜关键帧',versions:2,unit:0.3,est:0.6,currency:'CNY',shot_no:1}],
 total:0.6,currency:'CNY',totals:{CNY:0.6,USD:0},expires_at:future,aspect:'9:16',keyframe_size:'1440x2560',meta:{}};
dialog=mount(Dialog,{quote:keyQuote,model:'',busy:false,onConfirm:async()=>{},onClose:()=>{}});
body=plain(dialog.tree);
assert.equal(named(dialog,'BreakdownDialog').props.title,'确认关键帧生成报价');
assert(body.includes('Seedream 5.5 · 1440×2560'));
assert(body.includes('2 版 × ¥0.3000 = ¥0.6000'));
assert(body.includes('不会自动触发看图质检'));
assert.equal(named(dialog,'BreakdownDialog').props.confirmLabel,'确认生成关键帧');
dialog.close();

const keyQuote169={...keyQuote,id:'q-kf2',aspect:'16:9',keyframe_size:'2560x1440'};
dialog=mount(Dialog,{quote:keyQuote169,model:'',busy:false,onConfirm:async()=>{},onClose:()=>{}});
assert(plain(dialog.tree).includes('Seedream 5.5 · 2560×1440'));
dialog.close();

const kinds=[
 ['storyboard_plan','整集拆镜','确认拆镜'],
 ['storyboard_shot_regen','单镜重拆','确认重拆'],
 ['storyboard_keyframes','关键帧生成','确认生成关键帧'],
 ['storyboard_frame_qc','看图质检','确认看图质检'],
 ['storyboard_videos','视频提交','确认提交视频']];
for(const [kind,label,confirmLabel] of kinds){
 const quote={id:'q-'+kind,kind,items:[{name:'项目',est:1,currency:'CNY'}],total:1,currency:'CNY',totals:{CNY:1,USD:0},expires_at:future};
 const inst=mount(Dialog,{quote,model:'千问',busy:false,onConfirm:async()=>{},onClose:()=>{}});
 const text=plain(inst.tree);
 assert.equal(named(inst,'BreakdownDialog').props.title,'确认'+label+'报价',kind);
 assert(text.includes('报价类型：'+label),kind);
 assert.equal(named(inst,'BreakdownDialog').props.confirmLabel,confirmLabel,kind);
 assert(text.includes('合计'),kind);
 inst.close();
}

dialog=mount(Dialog,{quote:{...mixedPlan,id:'q-expired',expires_at:past},model:'qwen',busy:false,onConfirm:async()=>{throw new Error('不应确认');},onClose:()=>{}});
assert(plain(dialog.tree).includes('报价已过期，请取消后重新报价'));
assert.equal(named(dialog,'BreakdownDialog').props.disabled,true);
await assert.rejects(()=>named(dialog,'BreakdownDialog').props.onConfirm(),/报价已过期/);
assert.equal([...env.timers.values()].filter(t=>t.delay===1000).length,1);
dialog.close();
assert.equal([...env.timers.values()].filter(t=>t.delay===1000).length,0);
    process.stdout.write(JSON.stringify(true));
""") is True


# ---------------------------------------------------------------------------
# Round 2 返修补充：uncertain 闭环（后端）
# ---------------------------------------------------------------------------

def test_t2_plan_uncertain_inflight_conflicts_release_and_delete(b2):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(
        owner="owner", title="拆镜不确定", brain_provider="claude", review_provider="qwen"))
    pid = bundle["pid"]
    body = {"tags": TAGS_BODY, "target_seconds": 45, "video_model": "wan",
            "use_kb": False, "use_review": True}
    first_quote = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                              headers=owner, json=body)
    second_quote = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                               headers=owner, json=body)
    assert first_quote.status_code == 200, first_quote.text
    assert second_quote.status_code == 200, second_quote.text
    first_id, second_id = first_quote.json()["id"], second_quote.json()["id"]
    started = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/start",
                          headers=owner, json={"quote_id": first_id})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    payload = json.loads(raw_rows(
        db_path, "SELECT items_json FROM studio_quotes WHERE id=?", (first_id,))[0]["items_json"])
    shot_job_id = payload["shot_job_id"]
    review_job_id = payload["review_job_id"]
    assert shot_job_id and review_job_id
    state["behaviors"]["episode_shot_plan"] = (
        lambda provider, model, task, inputs, images, repair:
        brain.BrainProviderError(
            "uncertain", "response_interrupted",
            "导演调用结果不确定，可能已扣费，请核对账单后手动释放"))
    run(storyboard_jobs.run_plan(first_id))
    state["behaviors"].pop("episode_shot_plan", None)
    uncertain_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (shot_job_id,))[0]
    assert uncertain_row["status"] == "uncertain"
    assert Decimal(uncertain_row["reserved_amount"]) > 0
    cancelled_review = raw_rows(
        db_path, "SELECT * FROM studio_jobs WHERE id=?", (review_job_id,))[0]
    assert cancelled_review["status"] == "cancelled"
    assert Decimal(cancelled_review["reserved_amount"]) == 0
    detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["inflight"] is False
    assert detail_body["active_plan_job"]["id"] == shot_job_id
    assert detail_body["active_plan_job"]["status"] == "uncertain"
    assert detail_body["storyboard"]["status"] == "failed"
    assert run(spend.brain_month_used("owner")) == pricing.money(
        Decimal(uncertain_row["reserved_amount"]))
    assert_uncertain_conflict(client.post(
        f"/studio/projects/{pid}/episodes/1/storyboard/quote", headers=owner, json=body))
    assert_uncertain_conflict(client.post(
        f"/studio/projects/{pid}/episodes/1/storyboard/start",
        headers=owner, json={"quote_id": second_id}))
    assert raw_rows(db_path, "SELECT status FROM studio_quotes WHERE id=?",
                    (second_id,))[0]["status"] == "open"
    blocked_delete = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_delete.status_code == 409
    released = post_release_job(client, owner, shot_job_id)
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "released"
    assert_released_job(db_path, shot_job_id)
    assert run(spend.brain_month_used("owner")) == Decimal(0)
    after_release = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert after_release.status_code == 200
    after_body = after_release.json()
    assert after_body["inflight"] is False
    assert after_body["active_plan_job"] is None
    requoted = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                           headers=owner, json=body)
    assert requoted.status_code == 200, requoted.text
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text


def test_t2_review_uncertain_inflight_conflicts_release_and_delete(b2):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(
        owner="owner", title="审核不确定", brain_provider="qwen", review_provider="claude"))
    pid = bundle["pid"]
    body = {"tags": TAGS_BODY, "target_seconds": 45, "video_model": "wan",
            "use_kb": False, "use_review": True}
    first_quote = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                              headers=owner, json=body)
    second_quote = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                               headers=owner, json=body)
    assert first_quote.status_code == 200, first_quote.text
    assert second_quote.status_code == 200, second_quote.text
    first_id, second_id = first_quote.json()["id"], second_quote.json()["id"]
    started = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/start",
                          headers=owner, json={"quote_id": first_id})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    payload = json.loads(raw_rows(
        db_path, "SELECT items_json FROM studio_quotes WHERE id=?", (first_id,))[0]["items_json"])
    shot_job_id = payload["shot_job_id"]
    review_job_id = payload["review_job_id"]
    assert shot_job_id and review_job_id
    state["behaviors"]["cross_review"] = (
        lambda provider, model, task, inputs, images, repair:
        brain.BrainProviderError(
            "uncertain", "response_interrupted",
            "审核调用结果不确定，可能已扣费，请核对账单后手动释放"))
    run(storyboard_jobs.run_plan(first_id))
    state["behaviors"].pop("cross_review", None)
    shot_final = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (shot_job_id,))[0]
    assert shot_final["status"] == "succeeded"
    uncertain_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (review_job_id,))[0]
    assert uncertain_row["status"] == "uncertain"
    assert Decimal(uncertain_row["reserved_amount"]) > 0
    detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["inflight"] is False
    assert detail_body["active_plan_job"] is None
    assert detail_body["active_review_job"]["id"] == review_job_id
    assert detail_body["active_review_job"]["status"] == "uncertain"
    assert detail_body["storyboard"]["status"] == "ready"
    assert len(detail_body["storyboard"]["shots"]) == 2
    assert run(spend.brain_month_used("owner")) == pricing.money(
        Decimal(uncertain_row["reserved_amount"]))
    assert_uncertain_conflict(client.post(
        f"/studio/projects/{pid}/episodes/1/storyboard/quote", headers=owner, json=body))
    assert_uncertain_conflict(client.post(
        f"/studio/projects/{pid}/episodes/1/storyboard/start",
        headers=owner, json={"quote_id": second_id}))
    blocked_delete = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_delete.status_code == 409
    released = post_release_job(client, owner, review_job_id)
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "released"
    assert_released_job(db_path, review_job_id)
    assert run(spend.brain_month_used("owner")) == Decimal(0)
    after_release = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert after_release.status_code == 200
    after_body = after_release.json()
    assert after_body["inflight"] is False
    assert after_body["active_plan_job"] is None
    assert after_body["active_review_job"] is None
    requoted = client.post(f"/studio/projects/{pid}/episodes/1/storyboard/quote",
                           headers=owner, json=body)
    assert requoted.status_code == 200, requoted.text
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text


def _start_uncertain_regen_for_test(b2, title):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title=title))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(2, asset_ids=[bundle["items"]["阿甲"]["id"]])]))
    shot = shots[0]
    first_quote = client.post(f"/studio/shots/{shot['id']}/regenerate/quote",
                              headers=owner, json={"instruction": "动作更克制"})
    second_quote = client.post(f"/studio/shots/{shot['id']}/regenerate/quote",
                               headers=owner, json={"instruction": "改用固定机位"})
    assert first_quote.status_code == 200, first_quote.text
    assert second_quote.status_code == 200, second_quote.text
    first_id, second_id = first_quote.json()["id"], second_quote.json()["id"]
    started = client.post(f"/studio/shots/{shot['id']}/regenerate/start",
                          headers=owner, json={"quote_id": first_id})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    job_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE quote_id=?", (first_id,))[0]
    job_id = job_row["id"]
    state["behaviors"]["episode_shot_plan"] = (
        lambda provider, model, task, inputs, images, repair:
        brain.BrainProviderError(
            "uncertain", "response_interrupted",
            "单镜重拆结果不确定，可能已扣费，请核对账单后手动释放"))
    run(storyboard_jobs.run_shot_regen(first_id))
    state["behaviors"].pop("episode_shot_plan", None)
    uncertain_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_id,))[0]
    assert uncertain_row["status"] == "uncertain"
    assert Decimal(uncertain_row["reserved_amount"]) > 0
    detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["inflight"] is False
    assert detail_body["active_plan_job"] is None
    assert detail_body["active_review_job"] is None
    detail_shot = detail_body["storyboard"]["shots"][0]
    assert detail_shot["regen_job"]["id"] == job_id
    assert detail_shot["regen_job"]["status"] == "uncertain"
    return {
        "client": client, "owner": owner, "db_path": db_path, "pid": pid,
        "shot": shot, "job_id": job_id, "second_id": second_id,
    }


def test_t3_regen_uncertain_inflight_conflicts(b2):
    started = _start_uncertain_regen_for_test(b2, "重拆不确定")
    client, owner, db_path = started["client"], started["owner"], started["db_path"]
    pid, shot, job_id, second_id = (
        started["pid"], started["shot"], started["job_id"], started["second_id"])
    assert_uncertain_conflict(client.post(
        f"/studio/shots/{shot['id']}/regenerate/quote", headers=owner,
        json={"instruction": "动作更克制"}))
    assert_uncertain_conflict(client.post(
        f"/studio/shots/{shot['id']}/regenerate/start", headers=owner,
        json={"quote_id": second_id}))
    blocked_delete = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_delete.status_code == 409
    released = post_release_job(client, owner, job_id)
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "released"
    assert_released_job(db_path, job_id)
    after_release = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert after_release.status_code == 200
    assert after_release.json()["inflight"] is False
    requoted = client.post(f"/studio/shots/{shot['id']}/regenerate/quote",
                           headers=owner, json={"instruction": "动作更克制"})
    assert requoted.status_code == 200, requoted.text
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text


def test_t3_regen_uncertain_release_requote_and_delete(b2):
    started = _start_uncertain_regen_for_test(b2, "重拆不确定释放")
    client, owner, db_path = started["client"], started["owner"], started["db_path"]
    pid, shot, job_id = started["pid"], started["shot"], started["job_id"]
    blocked_delete = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_delete.status_code == 409
    released = post_release_job(client, owner, job_id)
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "released"
    assert_released_job(db_path, job_id)
    after_release = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert after_release.status_code == 200
    assert after_release.json()["inflight"] is False
    requoted = client.post(f"/studio/shots/{shot['id']}/regenerate/quote",
                           headers=owner, json={"instruction": "动作更克制"})
    assert requoted.status_code == 200, requoted.text
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text


def test_t4_keyframes_uncertain_priority_release_requote_and_delete(b2, monkeypatch):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)

    class FakeGenResult:
        def __init__(self, png, width, height, model=image_seedream.DEFAULT_MODEL):
            self.png = png
            self.width = width
            self.height = height
            self.model = model

    calls = {"count": 0}

    async def fake_generate(prompt, *, aspect, reference_images):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("模拟上游断连")
        width, height = {"16:9": (2560, 1440), "9:16": (1440, 2560)}[aspect]
        return FakeGenResult(png_bytes("RGB", (width, height)), width, height)

    monkeypatch.setattr(casting_jobs, "_generate_keyframe", fake_generate)
    bundle = run(seed_ready_project(owner="owner", title="关键帧不确定"))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1, asset_ids=[bundle["items"]["阿甲"]["id"]])]))
    shot = shots[0]
    first_quote = client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot["id"], "versions": 2}]})
    second_quote = client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot["id"], "versions": 1}]})
    assert first_quote.status_code == 200, first_quote.text
    assert second_quote.status_code == 200, second_quote.text
    first_id, second_id = first_quote.json()["id"], second_quote.json()["id"]
    before_jobs = len(state["scheduled_image"])
    started = client.post(f"/studio/storyboards/{sb['id']}/keyframes/start",
                          headers=owner, json={"quote_id": first_id})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    job_ids = state["scheduled_image"][before_jobs:]
    assert len(job_ids) == 2
    run(casting_jobs.execute(job_ids[0]))
    run(casting_jobs.execute(job_ids[1]))
    first_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_ids[0],))[0]
    second_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_ids[1],))[0]
    assert first_row["status"] == "uncertain"
    assert Decimal(first_row["reserved_amount"]) > 0
    assert second_row["status"] == "succeeded" and second_row["result_asset_id"]
    shot_row = raw_rows(db_path, "SELECT * FROM studio_shots WHERE id=?", (shot["id"],))[0]
    assert shot_row["keyframe_job_id"] == job_ids[1]
    assert shot_row["keyframe_asset_id"] == second_row["result_asset_id"]
    detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["inflight"] is False
    detail_shot = detail_body["storyboard"]["shots"][0]
    assert detail_shot["keyframe_job"]["id"] == job_ids[0]
    assert detail_shot["keyframe_job"]["status"] == "uncertain"
    assert detail_shot["keyframe_asset_id"] == second_row["result_asset_id"]
    assert_uncertain_conflict(client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot["id"], "versions": 1}]}))
    assert_uncertain_conflict(client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/start", headers=owner,
        json={"quote_id": second_id}))
    blocked_delete = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_delete.status_code == 409
    released = post_release_job(client, owner, job_ids[0])
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "released"
    assert_released_job(db_path, job_ids[0])
    after_release = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert after_release.status_code == 200
    after_body = after_release.json()
    assert after_body["inflight"] is False
    after_shot = after_body["storyboard"]["shots"][0]
    assert after_shot["keyframe_job"]["id"] == job_ids[1]
    assert after_shot["keyframe_job"]["status"] == "succeeded"
    requoted = client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot["id"], "versions": 1}]})
    assert requoted.status_code == 200, requoted.text
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text


def test_t4_keyframes_multiple_uncertain_release_next_then_fallback(b2, monkeypatch):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)

    class FakeGenResult:
        def __init__(self, png, width, height, model=image_seedream.DEFAULT_MODEL):
            self.png = png
            self.width = width
            self.height = height
            self.model = model

    calls = {"count": 0}

    async def fake_generate(prompt, *, aspect, reference_images):
        calls["count"] += 1
        if calls["count"] <= 2:
            raise RuntimeError("模拟上游断连")
        width, height = {"16:9": (2560, 1440), "9:16": (1440, 2560)}[aspect]
        return FakeGenResult(png_bytes("RGB", (width, height)), width, height)

    monkeypatch.setattr(casting_jobs, "_generate_keyframe", fake_generate)
    bundle = run(seed_ready_project(owner="owner", title="多关键帧不确定"))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[
        make_shot(1, asset_ids=[bundle["items"]["阿甲"]["id"]])]))
    shot = shots[0]
    quoted = client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot["id"], "versions": 3}]})
    assert quoted.status_code == 200, quoted.text
    before_jobs = len(state["scheduled_image"])
    started = client.post(f"/studio/storyboards/{sb['id']}/keyframes/start",
                          headers=owner, json={"quote_id": quoted.json()["id"]})
    assert started.status_code == 200, started.text
    job_ids = state["scheduled_image"][before_jobs:]
    assert len(job_ids) == 3
    for job_id in job_ids:
        run(casting_jobs.execute(job_id))
    statuses = [raw_rows(db_path, "SELECT status FROM studio_jobs WHERE id=?", (job_id,))[0]["status"]
                for job_id in job_ids]
    assert statuses == ["uncertain", "uncertain", "succeeded"]
    uncertain_ids = {job_ids[0], job_ids[1]}
    detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["inflight"] is False
    first_exposed = detail_body["storyboard"]["shots"][0]["keyframe_job"]
    assert first_exposed["status"] == "uncertain"
    assert first_exposed["id"] in uncertain_ids
    remaining_id = next(iter(uncertain_ids - {first_exposed["id"]}))
    released = post_release_job(client, owner, first_exposed["id"])
    assert released.status_code == 200, released.text
    assert_released_job(db_path, first_exposed["id"])
    second_detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert second_detail.status_code == 200
    second_body = second_detail.json()
    assert second_body["inflight"] is False
    second_exposed = second_body["storyboard"]["shots"][0]["keyframe_job"]
    assert second_exposed["id"] == remaining_id
    assert second_exposed["status"] == "uncertain"
    assert_uncertain_conflict(client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot["id"], "versions": 1}]}))
    blocked_delete = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_delete.status_code == 409
    released = post_release_job(client, owner, remaining_id)
    assert released.status_code == 200, released.text
    assert_released_job(db_path, remaining_id)
    final_detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert final_detail.status_code == 200
    final_body = final_detail.json()
    assert final_body["inflight"] is False
    final_shot = final_body["storyboard"]["shots"][0]
    assert final_shot["keyframe_job"]["id"] == job_ids[2]
    assert final_shot["keyframe_job"]["status"] == "succeeded"
    requoted = client.post(
        f"/studio/storyboards/{sb['id']}/keyframes/quote", headers=owner,
        json={"items": [{"shot_id": shot["id"], "versions": 1}]})
    assert requoted.status_code == 200, requoted.text
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text


def test_t5_frame_qc_uncertain_inflight_conflicts_release_and_delete(b2):
    client, state, db_path = b2["client"], b2["state"], b2["db_path"]
    owner = auth(b2)
    bundle = run(seed_ready_project(owner="owner", title="质检不确定"))
    pid = bundle["pid"]
    sb, shots = run(seed_storyboard(bundle, shots=[make_shot(1)]))
    shot = shots[0]
    run(attach_keyframe("owner", pid, shot["id"]))
    first_quote = client.post(
        f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
        json={"shot_ids": [shot["id"]]})
    second_quote = client.post(
        f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
        json={"shot_ids": [shot["id"]]})
    assert first_quote.status_code == 200, first_quote.text
    assert second_quote.status_code == 200, second_quote.text
    first_id, second_id = first_quote.json()["id"], second_quote.json()["id"]
    before_jobs = len(state["scheduled_brain"])
    started = client.post(f"/studio/storyboards/{sb['id']}/frame-qc/start",
                          headers=owner, json={"quote_id": first_id})
    assert started.status_code == 200, started.text
    assert started.json()["inflight"] is True
    job_ids = state["scheduled_brain"][before_jobs:]
    assert len(job_ids) == 1
    job_id = job_ids[0]
    state["behaviors"]["frame_qc"] = (
        lambda provider, model, task, inputs, images, repair:
        brain.BrainProviderError(
            "uncertain", "response_interrupted",
            "看图质检结果不确定，可能已扣费，请核对账单后手动释放"))
    run(brain_jobs._background(job_id))
    state["behaviors"].pop("frame_qc", None)
    uncertain_row = raw_rows(db_path, "SELECT * FROM studio_jobs WHERE id=?", (job_id,))[0]
    assert uncertain_row["status"] == "uncertain"
    assert Decimal(uncertain_row["reserved_amount"]) > 0
    assert Decimal(uncertain_row["reserved_cny"]) > 0
    detail = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["inflight"] is False
    detail_shot = detail_body["storyboard"]["shots"][0]
    assert detail_shot["qc_job"]["id"] == job_id
    assert detail_shot["qc_job"]["status"] == "uncertain"
    assert_uncertain_conflict(client.post(
        f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
        json={"shot_ids": [shot["id"]]}))
    assert_uncertain_conflict(client.post(
        f"/studio/storyboards/{sb['id']}/frame-qc/start", headers=owner,
        json={"quote_id": second_id}))
    blocked_delete = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert blocked_delete.status_code == 409
    released = post_release_job(client, owner, job_id)
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "released"
    assert_released_job(db_path, job_id)
    after_release = client.get(f"/studio/projects/{pid}/episodes/1/storyboard", headers=owner)
    assert after_release.status_code == 200
    assert after_release.json()["inflight"] is False
    requoted = client.post(
        f"/studio/storyboards/{sb['id']}/frame-qc/quote", headers=owner,
        json={"shot_ids": [shot["id"]]})
    assert requoted.status_code == 200, requoted.text
    deleted = client.delete(f"/studio/projects/{pid}", headers=owner)
    assert deleted.status_code == 200, deleted.text


# ---------------------------------------------------------------------------
# Round 2 返修补充：uncertain 前端释放与报价模型（T8）
# ---------------------------------------------------------------------------

def test_t8_storyboard_shot_card_uncertain_release_and_queued_cancel():
    assert probe_frontend(r"""
const ShotCard=load('components/studio/StoryboardShotCard.tsx').default;
const studioLib=load('lib/studio.ts');
const plain=node=>Array.isArray(node)?node.map(plain).join(''):node==null||typeof node==='boolean'?'':typeof node==='object'?plain(node.props?.children):String(node);
const buttons=(inst,text)=>all(inst.tree,n=>n.type==='button'&&plain(n).includes(text));
const requests=[];
const core=async(url,init={})=>{
 const method=(init.method??'GET').toUpperCase();
 let body;if(typeof init.body==='string'&&init.body.length)body=JSON.parse(init.body);
 requests.push({method,url,body,signal:init.signal});
 return {ok:true,status:200,json:async()=>clone({id:'released-job',status:'released'}),blob:async()=>new Blob([])};
};
auth.apiFetch=core;
agents.apiJson=async(url,init={})=>{
 const response=await core(url,init);
 const data=await response.json().catch(()=>null);
 if(!response.ok){const detail=data?.detail??data?.error;throw new ApiError(typeof detail==='string'?detail:'请求失败',response.status);}
 if(data===null)throw new Error('服务器未返回完整数据，请重试。');
 return data;
};
function baseShot(extra={}){return {id:'shot-1',storyboard_id:'sb-1',project_id:'project',owner:env.owner,shot_no:1,beat:'节拍1',shot_size:'中景',angle:'平视',camera:'固定机位',action:'她推门',first_frame_prompt:'旧院门口',video_prompt:'她推门',sound_intent:'风声',edit_duration_s:2.5,gen_duration_s:5,asset_ids:[],dialogue_lines:[],sensitive:[],basis:[],keyframe_asset_id:'asset-kf',keyframe_job_id:null,video_asset_id:null,video_job_id:null,status:'keyframe_ready',keyframes:[{id:'asset-kf',version_no:1,archived:false,meta:null}],keyframe_job:null,video_job:null,qc_job:null,regen_job:null,frame_qc:null,...extra};}
const cardProps=shot=>({shot,availableItems:[],lint:[],selected:false,busy:false,onToggleSelect:()=>{},onPatch:async()=>{},onSelectKeyframe:async()=>{},onQuoteKeyframes:async()=>{},onQuoteFrameQc:async()=>{},onQuoteShotRegen:async()=>{},onQuoteVideo:async()=>{},onCancelJob:async id=>{await studioLib.cancelStudioJob(id);},onRecheckJob:async id=>{await studioLib.recheckStudioJob(id);},onLinkTask:async(id,taskId)=>{await studioLib.linkStudioTask(id,taskId);},onReleaseJob:async id=>{await studioLib.releaseStudioJob(id);}});
const uncertainShot=baseShot({
 keyframe_job:{id:'kf-uncertain',status:'uncertain',error_message:'上游断开'},
 qc_job:{id:'qc-uncertain',status:'uncertain',error_message:'视觉断开'},
 regen_job:{id:'regen-uncertain',status:'uncertain',error_message:'导演断开'},
});
let card=mount(ShotCard,cardProps(uncertainShot));await flush();
let text=plain(card.tree);
assert(text.includes('关键帧任务结果不确定'));
assert(text.includes('看图质检任务结果不确定'));
assert(text.includes('单镜重拆任务结果不确定'));
assert(text.includes('关键帧任务：结果不确定'));
assert(text.includes('质检任务：结果不确定'));
assert(text.includes('重拆任务：结果不确定'));
assert.equal(buttons(card,'确认未扣费释放').length,3);
const expectedIds=['kf-uncertain','qc-uncertain','regen-uncertain'];
for(let i=0;i<expectedIds.length;i++){
 const button=buttons(card,'确认未扣费释放')[i];assert(button);assert(!button.props.disabled);
 button.props.onClick();await flush();
 const matching=requests.filter(r=>r.method==='POST'&&r.url.endsWith('/release'));
 assert.equal(matching.length,i+1);
 const req=matching[i];
 assert.equal(req.url,'/api/studio/jobs/'+expectedIds[i]+'/release');
 assert.deepEqual(req.body,{not_charged:true});
}
card.close();
const queuedShot=baseShot({keyframe_job:{id:'kf-queued',status:'queued'},keyframe_job_id:'kf-queued'});
card=mount(ShotCard,cardProps(queuedShot));await flush();
assert(plain(card.tree).includes('关键帧任务：排队中'));
const cancelButton=buttons(card,'取消')[0];assert(cancelButton);assert(!cancelButton.props.disabled);
cancelButton.props.onClick();await flush();
const cancelReq=requests.find(r=>r.method==='POST'&&r.url==='/api/studio/jobs/kf-queued/cancel');assert(cancelReq);
assert.equal(cancelReq.body,undefined);
card.close();
assert.equal([...env.timers.values()].length,0);
process.stdout.write(JSON.stringify(true));
""") is True


def test_t8_storyboard_stage_plan_review_uncertain_release_refresh():
    assert probe_frontend(r"""
const Stage=load('components/studio/StoryboardStage.tsx').default;
const project={id:'project',title:'分镜项目',aspect:'16:9',brain_provider:'qwen',created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00'};
const TAGSET={scene_type:'dialogue',position:'body',pace:'mid',emotion:'',cast_count:1,realism:'photoreal',setting:'interior',sensitive:[]};
const plain=node=>Array.isArray(node)?node.map(plain).join(''):node==null||typeof node==='boolean'?'':typeof node==='object'?plain(node.props?.children):String(node);
const buttons=(inst,text)=>all(inst.tree,n=>n.type==='button'&&plain(n).includes(text));
const pulses=()=>[...env.timers.values()].filter(t=>t.delay===5000).length;
function g1(){return {episode_no:1,episode_id:'ep-1',episode_title:'第一集',g0_approved:true,setup_confirmed:true,style_chosen:true,keyframe_size:'2560x1440',ready:true,total:2,approved:2,skipped:0,pending:0,pending_items:[],missing_voices:[],items:[]};}
function makeOverview(){return {g0_approved:true,setup_confirmed:true,style_chosen:true,aspect:'16:9',episodes:[{episode_no:1,title:'第一集',est_seconds:120,g1:g1(),storyboard:{id:'sb-1',status:'failed',shot_count:0,keyframe_count:0,video_count:0,lint_warn_count:0,updated_at:'2026-01-01 00:00:00',revision:1}}]};}
function makeDetail(){return {episode:{no:1,id:'ep-1',title:'第一集',est_seconds:120,source_range:'第 1 块'},g1:g1(),setup:{aspect:'16:9',resolution:'480P',video_model:'wan',language:'zh',sheet_size:'2560x1440',confirmed_at:'2026-01-01 00:00:00'},aspect:'16:9',keyframe_size:'2560x1440',review_provider:'qwen',brain_provider:'qwen',available_items:[],storyboard:{id:'sb-1',project_id:'project',owner:env.owner,breakdown_id:'bd',episode_id:'ep-1',episode_no:1,status:'failed',template_id:null,deviations:'',video_model:'wan',aspect:'16:9',tags:TAGSET,lint:[],review:null,brain_job_id:'job-1',revision:1,created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00',shots:[]},active_plan_job:{id:'plan-job-1',status:'uncertain',error_message:'导演调用结果不确定'},active_review_job:{id:'review-job-1',status:'uncertain',error_message:'审核调用结果不确定'},inflight:false};}
const s={};
function install(routes){
 s.calls=[];s.requests=[];
 const core=async(url,init={})=>{
  const method=(init.method??'GET').toUpperCase();
  s.calls.push(method+' '+url);
  let body;if(typeof init.body==='string'&&init.body.length)body=JSON.parse(init.body);
  s.requests.push({method,url,body,signal:init.signal});
  const path=url.split('?')[0];
  const handler=routes[method+' '+path]??routes[method+' *']??routes['* '+path]??routes['*'];
  if(!handler)return {ok:false,status:404,json:async()=>({detail:'Not Found'})};
  const value=typeof handler==='function'?await handler({url,method,body,init}):handler;
  return {ok:true,status:200,json:async()=>clone(value),blob:async()=>new Blob([])};
 };
 auth.apiFetch=core;
 agents.apiJson=async(url,init={})=>{
  const response=await core(url,init);
  const data=await response.json().catch(()=>null);
  if(!response.ok){const detail=data?.detail??data?.error;throw new ApiError(typeof detail==='string'?detail:'请求失败',response.status);}
  if(data===null)throw new Error('服务器未返回完整数据，请重试。');
  return data;
 };
}
s.overview=makeOverview();s.detail=makeDetail();
install({
 'GET /api/studio/projects/project/storyboards':()=>s.overview,
 'GET /api/studio/projects/project/episodes/1/storyboard':()=>s.detail,
 'POST /api/studio/jobs/plan-job-1/release':()=>{s.detail.active_plan_job=null;return {id:'plan-job-1',status:'released'};},
 'POST /api/studio/jobs/review-job-1/release':()=>{s.detail.active_review_job=null;return {id:'review-job-1',status:'released'};}
});
let changed=0;
const stage=mount(Stage,{project,owner:env.owner,busy:false,onBusyChange:()=>{},onChanged:async()=>{changed++;},onSelectStage:()=>{}});
await flush();
let text=plain(stage.tree);
assert(text.includes('拆镜任务结果不确定'));
assert(text.includes('交叉审核结果不确定'));
assert(text.includes('请先核对账单'));
assert.equal(pulses(),0);
assert.equal(buttons(stage,'确认未扣费释放').length,2);
const detailCalls=()=>s.calls.filter(x=>x==='GET /api/studio/projects/project/episodes/1/storyboard').length;
let before=detailCalls();
buttons(stage,'确认未扣费释放')[0].props.onClick();await flush();
let releaseReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/jobs/plan-job-1/release');assert(releaseReq);
assert.deepEqual(releaseReq.body,{not_charged:true});
assert(detailCalls()>before);
assert(changed>=1);
text=plain(stage.tree);
assert(!text.includes('拆镜任务结果不确定'));
assert(text.includes('交叉审核结果不确定'));
assert.equal(buttons(stage,'确认未扣费释放').length,1);
assert(text.includes('已确认未扣费并释放预留'));
before=detailCalls();
buttons(stage,'确认未扣费释放')[0].props.onClick();await flush();
releaseReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/jobs/review-job-1/release');assert(releaseReq);
assert.deepEqual(releaseReq.body,{not_charged:true});
assert(detailCalls()>before);
text=plain(stage.tree);
assert(!text.includes('交叉审核结果不确定'));
assert.equal(buttons(stage,'确认未扣费释放').length,0);
assert.equal(pulses(),0);
stage.close();
assert.equal([...env.timers.values()].length,0);
process.stdout.write(JSON.stringify(true));
""") is True


def test_t8_storyboard_frame_qc_quote_model_display():
    assert probe_frontend(r"""
const Stage=load('components/studio/StoryboardStage.tsx').default;
const Dialog=load('components/studio/StoryboardQuoteDialog.tsx').default;
const plain=node=>Array.isArray(node)?node.map(plain).join(''):node==null||typeof node==='boolean'?'':typeof node==='object'?plain(node.props?.children):String(node);
const TAGSET={scene_type:'dialogue',position:'body',pace:'mid',emotion:'',cast_count:1,realism:'photoreal',setting:'interior',sensitive:[]};
function g1(){return {episode_no:1,episode_id:'ep-1',episode_title:'第一集',g0_approved:true,setup_confirmed:true,style_chosen:true,keyframe_size:'2560x1440',ready:true,total:2,approved:2,skipped:0,pending:0,pending_items:[],missing_voices:[],items:[]};}
function makeOverview(){return {g0_approved:true,setup_confirmed:true,style_chosen:true,aspect:'16:9',episodes:[{episode_no:1,title:'第一集',est_seconds:120,g1:g1(),storyboard:{id:'sb-1',status:'ready',shot_count:1,keyframe_count:1,video_count:0,lint_warn_count:0,updated_at:'2026-01-01 00:00:00',revision:1}}]};}
function makeShot(no=1){return {id:'shot-'+no,storyboard_id:'sb-1',project_id:'project',owner:env.owner,shot_no:no,beat:'节拍'+no,shot_size:'中景',angle:'平视',camera:'固定机位',action:'她推门',first_frame_prompt:'旧院门口',video_prompt:'她推门',sound_intent:'风声',edit_duration_s:2.5,gen_duration_s:5,asset_ids:['item-a'],dialogue_lines:[],sensitive:[],basis:[],keyframe_asset_id:'asset-kf',keyframe_job_id:null,video_asset_id:null,video_job_id:null,status:'keyframe_ready',keyframes:[{id:'asset-kf',version_no:1,archived:false,meta:null}],keyframe_job:null,video_job:null,qc_job:null,regen_job:null,frame_qc:null};}
function makeDetail(brainProvider,reviewProvider){return {episode:{no:1,id:'ep-1',title:'第一集',est_seconds:120,source_range:'第 1 块'},g1:g1(),setup:{aspect:'16:9',resolution:'480P',video_model:'wan',language:'zh',sheet_size:'2560x1440',confirmed_at:'2026-01-01 00:00:00'},aspect:'16:9',keyframe_size:'2560x1440',review_provider:reviewProvider,brain_provider:brainProvider,available_items:[{id:'item-a',bible_id:'bible-a',kind:'character',name:'阿甲',approved_asset_id:'asset-a'}],storyboard:{id:'sb-1',project_id:'project',owner:env.owner,breakdown_id:'bd',episode_id:'ep-1',episode_no:1,status:'ready',template_id:'scene-dialogue',deviations:'',video_model:'wan',aspect:'16:9',tags:TAGSET,lint:[],review:null,brain_job_id:'job-1',revision:1,created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00',shots:[makeShot(1)]},active_plan_job:null,active_review_job:null,inflight:false};}
const project={id:'project',title:'分镜项目',aspect:'16:9',brain_provider:'qwen',created_at:'2026-01-01 00:00:00',updated_at:'2026-01-01 00:00:00'};
const s={};
function install(routes){
 s.calls=[];s.requests=[];
 const core=async(url,init={})=>{
  const method=(init.method??'GET').toUpperCase();
  s.calls.push(method+' '+url);
  let body;if(typeof init.body==='string'&&init.body.length)body=JSON.parse(init.body);
  s.requests.push({method,url,body,signal:init.signal});
  const path=url.split('?')[0];
  const handler=routes[method+' '+path]??routes[method+' *']??routes['* '+path]??routes['*'];
  if(!handler)return {ok:false,status:404,json:async()=>({detail:'Not Found'})};
  const value=typeof handler==='function'?await handler({url,method,body,init}):handler;
  return {ok:true,status:200,json:async()=>clone(value),blob:async()=>new Blob([])};
 };
 auth.apiFetch=core;
 agents.apiJson=async(url,init={})=>{
  const response=await core(url,init);
  const data=await response.json().catch(()=>null);
  if(!response.ok){const detail=data?.detail??data?.error;throw new ApiError(typeof detail==='string'?detail:'请求失败',response.status);}
  if(data===null)throw new Error('服务器未返回完整数据，请重试。');
  return data;
 };
}
const routes={
 'GET /api/studio/projects/project/storyboards':()=>makeOverview(),
 'GET /api/studio/projects/project/episodes/1/storyboard':()=>s.detail,
 'POST /api/studio/storyboards/sb-1/frame-qc/quote':()=>s.quote,
 'POST /api/studio/storyboards/sb-1/frame-qc/start':()=>s.detail
};
const scenarios=[
 {name:'claude-off-top',brainProvider:'claude',reviewProvider:'off',quote:{provider:'claude',model:'claude-sonnet-5-5',meta:{}},model:'Claude · claude-sonnet-5-5',forbidden:['模型：关闭','模型：千问'],confirm:true},
 {name:'claude-qwen-meta',brainProvider:'claude',reviewProvider:'qwen',quote:{meta:{provider:'claude',model:'claude-sonnet-5-5'}},model:'Claude · claude-sonnet-5-5',forbidden:['模型：关闭','模型：千问'],confirm:false},
 {name:'claude-off-fallback',brainProvider:'claude',reviewProvider:'off',quote:{meta:{}},model:'Claude',forbidden:['模型：关闭','模型：千问'],confirm:false},
 {name:'qwen-vision',brainProvider:'qwen',reviewProvider:'qwen',quote:{provider:'qwen',model:'qwen3-vl-plus',meta:{provider:'qwen',model:'qwen3-vl-plus'}},model:'千问 · qwen3-vl-plus',forbidden:['模型：关闭','模型：Claude'],confirm:false},
 {name:'deepseek-vision',brainProvider:'deepseek',reviewProvider:'off',quote:{provider:'qwen',model:'qwen3-vl-plus',meta:{}},model:'千问 · qwen3-vl-plus',forbidden:['模型：关闭','模型：Claude'],confirm:false}
];
for(const scenario of scenarios){
 s.detail=makeDetail(scenario.brainProvider,scenario.reviewProvider);
 s.quote={id:'q-qc',kind:'storyboard_frame_qc',items:[{item_id:'qc:shot-1',name:'第 1 镜看图质检',est:0.1,currency:'CNY',versions:1}],total:0.1,currency:'CNY',totals:{CNY:0.1,USD:0},expires_at:'2099-01-01T00:00:00Z',meta:{},...scenario.quote};
 install(routes);
 const stage=mount(Stage,{project:{...project,brain_provider:scenario.brainProvider},owner:env.owner,busy:false,onBusyChange:()=>{},onChanged:async()=>{},onSelectStage:()=>{}});
 await flush();
 const card=all(stage.tree,n=>n.type?.name==='StoryboardShotCard')[0];assert(card,scenario.name);
 await card.props.onQuoteFrameQc();await flush();
 const dialog=named(stage,'StoryboardQuoteDialog');assert(dialog,scenario.name);
 assert.equal(dialog.props.model,scenario.model,scenario.name);
 assert(!dialog.props.model.includes('关闭'),scenario.name);
 if(scenario.name.startsWith('claude'))assert(!dialog.props.model.includes('千问'),scenario.name);
 const rendered=mount(Dialog,dialog.props);
 const dialogText=plain(rendered.tree);
 assert(dialogText.includes('模型：'+scenario.model),scenario.name);
 for(const forbidden of scenario.forbidden)assert(!dialogText.includes(forbidden),scenario.name);
 rendered.close();
 if(scenario.confirm){
  const beforeStart=s.requests.filter(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/frame-qc/start').length;
  await dialog.props.onConfirm();await flush();
  const startReq=s.requests.find(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/frame-qc/start');
  assert(startReq,scenario.name);
  assert.deepEqual(startReq.body,{quote_id:'q-qc'});
  assert(!named(stage,'StoryboardQuoteDialog'),scenario.name);
  assert.equal(s.requests.filter(r=>r.method==='POST'&&r.url==='/api/studio/storyboards/sb-1/frame-qc/start').length,beforeStart+1);
 }
 stage.close();
}
assert.equal([...env.timers.values()].filter(t=>t.delay===1000||t.delay===5000).length,0);
assert.equal([...env.timers.values()].length,0);
process.stdout.write(JSON.stringify(true));
""") is True


# ---------------------------------------------------------------------------
# T9 静态红线
# ---------------------------------------------------------------------------

BOLD_GUARDED_TSX = (
    "frontend/components/studio/StoryboardQuoteDialog.tsx",
    "frontend/components/studio/StoryboardShotCard.tsx",
    "frontend/components/studio/StoryboardStage.tsx",
    "frontend/components/studio/StudioWorkbench.tsx",
)


def test_t9_static_no_bold_redline():
    for relative in BOLD_GUARDED_TSX:
        path = ROOT / relative
        assert path.is_file(), relative
        source = path.read_text(encoding="utf-8")
        assert source.strip(), relative
        assert not re.search(r"font-(?:bold|semibold|medium|extrabold|black)\b", source, re.I), relative
        assert not re.search(
            r"font-weight\s*[:=]\s*[\"']?(?:[6-9]\d\d|bold|bolder)\b", source, re.I), relative
        assert not re.search(
            r"fontWeight\s*[:=]\s*[\"']?(?:[6-9]\d\d|bold|bolder)\b", source), relative
        assert not re.search(r"</?(?:b|strong)(?:\s[^>]*)?>", source, re.I), relative
