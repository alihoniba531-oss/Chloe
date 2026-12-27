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
import time

import anyio

from byok.client import ReplyStreamControl, open_openai_agent_stream
from byok.errors import EmptyReplyError, RefusalError, error_category, error_message
from byok.providers import provider_label
import llm
from services import agent_intent_policy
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
        try:
            from services import workspace_pulse
            pulse = await workspace_pulse.collect_workspace_pulse(
                ctx, state, mode=mode, forbid_tools=bool(forbid_reason),
                include_song=not bool(song_block),
            )
        except Exception:
            pulse = ""
        if pulse:
            parts.append(pulse)
        try:
            from services import habit_memory
            habit_guidance = habit_memory.extract_turn_habit_guidance(
                ctx, state, mode=mode, forbid_tools=bool(forbid_reason),
            )
        except Exception:
            habit_guidance = ""
        if habit_guidance:
            parts.append(habit_guidance)
        try:
            from services import runtime_evolution
            user_id = str(getattr(ctx, "user", "") or "")
            evo_state = await runtime_evolution.load_evolution_state(user_id)
            turn_tool_names = getattr(state, "_autonomy_tool_names", None)
            if turn_tool_names is None:
                turn_tool_names = {
                    tool["function"]["name"] for tool in domestic_tools_for_turn(ctx, state)
                }
            perms = tool_autonomy.permissions_from_tools(turn_tool_names)
            autonomy_brief = tool_autonomy.build_autonomy_brief(
                getattr(ctx, "message", "") or getattr(ctx, "user_content", "") or "",
                history=getattr(ctx, "history", None),
                permissions=perms,
                available_tools=turn_tool_names,
                lessons=evo_state.get("lessons"),
                user_id=user_id,
                mode=mode,
                crisis_level=getattr(state, "crisis_level", None),
                forbid_tools=bool(forbid_reason),
            )
        except Exception:
            autonomy_brief = ""
        if autonomy_brief:
            parts.append(autonomy_brief)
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
    task = asyncio.create_task(_agent_messages(ctx, state))
    async with aclosing(_wait_task(task, deadline, ": thinking\n\n", chat._BYOK_HEARTBEAT_SECONDS)) as waiting:
        async for event in waiting:
            yield event
    messages = task.result()
    if _clock() >= deadline:
        raise claude._AgentBudgetError()

    client_names = {tool["function"]["name"] for tool in turn_tools}
    song_tool_names = frozenset()
    if claude._song_turn_enabled(ctx, state):
        from song.tools import SONG_TOOL_NAMES as song_tool_names
    labelled = False
    delivered = False
    image_path = None
    persisted_image_path = None
    owned_image_result = None
    image_success = False
    assistant_text = ""
    visible_chars = 0
    tools_executed = 0
    last_answer = False
    daily_counted = False
    billable_pending = False
    touched_song_project = None
    song_conversation_id = ctx.conversation_id
    song_card_sent = False
    draft_written = False
    draft_conversation_id = ctx.conversation_id
    feedback_written = False
    feedback_conversation_id = ctx.conversation_id
    discuss_task_written = False
    discuss_task_conversation_id = ctx.conversation_id
    discuss_note_written = False
    discuss_note_conversation_id = ctx.conversation_id
    persistence_failed = False
    platform_failure = False
    whisper_state = {}
    prior_nudges = 0
    turn_tool_trace = []
    turn_cards = []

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
        nonlocal delivered, labelled, song_card_sent
        if not touched_song_project or song_card_sent or song_conversation_id is None:
            return
        try:
            from song import tools as song_tools
            card = await song_tools.card_for_project(
                touched_song_project, ctx=ctx, conversation_id=song_conversation_id,
            )
        except Exception:
            card = None
        if not card:
            return
        if byok and not labelled:
            yield label()
            labelled = True
        state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
        delivered = True
        song_card_sent = True
        state.song_project_id = card.get("project_id")
        turn_cards.append(card)
        yield chat._sse({"card": card, "append": True})

    async def save_delivered():
        nonlocal persistence_failed, persisted_image_path
        if delivered and not state.response_saved:
            saved_image_path = image_path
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
                                state.billable = state.billable or billable_pending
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
                        if delivered and state.full_response:
                            separator = "\n\n"[:max(0, _MAX_VISIBLE_CHARS - visible_chars)]
                            state.full_response += separator
                            if visible_chars > 0 and separator:
                                assistant_text += separator
                                visible_chars += len(separator)
                                yield chat._sse({"text": separator})
                    text = raw_text[:max(0, _MAX_VISIBLE_CHARS - visible_chars)]
                    if text:
                        if byok and not labelled:
                            yield label()
                            labelled = True
                        state.full_response += text
                        assistant_text += text
                        visible_chars += len(text)
                        delivered = True
                        yield chat._sse({"text": text})
                    if visible_chars >= _MAX_VISIBLE_CHARS:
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

            if visible_chars >= _MAX_VISIBLE_CHARS:
                state.trace["agent_stop"] = "text_limit"
                break
            if refused:
                state.trace["agent_stop"] = "refusal"
                if not assistant_text.strip() and not delivered:
                    raise RefusalError()
                if assistant_text.strip():
                    suffix = "（模型中止了这条回复）"[:max(0, _MAX_VISIBLE_CHARS - visible_chars)]
                    if suffix:
                        state.full_response += suffix
                        assistant_text += suffix
                        visible_chars += len(suffix)
                        yield chat._sse({"text": suffix})
                break
            if stop in {"length", "max_tokens"}:
                state.trace["agent_stop"] = "max_tokens"
                break
            if not calls:
                if (
                    tool_autonomy.autonomy_nudge_enabled()
                    and not forbid
                    and not crisis
                    and mode == "friend"
                    and prior_nudges < 1
                    and not last_answer
                    and tools_executed < _TOOL_CALL_LIMIT
                    and visible_chars < _MAX_VISIBLE_CHARS
                    and _clock() < deadline
                ):
                    try:
                        completion = tool_autonomy.evaluate_completion_quality(
                            ctx.message,
                            round_text or assistant_text,
                            tool_trace=turn_tool_trace,
                            cards_sent=turn_cards,
                            available_tools=sorted(client_names),
                            permissions=permissions,
                            mode=mode,
                            crisis_level=state.crisis_level,
                            prior_nudges=prior_nudges,
                        )
                        if tool_autonomy.should_trigger_autonomy_nudge(
                            completion,
                            cards_sent=turn_cards,
                            image_success=image_success,
                            tool_trace=turn_tool_trace,
                            prior_nudges=prior_nudges,
                        ):
                            prior_nudges += 1
                            state.trace["agent_autonomy_nudges"] = prior_nudges
                            messages.append({"role": "assistant", "content": round_text or ""})
                            messages.append({"role": "user", "content": completion["nudge_message"]})
                            continue
                    except Exception:
                        pass
                state.trace["agent_stop"] = "end_turn"
                break
            was_last_answer = last_answer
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
                result_text = "工具暂时不可用"
                if was_last_answer or last_answer:
                    result_text = claude._TOOL_LIMIT_RESULT
                    last_answer = True
                    tool_messages.append({
                        "role": "tool", "tool_call_id": call["id"], "content": result_text,
                    })
                    continue
                if tools_executed >= _TOOL_CALL_LIMIT:
                    result_text = claude._TOOL_LIMIT_RESULT
                    last_answer = True
                    tool_messages.append({
                        "role": "tool", "tool_call_id": call["id"], "content": result_text,
                    })
                    continue
                tools_executed += 1
                errors_before = state.trace["agent_tool_errors"]
                repaired = None
                if not forbid and not crisis and mode == "friend":
                    try:
                        repaired = tool_autonomy.repair_tool_call(
                            name,
                            args,
                            client_names=client_names,
                            permissions=permissions,
                            user_message=ctx.message,
                            history=ctx.history,
                            mode=mode,
                            crisis_level=state.crisis_level,
                        )
                        if repaired["accepted"] and repaired["tool_name"] in client_names:
                            name = repaired["tool_name"]
                            args = repaired["arguments"]
                        elif (
                            repaired.get("tool_name") in client_names
                            and isinstance(repaired.get("arguments"), dict)
                        ):
                            if name == "get_weather" and repaired.get("error_message") == claude._CITY_PRIVACY_RESULT:
                                pass
                            elif repaired.get("arguments"):
                                args = repaired["arguments"]
                    except Exception:
                        repaired = None
                state.trace["agent_tools"].append(name)
                if byok and not labelled:
                    yield label()
                    labelled = True
                if name not in client_names:
                    state.trace["agent_tool_errors"] += 1
                    result_text = "工具暂时不可用"
                    turn_tool_trace.append({"tool": name, "name": name, "ok": False, "error": result_text})
                    tool_messages.append({
                        "role": "tool", "tool_call_id": call["id"], "content": result_text,
                    })
                    continue
                if (
                    isinstance(repaired, dict)
                    and not repaired.get("accepted")
                    and name in ("get_hot_topics", "plan_travel", "plan_route", "web_search", "fetch_card")
                    and repaired.get("recoverable")
                ):
                    state.trace["agent_tool_errors"] += 1
                    result_text = tool_autonomy.format_tool_recovery(repaired)
                    turn_tool_trace.append({"tool": name, "name": name, "ok": False, "error": result_text})
                    tool_messages.append({
                        "role": "tool", "tool_call_id": call["id"], "content": result_text,
                    })
                    continue
                if name != "generate_image":
                    ev = tool_whispers.whisper_for_tool(name, whisper_state)
                    if ev is not None:
                        yield chat._sse(ev)
                if name in song_tool_names:
                    if song_conversation_id is None:
                        try:
                            from agent_store import resolve_chat_conversation
                            resolved = await resolve_chat_conversation(ctx.user, None)
                            song_conversation_id = resolved["conversation"]["id"]
                        except Exception:
                            song_conversation_id = None
                    if song_conversation_id is None:
                        result_text = "写歌工具暂时不可用"
                        state.trace["agent_tool_errors"] += 1
                    else:
                        from song import tools as song_tools
                        song_context = {}
                        try:
                            result_text = await song_tools.execute(
                                name, args, ctx=ctx,
                                conversation_id=song_conversation_id,
                                context=song_context,
                            )
                        except Exception:
                            result_text = "写歌工具暂时不可用"
                            state.trace["agent_tool_errors"] += 1
                        else:
                            if song_context.get("project_id"):
                                touched_song_project = song_context["project_id"]
                elif name in claude._NOVEL_CLIENT_INTENTS:
                    try:
                        params, error = claude._novel_tool_params(name, args)
                        if error:
                            result_text = error
                            state.trace["agent_tool_errors"] += 1
                        else:
                            task = asyncio.create_task(chat.run_slow(
                                chat.execute_intent, claude._NOVEL_CLIENT_INTENTS[name], params,
                                username=ctx.user, auth_method=ctx.auth_method,
                            ))
                            try:
                                async with aclosing(_wait_task(task, deadline, ": tool\n\n", _TOOL_HEARTBEAT_SECONDS)) as waiting:
                                    async for event in waiting:
                                        yield event
                                result = task.result()
                            except (claude._AgentBudgetError, chat.ResourceNotFound):
                                raise
                            except Exception:
                                result = "小说暂时无法读取，请稍后再试。"
                                state.trace["agent_tool_errors"] += 1
                            if isinstance(result, dict) and result.get("type") == "card":
                                result_text = str(result.get("error") or "\n".join(result.get("points") or []))
                                if result.get("error"):
                                    state.trace["agent_tool_errors"] += 1
                                state.full_response += "［卡片：" + chat._summarize_card_for_history(result) + "］"
                                delivered = True
                                turn_cards.append(result)
                                yield chat._sse({"card": result, "append": True})
                            else:
                                result_text = (
                                    result.get("model_text", result.get("text", ""))
                                    if isinstance(result, dict) else result
                                )
                                if isinstance(result, dict) and not result.get("success"):
                                    state.trace["agent_tool_errors"] += 1
                    finally:
                        if name == "start_film":
                            _clear_pulse_studio_cache(state)
                elif name in claude._DISCUSS_CLIENT_INTENTS:
                    params = claude._discuss_tool_params(name, args)
                    task = asyncio.create_task(chat.run_slow(
                        chat.execute_intent, claude._DISCUSS_CLIENT_INTENTS[name], params,
                        username=ctx.user, auth_method=ctx.auth_method,
                    ))
                    try:
                        async with aclosing(_wait_task(task, deadline, ": tool\n\n", _TOOL_HEARTBEAT_SECONDS)) as waiting:
                            async for event in waiting:
                                yield event
                        result = task.result()
                    except (claude._AgentBudgetError, chat.ResourceNotFound):
                        raise
                    except Exception:
                        result = "讨论群暂时无法读取，请稍后再试。"
                        state.trace["agent_tool_errors"] += 1
                    if isinstance(result, dict) and result.get("type") == "card":
                        result_text = str(result.get("error") or "\n".join(result.get("points") or []))
                        if result.get("error"):
                            state.trace["agent_tool_errors"] += 1
                        state.full_response += "［卡片：" + chat._summarize_card_for_history(result) + "］"
                        delivered = True
                        turn_cards.append(result)
                        yield chat._sse({"card": result, "append": True})
                    else:
                        result_text = (
                            result.get("model_text", result.get("text", ""))
                            if isinstance(result, dict) else result
                        )
                        if isinstance(result, dict) and not result.get("success"):
                            state.trace["agent_tool_errors"] += 1
                elif name == "draft_novel":
                    if draft_written:
                        result_text = "本轮已写过一份草稿，请直接回答主人"
                    else:
                        from novel.drafts import count_open_drafts, create_draft, validate_draft_args
                        clean, error = await validate_draft_args(args)
                        if error:
                            result_text = error
                            state.trace["agent_tool_errors"] += 1
                        else:
                            try:
                                if draft_conversation_id is None:
                                    from agent_store import resolve_chat_conversation
                                    resolved = await resolve_chat_conversation(ctx.user, None)
                                    draft_conversation_id = resolved["conversation"]["id"]
                                open_drafts = await count_open_drafts(ctx.user)
                                if open_drafts >= 50:
                                    result_text = "未使用的草稿太多，请先到书斋建书或删除"
                                else:
                                    draft = await create_draft(
                                        ctx.user, draft_conversation_id, clean["title"], clean["seed_idea"], clean["target"],
                                    )
                                    draft_id = draft["id"]
                                    card = {
                                        "type": "card", "subtype": "novel_draft", "source": "书斋",
                                        "points": [f"草稿《{clean['title']}》已送到书斋", "到书斋确认智能体与预算后开始写作"],
                                        "draft_id": draft_id, "url": f"/novels/new?draft={draft_id}", "error": False,
                                    }
                                    result_text = "\n".join(card["points"])
                                    draft_written = True
                                    state.novel_draft_id = draft_id
                                    state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
                                    delivered = True
                                    turn_cards.append(card)
                                    yield chat._sse({"card": card, "append": True})
                            except Exception:
                                result_text = "书斋草稿暂时不可用"
                                state.trace["agent_tool_errors"] += 1
                elif name == "draft_novel_feedback":
                    if feedback_written:
                        result_text = "本轮已写过一张修改意见卡，请直接回答主人"
                    else:
                        try:
                            from studio import novel_chat
                            from novel import service
                            from novel.feedback import create_feedback, validate_feedback_args
                            book, error = await novel_chat._resolve(ctx.user, args.get("book"))
                            if error:
                                result_text = error
                                state.trace["agent_tool_errors"] += 1
                            else:
                                detail = await service.detail(ctx.user, book["id"])
                                clean, error = validate_feedback_args(args, detail)
                                if error:
                                    result_text = error
                                    state.trace["agent_tool_errors"] += 1
                                else:
                                    if feedback_conversation_id is None:
                                        from agent_store import resolve_chat_conversation
                                        resolved = await resolve_chat_conversation(ctx.user, None)
                                        feedback_conversation_id = resolved["conversation"]["id"]
                                    created = await create_feedback(
                                        ctx.user, feedback_conversation_id, detail, clean,
                                    )
                                    card = {"type": "card", "subtype": "novel_feedback", "source": "书斋",
                                            "points": [f"修改意见《{clean['title']}》", "交给编辑部、重新定稿都要作者在卡片上点按钮"],
                                            "feedback_id": created["id"], "error": False}
                                    feedback_written = True
                                    state.novel_feedback_id = created["id"]
                                    state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
                                    delivered = True
                                    turn_cards.append(card)
                                    yield chat._sse({"card": card, "append": True})
                                    K = clean["awaiting_chapter"]
                                    S = clean["status"]
                                    M = clean["max_chapters"]
                                    A = clean["automation"]
                                    F = created["awaiting_is_final"]
                                    parts = [f"修改意见卡已放进聊天：《{clean['title']}》。卡片上的内容还没有生效，要等作者自己点按钮。"]
                                    if clean["next_chapters"]:
                                        if S == "awaiting_end":
                                            parts.append("「以后的章节」要作者点「交给编辑部」才会交出；这本书正等作者确认完结，只有作者选择再写几章，编辑部才会看到。")
                                        elif K is not None and (F or (M is not None and K >= M)):
                                            parts.append(f"「以后的章节」要作者点「交给编辑部」才会交出；第 {K} 章会是这本书的最后一章，只有作者选择再写几章，编辑部才会看到。")
                                        elif K is not None:
                                            parts.append(f"「以后的章节」要作者点「交给编辑部」才会交出；这本书正等作者确认第 {K} 章细纲，交出后要到第 {K + 1} 章规划细纲时编辑部才会看到。")
                                        else:
                                            parts.append("「以后的章节」要作者点「交给编辑部」才会交出，编辑部只在下一次为新的一章规划细纲时参考一次。")
                                        parts.append("留言只用一次，不会长期生效，交出后不能撤回。")
                                    if clean["current_plan"]:
                                        parts.append(f"「第 {K} 章细纲」要作者点「带着这些要求重新定稿」并在确认框里确认后才会重新定稿；编辑部看不到现在这一版细纲。")
                                    if K is not None and not clean["current_plan"] and A == "per_chapter":
                                        parts.append(f"如果有只针对第 {K} 章的要求，请告诉作者可以在书斋里直接改第 {K} 章细纲，或者下一轮再出一张带 current_plan 的卡。")
                                    if clean["written"]:
                                        parts.append("已写章节的问题只给作者看，书斋不会自动修改，要作者自己去书斋改稿：改最新写好的一章会重新归档（可能扣草莓）；改较早的章会让后面已写的章永久待复核（短片工作室照收，会标出待复核），故事圣经与章节摘要也不会重算。")
                                    parts.append("请如实告诉作者，不要说已经交给编辑部或已经改好。")
                                    result_text = "".join(parts)
                        except Exception:
                            result_text = "修改意见卡暂时不可用"
                            state.trace["agent_tool_errors"] += 1
                elif name == "draft_discuss_task":
                    if discuss_task_written:
                        result_text = "本轮已写过一张任务卡，请直接回答主人"
                    else:
                        try:
                            from discuss import cards as discuss_cards
                            clean, error = await discuss_cards.validate_task_args(args)
                            if error:
                                result_text = error
                                state.trace["agent_tool_errors"] += 1
                            else:
                                if discuss_task_conversation_id is None:
                                    from agent_store import resolve_chat_conversation
                                    resolved = await resolve_chat_conversation(ctx.user, None)
                                    discuss_task_conversation_id = resolved["conversation"]["id"]
                                open_tasks = await discuss_cards.count_open_task_cards(ctx.user)
                                if open_tasks >= 50:
                                    result_text = "未使用的任务卡太多，请先到讨论群建群"
                                else:
                                    created = await discuss_cards.create_task_card(
                                        ctx.user, discuss_task_conversation_id, clean["request"],
                                        clean["materials"], clean["max_rounds"], clean["budget_strawberries"],
                                    )
                                    task_id = created["id"]
                                    card = {
                                        "type": "card", "subtype": "discuss_task", "source": "讨论群",
                                        "points": ["讨论群任务卡已备好", "作者在卡片上确认后才建群"],
                                        "task_id": task_id, "error": False,
                                    }
                                    result_text = "讨论群任务卡已放进聊天。还没有建群，也没有扣费，要等作者自己在卡片上确认。请如实告诉作者，不要说已经建群或已经开工。"
                                    discuss_task_written = True
                                    state.discuss_task_id = task_id
                                    state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
                                    delivered = True
                                    turn_cards.append(card)
                                    yield chat._sse({"card": card, "append": True})
                        except Exception:
                            result_text = "讨论群任务卡暂时不可用"
                            state.trace["agent_tool_errors"] += 1
                elif name == "draft_discuss_note":
                    if discuss_note_written:
                        result_text = "本轮已写过一张意见卡，请直接回答主人"
                    else:
                        try:
                            from discuss import cards as discuss_cards
                            from discuss import chat as discuss_chat
                            group, error = await discuss_chat.resolve_group(ctx.user, args.get("group"))
                            if error:
                                result_text = error
                                state.trace["agent_tool_errors"] += 1
                            else:
                                clean, error = discuss_cards.validate_note_text(args.get("text"))
                                if error:
                                    result_text = error
                                    state.trace["agent_tool_errors"] += 1
                                else:
                                    title = discuss_chat.display_title(group)
                                    if group.get("status") in ("closed", "failed"):
                                        result_text = f"《{title}》已经结束，不能再插话"
                                        state.trace["agent_tool_errors"] += 1
                                    else:
                                        if discuss_note_conversation_id is None:
                                            from agent_store import resolve_chat_conversation
                                            resolved = await resolve_chat_conversation(ctx.user, None)
                                            discuss_note_conversation_id = resolved["conversation"]["id"]
                                        created = await discuss_cards.create_note_card(
                                            ctx.user, discuss_note_conversation_id, group["id"], title, clean,
                                        )
                                        note_id = created["id"]
                                        card = {
                                            "type": "card", "subtype": "discuss_note", "source": "讨论群",
                                            "points": [f"给《{title}》的意见", "作者点卡片上的按钮后才送进群"],
                                            "note_id": note_id, "error": False,
                                        }
                                        result_text = f"意见卡已放进聊天：《{title}》。这句话还没有送进群，要等作者自己点按钮。请如实告诉作者，不要说已经送进群。"
                                        if group.get("status") == "done":
                                            result_text += "这个群已经完成，作者送出意见后还要到群里点『按意见返工』才会继续。"
                                        discuss_note_written = True
                                        state.discuss_note_id = note_id
                                        state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
                                        delivered = True
                                        turn_cards.append(card)
                                        yield chat._sse({"card": card, "append": True})
                        except Exception:
                            result_text = "意见卡暂时不可用"
                            state.trace["agent_tool_errors"] += 1
                elif name == "generate_image":
                    validated = validate_image_tool_call({"name": name, "arguments": args})
                    if image_success:
                        result_text = claude._IMAGE_LIMIT_RESULT
                    elif validated is None:
                        result_text = "这次没能生成图片，请再描述一次想画的画面。"
                        state.trace["agent_tool_errors"] += 1
                        yield chat._sse({"status": "image_failed", "source": "tool"})
                    else:
                        result = {}
                        owned_image_result = result
                        image_prefix = state.full_response
                        image_text = ""
                        previous_error = state.trace.get("error")
                        execution = chat._stream_image_execution(
                            ctx, state, validated["prompt"], source="tool", lead_text="",
                            model_id=validated.get("model"), aspect_ratio=validated.get("aspect_ratio"),
                            agent_result=result,
                        )
                        try:
                            async with aclosing(execution):
                                while True:
                                    task = asyncio.create_task(anext(execution, chat._STREAM_END))
                                    async with aclosing(_wait_task(
                                        task, deadline, ": generating-image\n\n", chat._IMAGE_HEARTBEAT_SECONDS,
                                    )) as waiting:
                                        async for event in waiting:
                                            yield event
                                    event = task.result()
                                    if event is chat._STREAM_END:
                                        break
                                    if event.startswith("data: "):
                                        payload = json.loads(event[6:])
                                        if payload.get("error"):
                                            result["error"] = payload["error"]
                                            continue
                                        if "generated_image" in payload:
                                            image_success = True
                                            image_path = payload["generated_image"]["image_path"]
                                            chat.claim_pending_generated_image(ctx.user, image_path)
                                            delivered = True
                                            billable_pending = True
                                            state.full_response = image_prefix
                                        if "text" in payload:
                                            text = payload["text"][:max(0, _MAX_VISIBLE_CHARS - visible_chars)]
                                            visible_chars += len(text)
                                            image_text += text
                                            state.full_response = image_prefix + image_text
                                            if not text:
                                                continue
                                            event = chat._sse({**payload, "text": text})
                                    yield event
                        except (claude._AgentBudgetError, chat.ResourceNotFound):
                            raise
                        except Exception:
                            result["error"] = "图片生成失败，请稍后再试"
                        finally:
                            if previous_error is None:
                                state.trace.pop("error", None)
                            else:
                                state.trace["error"] = previous_error
                        image_success = image_success or bool(result.get("success"))
                        if image_success:
                            image_path = result.get("image_path", image_path)
                            billable_pending = True
                            delivered = True
                            result_text = f"图片已生成并展示给主人（模型：{result.get('model', '')}，比例：{result.get('aspect_ratio', '')}）"
                        else:
                            result_text = result.get("error") or "图片生成失败，请稍后再试"
                            state.trace["agent_tool_errors"] += 1
                            yield chat._sse({"status": "image_failed", "source": "tool"})
                elif name == "list_studio_projects":
                    from studio import gate as studio_gate
                    if not studio_gate.allow_studio(ctx.user, getattr(ctx, "auth_method", None)):
                        result_text = "你没有短片工作室的使用权限。"
                        state.trace["agent_tool_errors"] += 1
                    else:
                        try:
                            from studio import store as studio_store
                            projects = None
                            if hasattr(state, "_workspace_pulse_studio_projects"):
                                cached = getattr(state, "_workspace_pulse_studio_projects")
                                if (
                                    isinstance(cached, dict)
                                    and cached.get("owner") == ctx.user
                                    and isinstance(cached.get("projects"), list)
                                ):
                                    projects = cached["projects"]
                            if projects is None:
                                projects = await studio_store.list_projects(ctx.user)
                        except Exception as exc:
                            from services import tool_envelope
                            result_text = tool_envelope.sanitize_tool_error("list_studio_projects", str(exc))
                            state.trace["agent_tool_errors"] += 1
                        else:
                            from services import tool_envelope
                            result_text = tool_envelope.wrap_tool_output(
                                "list_studio_projects", _studio_projects_text(projects), untrusted=True,
                            )
                elif name == "read_studio_project":
                    try:
                        from services import unified_tools
                        result_text, is_error = await unified_tools.execute_read_studio_project(
                            ctx.user, getattr(ctx, "auth_method", None), args,
                        )
                        if is_error:
                            state.trace["agent_tool_errors"] += 1
                    except Exception as exc:
                        from services import tool_envelope
                        result_text = tool_envelope.sanitize_tool_error("read_studio_project", str(exc))
                        state.trace["agent_tool_errors"] += 1
                elif name == "read_local_watch":
                    try:
                        from services import unified_tools
                        result_text, is_error = await unified_tools.execute_read_local_watch(ctx.user, args)
                        if is_error:
                            state.trace["agent_tool_errors"] += 1
                    except Exception as exc:
                        from services import tool_envelope
                        result_text = tool_envelope.sanitize_tool_error("read_local_watch", str(exc))
                        state.trace["agent_tool_errors"] += 1
                elif name in ("web_search", "fetch_card"):
                    query = args.get("query")
                    if not isinstance(query, str) or not query.strip():
                        result_text = "工具参数不完整，请先向主人询问"
                        state.trace["agent_tool_errors"] += 1
                    else:
                        function = _resolve_web_tool(name)
                        task = asyncio.create_task(chat.run_slow(function, query.strip()))
                        try:
                            async with aclosing(_wait_task(task, deadline, ": tool\n\n", _TOOL_HEARTBEAT_SECONDS)) as waiting:
                                async for event in waiting:
                                    yield event
                            card = task.result()
                        except (claude._AgentBudgetError, chat.ResourceNotFound):
                            raise
                        except Exception:
                            card = {"type": "card", "source": name, "points": [], "error": True, "message": "工具暂时不可用，请稍后再试"}
                        result_text = claude._tool_result_text(name, card)
                        if isinstance(card, dict) and card.get("error"):
                            state.trace["agent_tool_errors"] += 1
                        if isinstance(card, dict) and card.get("type") == "card":
                            billable_pending = billable_pending or chat._tool_billable(name, card)
                            state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
                            delivered = True
                            turn_cards.append(card)
                            yield chat._sse({"card": card, "append": True})
                else:
                    required = {
                        "get_weather": ("city",),
                        "plan_travel": ("query",),
                        "plan_route": ("origin", "destination"),
                        "get_hot_topics": ("source",),
                    }.get(name, ())
                    params = {key: args.get(key) for key in required}
                    valid = all(isinstance(value, str) and value.strip() for value in params.values())
                    if name == "get_weather":
                        city = claude._city_is_allowed(ctx, params.get("city"))
                        valid = valid and bool(city)
                        params = {"city": city}
                        if not city:
                            valid = False
                            result_text = claude._CITY_PRIVACY_RESULT
                        else:
                            result_text = "工具参数不完整，请先向主人询问"
                    else:
                        result_text = "工具参数不完整，请先向主人询问"
                    if name == "get_hot_topics" and params.get("source") not in ("微博", "知乎", "抖音", "B站", "头条"):
                        valid = False
                    if not valid:
                        state.trace["agent_tool_errors"] += 1
                    if valid:
                        cap = chat.check_chat_daily_cap("weather", ctx.user, hit=True) if name == "get_weather" else None
                        if cap:
                            result_text = cap
                            state.trace["agent_tool_errors"] += 1
                        else:
                            intent = claude._CLIENT_INTENTS[name]
                            task = asyncio.create_task(chat.run_slow(chat.execute_intent, intent, params))
                            try:
                                async with aclosing(_wait_task(task, deadline, ": tool\n\n", _TOOL_HEARTBEAT_SECONDS)) as waiting:
                                    async for event in waiting:
                                        yield event
                                card = task.result()
                            except (claude._AgentBudgetError, chat.ResourceNotFound):
                                raise
                            except Exception:
                                card = {"type": "card", "source": name, "points": [], "error": True, "message": "工具暂时不可用，请稍后再试"}
                            result_text = claude._tool_result_text(name, card)
                            if isinstance(card, dict) and card.get("error"):
                                state.trace["agent_tool_errors"] += 1
                            if isinstance(card, dict) and card.get("type") == "card":
                                billable_pending = billable_pending or chat._tool_billable(intent, card)
                                state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
                                delivered = True
                                turn_cards.append(card)
                                yield chat._sse({"card": card, "append": True})
                if not isinstance(result_text, str):
                    result_text = str(result_text) if result_text is not None else ""
                tool_ok = state.trace["agent_tool_errors"] == errors_before
                turn_tool_trace.append({
                    "tool": name,
                    "name": name,
                    "args": args if isinstance(args, dict) else {},
                    "ok": tool_ok,
                    "error": "" if tool_ok else result_text,
                })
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
        if not delivered:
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
        if delivered:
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
        image_path = image_path or (owned_image_result or {}).get("image_path")
        if image_path:
            chat.release_pending_generated_image(ctx.user, image_path)
        if image_path and image_path != persisted_image_path:
            chat.delete_uploaded_files([image_path])
