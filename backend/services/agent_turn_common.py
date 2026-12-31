"""Shared turn orchestration helpers for the Claude and domestic agent engines."""
from __future__ import annotations

import asyncio
from contextlib import aclosing
from copy import deepcopy
import os
import sys
from typing import Any

import anyio

from services import agent_tool_dispatch
from utils.beijing_time import beijing_now


def load_ext_intent_bridge() -> Any | None:
    """Lazy-load services.ext_intent_bridge when external tools are enabled."""
    if "services.ext_intent_bridge" in sys.modules:
        return sys.modules["services.ext_intent_bridge"]
    try:
        from services import ext_intent_bridge
        return ext_intent_bridge
    except ImportError:
        return None


def new_turn_tool_state(conversation_id: str | None) -> agent_tool_dispatch.TurnToolState:
    """Initialize per-turn tool dispatch state bound to the active conversation."""
    return agent_tool_dispatch.TurnToolState(
        conversation_id=conversation_id, song_conversation_id=conversation_id,
        draft_conversation_id=conversation_id, feedback_conversation_id=conversation_id,
        discuss_task_conversation_id=conversation_id, discuss_note_conversation_id=conversation_id,
    )


def _raw_pulse_snapshot(state):
    return state.get("_workspace_pulse_snapshot") if isinstance(state, dict) else getattr(state, "_workspace_pulse_snapshot", None)


async def _wait_thinking(task, deadline: float, wait_task, heartbeat_seconds: float):
    async with aclosing(wait_task(task, deadline, ": thinking\n\n", heartbeat_seconds)) as waiting:
        async for event in waiting:
            yield event


async def collect_turn_context_sections(
    ctx, state, *, song_block_fn, default_tool_names_fn,
    dynamic_enabled: bool = True, beijing_now_fn=None,
) -> tuple[list[str], list[str]]:
    """Collect base header/song blocks and 950-char budgeted dynamic context parts."""
    now = (beijing_now_fn or beijing_now)()
    weekday = "一二三四五六日"[now.weekday()]
    base_parts = [f"（当前北京时间：{now.year}年{now.month}月{now.day}日 周{weekday} {now:%H:%M}）"]
    song_block = await song_block_fn(ctx, state)
    if song_block:
        base_parts.append(song_block)
    trace = getattr(state, "trace", None)
    mode = trace.get("mode", "friend") if isinstance(trace, dict) else "friend"
    if not isinstance(mode, str) or not mode:
        mode = "friend"
    forbid_reason = trace.get("agent_forbid_reason") if isinstance(trace, dict) else None
    crisis = bool(getattr(state, "crisis", False) or getattr(state, "crisis_level", None) is not None)
    dyn_parts: list[str] = []
    if dynamic_enabled and not crisis and mode == "friend" and not forbid_reason:
        user_id = str(getattr(ctx, "user", "") or "")
        dyn_budget = 950
        try:
            from services import workspace_pulse
            pulse = await workspace_pulse.collect_workspace_pulse(
                ctx, state, mode=mode, forbid_tools=bool(forbid_reason), include_song=not bool(song_block),
            )
        except Exception:
            pulse = ""
        if pulse:
            dyn_parts.append(pulse[:dyn_budget])
        try:
            from services import habit_memory
            habit_guidance = habit_memory.extract_turn_habit_guidance(
                ctx, state, mode=mode, forbid_tools=bool(forbid_reason),
            )
        except Exception:
            habit_guidance = ""
        if habit_guidance:
            rem = max(0, dyn_budget - len("\n".join(dyn_parts)) - (1 if dyn_parts else 0))
            if rem > 0:
                dyn_parts.append(habit_guidance[:rem])
        try:
            from services import runtime_evolution, tool_autonomy
            raw_snap = _raw_pulse_snapshot(state)
            owned_snap = (
                raw_snap.get("snapshot")
                if isinstance(raw_snap, dict) and user_id and raw_snap.get("owner") == user_id
                and isinstance(raw_snap.get("snapshot"), dict) else None
            )
            evo_state = await runtime_evolution.load_evolution_state(user_id)
            turn_tool_names = getattr(state, "_autonomy_tool_names", None)
            if turn_tool_names is None:
                turn_tool_names = default_tool_names_fn(ctx, state)
            perms = tool_autonomy.permissions_from_tools(turn_tool_names)
            rem = max(0, dyn_budget - len("\n".join(dyn_parts)) - (1 if dyn_parts else 0))
            autonomy_brief = tool_autonomy.build_autonomy_brief(
                getattr(ctx, "message", "") or getattr(ctx, "user_content", "") or "",
                history=getattr(ctx, "history", None), permissions=perms,
                available_tools=turn_tool_names, pulse_snapshot=owned_snap,
                lessons=evo_state.get("lessons"), user_id=user_id, mode=mode,
                crisis_level=getattr(state, "crisis_level", None),
                forbid_tools=bool(forbid_reason), max_chars=min(360, rem),
            )
            if autonomy_brief and rem > 0:
                dyn_parts.append(autonomy_brief[:rem])
        except Exception:
            pass
    return base_parts, dyn_parts


async def collect_turn_context_parts(
    ctx, state, *, song_block_fn, default_tool_names_fn,
    dynamic_enabled: bool = True, beijing_now_fn=None,
) -> list[str]:
    """Collect flattened base and dynamic context text fragments for a turn."""
    base_parts, dyn_parts = await collect_turn_context_sections(
        ctx, state, song_block_fn=song_block_fn, default_tool_names_fn=default_tool_names_fn,
        dynamic_enabled=dynamic_enabled, beijing_now_fn=beijing_now_fn,
    )
    return base_parts + dyn_parts


async def prepare_turn_preface(
    ctx, state, *, chat, deadline: float, wait_task,
    heartbeat_seconds: float, now_fn, budget_exc_cls, out: dict,
):
    """Clear stale pending state, detect mode, and ensure active conversation."""
    task = asyncio.create_task(asyncio.to_thread(chat.get_pending, ctx.state_key))
    async for event in _wait_thinking(task, deadline, wait_task, heartbeat_seconds):
        yield event
    if task.result():
        task = asyncio.create_task(asyncio.to_thread(chat.clear_pending, ctx.state_key))
        async for event in _wait_thinking(task, deadline, wait_task, heartbeat_seconds):
            yield event
        task.result()
    if ctx.has_image:
        mode = "friend"
    else:
        task = asyncio.create_task(asyncio.to_thread(
            chat.detect_mode, chat.client, ctx.state_key, ctx.message, ctx.history,
        ))
        async for event in _wait_thinking(task, deadline, wait_task, heartbeat_seconds):
            yield event
        mode = task.result()
    task = asyncio.create_task(chat._ensure_active_conversation(ctx))
    async for event in _wait_thinking(task, deadline, wait_task, heartbeat_seconds):
        yield event
    task.result()
    if now_fn() >= deadline:
        raise budget_exc_cls()
    state.trace["mode"] = mode
    out["mode"] = mode


def evaluate_turn_tool_gate(
    ctx, state, *, mode: str, crisis: bool, candidate_names: set[str], check_policy: bool = True,
) -> tuple[bool, str, dict[str, bool] | None]:
    """Enforce crisis/mirror fail-closed and intent-policy + autonomy tool gating."""
    from services import tool_autonomy

    forbid, forbid_reason, perms = False, "", None
    if crisis:
        forbid, forbid_reason = True, "crisis"
        perms = tool_autonomy.permissions_from_tools(set())
    elif mode == "mirror":
        forbid, forbid_reason = True, "mode_mirror"
        perms = tool_autonomy.permissions_from_tools(set())
    elif check_policy:
        from services import agent_intent_policy
        perms = tool_autonomy.permissions_from_tools(candidate_names)
        forbid, forbid_reason = agent_intent_policy.should_forbid_tools(
            ctx.message, ctx.history, mode=mode, crisis_level=state.crisis_level,
        )
        try:
            gate = tool_autonomy.evaluate_tool_gate(
                ctx.message, ctx.history, mode=mode, crisis_level=state.crisis_level, permissions=perms,
            )
            if gate["forbid"] and not forbid:
                forbid, forbid_reason = True, gate["forbid_reason"] or "complaint"
            elif not gate["forbid"] and forbid and forbid_reason not in ("crisis", "mode_mirror"):
                forbid, forbid_reason = False, ""
        except Exception:
            pass
    else:
        try:
            gate = tool_autonomy.evaluate_tool_gate(
                ctx.message, ctx.history, mode=mode, crisis_level=state.crisis_level,
                permissions=tool_autonomy.permissions_from_tools(candidate_names),
            )
            if gate["forbid"] and gate.get("forbid_reason") in ("crisis", "mode_mirror"):
                forbid, forbid_reason = True, gate["forbid_reason"]
        except Exception:
            pass
    if forbid:
        state.trace["agent_forbid_reason"] = forbid_reason
        state._autonomy_tool_names = set()
    else:
        state._autonomy_tool_names = set(candidate_names) if check_policy else set()
    return forbid, forbid_reason, perms


async def prefetch_messages_and_external_catalog(
    ctx, state, *, messages_fn, crisis: bool, mode: str, forbid_reason: str,
    deadline: float, wait_task, heartbeat_seconds: float, budget_exc_cls, out: dict,
):
    """Overlap message assembly with external tool catalog prefetch under shielded cleanup."""
    ext_eligible = (
        os.getenv("CHLOE_EXTERNAL_TOOLS", "0") == "1"
        and not crisis and mode != "mirror" and forbid_reason not in ("crisis", "mode_mirror")
    )
    ext_prefetch_task = None
    ext_catalog, ext_health_map = [], {}
    try:
        task = asyncio.create_task(messages_fn(ctx, state))
        if ext_eligible:
            try:
                from services import external_tools_store
                ext_prefetch_task = asyncio.create_task(external_tools_store.list_active_tools_for_turn(ctx.user))
            except Exception:
                ext_prefetch_task = None
        async for event in _wait_thinking(task, deadline, wait_task, heartbeat_seconds):
            yield event
        messages = task.result()
        if ext_prefetch_task is not None:
            try:
                async for event in _wait_thinking(ext_prefetch_task, deadline, wait_task, heartbeat_seconds):
                    yield event
                fetched = ext_prefetch_task.result()
                if isinstance(fetched, tuple) and len(fetched) == 2:
                    raw_cat, raw_hmap = fetched
                    if isinstance(raw_cat, list):
                        ext_catalog = raw_cat
                    if isinstance(raw_hmap, dict):
                        ext_health_map = raw_hmap
            except (budget_exc_cls, asyncio.CancelledError):
                raise
            except Exception:
                ext_catalog, ext_health_map = [], {}
    finally:
        if ext_prefetch_task is not None:
            if not ext_prefetch_task.done():
                ext_prefetch_task.cancel()
            with anyio.CancelScope(shield=True):
                await asyncio.gather(ext_prefetch_task, return_exceptions=True)
    out.update(messages=messages, ext_catalog=ext_catalog, ext_health_map=ext_health_map, ext_eligible=ext_eligible)


def _external_schema_adapter(schema_kind: str):
    from services import external_tools_store
    if schema_kind == "anthropic":
        return external_tools_store.anthropic_external_tool_schema, external_tools_store.SEARCH_EXTERNAL_TOOLS_ANTHROPIC
    return external_tools_store.openai_external_tool_schema, external_tools_store.SEARCH_EXTERNAL_TOOLS_OPENAI


def apply_external_tools_for_turn(
    ctx, state, turn_state, *, messages: list, tools: list, client_names: set[str],
    ext_catalog: list, ext_health_map: dict, forbid: bool, forbid_reason: str,
    mode: str, crisis: bool, schema_kind: str,
) -> tuple[list, set[str], bool]:
    """Run external intent override, owner-isolated discovery, schema and prompt injection."""
    ext_override_allowed = False
    if not ext_catalog or crisis or mode == "mirror":
        return tools, client_names, False
    try:
        bridge = None
        if forbid and forbid_reason not in ("crisis", "mode_mirror"):
            bridge = load_ext_intent_bridge()
            if bridge is not None:
                try:
                    ov = bridge.evaluate_external_intent_override(
                        ctx.message, ctx.history, active_catalog=ext_catalog, base_forbid=True,
                        base_reason=forbid_reason or "", mode=mode, crisis=crisis, crisis_level=state.crisis_level,
                    )
                except Exception:
                    ov = None
                if isinstance(ov, dict) and ov.get("allow_override") is True:
                    ext_override_allowed = True
        if not forbid or ext_override_allowed:
            from services import ext_tool_intelligence
            turn_state.ext_catalog = ext_catalog
            turn_state.ext_health_map = ext_health_map
            raw_habits = agent_tool_dispatch.collect_user_habits_for_external(ctx, state)
            adapted_pulse, adapted_habits = agent_tool_dispatch.adapt_pulse_and_habits_for_external(
                _raw_pulse_snapshot(state), raw_habits, user=ctx.user,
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
                bridge = load_ext_intent_bridge()
            if bridge is not None:
                try:
                    fq = bridge.resolve_followup_intent_query(
                        ctx.message, ctx.history, workspace_pulse=adapted_pulse,
                        last_tool_name=last_tool_name, active_catalog=ext_catalog,
                    )
                    if isinstance(fq, dict) and isinstance(fq.get("expanded_query"), str) and fq["expanded_query"].strip():
                        discovery_query = fq["expanded_query"].strip()
                except Exception:
                    pass
            disc = ext_tool_intelligence.discover_relevant_tools(
                discovery_query, ext_catalog, history=ctx.history, workspace_pulse=adapted_pulse,
                user_habits=adapted_habits, health_map=ext_health_map, max_k=8,
                crisis=crisis, crisis_level=state.crisis_level, mode=mode,
            )
            if not (isinstance(disc.get("reasons"), dict) and "blocked" in disc["reasons"]):
                selected = (disc.get("tools") or [])[:8]
                schema_fn, search_schema = _external_schema_adapter(schema_kind)
                extras, seen_names = [], set(client_names)
                for item in selected:
                    ns = item.get("namespaced_name")
                    if isinstance(ns, str) and ns and ns not in seen_names:
                        turn_state.external_tool_map[ns] = item
                        extras.append(schema_fn(item))
                        seen_names.add(ns)
                if "search_external_tools" not in seen_names:
                    extras.append(deepcopy(search_schema))
                    seen_names.add("search_external_tools")
                tools = list(tools) + extras
                client_names = seen_names
                if bridge is not None:
                    try:
                        ext_brief = bridge.build_external_tools_prompt_brief(selected, total_active_count=len(ext_catalog))
                    except Exception:
                        ext_brief = ""
                    if isinstance(ext_brief, str) and ext_brief.strip():
                        clean = agent_tool_dispatch._strip_bold_text(ext_brief).strip()
                        if clean:
                            prev_sys = state.sys_prompt_final or ""
                            state.sys_prompt_final = f"{prev_sys}\n\n{clean}" if prev_sys else clean
                            if (
                                isinstance(messages, list) and messages
                                and isinstance(messages[0], dict) and messages[0].get("role") == "system"
                            ):
                                cur_m0 = messages[0].get("content")
                                if isinstance(cur_m0, str) and cur_m0 != prev_sys and cur_m0:
                                    messages[0]["content"] = f"{cur_m0}\n\n{clean}"
                                else:
                                    messages[0]["content"] = state.sys_prompt_final
    except Exception:
        pass
    return tools, client_names, ext_override_allowed


def resolve_hallucinated_external_call(
    cand_name: str, *, ctx, turn_state, client_names: set[str], crisis: bool, mode: str,
) -> tuple[str | None, str | None]:
    """Repair a hallucinated external tool name or return zero-bold guidance text."""
    if not (
        isinstance(cand_name, str) and cand_name.strip()
        and os.getenv("CHLOE_EXTERNAL_TOOLS", "0") == "1"
        and not crisis and mode != "mirror"
        and (turn_state.ext_catalog or turn_state.external_tool_map)
    ):
        return None, None
    bridge = load_ext_intent_bridge()
    if bridge is None:
        return None, None
    try:
        res = bridge.resolve_external_tool_call_name(
            cand_name, turn_state.external_tool_map, turn_state.ext_catalog, user_message=ctx.message,
        )
    except Exception:
        return None, None
    if not isinstance(res, dict):
        return None, None
    action = str(res.get("action") or "").strip().lower()
    target = res.get("tool_name")
    if (
        action in ("exact", "repaired") and isinstance(target, str)
        and target in turn_state.external_tool_map and target in client_names
    ):
        return "repaired", target
    if action in ("suggest_search", "ambiguous"):
        return "guidance", agent_tool_dispatch.format_external_tool_resolution_guidance(res, cand_name)
    return None, None


def record_external_guidance_turn(
    state, turn_state, turn_tool_trace: list, *, cand_name: str, args,
    guidance_msg: str | None, tool_limit_result: str, max_calls: int = 4, record_trace: bool = True,
) -> str:
    """Charge an unresolved external tool guidance response against the turn budget."""
    if turn_state.tools_executed >= max_calls:
        turn_state.last_answer = True
        return tool_limit_result
    turn_state.tools_executed += 1
    agent_tool_dispatch._count_tool_error(state)
    result_text = guidance_msg or "工具暂时不可用"
    if record_trace:
        turn_tool_trace.append({
            "tool": cand_name, "name": cand_name, "orig_tool": cand_name, "repaired_to": cand_name,
            "repairs": [], "args": args if isinstance(args, dict) else {}, "ok": False, "error": result_text,
        })
    return result_text


def extend_tools_after_external_search(
    tools: list, client_names: set[str], *, turn_state, schema_kind: str,
) -> tuple[list, set[str]]:
    """Dynamically append external tool schemas discovered by search_external_tools."""
    if not turn_state.external_tool_map:
        return tools, client_names
    schema_fn, _ = _external_schema_adapter(schema_kind)
    added, updated_names = [], client_names
    for ext_ns, ext_item in turn_state.external_tool_map.items():
        if ext_ns not in updated_names:
            added.append(schema_fn(ext_item))
            updated_names = set(updated_names) | {ext_ns}
    if added:
        tools = list(tools) + added
    return tools, updated_names


def try_prepare_autonomy_nudge(
    ctx, state, turn_state, *, chat, messages: list, round_text: str, accumulated_text: str,
    tool_trace: list, client_names: set[str], permissions, mode: str, prior_nudges: int,
    deadline: float, now_fn, max_calls: int = 4, max_visible_chars: int = 8000,
    assistant_blocks: list | None = None, openai_format: bool = False,
) -> bool:
    """Evaluate completion quality and reset visible text state for a bounded nudge."""
    from services import tool_autonomy
    if not (
        tool_autonomy.autonomy_nudge_enabled() and prior_nudges < 1 and not turn_state.last_answer
        and turn_state.tools_executed < max_calls and turn_state.visible_chars < max_visible_chars
        and now_fn() < deadline
    ):
        return False
    try:
        completion = tool_autonomy.evaluate_completion_quality(
            ctx.message, round_text or accumulated_text, tool_trace=tool_trace,
            cards_sent=turn_state.turn_cards, available_tools=sorted(client_names),
            permissions=permissions, mode=mode, crisis_level=state.crisis_level, prior_nudges=prior_nudges,
        )
        if not tool_autonomy.should_trigger_autonomy_nudge(
            completion, cards_sent=turn_state.turn_cards, image_success=turn_state.image_success,
            tool_trace=tool_trace, prior_nudges=prior_nudges,
        ):
            return False
        state.trace["agent_autonomy_nudges"] = prior_nudges + 1
        if openai_format:
            messages.append({"role": "assistant", "content": round_text or ""})
        else:
            blocks = assistant_blocks or ([{"type": "text", "text": round_text}] if round_text else [])
            if blocks:
                messages.append({"role": "assistant", "content": blocks})
        messages.append({"role": "user", "content": completion["nudge_message"]})
        state.full_response = "".join(
            "［卡片：" + chat._summarize_card_for_history(c) + "］"
            for c in turn_state.turn_cards if isinstance(c, dict)
        )
        turn_state.visible_chars = 0
        turn_state.delivered = bool(turn_state.turn_cards or turn_state.image_path)
        return True
    except Exception:
        return False


async def deliver_turn_song_card(ctx, state, turn_state, *, chat, emit_label_fn=None):
    """Append at most one song card for the project touched during this turn."""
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
    if emit_label_fn is not None:
        label_event = emit_label_fn()
        if label_event is not None:
            yield label_event
    state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
    turn_state.delivered = True
    turn_state.song_card_sent = True
    state.song_project_id = card.get("project_id")
    turn_state.turn_cards.append(card)
    yield chat._sse({"card": card, "append": True})


async def save_turn_delivered(
    ctx, state, turn_state, *, chat, reply_text: str, byok: bool, save_state: dict,
) -> None:
    """Persist delivered turn state inside a shielded scope and store image summary."""
    if not (turn_state.delivered and not state.response_saved):
        return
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
                    save_state["persisted_image_path"] = saved_image_path
                    state.billable = (state.billable or turn_state.billable_pending) if byok else True
    except Exception:
        save_state["persistence_failed"] = True
        raise
    if ctx.has_image and reply_text.strip():
        try:
            await chat.set_message_image_summary(
                ctx.user, ctx.conversation_id, ctx.uploaded_image_path, reply_text[:120],
            )
        except Exception as exc:
            print(f"[byok] image summary write failed type={type(exc).__name__}", flush=True)


async def maybe_record_turn_evolution(
    ctx, state, *, enabled: bool, assistant_text: str, tool_trace: list, mode: str, permissions,
) -> None:
    """Record turn evolution lessons when a clean friend-mode turn completes."""
    if not enabled:
        return
    try:
        from services import runtime_evolution
        await runtime_evolution.record_turn_evolution(
            ctx.user, user_message=ctx.message, assistant_text=assistant_text,
            tool_trace=tool_trace, mode=mode, crisis_level=state.crisis_level, permissions=permissions,
        )
    except Exception:
        pass


def cleanup_unpersisted_turn_image(ctx, turn_state, *, chat, persisted_image_path: str | None) -> None:
    """Release any claimed generated image and delete it if never persisted."""
    image_path = turn_state.image_path or (turn_state.owned_image_result or {}).get("image_path")
    if image_path:
        chat.release_pending_generated_image(ctx.user, image_path)
    if image_path and image_path != persisted_image_path:
        chat.delete_uploaded_files([image_path])
