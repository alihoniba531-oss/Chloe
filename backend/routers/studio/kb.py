"""工作室 WO3e 导演知识库、试拆、交叉审核与精选案例路由。"""
from fastapi import APIRouter, Depends, Query

from studio import kb_trial, store
from studio.gate import studio_user

from ._common import (
    BreakdownStartBody,
    ExemplarPatchBody,
    KbTrialQuoteBody,
    ReviewProviderBody,
    _guarded,
)


router = APIRouter()


@router.get("/kb/cards")
async def kb_cards(type: str | None = Query(default=None, max_length=20),
                   q: str | None = Query(default=None, max_length=200),
                   user: str = Depends(studio_user)):
    return await _guarded(kb_trial.list_cards, type=type, q=q)


@router.get("/kb/cards/{card_id}")
async def kb_card(card_id: str, user: str = Depends(studio_user)):
    return await _guarded(kb_trial.get_card, card_id)


@router.get("/kb/exemplars")
async def kb_exemplars(scene_type: str | None = Query(default=None, max_length=100),
                       kind: str | None = Query(default=None, max_length=10),
                       user: str = Depends(studio_user)):
    return await _guarded(kb_trial.list_exemplars, user, scene_type=scene_type, kind=kind)


@router.patch("/kb/exemplars/{exemplar_id}")
async def kb_patch_exemplar(exemplar_id: str, body: ExemplarPatchBody,
                            user: str = Depends(studio_user)):
    return await _guarded(kb_trial.patch_exemplar, user, exemplar_id,
                          body.model_dump(exclude_unset=True, exclude_none=True))


@router.get("/kb/stats")
async def kb_stats(user: str = Depends(studio_user)):
    return await _guarded(kb_trial.get_stats, user)


@router.post("/projects/{pid}/kb/trial/quote")
async def kb_trial_quote(pid: str, body: KbTrialQuoteBody, user: str = Depends(studio_user)):
    return await _guarded(kb_trial.quote, pid, user, body.scene_text, body.tags.model_dump(),
                          body.target_seconds, body.video_model, body.modes)


@router.post("/projects/{pid}/kb/trial/start")
async def kb_trial_start(pid: str, body: BreakdownStartBody, user: str = Depends(studio_user)):
    return await _guarded(kb_trial.start, pid, user, body.quote_id)


@router.get("/projects/{pid}/kb/trials/{trial_id}")
async def kb_trial_detail(pid: str, trial_id: str, user: str = Depends(studio_user)):
    return await _guarded(kb_trial.get_trial, pid, user, trial_id)


@router.get("/projects/{pid}/review-provider")
async def review_provider(pid: str, user: str = Depends(studio_user)):
    async def read():
        project = await store.get_project(pid, user)
        value = await kb_trial.get_review_provider(pid, user)
        return {"review_provider": value, "brain_provider": project["brain_provider"],
                "same_as_director": value == project["brain_provider"]}
    return await _guarded(read)


@router.patch("/projects/{pid}/review-provider")
async def patch_review_provider(pid: str, body: ReviewProviderBody,
                                user: str = Depends(studio_user)):
    async def write():
        value = await kb_trial.set_review_provider(pid, user, body.review_provider)
        project = await store.get_project(pid, user)
        return {"review_provider": value, "brain_provider": project["brain_provider"],
                "same_as_director": value == project["brain_provider"]}
    return await _guarded(write)
