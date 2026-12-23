"""分镜任务后台编排：整集拆镜、交叉审核与单镜重拆的占位安全、执行与落盘。

拆镜任务先以 kind='sb_shot' 占位，审核任务先以 kind='sb_review' 占位；
只有拆镜成功并落盘之后，审核占位才会在事务内 CAS 激活为 kind='brain' 的
cross_review 任务。拆镜失败/拒绝/不确定/取消时立即取消审核占位并清零预留，
绝不白发付费请求。归档项目只取消排队中的占位任务，绝不发出请求。
"""
from __future__ import annotations

import asyncio
import math
import weakref

from fastapi import HTTPException

from . import brain_jobs, brain_tasks, cross_review, kb_trial, store, storyboard_store
from utils import background_tasks


_INFLIGHT = ("queued", "submitting", "submitted", "running")
_ACTIVE: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


# ---------------------------------------------------------------------------
# 跨块薄封装（测试可 monkeypatch）
# ---------------------------------------------------------------------------

def _lint_shots(shots: list[dict], *, video_model: str, tags: dict) -> list[dict]:
    return kb_trial._lint_shots(shots, video_model=video_model, tags=tags)


def _cross_review_input_chars(inputs: dict) -> int:
    from .brain import estimate_input_chars
    return estimate_input_chars("cross_review", inputs)


# ---------------------------------------------------------------------------
# 占位任务取消与激活
# ---------------------------------------------------------------------------

async def _cancel_row(db, job_id: str, owner: str, kind: str, code: str, message: str) -> None:
    stamp = store.utcnow()
    await db.execute(
        """UPDATE studio_jobs SET status='cancelled', error_code=?, error_message=?,
           reserved_amount='0', reserved_cny='0', actual_amount='0',
           actual_cny=CASE WHEN currency='CNY' THEN '0' ELSE NULL END,
           finished_at=COALESCE(finished_at,?), updated_at=?
           WHERE id=? AND owner=? AND kind=? AND status='queued'""",
        (code, message, stamp, stamp, job_id, owner, kind))


async def _cancel_placeholder(owner: str, job_id: str | None) -> None:
    if not job_id:
        return
    async with store.connection(transaction=True) as db:
        await db.execute(
            """UPDATE studio_jobs SET status='cancelled', error_code='review_not_needed',
               error_message='分镜没有成功产出，审核未发出',
               reserved_amount='0', reserved_cny='0', actual_amount='0',
               actual_cny=CASE WHEN currency='CNY' THEN '0' ELSE NULL END,
               finished_at=COALESCE(finished_at,?), updated_at=?
               WHERE id=? AND owner=? AND kind='sb_review' AND status='queued'""",
            (store.utcnow(), store.utcnow(), job_id, owner))


async def cancel_quote_placeholders(quote_id: str) -> None:
    """项目已归档/删除时只取消本报价下仍排队的占位任务并清零预留，绝不发请求。"""
    stamp = store.utcnow()
    async with store.connection(transaction=True) as db:
        await db.execute(
            """UPDATE studio_jobs SET status='cancelled',
               error_code='project_archived', error_message='项目已归档，分镜未再发出',
               reserved_amount='0', reserved_cny='0', actual_amount='0',
               actual_cny=CASE WHEN currency='CNY' THEN '0' ELSE NULL END,
               finished_at=COALESCE(finished_at,?), updated_at=?
               WHERE quote_id=? AND kind IN ('sb_shot','sb_review') AND status='queued'""",
            (stamp, stamp, quote_id))


async def _activate_shot(job_id: str, owner: str, *, expected_kind: str = "sb_shot") -> bool:
    async with store.connection(transaction=True) as db:
        job = await store._get_job(db, job_id, owner)
        if job is None or job.get("kind") != expected_kind or job.get("status") != "queued":
            return False
        active = await store._one(
            db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
            (job["project_id"], owner))
        if active is None:
            await _cancel_row(db, job_id, owner, expected_kind,
                              "project_archived", "项目已归档，分镜未再发出")
            return False
        await db.execute(
            "UPDATE studio_jobs SET kind='brain',updated_at=? "
            "WHERE id=? AND owner=? AND kind=? AND status='queued'",
            (store.utcnow(), job_id, owner, expected_kind))
        return True


async def _activate_review(job_id: str, owner: str, inputs: dict, input_chars: int) -> bool:
    async with store.connection(transaction=True) as db:
        job = await store._get_job(db, job_id, owner)
        if job is None or job.get("kind") != "sb_review" or job.get("status") != "queued":
            return False
        active = await store._one(
            db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
            (job["project_id"], owner))
        if active is None:
            await _cancel_row(db, job_id, owner, "sb_review",
                              "project_archived", "项目已归档，审核未发出")
            return False
        await db.execute(
            """UPDATE studio_jobs SET kind='brain',task='cross_review',params_json=?,
               input_chars=?,updated_at=?
               WHERE id=? AND owner=? AND kind='sb_review' AND status='queued'""",
            (store._json({"inputs": inputs}), input_chars, store.utcnow(), job_id, owner))
        return True


async def _job_or_none(owner: str, job_id: str | None) -> dict | None:
    if not job_id:
        return None
    try:
        return await store.get_job(job_id, owner)
    except HTTPException:
        return None


async def _final_attempt(owner: str, job_id: str | None) -> dict | None:
    """沿 studio_jobs.parent_job_id 找到最新一次尝试，包括单独计费的输出修正。"""
    if not job_id:
        return None
    async with store.connection() as db:
        job = await store._get_job(db, job_id, owner)
        if job is None:
            return None
        best, current, seen = job, job, {job["id"]}
        while True:
            children = await store._many(db, """SELECT * FROM studio_jobs
                WHERE parent_job_id=? AND owner=?
                ORDER BY attempt DESC,created_at DESC,id DESC""", (current["id"], owner))
            child = next((item for item in children if item.get("id") not in seen), None)
            if child is None:
                return best
            seen.add(child["id"])
            best, current = child, child


async def _wait_terminal(job_id: str, owner: str) -> dict | None:
    """等任务及其修正尝试到终态；调度器可能同时持有，不能按墙钟放弃。"""
    while True:
        job = await _final_attempt(owner, job_id)
        if job is None:
            return None
        if job.get("status") not in {"queued", "running", "submitting"}:
            return job
        await asyncio.sleep(.25)


# ---------------------------------------------------------------------------
# 镜头数据规范化与镜头落库
# ---------------------------------------------------------------------------

def _prepare_normalized_shot(raw: dict):
    """返回 (shot_no, 白名单字段, 规范化镜头) 或 None（畸形输出）。"""
    if not isinstance(raw, dict):
        return None
    normalized = brain_tasks.normalize_shot(raw)
    edit = normalized.get("edit_duration_s")
    gen = normalized.get("gen_duration_s")
    if isinstance(edit, bool) or not isinstance(edit, (int, float)) \
            or not math.isfinite(edit) or edit <= 0:
        return None
    if isinstance(gen, bool) or not isinstance(gen, (int, float)) or not math.isfinite(gen):
        return None
    if isinstance(gen, float) and gen.is_integer():
        gen = int(gen)
    if not isinstance(gen, int) or gen < 2 or gen < edit:
        return None
    number = raw.get("shot_no")
    if number is None:
        number = raw.get("no")
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        return None
    asset_ids = normalized.get("asset_ids")
    if not isinstance(asset_ids, list) or any(not isinstance(value, str) for value in asset_ids):
        return None
    lines = normalized.get("dialogue_lines")
    if not isinstance(lines, list) or any(not isinstance(line, dict) for line in lines):
        return None
    sensitive = raw.get("sensitive") if isinstance(raw.get("sensitive"), list) else []
    basis = raw.get("basis") if isinstance(raw.get("basis"), list) else []
    if any(not isinstance(value, str) for value in sensitive) \
            or any(not isinstance(value, str) for value in basis):
        return None

    def text(key: str) -> str:
        value = normalized.get(key)
        return value if isinstance(value, str) else ""

    fields = {
        "beat": text("beat"),
        "shot_size": text("shot_size"),
        "angle": text("angle"),
        "camera": text("camera"),
        "action": text("action"),
        "first_frame_prompt": text("first_frame_prompt"),
        "video_prompt": text("video_prompt"),
        "sound_intent": text("sound_intent"),
        "edit_duration_s": float(edit),
        "gen_duration_s": gen,
        "asset_ids": list(asset_ids),
        "dialogue_lines": [dict(line) for line in lines],
        "sensitive": list(sensitive),
        "basis": list(basis),
    }
    normalized["gen_duration_s"] = gen
    normalized["no"] = number
    return number, fields, normalized


async def _mark_storyboard_failed(project_id: str | None, storyboard_id: str | None, owner: str) -> None:
    if not storyboard_id:
        return
    async with store.connection(transaction=True) as db:
        if project_id:
            active = await store._one(
                db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
                (project_id, owner))
            if active is None:
                return
        await db.execute(
            "UPDATE studio_storyboards SET status='failed',updated_at=? WHERE id=? AND owner=?",
            (store.utcnow(), storyboard_id, owner))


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


# ---------------------------------------------------------------------------
# 整集拆镜
# ---------------------------------------------------------------------------

async def run_plan(quote_id: str) -> None:
    async with store.connection() as db:
        row = await store._one(db, "SELECT * FROM studio_quotes WHERE id=?", (quote_id,))
        project = None
        if row is not None:
            project = await store._one(
                db, "SELECT id,archived FROM studio_projects WHERE id=? AND owner=?",
                (row["project_id"], row["owner"]))
    if row is None or row.get("status") != "confirmed" \
            or not isinstance(row.get("items"), dict) \
            or row["items"].get("kind") != "storyboard_plan":
        return
    owner, payload = row["owner"], row["items"]
    if project is None or project.get("archived"):
        await cancel_quote_placeholders(quote_id)
        return
    shot_job_id = payload.get("shot_job_id")
    review_job_id = payload.get("review_job_id")
    storyboard_id = payload.get("storyboard_id")
    if not shot_job_id or not storyboard_id:
        return
    shot_job = await _job_or_none(owner, shot_job_id)
    if shot_job is not None and shot_job.get("kind") == "sb_shot" \
            and shot_job.get("status") == "queued":
        if await _activate_shot(shot_job_id, owner, expected_kind="sb_shot"):
            try:
                await brain_jobs._background(shot_job_id)
            except Exception:
                pass
    shot_job = await _wait_terminal(shot_job_id, owner)
    output = None
    if isinstance(shot_job, dict) and shot_job.get("status") == "succeeded" \
            and isinstance(shot_job.get("output"), dict):
        output = shot_job.get("output")
    normalized_shots = None
    mapped_shots = None
    if output is not None:
        raw_shots = output.get("shots")
        if isinstance(raw_shots, list) and raw_shots:
            prepared = []
            seen = set()
            ok = True
            for raw in raw_shots:
                result = _prepare_normalized_shot(raw)
                if result is None:
                    ok = False
                    break
                number, fields, normalized = result
                if number in seen:
                    ok = False
                    break
                seen.add(number)
                prepared.append((number, fields, normalized))
            if ok and prepared:
                normalized_shots = [entry[2] for entry in prepared]
                mapped_shots = [{"shot_no": entry[0], **entry[1]} for entry in prepared]
    if shot_job is None or shot_job.get("status") != "succeeded" \
            or normalized_shots is None or mapped_shots is None:
        if review_job_id:
            await _cancel_placeholder(owner, review_job_id)
        await _mark_storyboard_failed(payload.get("project_id"), storyboard_id, owner)
        return
    try:
        await storyboard_store.replace_shots(storyboard_id, owner, mapped_shots)
    except Exception:
        if review_job_id:
            await _cancel_placeholder(owner, review_job_id)
        await _mark_storyboard_failed(payload.get("project_id"), storyboard_id, owner)
        return
    video_model = payload.get("video_model") or "wan"
    tags = payload.get("tags") if isinstance(payload.get("tags"), dict) else {}
    try:
        lint = await asyncio.to_thread(
            _lint_shots, normalized_shots, video_model=video_model, tags=tags)
    except Exception:
        lint = []
    template_id = output.get("template_id") if isinstance(output.get("template_id"), str) else None
    deviations = output.get("deviations") if isinstance(output.get("deviations"), str) else ""
    stamp = store.utcnow()
    async with store.connection(transaction=True) as db:
        active = await store._one(
            db, "SELECT id FROM studio_projects WHERE id=? AND owner=? AND archived=0",
            (payload.get("project_id"), owner))
        if active is not None:
            await db.execute(
                """UPDATE studio_storyboards SET template_id=?,deviations=?,lint_json=?,
                   status='ready',brain_job_id=?,updated_at=? WHERE id=? AND owner=?""",
                (template_id, deviations, store._json(lint), shot_job["id"], stamp,
                 storyboard_id, owner))
    if review_job_id:
        review_job = await _job_or_none(owner, review_job_id)
        if review_job is not None:
            if review_job.get("kind") == "sb_review" \
                    and review_job.get("status") == "queued":
                source_text = payload.get("source_text") \
                    if isinstance(payload.get("source_text"), str) else ""
                inputs = cross_review.build_inputs(
                    source_text, normalized_shots,
                    bible=payload.get("bible") or None, adaptation_scale="适度")
                chars = await asyncio.to_thread(_cross_review_input_chars, inputs)
                if await _activate_review(review_job_id, owner, inputs, chars):
                    try:
                        await brain_jobs._background(review_job_id)
                    except Exception:
                        pass
            final_review = await _wait_terminal(review_job_id, owner)
            record = cross_review.review_record(final_review) if final_review is not None else None
            if record is not None:
                async with store.connection(transaction=True) as db:
                    await db.execute(
                        "UPDATE studio_storyboards SET review_json=?,updated_at=? "
                        "WHERE id=? AND owner=?",
                        (store._json(record), store.utcnow(), storyboard_id, owner))


# ---------------------------------------------------------------------------
# 单镜重拆
# ---------------------------------------------------------------------------

async def run_shot_regen(quote_id: str) -> None:
    async with store.connection() as db:
        row = await store._one(db, "SELECT * FROM studio_quotes WHERE id=?", (quote_id,))
        project = None
        if row is not None:
            project = await store._one(
                db, "SELECT id,archived FROM studio_projects WHERE id=? AND owner=?",
                (row["project_id"], row["owner"]))
    if row is None or row.get("status") != "confirmed" \
            or not isinstance(row.get("items"), dict) \
            or row["items"].get("kind") != "storyboard_shot_regen":
        return
    owner, payload = row["owner"], row["items"]
    if project is None or project.get("archived"):
        await cancel_quote_placeholders(quote_id)
        return
    shot_job_id = payload.get("shot_job_id")
    shot_id = payload.get("shot_id")
    storyboard_id = payload.get("storyboard_id")
    if not shot_job_id or not shot_id or not storyboard_id:
        return
    shot_job = await _job_or_none(owner, shot_job_id)
    if shot_job is not None and shot_job.get("kind") == "sb_shot" \
            and shot_job.get("status") == "queued":
        if await _activate_shot(shot_job_id, owner, expected_kind="sb_shot"):
            try:
                await brain_jobs._background(shot_job_id)
            except Exception:
                pass
    shot_job = await _wait_terminal(shot_job_id, owner)
    if shot_job is None or shot_job.get("status") != "succeeded":
        return
    output = shot_job.get("output") if isinstance(shot_job.get("output"), dict) else None
    if not isinstance(output, dict):
        return
    raw_shots = output.get("shots")
    if not isinstance(raw_shots, list) or not raw_shots or not isinstance(raw_shots[0], dict):
        return
    prepared = _prepare_normalized_shot(raw_shots[0])
    if prepared is None:
        return
    _number, fields, _normalized = prepared
    update_fields = {
        **fields,
        "keyframe_asset_id": None,
        "keyframe_job_id": None,
        "video_asset_id": None,
        "video_job_id": None,
        "status": "draft",
    }
    try:
        await storyboard_store.update_shot(shot_id, owner, **update_fields)
    except HTTPException:
        return
    try:
        storyboard = await storyboard_store.get_storyboard(storyboard_id, owner)
    except HTTPException:
        return
    try:
        shots = await storyboard_store.list_shots(storyboard_id, owner)
        inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
        lint = await asyncio.to_thread(
            _lint_shots, shots,
            video_model=storyboard.get("video_model") or inputs.get("video_model") or "wan",
            tags=storyboard.get("tags") if isinstance(storyboard.get("tags"), dict) else {})
        await _persist_lint(storyboard_id, owner, lint)
    except HTTPException:
        return


# ---------------------------------------------------------------------------
# 调度
# ---------------------------------------------------------------------------

def _schedule(coro_factory, quote_id: str, label: str) -> None:
    loop = asyncio.get_running_loop()
    active = _ACTIVE.setdefault(loop, {})
    key = (label, quote_id)
    if key in active:
        return
    task = background_tasks.create_background_task(
        coro_factory(quote_id), label=f"studio-{label}-{quote_id}")
    active[key] = task
    task.add_done_callback(lambda done: active.pop(key, None))


def schedule_plan(quote_id: str) -> None:
    _schedule(run_plan, quote_id, "storyboard-plan")


def schedule_shot_regen(quote_id: str) -> None:
    _schedule(run_shot_regen, quote_id, "storyboard-shot-regen")
