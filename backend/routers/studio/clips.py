"""工作室片段报价、任务确认与视频任务路由。"""
import asyncio

from fastapi import APIRouter, Depends, HTTPException

from studio import pricing, storage, store
from studio.gate import PRIVATE_HEADERS, studio_user

from ._common import LinkTaskBody, QuoteBody, ReleaseBody, _public_job


router = APIRouter()


@router.post("/projects/{pid}/clips/quote")
async def quote_clip(pid: str, body: QuoteBody, user: str = Depends(studio_user)):
    await store.get_project(pid, user)
    asset = await store.get_asset(body.first_frame_asset_id, user)
    if asset["project_id"] != pid or asset["kind"] != "image":
        raise HTTPException(404, "Not Found", headers=PRIVATE_HEADERS)
    params = pricing.normalize_params(body.model_dump(exclude_none=True))
    if params["provider"] == "wan":
        await asyncio.to_thread(storage.validate_wan_image, asset)
    return await store.create_quote(user, pid, params)


@router.post("/quotes/{qid}/confirm")
async def confirm_quote(qid: str, user: str = Depends(studio_user)):
    return [_public_job(job) for job in await store.confirm_quote(qid, user)]


@router.get("/projects/{pid}/jobs")
async def project_jobs(pid: str, user: str = Depends(studio_user)):
    await store.get_project(pid, user)
    return [_public_job(job) for job in await store.list_jobs(pid, user)]


@router.get("/jobs/{jid}")
async def job_detail(jid: str, user: str = Depends(studio_user)):
    return _public_job(await store.get_job(jid, user))


@router.post("/jobs/{jid}/cancel")
async def cancel_job(jid: str, user: str = Depends(studio_user)):
    return _public_job(await store.cancel_job(jid, user))


@router.post("/jobs/{jid}/recheck")
async def recheck_job(jid: str, user: str = Depends(studio_user)):
    return _public_job(await store.recheck_job(jid, user))


@router.post("/jobs/{jid}/link-task")
async def link_task(jid: str, body: LinkTaskBody, user: str = Depends(studio_user)):
    return _public_job(await store.link_task(jid, user, body.task_id))


@router.post("/jobs/{jid}/release")
async def release_job(jid: str, body: ReleaseBody, user: str = Depends(studio_user)):
    return _public_job(await store.release_job(jid, user, body.not_charged, body.note))
