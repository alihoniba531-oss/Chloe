"""WO4/WO5 分镜、镜头与成片渲染的独立实体存储。

所有函数都是异步的，统一使用 ``store.connection``（写操作用
``store.connection(transaction=True)``，即 ``BEGIN IMMEDIATE``）。每个入口都会
通过 ``store._project(db, project_id, owner)`` 校验项目存在、未归档且属于当前
作者；项目不存在/已归档/非本人、实体不存在或非本人一律抛
``HTTPException(404, "Not Found")``。

所有写入走列白名单：受保护列（``id``、``owner``、``project_id``、
``storyboard_id``、``created_at``、``updated_at`` 等）与未知字段一律抛
``HTTPException(422, ...)``，不会拼进 SQL。返回的 dict 保留原始 ``*_json`` 列，
并自动解码为常用键：

- storyboards: ``tags_json`` -> ``tags``（默认 ``{}``）、``lint_json`` -> ``lint``
  （默认 ``[]``）、``review_json`` -> ``review``（默认 ``None``）
- shots: ``asset_ids_json`` -> ``asset_ids``、``dialogue_lines_json`` ->
  ``dialogue_lines``、``sensitive_json`` -> ``sensitive``、``basis_json`` ->
  ``basis``（默认均为 ``[]``）
- renders: ``params_json`` -> ``params``（默认 ``{}``）

函数签名（item 操作参数顺序为 ``(id, owner)``，项目/分镜级操作 ``(parent_id, owner)``；
带 ``**fields`` 的写入函数中 ``/`` 之前的作用域参数必须按位置传入，确保受保护列
即使以关键字传入也会落进列白名单校验并返回 422）::

    async def upsert_storyboard(project_id, owner, /, breakdown_id, episode_id,
                                episode_no, **fields) -> dict
        按 (project_id, breakdown_id, episode_no) 唯一键插入或更新；插入时
        revision=1，更新时 revision+1；省略的字段更新时保持原值；aspect 省略
        或为 None 时新建取项目 aspect。可选字段：status、template_id、
        deviations、video_model、aspect、tags/tags_json、lint/lint_json、
        review/review_json、brain_job_id。

    async def get_storyboard(storyboard_id, owner) -> dict

    async def get_storyboard_by_episode(project_id, owner, breakdown_id,
                                        episode_no) -> dict

    async def list_storyboards(project_id, owner, *, breakdown_id=None) -> list[dict]

    async def replace_shots(storyboard_id, owner, shots) -> list[dict]
        事务内替换该分镜的全部镜头并保持 shot_no：每个镜头可用 ``shot_no`` 或
        ``no`` 指定编号，省略时按列表位置 1..N 编号；重复/非法编号抛 422。
        必填 edit_duration_s（> 0）与 gen_duration_s（整数 >= 2）。

    async def list_shots(storyboard_id, owner) -> list[dict]

    async def get_shot(shot_id, owner) -> dict

    async def update_shot(shot_id, owner, /, **fields) -> dict
        可按白名单更新镜头字段（beat、shot_size、angle、camera、action、
        first_frame_prompt、video_prompt、sound_intent、edit_duration_s、
        gen_duration_s、asset_ids/asset_ids_json、dialogue_lines/
        dialogue_lines_json、sensitive/sensitive_json、basis/basis_json、
        keyframe_asset_id、keyframe_job_id、video_asset_id、video_job_id、
        status）； shot_no/id/owner/project_id/storyboard_id/created_at/
        updated_at 受保护，修改抛 422。

    async def create_render(storyboard_id, owner, /, **fields) -> dict
        新建渲染记录；episode_no 默认取分镜的 episode_no；可选 status、
        bgm_source、bgm_ref_id、bgm_volume（0–1）、subtitle_style、
        subtitle_asset_id、video_asset_id、duration_s（> 0 或 null）、
        error_code、error_message、params/params_json、finished_at。

    async def get_render(render_id, owner) -> dict

    async def list_renders(storyboard_id, owner, *, status=None) -> list[dict]

    async def update_render_status(render_id, owner, /, status=None, **fields) -> dict
        校验 status 枚举并更新；终态（succeeded/failed/cancelled）未提供
        finished_at 时自动写入当前时间；其余 fields 走与 create_render 相同
        的白名单/校验。
"""

from __future__ import annotations

import json
import math
import uuid

from fastapi import HTTPException

from . import store


STORYBOARD_STATUSES = ("draft", "generating", "ready", "approved", "failed")
VIDEO_MODELS = ("wan", "seedance")
ASPECTS = ("16:9", "9:16")
SHOT_STATUSES = ("draft", "keyframe_ready", "video_ready", "approved")
RENDER_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
BGM_SOURCES = ("none", "song", "upload")
RENDER_TERMINAL_STATUSES = ("succeeded", "failed", "cancelled")

_JSON_COLUMNS = {
    "tags_json": ("tags", dict),
    "lint_json": ("lint", list),
    "review_json": ("review", lambda: None),
    "asset_ids_json": ("asset_ids", list),
    "dialogue_lines_json": ("dialogue_lines", list),
    "sensitive_json": ("sensitive", list),
    "basis_json": ("basis", list),
    "params_json": ("params", dict),
}

_STORYBOARD_PROTECTED = {
    "id", "project_id", "owner", "breakdown_id", "episode_no",
    "revision", "created_at", "updated_at",
}
_SHOT_PROTECTED = {
    "id", "storyboard_id", "project_id", "owner", "shot_no", "no",
    "created_at", "updated_at", "revision",
}
_SHOT_REPLACE_PROTECTED = {
    "id", "storyboard_id", "project_id", "owner",
    "created_at", "updated_at", "revision",
}
_RENDER_PROTECTED = {
    "id", "storyboard_id", "project_id", "owner", "created_at", "updated_at",
}


def _decode(row) -> dict | None:
    if row is None:
        return None
    result = dict(row)
    for column, (target, factory) in _JSON_COLUMNS.items():
        if column not in result:
            continue
        raw = result[column]
        if raw is None or raw == "":
            result[target] = factory()
            continue
        try:
            result[target] = json.loads(raw)
        except (TypeError, ValueError):
            result[target] = factory()
    return result


# ---------------------------------------------------------------------------
# 字段校验
# ---------------------------------------------------------------------------

def _text(value, name: str, *, nullable: bool = False, non_empty: bool = False):
    if value is None:
        if nullable:
            return None
        raise HTTPException(422, f"{name} 不能为空")
    if not isinstance(value, str):
        raise HTTPException(422, f"{name} 必须是字符串")
    if non_empty and not value.strip():
        raise HTTPException(422, f"{name} 不能为空")
    return value


def _integer(value, name: str, *, minimum: int | None = None, nullable: bool = False):
    if value is None:
        if nullable:
            return None
        raise HTTPException(422, f"{name} 不能为空")
    if isinstance(value, bool) or not isinstance(value, int):
        raise HTTPException(422, f"{name} 必须是整数")
    if minimum is not None and value < minimum:
        raise HTTPException(422, f"{name} 不能小于 {minimum}")
    return value


def _real(value, name: str, *, nullable: bool = False, positive: bool = False,
          minimum: float | None = None, maximum: float | None = None):
    if value is None:
        if nullable:
            return None
        raise HTTPException(422, f"{name} 不能为空")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HTTPException(422, f"{name} 必须是数字")
    number = float(value)
    if not math.isfinite(number):
        raise HTTPException(422, f"{name} 必须是有限数字")
    if positive and number <= 0:
        raise HTTPException(422, f"{name} 必须大于 0")
    if minimum is not None and number < minimum:
        raise HTTPException(422, f"{name} 不能小于 {minimum}")
    if maximum is not None and number > maximum:
        raise HTTPException(422, f"{name} 不能大于 {maximum}")
    return number


def _choice(value, name: str, allowed):
    if not isinstance(value, str) or value not in allowed:
        raise HTTPException(422, f"{name} 只能是 {'、'.join(allowed)}")
    return value


def _check_object(value, name: str) -> None:
    if not isinstance(value, dict):
        raise HTTPException(422, f"{name} 必须是 JSON 对象")


def _check_array(value, name: str) -> None:
    if not isinstance(value, list):
        raise HTTPException(422, f"{name} 必须是数组")


def _check_review(value, name: str) -> None:
    if not isinstance(value, (dict, list)):
        raise HTTPException(422, f"{name} 必须是 JSON 对象或数组")


def _check_string_array(value, name: str) -> None:
    _check_array(value, name)
    for item in value:
        if not isinstance(item, str):
            raise HTTPException(422, f"{name} 只能包含字符串")


def _check_dialogue_lines(value, name: str) -> None:
    _check_array(value, name)
    for index, line in enumerate(value):
        if not isinstance(line, dict):
            raise HTTPException(422, f"{name}[{index}] 必须是对象")
        for key in ("speaker", "text", "direction"):
            if key in line and not isinstance(line[key], str):
                raise HTTPException(422, f"{name}[{index}].{key} 必须是字符串")
        if "speaker_item_id" in line:
            speaker_item_id = line["speaker_item_id"]
            if speaker_item_id is not None and not isinstance(speaker_item_id, str):
                raise HTTPException(422, f"{name}[{index}].speaker_item_id 必须是字符串或 null")
        if "role" in line and line["role"] not in ("dialogue", "narration"):
            raise HTTPException(422, f"{name}[{index}].role 只能是 dialogue 或 narration")


def _json_value(value, name: str, raw_json: bool, checker, *, nullable: bool = False):
    if raw_json and isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            raise HTTPException(422, f"{name} 必须是合法 JSON") from None
    if value is None:
        if nullable:
            return None
        raise HTTPException(422, f"{name} 不能为空")
    checker(value, name)
    try:
        return store._json(value)
    except (TypeError, ValueError):
        raise HTTPException(422, f"{name} 无法序列化为 JSON") from None


def _v_text(*, nullable: bool = False, non_empty: bool = False):
    return lambda value, name, raw_json: _text(
        value, name, nullable=nullable, non_empty=non_empty)


def _v_choice(allowed):
    return lambda value, name, raw_json: _choice(value, name, allowed)


def _v_int(*, minimum: int | None = None):
    return lambda value, name, raw_json: _integer(value, name, minimum=minimum)


def _v_real(*, nullable: bool = False, positive: bool = False,
            minimum: float | None = None, maximum: float | None = None):
    return lambda value, name, raw_json: _real(
        value, name, nullable=nullable, positive=positive,
        minimum=minimum, maximum=maximum)


def _v_json(checker, *, nullable: bool = False):
    return lambda value, name, raw_json: _json_value(
        value, name, raw_json, checker, nullable=nullable)


def _v_episode_no():
    return lambda value, name, raw_json: _integer(value, name, minimum=1)


def _v_aspect(project_aspect: str):
    def validate(value, name, raw_json):
        if value is None:
            return project_aspect
        return _choice(value, name, ASPECTS)
    return validate


def _storyboard_specs(project_aspect: str) -> dict:
    return {
        "episode_id": ("episode_id", False, _v_text(non_empty=True)),
        "status": ("status", False, _v_choice(STORYBOARD_STATUSES)),
        "template_id": ("template_id", False, _v_text(nullable=True)),
        "deviations": ("deviations", False, _v_text()),
        "video_model": ("video_model", False, _v_choice(VIDEO_MODELS)),
        "aspect": ("aspect", False, _v_aspect(project_aspect)),
        "tags": ("tags_json", False, _v_json(_check_object)),
        "tags_json": ("tags_json", True, _v_json(_check_object)),
        "lint": ("lint_json", False, _v_json(_check_array)),
        "lint_json": ("lint_json", True, _v_json(_check_array)),
        "review": ("review_json", False, _v_json(_check_review, nullable=True)),
        "review_json": ("review_json", True, _v_json(_check_review, nullable=True)),
        "brain_job_id": ("brain_job_id", False, _v_text(nullable=True)),
    }


_SHOT_TEXT_FIELDS = (
    "beat", "shot_size", "angle", "camera", "action",
    "first_frame_prompt", "video_prompt", "sound_intent",
)


def _shot_specs(*, include_shot_no: bool) -> dict:
    specs = {name: (name, False, _v_text()) for name in _SHOT_TEXT_FIELDS}
    specs.update({
        "edit_duration_s": ("edit_duration_s", False, _v_real(positive=True)),
        "gen_duration_s": ("gen_duration_s", False, _v_int(minimum=2)),
        "asset_ids": ("asset_ids_json", False, _v_json(_check_string_array)),
        "asset_ids_json": ("asset_ids_json", True, _v_json(_check_string_array)),
        "dialogue_lines": ("dialogue_lines_json", False, _v_json(_check_dialogue_lines)),
        "dialogue_lines_json": ("dialogue_lines_json", True, _v_json(_check_dialogue_lines)),
        "sensitive": ("sensitive_json", False, _v_json(_check_string_array)),
        "sensitive_json": ("sensitive_json", True, _v_json(_check_string_array)),
        "basis": ("basis_json", False, _v_json(_check_string_array)),
        "basis_json": ("basis_json", True, _v_json(_check_string_array)),
        "keyframe_asset_id": ("keyframe_asset_id", False, _v_text(nullable=True)),
        "keyframe_job_id": ("keyframe_job_id", False, _v_text(nullable=True)),
        "video_asset_id": ("video_asset_id", False, _v_text(nullable=True)),
        "video_job_id": ("video_job_id", False, _v_text(nullable=True)),
        "status": ("status", False, _v_choice(SHOT_STATUSES)),
    })
    if include_shot_no:
        specs["shot_no"] = ("shot_no", False, _v_int(minimum=1))
        specs["no"] = ("shot_no", False, _v_int(minimum=1))
    return specs


def _render_specs() -> dict:
    return {
        "episode_no": ("episode_no", False, _v_episode_no()),
        "status": ("status", False, _v_choice(RENDER_STATUSES)),
        "bgm_source": ("bgm_source", False, _v_choice(BGM_SOURCES)),
        "bgm_ref_id": ("bgm_ref_id", False, _v_text(nullable=True)),
        "bgm_volume": ("bgm_volume", False, _v_real(minimum=0.0, maximum=1.0)),
        "subtitle_style": ("subtitle_style", False, _v_text()),
        "subtitle_asset_id": ("subtitle_asset_id", False, _v_text(nullable=True)),
        "video_asset_id": ("video_asset_id", False, _v_text(nullable=True)),
        "duration_s": ("duration_s", False, _v_real(nullable=True, positive=True)),
        "error_code": ("error_code", False, _v_text(nullable=True)),
        "error_message": ("error_message", False, _v_text(nullable=True)),
        "params": ("params_json", False, _v_json(_check_object)),
        "params_json": ("params_json", True, _v_json(_check_object)),
        "finished_at": ("finished_at", False, _v_text(nullable=True)),
    }


def _collect_fields(raw_fields: dict, specs: dict, protected: set[str]) -> dict:
    """按列白名单规范化写入字段；specs: 输入键 -> (列名, 是否原始 JSON 列, 校验器)。"""
    if not isinstance(raw_fields, dict):
        raise HTTPException(422, "字段必须是对象")
    columns: dict = {}
    source_for: dict[str, str] = {}
    for key, value in raw_fields.items():
        if key in protected:
            raise HTTPException(422, f"不允许修改受保护字段: {key}")
        spec = specs.get(key)
        if spec is None:
            raise HTTPException(422, f"不支持的字段: {key}")
        column, raw_json, validator = spec
        if column in source_for:
            raise HTTPException(422, f"字段冲突: {source_for[column]} 与 {key}")
        source_for[column] = key
        columns[column] = validator(value, key, raw_json)
    return columns


# ---------------------------------------------------------------------------
# 内部读取（已校验项目与归属）
# ---------------------------------------------------------------------------

async def _owned_storyboard(db, storyboard_id: str, owner: str) -> dict:
    storyboard = _decode(await store._one(
        db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?",
        (storyboard_id, owner)))
    if storyboard is None:
        raise HTTPException(404, "Not Found")
    await store._project(db, storyboard["project_id"], owner)
    return storyboard


async def _owned_shot(db, shot_id: str, owner: str) -> dict:
    shot = _decode(await store._one(
        db, "SELECT * FROM studio_shots WHERE id=? AND owner=?", (shot_id, owner)))
    if shot is None:
        raise HTTPException(404, "Not Found")
    await store._project(db, shot["project_id"], owner)
    return shot


async def _owned_render(db, render_id: str, owner: str) -> dict:
    render = _decode(await store._one(
        db, "SELECT * FROM studio_renders WHERE id=? AND owner=?", (render_id, owner)))
    if render is None:
        raise HTTPException(404, "Not Found")
    await store._project(db, render["project_id"], owner)
    return render


# ---------------------------------------------------------------------------
# 分镜（studio_storyboards）
# ---------------------------------------------------------------------------

async def upsert_storyboard(
    project_id: str,
    owner: str,
    /,
    breakdown_id: str,
    episode_id: str,
    episode_no: int,
    **fields,
) -> dict:
    if not isinstance(breakdown_id, str) or not breakdown_id.strip():
        raise HTTPException(422, "breakdown_id 不能为空")
    if not isinstance(episode_id, str) or not episode_id.strip():
        raise HTTPException(422, "episode_id 不能为空")
    episode_no = _integer(episode_no, "episode_no", minimum=1)
    async with store.connection(transaction=True) as db:
        project = await store._project(db, project_id, owner)
        columns = _collect_fields(
            fields, _storyboard_specs(project["aspect"]), _STORYBOARD_PROTECTED)
        columns["episode_id"] = episode_id
        existing = await store._one(
            db,
            """SELECT * FROM studio_storyboards
               WHERE project_id=? AND breakdown_id=? AND episode_no=?""",
            (project_id, breakdown_id, episode_no),
        )
        stamp = store.utcnow()
        if existing is not None:
            if existing["owner"] != owner:
                raise HTTPException(404, "Not Found")
            assignments = ",".join(f"{column}=?" for column in columns)
            await db.execute(
                f"""UPDATE studio_storyboards
                    SET {assignments},revision=revision+1,updated_at=?
                    WHERE id=? AND owner=?""",
                (*columns.values(), stamp, existing["id"], owner),
            )
            storyboard_id = existing["id"]
        else:
            if "aspect" not in columns:
                columns["aspect"] = project["aspect"]
            storyboard_id = str(uuid.uuid4())
            row = {
                "id": storyboard_id,
                "project_id": project_id,
                "owner": owner,
                "breakdown_id": breakdown_id,
                "episode_no": episode_no,
                **columns,
                "revision": 1,
                "created_at": stamp,
                "updated_at": stamp,
            }
            names = ",".join(row)
            placeholders = ",".join("?" for _ in row)
            await db.execute(
                f"INSERT INTO studio_storyboards({names}) VALUES({placeholders})",
                tuple(row.values()),
            )
        return _decode(await store._one(
            db, "SELECT * FROM studio_storyboards WHERE id=? AND owner=?",
            (storyboard_id, owner)))


async def get_storyboard(storyboard_id: str, owner: str) -> dict:
    async with store.connection() as db:
        return await _owned_storyboard(db, storyboard_id, owner)


async def get_storyboard_by_episode(
    project_id: str,
    owner: str,
    breakdown_id: str,
    episode_no: int,
) -> dict:
    if not isinstance(breakdown_id, str) or not breakdown_id.strip():
        raise HTTPException(422, "breakdown_id 不能为空")
    episode_no = _integer(episode_no, "episode_no", minimum=1)
    async with store.connection() as db:
        await store._project(db, project_id, owner)
        storyboard = _decode(await store._one(
            db,
            """SELECT * FROM studio_storyboards
               WHERE project_id=? AND owner=? AND breakdown_id=? AND episode_no=?""",
            (project_id, owner, breakdown_id, episode_no),
        ))
        if storyboard is None:
            raise HTTPException(404, "Not Found")
        return storyboard


async def list_storyboards(
    project_id: str,
    owner: str,
    *,
    breakdown_id: str | None = None,
) -> list[dict]:
    if breakdown_id is not None and (
            not isinstance(breakdown_id, str) or not breakdown_id.strip()):
        raise HTTPException(422, "breakdown_id 不能为空")
    async with store.connection() as db:
        await store._project(db, project_id, owner)
        sql = "SELECT * FROM studio_storyboards WHERE project_id=? AND owner=?"
        args: list = [project_id, owner]
        if breakdown_id is not None:
            sql += " AND breakdown_id=?"
            args.append(breakdown_id)
        sql += " ORDER BY episode_no,created_at,id"
        rows = await store._many(db, sql, args)
        return [_decode(row) for row in rows]


# ---------------------------------------------------------------------------
# 镜头（studio_shots）
# ---------------------------------------------------------------------------

async def replace_shots(storyboard_id: str, owner: str, shots: list[dict]) -> list[dict]:
    if not isinstance(shots, list):
        raise HTTPException(422, "shots 必须是数组")
    async with store.connection(transaction=True) as db:
        storyboard = await _owned_storyboard(db, storyboard_id, owner)
        specs = _shot_specs(include_shot_no=True)
        stamp = store.utcnow()
        rows: list[dict] = []
        seen_shot_nos: set[int] = set()
        for index, shot in enumerate(shots):
            if not isinstance(shot, dict):
                raise HTTPException(422, f"shots[{index}] 必须是对象")
            columns = _collect_fields(shot, specs, _SHOT_REPLACE_PROTECTED)
            shot_no = columns.pop("shot_no", index + 1)
            if shot_no in seen_shot_nos:
                raise HTTPException(422, f"shot_no 重复: {shot_no}")
            seen_shot_nos.add(shot_no)
            for required in ("edit_duration_s", "gen_duration_s"):
                if required not in columns:
                    raise HTTPException(422, f"shots[{index}].{required} 不能为空")
            rows.append({
                "id": str(uuid.uuid4()),
                "storyboard_id": storyboard_id,
                "project_id": storyboard["project_id"],
                "owner": owner,
                "shot_no": shot_no,
                **columns,
                "created_at": stamp,
                "updated_at": stamp,
            })
        await db.execute(
            "DELETE FROM studio_shots WHERE storyboard_id=? AND owner=?",
            (storyboard_id, owner))
        for row in rows:
            names = ",".join(row)
            placeholders = ",".join("?" for _ in row)
            await db.execute(
                f"INSERT INTO studio_shots({names}) VALUES({placeholders})",
                tuple(row.values()),
            )
        await db.execute(
            "UPDATE studio_storyboards SET updated_at=? WHERE id=? AND owner=?",
            (stamp, storyboard_id, owner))
        stored = await store._many(
            db,
            "SELECT * FROM studio_shots WHERE storyboard_id=? AND owner=? ORDER BY shot_no,id",
            (storyboard_id, owner))
        return [_decode(row) for row in stored]


async def list_shots(storyboard_id: str, owner: str) -> list[dict]:
    async with store.connection() as db:
        await _owned_storyboard(db, storyboard_id, owner)
        rows = await store._many(
            db,
            "SELECT * FROM studio_shots WHERE storyboard_id=? AND owner=? ORDER BY shot_no,id",
            (storyboard_id, owner))
        return [_decode(row) for row in rows]


async def get_shot(shot_id: str, owner: str) -> dict:
    async with store.connection() as db:
        return await _owned_shot(db, shot_id, owner)


async def update_shot(shot_id: str, owner: str, /, **fields) -> dict:
    async with store.connection(transaction=True) as db:
        shot = await _owned_shot(db, shot_id, owner)
        columns = _collect_fields(
            fields, _shot_specs(include_shot_no=False), _SHOT_PROTECTED)
        if not columns:
            return shot
        assignments = ",".join(f"{column}=?" for column in columns)
        await db.execute(
            f"UPDATE studio_shots SET {assignments},updated_at=? WHERE id=? AND owner=?",
            (*columns.values(), store.utcnow(), shot_id, owner))
        return _decode(await store._one(
            db, "SELECT * FROM studio_shots WHERE id=? AND owner=?", (shot_id, owner)))


# ---------------------------------------------------------------------------
# 渲染任务（studio_renders）
# ---------------------------------------------------------------------------

async def create_render(storyboard_id: str, owner: str, /, **fields) -> dict:
    async with store.connection(transaction=True) as db:
        storyboard = await _owned_storyboard(db, storyboard_id, owner)
        columns = _collect_fields(fields, _render_specs(), _RENDER_PROTECTED)
        columns.setdefault("episode_no", storyboard["episode_no"])
        stamp = store.utcnow()
        render_id = str(uuid.uuid4())
        row = {
            "id": render_id,
            "storyboard_id": storyboard_id,
            "project_id": storyboard["project_id"],
            "owner": owner,
            **columns,
            "created_at": stamp,
            "updated_at": stamp,
        }
        names = ",".join(row)
        placeholders = ",".join("?" for _ in row)
        await db.execute(
            f"INSERT INTO studio_renders({names}) VALUES({placeholders})",
            tuple(row.values()))
        return _decode(await store._one(
            db, "SELECT * FROM studio_renders WHERE id=? AND owner=?", (render_id, owner)))


async def get_render(render_id: str, owner: str) -> dict:
    async with store.connection() as db:
        return await _owned_render(db, render_id, owner)


async def list_renders(
    storyboard_id: str,
    owner: str,
    *,
    status: str | None = None,
) -> list[dict]:
    if status is not None:
        _choice(status, "status", RENDER_STATUSES)
    async with store.connection() as db:
        await _owned_storyboard(db, storyboard_id, owner)
        sql = "SELECT * FROM studio_renders WHERE storyboard_id=? AND owner=?"
        args: list = [storyboard_id, owner]
        if status is not None:
            sql += " AND status=?"
            args.append(status)
        sql += " ORDER BY created_at DESC,id DESC"
        rows = await store._many(db, sql, args)
        return [_decode(row) for row in rows]


async def update_render_status(
    render_id: str,
    owner: str,
    /,
    status: str | None = None,
    **fields,
) -> dict:
    status = _choice(status, "status", RENDER_STATUSES)
    async with store.connection(transaction=True) as db:
        await _owned_render(db, render_id, owner)
        columns = _collect_fields(fields, _render_specs(), _RENDER_PROTECTED)
        columns["status"] = status
        stamp = store.utcnow()
        if status in RENDER_TERMINAL_STATUSES and columns.get("finished_at") is None:
            columns["finished_at"] = stamp
        columns["updated_at"] = stamp
        assignments = ",".join(f"{column}=?" for column in columns)
        await db.execute(
            f"UPDATE studio_renders SET {assignments} WHERE id=? AND owner=?",
            (*columns.values(), render_id, owner))
        return _decode(await store._one(
            db, "SELECT * FROM studio_renders WHERE id=? AND owner=?", (render_id, owner)))
