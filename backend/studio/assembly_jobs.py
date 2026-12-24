"""成片本地合成任务：后台执行、取消与 WO3e 节奏统计幂等。"""
from __future__ import annotations

import asyncio
import json
import logging
import math
from pathlib import Path
import tempfile
import weakref

from fastapi import HTTPException

from utils.background_tasks import create_background_task
from . import director_kb, render_engine, storage, store, storyboard_store
from .director_kb import schema as _kb_schema  # noqa: F401 - 触发子模块加载
from .director_kb import stats as _kb_stats  # noqa: F401 - 触发子模块加载


logger = logging.getLogger(__name__)

_SEMAPHORES: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_ACTIVE: dict[str, asyncio.Task] = {}
_CANCEL_EVENTS: dict[str, asyncio.Event] = {}


def _semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    semaphore = _SEMAPHORES.get(loop)
    if semaphore is None:
        semaphore = asyncio.Semaphore(1)
        _SEMAPHORES[loop] = semaphore
    return semaphore


def schedule_render(render_id: str) -> None:
    """在当前 running loop 后台执行渲染；完成回调清理登记表。"""
    asyncio.get_running_loop()
    cancel_event = asyncio.Event()
    _CANCEL_EVENTS[render_id] = cancel_event
    try:
        task = create_background_task(
            execute_render(render_id), label=f"studio-render-{render_id}")
    except BaseException:
        _CANCEL_EVENTS.pop(render_id, None)
        raise
    _ACTIVE[render_id] = task

    def _cleanup(done) -> None:
        if _ACTIVE.get(render_id) is done:
            _ACTIVE.pop(render_id, None)
        _CANCEL_EVENTS.pop(render_id, None)

    task.add_done_callback(_cleanup)


def _render_params(render: dict) -> dict:
    params = render.get("params")
    if isinstance(params, dict):
        return dict(params)
    raw = render.get("params_json")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw or "{}")
        except (TypeError, ValueError):
            parsed = {}
        if isinstance(parsed, dict):
            return parsed
    return {}


def _asset_meta(asset: dict) -> dict:
    meta = asset.get("meta")
    if isinstance(meta, dict):
        return meta
    raw = asset.get("meta_json")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw or "{}")
        except (TypeError, ValueError):
            parsed = {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


async def _set_terminal(render_id: str, owner: str, status: str, error_code: str | None,
                        error_message: str | None, *, from_statuses: tuple[str, ...]) -> int:
    now = store.utcnow()
    placeholders = ",".join("?" for _ in from_statuses)
    sql = (
        "UPDATE studio_renders SET status=?, error_code=?, error_message=?, "
        "finished_at=?, updated_at=? "
        f"WHERE id=? AND owner=? AND status IN ({placeholders})"
    )
    async with store.connection(transaction=True) as db:
        async with db.execute(
                sql, (status, error_code, error_message, now, now, render_id, owner, *from_statuses)
        ) as cursor:
            return cursor.rowcount


async def _mark_terminal_quiet(render_id: str, owner: str, status: str,
                               error_code: str | None, error_message: str | None,
                               *, from_statuses: tuple[str, ...] = ("running",)) -> None:
    try:
        await _set_terminal(render_id, owner, status, error_code, error_message,
                            from_statuses=from_statuses)
    except Exception as exc:
        logger.error("studio render %s terminal update failed (%s)", render_id, type(exc).__name__)


async def cancel_render(render_id: str, owner: str) -> dict:
    render = await storyboard_store.get_render(render_id, owner)
    status = render.get("status")
    if status == "queued":
        event = _CANCEL_EVENTS.get(render_id)
        if event is None:
            event = asyncio.Event()
            _CANCEL_EVENTS[render_id] = event
        event.set()
        now = store.utcnow()
        async with store.connection(transaction=True) as db:
            async with db.execute(
                """UPDATE studio_renders SET status='cancelled', error_code='cancelled',
                   error_message=?, finished_at=?, updated_at=?
                   WHERE id=? AND owner=? AND status='queued'""",
                ("本地合成已取消", now, now, render_id, owner),
            ) as cursor:
                changed = cursor.rowcount == 1
        latest = await storyboard_store.get_render(render_id, owner)
        if changed:
            return latest
        if latest.get("status") == "running":
            event.set()
            return {**latest, "cancel_requested": True}
        raise HTTPException(409, "渲染已结束，无法取消")
    if status == "running":
        event = _CANCEL_EVENTS.get(render_id)
        if event is None:
            event = asyncio.Event()
            _CANCEL_EVENTS[render_id] = event
        event.set()
        latest = await storyboard_store.get_render(render_id, owner)
        if latest.get("status") in storyboard_store.RENDER_TERMINAL_STATUSES:
            raise HTTPException(409, "渲染已结束，无法取消")
        return {**latest, "cancel_requested": True}
    raise HTTPException(409, "渲染已结束，无法取消")


async def _load_project(render: dict) -> dict:
    try:
        return await store.get_project(render["project_id"], render["owner"])
    except HTTPException as exc:
        raise render_engine.RenderError("source_unavailable", "项目不存在或已归档") from exc


async def _load_storyboard(render: dict) -> dict:
    try:
        storyboard = await storyboard_store.get_storyboard(
            render["storyboard_id"], render["owner"])
    except HTTPException as exc:
        raise render_engine.RenderError("source_unavailable", "分镜不存在或不可用") from exc
    if storyboard.get("project_id") != render["project_id"]:
        raise render_engine.RenderError("source_unavailable", "分镜不属于当前项目")
    return storyboard


def _shot_duration(shot: dict) -> float:
    raw = shot.get("edit_duration_s")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        value = float(raw)
        if math.isfinite(value) and value > 0:
            return value
    fallback = shot.get("gen_duration_s")
    if isinstance(fallback, (int, float)) and not isinstance(fallback, bool):
        value = float(fallback)
        if math.isfinite(value) and value > 0:
            return value
    return 2.0


async def _load_dubs(owner: str, project_id: str, shot_ids: set[str]) -> dict[str, list[Path]]:
    async with store.connection() as db:
        rows = await store._many(
            db,
            """SELECT * FROM studio_assets
               WHERE owner=? AND project_id=? AND kind='audio' AND role='dub' AND archived=0""",
            (owner, project_id),
        )
    grouped: dict[str, list[tuple[tuple, Path]]] = {}
    for row in rows:
        item_id = row.get("item_id")
        if not isinstance(item_id, str) or item_id not in shot_ids:
            continue
        meta = _asset_meta(row)
        if meta.get("selected") is False:
            continue
        line_index = meta.get("line_index", 0)
        if isinstance(line_index, bool):
            line_number = 0
        else:
            try:
                line_number = int(line_index)
            except (TypeError, ValueError):
                line_number = 0
        version_value = row.get("version_no")
        if isinstance(version_value, bool):
            version_number = 0
        else:
            try:
                version_number = int(version_value) if version_value is not None else 0
            except (TypeError, ValueError):
                version_number = 0
        try:
            path = storage.resolve_asset_path(row)
        except (HTTPException, OSError, ValueError):
            continue
        if not path.is_file():
            continue
        key = (line_number, version_number, str(row.get("id") or ""))
        grouped.setdefault(item_id, []).append((key, path))
    return {
        item_id: [path for _key, path in sorted(entries, key=lambda pair: pair[0])]
        for item_id, entries in grouped.items()
    }


async def _build_clips(render: dict, shots: list[dict]) -> list[render_engine.RenderClip]:
    owner = render["owner"]
    project_id = render["project_id"]
    ordered = sorted(shots, key=lambda shot: (shot.get("shot_no") or 0, shot.get("id") or ""))
    shot_ids = {shot.get("id") for shot in ordered if isinstance(shot.get("id"), str)}
    dubs_by_shot = await _load_dubs(owner, project_id, shot_ids)
    clips: list[render_engine.RenderClip] = []
    for index, shot in enumerate(ordered):
        shot_no = shot.get("shot_no")
        if not isinstance(shot_no, int) or isinstance(shot_no, bool):
            shot_no = index + 1
        asset_id = shot.get("video_asset_id")
        if not isinstance(asset_id, str) or not asset_id:
            raise render_engine.RenderError(
                "source_unavailable", f"第 {shot_no} 镜缺少可用的视频素材")
        try:
            asset = await store.get_asset(asset_id, owner)
        except HTTPException as exc:
            raise render_engine.RenderError(
                "source_unavailable", f"第 {shot_no} 镜缺少可用的视频素材") from exc
        if asset.get("project_id") != project_id or asset.get("kind") != "video" \
                or asset.get("archived"):
            raise render_engine.RenderError(
                "source_unavailable", f"第 {shot_no} 镜缺少可用的视频素材")
        try:
            video_path = storage.resolve_asset_path(asset)
        except (HTTPException, OSError, ValueError) as exc:
            raise render_engine.RenderError(
                "source_unavailable", f"第 {shot_no} 镜视频文件不可用") from exc
        if not video_path.is_file():
            raise render_engine.RenderError(
                "source_unavailable", f"第 {shot_no} 镜视频文件不可用")
        dialogue_lines = shot.get("dialogue_lines")
        if not isinstance(dialogue_lines, list):
            raw_lines = shot.get("dialogue_lines_json")
            if isinstance(raw_lines, str):
                try:
                    parsed = json.loads(raw_lines or "[]")
                except (TypeError, ValueError):
                    parsed = []
                dialogue_lines = parsed if isinstance(parsed, list) else []
            else:
                dialogue_lines = []
        clips.append(render_engine.RenderClip(
            shot_no=shot_no,
            video_path=video_path,
            edit_duration_s=_shot_duration(shot),
            dub_paths=dubs_by_shot.get(shot.get("id"), []),
            dialogue_lines=dialogue_lines,
        ))
    return clips


async def _resolve_bgm(render: dict) -> Path | None:
    source = render.get("bgm_source") or "none"
    if source == "none":
        return None
    owner = render["owner"]
    project_id = render["project_id"]
    ref_id = render.get("bgm_ref_id")
    if not isinstance(ref_id, str) or not ref_id:
        raise render_engine.RenderError("bgm_unavailable", "配乐素材不存在或不可用")
    if source == "song":
        from song import media as song_media
        async with store.connection() as db:
            has_table = await store._one(
                db, "SELECT 1 AS hit FROM sqlite_master WHERE type='table' AND name='song_versions'")
            row = None
            if has_table is not None:
                row = await store._one(
                    db,
                    """SELECT id, owner_username, status, audio_rel_path FROM song_versions
                       WHERE id=? AND owner_username=? AND status='succeeded'""",
                    (ref_id, owner),
                )
        if row is None:
            raise render_engine.RenderError("bgm_unavailable", "配乐歌曲不存在或不可用")
        audio_rel = row.get("audio_rel_path")
        if not isinstance(audio_rel, str) or not audio_rel:
            raise render_engine.RenderError("bgm_unavailable", "配乐歌曲音频文件不可用")
        path = song_media.safe_audio_path(audio_rel)
        if path is None or not path.is_file():
            raise render_engine.RenderError("bgm_unavailable", "配乐歌曲音频文件不可用")
        return path
    if source == "upload":
        try:
            asset = await store.get_asset(ref_id, owner)
        except HTTPException as exc:
            raise render_engine.RenderError("bgm_unavailable", "配乐素材不存在或不可用") from exc
        if asset.get("project_id") != project_id or asset.get("kind") != "audio" \
                or asset.get("archived"):
            raise render_engine.RenderError("bgm_unavailable", "配乐素材不存在或不可用")
        try:
            path = storage.resolve_asset_path(asset)
        except (HTTPException, OSError, ValueError) as exc:
            raise render_engine.RenderError("bgm_unavailable", "配乐文件不可用") from exc
        if not path.is_file():
            raise render_engine.RenderError("bgm_unavailable", "配乐文件不可用")
        return path
    raise render_engine.RenderError("bgm_unavailable", "配乐来源无效")


async def _rel_path_referenced(rel_path: str) -> bool:
    try:
        async with store.connection() as db:
            row = await store._one(
                db, "SELECT id FROM studio_assets WHERE rel_path=? LIMIT 1", (rel_path,))
    except Exception:
        return True
    return row is not None


async def _discard_unreferenced(rel_path: str | None) -> None:
    if not isinstance(rel_path, str) or not rel_path:
        return
    if await _rel_path_referenced(rel_path):
        return
    try:
        await asyncio.to_thread(storage.discard_file, rel_path)
    except Exception:
        pass


async def _cleanup_failed_save(owner: str, asset_id: str | None,
                               saved_video: dict | None, saved_sub: dict | None) -> None:
    if asset_id is not None:
        try:
            async with store.connection(transaction=True) as db:
                await db.execute(
                    "DELETE FROM studio_assets WHERE id=? AND owner=?", (asset_id, owner))
        except Exception:
            pass
    for saved in (saved_video, saved_sub):
        if isinstance(saved, dict):
            await _discard_unreferenced(saved.get("rel_path"))


async def _persist_render_params(render_id: str, owner: str, params: dict) -> bool:
    payload = store._json(params)
    async with store.connection(transaction=True) as db:
        async with db.execute(
            """UPDATE studio_renders SET params_json=?
               WHERE id=? AND owner=? AND status='succeeded'""",
            (payload, render_id, owner),
        ) as cursor:
            return cursor.rowcount == 1


def _storyboard_tags(storyboard: dict) -> dict:
    tags = storyboard.get("tags")
    if isinstance(tags, dict):
        return tags
    raw = storyboard.get("tags_json")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw or "{}")
        except (TypeError, ValueError):
            parsed = {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


async def _record_stats_once(render_id: str, owner: str, storyboard: dict,
                             shots: list[dict], params: dict) -> None:
    """WO3e 节奏统计：同一分镜首次成片累计一次集数，重渲不重复计集。"""
    try:
        scene_type = _storyboard_tags(storyboard).get("scene_type")
        if scene_type not in director_kb.schema.CONTENT_SCENE_TYPES:
            return
        storyboard_id = storyboard.get("id")
        async with store.connection() as db:
            rows = await store._many(
                db,
                """SELECT id, params_json FROM studio_renders
                   WHERE storyboard_id=? AND owner=? AND status='succeeded'""",
                (storyboard_id, owner),
            )
        already_recorded = False
        for row in rows:
            row_params = _render_params(row)
            if row_params.get("stats_recorded") is True:
                already_recorded = True
                break
        if already_recorded:
            return
        try:
            await director_kb.stats.accumulate(owner, {scene_type: shots})
        except Exception as exc:
            logger.warning(
                "WO3e stats accumulate failed for render %s (%s)", render_id, type(exc).__name__)
            failed_params = dict(params)
            warning_list = list(failed_params.get("warnings") or [])
            warning_list.append("节奏统计累计失败，不影响成片；可稍后重试或手动核对")
            failed_params["warnings"] = warning_list
            params["warnings"] = warning_list
            try:
                await _persist_render_params(render_id, owner, failed_params)
            except Exception as persist_exc:
                logger.error("studio render %s stats warning persist failed (%s)",
                             render_id, type(persist_exc).__name__)
            return
        recorded_params = dict(params)
        recorded_params["stats_recorded"] = True
        try:
            await _persist_render_params(render_id, owner, recorded_params)
        except Exception as exc:
            logger.error("studio render %s stats flag persist failed (%s)",
                         render_id, type(exc).__name__)
    except Exception as exc:
        logger.error("WO3e stats step failed for render %s (%s)", render_id, type(exc).__name__)


async def execute_render(render_id: str) -> bool:
    async with store.connection() as db:
        initial = await store._one(db, "SELECT * FROM studio_renders WHERE id=?", (render_id,))
    if initial is None or initial.get("status") != "queued":
        return False
    cancel_event = _CANCEL_EVENTS.get(render_id)
    if cancel_event is None:
        cancel_event = asyncio.Event()
        _CANCEL_EVENTS[render_id] = cancel_event
    async with _semaphore():
        async with store.connection() as db:
            current = await store._one(db, "SELECT * FROM studio_renders WHERE id=?", (render_id,))
        if current is None or current.get("status") != "queued":
            return False
        owner = current["owner"]
        if cancel_event.is_set():
            await _mark_terminal_quiet(
                render_id, owner, "cancelled", "cancelled", "本地合成已取消",
                from_statuses=("queued",))
            return False
        async with store.connection(transaction=True) as db:
            now = store.utcnow()
            async with db.execute(
                """UPDATE studio_renders SET status='running', error_code=NULL,
                   error_message=NULL, updated_at=?
                   WHERE id=? AND status='queued'""",
                (now, render_id),
            ) as cursor:
                cas_ok = cursor.rowcount == 1
        if not cas_ok:
            return False
        render = current
        try:
            params = _render_params(render)
            if cancel_event.is_set():
                raise render_engine.RenderCancelledError()
            project = await _load_project(render)
            storyboard = await _load_storyboard(render)
            try:
                shots = await storyboard_store.list_shots(
                    render["storyboard_id"], owner)
            except HTTPException as exc:
                raise render_engine.RenderError("source_unavailable", "分镜镜头不可用") from exc
            if not shots:
                raise render_engine.RenderError("source_unavailable", "分镜没有可用镜头")
            clips = await _build_clips(render, shots)
            bgm_path = await _resolve_bgm(render)
            aspect = storyboard.get("aspect") or project.get("aspect") or "16:9"
            resolution = params.get("resolution") or "720P"
            transition = params.get("transition") or "cut"
            raw_transition_s = params.get("transition_s")
            transition_s = 0.3 if raw_transition_s is None else raw_transition_s
            include_shot_audio = params.get("include_shot_audio", True)
            shot_audio_volume = params.get("shot_audio_volume", 1.0)
            include_dubbing = params.get("include_dubbing", True)
            dubbing_volume = params.get("dubbing_volume", 1.0)
            bgm_loop = params.get("bgm_loop", True)
            subtitle_style = render.get("subtitle_style") or "default"
            subtitle_overrides = params.get("subtitle_overrides")
            bgm_volume = render.get("bgm_volume")
            if bgm_volume is None:
                bgm_volume = 0.18
            raw_timeout = params.get("timeout_s", 300.0)
            timeout_s = 300.0 if raw_timeout is None else float(raw_timeout)
            with tempfile.TemporaryDirectory(prefix="fiona-render-") as tmpdir:
                result = await render_engine.render_episode(
                    clips=clips,
                    aspect=aspect,
                    resolution=resolution,
                    transition=transition,
                    transition_s=transition_s,
                    include_shot_audio=include_shot_audio,
                    shot_audio_volume=shot_audio_volume,
                    include_dubbing=include_dubbing,
                    dubbing_volume=dubbing_volume,
                    bgm_path=bgm_path,
                    bgm_volume=bgm_volume,
                    bgm_loop=bgm_loop,
                    subtitle_style=subtitle_style,
                    subtitle_cues=subtitle_overrides,
                    work_dir=Path(tmpdir),
                    cancel_event=cancel_event,
                    timeout_s=timeout_s,
                )
                if cancel_event.is_set():
                    raise render_engine.RenderCancelledError()
                saved_video = None
                saved_sub = None
                asset_id = None
                try:
                    saved_video = await asyncio.to_thread(
                        storage.save_render_video, render["project_id"], render_id,
                        result.video_path)
                    subtitle_asset_id = None
                    if result.srt_text:
                        saved_sub = await asyncio.to_thread(
                            storage.save_subtitle, render["project_id"], render_id,
                            result.srt_text)
                        subtitle_asset_id = f"srt:{render_id}"
                        params["subtitle_rel_path"] = saved_sub["rel_path"]
                    params["warnings"] = list(result.warnings)
                    params["effective_subtitle_style"] = result.effective_subtitle_style
                    params["resolution"] = resolution
                    params["transition"] = transition
                    params["stats_recorded"] = False
                    asset_fields = {
                        **saved_video,
                        "kind": "video",
                        "source": "generated",
                        "item_id": render_id,
                        "version_no": 1,
                        "role": "render",
                        "width": saved_video.get("width"),
                        "height": saved_video.get("height"),
                        "duration_s": saved_video.get("duration_s"),
                        "fps": saved_video.get("fps"),
                        "has_audio": int(bool(saved_video.get("has_audio"))),
                        "meta": saved_video.get("meta") or {"mime_type": "video/mp4"},
                    }
                    async with store.connection(transaction=True) as db:
                        asset = await store._create_asset(
                            db, owner, render["project_id"], asset_fields)
                    asset_id = asset["id"]
                    await storyboard_store.update_render_status(
                        render_id, owner, status="succeeded",
                        video_asset_id=asset_id,
                        subtitle_asset_id=subtitle_asset_id,
                        duration_s=result.duration_s,
                        params=params,
                    )
                except BaseException:
                    await _cleanup_failed_save(owner, asset_id, saved_video, saved_sub)
                    raise
            await _record_stats_once(render_id, owner, storyboard, shots, params)
            return True
        except render_engine.RenderCancelledError:
            await _mark_terminal_quiet(
                render_id, owner, "cancelled", "cancelled", "本地合成已取消")
            return False
        except render_engine.RenderError as exc:
            await _mark_terminal_quiet(render_id, owner, "failed", exc.code, exc.message)
            return False
        except asyncio.CancelledError:
            try:
                await asyncio.shield(_mark_terminal_quiet(
                    render_id, owner, "cancelled", "cancelled", "本地合成已取消"))
            except Exception:
                pass
            raise
        except Exception as exc:
            logger.error("studio render %s failed (%s)", render_id, type(exc).__name__)
            await _mark_terminal_quiet(
                render_id, owner, "failed", "render_failed", "本地合成失败，请稍后重试")
            return False
