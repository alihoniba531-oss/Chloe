"""工作室导演拆解、圣经、分集、脑爆与拆解导出路由。"""
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from studio import brain_jobs, breakdown_plan
from studio.gate import studio_user

from ._common import (
    BibleCreateBody,
    BibleFields,
    BibleMergeBody,
    BrainTrialBody,
    BreakdownQuoteBody,
    BreakdownRetryQuoteBody,
    BreakdownStartBody,
    EpisodeOperationBody,
    PlanApproveBody,
    SynopsisBody,
    _public_job,
)


router = APIRouter()


@router.get("/brain/providers")
async def brain_providers(user: str = Depends(studio_user)):
    from studio.brain import provider_options
    return await provider_options(user)


@router.post("/projects/{pid}/breakdown/quote")
async def quote_breakdown(pid: str, body: BreakdownQuoteBody, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.quote(pid, user, body.target_episodes,
                                 episode_seconds_min=body.episode_seconds_min,
                                 episode_seconds_max=body.episode_seconds_max)


@router.post("/projects/{pid}/breakdown/start")
async def start_breakdown(pid: str, body: BreakdownStartBody, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.start(pid, user, body.quote_id)


@router.post("/projects/{pid}/breakdown/continue/quote")
async def continue_quote_breakdown(pid: str, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.continue_quote(pid, user)


@router.post("/projects/{pid}/breakdown/continue/start")
async def continue_start_breakdown(pid: str, body: BreakdownStartBody, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.continue_start(pid, user, body.quote_id)


@router.get("/projects/{pid}/breakdown")
async def current_breakdown(pid: str, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.get_current(pid, user)


@router.patch("/projects/{pid}/breakdown")
@router.patch("/projects/{pid}/breakdown/synopsis")
async def patch_breakdown(pid: str, body: SynopsisBody, user: str = Depends(studio_user)):
    return await breakdown_plan.patch_synopsis(pid, user, body.synopsis)


@router.post("/breakdowns/{bid}/chunks/{cid}/retry/quote")
async def quote_retry_breakdown(bid: str, cid: str, body: BreakdownRetryQuoteBody, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.retry_quote(bid, cid, user, body.provider)


@router.post("/breakdowns/{bid}/chunks/{cid}/retry")
async def retry_breakdown(bid: str, cid: str, body: BreakdownStartBody, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.retry(bid, cid, user, body.quote_id)


@router.post("/breakdowns/{bid}/cancel")
async def cancel_breakdown(bid: str, user: str = Depends(studio_user)):
    from studio import breakdown
    return await breakdown.cancel(bid, user)


@router.get("/projects/{pid}/bible")
async def breakdown_bible(pid: str, kind: Literal["character", "location", "prop"] | None = None,
                          user: str = Depends(studio_user)):
    return await breakdown_plan.list_bible(pid, user, kind)


@router.patch("/bible/{item_id}")
async def patch_breakdown_bible(item_id: str, body: BibleFields, user: str = Depends(studio_user)):
    return await breakdown_plan.patch_bible(item_id, user, body.model_dump(exclude_unset=True, exclude_none=True))


@router.post("/bible/merge")
async def merge_breakdown_bible(body: BibleMergeBody, user: str = Depends(studio_user)):
    return await breakdown_plan.merge_bible(user, body.keep_id, body.merge_ids)


@router.post("/bible", status_code=201)
async def create_breakdown_bible(body: BibleCreateBody, user: str = Depends(studio_user)):
    return await breakdown_plan.create_bible(user, body.model_dump(exclude_none=True))


@router.delete("/bible/{item_id}")
async def archive_breakdown_bible(item_id: str, user: str = Depends(studio_user)):
    return await breakdown_plan.archive_bible(item_id, user)


@router.get("/projects/{pid}/episodes")
async def breakdown_episodes(pid: str, user: str = Depends(studio_user)):
    return await breakdown_plan.get_episodes(pid, user)


@router.post("/projects/{pid}/episodes/ops")
async def operate_breakdown_episodes(pid: str, body: EpisodeOperationBody, user: str = Depends(studio_user)):
    data = body.model_dump(exclude_unset=True)
    if body.fields is not None:
        data['fields'] = body.fields.model_dump(exclude_unset=True)
    return await breakdown_plan.operate_episodes(pid, user, data)


@router.post("/projects/{pid}/episodes/approve")
async def approve_breakdown_episodes(pid: str, body: PlanApproveBody, user: str = Depends(studio_user)):
    return await breakdown_plan.approve(pid, user, body.expected_revision)


@router.get("/projects/{pid}/breakdown/export")
async def export_breakdown(pid: str, user: str = Depends(studio_user)):
    title, markdown = await breakdown_plan.export_markdown(pid, user)
    return Response(markdown, media_type='text/markdown', headers={
        'Content-Disposition': "attachment; filename*=UTF-8''" + quote(title + '-拆解与分集.md', safe=''),
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post("/projects/{pid}/brain/quote")
async def quote_brain(pid: str, body: BrainTrialBody, user: str = Depends(studio_user)):
    return await brain_jobs.quote_trial(pid, user, body.text, body.tasks, body.providers)


@router.post("/projects/{pid}/brain/trial")
async def trial_brain(pid: str, body: BrainTrialBody, user: str = Depends(studio_user)):
    result = await brain_jobs.start_trial(pid, user, body.text, body.tasks, body.providers)
    return {**result, "jobs": [_public_job(job) for job in result["jobs"]]}


@router.get("/projects/{pid}/brain/groups/{group_id}")
async def brain_group(pid: str, group_id: str, user: str = Depends(studio_user)):
    result = await brain_jobs.group(pid, user, group_id)
    return {**result, "jobs": [_public_job(job) for job in result["jobs"]]}
