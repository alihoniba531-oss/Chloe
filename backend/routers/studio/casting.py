"""工作室 WO3d 定妆（G1）、风格、外观、声线与分集就绪度路由。"""
from fastapi import APIRouter, Depends, Path

from studio import casting
from studio.gate import studio_user

from ._common import (
    AuditionBody,
    CastingApproveBody,
    CastingItemPatchBody,
    CastingSetupBody,
    CastingStartBody,
    CastingStyleBody,
    LooksQuoteBody,
    SheetsQuoteBody,
    VoiceApproveBody,
    _guarded,
)


router = APIRouter()


@router.get("/projects/{pid}/episodes/{episode_no}/g1")
async def episode_g1(pid: str, episode_no: int = Path(ge=1), user: str = Depends(studio_user)):
    return await _guarded(casting.episode_g1_readiness, pid, user, episode_no)


@router.get("/projects/{pid}/casting/episodes-readiness")
async def casting_episodes_readiness(pid: str, user: str = Depends(studio_user)):
    return await _guarded(casting.all_episodes_g1_readiness, pid, user)


@router.get("/projects/{pid}/casting")
async def casting_state(pid: str, user: str = Depends(studio_user)):
    return await _guarded(casting.state, pid, user)


@router.put("/projects/{pid}/casting/setup")
async def casting_setup(pid: str, body: CastingSetupBody, user: str = Depends(studio_user)):
    return await _guarded(casting.put_setup, pid, user, **body.model_dump())


@router.post("/projects/{pid}/casting/style/quote")
async def casting_style_quote(pid: str, user: str = Depends(studio_user)):
    return await _guarded(casting.quote_style, pid, user)


@router.post("/projects/{pid}/casting/style/start")
async def casting_style_start(pid: str, body: CastingStartBody, user: str = Depends(studio_user)):
    return await _guarded(casting.start_style, pid, user, body.quote_id)


@router.put("/projects/{pid}/casting/style")
async def casting_put_style(pid: str, body: CastingStyleBody, user: str = Depends(studio_user)):
    custom = body.custom.model_dump() if body.custom is not None else None
    return await _guarded(casting.put_style, pid, user, realism=body.realism,
                          proposal_index=body.proposal_index, custom=custom)


@router.post("/projects/{pid}/casting/looks/quote")
async def casting_looks_quote(pid: str, body: LooksQuoteBody, user: str = Depends(studio_user)):
    return await _guarded(casting.quote_looks, pid, user, body.item_ids)


@router.post("/projects/{pid}/casting/looks/start")
async def casting_looks_start(pid: str, body: CastingStartBody, user: str = Depends(studio_user)):
    return await _guarded(casting.start_looks, pid, user, body.quote_id)


@router.patch("/casting/items/{item_id}")
async def casting_patch_item(item_id: str, body: CastingItemPatchBody, user: str = Depends(studio_user)):
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    return await _guarded(casting.patch_item, item_id, user, data)


@router.post("/casting/items/{item_id}/approve")
async def casting_approve_item(item_id: str, body: CastingApproveBody, user: str = Depends(studio_user)):
    return await _guarded(casting.approve_item, item_id, user, body.asset_id)


@router.post("/casting/items/{item_id}/skip")
async def casting_skip_item(item_id: str, user: str = Depends(studio_user)):
    return await _guarded(casting.set_status, item_id, user, "skipped")


@router.post("/casting/items/{item_id}/reopen")
async def casting_reopen_item(item_id: str, user: str = Depends(studio_user)):
    return await _guarded(casting.set_status, item_id, user, "pending")


@router.post("/casting/items/{item_id}/voice/approve")
async def casting_approve_voice(item_id: str, body: VoiceApproveBody, user: str = Depends(studio_user)):
    return await _guarded(casting.approve_voice, item_id, user, body.asset_id, baseline=body.baseline)


@router.post("/casting/assets/{asset_id}/archive")
async def casting_archive_asset(asset_id: str, user: str = Depends(studio_user)):
    return await _guarded(casting.archive_asset, asset_id, user)


@router.post("/projects/{pid}/casting/sheets/quote")
async def casting_sheets_quote(pid: str, body: SheetsQuoteBody, user: str = Depends(studio_user)):
    return await _guarded(casting.quote_sheets, pid, user, [item.model_dump() for item in body.items])


@router.post("/projects/{pid}/casting/sheets/start")
async def casting_sheets_start(pid: str, body: CastingStartBody, user: str = Depends(studio_user)):
    return await _guarded(casting.start_sheets, pid, user, body.quote_id)


@router.post("/projects/{pid}/casting/voices/audition")
async def casting_audition(pid: str, body: AuditionBody, user: str = Depends(studio_user)):
    return await _guarded(casting.audition, pid, user, item_id=body.item_id, text=body.text,
                          variants=[variant.model_dump() for variant in body.variants])


@router.get("/casting/voice-catalog")
async def casting_voice_catalog(user: str = Depends(studio_user)):
    return casting.voice_catalog()
