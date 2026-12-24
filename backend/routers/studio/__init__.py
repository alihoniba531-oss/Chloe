"""短片工作室 API 路由包。"""
from fastapi import APIRouter

from ._common import _guarded, _public_asset, _public_job
from . import projects, breakdown, casting, kb, clips, storyboard, assembly

router = APIRouter(prefix="/studio", tags=["studio"])
router.include_router(projects.router)
router.include_router(breakdown.router)
router.include_router(casting.router)
router.include_router(kb.router)
router.include_router(clips.router)
router.include_router(storyboard.router)
router.include_router(assembly.router)

__all__ = ["router", "_public_asset", "_public_job", "_guarded"]
