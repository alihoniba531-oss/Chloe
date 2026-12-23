"""WO4 ③分镜业务编排：概览、整集拆镜、单镜重拆、关键帧、看图质检、视频与批准。

所有付费动作都严格遵循「先报价 → 15 分钟内确认 → 原子预留 → 绝不自动重试」；
看图质检只在作者显式确认报价后执行，任何生图路径都绝不自动调用 frame_qc。
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
import hashlib
import json
import math
import sqlite3
import uuid

from fastapi import HTTPException

from . import (brain_jobs, breakdown_plan, casting, casting_jobs, cross_review, kb_trial,
               pricing, sources, spend, storage, store, storyboard_jobs, storyboard_store)
from .config import get_settings


STORYBOARD_QUOTE_KINDS = (
    "storyboard_plan", "storyboard_shot_regen", "storyboard_keyframes",
    "storyboard_frame_qc", "storyboard_videos",
)
KEYFRAME_SIZES = {"16:9": "2560x1440", "9:16": "1440x2560"}
INFLIGHT_STATUSES = ("queued", "submitting", "submitted", "running")
ALLOWED_PATCH_FIELDS = {
    "beat", "shot_size", "angle", "camera", "action", "first_frame_prompt",
    "video_prompt", "sound_intent", "edit_duration_s", "gen_duration_s",
    "asset_ids", "dialogue_lines", "sensitive", "basis", "status",
}
MAX_KEYFRAME_ITEMS = 30
MAX_KEYFRAME_VERSIONS = 4
MAX_KEYFRAME_TOTAL_VERSIONS = 60
MAX_EXTRA_PROMPT = 500
MAX_INSTRUCTION = 1000
MAX_VIDEO_PROMPT = 2000
MAX_SHOTS_BATCH = 30
_REVIEW_PACKAGING_CHARS = 512


# ---------------------------------------------------------------------------
# 跨块薄封装（测试可 monkeypatch）
# ---------------------------------------------------------------------------

def _select_materials(tags: dict, video_model: str, owner: str) -> dict:
    return kb_trial._select_materials(tags, video_model, owner=owner)


def _materials(tags: dict, video_model: str, owner: str) -> dict:
    result = _select_materials(tags, video_model, owner=owner)
    if not isinstance(result, dict):
        raise HTTPException(409, "知识库取材料失败")
    text = result.get("text") if isinstance(result.get("text"), str) else ""
    card_ids = result.get("card_ids") if isinstance(result.get("card_ids"), list) else []
    chars = result.get("chars")
    if isinstance(chars, bool) or not isinstance(chars, int):
        chars = len(text)
    return {"text": text, "card_ids": [str(card_id) for card_id in card_ids], "chars": chars}


def _empty_materials() -> dict:
    return {"text": "", "card_ids": [], "chars": 0}


def _lint_shots(shots: list[dict], *, video_model: str, tags: dict) -> list[dict]:
    return kb_trial._lint_shots(shots, video_model=video_model, tags=tags)


# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------

def _decode_json(value, default):
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str) or not value:
        return default
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


def _load_spec(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _project_style(project: dict) -> dict:
    style = project.get("style_json")
    if isinstance(style, str):
        try:
            style = json.loads(style or "{}")
        except (TypeError, ValueError):
            style = {}
    return style if isinstance(style, dict) else {}


def _project_setup(project: dict) -> dict:
    try:
        setup = casting._setup_json(project)
    except (TypeError, ValueError):
        return {}
    return setup if isinstance(setup, dict) else {}


def _setup_public(project: dict) -> dict | None:
    if not project.get("setup_confirmed_at"):
        return None
    try:
        setup = casting._setup_json(project)
    except (TypeError, ValueError):
        setup = None
    if setup is None:
        return None
    return {
        "aspect": project.get("aspect") or "16:9",
        **setup,
        "sheet_size": casting.SHEET_SIZE,
        "confirmed_at": project.get("setup_confirmed_at"),
    }


def _public_job(job: dict | None) -> dict | None:
    if not isinstance(job, dict):
        return None
    result = dict(job)
    result.pop("run_token", None)
    result.pop("result_url", None)
    return result


def _job_auto_inflight(job: dict | None) -> bool:
    """任务是否仍由调度器自动推进；i2v 上游完成但尚未下载落盘也算在途。"""
    if not isinstance(job, dict):
        return False
    status = job.get("status")
    if status in INFLIGHT_STATUSES:
        return True
    return (job.get("kind") == "i2v" and status == "succeeded"
            and not job.get("result_asset_id"))


def _totals_from_items(items: list[dict]) -> dict:
    result = {"CNY": Decimal(0), "USD": Decimal(0)}
    for item in items:
        if not isinstance(item, dict):
            continue
        currency = item.get("currency") if item.get("currency") in ("CNY", "USD") else "CNY"
        if "amount" in item:
            amount = item.get("amount")
        elif "est" in item:
            amount = item.get("est")
        else:
            amount = 0
        result[currency] += pricing.money(amount or 0)
    return {currency: float(pricing.money(value)) for currency, value in result.items()}


def _public_quote(quote_id: str, expires: str, kind: str, lines: list[dict], totals: dict,
                  meta: dict, extra: dict | None = None) -> dict:
    totals_out = {
        "CNY": float(pricing.money((totals or {}).get("CNY", 0))),
        "USD": float(pricing.money((totals or {}).get("USD", 0))),
    }
    currencies = {line.get("currency") for line in lines
                  if line.get("currency") in ("CNY", "USD")}
    if len(currencies) == 1:
        currency = next(iter(currencies))
        total = totals_out[currency]
    elif not currencies:
        currency, total = "CNY", totals_out["CNY"]
    else:
        currency, total = "mixed", None
    result = {
        "id": quote_id, "kind": kind, "items": lines, "total": total,
        "currency": currency, "totals": totals_out, "expires_at": expires,
        "meta": meta or {},
    }
    if extra:
        result.update(extra)
    return result


def _quote_stamp() -> tuple[str, str]:
    stamp = store.utcnow()
    expires = (store.parse_time(stamp) + timedelta(minutes=15)).isoformat()
    return stamp, expires


async def _insert_quote_row(db, qid: str, pid: str, owner: str, payload: dict,
                            stamp: str, expires: str, *, total_min_cny: str = "0",
                            total_max_cny: str | None = None, params_hash: str | None = None) -> None:
    encoded = store._json(payload)
    if params_hash is None:
        params_hash = hashlib.sha256(encoded.encode()).hexdigest()
    if total_max_cny is None:
        totals = payload.get("totals") if isinstance(payload.get("totals"), dict) else {}
        total_max_cny = str(pricing.money(totals.get("CNY", 0)))
    await db.execute(
        """INSERT INTO studio_quotes(id,project_id,owner,items_json,total_min_cny,
           total_max_cny,params_hash,status,created_at,expires_at) VALUES(?,?,?,?,?,?,?,'open',?,?)""",
        (qid, pid, owner, encoded, str(total_min_cny), str(total_max_cny), params_hash, stamp, expires))


async def _item_spec_map(db, project_id: str, owner: str) -> dict:
    rows = await store._many(
        db, "SELECT id,spec_json FROM studio_items WHERE project_id=? AND owner=?",
        (project_id, owner))
    return {row["id"]: _load_spec(row.get("spec_json")) for row in rows if row.get("id")}


# ---------------------------------------------------------------------------
# 分集、条目、原文与输入组装
# ---------------------------------------------------------------------------

def _find_episode(episodes_payload: dict, episode_no: int) -> dict | None:
    return next(
        (entry for entry in (episodes_payload.get("episodes") or [])
         if isinstance(entry, dict) and entry.get("no") == episode_no),
        None,
    )


def _episode_summary(episode: dict) -> dict:
    est = episode.get("est_seconds")
    if isinstance(est, bool) or est is None:
        est = 0
    return {
        "no": episode.get("no"),
        "id": episode.get("id"),
        "title": episode.get("title") or "",
        "change": episode.get("change") or "",
        "hook": episode.get("hook") or "",
        "est_seconds": est,
        "source_range": episode.get("source_range") or "",
    }


async def _episode_units(db, breakdown_id: str | None, episode: dict) -> list[dict]:
    if not breakdown_id:
        return []
    unit_from = episode.get("unit_from")
    unit_to = episode.get("unit_to")
    if isinstance(unit_from, bool) or isinstance(unit_to, bool) \
            or not isinstance(unit_from, int) or not isinstance(unit_to, int):
        return []
    rows = await store._many(
        db, "SELECT * FROM studio_units WHERE breakdown_id=? AND seq>=? AND seq<=? ORDER BY seq",
        (breakdown_id, unit_from, unit_to))
    units = []
    for row in rows:
        characters = _decode_json(row.get("characters_json"), [])
        if not isinstance(characters, list):
            characters = []
        units.append({**row, "characters": characters})
    return units


def _unit_summaries(units: list[dict]) -> list[dict]:
    result = []
    for unit in units:
        result.append({
            "seq": unit.get("seq"),
            "label": unit.get("label") or "",
            "location": unit.get("location") or "",
            "summary": unit.get("summary") or "",
            "characters": unit.get("characters") if isinstance(unit.get("characters"), list) else [],
            "est_seconds": unit.get("est_seconds"),
            "change": unit.get("change") or "",
        })
    return result


async def _episode_source_excerpt(pid: str, owner: str, breakdown_id: str | None,
                                  units: list[dict]) -> str:
    """读取本集对应快照节选，最多 6000 字；任何读取失败都返回空串。"""
    try:
        if not breakdown_id:
            return ""
        async with store.connection() as db:
            breakdown = await store._one(
                db, "SELECT snapshot_no FROM studio_breakdowns WHERE id=? AND owner=?",
                (breakdown_id, owner))
            if breakdown is None:
                return ""
            snapshot_no = breakdown.get("snapshot_no")
            snapshot_row = await store._one(
                db, "SELECT * FROM studio_snapshots WHERE project_id=? AND owner=? AND no=?",
                (pid, owner, snapshot_no))
        if snapshot_row is None:
            return ""
        manifest = await asyncio.to_thread(sources._read_manifest, snapshot_row)
        chapters = manifest.get("chapters") if isinstance(manifest, dict) else None
        if not isinstance(chapters, list) or not chapters:
            return ""
        numbers = [unit.get("chapter") for unit in units
                   if isinstance(unit.get("chapter"), int)
                   and not isinstance(unit.get("chapter"), bool)]
        if numbers:
            first = max(1, min(numbers))
            last = min(len(chapters), max(numbers))
        else:
            first, last = 1, min(len(chapters), 5)
        if first > last:
            return ""
        entries = await sources.read_snapshot_at(owner, pid, snapshot_no, first, last)
        by_chapter = {entry.get("chapter"): entry for entry in entries}
        pieces = []
        for unit in units:
            entry = by_chapter.get(unit.get("chapter"))
            if not isinstance(entry, dict):
                continue
            body = entry.get("body") if isinstance(entry.get("body"), str) else ""
            if not body:
                continue
            base = entry.get("start") if isinstance(entry.get("start"), int) \
                and not isinstance(entry.get("start"), bool) else 0
            start = unit.get("start")
            end = unit.get("end")
            if isinstance(start, int) and not isinstance(start, bool) \
                    and isinstance(end, int) and not isinstance(end, bool) and end > start:
                begin = max(0, start - base)
                finish = min(len(body), max(0, end - base))
                piece = body[begin:finish] if finish > begin else body
            else:
                piece = body
            pieces.append(piece)
            if sum(len(item) for item in pieces) >= 6000:
                break
        if not pieces:
            for entry in sorted(entries, key=lambda item: item.get("index") or 0):
                body = entry.get("body") if isinstance(entry, dict) and isinstance(entry.get("body"), str) else ""
                if body:
                    pieces.append(body)
        text = "\n".join(pieces)
        return text[:6000]
    except Exception:
        return ""


async def _episode_bible(db, project_id: str, owner: str, breakdown_id: str | None,
                         episode_no: int, available_items: list[dict]) -> list[dict]:
    rows = await store._many(
        db, """SELECT * FROM studio_bible WHERE project_id=? AND owner=?
        AND archived=0 AND merged_into IS NULL ORDER BY kind,name,id""", (project_id, owner))
    item_rows = await store._many(
        db, "SELECT bible_id,spec_json FROM studio_items WHERE project_id=? AND owner=?",
        (project_id, owner))
    locked = {}
    for row in item_rows:
        spec = _load_spec(row.get("spec_json"))
        locked[row.get("bible_id")] = spec.get("locked_features") or ""
    available_bible = {item.get("bible_id") for item in available_items if item.get("bible_id")}
    result = []
    for row in rows:
        if breakdown_id and row.get("breakdown_id") != breakdown_id:
            continue
        episodes = _decode_json(row.get("episodes_json"), [])
        if not isinstance(episodes, list):
            episodes = []
        if episode_no not in episodes and row.get("id") not in available_bible:
            continue
        locked_text = locked.get(row.get("id"))
        result.append({
            "id": row.get("id"),
            "kind": row.get("kind"),
            "name": row.get("name") or "",
            "role": row.get("role") or "",
            "description": row.get("description") or "",
            "appearance": row.get("appearance") or "",
            "locked_features": locked_text if isinstance(locked_text, str) else "",
        })
    return result


def _available_items_from_g1(g1: dict, spec_map: dict) -> list[dict]:
    result = []
    for entry in g1.get("items") or []:
        if not isinstance(entry, dict) or entry.get("status") != "approved":
            continue
        item_id = entry.get("id")
        spec = spec_map.get(item_id) or {}
        locked = spec.get("locked_features") if isinstance(spec, dict) else ""
        result.append({
            "id": item_id,
            "bible_id": entry.get("bible_id"),
            "kind": entry.get("kind"),
            "name": entry.get("name") or "",
            "approved_asset_id": entry.get("approved_asset_id"),
            "voice_asset_id": entry.get("voice_asset_id"),
            "locked_features": locked if isinstance(locked, str) else "",
        })
    return result


async def _available_items_fallback(project_id: str, owner: str) -> list[dict]:
    async with store.connection() as db:
        rows = await store._many(
            db, """SELECT i.id,i.bible_id,i.kind,i.name,i.approved_asset_id,i.voice_asset_id,i.spec_json
            FROM studio_items i JOIN studio_bible b ON b.id=i.bible_id AND b.owner=i.owner
            WHERE i.project_id=? AND i.owner=? AND i.status='approved'
            AND b.archived=0 AND b.merged_into IS NULL
            ORDER BY i.kind,i.name,i.id""", (project_id, owner))
    result = []
    for row in rows:
        spec = _load_spec(row.get("spec_json"))
        locked = spec.get("locked_features") or ""
        result.append({
            "id": row.get("id"),
            "bible_id": row.get("bible_id"),
            "kind": row.get("kind"),
            "name": row.get("name") or "",
            "approved_asset_id": row.get("approved_asset_id"),
            "voice_asset_id": row.get("voice_asset_id"),
            "locked_features": locked if isinstance(locked, str) else "",
        })
    return result


async def _available_items_for_episode(project_id: str, owner: str, episode_no: int) -> list[dict]:
    try:
        g1 = await casting.episode_g1_readiness(project_id, owner, episode_no)
    except HTTPException as exc:
        if exc.status_code == 404:
            return await _available_items_fallback(project_id, owner)
        raise
    async with store.connection() as db:
        spec_map = await _item_spec_map(db, project_id, owner)
    return _available_items_from_g1(g1, spec_map)


def _shot_input_view(shot: dict) -> dict:
    asset_ids = shot.get("asset_ids")
    if not isinstance(asset_ids, list):
        asset_ids = _decode_json(shot.get("asset_ids_json"), [])
        if not isinstance(asset_ids, list):
            asset_ids = []
    dialogue_lines = shot.get("dialogue_lines")
    if not isinstance(dialogue_lines, list):
        dialogue_lines = _decode_json(shot.get("dialogue_lines_json"), [])
        if not isinstance(dialogue_lines, list):
            dialogue_lines = []
    sensitive = shot.get("sensitive")
    if not isinstance(sensitive, list):
        sensitive = _decode_json(shot.get("sensitive_json"), [])
        if not isinstance(sensitive, list):
            sensitive = []
    basis = shot.get("basis")
    if not isinstance(basis, list):
        basis = _decode_json(shot.get("basis_json"), [])
        if not isinstance(basis, list):
            basis = []
    return {
        "id": shot.get("id"),
        "shot_no": shot.get("shot_no"),
        "no": shot.get("shot_no"),
        "beat": shot.get("beat") or "",
        "shot_size": shot.get("shot_size") or "",
        "angle": shot.get("angle") or "",
        "camera": shot.get("camera") or "",
        "action": shot.get("action") or "",
        "first_frame_prompt": shot.get("first_frame_prompt") or "",
        "video_prompt": shot.get("video_prompt") or "",
        "dialogue_lines": dialogue_lines,
        "sound_intent": shot.get("sound_intent") or "",
        "edit_duration_s": shot.get("edit_duration_s"),
        "gen_duration_s": shot.get("gen_duration_s"),
        "asset_ids": asset_ids,
        "sensitive": sensitive,
        "basis": basis,
        "status": shot.get("status"),
    }


# ---------------------------------------------------------------------------
# Provider / 报价辅助
# ---------------------------------------------------------------------------

async def _provider_options_map(owner: str) -> dict:
    from .brain import provider_options
    return {option["id"]: option for option in await provider_options(owner)}


def _require_provider_option(options: dict, provider: str) -> str:
    option = options.get(provider)
    if option is None:
        raise HTTPException(409, f"导演模型 {provider} 不可用")
    if not option.get("available"):
        raise HTTPException(409, f"{option.get('label', provider)}：{option.get('reason', '不可用')}")
    model = option.get("model")
    if not isinstance(model, str) or not model:
        if provider == "deepseek":
            model = get_settings().deepseek_model
        elif provider == "qwen":
            model = get_settings().qwen_model
    if not isinstance(model, str) or not model:
        raise HTTPException(409, f"导演模型 {provider} 模型不可用")
    return model


def _raise_gate_409(g1: dict) -> None:
    pending_names = [
        item.get("name") or "" for item in (g1.get("pending_items") or [])
        if isinstance(item, dict) and item.get("name")
    ]
    if not g1.get("g0_approved"):
        detail = "请先在①拆解批准分集方案"
    elif not g1.get("setup_confirmed"):
        detail = "请先确认开工设置"
    elif not g1.get("style_chosen"):
        detail = "请先选定风格"
    elif not g1.get("ready"):
        detail = "本集定妆未就绪，请先完成②定妆"
    else:
        return
    if pending_names:
        detail += "：待定妆条目 " + "、".join(pending_names)
    elif not g1.get("ready"):
        voice_names = [
            item.get("name") or "" for item in (g1.get("missing_voices") or [])
            if isinstance(item, dict) and item.get("name")
        ]
        if voice_names:
            detail += "：缺少声线条目 " + "、".join(voice_names)
    raise HTTPException(409, detail)


def _review_quote_item(provider: str, model: str, source_text: str) -> dict:
    """交叉审核报价：按 episode_shot_plan.max_tokens 估输入上界（不是 shot_plan）。"""
    from math import ceil

    from .brain import estimate_input_chars, system_prompt
    from .brain_tasks import get_task

    review_max = get_task("cross_review").max_tokens
    shot_max = get_task("episode_shot_plan").max_tokens
    packaging_tokens = ceil(
        (len(system_prompt("cross_review")) + _REVIEW_PACKAGING_CHARS) * 1.5)
    input_tokens = ceil(len(source_text) * 1.5) + shot_max + packaging_tokens
    first = pricing.estimate_brain_tokens(model, input_tokens, review_max)
    repair = pricing.estimate_brain_tokens(
        model, input_tokens + review_max + pricing.REPAIR_OVERHEAD_TOKENS, review_max)
    placeholder = "镜" * max(1, ceil(shot_max / 1.5))
    input_chars = estimate_input_chars(
        "cross_review", cross_review.build_inputs(source_text, placeholder))
    return {
        "provider": provider, "task": "cross_review", "model": model,
        "currency": first["currency"], "input_chars": input_chars,
        "amount": float(pricing.money(first["amount"]) + pricing.money(repair["amount"])),
        "first_max": first["amount"], "repair_max": repair["amount"],
    }


# ---------------------------------------------------------------------------
# 报价/JOB 查询辅助
# ---------------------------------------------------------------------------

async def _storyboard_quotes(db, project_id: str, owner: str, storyboard_id: str) -> list[tuple[str, dict]]:
    rows = await store._many(
        db, "SELECT id,items_json FROM studio_quotes WHERE project_id=? AND owner=? ORDER BY created_at DESC,id DESC",
        (project_id, owner))
    result = []
    for row in rows:
        payload = row.get("items")
        if not isinstance(payload, dict) or payload.get("kind") not in STORYBOARD_QUOTE_KINDS:
            continue
        if payload.get("storyboard_id") != storyboard_id:
            continue
        result.append((row["id"], payload))
    return result


async def _origin_params(db, job: dict, owner: str) -> dict:
    """沿 parent_job_id 找原始任务的 params（schema 修正子任务不复制扩展参数）。"""
    current = job
    seen = set()
    while isinstance(current, dict) and current.get("id") not in seen:
        seen.add(current.get("id"))
        params = current.get("params")
        if isinstance(params, dict) and (
                params.get("shot_id") or params.get("storyboard_id") or params.get("purpose")):
            return params
        parent_id = current.get("parent_job_id")
        if not parent_id:
            break
        current = await store._get_job(db, parent_id, owner)
    params = job.get("params") if isinstance(job, dict) else None
    return params if isinstance(params, dict) else {}


async def _final_attempt_job(db, job_id: str | None, owner: str) -> dict | None:
    """沿 studio_jobs.parent_job_id 链取最新一次尝试（含单独计费的修正）。"""
    if not job_id:
        return None
    job = await store._get_job(db, job_id, owner)
    if job is None:
        return None
    best, current, seen = job, job, {job["id"]}
    while True:
        children = await store._many(
            db, """SELECT * FROM studio_jobs WHERE parent_job_id=? AND owner=?
            ORDER BY attempt DESC,created_at DESC,id DESC""", (current["id"], owner))
        child = next((item for item in children if item.get("id") not in seen), None)
        if child is None:
            return best
        seen.add(child["id"])
        best, current = child, child


async def _episode_inflight(db, project_id: str, owner: str, breakdown_id: str | None,
                            episode_no: int, storyboard_id: str | None = None) -> bool:
    rows = await store._many(
        db, "SELECT id,items_json FROM studio_quotes WHERE project_id=? AND owner=?",
        (project_id, owner))
    quote_ids = set()
    for row in rows:
        payload = row.get("items")
        if not isinstance(payload, dict):
            continue
        kind = payload.get("kind")
        if kind == "storyboard_plan" and (
                (storyboard_id and payload.get("storyboard_id") == storyboard_id)
                or (breakdown_id and payload.get("breakdown_id") == breakdown_id
                    and payload.get("episode_no") == episode_no)):
            quote_ids.add(row["id"])
        elif storyboard_id and kind == "storyboard_shot_regen" \
                and payload.get("storyboard_id") == storyboard_id:
            quote_ids.add(row["id"])
    brain_job_id = None
    if storyboard_id:
        sb = await store._one(
            db, "SELECT brain_job_id FROM studio_storyboards WHERE id=? AND owner=?",
            (storyboard_id, owner))
        brain_job_id = (sb or {}).get("brain_job_id")
    if not quote_ids and not brain_job_id:
        return False
    jobs = await store._many(
        db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=?
        AND status IN ('queued','submitting','submitted','running','uncertain')
        AND ((kind IN ('sb_shot','sb_review'))
             OR (kind='brain' AND task IN ('episode_shot_plan','cross_review')))""",
        (project_id, owner))
    return any(job.get("quote_id") in quote_ids or (brain_job_id and job.get("id") == brain_job_id)
               for job in jobs)


async def _plan_review_inflight(db, project_id: str, owner: str, storyboard_id: str) -> bool:
    sb = await store._one(
        db, "SELECT brain_job_id,breakdown_id,episode_no FROM studio_storyboards WHERE id=? AND owner=?",
        (storyboard_id, owner))
    brain_job_id = (sb or {}).get("brain_job_id")
    breakdown_id = (sb or {}).get("breakdown_id")
    episode_no = (sb or {}).get("episode_no")
    rows = await store._many(
        db, "SELECT id,items_json FROM studio_quotes WHERE project_id=? AND owner=?",
        (project_id, owner))
    plan_ids = {
        row["id"] for row in rows
        if isinstance(row.get("items"), dict)
        and row["items"].get("kind") == "storyboard_plan"
        and (row["items"].get("storyboard_id") == storyboard_id
             or (breakdown_id and row["items"].get("breakdown_id") == breakdown_id
                 and row["items"].get("episode_no") == episode_no))
    }
    if not plan_ids and not brain_job_id:
        return False
    jobs = await store._many(
        db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=?
        AND status IN ('queued','submitting','submitted','running','uncertain')
        AND ((kind IN ('sb_shot','sb_review'))
             OR (kind='brain' AND task IN ('episode_shot_plan','cross_review')))""",
        (project_id, owner))
    return any(job.get("quote_id") in plan_ids or (brain_job_id and job.get("id") == brain_job_id)
               for job in jobs)


async def _keyframe_inflight_for_shot(db, shot: dict, owner: str) -> bool:
    keyframe_job_id = shot.get("keyframe_job_id")
    if keyframe_job_id:
        job = await store._get_job(db, keyframe_job_id, owner)
        if isinstance(job, dict) and job.get("project_id") == shot.get("project_id") \
                and (_job_auto_inflight(job) or job.get("status") == "uncertain"):
            return True
    rows = await store._many(
        db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=? AND kind='image'
        AND status IN ('queued','submitting','submitted','running','uncertain')""",
        (shot.get("project_id"), owner))
    for job in rows:
        params = await _origin_params(db, job, owner)
        if params.get("purpose") == "keyframe" and params.get("shot_id") == shot.get("id"):
            return True
    return False


async def _qc_inflight_for_shot(db, shot: dict, keyframe_id: str, owner: str) -> bool:
    rows = await store._many(
        db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=?
        AND kind='brain' AND task='frame_qc'
        AND status IN ('queued','submitting','submitted','running','uncertain')""",
        (shot.get("project_id"), owner))
    for job in rows:
        params = await _origin_params(db, job, owner)
        if params.get("shot_id") == shot.get("id") \
                and params.get("keyframe_asset_id") == keyframe_id:
            return True
    return False


async def _ensure_no_inflight_video(db, shot: dict, owner: str) -> None:
    video_job_id = shot.get("video_job_id")
    if not video_job_id:
        return
    job = await store._get_job(db, video_job_id, owner)
    if not isinstance(job, dict) or job.get("project_id") != shot.get("project_id"):
        return
    if job.get("status") == "uncertain":
        raise HTTPException(
            409,
            f"第 {shot.get('shot_no')} 镜存在结果不确定的待核对任务，请先核对账单并释放后再操作")
    if _job_auto_inflight(job):
        raise HTTPException(409, f"第 {shot.get('shot_no')} 镜已有在途视频任务，请等待完成")


async def _shot_inflight_conflict(db, shot: dict, storyboard: dict) -> bool:
    project_id, owner = shot["project_id"], shot["owner"]
    if await _plan_review_inflight(db, project_id, owner, storyboard["id"]):
        return True
    quotes = await _storyboard_quotes(db, project_id, owner, storyboard["id"])
    regen_quote_ids = {
        qid for qid, payload in quotes
        if payload.get("kind") == "storyboard_shot_regen" and payload.get("shot_id") == shot["id"]
    }
    jobs = await store._many(
        db, """SELECT * FROM studio_jobs
        WHERE project_id=? AND owner=?
        AND (status IN ('queued','submitting','submitted','running','uncertain')
             OR (kind='i2v' AND status='succeeded' AND result_asset_id IS NULL))""",
        (project_id, owner))
    for job in jobs:
        if job.get("quote_id") in regen_quote_ids:
            if job.get("kind") == "sb_shot" or (
                    job.get("kind") == "brain" and job.get("task") == "episode_shot_plan"):
                return True
        if job.get("kind") == "image":
            params = await _origin_params(db, job, owner)
            if params.get("purpose") == "keyframe" and params.get("shot_id") == shot["id"]:
                return True
        if job.get("kind") == "i2v" and job.get("id") == shot.get("video_job_id"):
            return True
    for key in ("keyframe_job_id", "video_job_id"):
        job_id = shot.get(key)
        if not job_id:
            continue
        if any(job.get("id") == job_id for job in jobs):
            return True
        job = await store._get_job(db, job_id, owner)
        if isinstance(job, dict) and job.get("project_id") == project_id \
                and (_job_auto_inflight(job) or job.get("status") == "uncertain"):
            return True
    return False


# ---------------------------------------------------------------------------
# 1. 概览
# ---------------------------------------------------------------------------

async def list_overview(pid: str, owner: str) -> dict:
    project = await store.get_project(pid, owner)
    episodes_payload = await breakdown_plan.get_episodes(pid, owner)
    g1_all = await casting.all_episodes_g1_readiness(pid, owner)
    g1_map = {
        entry.get("episode_no"): entry for entry in (g1_all.get("episodes") or [])
        if isinstance(entry, dict)
    }
    breakdown_id = episodes_payload.get("breakdown_id")
    storyboard_map = {}
    async with store.connection() as db:
        if breakdown_id:
            sb_rows = await store._many(
                db, """SELECT * FROM studio_storyboards WHERE project_id=? AND owner=?
                AND breakdown_id=? ORDER BY episode_no,id""", (pid, owner, breakdown_id))
        else:
            sb_rows = await store._many(
                db, """SELECT * FROM studio_storyboards WHERE project_id=? AND owner=?
                ORDER BY episode_no,id""", (pid, owner))
        shot_rows = await store._many(
            db, "SELECT storyboard_id,keyframe_asset_id,video_asset_id FROM studio_shots WHERE project_id=? AND owner=?",
            (pid, owner))
        counts = {}
        for row in shot_rows:
            sid = row.get("storyboard_id")
            slot = counts.setdefault(sid, {"shot_count": 0, "keyframe_count": 0, "video_count": 0})
            slot["shot_count"] += 1
            if row.get("keyframe_asset_id"):
                slot["keyframe_count"] += 1
            if row.get("video_asset_id"):
                slot["video_count"] += 1
        for sb_row in sb_rows:
            sb = storyboard_store._decode(sb_row)
            lint = sb.get("lint") if isinstance(sb.get("lint"), list) else []
            warn_count = sum(
                1 for entry in lint
                if isinstance(entry, dict) and entry.get("level") == "warn")
            slot = counts.get(sb.get("id"), {"shot_count": 0, "keyframe_count": 0, "video_count": 0})
            storyboard_map[sb.get("episode_no")] = {
                "id": sb.get("id"),
                "status": sb.get("status"),
                "shot_count": slot["shot_count"],
                "keyframe_count": slot["keyframe_count"],
                "video_count": slot["video_count"],
                "lint_warn_count": warn_count,
                "updated_at": sb.get("updated_at"),
                "revision": sb.get("revision"),
            }
    episodes_out = []
    for episode in episodes_payload.get("episodes") or []:
        if not isinstance(episode, dict):
            continue
        no = episode.get("no")
        g1 = g1_map.get(no)
        if g1 is None:
            try:
                g1 = await casting.episode_g1_readiness(pid, owner, no)
            except HTTPException:
                g1 = None
        episodes_out.append({
            "episode_no": no,
            "title": episode.get("title") or "",
            "est_seconds": episode.get("est_seconds") if episode.get("est_seconds") is not None else 0,
            "g1": g1,
            "storyboard": storyboard_map.get(no),
        })
    return {
        "g0_approved": bool(g1_all.get("g0_approved")),
        "setup_confirmed": bool(g1_all.get("setup_confirmed")),
        "style_chosen": bool(g1_all.get("style_chosen")),
        "aspect": project.get("aspect") or "16:9",
        "episodes": episodes_out,
    }


# ---------------------------------------------------------------------------
# 2. 单集分镜详情
# ---------------------------------------------------------------------------

async def get_episode_storyboard(pid: str, owner: str, episode_no: int) -> dict:
    project = await store.get_project(pid, owner)
    if isinstance(episode_no, bool) or not isinstance(episode_no, int) or episode_no < 1:
        raise HTTPException(422, "分集编号必须为正整数")
    episodes_payload = await breakdown_plan.get_episodes(pid, owner)
    episode = _find_episode(episodes_payload, episode_no)
    if episode is None:
        raise HTTPException(404, "分集不存在")
    g1 = await casting.episode_g1_readiness(pid, owner, episode_no)
    review_provider = await kb_trial.get_review_provider(pid, owner)
    breakdown_id = episodes_payload.get("breakdown_id")
    aspect = project.get("aspect") or "16:9"
    keyframe_size = KEYFRAME_SIZES.get(aspect, "2560x1440")
    available_items = []
    storyboard = None
    active_plan_job = None
    active_review_job = None
    inflight = False
    async with store.connection() as db:
        spec_map = await _item_spec_map(db, pid, owner)
        available_items = _available_items_from_g1(g1, spec_map)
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
                db, "SELECT * FROM studio_shots WHERE storyboard_id=? AND owner=? ORDER BY shot_no,id",
                (storyboard_id, owner))
            shots = [storyboard_store._decode(row) for row in shot_rows]
            shot_ids = [shot["id"] for shot in shots]
            shot_id_set = set(shot_ids)
            asset_map = {}
            keyframes_by_shot = {}
            if shot_ids:
                placeholders = ",".join("?" for _ in shot_ids)
                asset_rows = await store._many(
                    db, f"""SELECT * FROM studio_assets WHERE owner=? AND project_id=?
                    AND role='keyframe' AND archived=0 AND item_id IN ({placeholders})
                    ORDER BY version_no,created_at,id""", (owner, pid, *shot_ids))
                for row in asset_rows:
                    asset = dict(row)
                    asset.pop("rel_path", None)
                    asset_map[asset.get("id")] = asset
                    keyframes_by_shot.setdefault(asset.get("item_id"), []).append(asset)
            sb_quotes = await _storyboard_quotes(db, pid, owner, storyboard_id)
            all_quote_ids = {qid for qid, _ in sb_quotes}
            plan_quote_ids = {
                qid for qid, payload in sb_quotes if payload.get("kind") == "storyboard_plan"
            }
            inflight_jobs = await store._many(
                db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=?
                AND (status IN ('queued','submitting','submitted','running')
                     OR (kind='i2v' AND status='succeeded' AND result_asset_id IS NULL))
                ORDER BY created_at DESC,id DESC""", (pid, owner))
            video_job_ids = {
                shot.get("video_job_id") for shot in shots if shot.get("video_job_id")
            }
            relevant_inflight = []
            for job in inflight_jobs:
                related = job.get("quote_id") in all_quote_ids
                if not related and job.get("kind") == "i2v" \
                        and job.get("id") in video_job_ids:
                    related = True
                if not related and job.get("kind") == "image":
                    params = await _origin_params(db, job, owner)
                    if params.get("purpose") == "keyframe" \
                            and (params.get("storyboard_id") == storyboard_id
                                 or params.get("shot_id") in shot_id_set):
                        related = True
                if not related and job.get("kind") == "brain" \
                        and job.get("task") == "frame_qc":
                    params = await _origin_params(db, job, owner)
                    if params.get("storyboard_id") == storyboard_id \
                            or params.get("shot_id") in shot_id_set:
                        related = True
                if related:
                    relevant_inflight.append(job)
            inflight = bool(relevant_inflight)
            for job in relevant_inflight:
                if job.get("quote_id") not in plan_quote_ids:
                    continue
                if active_plan_job is None and job.get("kind") in ("sb_shot", "brain") \
                        and job.get("task") == "episode_shot_plan":
                    active_plan_job = _public_job(job)
                if active_review_job is None and job.get("kind") in ("sb_review", "brain") \
                        and job.get("task") == "cross_review":
                    active_review_job = _public_job(job)
            plan_payload = None
            if active_plan_job is None or active_review_job is None:
                confirmed_rows = await store._many(
                    db, """SELECT id,items_json FROM studio_quotes WHERE project_id=? AND owner=?
                    AND status='confirmed' ORDER BY created_at DESC,id DESC""", (pid, owner))
                for row in confirmed_rows:
                    payload = row.get("items")
                    if not isinstance(payload, dict) \
                            or payload.get("kind") != "storyboard_plan":
                        continue
                    if payload.get("storyboard_id") == storyboard_id:
                        plan_payload = payload
                        break
                    if (storyboard.get("breakdown_id") is not None
                            and payload.get("breakdown_id") == storyboard.get("breakdown_id")
                            and payload.get("episode_no") == storyboard.get("episode_no")):
                        plan_payload = payload
                        break
            if active_plan_job is None:
                shot_job_id = None
                if isinstance(plan_payload, dict):
                    shot_job_id = plan_payload.get("shot_job_id")
                if not shot_job_id:
                    shot_job_id = storyboard.get("brain_job_id")
                if shot_job_id:
                    candidate = await _final_attempt_job(db, shot_job_id, owner)
                    if isinstance(candidate, dict) and candidate.get("project_id") == pid \
                            and (_job_auto_inflight(candidate)
                                 or candidate.get("status") in (
                                     "uncertain", "failed", "rejected", "invalid_output")):
                        active_plan_job = _public_job(candidate)
                        if _job_auto_inflight(candidate):
                            inflight = True
            if active_review_job is None and isinstance(plan_payload, dict):
                review_job_id = plan_payload.get("review_job_id")
                if review_job_id:
                    candidate = await _final_attempt_job(db, review_job_id, owner)
                    if isinstance(candidate, dict) and candidate.get("project_id") == pid \
                            and (_job_auto_inflight(candidate)
                                 or candidate.get("status") in (
                                     "uncertain", "failed", "rejected", "invalid_output")):
                        active_review_job = _public_job(candidate)
                        if _job_auto_inflight(candidate):
                            inflight = True
            regen_by_shot = {}
            if shot_ids:
                regen_rows = await store._many(
                    db, """SELECT id,items_json FROM studio_quotes WHERE project_id=? AND owner=?
                    AND status='confirmed' ORDER BY created_at DESC,id DESC""", (pid, owner))
                regen_job_ids = {}
                for row in regen_rows:
                    payload = row.get("items")
                    if not isinstance(payload, dict) \
                            or payload.get("kind") != "storyboard_shot_regen" \
                            or payload.get("storyboard_id") != storyboard_id:
                        continue
                    regen_shot_id = payload.get("shot_id")
                    if regen_shot_id in shot_id_set and regen_shot_id not in regen_job_ids:
                        regen_job_ids[regen_shot_id] = payload.get("shot_job_id")
                for regen_shot_id in shot_ids:
                    if regen_shot_id not in regen_job_ids:
                        continue
                    regen_job_id = regen_job_ids.get(regen_shot_id)
                    final_job = await _final_attempt_job(db, regen_job_id, owner)
                    if isinstance(final_job, dict) and final_job.get("project_id") == pid:
                        regen_by_shot[regen_shot_id] = _public_job(final_job)
                    else:
                        regen_by_shot[regen_shot_id] = None
            keyframe_uncertain_by_shot = {}
            keyframe_inflight_by_shot = {}
            if shot_ids:
                keyframe_rows = await store._many(
                    db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=?
                    AND kind='image' ORDER BY created_at DESC,id DESC""", (pid, owner))
                for job in keyframe_rows:
                    params = await _origin_params(db, job, owner)
                    if params.get("purpose") != "keyframe":
                        continue
                    sid = params.get("shot_id")
                    if params.get("storyboard_id") != storyboard_id and sid not in shot_id_set:
                        continue
                    if sid not in shot_id_set:
                        continue
                    status = job.get("status")
                    if status == "uncertain":
                        if sid not in keyframe_uncertain_by_shot:
                            keyframe_uncertain_by_shot[sid] = job
                    elif status in INFLIGHT_STATUSES:
                        if sid not in keyframe_inflight_by_shot:
                            keyframe_inflight_by_shot[sid] = job
            qc_by_shot = {}
            if shot_ids:
                qc_rows = await store._many(
                    db, """SELECT * FROM studio_jobs WHERE project_id=? AND owner=?
                    AND kind='brain' AND task='frame_qc'
                    ORDER BY created_at DESC,id DESC""", (pid, owner))
                qc_newest = {}
                qc_uncertain = {}
                qc_inflight = {}
                for job in qc_rows:
                    params = await _origin_params(db, job, owner)
                    sid = params.get("shot_id")
                    if sid not in shot_id_set:
                        continue
                    if sid not in qc_newest:
                        qc_newest[sid] = job
                    status = job.get("status")
                    if status == "uncertain":
                        if sid not in qc_uncertain:
                            qc_uncertain[sid] = job
                    elif status in INFLIGHT_STATUSES:
                        if sid not in qc_inflight:
                            qc_inflight[sid] = job
                for sid in shot_ids:
                    job = qc_uncertain.get(sid) or qc_inflight.get(sid) or qc_newest.get(sid)
                    if job is not None:
                        qc_by_shot[sid] = _public_job(job)
            job_cache = {}

            async def _shot_job(job_id):
                if not job_id:
                    return None
                if job_id in job_cache:
                    return job_cache[job_id]
                job = await store._get_job(db, job_id, owner)
                if isinstance(job, dict) and job.get("project_id") != pid:
                    job = None
                public = _public_job(job)
                job_cache[job_id] = public
                return public

            shots_public = []
            for shot in shots:
                sid = shot["id"]
                keyframes = list(keyframes_by_shot.get(sid, []))
                keyframes.sort(key=lambda item: (
                    item.get("version_no") or 0, item.get("created_at") or "", item.get("id") or ""))
                frame_qc = None
                selected_keyframe = shot.get("keyframe_asset_id")
                if selected_keyframe:
                    asset = asset_map.get(selected_keyframe)
                    meta = None
                    if asset is not None:
                        meta = asset.get("meta")
                        if not isinstance(meta, dict):
                            meta = _decode_json(asset.get("meta_json"), {})
                    else:
                        extra = await store._one(
                            db, """SELECT * FROM studio_assets WHERE id=? AND owner=?
                            AND project_id=? AND archived=0""",
                            (selected_keyframe, owner, pid))
                        if extra is not None:
                            meta = _decode_json(extra.get("meta_json"), {})
                    if isinstance(meta, dict):
                        frame_qc = meta.get("frame_qc")
                shots_public.append({
                    **shot,
                    "keyframes": keyframes,
                    "keyframe_job": (
                        _public_job(keyframe_uncertain_by_shot.get(sid)
                                    or keyframe_inflight_by_shot.get(sid))
                        if (sid in keyframe_uncertain_by_shot
                            or sid in keyframe_inflight_by_shot)
                        else await _shot_job(shot.get("keyframe_job_id"))
                    ),
                    "video_job": await _shot_job(shot.get("video_job_id")),
                    "qc_job": qc_by_shot.get(sid),
                    "frame_qc": frame_qc,
                    "regen_job": regen_by_shot.get(sid),
                })
            storyboard["shots"] = shots_public
    return {
        "episode": {
            "no": episode.get("no"),
            "id": episode.get("id"),
            "title": episode.get("title") or "",
            "est_seconds": episode.get("est_seconds") if episode.get("est_seconds") is not None else 0,
            "source_range": episode.get("source_range") or "",
        },
        "g1": g1,
        "setup": _setup_public(project),
        "aspect": aspect,
        "keyframe_size": keyframe_size,
        "review_provider": review_provider,
        "brain_provider": project.get("brain_provider"),
        "available_items": available_items,
        "storyboard": storyboard,
        "active_plan_job": active_plan_job,
        "active_review_job": active_review_job,
        "inflight": inflight,
    }


# ---------------------------------------------------------------------------
# 3. 整集拆镜报价 / 开始
# ---------------------------------------------------------------------------

async def quote_plan(pid: str, owner: str, episode_no: int, *, tags, target_seconds=None,
                     video_model=None, use_kb=True, use_review=True) -> dict:
    project = await store.get_project(pid, owner)
    if isinstance(episode_no, bool) or not isinstance(episode_no, int) or episode_no < 1:
        raise HTTPException(422, "分集编号必须为正整数")
    episodes_payload = await breakdown_plan.get_episodes(pid, owner)
    episode = _find_episode(episodes_payload, episode_no)
    if episode is None:
        raise HTTPException(404, "分集不存在")
    g1 = await casting.episode_g1_readiness(pid, owner, episode_no)
    _raise_gate_409(g1)
    style = casting._require_style(project)
    setup = _project_setup(project)
    breakdown_id = episodes_payload.get("breakdown_id")
    async with store.connection() as db:
        sb_row = None
        if breakdown_id:
            sb_row = await store._one(
                db, """SELECT id FROM studio_storyboards WHERE project_id=? AND owner=?
                AND breakdown_id=? AND episode_no=?""", (pid, owner, breakdown_id, episode_no))
        storyboard_id = sb_row["id"] if sb_row else None
        if await _episode_inflight(db, pid, owner, breakdown_id, episode_no, storyboard_id):
            raise HTTPException(
                409,
                "本集已有在途拆镜或审核任务，请等待完成；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
    if isinstance(tags, dict):
        tags_input = dict(tags)
        if not tags_input.get("realism"):
            tags_input["realism"] = style.get("realism") or "photoreal"
    else:
        tags_input = tags
    clean_tags = kb_trial.normalize_tags(tags_input)
    if target_seconds is None:
        est = episode.get("est_seconds")
        try:
            est_value = int(est or 0)
        except (TypeError, ValueError):
            est_value = 10
        target_seconds = max(10, min(600, est_value))
    else:
        if isinstance(target_seconds, bool) or not isinstance(target_seconds, int) \
                or not 10 <= target_seconds <= 600:
            raise HTTPException(422, "目标时长必须为 10–600 的整数秒")
    if video_model is None:
        video_model = setup.get("video_model") or "wan"
    if video_model not in ("wan", "seedance"):
        raise HTTPException(422, "视频模型必须为 wan 或 seedance")
    if not isinstance(use_kb, bool):
        raise HTTPException(422, "use_kb 必须为布尔值")
    if not isinstance(use_review, bool):
        raise HTTPException(422, "use_review 必须为布尔值")
    options = await _provider_options_map(owner)
    director_provider = project.get("brain_provider")
    director_model = _require_provider_option(options, director_provider)
    review_setting = await kb_trial.get_review_provider(pid, owner)
    reviewer_provider = None
    reviewer_model = None
    review_provider_payload = "off" if review_setting == "off" else None
    if use_review and review_setting != "off":
        reviewer_model = _require_provider_option(options, review_setting)
        reviewer_provider = review_setting
        review_provider_payload = review_setting
    async with store.connection() as db:
        spec_map = await _item_spec_map(db, pid, owner)
        available_items = _available_items_from_g1(g1, spec_map)
        units_raw = await _episode_units(db, breakdown_id, episode)
        bible = await _episode_bible(
            db, pid, owner, breakdown_id, episode_no, available_items)
    source_text = await _episode_source_excerpt(pid, owner, breakdown_id, units_raw)
    units_summary = _unit_summaries(units_raw)
    materials = _materials(clean_tags, video_model, owner) if use_kb else _empty_materials()
    inputs = {
        "episode": _episode_summary(episode),
        "units": units_summary,
        "source_text": source_text,
        "available_items": available_items,
        "available_asset_ids": [item["id"] for item in available_items],
        "style": style,
        "video_model": video_model,
        "target_seconds": target_seconds,
        "tags": clean_tags,
    }
    if use_kb:
        inputs["kb_text"] = materials["text"]
    shot_item = brain_jobs._quote_item(
        director_provider, director_model, "episode_shot_plan", inputs)
    shot_item = {**shot_item, "role": "shot_plan", "name": "整集拆镜"}
    items = [shot_item]
    if reviewer_provider is not None:
        review_item = _review_quote_item(reviewer_provider, reviewer_model, source_text)
        review_item = {**review_item, "role": "cross_review", "name": "交叉审核"}
        items.append(review_item)
    totals = brain_jobs._totals(items)
    payload = {
        "kind": "storyboard_plan",
        "project_id": pid,
        "episode_no": episode_no,
        "episode_id": episode.get("id"),
        "breakdown_id": breakdown_id,
        "tags": clean_tags,
        "video_model": video_model,
        "target_seconds": target_seconds,
        "use_kb": use_kb,
        "use_review": use_review,
        "director_provider": director_provider,
        "director_model": director_model,
        "review_provider": review_provider_payload,
        "review_model": reviewer_model,
        "materials": materials,
        "inputs": inputs,
        "source_text": source_text,
        "bible": bible,
        "items": items,
        "totals": totals,
        "shot_job_id": None,
        "review_job_id": None,
        "storyboard_id": None,
        "started_at": None,
    }
    qid = str(uuid.uuid4())
    stamp, expires = _quote_stamp()
    async with store.connection(transaction=True) as db:
        await store._project(db, pid, owner)
        await spend.check_brain_budget(db, owner, totals, now=stamp)
        await _insert_quote_row(
            db, qid, pid, owner, payload, stamp, expires,
            total_max_cny=str(pricing.money(totals.get("CNY", 0))))
    lines = []
    for item in items:
        amount = float(pricing.money(item["amount"]))
        lines.append({
            "item_id": item.get("role") or item.get("task"),
            "name": item.get("name") or (
                "交叉审核" if item.get("task") == "cross_review" else "整集拆镜"),
            "versions": 1,
            "unit": amount,
            "est": amount,
            "currency": item.get("currency") or "CNY",
        })
    meta = {
        "episode_no": episode_no,
        "provider": director_provider,
        "model": director_model,
        "tags": clean_tags,
        "target_seconds": target_seconds,
        "video_model": video_model,
        "use_kb": use_kb,
        "use_review": reviewer_provider is not None,
        "review_provider": review_provider_payload,
        "review_model": reviewer_model,
        "materials": {"card_ids": materials["card_ids"], "chars": materials["chars"]},
    }
    return _public_quote(qid, expires, "storyboard_plan", lines, totals, meta)


async def start_plan(pid: str, owner: str, episode_no: int, quote_id: str) -> dict:
    async with store.connection(transaction=True) as db:
        project = await store._project(db, pid, owner)
        if isinstance(episode_no, bool) or not isinstance(episode_no, int) or episode_no < 1:
            raise HTTPException(422, "分集编号必须为正整数")
        row = await store._one(
            db, "SELECT * FROM studio_quotes WHERE id=? AND project_id=? AND owner=?",
            (quote_id, pid, owner))
        if row is None:
            raise HTTPException(404, "Not Found")
        payload = row.get("items")
        if not isinstance(payload, dict) or payload.get("kind") != "storyboard_plan":
            raise HTTPException(409, "报价用途不匹配")
        if row["status"] != "open":
            raise HTTPException(409, "报价只能确认一次，不能重复确认")
        stamp = store.utcnow()
        if store.parse_time(row["expires_at"]) <= store.parse_time(stamp):
            raise HTTPException(409, "报价已过期，请重新报价")
        if payload.get("episode_no") != episode_no:
            raise HTTPException(409, "报价与本集不匹配")
        breakdown_id = payload.get("breakdown_id")
        episode_id = payload.get("episode_id")
        if not isinstance(breakdown_id, str) or not breakdown_id \
                or not isinstance(episode_id, str) or not episode_id:
            raise HTTPException(409, "报价内容无效，请重新报价")
        existing_sb = await store._one(
            db, """SELECT * FROM studio_storyboards WHERE project_id=? AND owner=?
            AND breakdown_id=? AND episode_no=?""", (pid, owner, breakdown_id, episode_no))
        storyboard_id = existing_sb["id"] if existing_sb else None
        if await _episode_inflight(db, pid, owner, breakdown_id, episode_no, storyboard_id):
            raise HTTPException(
                409,
                "本集已有在途拆镜或审核任务，请等待完成；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
        items = [item for item in (payload.get("items") or []) if isinstance(item, dict)]
        totals = payload.get("totals")
        if not isinstance(totals, dict):
            totals = brain_jobs._totals(items)
        await spend.check_brain_budget(db, owner, totals, now=stamp)
        async with db.execute(
                "UPDATE studio_quotes SET status='confirmed',confirmed_at=? WHERE id=? AND status='open'",
                (stamp, quote_id)) as cursor:
            if cursor.rowcount != 1:
                raise HTTPException(409, "报价只能确认一次，不能重复确认")
        tags = payload.get("tags") if isinstance(payload.get("tags"), dict) else {}
        video_model = payload.get("video_model")
        if video_model not in ("wan", "seedance"):
            video_model = "wan"
        aspect = project.get("aspect") or "16:9"
        if aspect not in ("16:9", "9:16"):
            aspect = "16:9"
        shot_item = next(
            (item for item in items
             if item.get("task") != "cross_review" and item.get("role") != "cross_review"),
            None)
        if shot_item is None:
            raise HTTPException(409, "报价缺少拆镜项")
        review_item = next(
            (item for item in items
             if item.get("task") == "cross_review" or item.get("role") == "cross_review"),
            None)
        inputs = payload.get("inputs")
        if not isinstance(inputs, dict):
            raise HTTPException(409, "报价内容无效，请重新报价")
        if existing_sb is None:
            storyboard_id = str(uuid.uuid4())
            await db.execute(
                """INSERT INTO studio_storyboards(id,project_id,owner,breakdown_id,episode_id,
                   episode_no,status,template_id,deviations,video_model,aspect,tags_json,lint_json,
                   review_json,brain_job_id,revision,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,'generating',NULL,'',?,?,?,'[]',NULL,NULL,1,?,?)""",
                (storyboard_id, pid, owner, breakdown_id, episode_id, episode_no,
                 video_model, aspect, store._json(tags), stamp, stamp))
        else:
            await db.execute(
                """UPDATE studio_storyboards SET status='generating',tags_json=?,video_model=?,
                   aspect=?,template_id=NULL,deviations='',episode_id=?,revision=revision+1,updated_at=?
                   WHERE id=? AND owner=?""",
                (store._json(tags), video_model, aspect, episode_id, stamp,
                 storyboard_id, owner))
        shot_job = await brain_jobs._insert_job(
            db, pid, owner, shot_item, inputs, quote_id, quote_id=quote_id)
        await db.execute(
            "UPDATE studio_jobs SET kind='sb_shot',input_chars=? WHERE id=? AND owner=?",
            (shot_item.get("input_chars") or 0, shot_job["id"], owner))
        review_job_id = None
        if review_item is not None:
            source_text = payload.get("source_text") \
                if isinstance(payload.get("source_text"), str) else ""
            placeholder_inputs = cross_review.build_inputs(source_text, [])
            review_job = await brain_jobs._insert_job(
                db, pid, owner, review_item, placeholder_inputs, quote_id, quote_id=quote_id)
            await db.execute(
                "UPDATE studio_jobs SET kind='sb_review',input_chars=0 WHERE id=? AND owner=?",
                (review_job["id"], owner))
            review_job_id = review_job["id"]
        payload["shot_job_id"] = shot_job["id"]
        payload["review_job_id"] = review_job_id
        payload["storyboard_id"] = storyboard_id
        payload["started_at"] = stamp
        await db.execute(
            "UPDATE studio_storyboards SET brain_job_id=?,updated_at=? WHERE id=? AND owner=?",
            (shot_job["id"], stamp, storyboard_id, owner))
        await db.execute(
            "UPDATE studio_quotes SET items_json=? WHERE id=? AND status='confirmed'",
            (store._json(payload), quote_id))
    storyboard_jobs.schedule_plan(quote_id)
    return await get_episode_storyboard(pid, owner, episode_no)


# ---------------------------------------------------------------------------
# 4. 人工微调
# ---------------------------------------------------------------------------

async def _persist_lint(storyboard_id: str, owner: str, lint: list) -> None:
    async with store.connection(transaction=True) as db:
        row = await store._one(
            db, "SELECT project_id FROM studio_storyboards WHERE id=? AND owner=?",
            (storyboard_id, owner))
        if row is None:
            return
        await store._project(db, row["project_id"], owner)
        await db.execute(
            "UPDATE studio_storyboards SET lint_json=?,updated_at=? WHERE id=? AND owner=?",
            (store._json(lint), store.utcnow(), storyboard_id, owner))


async def patch_shot(shot_id: str, owner: str, fields: dict) -> dict:
    shot = await storyboard_store.get_shot(shot_id, owner)
    if not isinstance(fields, dict):
        raise HTTPException(422, "字段必须是对象")
    unknown = set(fields) - ALLOWED_PATCH_FIELDS
    if unknown:
        raise HTTPException(422, "不支持的镜头字段：" + "、".join(sorted(unknown)))
    storyboard = await storyboard_store.get_storyboard(shot["storyboard_id"], owner)
    new_edit = fields.get("edit_duration_s", shot.get("edit_duration_s"))
    new_gen = fields.get("gen_duration_s", shot.get("gen_duration_s"))
    if "edit_duration_s" in fields:
        value = fields["edit_duration_s"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or value <= 0:
            raise HTTPException(422, "剪辑时长必须大于 0")
    if "gen_duration_s" in fields:
        value = fields["gen_duration_s"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 2:
            raise HTTPException(422, "生成时长必须为不小于 2 的整数")
    if "edit_duration_s" in fields or "gen_duration_s" in fields:
        edit_num = new_edit if isinstance(new_edit, (int, float)) \
            and not isinstance(new_edit, bool) else None
        gen_num = new_gen if isinstance(new_gen, (int, float)) \
            and not isinstance(new_gen, bool) else None
        if edit_num is None or gen_num is None or gen_num < edit_num:
            raise HTTPException(422, "生成时长必须大于等于剪辑时长")
    if "asset_ids" in fields:
        asset_ids = fields["asset_ids"]
        if not isinstance(asset_ids, list) \
                or any(not isinstance(value, str) or not value for value in asset_ids):
            raise HTTPException(422, "asset_ids 必须是非空条目 ID 的数组")
        if asset_ids:
            available = await _available_items_for_episode(
                shot["project_id"], owner, storyboard.get("episode_no"))
            allowed = {item["id"] for item in available}
            for item_id in asset_ids:
                if item_id not in allowed:
                    raise HTTPException(422, "asset_ids 只能引用本集已定妆的 G1 条目")
    if "status" in fields:
        status = fields["status"]
        if status not in ("draft", "keyframe_ready", "video_ready", "approved"):
            raise HTTPException(422, "镜头状态只能是 draft、keyframe_ready、video_ready 或 approved")
        if status == "keyframe_ready" and not shot.get("keyframe_asset_id"):
            raise HTTPException(409, "请先为镜头生成或选择关键帧")
        if status in ("video_ready", "approved") and not shot.get("video_asset_id"):
            raise HTTPException(409, "请先完成该镜视频")
    updated = await storyboard_store.update_shot(shot_id, owner, **fields)
    shots = await storyboard_store.list_shots(shot["storyboard_id"], owner)
    tags = storyboard.get("tags") if isinstance(storyboard.get("tags"), dict) else {}
    lint = await asyncio.to_thread(
        _lint_shots, shots,
        video_model=storyboard.get("video_model") or "wan", tags=tags)
    await _persist_lint(shot["storyboard_id"], owner, lint)
    return {"shot": updated, "lint": lint}


# ---------------------------------------------------------------------------
# 5. 单镜重拆
# ---------------------------------------------------------------------------

async def quote_shot_regen(shot_id: str, owner: str, *, instruction: str, use_kb: bool = True) -> dict:
    shot = await storyboard_store.get_shot(shot_id, owner)
    project = await store.get_project(shot["project_id"], owner)
    storyboard = await storyboard_store.get_storyboard(shot["storyboard_id"], owner)
    if not isinstance(instruction, str):
        raise HTTPException(422, "修改意见必须是文本")
    text = instruction.strip()
    if not text or len(text) > MAX_INSTRUCTION:
        raise HTTPException(422, "修改意见须为 1–1000 字")
    if not isinstance(use_kb, bool):
        raise HTTPException(422, "use_kb 必须为布尔值")
    async with store.connection() as db:
        if await _shot_inflight_conflict(db, shot, storyboard):
            raise HTTPException(
                409,
                "该镜头或本集已有在途分镜、关键帧或视频任务，请等待完成；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
    options = await _provider_options_map(owner)
    director_provider = project.get("brain_provider")
    director_model = _require_provider_option(options, director_provider)
    all_shots = await storyboard_store.list_shots(shot["storyboard_id"], owner)
    prev_shot = next(
        (item for item in all_shots if item.get("shot_no") == (shot.get("shot_no") or 0) - 1),
        None)
    next_shot = next(
        (item for item in all_shots if item.get("shot_no") == (shot.get("shot_no") or 0) + 1),
        None)
    episodes_payload = await breakdown_plan.get_episodes(shot["project_id"], owner)
    breakdown_id = episodes_payload.get("breakdown_id") or storyboard.get("breakdown_id")
    episode = next(
        (entry for entry in (episodes_payload.get("episodes") or [])
         if isinstance(entry, dict) and entry.get("no") == storyboard.get("episode_no")),
        None)
    available_items = await _available_items_for_episode(
        shot["project_id"], owner, storyboard.get("episode_no"))
    if episode is not None:
        episode_summary = _episode_summary(episode)
        async with store.connection() as db:
            units_raw = await _episode_units(db, breakdown_id, episode)
        source_text = await _episode_source_excerpt(
            shot["project_id"], owner, breakdown_id, units_raw)
    else:
        episode_summary = {
            "no": storyboard.get("episode_no"),
            "id": storyboard.get("episode_id"),
            "title": "", "change": "", "hook": "", "est_seconds": 0, "source_range": "",
        }
        source_text = ""
    style = _project_style(project)
    tags = storyboard.get("tags") if isinstance(storyboard.get("tags"), dict) else {}
    video_model = storyboard.get("video_model") or "wan"
    if video_model not in ("wan", "seedance"):
        raise HTTPException(409, "分镜视频模型无效")
    materials = _empty_materials()
    if use_kb:
        retrieval_tags = dict(tags)
        if not retrieval_tags.get("realism"):
            retrieval_tags["realism"] = style.get("realism") or "photoreal"
        materials = _materials(retrieval_tags, video_model, owner)
    inputs = {
        "single_shot": True,
        "target_shot": _shot_input_view(shot),
        "prev_shot": _shot_input_view(prev_shot) if prev_shot is not None else None,
        "next_shot": _shot_input_view(next_shot) if next_shot is not None else None,
        "author_instruction": text,
        "available_asset_ids": [item["id"] for item in available_items],
        "available_items": available_items,
        "target_seconds": shot.get("edit_duration_s"),
        "video_model": video_model,
        "style": style,
        "tags": tags,
        "episode": episode_summary,
        "source_text": source_text,
    }
    if use_kb:
        inputs["kb_text"] = materials["text"]
    item = brain_jobs._quote_item(
        director_provider, director_model, "episode_shot_plan", inputs)
    item = {**item, "role": "shot_plan", "name": "单镜重拆"}
    items = [item]
    totals = brain_jobs._totals(items)
    payload = {
        "kind": "storyboard_shot_regen",
        "project_id": shot["project_id"],
        "shot_id": shot["id"],
        "shot_no": shot.get("shot_no"),
        "storyboard_id": shot["storyboard_id"],
        "episode_no": storyboard.get("episode_no"),
        "inputs": inputs,
        "materials": materials,
        "items": items,
        "totals": totals,
        "shot_job_id": None,
        "started_at": None,
    }
    qid = str(uuid.uuid4())
    stamp, expires = _quote_stamp()
    async with store.connection(transaction=True) as db:
        await store._project(db, shot["project_id"], owner)
        await spend.check_brain_budget(db, owner, totals, now=stamp)
        await _insert_quote_row(
            db, qid, shot["project_id"], owner, payload, stamp, expires,
            total_max_cny=str(pricing.money(totals.get("CNY", 0))))
    amount = float(pricing.money(item["amount"]))
    lines = [{
        "item_id": item.get("role") or item.get("task"),
        "name": "单镜重拆",
        "versions": 1,
        "unit": amount,
        "est": amount,
        "currency": item.get("currency") or "CNY",
    }]
    meta = {
        "shot_id": shot["id"],
        "shot_no": shot.get("shot_no"),
        "provider": director_provider,
        "model": director_model,
        "use_kb": use_kb,
        "video_model": video_model,
        "materials": {"card_ids": materials["card_ids"], "chars": materials["chars"]},
    }
    return _public_quote(qid, expires, "storyboard_shot_regen", lines, totals, meta)


async def start_shot_regen(shot_id: str, owner: str, quote_id: str) -> dict:
    async with store.connection(transaction=True) as db:
        shot_row = await store._one(
            db, "SELECT * FROM studio_shots WHERE id=? AND owner=?", (shot_id, owner))
        if shot_row is None:
            raise HTTPException(404, "Not Found")
        shot = storyboard_store._decode(shot_row)
        project = await store._project(db, shot["project_id"], owner)
        sb_row = await store._one(
            db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?",
            (shot["storyboard_id"], owner))
        if sb_row is None:
            raise HTTPException(404, "Not Found")
        storyboard = storyboard_store._decode(sb_row)
        row = await store._one(
            db, "SELECT * FROM studio_quotes WHERE id=? AND project_id=? AND owner=?",
            (quote_id, shot["project_id"], owner))
        if row is None:
            raise HTTPException(404, "Not Found")
        payload = row.get("items")
        if not isinstance(payload, dict) or payload.get("kind") != "storyboard_shot_regen":
            raise HTTPException(409, "报价用途不匹配")
        if row["status"] != "open":
            raise HTTPException(409, "报价只能确认一次，不能重复确认")
        stamp = store.utcnow()
        if store.parse_time(row["expires_at"]) <= store.parse_time(stamp):
            raise HTTPException(409, "报价已过期，请重新报价")
        if payload.get("shot_id") != shot_id \
                or payload.get("storyboard_id") != shot["storyboard_id"]:
            raise HTTPException(409, "报价与镜头不匹配")
        if await _shot_inflight_conflict(db, shot, storyboard):
            raise HTTPException(
                409,
                "该镜头或本集已有在途分镜、关键帧或视频任务，请等待完成；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
        items = [item for item in (payload.get("items") or []) if isinstance(item, dict)]
        shot_item = next(
            (item for item in items if item.get("task") != "cross_review"), None)
        if shot_item is None:
            raise HTTPException(409, "报价缺少拆镜项")
        inputs = payload.get("inputs")
        if not isinstance(inputs, dict):
            raise HTTPException(409, "报价内容无效，请重新报价")
        totals = payload.get("totals")
        if not isinstance(totals, dict):
            totals = brain_jobs._totals(items)
        await spend.check_brain_budget(db, owner, totals, now=stamp)
        async with db.execute(
                "UPDATE studio_quotes SET status='confirmed',confirmed_at=? WHERE id=? AND status='open'",
                (stamp, quote_id)) as cursor:
            if cursor.rowcount != 1:
                raise HTTPException(409, "报价只能确认一次，不能重复确认")
        job = await brain_jobs._insert_job(
            db, shot["project_id"], owner, shot_item, inputs, quote_id, quote_id=quote_id)
        await db.execute(
            "UPDATE studio_jobs SET kind='sb_shot',input_chars=? WHERE id=? AND owner=?",
            (shot_item.get("input_chars") or 0, job["id"], owner))
        payload["shot_job_id"] = job["id"]
        payload["started_at"] = stamp
        await db.execute(
            "UPDATE studio_quotes SET items_json=? WHERE id=? AND status='confirmed'",
            (store._json(payload), quote_id))
    project_id = shot["project_id"]
    episode_no = storyboard.get("episode_no")
    storyboard_jobs.schedule_shot_regen(quote_id)
    return await get_episode_storyboard(project_id, owner, episode_no)


# ---------------------------------------------------------------------------
# 6. 关键帧报价 / 开始 / 选择
# ---------------------------------------------------------------------------

def _normalize_shot_ids(shot_ids) -> list[str]:
    if not isinstance(shot_ids, (list, tuple)):
        raise HTTPException(422, "请选择 1–30 个镜头")
    if any(not isinstance(shot_id, str) or not shot_id for shot_id in shot_ids):
        raise HTTPException(422, "请选择 1–30 个镜头")
    ids = list(dict.fromkeys(shot_ids))
    if not 1 <= len(ids) <= MAX_SHOTS_BATCH:
        raise HTTPException(422, "请选择 1–30 个镜头")
    return ids


def _normalize_keyframe_items(items) -> list[dict]:
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_KEYFRAME_ITEMS:
        raise HTTPException(422, "请选择 1–30 个镜头生成关键帧")
    allowed_keys = {"shot_id", "versions", "extra_prompt", "reference_asset_ids", "use_prev_keyframe"}
    parsed = []
    seen = set()
    total_versions = 0
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise HTTPException(422, f"第 {index + 1} 项必须是对象")
        unknown = set(item) - allowed_keys
        if unknown:
            raise HTTPException(422, f"第 {index + 1} 项包含未知字段")
        shot_id = item.get("shot_id")
        if not isinstance(shot_id, str) or not shot_id:
            raise HTTPException(422, "镜头 ID 无效")
        if shot_id in seen:
            raise HTTPException(422, "同一个镜头不能重复出现")
        seen.add(shot_id)
        versions = item.get("versions")
        if isinstance(versions, bool) or not isinstance(versions, int) \
                or not 1 <= versions <= MAX_KEYFRAME_VERSIONS:
            raise HTTPException(422, "每个镜头的版本数必须为 1–4 的整数")
        total_versions += versions
        if total_versions > MAX_KEYFRAME_TOTAL_VERSIONS:
            raise HTTPException(422, "单次关键帧合计不得超过 60 张")
        extra = item.get("extra_prompt")
        if extra is None:
            extra_text = ""
        elif not isinstance(extra, str) or len(extra) > MAX_EXTRA_PROMPT:
            raise HTTPException(422, "补充提示词不能超过 500 字")
        else:
            extra_text = extra.strip()
        raw_refs = item.get("reference_asset_ids")
        explicit = None
        if raw_refs is not None:
            if not isinstance(raw_refs, list) \
                    or any(not isinstance(value, str) or not value for value in raw_refs):
                raise HTTPException(422, "reference_asset_ids 必须是图片素材 ID 数组")
            if len(raw_refs) > 4:
                raise HTTPException(422, "参考图最多 4 张")
            if raw_refs:
                explicit = list(dict.fromkeys(raw_refs))
        use_prev = item.get("use_prev_keyframe", False)
        if not isinstance(use_prev, bool):
            raise HTTPException(422, "use_prev_keyframe 必须为布尔值")
        parsed.append({
            "shot_id": shot_id, "versions": versions, "extra_prompt": extra_text,
            "explicit_reference_asset_ids": explicit, "use_prev_keyframe": use_prev,
        })
    return parsed


async def _image_asset_ok(db, asset_id: str, project_id: str, owner: str) -> dict | None:
    return await store._one(
        db, """SELECT * FROM studio_assets WHERE id=? AND owner=? AND project_id=?
        AND archived=0 AND kind='image'""", (asset_id, owner, project_id))


async def _resolve_keyframe_references(db, project_id: str, owner: str,
                                       shot: dict, item: dict) -> tuple[list[str], bool]:
    explicit = item.get("explicit_reference_asset_ids")
    base_ids = []
    if explicit is not None:
        for asset_id in explicit:
            if await _image_asset_ok(db, asset_id, project_id, owner) is None:
                raise HTTPException(404, "Not Found")
            base_ids.append(asset_id)
    else:
        asset_ids = shot.get("asset_ids")
        if not isinstance(asset_ids, list):
            asset_ids = _decode_json(shot.get("asset_ids_json"), [])
            if not isinstance(asset_ids, list):
                asset_ids = []
        for item_id in asset_ids:
            if not isinstance(item_id, str) or not item_id:
                continue
            studio_item = await store._one(
                db, "SELECT * FROM studio_items WHERE id=? AND owner=? AND project_id=?",
                (item_id, owner, project_id))
            if studio_item is None:
                continue
            approved_id = studio_item.get("approved_asset_id")
            if isinstance(approved_id, str) and approved_id:
                base_ids.append(approved_id)
    extra_ids = []
    if item.get("use_prev_keyframe"):
        prev_no = (shot.get("shot_no") or 0) - 1
        if prev_no >= 1:
            prev_row = await store._one(
                db, """SELECT * FROM studio_shots WHERE storyboard_id=? AND owner=?
                AND shot_no=?""", (shot.get("storyboard_id"), owner, prev_no))
            if prev_row is not None:
                previous = storyboard_store._decode(prev_row)
                prev_keyframe = previous.get("keyframe_asset_id")
                if isinstance(prev_keyframe, str) and prev_keyframe:
                    extra_ids.append(prev_keyframe)
    merged = list(dict.fromkeys([*base_ids, *extra_ids]))
    truncated = len(merged) > 4
    return merged[:4], truncated


async def quote_keyframes(storyboard_id: str, owner: str, items) -> dict:
    storyboard = await storyboard_store.get_storyboard(storyboard_id, owner)
    project = await store.get_project(storyboard["project_id"], owner)
    parsed = _normalize_keyframe_items(items)
    aspect = storyboard.get("aspect") or project.get("aspect") or "16:9"
    keyframe_size = KEYFRAME_SIZES.get(aspect)
    if keyframe_size is None:
        aspect = "16:9"
        keyframe_size = KEYFRAME_SIZES[aspect]
    unit = pricing.money(pricing.seedream_price())
    quote_items = []
    async with store.connection() as db:
        for item in parsed:
            shot_row = await store._one(
                db, """SELECT * FROM studio_shots WHERE id=? AND owner=?
                AND storyboard_id=? AND project_id=?""",
                (item["shot_id"], owner, storyboard_id, storyboard["project_id"]))
            if shot_row is None:
                raise HTTPException(404, "Not Found")
            shot = storyboard_store._decode(shot_row)
            if await _keyframe_inflight_for_shot(db, shot, owner):
                raise HTTPException(
                    409,
                    f"第 {shot.get('shot_no')} 镜正在生成关键帧，请稍后再试；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
            refs, truncated = await _resolve_keyframe_references(
                db, storyboard["project_id"], owner, shot, item)
            versions = item["versions"]
            est = pricing.money(unit * versions)
            quote_items.append({
                "shot_id": shot["id"],
                "shot_no": shot.get("shot_no"),
                "versions": versions,
                "extra_prompt": item["extra_prompt"],
                "reference_asset_ids": refs,
                "use_prev_keyframe": item["use_prev_keyframe"],
                "references_truncated": truncated,
                "unit": float(unit),
                "est": float(est),
            })
    total = pricing.money(unit * sum(item["versions"] for item in parsed))
    truncated_any = any(item["references_truncated"] for item in quote_items)
    meta = {
        "aspect": aspect,
        "keyframe_size": keyframe_size,
        "references_truncated": truncated_any,
    }
    totals = {"CNY": float(total), "USD": 0.0}
    payload = {
        "kind": "storyboard_keyframes",
        "project_id": storyboard["project_id"],
        "storyboard_id": storyboard_id,
        "episode_no": storyboard.get("episode_no"),
        "aspect": aspect,
        "keyframe_size": keyframe_size,
        "items": quote_items,
        "total": float(total),
        "currency": "CNY",
        "totals": totals,
        "meta": meta,
    }
    qid = str(uuid.uuid4())
    stamp, expires = _quote_stamp()
    async with store.connection(transaction=True) as db:
        await store._project(db, storyboard["project_id"], owner)
        await spend.check_quote_budget(db, total, now=stamp)
        await _insert_quote_row(
            db, qid, storyboard["project_id"], owner, payload, stamp, expires,
            total_max_cny=str(total))
    lines = [{
        "item_id": f"keyframe:{item['shot_id']}",
        "name": f"第 {item['shot_no']} 镜关键帧",
        "versions": item["versions"],
        "unit": item["unit"],
        "est": item["est"],
        "currency": "CNY",
        "shot_id": item["shot_id"],
        "shot_no": item["shot_no"],
        "reference_asset_ids": item["reference_asset_ids"],
        "extra_prompt": item["extra_prompt"],
        "use_prev_keyframe": item["use_prev_keyframe"],
        "references_truncated": item["references_truncated"],
    } for item in quote_items]
    return _public_quote(
        qid, expires, "storyboard_keyframes", lines, totals, meta,
        extra={"aspect": aspect, "keyframe_size": keyframe_size})


async def start_keyframes(storyboard_id: str, owner: str, quote_id: str) -> dict:
    async with store.connection(transaction=True) as db:
        sb_row = await store._one(
            db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?", (storyboard_id, owner))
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
        if not isinstance(payload, dict) or payload.get("kind") != "storyboard_keyframes":
            raise HTTPException(409, "报价用途不匹配")
        if row["status"] != "open":
            raise HTTPException(409, "报价只能确认一次，不能重复确认")
        stamp = store.utcnow()
        if store.parse_time(row["expires_at"]) <= store.parse_time(stamp):
            raise HTTPException(409, "报价已过期，请重新报价")
        if payload.get("storyboard_id") != storyboard_id:
            raise HTTPException(409, "报价与分镜不匹配")
        entries = []
        for item in payload.get("items") or []:
            if not isinstance(item, dict):
                raise HTTPException(409, "报价内容无效，请重新报价")
            shot_id = item.get("shot_id")
            shot_no = item.get("shot_no")
            shot_row = await store._one(
                db, """SELECT * FROM studio_shots WHERE id=? AND owner=?
                AND storyboard_id=? AND project_id=?""",
                (shot_id, owner, storyboard_id, storyboard["project_id"]))
            if shot_row is None:
                raise HTTPException(409, f"第 {shot_no} 镜已不存在，请重新报价")
            shot = storyboard_store._decode(shot_row)
            if await _keyframe_inflight_for_shot(db, shot, owner):
                raise HTTPException(
                    409,
                    f"第 {shot.get('shot_no')} 镜正在生成关键帧，请稍后再试；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
            refs = item.get("reference_asset_ids") or []
            if not isinstance(refs, list):
                raise HTTPException(409, "参考图已失效，请重新报价")
            for asset_id in refs:
                if not isinstance(asset_id, str) \
                        or await _image_asset_ok(db, asset_id, storyboard["project_id"], owner) is None:
                    raise HTTPException(409, "参考图已失效，请重新报价")
            versions = item.get("versions")
            if isinstance(versions, bool) or not isinstance(versions, int) \
                    or not 1 <= versions <= MAX_KEYFRAME_VERSIONS:
                raise HTTPException(409, "报价内容无效，请重新报价")
            unit = pricing.money(item.get("unit") or pricing.seedream_price())
            for _ in range(versions):
                entries.append({
                    "item_id": None,
                    "reserved_amount": unit,
                    "params": {
                        "purpose": "keyframe",
                        "shot_id": shot_id,
                        "storyboard_id": storyboard_id,
                        "aspect": storyboard.get("aspect") or project.get("aspect") or "16:9",
                        "reference_asset_ids": list(refs),
                        "extra_prompt": item.get("extra_prompt") or "",
                    },
                })
        if not entries:
            raise HTTPException(409, "报价内容无效，请重新报价")
        total = row.get("total_max_cny")
        if total is None:
            total = payload.get("total") or 0
        total = pricing.money(total)
        await spend.check_quote_budget(db, total, now=stamp)
        async with db.execute(
                "UPDATE studio_quotes SET status='confirmed',confirmed_at=? WHERE id=? AND status='open'",
                (stamp, quote_id)) as cursor:
            if cursor.rowcount != 1:
                raise HTTPException(409, "报价只能确认一次，不能重复确认")
        jobs = await casting_jobs.prepare_jobs(
            db, project, owner, kind="image", media_provider="seedream",
            quote_id=quote_id, entries=entries)
        for index, job in enumerate(jobs):
            entry = entries[index] if index < len(entries) else None
            shot_id = ((entry or {}).get("params") or {}).get("shot_id") \
                or (job.get("params") or {}).get("shot_id")
            if entry is None and len(jobs) != len(entries):
                shot_id = (job.get("params") or {}).get("shot_id")
            if not shot_id:
                continue
            await db.execute(
                """UPDATE studio_shots SET keyframe_job_id=?,updated_at=?
                   WHERE id=? AND storyboard_id=? AND project_id=? AND owner=?""",
                (job["id"], stamp, shot_id, storyboard_id, storyboard["project_id"], owner))
    casting_jobs.schedule_jobs(jobs)
    return await get_episode_storyboard(
        storyboard["project_id"], owner, storyboard.get("episode_no"))


async def select_keyframe(shot_id: str, owner: str, asset_id: str) -> dict:
    async with store.connection(transaction=True) as db:
        shot_row = await store._one(
            db, "SELECT * FROM studio_shots WHERE id=? AND owner=?", (shot_id, owner))
        if shot_row is None:
            raise HTTPException(404, "Not Found")
        shot = storyboard_store._decode(shot_row)
        await store._project(db, shot["project_id"], owner)
        asset = await store._one(
            db, "SELECT * FROM studio_assets WHERE id=? AND owner=? AND archived=0",
            (asset_id, owner))
        if asset is None or asset.get("project_id") != shot["project_id"] \
                or asset.get("kind") != "image" \
                or asset.get("role") != "keyframe" \
                or asset.get("item_id") != shot_id:
            raise HTTPException(404, "Not Found")
        stamp = store.utcnow()
        await db.execute(
            """UPDATE studio_shots SET keyframe_asset_id=?,
               status=CASE WHEN status='draft' THEN 'keyframe_ready' ELSE status END,
               updated_at=? WHERE id=? AND storyboard_id=? AND project_id=? AND owner=?""",
            (asset_id, stamp, shot_id, shot["storyboard_id"], shot["project_id"], owner))
        updated = await store._one(
            db, "SELECT * FROM studio_shots WHERE id=? AND owner=?", (shot_id, owner))
    return storyboard_store._decode(updated)


# ---------------------------------------------------------------------------
# 7. 按需看图质检报价 / 开始
# ---------------------------------------------------------------------------

async def quote_frame_qc(storyboard_id: str, owner: str, shot_ids) -> dict:
    storyboard = await storyboard_store.get_storyboard(storyboard_id, owner)
    project = await store.get_project(storyboard["project_id"], owner)
    ids = _normalize_shot_ids(shot_ids)
    if project.get("brain_provider") == "claude":
        options = await _provider_options_map(owner)
        option = options.get("claude")
        if option is None or not option.get("available"):
            reason = option.get("reason") if isinstance(option, dict) else None
            raise HTTPException(409, reason or "Claude BYOK 不可用")
        qc_provider = "claude"
        qc_model = option.get("model")
        if not isinstance(qc_model, str) or not qc_model:
            raise HTTPException(409, "Claude BYOK 模型不可用")
        pricing.brain_price(qc_model)
    else:
        qc_provider = "qwen"
        qc_model = get_settings().vision_model
        if not qc_model:
            raise HTTPException(409, "工作室视觉模型未配置")
        pricing.brain_price(qc_model)
    entries = []
    async with store.connection() as db:
        for shot_id in ids:
            shot_row = await store._one(
                db, """SELECT * FROM studio_shots WHERE id=? AND owner=?
                AND storyboard_id=? AND project_id=?""",
                (shot_id, owner, storyboard_id, storyboard["project_id"]))
            if shot_row is None:
                raise HTTPException(404, "Not Found")
            shot = storyboard_store._decode(shot_row)
            shot_no = shot.get("shot_no")
            keyframe_id = shot.get("keyframe_asset_id")
            if not keyframe_id:
                raise HTTPException(409, f"第 {shot_no} 镜还没有关键帧，请先生成或选择关键帧")
            asset = await store._one(
                db, """SELECT * FROM studio_assets WHERE id=? AND owner=? AND project_id=?
                AND archived=0 AND kind='image'""",
                (keyframe_id, owner, storyboard["project_id"]))
            if asset is None:
                raise HTTPException(409, f"第 {shot_no} 镜的关键帧已失效，请重新选择关键帧")
            if await _qc_inflight_for_shot(db, shot, keyframe_id, owner):
                raise HTTPException(
                    409,
                    f"第 {shot_no} 镜正在看图质检，请等待完成；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
            try:
                asset_path = storage.resolve_asset_path(asset)
            except HTTPException:
                raise HTTPException(
                    409, f"第 {shot_no} 镜的关键帧文件缺失，请重新选择关键帧") from None
            inputs = {
                "shot_id": shot["id"],
                "shot_no": shot_no,
                "shot_size": shot.get("shot_size") or "",
                "angle": shot.get("angle") or "",
                "action": shot.get("action") or "",
                "first_frame_prompt": shot.get("first_frame_prompt") or "",
                "video_prompt": shot.get("video_prompt") or "",
            }
            quote_item = brain_jobs._quote_item(
                qc_provider, qc_model, "frame_qc", inputs, images=[asset_path])
            entries.append({
                "shot_id": shot["id"],
                "shot_no": shot_no,
                "keyframe_asset_id": keyframe_id,
                "inputs": inputs,
                "quote_item": quote_item,
            })
    totals = brain_jobs._totals([entry["quote_item"] for entry in entries])
    meta = {"provider": qc_provider, "model": qc_model}
    payload = {
        "kind": "storyboard_frame_qc",
        "project_id": storyboard["project_id"],
        "storyboard_id": storyboard_id,
        "episode_no": storyboard.get("episode_no"),
        "provider": qc_provider,
        "model": qc_model,
        "items": entries,
        "totals": totals,
        "meta": meta,
    }
    qid = str(uuid.uuid4())
    stamp, expires = _quote_stamp()
    async with store.connection(transaction=True) as db:
        await store._project(db, storyboard["project_id"], owner)
        await spend.check_brain_budget(db, owner, totals, now=stamp)
        await _insert_quote_row(
            db, qid, storyboard["project_id"], owner, payload, stamp, expires,
            total_max_cny=str(pricing.money(totals.get("CNY", 0))))
    lines = []
    for entry in entries:
        quote_item = entry["quote_item"]
        amount = float(pricing.money(quote_item["amount"]))
        lines.append({
            "item_id": f"frame_qc:{entry['shot_id']}",
            "name": f"第 {entry['shot_no']} 镜看图质检",
            "versions": 1,
            "unit": amount,
            "est": amount,
            "currency": quote_item.get("currency") or "CNY",
            "shot_id": entry["shot_id"],
            "shot_no": entry["shot_no"],
            "provider": qc_provider,
            "model": qc_model,
        })
    return _public_quote(
        qid, expires, "storyboard_frame_qc", lines, totals, meta,
        extra={"provider": qc_provider, "model": qc_model})


async def start_frame_qc(storyboard_id: str, owner: str, quote_id: str) -> dict:
    async with store.connection(transaction=True) as db:
        sb_row = await store._one(
            db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?", (storyboard_id, owner))
        if sb_row is None:
            raise HTTPException(404, "Not Found")
        storyboard = storyboard_store._decode(sb_row)
        await store._project(db, storyboard["project_id"], owner)
        row = await store._one(
            db, "SELECT * FROM studio_quotes WHERE id=? AND project_id=? AND owner=?",
            (quote_id, storyboard["project_id"], owner))
        if row is None:
            raise HTTPException(404, "Not Found")
        payload = row.get("items")
        if not isinstance(payload, dict) or payload.get("kind") != "storyboard_frame_qc":
            raise HTTPException(409, "报价用途不匹配")
        if row["status"] != "open":
            raise HTTPException(409, "报价只能确认一次，不能重复确认")
        stamp = store.utcnow()
        if store.parse_time(row["expires_at"]) <= store.parse_time(stamp):
            raise HTTPException(409, "报价已过期，请重新报价")
        if payload.get("storyboard_id") != storyboard_id:
            raise HTTPException(409, "报价与分镜不匹配")
        entries = payload.get("items") or []
        if not isinstance(entries, list) or not entries:
            raise HTTPException(409, "报价内容无效，请重新报价")
        prepared = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise HTTPException(409, "报价内容无效，请重新报价")
            shot_id = entry.get("shot_id")
            keyframe_id = entry.get("keyframe_asset_id")
            quote_item = entry.get("quote_item")
            if not isinstance(quote_item, dict) or not isinstance(shot_id, str) \
                    or not isinstance(keyframe_id, str) or not keyframe_id:
                raise HTTPException(409, "报价内容无效，请重新报价")
            shot_row = await store._one(
                db, """SELECT * FROM studio_shots WHERE id=? AND owner=?
                AND storyboard_id=? AND project_id=?""",
                (shot_id, owner, storyboard_id, storyboard["project_id"]))
            if shot_row is None:
                raise HTTPException(409, "镜头已变化，请重新报价")
            shot = storyboard_store._decode(shot_row)
            if shot.get("keyframe_asset_id") != keyframe_id:
                raise HTTPException(409, f"第 {shot.get('shot_no')} 镜关键帧已变化，请重新报价")
            asset = await store._one(
                db, """SELECT * FROM studio_assets WHERE id=? AND owner=? AND project_id=?
                AND archived=0 AND kind='image'""",
                (keyframe_id, owner, storyboard["project_id"]))
            if asset is None:
                raise HTTPException(409, f"第 {shot.get('shot_no')} 镜关键帧已失效，请重新报价")
            if await _qc_inflight_for_shot(db, shot, keyframe_id, owner):
                raise HTTPException(
                    409,
                    f"第 {shot.get('shot_no')} 镜正在看图质检，请等待完成；或存在结果不确定的待核对任务，请先核对账单并释放后再操作")
            prepared.append((entry, shot_id, keyframe_id))
        quote_items = [entry[0]["quote_item"] for entry in prepared]
        totals = payload.get("totals") if isinstance(payload.get("totals"), dict) \
            else brain_jobs._totals(quote_items)
        await spend.check_brain_budget(db, owner, totals, now=stamp)
        async with db.execute(
                "UPDATE studio_quotes SET status='confirmed',confirmed_at=? WHERE id=? AND status='open'",
                (stamp, quote_id)) as cursor:
            if cursor.rowcount != 1:
                raise HTTPException(409, "报价只能确认一次，不能重复确认")
        jobs = []
        for entry, shot_id, keyframe_id in prepared:
            quote_item = entry["quote_item"]
            inputs = entry.get("inputs") if isinstance(entry.get("inputs"), dict) else {}
            job = await brain_jobs._insert_job(
                db, storyboard["project_id"], owner, quote_item, inputs, quote_id,
                quote_id=quote_id)
            params = {
                "inputs": inputs,
                "image_asset_ids": [keyframe_id],
                "keyframe_asset_id": keyframe_id,
                "shot_id": shot_id,
                "storyboard_id": storyboard_id,
            }
            await db.execute(
                "UPDATE studio_jobs SET params_json=?,input_chars=?,updated_at=? WHERE id=? AND owner=?",
                (store._json(params), quote_item.get("input_chars") or 0,
                 store.utcnow(), job["id"], owner))
            jobs.append(job)
    for job in jobs:
        brain_jobs._schedule(job["id"])
    return await get_episode_storyboard(
        storyboard["project_id"], owner, storyboard.get("episode_no"))


# ---------------------------------------------------------------------------
# 8. 视频批量报价 / 开始
# ---------------------------------------------------------------------------

async def quote_videos(storyboard_id: str, owner: str, *, shot_ids, provider=None,
                       resolution=None, audio=True) -> dict:
    storyboard = await storyboard_store.get_storyboard(storyboard_id, owner)
    project = await store.get_project(storyboard["project_id"], owner)
    ids = _normalize_shot_ids(shot_ids)
    if provider is None:
        provider = storyboard.get("video_model") or "wan"
    if provider not in ("wan", "seedance"):
        raise HTTPException(422, "视频模型必须为 wan 或 seedance")
    setup = _project_setup(project)
    if resolution is None:
        resolution = setup.get("resolution") or "480P"
    if not isinstance(resolution, str):
        raise HTTPException(422, "分辨率必须为 480P、720P 或 1080P")
    resolution = resolution.strip().upper()
    if resolution not in ("480P", "720P", "1080P"):
        raise HTTPException(422, "分辨率必须为 480P、720P 或 1080P")
    if not isinstance(audio, bool):
        raise HTTPException(422, "audio 必须为布尔值")
    items = []
    async with store.connection() as db:
        for shot_id in ids:
            shot_row = await store._one(
                db, """SELECT * FROM studio_shots WHERE id=? AND owner=?
                AND storyboard_id=? AND project_id=?""",
                (shot_id, owner, storyboard_id, storyboard["project_id"]))
            if shot_row is None:
                raise HTTPException(404, "Not Found")
            shot = storyboard_store._decode(shot_row)
            shot_no = shot.get("shot_no")
            keyframe_id = shot.get("keyframe_asset_id")
            if not keyframe_id:
                raise HTTPException(409, f"第 {shot_no} 镜还没有关键帧，请先生成或选择关键帧")
            asset = await store._one(
                db, """SELECT * FROM studio_assets WHERE id=? AND owner=? AND project_id=?
                AND archived=0 AND kind='image'""",
                (keyframe_id, owner, storyboard["project_id"]))
            if asset is None:
                raise HTTPException(409, f"第 {shot_no} 镜的关键帧已失效，请重新选择关键帧")
            await _ensure_no_inflight_video(db, shot, owner)
            duration = shot.get("gen_duration_s")
            minimum = 2 if provider == "wan" else 4
            if isinstance(duration, bool) or not isinstance(duration, int) \
                    or duration < minimum:
                raise HTTPException(
                    422, f"第 {shot_no} 镜生成时长不足，{provider} 至少需要 {minimum} 秒，请先调整时长")
            prompt = shot.get("video_prompt")
            if not isinstance(prompt, str) or not prompt.strip() \
                    or len(prompt) > MAX_VIDEO_PROMPT:
                raise HTTPException(
                    422, f"第 {shot_no} 镜视频提示词为空或超过 2000 字，请先修改")
            if provider == "wan":
                await asyncio.to_thread(storage.validate_wan_image, asset)
            quote_item = pricing.quote_item({
                "provider": provider,
                "resolution": resolution,
                "duration": duration,
                "prompt": prompt,
                "audio": audio,
                "first_frame_asset_id": keyframe_id,
            })
            quote_item["shot_id"] = shot["id"]
            quote_item["shot_no"] = shot_no
            items.append(quote_item)
    total_min = pricing.money(
        sum((pricing.money(item["est_min_cny"]) for item in items), Decimal(0)))
    total_max = pricing.money(
        sum((pricing.money(item["est_max_cny"]) for item in items), Decimal(0)))
    totals = {"CNY": float(total_max), "USD": 0.0}
    meta = {"provider": provider, "resolution": resolution, "audio": audio}
    payload = {
        "kind": "storyboard_videos",
        "project_id": storyboard["project_id"],
        "storyboard_id": storyboard_id,
        "episode_no": storyboard.get("episode_no"),
        "provider": provider,
        "resolution": resolution,
        "audio": audio,
        "items": items,
        "totals": totals,
        "meta": meta,
    }
    qid = str(uuid.uuid4())
    stamp, expires = _quote_stamp()
    async with store.connection(transaction=True) as db:
        await store._project(db, storyboard["project_id"], owner)
        await spend.check_quote_budget(db, total_max, now=stamp)
        await _insert_quote_row(
            db, qid, storyboard["project_id"], owner, payload, stamp, expires,
            total_min_cny=str(total_min), total_max_cny=str(total_max))
    lines = []
    for item in items:
        params = item["params"]
        est_max = float(pricing.money(item["est_max_cny"]))
        lines.append({
            "item_id": item.get("quote_item_id") or item.get("id"),
            "name": f"第 {item['shot_no']} 镜视频",
            "versions": 1,
            "unit": est_max,
            "est": est_max,
            "currency": "CNY",
            "shot_id": item["shot_id"],
            "shot_no": item["shot_no"],
            "provider": item["provider"],
            "model": item["model"],
            "resolution": params.get("resolution"),
            "duration": params.get("duration"),
            "audio": params.get("audio"),
            "est_min_cny": item["est_min_cny"],
            "est_max_cny": item["est_max_cny"],
        })
    return _public_quote(
        qid, expires, "storyboard_videos", lines, totals, meta,
        extra={"provider": provider, "resolution": resolution, "audio": audio})


async def start_videos(storyboard_id: str, owner: str, quote_id: str) -> dict:
    async with store.connection(transaction=True) as db:
        sb_row = await store._one(
            db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?", (storyboard_id, owner))
        if sb_row is None:
            raise HTTPException(404, "Not Found")
        storyboard = storyboard_store._decode(sb_row)
        await store._project(db, storyboard["project_id"], owner)
        row = await store._one(
            db, "SELECT * FROM studio_quotes WHERE id=? AND project_id=? AND owner=?",
            (quote_id, storyboard["project_id"], owner))
        if row is None:
            raise HTTPException(404, "Not Found")
        payload = row.get("items")
        if not isinstance(payload, dict) or payload.get("kind") != "storyboard_videos":
            raise HTTPException(409, "报价用途不匹配")
        if row["status"] != "open":
            raise HTTPException(409, "报价只能确认一次，不能重复确认")
        stamp = store.utcnow()
        if store.parse_time(row["expires_at"]) <= store.parse_time(stamp):
            raise HTTPException(409, "报价已过期，请重新报价")
        if payload.get("storyboard_id") != storyboard_id:
            raise HTTPException(409, "报价与分镜不匹配")
        items = payload.get("items") or []
        if not isinstance(items, list) or not items:
            raise HTTPException(409, "报价内容无效，请重新报价")
        prepared = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("params"), dict):
                raise HTTPException(409, "报价内容无效，请重新报价")
            params = item["params"]
            shot_id = item.get("shot_id")
            keyframe_id = params.get("first_frame_asset_id")
            if not isinstance(shot_id, str) or not isinstance(keyframe_id, str) or not keyframe_id:
                raise HTTPException(409, "报价内容无效，请重新报价")
            shot_row = await store._one(
                db, """SELECT * FROM studio_shots WHERE id=? AND owner=?
                AND storyboard_id=? AND project_id=?""",
                (shot_id, owner, storyboard_id, storyboard["project_id"]))
            if shot_row is None:
                raise HTTPException(409, "镜头已不存在，请重新报价")
            shot = storyboard_store._decode(shot_row)
            if shot.get("keyframe_asset_id") != keyframe_id:
                raise HTTPException(409, f"第 {shot.get('shot_no')} 镜关键帧已变化，请重新报价")
            asset = await store._one(
                db, """SELECT * FROM studio_assets WHERE id=? AND owner=? AND project_id=?
                AND archived=0 AND kind='image'""",
                (keyframe_id, owner, storyboard["project_id"]))
            if asset is None:
                raise HTTPException(409, f"第 {shot.get('shot_no')} 镜关键帧已失效，请重新报价")
            await _ensure_no_inflight_video(db, shot, owner)
            item_provider = params.get("provider") or payload.get("provider")
            if item_provider == "wan":
                await asyncio.to_thread(storage.validate_wan_image, asset)
            prepared.append((item, params))
        total_max = row.get("total_max_cny")
        if total_max is None:
            totals_payload = payload.get("totals")
            total_max = totals_payload.get("CNY") if isinstance(totals_payload, dict) else 0
        total_max = pricing.money(total_max or 0)
        day = await spend.check_reservation(db, total_max, now=stamp)
        async with db.execute(
                "UPDATE studio_quotes SET status='confirmed',confirmed_at=? WHERE id=? AND status='open'",
                (stamp, quote_id)) as cursor:
            if cursor.rowcount != 1:
                raise HTTPException(409, "报价只能确认一次，不能重复确认")
        for item, params in prepared:
            item_id = item.get("quote_item_id") or item.get("id")
            if not isinstance(item_id, str) or not item_id:
                raise HTTPException(409, "报价内容无效，请重新报价")
            job_id = str(uuid.uuid4())
            fingerprint = hashlib.sha256(
                store._json({"params": params, "quote_item_id": item_id}).encode()).hexdigest()
            try:
                await db.execute(
                    """INSERT INTO studio_jobs(id,project_id,owner,provider,model,params_json,fingerprint,
                       quote_id,quote_item_id,status,est_min_cny,est_max_cny,reserved_cny,created_at,
                       updated_at,confirmed_day)
                       VALUES(?,?,?,?,?,?,?,?,?,'queued',?,?,?,?,?,?)""",
                    (job_id, storyboard["project_id"], owner, params["provider"], params["model"],
                     store._json(params), fingerprint, quote_id, item_id,
                     str(pricing.money(item["est_min_cny"])),
                     str(pricing.money(item["est_max_cny"])),
                     str(pricing.money(item["est_max_cny"])), stamp, stamp, day))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "该报价镜头已经存在在途任务") from None
            async with db.execute(
                    """UPDATE studio_shots SET video_job_id=?,updated_at=?
                       WHERE id=? AND storyboard_id=? AND project_id=? AND owner=?""",
                    (job_id, stamp, item.get("shot_id"), storyboard_id,
                     storyboard["project_id"], owner)) as cursor:
                if cursor.rowcount != 1:
                    raise HTTPException(409, "镜头已变化，请重新报价")
        await db.execute(
            "UPDATE studio_projects SET updated_at=? WHERE id=? AND owner=?",
            (stamp, storyboard["project_id"], owner))
    return await get_episode_storyboard(
        storyboard["project_id"], owner, storyboard.get("episode_no"))


# ---------------------------------------------------------------------------
# 9. 批准分镜
# ---------------------------------------------------------------------------

async def approve_storyboard(storyboard_id: str, owner: str) -> dict:
    async with store.connection(transaction=True) as db:
        sb_row = await store._one(
            db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?", (storyboard_id, owner))
        if sb_row is None:
            raise HTTPException(404, "Not Found")
        storyboard = storyboard_store._decode(sb_row)
        await store._project(db, storyboard["project_id"], owner)
        shots = await store._many(
            db, "SELECT shot_no,video_asset_id FROM studio_shots WHERE storyboard_id=? AND owner=? ORDER BY shot_no,id",
            (storyboard_id, owner))
        if not shots:
            raise HTTPException(409, "分镜还没有镜头，不能批准")
        missing = [shot.get("shot_no") for shot in shots if not shot.get("video_asset_id")]
        if missing:
            raise HTTPException(
                409, "以下镜头还没有视频：" + "、".join(f"第 {no} 镜" for no in missing))
        await db.execute(
            "UPDATE studio_storyboards SET status='approved',updated_at=? WHERE id=? AND owner=?",
            (store.utcnow(), storyboard_id, owner))
    return await get_episode_storyboard(
        storyboard["project_id"], owner, storyboard.get("episode_no"))
