"""工作室 WO5 成片（⑤成片）路由：配音、BGM、渲染与下载。"""
from fastapi import APIRouter, Depends, Path, Query, UploadFile

from studio import assembly as assembly_service
from studio import storage
from studio.gate import studio_user

from ._common import (
    AssemblyDubbingQuoteBody,
    AssemblyDubbingSelectBody,
    AssemblyRenderCreateBody,
    StoryboardStartBody,
    _guarded,
)


router = APIRouter()


@router.get("/projects/{pid}/assembly")
async def assembly_overview(pid: str, user: str = Depends(studio_user)):
    return await _guarded(assembly_service.list_overview, pid, user)


@router.get("/projects/{pid}/episodes/{episode_no}/assembly")
async def episode_assembly(pid: str, episode_no: int = Path(ge=1),
                           user: str = Depends(studio_user)):
    return await _guarded(assembly_service.get_episode_assembly, pid, user, episode_no)


@router.post("/storyboards/{storyboard_id}/dubbing/quote")
async def assembly_dubbing_quote(storyboard_id: str, body: AssemblyDubbingQuoteBody,
                                 user: str = Depends(studio_user)):
    return await _guarded(
        assembly_service.quote_dubbing, storyboard_id, user,
        shot_ids=body.shot_ids, overwrite=body.overwrite)


@router.post("/storyboards/{storyboard_id}/dubbing/start")
async def assembly_dubbing_start(storyboard_id: str, body: StoryboardStartBody,
                                 user: str = Depends(studio_user)):
    return await _guarded(assembly_service.start_dubbing, storyboard_id, user, body.quote_id)


@router.post("/shots/{shot_id}/dubbing/select")
async def assembly_dubbing_select(shot_id: str, body: AssemblyDubbingSelectBody,
                                 user: str = Depends(studio_user)):
    return await _guarded(
        assembly_service.select_dubbing, shot_id, user,
        asset_id=body.asset_id, line_index=body.line_index)


@router.get("/projects/{pid}/bgm/songs")
async def assembly_bgm_songs(pid: str, user: str = Depends(studio_user)):
    return await _guarded(assembly_service.list_bgm_songs, pid, user)


@router.post("/projects/{pid}/bgm/upload")
async def assembly_bgm_upload(pid: str, file: UploadFile, user: str = Depends(studio_user)):
    filename = file.filename
    try:
        data = await file.read(storage.MAX_BGM_BYTES + 1)
    finally:
        await file.close()
    return await _guarded(assembly_service.upload_bgm, pid, user, data, filename)


@router.post("/storyboards/{storyboard_id}/renders")
async def assembly_create_render(storyboard_id: str, body: AssemblyRenderCreateBody,
                                 user: str = Depends(studio_user)):
    return await _guarded(
        assembly_service.create_render, storyboard_id, user, body.model_dump())


@router.get("/renders/{render_id}")
async def assembly_render_detail(render_id: str, user: str = Depends(studio_user)):
    return await _guarded(assembly_service.get_render, render_id, user)


@router.post("/renders/{render_id}/cancel")
async def assembly_render_cancel(render_id: str, user: str = Depends(studio_user)):
    return await _guarded(assembly_service.cancel_render, render_id, user)


@router.get("/renders/{render_id}/download")
async def assembly_render_download(render_id: str, user: str = Depends(studio_user)):
    return await _guarded(assembly_service.render_download_response, render_id, user)


@router.get("/renders/{render_id}/subtitle")
async def assembly_render_subtitle(render_id: str, fmt: str = Query(default="srt", alias="format"),
                                   user: str = Depends(studio_user)):
    return await _guarded(
        assembly_service.render_subtitle_response, render_id, user, fmt)
