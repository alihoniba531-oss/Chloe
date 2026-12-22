"""工作室访问门禁、项目、来源、素材与通知路由。"""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile

from studio import breakdown_plan, sources, spend, storage, store
from studio.config import get_settings
from studio.gate import PRIVATE_HEADERS, studio_user

from ._common import (
    BrainProjectBody,
    ExchangeProjectBody,
    NovelProjectBody,
    ProjectBody,
    SourceSyncBody,
    TextProjectBody,
    _guarded,
    _public_asset,
)


router = APIRouter()


@router.get("/access")
async def access(user: str = Depends(studio_user)):
    settings = get_settings()
    return {"enabled": True, "caps": {"daily_cny": settings.daily_cny,
            "max_quote_cny": settings.max_quote_cny,
            "brain_monthly_usd": settings.brain_monthly_usd,
            "brain_month_used_usd": float(await spend.brain_month_used(user)),
            "inflight": {"wan": settings.max_inflight_wan, "seedance": settings.max_inflight_seedance}},
            "today": await spend.today()}


@router.get("/sources/novels")
async def source_novels(user: str = Depends(studio_user)):
    return await sources.list_candidates(user)


@router.get("/sources/novels/search")
async def search_source_novels(q: str = Query(min_length=1, max_length=200), user: str = Depends(studio_user)):
    if not q.strip():
        raise HTTPException(422, "书名不能为空")
    return await sources.find_candidates(user, q)


@router.get("/sources/exchanges")
async def source_exchanges(user: str = Depends(studio_user)):
    return await sources.list_exchanges(user)


@router.post("/projects/from-novel", status_code=201)
async def project_from_novel(body: NovelProjectBody, user: str = Depends(studio_user)):
    return await sources.create_novel_project(user, body.book_id, body.title, body.aspect)


@router.post("/projects/from-text", status_code=201)
async def project_from_text(request: Request, user: str = Depends(studio_user)):
    # 先过作者门禁再解析表单；禁止未知字段，与 JSON 请求模型的 extra=forbid 一致。
    async with request.form(max_files=1, max_fields=5, max_part_size=8_000_000) as form:
        if set(form) - {"title", "aspect", "kind", "file", "text"} or any(len(form.getlist(key)) != 1 for key in form):
            raise HTTPException(422, "作品表单包含未知或重复字段")
        from pydantic import ValidationError
        try:
            body = TextProjectBody.model_validate({key: form[key] for key in ("title", "aspect", "kind", "text") if key in form})
        except ValidationError:
            raise HTTPException(422, "作品标题、画幅或来源格式无效") from None
        if body.kind == "upload":
            file = form.get("file")
            if not hasattr(file, "read") or body.text is not None:
                raise HTTPException(422, "请上传一个作品文件")
            raw = await file.read(sources.MAX_UPLOAD_BYTES + 1)
            filename = file.filename
        else:
            if "file" in form or body.text is None:
                raise HTTPException(422, "请粘贴作品文本")
            raw, filename = body.text, None
        return await sources.create_text_project(user, body.kind, body.title, raw, filename, body.aspect)


@router.post("/projects/from-exchange", status_code=201)
async def project_from_exchange(body: ExchangeProjectBody, user: str = Depends(studio_user)):
    return await sources.create_exchange_project(user, body.exchange_id, body.title, body.aspect)


@router.get("/projects/{pid}/source")
async def project_source(pid: str, user: str = Depends(studio_user)):
    return await sources.source_status(user, pid)


@router.post("/projects/{pid}/source/sync")
async def sync_project_source(pid: str, body: SourceSyncBody, user: str = Depends(studio_user)):
    return await sources.sync_source(user, pid, body.expected_no)


@router.post("/projects", status_code=201)
async def create_project(body: ProjectBody, user: str = Depends(studio_user)):
    return await store.create_project(user, body.title, body.aspect)


@router.get("/projects")
async def projects(user: str = Depends(studio_user)):
    return await store.list_projects(user)


@router.get("/projects/{pid}")
async def project_detail(pid: str, user: str = Depends(studio_user)):
    try:
        return await store.get_project(pid, user)
    except HTTPException as exc:
        raise HTTPException(exc.status_code, exc.detail, headers=PRIVATE_HEADERS) from None


@router.patch("/projects/{pid}")
async def patch_project(pid: str, body: BrainProjectBody, user: str = Depends(studio_user)):
    return await breakdown_plan.patch_project(pid, user, body.model_dump(exclude_unset=True, exclude_none=True))


@router.delete("/projects/{pid}")
async def delete_project(pid: str, user: str = Depends(studio_user)):
    result = await _guarded(store.delete_project, pid, user)
    return {"deleted": True, "project_id": pid, "files_cleaned": bool(result["files_cleaned"])}


@router.get("/projects/{pid}/assets")
async def project_assets(pid: str, user: str = Depends(studio_user)):
    try:
        return [_public_asset(asset) for asset in await store.list_assets(pid, user)]
    except HTTPException as exc:
        raise HTTPException(exc.status_code, exc.detail, headers=PRIVATE_HEADERS) from None


@router.post("/projects/{pid}/assets", status_code=201)
async def upload_asset(pid: str, file: UploadFile, user: str = Depends(studio_user)):
    await store.get_project(pid, user)
    try:
        data = await file.read(storage.MAX_IMAGE_BYTES + 1)
    finally:
        await file.close()
    metadata = await asyncio.to_thread(storage.inspect_image, data)
    return _public_asset(await store.save_uploaded_asset(user, pid, data, metadata))


@router.get("/assets/{aid}/file")
async def asset_file(aid: str, user: str = Depends(studio_user)):
    asset = await store.get_asset(aid, user)
    return storage.asset_file_response(asset)


@router.get("/notices")
async def notices(after: int = Query(default=0, ge=0), user: str = Depends(studio_user)):
    import database
    return await database.list_studio_notices_with_content(user, after)
