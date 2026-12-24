"""定妆出图（image）与声线试听（tts）任务的后台执行、预留与结算。

付费安全（继承 WO1/WO3a 规则）：
- 付费调用只发一次，绝不自动重试；超时、断连、5xx、2xx 但解析失败 → ``uncertain``
  （保留预留，只能由作者手动释放）；明确 4xx / 429 → ``rejected``（释放预留）；
  内容审核拒绝 → ``failed``（按 0 结算）。
- ``running`` / ``submitting`` 的任务在重启后转 ``uncertain``；``queued`` 由调度器补发，
  绝不重发（见 ``recovery.py``）。
- 参考图只在执行期合并一次：已选定版本（derived 说明）排第一，再跟显式参考图，
  重复的同一 asset id 只保留一次（保留 derived 那张）；合并后 > 4 张即预检失败。

块 B / 块 C 的函数一律延迟导入（在函数体内 import），并通过本模块的薄封装调用，
这样它们尚不存在时本模块仍可导入，测试里只需 monkeypatch 这些封装。
"""
from __future__ import annotations

import asyncio
from decimal import Decimal
import hashlib
import json
import os
import re
import uuid
import weakref

from . import pricing, spend, store
from utils.background_tasks import create_background_task


UNCERTAIN_MESSAGE = "请求可能已发出，正在等待作者核对或手动释放"
SHEET_SIZE = "2560x1440"
INFLIGHT_IMAGE_ENV = "CHLOE_STUDIO_MAX_INFLIGHT_IMAGE"
INFLIGHT_TTS_ENV = "CHLOE_STUDIO_MAX_INFLIGHT_TTS"
DEFAULT_INFLIGHT_IMAGE = 3
DEFAULT_INFLIGHT_TTS = 2

_ACTIVE: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_SEMAPHORES: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_LIMIT_WARNED: set[str] = set()

# 允许的定妆任务状态转换；uncertain 不是终态，保留预留等作者处理。
_ALLOWED_TRANSITIONS = {
    "queued": {"running", "cancelled", "rejected"},
    "submitting": {"uncertain", "rejected", "failed"},
    "submitted": {"uncertain"},
    "running": {"succeeded", "failed", "rejected", "uncertain"},
    "uncertain": {"released"},
}
_PERMITTED_FIELDS = {
    "status", "error_code", "error_message", "run_token", "result_asset_id", "usage_json",
    "reserved_amount", "reserved_cny", "actual_amount", "actual_cny",
    "finished_at", "updated_at", "needs_recheck", "next_poll_at",
}
_SETTLING = {"succeeded", "failed", "rejected", "released", "cancelled"}


class PreflightError(Exception):
    """付费请求发出之前的失败；一律按 rejected 释放预留。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# 块 B / 块 C 的薄封装（延迟导入，测试里 monkeypatch 这些名字）
# ---------------------------------------------------------------------------

async def _generate_sheet(prompt: str, *, size: str, reference_images: list):
    from .providers.image_seedream import generate_sheet
    return await generate_sheet(prompt, size=size, reference_images=reference_images)


async def _generate_keyframe(prompt: str, *, aspect: str, reference_images: list):
    from .providers.image_seedream import generate_keyframe
    return await generate_keyframe(prompt, aspect=aspect, reference_images=reference_images)


async def _synthesize_cosy(text: str, *, voice: str, rate: float, pitch: float):
    from .providers.tts_cosy import synthesize_cosy
    return await synthesize_cosy(text, voice=voice, rate=rate, pitch=pitch)


async def _synthesize_edge(text: str, *, voice: str, rate: str, pitch: str):
    from .providers.tts_edge import synthesize_edge
    return await synthesize_edge(text, voice=voice, rate=rate, pitch=pitch)


async def _synthesize_doubao(text: str, *, voice: str, rate: float, pitch: int, direction: str):
    from .providers.tts_doubao import synthesize_doubao
    return await synthesize_doubao(text, voice=voice, rate=rate, pitch=pitch, direction=direction)


def doubao_configured() -> bool:
    from .providers.tts_doubao import doubao_configured as _configured
    return _configured()


async def _process_voice(raw: bytes, *, input_format: str, fx, target_lufs: float):
    from .audio import process_voice
    return await process_voice(raw, input_format=input_format, fx=fx, target_lufs=target_lufs, true_peak=-1.5)


def _build_sheet_prompt(**kwargs) -> str:
    from .casting_prompts import build_sheet_prompt
    return build_sheet_prompt(**kwargs)


def _reference_note(kind: str, derived: bool) -> str:
    from .casting_prompts import reference_note
    return reference_note(kind, derived)


def fx_levels() -> dict:
    """``{"robot": ["A", ...], ...}``；不含滤镜字符串。"""
    from .audio import FX_PRESETS
    return {kind: sorted(levels) for kind, levels in FX_PRESETS.items()}


def valid_fx(fx) -> bool:
    if fx is None:
        return True
    from .audio import parse_fx
    try:
        parse_fx(fx)
    except (ValueError, TypeError):
        return False
    return True


def lookup_voice(engine: str, voice: str) -> dict | None:
    from .voices import lookup_voice as _lookup
    return _lookup(engine, voice)


def voice_catalog() -> list:
    """块 B 的音色目录；延迟导入，测试里 monkeypatch 本函数。"""
    from .voices import VOICE_CATALOG
    return VOICE_CATALOG


def style_inputs(**kwargs) -> dict:
    """块 C 的风格输入组装；延迟导入，测试里 monkeypatch 本函数。"""
    from .casting_prompts import style_inputs as _build
    return _build(**kwargs)


async def _save_image(project_id: str, data: bytes, metadata: dict) -> dict:
    from . import storage
    return await asyncio.to_thread(storage.save_image, project_id, data, metadata)


async def _save_audio(project_id: str, data: bytes) -> dict:
    from . import storage
    return await asyncio.to_thread(storage.save_audio, project_id, data)


async def _inspect_image(data: bytes) -> dict:
    from . import storage
    return await asyncio.to_thread(storage.inspect_image, data)


async def _discard_file(rel_path: str) -> None:
    from . import storage
    try:
        await asyncio.to_thread(storage.discard_file, rel_path)
    except Exception:
        pass


async def _reference_bytes(asset: dict) -> bytes:
    """读取参考图字节并把长边缩到 ≤1536，统一输出 PNG；全程在线程里做。"""
    from . import storage
    return await asyncio.to_thread(_reference_bytes_sync, storage.resolve_asset_path(asset))


def _reference_errors() -> tuple:
    """参考图查库 / 读取 / 解码可能抛出的异常；解码口径与 ``storage.inspect_image`` 一致。"""
    from fastapi import HTTPException
    from PIL import Image, UnidentifiedImageError
    return (HTTPException, UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError, Image.DecompressionBombWarning)


def _reference_bytes_sync(path: str) -> bytes:
    import io
    from PIL import Image
    with Image.open(path) as image:
        image.load()
        if max(image.size) > 1536:
            scale = 1536 / max(image.size)
            image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))))
        buffer = io.BytesIO()
        # 上游一律按 data:image/png 标注参考图，所以任何输入都输出 PNG 字节。
        image.convert("RGBA" if image.mode in {"RGBA", "LA", "P"} else "RGB").save(buffer, "PNG")
        return buffer.getvalue()


# ---------------------------------------------------------------------------
# 在途上限（每个 media_provider 一个 Semaphore）
# ---------------------------------------------------------------------------

def _limit(env: str, default: int) -> int:
    raw = os.getenv(env)
    if raw is None:
        return default
    if re.fullmatch(r"[0-9]+", raw):
        value = int(raw)
        if 1 <= value <= 10:
            return value
    if env not in _LIMIT_WARNED:
        print(f"[studio] {env} 无效，使用默认值")
        _LIMIT_WARNED.add(env)
    return default


def inflight_limit(media_provider: str) -> int:
    if media_provider == "seedream":
        return _limit(INFLIGHT_IMAGE_ENV, DEFAULT_INFLIGHT_IMAGE)
    return _limit(INFLIGHT_TTS_ENV, DEFAULT_INFLIGHT_TTS)


def _semaphore(media_provider: str):
    loop = asyncio.get_running_loop()
    table = _SEMAPHORES.setdefault(loop, {})
    if media_provider not in table:
        table[media_provider] = asyncio.Semaphore(inflight_limit(media_provider))
    return table[media_provider]


# ---------------------------------------------------------------------------
# 状态转换与结算
# ---------------------------------------------------------------------------

async def transition(db, job, expected_status, updates: dict, *, run_token=None) -> bool:
    expected = {expected_status} if isinstance(expected_status, str) else set(expected_status)
    if job["status"] not in expected or (run_token is not None and job.get("run_token") != run_token):
        return False
    if await store._one(db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
                        (job["project_id"], job["owner"])) is None:
        return False
    updates = dict(updates)
    if set(updates) - _PERMITTED_FIELDS:
        raise ValueError("未知定妆任务更新字段")
    target = updates.get("status", job["status"])
    if target != job["status"] and target not in _ALLOWED_TRANSITIONS.get(job["status"], set()):
        raise ValueError("不允许的定妆任务状态转换")
    if target in _SETTLING:
        reserved = pricing.money(job.get("reserved_amount") or 0)
        actual = reserved if target == "succeeded" else pricing.money(0)
        updates["actual_amount"] = str(pricing.money(actual))
        updates["actual_cny"] = str(pricing.money(actual))
        # 声线（edge-tts）预留为 0，成功也按 0 结算。
        updates["reserved_amount"] = "0"
        updates["reserved_cny"] = "0"
        updates.setdefault("finished_at", store.utcnow())
        if target != "succeeded":
            updates.setdefault("needs_recheck", 0)
            updates.setdefault("next_poll_at", None)
    if isinstance(updates.get("usage_json"), (dict, list)):
        updates["usage_json"] = store._json(updates["usage_json"])
    updates["updated_at"] = store.utcnow()
    assignments = ",".join(f"{key}=?" for key in updates)
    sql = f"UPDATE studio_jobs SET {assignments} WHERE id=? AND status=?"
    values = [*updates.values(), job["id"], job["status"]]
    if run_token is not None:
        sql += " AND run_token=?"
        values.append(run_token)
    async with db.execute(sql, values) as cursor:
        return cursor.rowcount == 1


# ---------------------------------------------------------------------------
# 建任务（预留）与派发
# ---------------------------------------------------------------------------

async def _synthetic_quote(db, project_id: str, owner: str, tag: str) -> str:
    qid, stamp = str(uuid.uuid4()), store.utcnow()
    await db.execute(
        """INSERT INTO studio_quotes(id,project_id,owner,items_json,total_min_cny,total_max_cny,
           params_hash,status,created_at,expires_at,confirmed_at) VALUES(?,?,?,'[]','0','0',?,'confirmed',?,?,?)""",
        (qid, project_id, owner, tag, stamp, stamp, stamp))
    return qid


async def prepare_jobs(db, project: dict, owner: str, *, kind: str, media_provider: str | None,
                       quote_id: str | None, entries: list[dict]) -> list[dict]:
    """在调用方已开启的写事务里为每一张图 / 每个声线变体建一条任务并预留。

    ``entries`` 形如 ``[{"item_id":..., "media_provider":..., "params": {...}, "reserved_amount": Decimal}]``；
    ``entry["media_provider"]`` 优先于调用级的 ``media_provider``；``quote_id`` 为空时自动建一张
    合成报价以满足外键与唯一约束。这里不新开事务、不派发，提交与排程由调用方决定
    （``create_jobs`` 或需要「确认报价 + 建任务」同事务的调用方）。
    """
    if kind not in store.CASTING_JOB_KINDS:
        raise ValueError("未知的定妆任务类型")
    if not entries:
        return []
    stamp = store.utcnow()
    jobs = []
    await store._project(db, project["id"], owner)
    total = sum((pricing.money(entry.get("reserved_amount") or 0) for entry in entries), Decimal(0))
    await spend.check_reservation(db, total, now=stamp)
    qid = quote_id or await _synthetic_quote(db, project["id"], owner, f"casting-{kind}")
    for entry in entries:
        job_id = str(uuid.uuid4())
        amount = str(pricing.money(entry.get("reserved_amount") or 0))
        provider = entry.get("media_provider") or media_provider
        fields = {
            "id": job_id, "project_id": project["id"], "owner": owner, "kind": kind,
            "provider": "wan", "media_provider": provider,
            "item_id": entry.get("item_id"), "model": provider or "media",
            "params_json": store._json(entry.get("params") or {}),
            "fingerprint": hashlib.sha256(job_id.encode()).hexdigest(),
            "quote_id": qid, "quote_item_id": job_id, "status": "queued",
            "currency": "CNY", "reserved_amount": amount, "reserved_cny": amount,
            "est_min_cny": amount, "est_max_cny": amount,
            "created_at": stamp, "updated_at": stamp,
            "confirmed_day": spend.shanghai_day(stamp),
        }
        columns = ",".join(fields)
        await db.execute(f"INSERT INTO studio_jobs({columns}) VALUES({','.join('?' for _ in fields)})",
                         tuple(fields.values()))
        jobs.append(await store._get_job(db, job_id, owner))
    return jobs


def schedule_jobs(jobs: list[dict]) -> None:
    """把已建好的任务逐个排程；必须在写事务提交之后调用。"""
    for job in jobs:
        _schedule(job["id"])


async def create_jobs(project: dict, owner: str, *, kind: str, media_provider: str | None,
                      quote_id: str | None, entries: list[dict]) -> list[dict]:
    """一个写事务里建任务并预留，提交之后再派发；签名与外部行为保持不变。"""
    if kind not in store.CASTING_JOB_KINDS:
        raise ValueError("未知的定妆任务类型")
    if not entries:
        return []
    async with store.connection(transaction=True) as db:
        jobs = await prepare_jobs(db, project, owner, kind=kind, media_provider=media_provider,
                                  quote_id=quote_id, entries=entries)
    schedule_jobs(jobs)
    return jobs


def _schedule(job_id: str) -> None:
    loop = asyncio.get_running_loop()
    active = _ACTIVE.setdefault(loop, {})
    if job_id in active:
        return
    task = create_background_task(execute(job_id), label=f"studio-casting-{job_id}")
    active[job_id] = task
    task.add_done_callback(lambda done: active.pop(job_id, None))


async def dispatch_queued() -> list[str]:
    """调度器 tick 补发遗留的 queued 定妆任务；只排程，不在这里发请求。"""
    async with store.connection() as db:
        rows = await store._many(db, """SELECT id FROM studio_jobs
            WHERE kind IN ('image','tts') AND status='queued' ORDER BY created_at,id""")
    for row in rows:
        _schedule(row["id"])
    return [row["id"] for row in rows]


# ---------------------------------------------------------------------------
# 执行
# ---------------------------------------------------------------------------

async def execute(job_id: str) -> bool:
    """执行一条 queued 的定妆任务；可被测试直接 await。"""
    job = await store.get_job(job_id)
    if job is None or job.get("kind") not in store.CASTING_JOB_KINDS or job["status"] != "queued":
        return False
    async with _semaphore(job.get("media_provider")):
        token = uuid.uuid4().hex
        # cas_job 自带 queued 条件，不再多余地预读一次。
        if not await store.cas_job(job_id, "queued", {"status": "running", "run_token": token}):
            return False
        try:
            # 置为 running 之后的任何异常都必须把任务结算掉，不能停在 running。
            job = await store.get_job(job_id)
            if job is None:
                return await _fail(job_id, token, "uncertain", "job_missing", UNCERTAIN_MESSAGE)
            if job["kind"] == "image":
                return await _run_image(job, token)
            return await _run_tts(job, token)
        except asyncio.CancelledError:
            await asyncio.shield(_fail(job_id, token, "uncertain", "submission_interrupted", UNCERTAIN_MESSAGE))
            raise
        except BaseException as exc:  # noqa: BLE001 - 任何未归类异常都按不确定保留预留
            status, code, message = _classify(exc)
            return await _fail(job_id, token, status, code, message)


def _classify(exc: BaseException) -> tuple[str, str, str]:
    from .providers.media_errors import MediaCallError
    if isinstance(exc, MediaCallError):
        return exc.status, exc.code, exc.message
    if isinstance(exc, PreflightError):
        return "rejected", exc.code, exc.message
    return "uncertain", "media_error", UNCERTAIN_MESSAGE


async def _fail(job_id: str, token: str, status: str, code: str, message: str) -> bool:
    """把 running 的任务结算到 status / code；只按 job_id 定位，读不到行也能结算。"""
    updates = {"error_code": code, "error_message": message}
    if status == "uncertain":
        updates["needs_recheck"] = 1
    return await store.cas_job(job_id, "running", {"status": status, **updates}, run_token=token)


async def _run_image(job: dict, token: str) -> bool:
    params = job.get("params") or {}
    if params.get("purpose") == "keyframe":
        return await _run_keyframe_image(job, token)
    item_id = params.get("item_id")
    if not item_id:
        raise PreflightError("missing_item", "定妆任务缺少条目")
    async with store.connection() as db:
        item = await store._one(db, "SELECT * FROM studio_items WHERE id=? AND owner=?", (item_id, job["owner"]))
        if item is None:
            raise PreflightError("item_unavailable", "定妆条目不存在")
        bible = await store._one(db, "SELECT * FROM studio_bible WHERE id=? AND project_id=? AND owner=?",
                                 (item["bible_id"], job["project_id"], job["owner"]))
        project = await store._one(db, "SELECT * FROM studio_projects WHERE id=? AND owner=?",
                                   (job["project_id"], job["owner"]))
    if project is None:
        raise PreflightError("project_unavailable", "项目不存在")
    spec = item.get("spec_json") or {}
    if isinstance(spec, str):
        spec = json.loads(spec or "{}")
    style = project.get("style_json") or {}
    if isinstance(style, str):
        style = json.loads(style or "{}")
    reference_ids, notes = await _reference_plan(job, item, params)
    images = []
    for asset_id in reference_ids:
        try:
            asset = await store.get_asset(asset_id, job["owner"])
        except _reference_errors() as exc:
            # 已归档、不存在或项目不可用的资产一律在付费请求之前判为预检失败。
            raise PreflightError("reference_unavailable", "参考图不可用") from exc
        if asset["project_id"] != job["project_id"] or asset["kind"] != "image":
            raise PreflightError("reference_unavailable", "参考图不可用")
        try:
            images.append(await _reference_bytes(asset))
        except _reference_errors() as exc:
            raise PreflightError("reference_unreadable", "参考图文件缺失或无法解码") from exc
    prompt = _build_sheet_prompt(
        kind=item["kind"], name=item["name"],
        appearance=(bible or {}).get("appearance") or "",
        description=(bible or {}).get("description") or "",
        locked_features=spec.get("locked_features") or "",
        look=spec.get("look"),
        style=style, extra_prompt=params.get("extra_prompt") or "",
        reference_notes=notes,
    )
    result = await _generate_sheet(prompt, size=SHEET_SIZE, reference_images=images)
    meta = {"prompt": prompt, "reference_asset_ids": reference_ids, "size": SHEET_SIZE,
            "provider": job.get("media_provider"), "model": getattr(result, "model", None)}
    asset = await _commit_image(job, result.png, meta)
    await store.cas_job(job["id"], "running", {"status": "succeeded", "result_asset_id": asset["id"]},
                        run_token=token)
    return True


_KEYFRAME_SIZES = {"16:9": "2560x1440", "9:16": "1440x2560"}
_KEYFRAME_KIND_LABELS = {"character": "人物", "location": "场景", "prop": "道具"}


def _build_keyframe_prompt(*, shot: dict, items: list[tuple[dict, dict]], style: dict,
                           extra_prompt: str, reference_ids: list[str], aspect: str) -> str:
    lines = ["单幅电影首帧画面（关键帧）：只呈现一个连续镜头，不拼三视图、不分格，画面内不出现任何文字、标签或水印。"]
    lines.append(f"画幅：{aspect}")
    shot_size = shot.get("shot_size") or ""
    angle = shot.get("angle") or ""
    camera = shot.get("camera") or ""
    if shot_size:
        lines.append(f"景别：{shot_size}")
    if angle:
        lines.append(f"角度：{angle}")
    if camera:
        lines.append(f"机位：{camera}")
    action = shot.get("action") or ""
    if action:
        lines.append(f"动作：{action}")
    first_frame_prompt = shot.get("first_frame_prompt") or ""
    if first_frame_prompt:
        lines.append(f"首帧构图：{first_frame_prompt}")
    if items:
        lines.append("本镜关联条目的定妆设定：")
        for item, bible in items:
            name = (bible or {}).get("name") or item.get("name") or ""
            kind = (bible or {}).get("kind") or item.get("kind") or ""
            label = _KEYFRAME_KIND_LABELS.get(kind, "条目")
            spec = item.get("spec_json") or {}
            if isinstance(spec, str):
                try:
                    spec = json.loads(spec or "{}")
                except (TypeError, ValueError):
                    spec = {}
            if not isinstance(spec, dict):
                spec = {}
            parts = [f"{label}「{name}」"]
            appearance = (bible or {}).get("appearance") or ""
            description = (bible or {}).get("description") or ""
            locked = spec.get("locked_features") or ""
            if appearance:
                parts.append(f"外形：{appearance}")
            if description:
                parts.append(f"说明：{description}")
            if locked:
                parts.append(f"锁定特征（必须保持）：{locked}")
            lines.append("- " + "；".join(parts))
    if isinstance(style, dict) and style:
        style_parts = []
        for key, label in (("name", "风格名称"), ("visual_style", "视觉风格"),
                           ("palette", "色彩"), ("lighting", "光线"),
                           ("camera", "运镜"), ("realism", "写实度")):
            value = style.get(key)
            if isinstance(value, str) and value.strip():
                style_parts.append(f"{label}：{value.strip()}")
        if style_parts:
            lines.append("风格：" + "；".join(style_parts))
    if reference_ids:
        lines.append(f"参考图（共 {len(reference_ids)} 张，按顺序逐张取用）：")
        for index in range(1, len(reference_ids) + 1):
            lines.append(f"{index}. 只参考对应人物、场景或道具的身份、外形与锁定特征，"
                         "不照搬姿势、构图、背景、文字或水印。")
    if extra_prompt:
        lines.append(f"补充要求：{extra_prompt}")
    lines.append("人物视线落在对手、关键物件或出口上，不直视镜头；保持空间、光线与材质一致；画面无文字、无水印。")
    return "\n".join(lines)


async def _run_keyframe_image(job: dict, token: str) -> bool:
    params = job.get("params") or {}
    shot_id = params.get("shot_id")
    storyboard_id = params.get("storyboard_id")
    if not isinstance(shot_id, str) or not shot_id or not isinstance(storyboard_id, str) or not storyboard_id:
        raise PreflightError("missing_shot", "关键帧任务缺少镜头或分镜")
    async with store.connection() as db:
        shot = await store._one(db, "SELECT * FROM studio_shots WHERE id=? AND owner=?",
                                (shot_id, job["owner"]))
        storyboard = await store._one(db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?",
                                      (storyboard_id, job["owner"]))
        project = await store._one(db, "SELECT * FROM studio_projects WHERE id=? AND owner=? AND archived=0",
                                   (job["project_id"], job["owner"]))
        if shot is None or shot.get("project_id") != job["project_id"] \
                or shot.get("storyboard_id") != storyboard_id:
            raise PreflightError("shot_unavailable", "镜头不存在或不属于该项目")
        if storyboard is None or storyboard.get("project_id") != job["project_id"] \
                or storyboard.get("owner") != job["owner"]:
            raise PreflightError("storyboard_unavailable", "分镜不存在或不属于该项目")
        if project is None:
            raise PreflightError("project_unavailable", "项目不存在或已归档")
        aspect = params.get("aspect") or storyboard.get("aspect") or project.get("aspect") or "16:9"
        if aspect not in _KEYFRAME_SIZES:
            raise PreflightError("invalid_aspect", "画幅仅支持 16:9 或 9:16")
        raw_reference_ids = params.get("reference_asset_ids") or []
        if not isinstance(raw_reference_ids, (list, tuple)) or any(
                not isinstance(asset_id, str) or not asset_id for asset_id in raw_reference_ids):
            raise PreflightError("invalid_references", "参考图列表无效")
        reference_ids = list(dict.fromkeys(raw_reference_ids))
        if len(reference_ids) > 4:
            raise PreflightError("too_many_references", "参考图最多 4 张")
        raw_asset_ids = shot.get("asset_ids_json") or "[]"
        if isinstance(raw_asset_ids, str):
            try:
                raw_asset_ids = json.loads(raw_asset_ids or "[]")
            except (TypeError, ValueError):
                raw_asset_ids = []
        asset_ids = raw_asset_ids if isinstance(raw_asset_ids, list) else []
        items = []
        for item_id in asset_ids:
            if not isinstance(item_id, str) or not item_id:
                continue
            item = await store._one(
                db, "SELECT * FROM studio_items WHERE id=? AND owner=? AND project_id=?",
                (item_id, job["owner"], job["project_id"]))
            if item is None:
                continue
            bible = await store._one(
                db, "SELECT * FROM studio_bible WHERE id=? AND owner=? AND project_id=?",
                (item["bible_id"], job["owner"], job["project_id"]))
            items.append((item, bible or {}))
        shot_row = dict(shot)
        style = project.get("style_json") or {}
    style_parsed = {}
    if isinstance(style, str):
        try:
            style_parsed = json.loads(style or "{}")
        except (TypeError, ValueError):
            style_parsed = {}
    elif isinstance(style, dict):
        style_parsed = style
    if not isinstance(style_parsed, dict):
        style_parsed = {}
    images = []
    for asset_id in reference_ids:
        try:
            asset = await store.get_asset(asset_id, job["owner"])
        except _reference_errors() as exc:
            raise PreflightError("reference_unavailable", "参考图不可用") from exc
        if asset["project_id"] != job["project_id"] or asset["kind"] != "image":
            raise PreflightError("reference_unavailable", "参考图不可用")
        try:
            images.append(await _reference_bytes(asset))
        except _reference_errors() as exc:
            raise PreflightError("reference_unreadable", "参考图文件缺失或无法解码") from exc
    prompt = _build_keyframe_prompt(
        shot=shot_row, items=items, style=style_parsed,
        extra_prompt=params.get("extra_prompt") or "",
        reference_ids=reference_ids, aspect=aspect,
    )
    result = await _generate_keyframe(prompt, aspect=aspect, reference_images=images)
    metadata = await _inspect_image(result.png)
    meta = {
        "shot_id": shot_id,
        "storyboard_id": storyboard_id,
        "prompt": prompt,
        "reference_asset_ids": reference_ids,
        "size": _KEYFRAME_SIZES[aspect],
        "aspect": aspect,
        "provider": job.get("media_provider"),
        "model": getattr(result, "model", None),
    }
    await _commit_keyframe(job, result, meta, metadata, shot_id, storyboard_id, token)
    return True


async def _commit_keyframe(job: dict, result, meta: dict, metadata: dict, shot_id: str,
                           storyboard_id: str, token: str) -> dict:
    saved = None
    async with store.connection() as db:
        await db.execute("BEGIN IMMEDIATE")
        committed = False
        try:
            active = await store._one(
                db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
                (job["project_id"], job["owner"]))
            if active is None:
                raise PreflightError("project_unavailable", "项目不存在或已归档")
            current_job = await store._get_job(db, job["id"], job["owner"])
            if current_job is None or current_job.get("status") != "running" \
                    or current_job.get("run_token") != token:
                raise PreflightError("job_unavailable", "关键帧任务已不在运行中")
            maximum = await store._one(db, """SELECT MAX(version_no) AS value FROM studio_assets
                WHERE owner=? AND item_id=? AND role=?""", (job["owner"], shot_id, "keyframe"))
            version_no = int((maximum or {}).get("value") or 0) + 1
            saved = await _save_image(job["project_id"], result.png, metadata)
            asset = await store._create_asset(db, job["owner"], job["project_id"], {
                **saved, "kind": "image", "source": "generated", "item_id": shot_id,
                "version_no": version_no, "role": "keyframe", "meta": meta,
                "width": metadata["width"], "height": metadata["height"],
            })
            changed = await transition(db, current_job, "running", {
                "status": "succeeded", "result_asset_id": asset["id"]}, run_token=token)
            if not changed:
                raise PreflightError("job_unavailable", "关键帧任务状态已变更")
            stamp = store.utcnow()
            await db.execute(
                """UPDATE studio_shots SET keyframe_asset_id=?,
                   status=CASE WHEN status='draft' THEN 'keyframe_ready' ELSE status END,
                   updated_at=? WHERE id=? AND storyboard_id=? AND project_id=? AND owner=?""",
                (asset["id"], stamp, shot_id, storyboard_id, job["project_id"], job["owner"]))
            await db.commit()
            committed = True
            return asset
        except BaseException:
            if not committed:
                await db.rollback()
                if saved is not None and saved.get("rel_path") \
                        and not await _asset_path_referenced(saved["rel_path"]):
                    await _discard_file(saved["rel_path"])
            raise


async def _reference_plan(job: dict, item: dict, params: dict) -> tuple[list[str], list[str]]:
    """执行期唯一一次合并：已选定版本（derived）排第一，再跟显式参考图并去重。"""
    reference_ids: list[str] = []
    derived: list[bool] = []
    if params.get("derive_from_approved"):
        approved = item.get("approved_asset_id")
        if not approved:
            raise PreflightError("missing_approved", "条目缺少已选定版本，无法派生参考图")
        reference_ids.append(approved)
        derived.append(True)
    for asset_id in params.get("reference_asset_ids") or []:
        # 报价里可能已经含 approved；同一 asset id 只保留第一次出现的那张。
        if asset_id in reference_ids:
            continue
        reference_ids.append(asset_id)
        derived.append(False)
    if len(reference_ids) > 4:
        raise PreflightError("too_many_references", "参考图最多 4 张")
    notes = [_reference_note(item["kind"], flag) for flag in derived]
    return reference_ids, notes


async def _run_tts(job: dict, token: str) -> bool:
    params = job.get("params") or {}
    if params.get("purpose") == "dubbing":
        return await _run_dubbing_tts(job, token)
    spec = params.get("spec") or {}
    text = params.get("text") or ""
    if not spec or not text:
        raise PreflightError("missing_spec", "试听任务缺少声线方案或台词")
    engine = spec.get("engine")
    try:
        if engine == "cosyvoice":
            raw = await _synthesize_cosy(text, voice=spec["voice"], rate=float(spec["rate"]),
                                         pitch=float(spec["pitch"]))
        elif engine == "doubao":
            raw = await _synthesize_doubao(text, voice=spec["voice"], rate=float(spec["rate"]),
                                           pitch=int(spec["pitch"]), direction=spec.get("direction") or "")
        elif engine == "edge-tts":
            raw = await _synthesize_edge(text, voice=spec["voice"], rate=spec["rate"], pitch=spec["pitch"])
        else:
            raise PreflightError("unknown_engine", "未知的配音引擎")
    except (TypeError, ValueError) as exc:
        # 参数校验 / 请求体构造失败都在发 POST 之前，按 rejected 释放预留。
        raise PreflightError("invalid_parameters", str(exc) or "试听参数无效") from exc
    target_lufs = -16.0 if spec.get("role") == "dialogue" else -18.0
    processed = await _process_voice(raw.audio, input_format=raw.audio_format, fx=spec.get("fx"),
                                     target_lufs=target_lufs)
    meta = {"spec": spec, "text": text, "duration_s": processed.duration_s,
            "measured_lufs": processed.measured_lufs, "sample_rate": processed.sample_rate}
    asset = await _commit_audio(job, processed.wav, meta)
    await store.cas_job(job["id"], "running", {"status": "succeeded", "result_asset_id": asset["id"]},
                        run_token=token)
    return True


async def _run_dubbing_tts(job: dict, token: str) -> bool:
    """可选角色配音：合成后以 role='dub' 版本化入库，同台词旧版本取消选中。"""
    params = job.get("params") or {}
    if not isinstance(params, dict):
        raise PreflightError("invalid_params", "配音任务参数无效")
    shot_id = params.get("shot_id")
    storyboard_id = params.get("storyboard_id")
    spec = params.get("spec") or {}
    text = params.get("text") or ""
    if not isinstance(shot_id, str) or not shot_id.strip() \
            or not isinstance(storyboard_id, str) or not storyboard_id.strip():
        raise PreflightError("missing_shot", "配音任务缺少镜头或分镜")
    if not isinstance(spec, dict) or not spec:
        raise PreflightError("missing_spec", "配音任务缺少声线方案")
    if not isinstance(text, str) or not text.strip():
        raise PreflightError("missing_text", "配音任务缺少台词")
    raw_line_index = params.get("line_index", 0)
    if isinstance(raw_line_index, bool):
        raise PreflightError("invalid_line_index", "配音台词序号无效")
    if isinstance(raw_line_index, int):
        line_index = raw_line_index
    elif isinstance(raw_line_index, str) and re.fullmatch(r"[0-9]+", raw_line_index.strip()):
        line_index = int(raw_line_index.strip())
    else:
        raise PreflightError("invalid_line_index", "配音台词序号无效")
    if line_index < 0:
        raise PreflightError("invalid_line_index", "配音台词序号无效")

    async with store.connection() as db:
        project = await store._one(
            db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
            (job["project_id"], job["owner"]))
        shot = await store._one(
            db, "SELECT id FROM studio_shots WHERE id=? AND storyboard_id=? AND owner=? AND project_id=?",
            (shot_id, storyboard_id, job["owner"], job["project_id"]))
    if project is None:
        raise PreflightError("project_unavailable", "项目不存在或已归档")
    if shot is None:
        raise PreflightError("shot_unavailable", "镜头不存在或不属于该项目")

    engine = spec.get("engine")
    try:
        if engine == "cosyvoice":
            raw = await _synthesize_cosy(text, voice=spec["voice"], rate=float(spec["rate"]),
                                         pitch=float(spec["pitch"]))
        elif engine == "doubao":
            raw = await _synthesize_doubao(text, voice=spec["voice"], rate=float(spec["rate"]),
                                           pitch=int(spec["pitch"]), direction=spec.get("direction") or "")
        elif engine == "edge-tts":
            raw = await _synthesize_edge(text, voice=spec["voice"], rate=spec["rate"], pitch=spec["pitch"])
        else:
            raise PreflightError("unknown_engine", "未知的配音引擎")
    except PreflightError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise PreflightError("invalid_parameters", str(exc) or "配音参数无效") from exc
    target_lufs = -16.0 if spec.get("role", "dialogue") == "dialogue" else -18.0
    processed = await _process_voice(raw.audio, input_format=raw.audio_format, fx=spec.get("fx"),
                                     target_lufs=target_lufs)
    meta = {
        "shot_id": shot_id, "storyboard_id": storyboard_id, "line_index": line_index,
        "speaker": params.get("speaker") or "",
        "speaker_item_id": params.get("speaker_item_id"),
        "role": spec.get("role") or "dialogue", "text": text, "spec": spec,
        "duration_s": processed.duration_s, "measured_lufs": processed.measured_lufs,
        "sample_rate": processed.sample_rate, "mime_type": "audio/wav", "selected": True,
    }
    saved = None
    async with store.connection() as db:
        await db.execute("BEGIN IMMEDIATE")
        committed = False
        try:
            active = await store._one(
                db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
                (job["project_id"], job["owner"]))
            if active is None:
                raise PreflightError("project_unavailable", "项目不存在或已归档")
            current_job = await store._get_job(db, job["id"], job["owner"])
            if current_job is None or current_job.get("status") != "running" \
                    or current_job.get("run_token") != token:
                raise PreflightError("job_unavailable", "配音任务已不在运行中")
            maximum = await store._one(db, """SELECT MAX(version_no) AS value FROM studio_assets
                WHERE owner=? AND item_id=? AND role=?""", (job["owner"], shot_id, "dub"))
            version_no = int((maximum or {}).get("value") or 0) + 1
            saved = await _save_audio(job["project_id"], processed.wav)
            asset = await store._create_asset(db, job["owner"], job["project_id"], {
                **saved, "kind": "audio", "source": "generated", "item_id": shot_id,
                "version_no": version_no, "role": "dub", "duration_s": processed.duration_s,
                "has_audio": 1, "meta": meta,
            })
            old_rows = await store._many(db, """SELECT id, meta_json FROM studio_assets
                WHERE owner=? AND project_id=? AND item_id=? AND role='dub' AND id<>?""",
                (job["owner"], job["project_id"], shot_id, asset["id"]))
            for row in old_rows:
                raw_meta = row.get("meta_json")
                if not isinstance(raw_meta, str):
                    continue
                try:
                    old_meta = json.loads(raw_meta or "{}")
                except (TypeError, ValueError):
                    continue
                if not isinstance(old_meta, dict):
                    continue
                if old_meta.get("line_index") != line_index:
                    continue
                if old_meta.get("selected") is False:
                    continue
                old_meta["selected"] = False
                await db.execute(
                    "UPDATE studio_assets SET meta_json=? WHERE id=? AND owner=?",
                    (store._json(old_meta), row["id"], job["owner"]))
            changed = await transition(db, current_job, "running", {
                "status": "succeeded", "result_asset_id": asset["id"]}, run_token=token)
            if not changed:
                raise PreflightError("job_unavailable", "配音任务状态已变更")
            await db.commit()
            committed = True
            return True
        except BaseException:
            if not committed:
                await db.rollback()
                if saved is not None and saved.get("rel_path") \
                        and not await _asset_path_referenced(saved["rel_path"]):
                    await _discard_file(saved["rel_path"])
            raise


async def _commit_image(job: dict, data: bytes, meta: dict) -> dict:
    metadata = await _inspect_image(data)
    return await _commit_asset(job, data, meta, kind="image", role="sheet", metadata=metadata,
                               save=_save_image)


async def _commit_audio(job: dict, data: bytes, meta: dict) -> dict:
    metadata = {"duration_s": meta.get("duration_s"), "has_audio": 1}
    return await _commit_asset(job, data, meta, kind="audio", role="audition", metadata=metadata,
                               save=lambda project_id, payload, _m: _save_audio(project_id, payload))


async def _commit_asset(job: dict, data: bytes, meta: dict, *, kind: str, role: str, metadata: dict, save,
                        item_id: str | None = None) -> dict:
    target_item_id = job["item_id"] if item_id is None else item_id
    saved = None
    async with store.connection() as db:
        await db.execute("BEGIN IMMEDIATE")
        committed = False
        try:
            maximum = await store._one(db, """SELECT MAX(version_no) AS value FROM studio_assets
                WHERE owner=? AND item_id=? AND role=?""", (job["owner"], target_item_id, role))
            version_no = int((maximum or {}).get("value") or 0) + 1
            saved = await save(job["project_id"], data, metadata)
            asset = await store._create_asset(db, job["owner"], job["project_id"], {
                **saved, "kind": kind, "source": "generated", "item_id": target_item_id,
                "version_no": version_no, "role": role, "meta": meta,
                **({"width": metadata["width"], "height": metadata["height"]} if kind == "image" else {}),
                **({"duration_s": metadata.get("duration_s"), "has_audio": 1} if kind == "audio" else {}),
            })
            await db.commit()
            committed = True
        except BaseException:
            if not committed:
                await db.rollback()
                # 回滚后再查：同一文件可能仍被别的资产引用（例如逐字节一致的 edge-tts 输出）。
                if saved is not None and saved.get("rel_path") and not await _asset_path_referenced(saved["rel_path"]):
                    await _discard_file(saved["rel_path"])
            raise
        return asset


async def _asset_path_referenced(rel_path: str) -> bool:
    """是否有别的资产仍在引用这个文件；必须在回滚之后用新连接查（否则会查到自己）。"""
    try:
        async with store.connection() as db:
            row = await store._one(db, "SELECT id FROM studio_assets WHERE rel_path=? LIMIT 1", (rel_path,))
    except Exception:  # 查不出来就按仍有引用处理，宁可留下文件也不误删
        return True
    return row is not None


def price_for(media_provider: str, *, chars: int = 0) -> Decimal:
    """一条任务的预留/结算金额。"""
    if media_provider == "seedream":
        return pricing.seedream_price()
    if media_provider == "cosyvoice":
        return pricing.money(pricing.estimate_speech(chars, "cosyvoice")["amount"])
    if media_provider == "doubao":
        return pricing.money(pricing.estimate_speech(chars, "doubao")["amount"])
    return pricing.money(0)
