"""工作室 WO4 分镜（③分镜）路由。"""
from fastapi import APIRouter, Depends, Path

from studio import storyboard as storyboard_service
from studio.gate import studio_user

from ._common import (
    StoryboardFrameQcQuoteBody,
    StoryboardKeyframesQuoteBody,
    StoryboardPlanQuoteBody,
    StoryboardSelectBody,
    StoryboardShotPatchBody,
    StoryboardShotRegenQuoteBody,
    StoryboardStartBody,
    StoryboardVideosQuoteBody,
    _guarded,
)


router = APIRouter()


@router.get("/projects/{pid}/storyboards")
async def storyboard_overview(pid: str, user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.list_overview, pid, user)


@router.get("/projects/{pid}/episodes/{episode_no}/storyboard")
async def episode_storyboard(pid: str, episode_no: int = Path(ge=1), user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.get_episode_storyboard, pid, user, episode_no)


@router.post("/projects/{pid}/episodes/{episode_no}/storyboard/quote")
async def storyboard_plan_quote(pid: str, body: StoryboardPlanQuoteBody, episode_no: int = Path(ge=1),
                                user: str = Depends(studio_user)):
    return await _guarded(
        storyboard_service.quote_plan, pid, user, episode_no,
        tags=body.tags.model_dump(), target_seconds=body.target_seconds,
        video_model=body.video_model, use_kb=body.use_kb, use_review=body.use_review)


@router.post("/projects/{pid}/episodes/{episode_no}/storyboard/start")
async def storyboard_plan_start(pid: str, body: StoryboardStartBody, episode_no: int = Path(ge=1),
                                user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.start_plan, pid, user, episode_no, body.quote_id)


@router.patch("/shots/{shot_id}")
async def storyboard_patch_shot(shot_id: str, body: StoryboardShotPatchBody, user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.patch_shot, shot_id, user,
                          body.model_dump(exclude_unset=True, exclude_none=True))


@router.post("/shots/{shot_id}/regenerate/quote")
async def storyboard_shot_regen_quote(shot_id: str, body: StoryboardShotRegenQuoteBody,
                                      user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.quote_shot_regen, shot_id, user,
                          instruction=body.instruction, use_kb=body.use_kb)


@router.post("/shots/{shot_id}/regenerate/start")
async def storyboard_shot_regen_start(shot_id: str, body: StoryboardStartBody,
                                      user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.start_shot_regen, shot_id, user, body.quote_id)


@router.post("/shots/{shot_id}/keyframe/select")
async def storyboard_select_keyframe(shot_id: str, body: StoryboardSelectBody,
                                     user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.select_keyframe, shot_id, user, body.asset_id)


@router.post("/storyboards/{storyboard_id}/keyframes/quote")
async def storyboard_keyframes_quote(storyboard_id: str, body: StoryboardKeyframesQuoteBody,
                                     user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.quote_keyframes, storyboard_id, user,
                          [item.model_dump() for item in body.items])


@router.post("/storyboards/{storyboard_id}/keyframes/start")
async def storyboard_keyframes_start(storyboard_id: str, body: StoryboardStartBody,
                                     user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.start_keyframes, storyboard_id, user, body.quote_id)


@router.post("/storyboards/{storyboard_id}/frame-qc/quote")
async def storyboard_frame_qc_quote(storyboard_id: str, body: StoryboardFrameQcQuoteBody,
                                    user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.quote_frame_qc, storyboard_id, user, body.shot_ids)


@router.post("/storyboards/{storyboard_id}/frame-qc/start")
async def storyboard_frame_qc_start(storyboard_id: str, body: StoryboardStartBody,
                                    user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.start_frame_qc, storyboard_id, user, body.quote_id)


@router.post("/storyboards/{storyboard_id}/videos/quote")
async def storyboard_videos_quote(storyboard_id: str, body: StoryboardVideosQuoteBody,
                                  user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.quote_videos, storyboard_id, user,
                          shot_ids=body.shot_ids, provider=body.provider,
                          resolution=body.resolution, audio=body.audio)


@router.post("/storyboards/{storyboard_id}/videos/start")
async def storyboard_videos_start(storyboard_id: str, body: StoryboardStartBody,
                                  user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.start_videos, storyboard_id, user, body.quote_id)


@router.post("/storyboards/{storyboard_id}/approve")
async def storyboard_approve(storyboard_id: str, user: str = Depends(studio_user)):
    return await _guarded(storyboard_service.approve_storyboard, storyboard_id, user)
