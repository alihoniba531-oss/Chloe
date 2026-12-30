"""国产原生多步工具智能体：平台百炼默认与所有国产 BYOK 共用 OpenAI 工具循环。"""
from __future__ import annotations

import asyncio
from contextlib import aclosing
from copy import deepcopy
from functools import partial
import json
import logging
import math
import os
import sys
import time

import anyio

from byok.client import ReplyStreamControl, open_openai_agent_stream
from byok.errors import EmptyReplyError, RefusalError, error_category, error_message
from byok.providers import provider_label
import llm
from services import agent_intent_policy
from services import agent_tool_dispatch
from services import claude_agent as claude
from services import tool_autonomy
from services import tool_whispers
from services.image_tool import validate_image_tool_call
from tools import fetch_card as _fetch_card_module
from tools import web_search as _web_search_module
from tools.fetch_card import fetch_card
from tools.web_search import web_search
from utils.beijing_time import beijing_now


_now = time.monotonic
_SLOT_WAIT_SECONDS = 10.0
_TOOL_HEARTBEAT_SECONDS = 10.0
_TOTAL_SECONDS_ENV = "CHLOE_DOMESTIC_AGENT_TOTAL_SECONDS"
_TOTAL_SECONDS_DEFAULT = 240.0
_TOTAL_SECONDS_WARNED = False
_MAX_VISIBLE_CHARS = 8000
_TOOL_CALL_LIMIT = 4
_ORIGINAL_WEB_SEARCH = web_search
_ORIGINAL_FETCH_CARD = fetch_card


_BASE_PARAMETERS = {
    "web_search": (
        {"query": {"type": "string", "description": "要搜索的关键词或问题"}},
        ["query"],
    ),
    "fetch_card": (
        {"query": {"type": "string", "description": "要读取的网址或关键词"}},
        ["query"],
    ),
    "get_weather": (
        {"city": {"type": "string", "description": "主人亲口说过的城市"}},
        ["city"],
    ),
    "plan_travel": (
        {"query": {"type": "string", "description": "旅行需求的完整描述"}},
        ["query"],
    ),
    "plan_route": (
        {"origin": {"type": "string"}, "destination": {"type": "string"}},
        ["origin", "destination"],
    ),
    "get_hot_topics": (
        {"source": {"type": "string", "enum": ["微博", "知乎", "抖音", "B站", "头条"]}},
        ["source"],
    ),
    "generate_image": (
        {
            "prompt": {"type": "string", "maxLength": 1500, "description": "完整、具体的画面描述"},
            "model": {"type": "string", "enum": ["seedream-5.0-flash", "qwen-image-3.0"]},
            "aspect_ratio": {"type": "string", "enum": ["1:1", "16:9", "9:16"]},
        },
        ["prompt"],
    ),
}

_NOVEL_PARAMETERS = {
    "list_novels": ({}, []),
    "read_novel": (
        {
            "book": {"type": "string"},
            "start_chapter": {"type": "integer", "minimum": 1, "maximum": 300},
            "end_chapter": {"type": "integer", "minimum": 1, "maximum": 300},
            "offset": {"type": "integer", "minimum": 0},
        },
        ["book", "start_chapter"],
    ),
    "start_film": ({"book": {"type": "string"}}, ["book"]),
    "draft_novel": (
        {
            "title": {"type": "string", "maxLength": 60},
            "seed_idea": {
                "type": "string",
                "maxLength": 2000,
                "description": "故事思路：题材、时代、主角成长线、主要人物、风格；第一行写书名",
            },
            "min_chapters": {"type": "integer", "minimum": 1, "maximum": 200},
            "max_chapters": {"type": "integer", "minimum": 1, "maximum": 200},
            "chapter_words": {"type": "integer", "minimum": 1000, "maximum": 4000},
        },
        ["title", "seed_idea"],
    ),
    "draft_novel_feedback": (
        {
            "book": {"type": "string", "description": "书名，和 read_novel 用的一样"},
            "next_chapters": {"type": "string", "maxLength": 500},
            "current_plan": {"type": "string", "maxLength": 500},
            "written_chapters": {
                "type": "array",
                "maxItems": 10,
                "items": {
                    "type": "object",
                    "properties": {
                        "chapter": {"type": "integer", "minimum": 1, "maximum": 300},
                        "issue": {"type": "string", "maxLength": 200},
                    },
                    "required": ["chapter", "issue"],
                },
            },
        },
        ["book"],
    ),
}

_DISCUSS_PARAMETERS = {
    "list_discuss_groups": ({}, []),
    "read_discuss_group": (
        {
            "group": {"type": "string"},
            "part": {"type": "string", "enum": ["progress", "output"]},
            "offset": {"type": "integer", "minimum": 0},
        },
        ["part"],
    ),
    "draft_discuss_task": (
        {
            "request": {"type": "string"},
            "materials": {"type": "string"},
            "max_rounds": {"type": "integer", "minimum": 1, "maximum": 6},
            "budget_strawberries": {"type": "integer", "minimum": 100, "maximum": 20000},
        },
        ["request"],
    ),
    "draft_discuss_note": (
        {"group": {"type": "string"}, "text": {"type": "string"}},
        ["text"],
    ),
}


def _tool(name, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": agent_intent_policy.TOOL_DESCRIPTIONS[name],
            "parameters": {
                "type": "object",
                "properties": deepcopy(properties),
                "required": list(required),
            },
        },
    }


def _song_tools():
    from song.tools import SONG_TOOLS
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": deepcopy(
                    tool.get("input_schema") or {"type": "object", "properties": {}, "required": []}
                ),
            },
        }
        for tool in SONG_TOOLS
    ]


def domestic_tools_for_turn(ctx, state) -> list[dict]:
    """按开关与门控生成本轮可见的 OpenAI function 工具列表。"""
    crisis = bool(getattr(state, "crisis", False) or getattr(state, "crisis_level", None) is not None)
    if crisis:
        return []
    tools = [_tool(name, *_BASE_PARAMETERS[name]) for name in (
        "web_search", "fetch_card", "get_weather", "plan_travel", "plan_route",
        "get_hot_topics", "generate_image",
    )]
    import intent_router
    from discuss import config as discuss_config
    from studio import gate as studio_gate
    from studio import sources as studio_sources

    auth_method = getattr(ctx, "auth_method", None)
    if intent_router.novel_intents_enabled(ctx.user, crisis):
        tools.extend(_tool(name, *_NOVEL_PARAMETERS[name]) for name in ("list_novels", "read_novel"))
        if studio_gate.allow_studio(ctx.user, auth_method):
            tools.append(_tool("start_film", *_NOVEL_PARAMETERS["start_film"]))
        if studio_sources.novel_create_enabled(ctx.user):
            tools.append(_tool("draft_novel", *_NOVEL_PARAMETERS["draft_novel"]))
        if studio_sources.novel_feedback_enabled(ctx.user):
            tools.append(_tool("draft_novel_feedback", *_NOVEL_PARAMETERS["draft_novel_feedback"]))
    if discuss_config.chat_enabled(ctx.user, crisis):
        tools.extend(_tool(name, *_DISCUSS_PARAMETERS[name]) for name in (
            "list_discuss_groups", "read_discuss_group",
        ))
    if discuss_config.chat_cards_enabled(ctx.user) and not crisis:
        tools.extend(_tool(name, *_DISCUSS_PARAMETERS[name]) for name in (
            "draft_discuss_task", "draft_discuss_note",
        ))
    if studio_gate.allow_studio(ctx.user, auth_method):
        tools.append(_tool("list_studio_projects", {}, []))
        from services import tool_registry
        tools.append(deepcopy(tool_registry.openai_tool_schema("read_studio_project")))
    if os.getenv("CHLOE_LOCAL_WATCH", "1") != "0" and os.getenv("CHLOE_LOCAL_WATCH_CHAT", "1") != "0":
        from services import tool_registry
        tools.append(deepcopy(tool_registry.openai_tool_schema("read_local_watch")))
    if claude._song_turn_enabled(ctx, state):
        tools.extend(_song_tools())
    return tools


def agent_total_seconds() -> float:
    global _TOTAL_SECONDS_WARNED
    raw = os.getenv(_TOTAL_SECONDS_ENV, "240")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = None
    if value is not None and math.isfinite(value):
        return min(290.0, max(60.0, value))
    if not _TOTAL_SECONDS_WARNED:
        logging.getLogger(__name__).warning("%s 非法值，按 240 秒处理", _TOTAL_SECONDS_ENV)
        _TOTAL_SECONDS_WARNED = True
    return _TOTAL_SECONDS_DEFAULT


def _platform_client():
    from services import chat_service as chat
    return chat.client


def _load_ext_intent_bridge():
    if "services.ext_intent_bridge" in sys.modules:
        return sys.modules["services.ext_intent_bridge"]
    try:
        from services import ext_intent_bridge
        return ext_intent_bridge
    except ImportError:
        return None


def _clock():
    if _now is not time.monotonic:
        return _now()
    if claude._now is not time.monotonic:
        return claude._now()
    return _now()


async def _wait_task(task, deadline, heartbeat, interval):
    """Wait with heartbeats and budget enforcement, honoring either module clock."""
    if _now is time.monotonic and claude._now is time.monotonic:
        async with aclosing(claude._wait_task(task, deadline, heartbeat, interval)) as waiting:
            async for event in waiting:
                yield event
        return
    started_real = time.monotonic()
    initial_remaining = deadline - _clock()
    try:
        while not task.done():
            remaining = deadline - _clock()
            if remaining <= 0 or (initial_remaining > 0 and time.monotonic() - started_real >= initial_remaining):
                raise claude._AgentBudgetError()
            done, _ = await asyncio.wait({task}, timeout=min(interval, remaining))
            if not done:
                if _clock() >= deadline or (initial_remaining > 0 and time.monotonic() - started_real >= initial_remaining):
                    raise claude._AgentBudgetError()
                yield heartbeat
    finally:
        if not task.done():
            task.cancel()
        with anyio.CancelScope(shield=True):
            await asyncio.gather(task, return_exceptions=True)


async def _agent_messages(ctx, state):
    from services import chat_service as chat
    messages = deepcopy(ctx.messages)
    current = max(
        (index for index, item in enumerate(messages) if isinstance(item, dict) and item.get("role") == "user"),
        default=-1,
    )
    now = beijing_now()
    weekday = "一二三四五六日"[now.weekday()]
    parts = [f"（当前北京时间：{now.year}年{now.month}月{now.day}日 周{weekday} {now:%H:%M}）"]
    song_block = await claude._song_project_block(ctx, state)
    if song_block:
        parts.append(song_block)
    trace = getattr(state, "trace", None)
    if not isinstance(trace, dict):
        trace = {}
    mode = trace.get("mode", "friend")
    if not isinstance(mode, str) or not mode:
        mode = "friend"
    crisis = bool(getattr(state, "crisis", False) or getattr(state, "crisis_level", None) is not None)
    forbid_reason = trace.get("agent_forbid_reason")
    if not crisis and mode == "friend" and not forbid_reason:
        user_id = str(getattr(ctx, "user", "") or "")
        dyn_budget = 950
        dyn_blocks = []
        try:
            from services import workspace_pulse
            pulse = await workspace_pulse.collect_workspace_pulse(
                ctx, state, mode=mode, forbid_tools=bool(forbid_reason),
                include_song=not bool(song_block),
            )
        except Exception:
            pulse = ""
        if pulse:
            pulse = pulse[:dyn_budget]
            dyn_blocks.append(pulse)
            parts.append(pulse)
        try:
            from services import habit_memory
            habit_guidance = habit_memory.extract_turn_habit_guidance(
                ctx, state, mode=mode, forbid_tools=bool(forbid_reason),
            )
        except Exception:
            habit_guidance = ""
        if habit_guidance:
            used = len("\n".join(dyn_blocks))
            sep = 1 if dyn_blocks else 0
            rem = max(0, dyn_budget - used - sep)
            if rem > 0:
                habit_guidance = habit_guidance[:rem]
                dyn_blocks.append(habit_guidance)
                parts.append(habit_guidance)
            else:
                habit_guidance = ""
        try:
            from services import runtime_evolution
            raw_snap = (
                state.get("_workspace_pulse_snapshot")
                if isinstance(state, dict)
                else getattr(state, "_workspace_pulse_snapshot", None)
            )
            owned_pulse_snap = (
                raw_snap.get("snapshot")
                if (
                    isinstance(raw_snap, dict)
                    and user_id
                    and raw_snap.get("owner") == user_id
                    and isinstance(raw_snap.get("snapshot"), dict)
                )
                else None
            )
            evo_state = await runtime_evolution.load_evolution_state(user_id)
            turn_tool_names = getattr(state, "_autonomy_tool_names", None)
            if turn_tool_names is None:
                turn_tool_names = {
                    tool["function"]["name"] for tool in domestic_tools_for_turn(ctx, state)
                }
            perms = tool_autonomy.permissions_from_tools(turn_tool_names)
            used = len("\n".join(dyn_blocks))
            sep = 1 if dyn_blocks else 0
            brief_budget = max(0, min(360, dyn_budget - used - sep))
            autonomy_brief = tool_autonomy.build_autonomy_brief(
                getattr(ctx, "message", "") or getattr(ctx, "user_content", "") or "",
                history=getattr(ctx, "history", None),
                permissions=perms,
                available_tools=turn_tool_names,
                pulse_snapshot=owned_pulse_snap,
                lessons=evo_state.get("lessons"),
                user_id=user_id,
                mode=mode,
                crisis_level=getattr(state, "crisis_level", None),
                forbid_tools=bool(forbid_reason),
                max_chars=brief_budget,
            )
        except Exception:
            autonomy_brief = ""
        if autonomy_brief:
            used = len("\n".join(dyn_blocks))
            sep = 1 if dyn_blocks else 0
            rem = max(0, dyn_budget - used - sep)
            if rem > 0:
                parts.append(autonomy_brief[:rem])
    user_text = ctx.user_content or ctx.message or ""
    if ctx.has_image and user_text != "[发了一张图片]" and "[发了一张图片]" not in user_text:
        parts.append("[发了一张图片]")
    if user_text:
        parts.append(user_text)
    elif ctx.has_image:
        parts.append("[发了一张图片]")
    content = "\n".join(parts)
    if current >= 0:
        messages[current] = {"role": "user", "content": content}
    else:
        messages.append({"role": "user", "content": content})
    return [{"role": "system", "content": state.sys_prompt_final}] + messages


def _normalize_calls(calls):
    normalized = []
    for position, raw_call in enumerate(calls or []):
        if not isinstance(raw_call, dict):
            continue
        call_id = raw_call.get("id") or f"call_{position}"
        name = raw_call.get("name")
        arguments = raw_call.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except (ValueError, TypeError, RecursionError):
                arguments = None
        if not isinstance(arguments, dict):
            arguments = {}
        normalized.append({
            "id": str(call_id),
            "name": name if isinstance(name, str) else "",
            "arguments": arguments,
        })
    return normalized


def _resolve_web_tool(name):
    if name == "web_search":
        if web_search is not _ORIGINAL_WEB_SEARCH:
            return web_search
        if _web_search_module.web_search is not _ORIGINAL_WEB_SEARCH:
            return _web_search_module.web_search
        from services import chat_service as chat
        candidate = getattr(chat, "web_search", None)
        if callable(candidate) and candidate is not _ORIGINAL_WEB_SEARCH:
            return candidate
        return _web_search_module.web_search
    if fetch_card is not _ORIGINAL_FETCH_CARD:
        return fetch_card
    if _fetch_card_module.fetch_card is not _ORIGINAL_FETCH_CARD:
        return _fetch_card_module.fetch_card
    from services import chat_service as chat
    candidate = getattr(chat, "_fetch_card_impl", None)
    if callable(candidate) and candidate is not _ORIGINAL_FETCH_CARD:
        return candidate
    return _fetch_card_module.fetch_card


def _studio_projects_text(projects) -> str:
    lines = []
    for project in projects or []:
        if not isinstance(project, dict):
            continue
        title = str(project.get("title") or "未命名")[:60]
        project_id = str(project.get("id") or "")
        aspect = str(project.get("aspect") or project.get("aspect_ratio") or "")
        updated = str(project.get("updated_at") or "")
        parts = [f"《{title}》"]
        if project_id:
            parts.append(f"id={project_id}")
        if aspect:
            parts.append(f"画幅 {aspect}")
        if updated:
            parts.append(f"更新于 {updated}")
        lines.append(" · ".join(parts))
        if len(lines) >= 30:
            break
    return "\n".join(lines) if lines else "你还没有短片工作室项目。"


def _clear_pulse_studio_cache(state) -> None:
    """Invalidate the per-turn Pulse studio-project cache after start_film."""
    if state is None:
        return
    try:
        delattr(state, "_workspace_pulse_studio_projects")
        return
    except Exception:
        pass
    try:
        if isinstance(state, dict):
            state.pop("_workspace_pulse_studio_projects", None)
        else:
            setattr(state, "_workspace_pulse_studio_projects", None)
    except Exception:
        pass


async def stream_domestic_agent(ctx, state):
    """Route one domestic agent turn through the shared platform lifecycle."""
    from services import chat_service as chat

    deadline = _clock() + agent_total_seconds()
    config = ctx.byok_config
    byok = bool(isinstance(config, dict) and config.get("enabled"))
    user_locked = False

    def release_user_lock():
        nonlocal user_locked
        if user_locked:
            with chat._BYOK_POOL_LOCK:
                chat._BYOK_USERS.discard(ctx.user)
            user_locked = False

    try:
        if byok:
            with chat._BYOK_POOL_LOCK:
                if ctx.user in chat._BYOK_USERS:
                    raise chat._ByokBusyError("你的模型正在回复上一条消息，请稍候")
                chat._BYOK_USERS.add(ctx.user)
                user_locked = True
        async with aclosing(_stream_domestic_turn(ctx, state, deadline, byok, release_user_lock)) as reply:
            async for event in reply:
                yield event
    except Exception as exc:
        if state.trace.get("mode") == "mirror" or not isinstance(
            exc, (claude._AgentBudgetError, chat._ByokBusyError)
        ):
            raise
        state.trace.update(
            model="byok" if byok else "platform",
            agent=True,
            agent_engine="domestic",
            agent_policy_version=agent_intent_policy.POLICY_VERSION,
            agent_stop="budget" if isinstance(exc, claude._AgentBudgetError) else "busy",
            error="ByokLimitExceeded" if isinstance(exc, chat._ByokBusyError) else type(exc).__name__,
        )
        if byok and isinstance(config, dict):
            if config.get("provider"):
                state.trace["byok_provider"] = config["provider"]
            if not isinstance(exc, chat._ByokBusyError):
                state.trace["byok_error"] = error_category(exc)
        for name, value in (("agent_rounds", 0), ("agent_tools", []), ("agent_tool_errors", 0)):
            state.trace.setdefault(name, value)
        if isinstance(exc, chat._ByokBusyError):
            message = exc.message
        elif byok:
            message = error_message(exc)
        else:
            message = chat._upstream_error_message(exc)
        yield chat._sse({"error": message})
    finally:
        release_user_lock()


async def _stream_domestic_turn(ctx, state, deadline, byok, release_user_lock):
    from services import chat_service as chat

    task = asyncio.create_task(asyncio.to_thread(chat.get_pending, ctx.state_key))
    async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
        async for event in waiting:
            yield event
    pending = task.result()
    if pending:
        task = asyncio.create_task(asyncio.to_thread(chat.clear_pending, ctx.state_key))
        async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
            async for event in waiting:
                yield event
        task.result()
    if ctx.has_image:
        mode = "friend"
    else:
        task = asyncio.create_task(asyncio.to_thread(
            chat.detect_mode, chat.client, ctx.state_key, ctx.message, ctx.history,
        ))
        async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
            async for event in waiting:
                yield event
        mode = task.result()
    task = asyncio.create_task(chat._ensure_active_conversation(ctx))
    async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
        async for event in waiting:
            yield event
    task.result()
    if _clock() >= deadline:
        raise claude._AgentBudgetError()
    state.trace["mode"] = mode
    base_prompt = chat.apply_mode_prompt(chat._without_safety(ctx.system_prompt), mode)
    if mode == "friend" and state.crisis_level is None and not state.crisis:
        base_prompt = (
            base_prompt + "\n\n" + agent_intent_policy.DOMESTIC_TOOL_INSTRUCTIONS
            if base_prompt else agent_intent_policy.DOMESTIC_TOOL_INSTRUCTIONS
        )
    if claude._song_turn_enabled(ctx, state) and mode != "mirror":
        from song.tools import SONG_MODE_PROMPT
        base_prompt += "\n\n" + SONG_MODE_PROMPT
    state.sys_prompt_final = chat._final_system_prompt(
        base_prompt, trailing_system=chat._has_trailing_system(ctx),
    )
    if mode == "mirror":
        release_user_lock()
        async with aclosing(chat.stream_mirror(ctx, state)) as mirror:
            async for event in mirror:
                yield event
        return
    if ctx.has_image:
        release_user_lock()
        async with aclosing(chat.stream_image(ctx, state)) as image_reply:
            async for event in image_reply:
                yield event
        return

    provider = None
    if byok and isinstance(ctx.byok_config, dict):
        provider = ctx.byok_config.get("provider")
    state.trace.update(
        model="byok" if byok else "platform",
        agent=True,
        agent_engine="domestic",
        agent_policy_version=agent_intent_policy.POLICY_VERSION,
        agent_rounds=0,
        agent_tools=[],
        agent_tool_errors=0,
        agent_stop="end_turn",
    )
    if byok and provider:
        state.trace["byok_provider"] = provider
    crisis = bool(state.crisis or state.crisis_level is not None)
    available_tools = domestic_tools_for_turn(ctx, state)
    available_names = {tool["function"]["name"] for tool in available_tools}
    permissions = tool_autonomy.permissions_from_tools(available_names)
    forbid, forbid_reason = agent_intent_policy.should_forbid_tools(
        ctx.message, ctx.history, mode=mode, crisis_level=state.crisis_level,
    )
    try:
        gate = tool_autonomy.evaluate_tool_gate(
            ctx.message, ctx.history, mode=mode, crisis_level=state.crisis_level,
            permissions=permissions,
        )
        if gate["forbid"] and not forbid:
            forbid = True
            forbid_reason = gate["forbid_reason"] or "complaint"
        elif not gate["forbid"] and forbid and forbid_reason not in ("crisis", "mode_mirror"):
            forbid = False
            forbid_reason = ""
    except Exception:
        pass
    if crisis:
        available_tools = []
        available_names = set()
        permissions = tool_autonomy.permissions_from_tools(available_names)
        forbid, forbid_reason = True, "crisis"
    if forbid:
        state.trace["agent_forbid_reason"] = forbid_reason
        turn_tools = []
    else:
        turn_tools = available_tools
    state._autonomy_tool_names = {tool["function"]["name"] for tool in turn_tools}
    ext_enabled = os.getenv("CHLOE_EXTERNAL_TOOLS", "0") == "1"
    ext_eligible = (
        ext_enabled
        and not crisis
        and mode != "mirror"
        and forbid_reason not in ("crisis", "mode_mirror")
    )
    ext_prefetch_task = None
    ext_catalog = []
    ext_health_map = {}
    ext_override_allowed = False
    try:
        task = asyncio.create_task(_agent_messages(ctx, state))
        if ext_eligible:
            try:
                from services import external_tools_store
                ext_prefetch_task = asyncio.create_task(
                    external_tools_store.list_active_tools_for_turn(ctx.user)
                )
            except Exception:
                ext_prefetch_task = None
        async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
            async for event in waiting:
                yield event
        messages = task.result()
        if ext_prefetch_task is not None:
            try:
                async with aclosing(_wait_task(ext_prefetch_task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
                    async for event in waiting:
                        yield event
                fetched = ext_prefetch_task.result()
                if isinstance(fetched, tuple) and len(fetched) == 2:
                    raw_cat, raw_hmap = fetched
                    if isinstance(raw_cat, list):
                        ext_catalog = raw_cat
                    if isinstance(raw_hmap, dict):
                        ext_health_map = raw_hmap
            except (claude._AgentBudgetError, asyncio.CancelledError):
                raise
            except Exception:
                ext_catalog = []
                ext_health_map = {}
    finally:
        if ext_prefetch_task is not None:
            if not ext_prefetch_task.done():
                ext_prefetch_task.cancel()
            with anyio.CancelScope(shield=True):
                await asyncio.gather(ext_prefetch_task, return_exceptions=True)
    if _clock() >= deadline:
        raise claude._AgentBudgetError()

    client_names = {tool["function"]["name"] for tool in turn_tools}
    song_tool_names = frozenset()
    if claude._song_turn_enabled(ctx, state):
        from song.tools import SONG_TOOL_NAMES as song_tool_names
    labelled = False
    persisted_image_path = None
    assistant_text = ""
    daily_counted = False
    persistence_failed = False
    platform_failure = False
    prior_nudges = 0
    turn_tool_trace = []
    turn_state = agent_tool_dispatch.TurnToolState(
        conversation_id=ctx.conversation_id,
        song_conversation_id=ctx.conversation_id,
        draft_conversation_id=ctx.conversation_id,
        feedback_conversation_id=ctx.conversation_id,
        discuss_task_conversation_id=ctx.conversation_id,
        discuss_note_conversation_id=ctx.conversation_id,
    )
    if ext_eligible and ext_catalog:
        try:
            bridge = None
            if forbid and forbid_reason not in ("crisis", "mode_mirror"):
                bridge = _load_ext_intent_bridge()
                if bridge is not None:
                    try:
                        ov = bridge.evaluate_external_intent_override(
                            ctx.message,
                            ctx.history,
                            active_catalog=ext_catalog,
                            base_forbid=True,
                            base_reason=forbid_reason or "",
                            mode=mode,
                            crisis=crisis,
                            crisis_level=state.crisis_level,
                        )
                    except Exception:
                        ov = None
                    if isinstance(ov, dict) and ov.get("allow_override") is True:
                        ext_override_allowed = True
            if not forbid or ext_override_allowed:
                from services import ext_tool_intelligence, external_tools_store
                turn_state.ext_catalog = ext_catalog
                turn_state.ext_health_map = ext_health_map
                raw_pulse = (
                    state.get("_workspace_pulse_snapshot")
                    if isinstance(state, dict)
                    else getattr(state, "_workspace_pulse_snapshot", None)
                )
                raw_habits = agent_tool_dispatch.collect_user_habits_for_external(ctx, state)
                adapted_pulse, adapted_habits = agent_tool_dispatch.adapt_pulse_and_habits_for_external(
                    raw_pulse,
                    raw_habits,
                    user=ctx.user,
                )
                last_tool_name = ""
                raw_last_tool = getattr(state, "last_tool_name", None) or getattr(ctx, "last_tool_name", None)
                if isinstance(raw_last_tool, str) and raw_last_tool.strip():
                    last_tool_name = raw_last_tool.strip()
                elif isinstance(adapted_pulse, dict):
                    rec_tools = adapted_pulse.get("recent_tools")
                    if isinstance(rec_tools, list) and rec_tools and isinstance(rec_tools[0], str):
                        last_tool_name = rec_tools[0]
                discovery_query = ctx.message
                if bridge is None:
                    bridge = _load_ext_intent_bridge()
                if bridge is not None:
                    try:
                        fq = bridge.resolve_followup_intent_query(
                            ctx.message,
                            ctx.history,
                            workspace_pulse=adapted_pulse,
                            last_tool_name=last_tool_name,
                            active_catalog=ext_catalog,
                        )
                        if isinstance(fq, dict):
                            exp = fq.get("expanded_query")
                            if isinstance(exp, str) and exp.strip():
                                discovery_query = exp.strip()
                    except Exception:
                        pass
                disc = ext_tool_intelligence.discover_relevant_tools(
                    discovery_query,
                    ext_catalog,
                    history=ctx.history,
                    workspace_pulse=adapted_pulse,
                    user_habits=adapted_habits,
                    health_map=ext_health_map,
                    max_k=8,
                    crisis=crisis,
                    crisis_level=state.crisis_level,
                    mode=mode,
                )
                if not (isinstance(disc.get("reasons"), dict) and "blocked" in disc["reasons"]):
                    selected = (disc.get("tools") or [])[:8]
                    extras = []
                    seen_names = set(client_names)
                    for item in selected:
                        ns = item.get("namespaced_name")
                        if isinstance(ns, str) and ns and ns not in seen_names:
                            turn_state.external_tool_map[ns] = item
                            extras.append(external_tools_store.openai_external_tool_schema(item))
                            seen_names.add(ns)
                    if "search_external_tools" not in seen_names:
                        extras.append(deepcopy(external_tools_store.SEARCH_EXTERNAL_TOOLS_OPENAI))
                        seen_names.add("search_external_tools")
                    turn_tools = list(turn_tools) + extras
                    client_names = seen_names
                    if bridge is not None:
                        try:
                            ext_brief = bridge.build_external_tools_prompt_brief(
                                selected,
                                total_active_count=len(ext_catalog),
                            )
                        except Exception:
                            ext_brief = ""
                        if isinstance(ext_brief, str) and ext_brief.strip():
                            ext_brief_clean = agent_tool_dispatch._strip_bold_text(ext_brief).strip()
                            if ext_brief_clean:
                                prev_sys = state.sys_prompt_final or ""
                                state.sys_prompt_final = (
                                    f"{prev_sys}\n\n{ext_brief_clean}" if prev_sys else ext_brief_clean
                                )
                                if (
                                    isinstance(messages, list)
                                    and messages
                                    and isinstance(messages[0], dict)
                                    and messages[0].get("role") == "system"
                                ):
                                    cur_m0 = messages[0].get("content")
                                    if isinstance(cur_m0, str) and cur_m0 != prev_sys and cur_m0:
                                        messages[0]["content"] = f"{cur_m0}\n\n{ext_brief_clean}"
                                    else:
                                        messages[0]["content"] = state.sys_prompt_final
        except Exception:
            pass

    def label():
        config = ctx.byok_config if isinstance(ctx.byok_config, dict) else {}
        provider = config.get("provider")
        model = config.get("model") or ""
        try:
            text = provider_label(provider, model)
        except Exception:
            text = str(provider or "") + (" · " + model if model else "")
        return chat._sse({"reply_model": {"source": "byok", "label": text}})

    async def deliver_song_card():
        nonlocal labelled
        if not turn_state.touched_song_project or turn_state.song_card_sent or turn_state.song_conversation_id is None:
            return
        try:
            from song import tools as song_tools
            card = await song_tools.card_for_project(
                turn_state.touched_song_project, ctx=ctx, conversation_id=turn_state.song_conversation_id,
            )
        except Exception:
            card = None
        if not card:
            return
        if byok and not labelled:
            yield label()
            labelled = True
        state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
        turn_state.delivered = True
        turn_state.song_card_sent = True
        state.song_project_id = card.get("project_id")
        turn_state.turn_cards.append(card)
        yield chat._sse({"card": card, "append": True})

    async def save_delivered():
        nonlocal persistence_failed, persisted_image_path
        if turn_state.delivered and not state.response_saved:
            saved_image_path = turn_state.image_path
            save_task = asyncio.create_task(chat._save_response(ctx, state, image_path=saved_image_path))
            try:
                with anyio.CancelScope(shield=True):
                    try:
                        await asyncio.shield(save_task)
                    except asyncio.CancelledError:
                        await save_task
                        raise
                    finally:
                        if state.response_saved:
                            persisted_image_path = saved_image_path
                            if byok:
                                state.billable = state.billable or turn_state.billable_pending
                            else:
                                state.billable = True
            except Exception:
                persistence_failed = True
                raise
            if ctx.has_image and assistant_text.strip():
                try:
                    await chat.set_message_image_summary(
                        ctx.user, ctx.conversation_id, ctx.uploaded_image_path, assistant_text[:120],
                    )
                except Exception as exc:
                    print(f"[byok] image summary write failed type={type(exc).__name__}", flush=True)

    try:
        while True:
            if _clock() >= deadline:
                raise claude._AgentBudgetError()
            slot = None
            pool = None
            control = ReplyStreamControl()
            if byok:
                slot_deadline = min(deadline, _clock() + _SLOT_WAIT_SECONDS)
                slot_deadline_real = time.monotonic() + _SLOT_WAIT_SECONDS
                while True:
                    try:
                        slot = chat._byok_slot()
                        pool = slot.__enter__()
                        break
                    except chat._ByokBusyError:
                        now_clock = _clock()
                        if now_clock >= deadline:
                            raise claude._AgentBudgetError()
                        if now_clock >= slot_deadline or time.monotonic() >= slot_deadline_real:
                            raise chat._ByokBusyError("自带模型通道繁忙，请稍后再试")
                        await asyncio.sleep(min(.1, max(0.0, slot_deadline - now_clock)))
                    except Exception:
                        platform_failure = True
                        raise
            stream = None
            exhausted = False
            try:
                if byok and not daily_counted:
                    try:
                        cap = chat.check_chat_daily_cap("byok_chat", ctx.user, hit=True)
                    except Exception:
                        platform_failure = True
                        raise
                    daily_counted = True
                    if cap:
                        raise chat._ByokBusyError(cap)
                state.trace["agent_rounds"] += 1
                remaining = deadline - _clock()
                if remaining <= 0:
                    raise claude._AgentBudgetError()
                if byok:
                    open_call = partial(
                        open_openai_agent_stream, ctx.byok_config, messages,
                        username=ctx.user, tools=turn_tools, deadline_seconds=remaining, control=control,
                    )
                    task = asyncio.create_task(chat._byok_call(pool, open_call, control=control))
                else:
                    platform_client = _platform_client()
                    platform_model = os.getenv("CHLOE_CHAT_AGENT_MODEL", llm.MAIN_MODEL)
                    open_call = partial(
                        open_openai_agent_stream, {}, messages,
                        username=ctx.user, tools=turn_tools, deadline_seconds=remaining, control=control,
                        platform_client=platform_client, platform_model=platform_model,
                    )
                    task = asyncio.create_task(chat._byok_call(None, open_call, control=control))
                try:
                    async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
                        async for event in waiting:
                            yield event
                    stream = task.result()
                finally:
                    if stream is None and task.done() and not task.cancelled() and task.exception() is None:
                        control.abort()
                        close = getattr(task.result(), "close", None)
                        if callable(close):
                            with anyio.CancelScope(shield=True):
                                await chat._byok_call(pool if byok else None, close)
                iterator = iter(stream)
                round_text = ""
                request_text_started = False
                while True:
                    if _clock() >= deadline:
                        raise claude._AgentBudgetError()
                    if byok:
                        task = asyncio.create_task(chat._byok_call(
                            pool, next, iterator, chat._STREAM_END, control=control,
                        ))
                    else:
                        task = asyncio.create_task(chat._byok_call(
                            None, next, iterator, chat._STREAM_END, control=control,
                        ))
                    async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
                        async for event in waiting:
                            yield event
                    chunk = task.result()
                    if chunk is chat._STREAM_END:
                        exhausted = True
                        break
                    if not getattr(chunk, "choices", None):
                        continue
                    choice = chunk.choices[0]
                    raw_text = getattr(getattr(choice, "delta", None), "content", None) or ""
                    if raw_text:
                        round_text += raw_text
                    if raw_text and not request_text_started:
                        request_text_started = True
                        if turn_state.delivered and state.full_response:
                            separator = "\n\n"[:max(0, _MAX_VISIBLE_CHARS - turn_state.visible_chars)]
                            state.full_response += separator
                            if turn_state.visible_chars > 0 and separator:
                                assistant_text += separator
                                turn_state.visible_chars += len(separator)
                                yield chat._sse({"text": separator})
                    text = raw_text[:max(0, _MAX_VISIBLE_CHARS - turn_state.visible_chars)]
                    if text:
                        if byok and not labelled:
                            yield label()
                            labelled = True
                        state.full_response += text
                        assistant_text += text
                        turn_state.visible_chars += len(text)
                        turn_state.delivered = True
                        yield chat._sse({"text": text})
                    if turn_state.visible_chars >= _MAX_VISIBLE_CHARS:
                        break
                stop = getattr(stream, "stop_reason", None)
                refused = bool(getattr(stream, "refused", False) or stop in {"refusal", "content_filter"})
                raw_calls = getattr(stream, "agent_tool_calls", None)
                calls = raw_calls if isinstance(raw_calls, list) else []
                if not turn_tools:
                    # 镜子/危机/预筛拒调轮不下发工具，也不进入工具循环。
                    calls = []
            finally:
                if stream is not None:
                    if not exhausted and not control.aborted:
                        control.abort()
                    close = getattr(stream, "close", None)
                    if callable(close):
                        with anyio.CancelScope(shield=True):
                            try:
                                await chat._byok_call(pool if byok else None, close, control=control)
                            except Exception as exc:
                                print(f"[byok] close failed type={type(exc).__name__}", flush=True)
                if slot is not None:
                    slot.__exit__(None, None, None)

            if turn_state.visible_chars >= _MAX_VISIBLE_CHARS:
                state.trace["agent_stop"] = "text_limit"
                break
            if refused:
                state.trace["agent_stop"] = "refusal"
                if not assistant_text.strip() and not turn_state.delivered:
                    raise RefusalError()
                if assistant_text.strip():
                    suffix = "（模型中止了这条回复）"[:max(0, _MAX_VISIBLE_CHARS - turn_state.visible_chars)]
                    if suffix:
                        state.full_response += suffix
                        assistant_text += suffix
                        turn_state.visible_chars += len(suffix)
                        yield chat._sse({"text": suffix})
                break
            if stop in {"length", "max_tokens"}:
                state.trace["agent_stop"] = "max_tokens"
                break
            if not calls:
                if (
                    tool_autonomy.autonomy_nudge_enabled()
                    and (not forbid or (ext_override_allowed and turn_state.turn_cards))
                    and not crisis
                    and mode == "friend"
                    and prior_nudges < 1
                    and not turn_state.last_answer
                    and turn_state.tools_executed < _TOOL_CALL_LIMIT
                    and turn_state.visible_chars < _MAX_VISIBLE_CHARS
                    and _clock() < deadline
                ):
                    try:
                        completion = tool_autonomy.evaluate_completion_quality(
                            ctx.message,
                            round_text or assistant_text,
                            tool_trace=turn_tool_trace,
                            cards_sent=turn_state.turn_cards,
                            available_tools=sorted(client_names),
                            permissions=permissions,
                            mode=mode,
                            crisis_level=state.crisis_level,
                            prior_nudges=prior_nudges,
                        )
                        if tool_autonomy.should_trigger_autonomy_nudge(
                            completion,
                            cards_sent=turn_state.turn_cards,
                            image_success=turn_state.image_success,
                            tool_trace=turn_tool_trace,
                            prior_nudges=prior_nudges,
                        ):
                            prior_nudges += 1
                            state.trace["agent_autonomy_nudges"] = prior_nudges
                            messages.append({"role": "assistant", "content": round_text or ""})
                            messages.append({"role": "user", "content": completion["nudge_message"]})
                            card_summaries = "".join(
                                "［卡片：" + chat._summarize_card_for_history(c) + "］"
                                for c in turn_state.turn_cards
                                if isinstance(c, dict)
                            )
                            state.full_response = card_summaries
                            assistant_text = ""
                            turn_state.visible_chars = 0
                            turn_state.delivered = bool(turn_state.turn_cards or turn_state.image_path)
                            request_text_started = False
                            yield chat._sse({"replace_text": True})
                            continue
                    except Exception:
                        pass
                state.trace["agent_stop"] = "end_turn"
                break
            was_last_answer = turn_state.last_answer
            normalized = _normalize_calls(calls)
            if not normalized:
                state.trace["agent_stop"] = "end_turn"
                break
            assistant_message = {
                "role": "assistant",
                "content": round_text,
                "tool_calls": [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(call["arguments"], ensure_ascii=False),
                        },
                    }
                    for call in normalized
                ],
            }
            tool_messages = []
            for call in normalized:
                name = call["name"]
                args = call["arguments"]
                if was_last_answer or turn_state.last_answer:
                    result_text = claude._TOOL_LIMIT_RESULT
                    turn_state.last_answer = True
                    tool_messages.append({
                        "role": "tool", "tool_call_id": call["id"], "content": result_text,
                    })
                    continue
                if turn_state.tools_executed >= _TOOL_CALL_LIMIT:
                    result_text = claude._TOOL_LIMIT_RESULT
                    turn_state.last_answer = True
                    tool_messages.append({
                        "role": "tool", "tool_call_id": call["id"], "content": result_text,
                    })
                    continue
                if (
                    name not in client_names
                    and os.getenv("CHLOE_EXTERNAL_TOOLS", "0") == "1"
                    and not crisis
                    and mode != "mirror"
                    and (turn_state.ext_catalog or turn_state.external_tool_map)
                ):
                    bridge = _load_ext_intent_bridge()
                    if bridge is not None:
                        try:
                            res = bridge.resolve_external_tool_call_name(
                                name,
                                turn_state.external_tool_map,
                                turn_state.ext_catalog,
                                user_message=ctx.message,
                            )
                        except Exception:
                            res = None
                        if isinstance(res, dict):
                            action = str(res.get("action") or "").strip().lower()
                            target_name = res.get("tool_name")
                            if (
                                action in ("exact", "repaired")
                                and isinstance(target_name, str)
                                and target_name in turn_state.external_tool_map
                                and target_name in client_names
                            ):
                                name = target_name
                            elif action in ("suggest_search", "ambiguous"):
                                turn_state.tools_executed += 1
                                agent_tool_dispatch._count_tool_error(state)
                                if byok and not labelled:
                                    yield label()
                                    labelled = True
                                result_text = agent_tool_dispatch.format_external_tool_resolution_guidance(
                                    res, name
                                )
                                turn_tool_trace.append({
                                    "tool": name,
                                    "name": name,
                                    "orig_tool": name,
                                    "repaired_to": name,
                                    "repairs": [],
                                    "args": args if isinstance(args, dict) else {},
                                    "ok": False,
                                    "error": result_text,
                                })
                                tool_messages.append({
                                    "role": "tool",
                                    "tool_call_id": call["id"],
                                    "content": result_text,
                                })
                                continue
                calls_so_far = turn_state.tools_executed
                turn_state.tools_executed += 1
                if byok and not labelled:
                    yield label()
                    labelled = True
                async with aclosing(agent_tool_dispatch.execute_agent_tool(
                    name, args,
                    ctx=ctx, state=state, turn_state=turn_state, chat=chat,
                    client_names=client_names, song_tool_names=song_tool_names,
                    deadline=deadline, wait_task=_wait_task,
                    heartbeat_seconds=_TOOL_HEARTBEAT_SECONDS,
                    allow_web_tools=True,
                    resolve_web_tool=_resolve_web_tool,
                    max_visible_chars=_MAX_VISIBLE_CHARS,
                    clear_pulse_cache=_clear_pulse_studio_cache,
                    novel_intents=claude._NOVEL_CLIENT_INTENTS,
                    discuss_intents=claude._DISCUSS_CLIENT_INTENTS,
                    client_intents=claude._CLIENT_INTENTS,
                    city_is_allowed=claude._city_is_allowed,
                    novel_tool_params=claude._novel_tool_params,
                    discuss_tool_params=claude._discuss_tool_params,
                    tool_result_text=claude._tool_result_text,
                    city_privacy_result=claude._CITY_PRIVACY_RESULT,
                    image_limit_result=claude._IMAGE_LIMIT_RESULT,
                    budget_exc_types=(claude._AgentBudgetError,),
                    autonomy_enabled=not forbid and not crisis and mode == "friend",
                    permissions=permissions,
                    mode=mode,
                    crisis_level=state.crisis_level,
                    max_calls=_TOOL_CALL_LIMIT,
                    calls_so_far=calls_so_far,
                    record_agent_tool=True,
                    whisper_state=turn_state.whisper_state,
                )) as tool_events:
                    async for event in tool_events:
                        yield event
                result_text = turn_state.last_result_text
                if name == "search_external_tools" and turn_state.external_tool_map:
                    from services import external_tools_store
                    added = []
                    for ext_ns, ext_item in turn_state.external_tool_map.items():
                        if ext_ns not in client_names:
                            added.append(external_tools_store.openai_external_tool_schema(ext_item))
                            client_names = set(client_names) | {ext_ns}
                    if added:
                        turn_tools = list(turn_tools) + added
                if turn_state.last_tool_entry is not None:
                    turn_tool_trace.append(turn_state.last_tool_entry)
                tool_messages.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": result_text,
                })
            messages.append(assistant_message)
            messages.extend(tool_messages)
            if was_last_answer:
                state.trace["agent_stop"] = "tool_limit"
                break
            continue

        async for event in deliver_song_card():
            yield event
        if not turn_state.delivered:
            raise EmptyReplyError()
        await save_delivered()
        yield chat._sse({"done": True})
        if state.response_saved and "error" not in state.trace:
            await chat._normal_followups(ctx, state, True)
            if not crisis and mode == "friend" and not forbid:
                try:
                    from services import runtime_evolution
                    await runtime_evolution.record_turn_evolution(
                        ctx.user,
                        user_message=ctx.message,
                        assistant_text=assistant_text,
                        tool_trace=turn_tool_trace,
                        mode=mode,
                        crisis_level=state.crisis_level,
                        permissions=permissions,
                    )
                except Exception:
                    pass
    except Exception as exc:
        if persistence_failed or isinstance(exc, chat.ResourceNotFound):
            raise
        if platform_failure:
            await save_delivered()
            raise
        if isinstance(exc, claude._AgentBudgetError):
            state.trace["agent_stop"] = "budget"
        elif isinstance(exc, chat._ByokBusyError):
            state.trace["agent_stop"] = "busy"
        else:
            if state.trace.get("agent_stop") not in {"refusal", "max_tokens"}:
                state.trace["agent_stop"] = "error"
        state.trace["error"] = (
            "ByokLimitExceeded" if isinstance(exc, chat._ByokBusyError) else type(exc).__name__
        )
        if byok and not isinstance(exc, chat._ByokBusyError):
            state.trace["byok_error"] = error_category(exc)
            print(f"[byok] reply failed category={error_category(exc)}", flush=True)
        if turn_state.delivered:
            async for event in deliver_song_card():
                yield event
        await save_delivered()
        if isinstance(exc, chat._ByokBusyError):
            message = exc.message
        elif byok:
            message = error_message(exc)
        else:
            message = chat._upstream_error_message(exc)
        yield chat._sse({"error": message})
    finally:
        image_path = turn_state.image_path or (turn_state.owned_image_result or {}).get("image_path")
        if image_path:
            chat.release_pending_generated_image(ctx.user, image_path)
        if image_path and image_path != persisted_image_path:
            chat.delete_uploaded_files([image_path])
