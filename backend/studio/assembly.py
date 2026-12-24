"""WO5 ⑤成片业务编排：概览、配音报价与确认、BGM 联动、渲染任务与成片下载。

本地 ffmpeg 合成免费（¥0.00），不写 studio_quotes、不扣 spend 额度；只有可选角色
配音走「先报价 → 15 分钟有效 → 单次确认原子预留 → 绝不自动重试」。所有入口都先
以 owner + project 校验归属，越权或不存在一律 404。
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
import hashlib
import json
import math
import uuid

from fastapi import HTTPException
from fastapi.responses import FileResponse, Response

from . import (assembly_jobs, breakdown_plan, casting, casting_jobs, pricing, render_engine,
               spend, storage, store, storyboard_store)
from .gate import PRIVATE_HEADERS
from song import media as song_media


DUBBING_INFLIGHT_STATUSES = ("queued", "submitting", "submitted", "running")
RENDER_ACTIVE_STATUSES = ("queued", "running")
QUOTE_TTL = timedelta(minutes=15)
MAX_SHOT_BATCH = 30
MAX_SUBTITLE_OVERRIDES = 500
_RENDER_BODY_FIELDS = {
    "bgm_source", "bgm_ref_id", "bgm_volume", "subtitle_style", "resolution",
    "transition", "transition_s", "bgm_loop", "include_shot_audio",
    "shot_audio_volume", "include_dubbing", "dubbing_volume", "subtitle_overrides",
}


# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------

def _decode_json(value, default):
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str) or not value:
        return default
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed is not None else default


def _load_spec(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _asset_meta(asset: dict) -> dict:
    meta = asset.get("meta")
    if isinstance(meta, dict):
        return meta
    parsed = _decode_json(asset.get("meta_json"), {})
    return parsed if isinstance(parsed, dict) else {}


def _line_index(meta: dict) -> int:
    value = meta.get("line_index", 0) if isinstance(meta, dict) else 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def _dialogue_lines(shot: dict) -> list:
    lines = shot.get("dialogue_lines")
    if not isinstance(lines, list):
        lines = _decode_json(shot.get("dialogue_lines_json"), [])
    return lines if isinstance(lines, list) else []


def _nonempty_text(line) -> str:
    if not isinstance(line, dict):
        return ""
    text = line.get("text")
    if not isinstance(text, str) or not text.strip():
        return ""
    return text.strip()


def _public_asset(asset: dict) -> dict:
    return {key: value for key, value in asset.items() if key != "rel_path"}


def _public_job(job: dict) -> dict:
    return {key: value for key, value in job.items() if key not in {"result_url", "run_token"}}


def _setup_public(project: dict) -> dict | None:
    """与 ③分镜一致的公开开工设置口径：未确认或缺失时为 None。"""
    if not project.get("setup_confirmed_at"):
        return None
    try:
        setup = casting._setup_json(project)
    except (TypeError, ValueError):
        setup = None
    if not isinstance(setup, dict):
        return None
    return {
        "aspect": project.get("aspect") or "16:9",
        **setup,
        "sheet_size": casting.SHEET_SIZE,
        "confirmed_at": project.get("setup_confirmed_at"),
    }


def _dub_public(asset: dict) -> dict:
    meta = _asset_meta(asset)
    duration = asset.get("duration_s")
    if duration is None:
        duration = meta.get("duration_s")
    return {
        "id": asset.get("id"),
        "version_no": asset.get("version_no"),
        "line_index": _line_index(meta),
        "speaker": meta.get("speaker") if isinstance(meta.get("speaker"), str) else "",
        "text": meta.get("text") if isinstance(meta.get("text"), str) else "",
        "duration_s": duration,
        "selected": meta.get("selected") is not False,
        "created_at": asset.get("created_at"),
    }


def _dub_sort_key(asset: dict):
    meta = _asset_meta(asset)
    version = asset.get("version_no")
    if isinstance(version, bool) or not isinstance(version, int):
        version = 0
    return (
        _line_index(meta),
        version,
        asset.get("created_at") or "",
        asset.get("id") or "",
    )


def _public_render(render: dict) -> dict:
    params = render.get("params")
    if not isinstance(params, dict):
        params = _decode_json(render.get("params_json"), {})
        if not isinstance(params, dict):
            params = {}
    return {
        "id": render.get("id"),
        "storyboard_id": render.get("storyboard_id"),
        "project_id": render.get("project_id"),
        "episode_no": render.get("episode_no"),
        "status": render.get("status"),
        "bgm_source": render.get("bgm_source"),
        "bgm_ref_id": render.get("bgm_ref_id"),
        "bgm_volume": render.get("bgm_volume"),
        "subtitle_style": render.get("subtitle_style"),
        "subtitle_asset_id": render.get("subtitle_asset_id"),
        "video_asset_id": render.get("video_asset_id"),
        "duration_s": render.get("duration_s"),
        "error_code": render.get("error_code"),
        "error_message": render.get("error_message"),
        "params": params,
        "created_at": render.get("created_at"),
        "updated_at": render.get("updated_at"),
        "finished_at": render.get("finished_at"),
    }


def _episode_brief(episode: dict) -> dict:
    est = episode.get("est_seconds")
    return {
        "no": episode.get("no"),
        "id": episode.get("id"),
        "title": episode.get("title") or "",
        "est_seconds": est if est is not None else 0,
    }


# ---------------------------------------------------------------------------
# 1. 成片概览
# ---------------------------------------------------------------------------

async def list_overview(pid: str, owner: str) -> dict:
    project = await store.get_project(pid, owner)
    episodes_payload = await breakdown_plan.get_episodes(pid, owner)
    aspect = project.get("aspect") or "16:9"
    breakdown_id = episodes_payload.get("breakdown_id")
    async with store.connection() as db:
        if breakdown_id:
            sb_rows = await store._many(
                db, """SELECT * FROM studio_storyboards WHERE project_id=? AND owner=?
                AND breakdown_id=? ORDER BY episode_no,id""", (pid, owner, breakdown_id))
        else:
            sb_rows = await store._many(
                db, """SELECT * FROM studio_storyboards WHERE project_id=? AND owner=?
                ORDER BY episode_no,id""", (pid, owner))
        storyboard_map = {}
        for row in sb_rows:
            storyboard = storyboard_store._decode(row)
            storyboard_map[storyboard.get("episode_no")] = storyboard
        shot_rows = await store._many(
            db, """SELECT * FROM studio_shots WHERE project_id=? AND owner=?
            ORDER BY shot_no,id""", (pid, owner))
        shots_by_storyboard = {}
        for row in shot_rows:
            shot = storyboard_store._decode(row)
            shots_by_storyboard.setdefault(shot.get("storyboard_id"), []).append(shot)
        video_rows = await store._many(
            db, """SELECT id FROM studio_assets WHERE owner=? AND project_id=?
            AND kind='video' AND archived=0""", (owner, pid))
        valid_video_ids = {row.get("id") for row in video_rows if row.get("id")}
        dub_rows = await store._many(
            db, """SELECT * FROM studio_assets WHERE owner=? AND project_id=?
            AND kind='audio' AND role='dub' AND archived=0 ORDER BY created_at,id""",
            (owner, pid))
        selected_dubs = set()
        for asset in dub_rows:
            meta = _asset_meta(asset)
            item_id = asset.get("item_id")
            if meta.get("selected") is not False and isinstance(item_id, str):
                selected_dubs.add((item_id, _line_index(meta)))
        render_rows = await store._many(
            db, """SELECT * FROM studio_renders WHERE owner=? AND project_id=?
            ORDER BY created_at DESC,id DESC""", (owner, pid))
        renders_by_storyboard = {}
        for row in render_rows:
            render = storyboard_store._decode(row)
            renders_by_storyboard.setdefault(render.get("storyboard_id"), []).append(render)

    episodes_out = []
    for episode in episodes_payload.get("episodes") or []:
        if not isinstance(episode, dict):
            continue
        no = episode.get("no")
        storyboard = storyboard_map.get(no)
        storyboard_id = storyboard.get("id") if storyboard else None
        shots = shots_by_storyboard.get(storyboard_id, []) if storyboard_id else []
        video_count = sum(
            1 for shot in shots
            if isinstance(shot.get("video_asset_id"), str)
            and shot.get("video_asset_id") in valid_video_ids
        )
        dub_line_count = 0
        dubbed_count = 0
        for shot in shots:
            for index, line in enumerate(_dialogue_lines(shot)):
                if not _nonempty_text(line):
                    continue
                dub_line_count += 1
                if (shot.get("id"), index) in selected_dubs:
                    dubbed_count += 1
        renders = renders_by_storyboard.get(storyboard_id, []) if storyboard_id else []
        est = episode.get("est_seconds")
        episodes_out.append({
            "episode_no": no,
            "title": episode.get("title") or "",
            "est_seconds": est if est is not None else 0,
            "storyboard_id": storyboard_id,
            "storyboard_status": storyboard.get("status") if storyboard else None,
            "shot_count": len(shots),
            "video_count": video_count,
            "approved": bool(storyboard and storyboard.get("status") == "approved"),
            "dub_line_count": dub_line_count,
            "dubbed_count": dubbed_count,
            "render_count": len(renders),
            "latest_render": _public_render(renders[0]) if renders else None,
        })
    return {"aspect": aspect, "episodes": episodes_out}


# ---------------------------------------------------------------------------
# 2. 单集成片详情
# ---------------------------------------------------------------------------

async def get_episode_assembly(pid: str, owner: str, episode_no: int) -> dict:
    project = await store.get_project(pid, owner)
    if isinstance(episode_no, bool) or not isinstance(episode_no, int) or episode_no < 1:
        raise HTTPException(422, "分集编号必须为正整数")
    episodes_payload = await breakdown_plan.get_episodes(pid, owner)
    episode = next(
        (entry for entry in (episodes_payload.get("episodes") or [])
         if isinstance(entry, dict) and entry.get("no") == episode_no),
        None,
    )
    if episode is None:
        raise HTTPException(404, "Not Found")
    aspect = project.get("aspect") or "16:9"
    setup = _setup_public(project)
    breakdown_id = episodes_payload.get("breakdown_id")

    storyboard_public = None
    ready_to_render = False
    all_videos_ready = False
    missing_video_shots = []
    missing_voice_characters = []
    renders_out = []
    active_render = None
    inflight = False

    async with store.connection() as db:
        bgm_rows = await store._many(
            db, """SELECT * FROM studio_assets WHERE owner=? AND project_id=?
            AND kind='audio' AND role='bgm' AND archived=0 ORDER BY created_at DESC,id DESC""",
            (owner, pid))
        uploaded_bgms = [_public_asset(asset) for asset in bgm_rows]

        sb_row = None
        if breakdown_id:
            sb_row = await store._one(
                db, """SELECT * FROM studio_storyboards WHERE project_id=? AND owner=?
                AND breakdown_id=? AND episode_no=?""",
                (pid, owner, breakdown_id, episode_no))
        if sb_row is not None:
            storyboard = storyboard_store._decode(sb_row)
            storyboard_id = storyboard["id"]
            shot_rows = await store._many(
                db, """SELECT * FROM studio_shots WHERE storyboard_id=? AND owner=?
                ORDER BY shot_no,id""", (storyboard_id, owner))
            shots = [storyboard_store._decode(row) for row in shot_rows]
            video_rows = await store._many(
                db, """SELECT id FROM studio_assets WHERE owner=? AND project_id=?
                AND kind='video' AND archived=0""", (owner, pid))
            valid_videos = {row.get("id") for row in video_rows if row.get("id")}
            shot_ids = [shot["id"] for shot in shots if isinstance(shot.get("id"), str)]
            dub_rows = []
            if shot_ids:
                placeholders = ",".join("?" for _ in shot_ids)
                dub_rows = await store._many(
                    db, f"""SELECT * FROM studio_assets WHERE owner=? AND project_id=?
                    AND kind='audio' AND role='dub' AND archived=0
                    AND item_id IN ({placeholders}) ORDER BY created_at,id""",
                    (owner, pid, *shot_ids))
            dubs_by_shot = {}
            for asset in dub_rows:
                item_id = asset.get("item_id")
                if isinstance(item_id, str):
                    dubs_by_shot.setdefault(item_id, []).append(asset)

            job_rows = await store._many(
                db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=?
                AND kind='tts' ORDER BY created_at DESC,id DESC""", (pid, owner))
            dubbing_jobs = []
            for job in job_rows:
                params = job.get("params")
                if not isinstance(params, dict):
                    continue
                if params.get("purpose") != "dubbing" \
                        or params.get("storyboard_id") != storyboard_id:
                    continue
                dubbing_jobs.append(job)
            jobs_by_shot = {}
            for job in dubbing_jobs:
                params = job.get("params") if isinstance(job.get("params"), dict) else {}
                shot_id = params.get("shot_id")
                if isinstance(shot_id, str):
                    jobs_by_shot.setdefault(shot_id, []).append(_public_job(job))
            inflight = any(
                job.get("status") in DUBBING_INFLIGHT_STATUSES for job in dubbing_jobs)

            item_rows = await store._many(
                db, "SELECT id,name,spec_json FROM studio_items WHERE project_id=? AND owner=?",
                (pid, owner))
            item_map = {}
            for row in item_rows:
                spec = _load_spec(row.get("spec_json"))
                item_map[row.get("id")] = {
                    "id": row.get("id"),
                    "name": row.get("name") or "",
                    "voice": spec.get("voice"),
                }

            shots_out = []
            seen_speakers = set()
            for shot in shots:
                lines = _dialogue_lines(shot)
                raw_video_id = shot.get("video_asset_id")
                valid_video = raw_video_id if isinstance(raw_video_id, str) \
                    and raw_video_id in valid_videos else None
                if valid_video is None:
                    missing_video_shots.append(shot.get("shot_no"))
                for line in lines:
                    if not _nonempty_text(line):
                        continue
                    speaker_item_id = line.get("speaker_item_id") \
                        if isinstance(line, dict) else None
                    if not isinstance(speaker_item_id, str) or not speaker_item_id:
                        continue
                    if speaker_item_id in seen_speakers:
                        continue
                    seen_speakers.add(speaker_item_id)
                    item = item_map.get(speaker_item_id)
                    voice = item.get("voice") if item else None
                    if isinstance(voice, dict) and voice:
                        continue
                    speaker = line.get("speaker") if isinstance(line.get("speaker"), str) else ""
                    name = (item.get("name") if item and item.get("name") else "") \
                        or speaker or speaker_item_id
                    missing_voice_characters.append({"id": speaker_item_id, "name": name})
                dubs = sorted(dubs_by_shot.get(shot.get("id"), []), key=_dub_sort_key)
                shot_out = dict(shot)
                shot_out["video_asset_id"] = valid_video
                shot_out["dubs"] = [_dub_public(asset) for asset in dubs]
                shot_out["dub_jobs"] = jobs_by_shot.get(shot.get("id"), [])
                shot_out["dialogue_lines"] = lines
                shots_out.append(shot_out)
            missing_video_shots = sorted(
                no for no in missing_video_shots if isinstance(no, int) and not isinstance(no, bool))
            all_videos_ready = bool(shots_out) and not missing_video_shots
            ready_to_render = storyboard.get("status") == "approved" and all_videos_ready

            render_rows = await store._many(
                db, """SELECT * FROM studio_renders WHERE storyboard_id=? AND owner=?
                ORDER BY created_at DESC,id DESC""", (storyboard_id, owner))
            renders = [storyboard_store._decode(row) for row in render_rows]
            renders_out = [_public_render(render) for render in renders]
            active = next(
                (render for render in renders
                 if render.get("status") in RENDER_ACTIVE_STATUSES), None)
            active_render = _public_render(active) if active is not None else None
            inflight = bool(active_render) or inflight
            storyboard_public = dict(storyboard)
            storyboard_public["shots"] = shots_out

    return {
        "episode": _episode_brief(episode),
        "aspect": aspect,
        "setup": setup,
        "storyboard": storyboard_public,
        "ready_to_render": ready_to_render,
        "all_videos_ready": all_videos_ready,
        "missing_video_shots": missing_video_shots,
        "missing_voice_characters": missing_voice_characters,
        "uploaded_bgms": uploaded_bgms,
        "renders": renders_out,
        "active_render": active_render,
        "inflight": inflight,
    }


# ---------------------------------------------------------------------------
# 3. 角色配音：报价 / 确认 / 选择
# ---------------------------------------------------------------------------

def _normalize_quote_shot_ids(shot_ids) -> list[str] | None:
    if shot_ids is None:
        return None
    if not isinstance(shot_ids, (list, tuple)):
        raise HTTPException(422, "镜头列表无效")
    if not 1 <= len(shot_ids) <= MAX_SHOT_BATCH:
        raise HTTPException(422, f"请选择 1–{MAX_SHOT_BATCH} 个镜头")
    ids = []
    for value in shot_ids:
        if not isinstance(value, str) or not value.strip() or len(value) > 100:
            raise HTTPException(422, "镜头 ID 无效")
        ids.append(value)
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "镜头不能重复")
    return ids


async def quote_dubbing(storyboard_id: str, owner: str, *, shot_ids=None,
                        overwrite: bool = False) -> dict:
    if not isinstance(overwrite, bool):
        raise HTTPException(422, "overwrite 必须为布尔值")
    ids = _normalize_quote_shot_ids(shot_ids)
    storyboard = await storyboard_store.get_storyboard(storyboard_id, owner)
    project = await store.get_project(storyboard["project_id"], owner)
    async with store.connection() as db:
        shot_rows = await store._many(
            db, """SELECT * FROM studio_shots WHERE storyboard_id=? AND owner=?
            ORDER BY shot_no,id""", (storyboard_id, owner))
        shots = [storyboard_store._decode(row) for row in shot_rows]
        if ids is not None:
            wanted = set(ids)
            available = {shot.get("id") for shot in shots}
            # 指定镜头必须全部属于本分镜；不在此分镜的镜头按不存在处理。
            if any(shot_id not in available for shot_id in ids):
                raise HTTPException(404, "Not Found")
            target_shots = [shot for shot in shots if shot.get("id") in wanted]
        else:
            target_shots = shots
        target_ids = [shot["id"] for shot in target_shots if isinstance(shot.get("id"), str)]
        selected_dubs = set()
        if target_ids:
            placeholders = ",".join("?" for _ in target_ids)
            dub_rows = await store._many(
                db, f"""SELECT * FROM studio_assets WHERE owner=? AND project_id=?
                AND kind='audio' AND role='dub' AND archived=0
                AND item_id IN ({placeholders})""",
                (owner, project["id"], *target_ids))
            for asset in dub_rows:
                meta = _asset_meta(asset)
                if meta.get("selected") is not False:
                    selected_dubs.add((asset.get("item_id"), _line_index(meta)))
        item_rows = await store._many(
            db, "SELECT id,name,spec_json FROM studio_items WHERE project_id=? AND owner=?",
            (project["id"], owner))
        item_map = {}
        for row in item_rows:
            spec = _load_spec(row.get("spec_json"))
            item_map[row.get("id")] = {
                "id": row.get("id"),
                "name": row.get("name") or "",
                "spec": spec,
            }

    items = []
    total = Decimal(0)
    missing_voices = []
    for shot in target_shots:
        for line_index, line in enumerate(_dialogue_lines(shot)):
            text = _nonempty_text(line)
            if not text:
                continue
            if not overwrite and (shot.get("id"), line_index) in selected_dubs:
                continue
            speaker_item_id = line.get("speaker_item_id") if isinstance(line, dict) else None
            if not isinstance(speaker_item_id, str) or not speaker_item_id.strip():
                speaker_item_id = None
            item_row = item_map.get(speaker_item_id) if speaker_item_id else None
            spec_raw = item_row.get("spec") if item_row else {}
            voice = spec_raw.get("voice") if isinstance(spec_raw, dict) else None
            speaker = line.get("speaker") if isinstance(line.get("speaker"), str) else ""
            if not isinstance(voice, dict) or not voice:
                name = (item_row.get("name") if item_row and item_row.get("name") else "") \
                    or speaker or "未指定角色"
                if name not in missing_voices:
                    missing_voices.append(name)
                continue
            line_role = line.get("role")
            if line_role not in ("dialogue", "narration"):
                line_role = voice.get("role") if voice.get("role") in ("dialogue", "narration") \
                    else "dialogue"
            candidate = {
                "engine": voice.get("engine"),
                "voice": voice.get("voice"),
                "rate": voice.get("rate"),
                "pitch": voice.get("pitch"),
                "fx": voice.get("fx"),
                "role": line_role,
                "direction": voice.get("direction"),
            }
            try:
                spec = casting._validate_variant(candidate)
            except HTTPException as exc:
                label = (item_row.get("name") if item_row and item_row.get("name") else "") \
                    or speaker or "角色"
                raise HTTPException(
                    exc.status_code, f"角色「{label}」声线配置无效：{exc.detail}") from None
            engine = spec["engine"]
            chars = len(text)
            estimate = pricing.estimate_speech(chars, engine)
            est = pricing.money(estimate["amount"])
            total += est
            items.append({
                "shot_id": shot.get("id"),
                "shot_no": shot.get("shot_no"),
                "line_index": line_index,
                "speaker": speaker,
                "speaker_item_id": speaker_item_id,
                "text": text,
                "engine": engine,
                "chars": chars,
                "est": float(est),
                "currency": "CNY",
                "spec": spec,
            })
    if missing_voices:
        raise HTTPException(
            409, "以下角色尚未在「②定妆」中配置声线：" + "、".join(missing_voices))
    if not items:
        raise HTTPException(409, "没有需要生成的台词配音")
    total = pricing.money(total)
    payload = {"kind": "assembly_dubbing", "storyboard_id": storyboard_id, "items": items}
    encoded = store._json(payload)
    params_hash = hashlib.sha256(encoded.encode()).hexdigest()
    qid = str(uuid.uuid4())
    stamp = store.utcnow()
    expires = (store.parse_time(stamp) + QUOTE_TTL).isoformat()
    async with store.connection(transaction=True) as db:
        await store._project(db, project["id"], owner)
        await spend.check_quote_budget(db, total, now=stamp)
        await db.execute(
            """INSERT INTO studio_quotes(id,project_id,owner,items_json,total_min_cny,total_max_cny,
               params_hash,status,created_at,expires_at) VALUES(?,?,?,?,?,?,?,'open',?,?)""",
            (qid, project["id"], owner, encoded, str(total), str(total), params_hash,
             stamp, expires))
    public_items = [
        {key: item[key] for key in (
            "shot_id", "shot_no", "line_index", "speaker", "speaker_item_id",
            "text", "engine", "chars", "est", "currency")}
        for item in items
    ]
    return {
        "id": qid,
        "kind": "assembly_dubbing",
        "items": public_items,
        "total": float(total),
        "currency": "CNY",
        "expires_at": expires,
    }


async def start_dubbing(storyboard_id: str, owner: str, quote_id: str) -> dict:
    async with store.connection(transaction=True) as db:
        sb_row = await store._one(
            db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?",
            (storyboard_id, owner))
        if sb_row is None:
            raise HTTPException(404, "Not Found")
        storyboard = storyboard_store._decode(sb_row)
        project = await store._project(db, storyboard["project_id"], owner)
        row = await store._one(
            db, "SELECT * FROM studio_quotes WHERE id=? AND project_id=? AND owner=?",
            (quote_id, storyboard["project_id"], owner))
        if row is None:
            raise HTTPException(404, "Not Found")
        payload = row.get("items")
        if not isinstance(payload, dict) or payload.get("kind") != "assembly_dubbing":
            raise HTTPException(409, "报价用途不匹配")
        if row["status"] != "open":
            raise HTTPException(409, "报价只能确认一次，不能重复确认")
        stamp = store.utcnow()
        if store.parse_time(row["expires_at"]) <= store.parse_time(stamp):
            raise HTTPException(409, "报价已过期，请重新报价")
        if payload.get("storyboard_id") != storyboard_id:
            raise HTTPException(409, "报价与本集不匹配")
        items = payload.get("items")
        if not isinstance(items, list) or not items:
            raise HTTPException(409, "报价内容无效，请重新报价")
        entries = []
        for item in items:
            if not isinstance(item, dict):
                raise HTTPException(409, "报价内容无效，请重新报价")
            spec = item.get("spec")
            shot_id = item.get("shot_id")
            text = item.get("text")
            line_index = item.get("line_index")
            if not isinstance(spec, dict) or spec.get("engine") not in (
                    "doubao", "cosyvoice", "edge-tts") \
                    or not isinstance(shot_id, str) or not shot_id \
                    or not isinstance(text, str) or not text.strip() \
                    or isinstance(line_index, bool) \
                    or not isinstance(line_index, int) or line_index < 0:
                raise HTTPException(409, "报价内容无效，请重新报价")
            shot_row = await store._one(
                db, """SELECT id FROM studio_shots WHERE id=? AND owner=?
                AND storyboard_id=? AND project_id=?""",
                (shot_id, owner, storyboard_id, storyboard["project_id"]))
            if shot_row is None:
                raise HTTPException(409, "镜头已不存在，请重新报价")
            try:
                est = pricing.money(item.get("est") or 0)
            except (ValueError, TypeError):
                raise HTTPException(409, "报价内容无效，请重新报价") from None
            entries.append({
                "item_id": None,
                "media_provider": spec.get("engine"),
                "reserved_amount": est,
                "params": {
                    "purpose": "dubbing",
                    "storyboard_id": storyboard_id,
                    "shot_id": shot_id,
                    "line_index": line_index,
                    "speaker": item.get("speaker") or "",
                    "speaker_item_id": item.get("speaker_item_id"),
                    "text": text,
                    "spec": spec,
                },
            })
        raw_total = row.get("total_max_cny")
        if raw_total is None:
            raw_total = sum((pricing.money(item.get("est") or 0) for item in items),
                            Decimal(0))
        total = pricing.money(raw_total)
        await spend.check_quote_budget(db, total, now=stamp)
        async with db.execute(
                "UPDATE studio_quotes SET status='confirmed',confirmed_at=? "
                "WHERE id=? AND status='open'",
                (stamp, quote_id)) as cursor:
            if cursor.rowcount != 1:
                raise HTTPException(409, "报价只能确认一次，不能重复确认")
        jobs = await casting_jobs.prepare_jobs(
            db, project, owner, kind="tts",
            media_provider=entries[0]["media_provider"] if entries else None,
            quote_id=quote_id, entries=entries)
        project_id = storyboard["project_id"]
        episode_no = storyboard.get("episode_no")
    casting_jobs.schedule_jobs(jobs)
    return await get_episode_assembly(project_id, owner, episode_no)


async def select_dubbing(shot_id: str, owner: str, *, asset_id: str | None = None,
                         line_index: int = 0) -> dict:
    if isinstance(line_index, bool) or not isinstance(line_index, int) or line_index < 0:
        raise HTTPException(422, "台词序号必须为非负整数")
    if asset_id is not None and (not isinstance(asset_id, str) or not asset_id.strip()):
        raise HTTPException(404, "Not Found")
    async with store.connection(transaction=True) as db:
        shot = await storyboard_store._owned_shot(db, shot_id, owner)
        project_id = shot["project_id"]
        rows = await store._many(
            db, """SELECT * FROM studio_assets WHERE owner=? AND project_id=? AND item_id=?
            AND role='dub' AND kind='audio' AND archived=0 ORDER BY created_at,id""",
            (owner, project_id, shot_id))
        line_assets = [
            asset for asset in rows if _line_index(_asset_meta(asset)) == line_index]
        if asset_id is not None \
                and not any(asset.get("id") == asset_id for asset in line_assets):
            raise HTTPException(404, "Not Found")
        for asset in line_assets:
            meta = dict(_asset_meta(asset))
            meta["selected"] = asset.get("id") == asset_id
            await db.execute(
                "UPDATE studio_assets SET meta_json=? WHERE id=? AND owner=? AND project_id=?",
                (store._json(meta), asset["id"], owner, project_id))
        updated_rows = await store._many(
            db, """SELECT * FROM studio_assets WHERE owner=? AND project_id=? AND item_id=?
            AND role='dub' AND kind='audio' AND archived=0 ORDER BY created_at,id""",
            (owner, project_id, shot_id))
        updated_rows.sort(key=_dub_sort_key)
        return [_dub_public(asset) for asset in updated_rows]


# ---------------------------------------------------------------------------
# 4. BGM：写歌工坊联动与上传
# ---------------------------------------------------------------------------

async def list_bgm_songs(pid: str, owner: str) -> list[dict]:
    await store.get_project(pid, owner)
    async with store.connection() as db:
        table_rows = await store._many(
            db, """SELECT name FROM sqlite_master WHERE type='table'
            AND name IN ('song_versions','song_projects')""")
        names = {row.get("name") for row in table_rows}
        if not {"song_versions", "song_projects"} <= names:
            return []
        rows = await store._many(
            db, """SELECT v.id, v.project_id, v.audio_rel_path, v.duration_s, v.created_at,
                   p.title AS title
            FROM song_versions v
            LEFT JOIN song_projects p
              ON p.id = v.project_id AND p.owner_username = v.owner_username
            WHERE v.owner_username = ? AND v.status = 'succeeded'
              AND v.audio_rel_path IS NOT NULL
            ORDER BY v.created_at DESC, v.id DESC
            LIMIT 50""", (owner,))
    result = []
    for row in rows:
        rel_path = row.get("audio_rel_path")
        if not isinstance(rel_path, str) or not rel_path:
            continue
        try:
            path = song_media.safe_audio_path(rel_path)
            ok = path is not None and path.is_file()
        except (OSError, RuntimeError, ValueError):
            ok = False
        if not ok:
            continue
        result.append({
            "id": row.get("id"),
            "project_id": row.get("project_id"),
            "title": row.get("title") or "",
            "duration_s": row.get("duration_s"),
            "created_at": row.get("created_at"),
        })
    return result


async def _asset_path_referenced(rel_path: str) -> bool:
    try:
        async with store.connection() as db:
            row = await store._one(
                db, "SELECT id FROM studio_assets WHERE rel_path=? LIMIT 1", (rel_path,))
    except Exception:
        return True
    return row is not None


async def upload_bgm(pid: str, owner: str, data: bytes, filename: str | None) -> dict:
    await store.get_project(pid, owner)
    saved = await asyncio.to_thread(storage.inspect_and_save_bgm, pid, data, filename)
    saved = dict(saved)
    try:
        async with store.connection(transaction=True) as db:
            await store._project(db, pid, owner)
            asset = await store._create_asset(db, owner, pid, {
                **saved,
                "kind": "audio",
                "source": "upload",
                "role": "bgm",
                "meta": saved.get("meta") or {},
            })
        return _public_asset(asset)
    except BaseException:
        rel_path = saved.get("rel_path")
        if isinstance(rel_path, str) and rel_path:
            referenced = await _asset_path_referenced(rel_path)
            if not referenced:
                try:
                    await asyncio.to_thread(storage.discard_file, rel_path)
                except Exception:
                    pass
        raise


# ---------------------------------------------------------------------------
# 5. 渲染任务：创建 / 查询 / 取消 / 下载
# ---------------------------------------------------------------------------

def _number_in_range(value, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HTTPException(422, f"{name} 必须是数字")
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise HTTPException(422, f"{name} 必须在 {minimum}–{maximum} 之间")
    return number


def _bool_field(value, name: str) -> bool:
    if not isinstance(value, bool):
        raise HTTPException(422, f"{name} 必须为布尔值")
    return value


def _normalize_render_body(body: dict) -> dict:
    if not isinstance(body, dict):
        raise HTTPException(422, "渲染参数必须是对象")
    unknown = set(body) - _RENDER_BODY_FIELDS
    if unknown:
        raise HTTPException(422, "不支持的渲染字段：" + "、".join(sorted(unknown)))
    bgm_source = body.get("bgm_source", "none")
    if bgm_source not in ("none", "song", "upload"):
        raise HTTPException(422, "配乐来源必须为 none、song 或 upload")
    subtitle_style = body.get("subtitle_style", "default")
    if subtitle_style not in ("default", "cinematic", "soft", "none"):
        raise HTTPException(422, "字幕样式必须为 default、cinematic、soft 或 none")
    resolution = body.get("resolution", "720P")
    if resolution not in ("720P", "1080P"):
        raise HTTPException(422, "清晰度必须为 720P 或 1080P")
    transition = body.get("transition", "cut")
    if transition not in ("cut", "crossfade"):
        raise HTTPException(422, "转场必须为 cut 或 crossfade")
    transition_s = _number_in_range(
        body.get("transition_s", 0.3), "转场时长", 0.05, 2.0)
    bgm_volume = _number_in_range(
        body.get("bgm_volume", 0.18), "配乐音量", 0.0, 1.0)
    shot_audio_volume = _number_in_range(
        body.get("shot_audio_volume", 1.0), "原声音量", 0.0, 1.0)
    dubbing_volume = _number_in_range(
        body.get("dubbing_volume", 1.0), "配音音量", 0.0, 1.0)
    bgm_loop = _bool_field(body.get("bgm_loop", True), "bgm_loop")
    include_shot_audio = _bool_field(
        body.get("include_shot_audio", True), "include_shot_audio")
    include_dubbing = _bool_field(body.get("include_dubbing", True), "include_dubbing")
    subtitle_overrides = body.get("subtitle_overrides")
    if subtitle_overrides is not None:
        if not isinstance(subtitle_overrides, list) \
                or len(subtitle_overrides) > MAX_SUBTITLE_OVERRIDES:
            raise HTTPException(422, "字幕覆盖最多 500 条")
        if any(not isinstance(entry, dict) for entry in subtitle_overrides):
            raise HTTPException(422, "字幕覆盖必须是对象数组")
    bgm_ref_id = body.get("bgm_ref_id")
    if bgm_source == "none":
        bgm_ref_id = None
    else:
        if not isinstance(bgm_ref_id, str) or not bgm_ref_id.strip():
            raise HTTPException(404, "Not Found")
        bgm_ref_id = bgm_ref_id.strip()
    return {
        "bgm_source": bgm_source,
        "bgm_ref_id": bgm_ref_id,
        "bgm_volume": bgm_volume,
        "subtitle_style": subtitle_style,
        "resolution": resolution,
        "transition": transition,
        "transition_s": transition_s,
        "bgm_loop": bgm_loop,
        "include_shot_audio": include_shot_audio,
        "shot_audio_volume": shot_audio_volume,
        "include_dubbing": include_dubbing,
        "dubbing_volume": dubbing_volume,
        "subtitle_overrides": subtitle_overrides,
    }


async def _require_renderable_shots(db, storyboard_id: str, owner: str) -> tuple[dict, dict]:
    sb_row = await store._one(
        db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?", (storyboard_id, owner))
    if sb_row is None:
        raise HTTPException(404, "Not Found")
    storyboard = storyboard_store._decode(sb_row)
    project = await store._project(db, storyboard["project_id"], owner)
    if storyboard.get("status") != "approved":
        raise HTTPException(409, "请先批准本集分镜再合成成片")
    shot_rows = await store._many(
        db, """SELECT * FROM studio_shots WHERE storyboard_id=? AND owner=?
        ORDER BY shot_no,id""", (storyboard_id, owner))
    if not shot_rows:
        raise HTTPException(409, "分镜还没有镜头，不能合成成片")
    video_ids = {
        row.get("video_asset_id") for row in shot_rows
        if isinstance(row.get("video_asset_id"), str) and row.get("video_asset_id")
    }
    valid_videos = set()
    if video_ids:
        placeholders = ",".join("?" for _ in video_ids)
        asset_rows = await store._many(
            db, f"""SELECT id FROM studio_assets WHERE owner=? AND project_id=?
            AND kind='video' AND archived=0 AND id IN ({placeholders})""",
            (owner, storyboard["project_id"], *video_ids))
        valid_videos = {row.get("id") for row in asset_rows if row.get("id")}
    missing = sorted(
        row.get("shot_no") for row in shot_rows
        if row.get("video_asset_id") not in valid_videos)
    if missing:
        raise HTTPException(
            409, "以下镜头还没有视频：" + "、".join(f"第 {no} 镜" for no in missing))
    return storyboard, project


async def _validate_render_bgm(db, storyboard: dict, owner: str,
                               bgm_source: str, bgm_ref_id: str | None) -> None:
    if bgm_source == "none":
        return
    if not isinstance(bgm_ref_id, str) or not bgm_ref_id.strip():
        raise HTTPException(404, "Not Found")
    if bgm_source == "song":
        table = await store._one(
            db, "SELECT name FROM sqlite_master WHERE type='table' AND name='song_versions'")
        if table is None:
            raise HTTPException(404, "Not Found")
        row = await store._one(
            db, """SELECT id, audio_rel_path FROM song_versions
            WHERE id=? AND owner_username=? AND status='succeeded'""",
            (bgm_ref_id, owner))
        if row is None:
            raise HTTPException(404, "Not Found")
        rel_path = row.get("audio_rel_path")
        if not isinstance(rel_path, str) or not rel_path:
            raise HTTPException(404, "Not Found")
        try:
            path = song_media.safe_audio_path(rel_path)
            ok = path is not None and path.is_file()
        except (OSError, RuntimeError, ValueError):
            ok = False
        if not ok:
            raise HTTPException(404, "Not Found")
        return
    asset = await store._one(
        db, "SELECT * FROM studio_assets WHERE id=? AND owner=? AND archived=0",
        (bgm_ref_id, owner))
    if asset is None or asset.get("project_id") != storyboard.get("project_id") \
            or asset.get("kind") != "audio":
        raise HTTPException(404, "Not Found")


async def create_render(storyboard_id: str, owner: str, body: dict) -> dict:
    normalized = _normalize_render_body(body)
    async with store.connection() as db:
        storyboard, _project = await _require_renderable_shots(db, storyboard_id, owner)
        await _validate_render_bgm(
            db, storyboard, owner, normalized["bgm_source"], normalized["bgm_ref_id"])
    params = {
        "resolution": normalized["resolution"],
        "transition": normalized["transition"],
        "transition_s": normalized["transition_s"],
        "bgm_loop": normalized["bgm_loop"],
        "include_shot_audio": normalized["include_shot_audio"],
        "shot_audio_volume": normalized["shot_audio_volume"],
        "include_dubbing": normalized["include_dubbing"],
        "dubbing_volume": normalized["dubbing_volume"],
        "subtitle_overrides": normalized["subtitle_overrides"],
        "warnings": [],
    }
    try:
        params_json = store._json(params)
    except (TypeError, ValueError):
        raise HTTPException(422, "渲染参数无法序列化") from None
    render_id = str(uuid.uuid4())
    async with store.connection(transaction=True) as db:
        storyboard, _project = await _require_renderable_shots(db, storyboard_id, owner)
        await _validate_render_bgm(
            db, storyboard, owner, normalized["bgm_source"], normalized["bgm_ref_id"])
        active = await store._one(
            db, """SELECT id FROM studio_renders WHERE storyboard_id=? AND owner=?
            AND status IN ('queued','running') LIMIT 1""", (storyboard_id, owner))
        if active is not None:
            raise HTTPException(409, "本集已有渲染任务正在进行，请等待完成或先取消")
        stamp = store.utcnow()
        await db.execute(
            """INSERT INTO studio_renders(id,storyboard_id,project_id,owner,episode_no,status,
               bgm_source,bgm_ref_id,bgm_volume,subtitle_style,params_json,created_at,updated_at)
               VALUES(?,?,?,?,?,'queued',?,?,?,?,?,?,?)""",
            (render_id, storyboard_id, storyboard["project_id"], owner,
             storyboard.get("episode_no"), normalized["bgm_source"],
             normalized["bgm_ref_id"], normalized["bgm_volume"],
             normalized["subtitle_style"], params_json, stamp, stamp))
        row = await store._one(
            db, "SELECT * FROM studio_renders WHERE id=? AND owner=?", (render_id, owner))
        render = storyboard_store._decode(row)
    assembly_jobs.schedule_render(render_id)
    return _public_render(render)


async def get_render(render_id: str, owner: str) -> dict:
    render = await storyboard_store.get_render(render_id, owner)
    return _public_render(render)


async def cancel_render(render_id: str, owner: str) -> dict:
    return await assembly_jobs.cancel_render(render_id, owner)


async def render_download_response(render_id: str, owner: str) -> FileResponse:
    render = await storyboard_store.get_render(render_id, owner)
    if render.get("status") != "succeeded":
        raise HTTPException(404, "Not Found")
    video_asset_id = render.get("video_asset_id")
    if not isinstance(video_asset_id, str) or not video_asset_id:
        raise HTTPException(404, "Not Found")
    asset = await store.get_asset(video_asset_id, owner)
    if asset.get("project_id") != render.get("project_id") or asset.get("kind") != "video":
        raise HTTPException(404, "Not Found")
    path = storage.resolve_asset_path(asset)
    filename = f"episode-{render.get('episode_no')}-{str(render.get('id') or render_id)[:8]}.mp4"
    return FileResponse(
        path, media_type="video/mp4", filename=filename, headers=PRIVATE_HEADERS)


async def render_subtitle_response(render_id: str, owner: str, fmt: str = "srt") -> Response:
    render = await storyboard_store.get_render(render_id, owner)
    if render.get("status") != "succeeded":
        raise HTTPException(404, "Not Found")
    params = render.get("params")
    if not isinstance(params, dict):
        params = _decode_json(render.get("params_json"), {})
    if not isinstance(params, dict):
        params = {}
    rel_path = params.get("subtitle_rel_path")
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise HTTPException(404, "Not Found")
    path = storage.resolve_path(rel_path)
    if not path.is_file():
        raise HTTPException(404, "Not Found")
    try:
        text = await asyncio.to_thread(path.read_text, encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise HTTPException(404, "Not Found") from None
    requested = fmt.strip().lower() if isinstance(fmt, str) else "srt"
    if requested not in ("srt", "vtt"):
        raise HTTPException(422, "字幕格式仅支持 srt 或 vtt")
    if requested == "vtt":
        return Response(
            content=render_engine.srt_to_vtt(text),
            media_type="text/vtt; charset=utf-8",
            headers=PRIVATE_HEADERS,
        )
    return Response(
        content=text,
        media_type="text/plain; charset=utf-8",
        headers=PRIVATE_HEADERS,
    )
