"""Feature-gated REST API for user-owned external Streamable HTTP MCP connectors."""
from __future__ import annotations

import json
import anyio
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from auth_dep import get_current_user
from services import external_mcp_client, external_tools_store, tool_envelope

_HEADERS = {"Cache-Control": "private, no-store"}


def require_enabled():
    if not external_tools_store.external_tools_enabled():
        raise HTTPException(404, "Not Found", headers=_HEADERS)


router = APIRouter(
    prefix="/external-tools",
    tags=["external-tools"],
    dependencies=[Depends(require_enabled)],
)


class CreateServerRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=64)
    endpoint_url: str = Field(min_length=8, max_length=512)
    auth_type: str = Field(default="none")
    auth_header_name: str | None = None
    credential: str | None = None


class UpdateServerRequest(BaseModel):
    display_name: str | None = None
    endpoint_url: str | None = None
    auth_type: str | None = None
    auth_header_name: str | None = None
    credential: str | None = None
    enabled: bool | None = None


class ApproveToolRequest(BaseModel):
    enable: bool = True


def _err(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=message, headers=_HEADERS)


@router.get("/servers")
async def list_servers(user: str = Depends(get_current_user)):
    items = await external_tools_store.list_servers(user)
    return JSONResponse({"servers": items}, headers=_HEADERS)


@router.post("/servers", status_code=201)
async def create_server(body: CreateServerRequest, user: str = Depends(get_current_user)):
    try:
        server = await external_tools_store.create_server(
            user,
            display_name=body.display_name,
            endpoint_url=body.endpoint_url,
            auth_type=body.auth_type,
            auth_header_name=body.auth_header_name,
            credential=body.credential,
        )
    except external_tools_store.ExtMcpUnavailableError:
        raise _err(503, "外部工具加密密钥未配置") from None
    except external_mcp_client.UnsafeMcpUrlError:
        raise _err(400, "服务地址须为可公网访问的 HTTPS 地址（443 端口）") from None
    except ValueError as exc:
        if str(exc) == "user_not_found":
            raise _err(404, "账号不存在") from None
        raise _err(400, "连接配置无效") from None
    except sqlite3.IntegrityError:
        raise _err(409, "该连接地址已存在") from None
    return JSONResponse({"server": server}, status_code=201, headers=_HEADERS)


@router.patch("/servers/{server_id}")
async def update_server(server_id: str, body: UpdateServerRequest, user: str = Depends(get_current_user)):
    try:
        server = await external_tools_store.update_server(
            user,
            server_id,
            display_name=body.display_name,
            endpoint_url=body.endpoint_url,
            auth_type=body.auth_type,
            auth_header_name=body.auth_header_name,
            credential=body.credential,
            enabled=body.enabled,
        )
    except external_tools_store.ExtMcpUnavailableError:
        raise _err(503, "外部工具加密密钥未配置") from None
    except external_mcp_client.UnsafeMcpUrlError:
        raise _err(400, "服务地址须为可公网访问的 HTTPS 地址（443 端口）") from None
    except ValueError as exc:
        if str(exc) == "credential_reentry_required":
            raise _err(400, "更改服务地址或鉴权方式后须重新填写密钥") from None
        raise _err(400, "连接配置无效") from None
    except sqlite3.IntegrityError:
        raise _err(409, "该连接地址已存在") from None
    if server is None:
        raise _err(404, "未找到该连接")
    return JSONResponse({"server": server}, headers=_HEADERS)


@router.delete("/servers/{server_id}")
async def delete_server(server_id: str, user: str = Depends(get_current_user)):
    removed = await external_tools_store.delete_server(user, server_id)
    if not removed:
        raise _err(404, "未找到该连接")
    return JSONResponse({"deleted": True}, headers=_HEADERS)


@router.get("/servers/{server_id}/tools")
async def list_server_tools(server_id: str, user: str = Depends(get_current_user)):
    server = await external_tools_store.get_server_internal(user, server_id)
    if server is None:
        raise _err(404, "未找到该连接")
    tools = await external_tools_store.list_tools_for_server(user, server_id)
    return JSONResponse({"tools": tools}, headers=_HEADERS)


@router.post("/servers/{server_id}/discover")
async def discover_server(server_id: str, user: str = Depends(get_current_user)):
    server = await external_tools_store.get_server_internal(user, server_id)
    if server is None:
        raise _err(404, "未找到该连接")
    try:
        cred = external_tools_store.decrypt_credential(
            server["cred_ciphertext"],
            server["cred_key_id"],
            user,
            server["endpoint_url"],
            server["auth_type"],
            server["auth_header_name"],
        )
    except external_tools_store.ExtMcpUnavailableError:
        raise _err(503, "外部工具加密密钥未配置") from None
    except external_tools_store.ExtMcpNeedsReentryError:
        raise _err(409, "原有密钥已失效，请重新填写") from None

    auth_kw = {
        "auth_type": server["auth_type"],
        "auth_header_name": server["auth_header_name"],
        "credential": str(cred) if cred is not None else None,
    }
    init_resp = await external_mcp_client.initialize_session(server["endpoint_url"], **auth_kw)
    if not init_resp.get("ok"):
        raise _err(502, "暂时无法连接该外部服务")
    list_resp = await external_mcp_client.list_tools(
        server["endpoint_url"],
        session_id=init_resp.get("session_id"),
        **auth_kw,
    )
    if not list_resp.get("ok"):
        raise _err(502, "暂时无法读取可用能力列表")
    try:
        synced = await external_tools_store.sync_discovered_tools(
            user,
            server_id,
            server["slug"],
            list_resp.get("tools") or [],
            protocol_version=init_resp.get("protocol_version") or "",
            server_info_clean=init_resp.get("server_name") or "",
        )
    except sqlite3.IntegrityError:
        raise _err(409, "工具标识冲突，请调整连接名称后重试") from None
    return JSONResponse(synced, headers=_HEADERS)


@router.post("/servers/{server_id}/tools/{tool_name}/approve")
async def approve_tool(
    server_id: str,
    tool_name: str,
    body: ApproveToolRequest,
    user: str = Depends(get_current_user),
):
    try:
        tool = await external_tools_store.approve_tool(user, server_id, tool_name, enable=body.enable)
    except ValueError as exc:
        if str(exc) == "tool_forbidden":
            raise _err(403, "该能力涉及敏感权限，暂不支持开启") from None
        raise _err(400, "审批参数无效") from None
    if tool is None:
        raise _err(404, "未找到该能力")
    return JSONResponse({"tool": tool}, headers=_HEADERS)


@router.get("/cards/{card_id}")
async def get_card(card_id: str, user: str = Depends(get_current_user)):
    row = await external_tools_store.get_action_card(user, card_id)
    if row is None:
        raise _err(404, "未找到该操作卡")
    summary = json.loads(row["summary_json"] or "{}")
    summary["status"] = row["status"]
    summary["result_text"] = row["result_text"]
    return JSONResponse({"card": summary}, headers=_HEADERS)


@router.post("/cards/{card_id}/confirm")
async def confirm_card(card_id: str, user: str = Depends(get_current_user)):
    claimed, err = await external_tools_store.claim_action_card_for_execution(user, card_id)
    if err == "not_found":
        raise _err(404, "未找到该操作卡")
    if err == "replay":
        raise _err(409, "该操作卡已处理，不能重复执行")
    if err == "expired":
        raise _err(409, "该操作卡已过期，请重新发起")
    if err == "rug_pull":
        raise _err(409, "对方能力说明或范围已变更，已暂停执行，请重新审阅")
    if err:
        raise _err(409, "当前无法执行该操作")

    try:
        cred = external_tools_store.decrypt_credential(
            claimed["cred_ciphertext"],
            claimed["cred_key_id"],
            user,
            claimed["endpoint_url"],
            claimed["auth_type"],
            claimed["auth_header_name"],
        )
    except (external_tools_store.ExtMcpUnavailableError, external_tools_store.ExtMcpNeedsReentryError):
        await external_tools_store.finalize_action_card(user, card_id, "failed", "连接凭据不可用，请到设置页检查")
        raise _err(409, "连接凭据不可用，请到设置页检查") from None

    args = json.loads(claimed["args_json"] or "{}")
    try:
        resp = await external_mcp_client.call_tool(
            claimed["endpoint_url"],
            claimed["raw_name"],
            args,
            auth_type=claimed["auth_type"],
            auth_header_name=claimed["auth_header_name"],
            credential=str(cred) if cred is not None else None,
        )
    except Exception as exc:
        safe_msg = tool_envelope.sanitize_tool_error(claimed["namespaced_name"], type(exc).__name__)
        with anyio.CancelScope(shield=True):
            await external_tools_store.finalize_action_card(user, card_id, "failed", safe_msg)
        return JSONResponse({"status": "failed", "result_text": safe_msg}, headers=_HEADERS)
    except BaseException:
        with anyio.CancelScope(shield=True):
            await external_tools_store.finalize_action_card(user, card_id, "failed", "连接中断，请核对外部状态后再试")
        raise
    if not resp.get("ok"):
        safe_msg = tool_envelope.sanitize_tool_error(claimed["namespaced_name"], resp.get("error") or "failed")
        await external_tools_store.finalize_action_card(user, card_id, "failed", safe_msg)
        return JSONResponse({"status": "failed", "result_text": safe_msg}, headers=_HEADERS)
    wrapped = tool_envelope.wrap_tool_output(claimed["namespaced_name"], resp.get("text") or "", untrusted=True)
    await external_tools_store.finalize_action_card(user, card_id, "executed", wrapped)
    return JSONResponse({"status": "executed", "result_text": wrapped}, headers=_HEADERS)


@router.post("/cards/{card_id}/cancel")
async def cancel_card(card_id: str, user: str = Depends(get_current_user)):
    ok, reason = await external_tools_store.cancel_action_card(user, card_id)
    if reason == "not_found":
        raise _err(404, "未找到该操作卡")
    if not ok:
        raise _err(409, "该操作卡已处理")
    return JSONResponse({"status": "cancelled"}, headers=_HEADERS)


@router.get("/conversations/{conversation_id}/cards")
async def list_conversation_cards(
    conversation_id: str,
    limit: int = 20,
    user: str = Depends(get_current_user),
):
    safe_limit = max(1, min(limit, 50))
    cards = await external_tools_store.list_action_cards_for_conversation(
        user,
        conversation_id,
        limit=safe_limit,
    )
    return JSONResponse({"cards": cards}, headers=_HEADERS)
