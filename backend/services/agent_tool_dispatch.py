"""双引擎（国产与 Claude）共用的单次工具分发实现。

所有外部模块（chat_service、claude_agent、unified_tools、tool_autonomy、
tool_envelope、tool_registry、tool_whispers、studio、novel、discuss、song、
image_tool、agent_store 等）都在调用时懒导入并取属性，确保测试 monkeypatch
与运行时开关读取始终生效。
"""
from __future__ import annotations

import asyncio
from contextlib import aclosing
from dataclasses import dataclass, field
import json
import math
import os
import re
import sys
import time


@dataclass
class TurnToolState:
    conversation_id: str | None = None
    song_conversation_id: str | None = None
    draft_conversation_id: str | None = None
    feedback_conversation_id: str | None = None
    discuss_task_conversation_id: str | None = None
    discuss_note_conversation_id: str | None = None
    touched_song_project: str | None = None
    song_card_sent: bool = False
    draft_written: bool = False
    feedback_written: bool = False
    discuss_task_written: bool = False
    discuss_note_written: bool = False
    image_success: bool = False
    image_path: str | None = None
    owned_image_result: dict | None = None
    billable_pending: bool = False
    delivered: bool = False
    visible_chars: int = 0
    tools_executed: int = 0
    last_answer: bool = False
    whisper_state: dict = field(default_factory=dict)
    turn_cards: list = field(default_factory=list)
    last_tool_entry: dict | None = None
    last_result_text: str = ""
    external_tool_map: dict = field(default_factory=dict)
    ext_catalog: list = field(default_factory=list)
    ext_health_map: dict = field(default_factory=dict)
    turn_tainted: bool = False
    ext_confirm_cards_seen: set = field(default_factory=set)


_DEFAULT_REQUIRED_FIELDS = {
    "get_weather": ("city",),
    "plan_travel": ("query",),
    "plan_route": ("origin", "destination"),
    "get_hot_topics": ("source",),
}
_HOT_TOPIC_SOURCES = ("微博", "知乎", "抖音", "B站", "头条")


def clear_pulse_studio_cache(state) -> None:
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


def _count_tool_error(state) -> None:
    trace = getattr(state, "trace", None)
    if isinstance(trace, dict):
        trace["agent_tool_errors"] = trace.get("agent_tool_errors", 0) + 1


def _claude_module():
    from services import claude_agent as claude
    return claude


def _tool_access_mode(tool_name: str) -> str:
    from services import tool_registry
    for spec in tool_registry.get_tool_specs():
        if spec.get("name") == tool_name:
            return str(spec.get("access_mode") or "")
    return ""


async def _resolve_conversation(ctx, turn_state: TurnToolState, attr: str):
    value = getattr(turn_state, attr)
    if value is None:
        value = turn_state.conversation_id
    if value is None:
        from agent_store import resolve_chat_conversation
        resolved = await resolve_chat_conversation(ctx.user, None)
        value = resolved["conversation"]["id"]
    setattr(turn_state, attr, value)
    return value


def _card_text(result: dict) -> str:
    points = result.get("points") or []
    return str(result.get("error") or "\n".join(str(point) for point in points))


def _record_card(state, turn_state: TurnToolState, chat, card: dict) -> dict:
    state.full_response += "［卡片：" + chat._summarize_card_for_history(card) + "］"
    turn_state.delivered = True
    turn_state.turn_cards.append(card)
    return chat._sse({"card": card, "append": True})



_UNTRUSTED_INTERNAL_READS = frozenset({
    "web_search",
    "fetch_card",
    "read_local_watch",
    "read_discuss_group",
    "read_novel",
    "read_studio_project",
})
_MAX_EXT_MAP_SIZE = 16


def _map_ext_error_kind(code: str) -> str:
    low = str(code or "").strip().lower()
    if low in ("auth_failed", "unauthorized", "forbidden", "401", "403"):
        return "auth"
    if "timeout" in low:
        return "timeout"
    if low in ("rate_limit", "429"):
        return "rate_limit"
    if low == "quota":
        return "quota"
    if low in ("ssrf_blocked", "unsafe_url", "redirect_blocked", "too_large", "response_too_large", "request_too_large", "bad_encoding", "non_identity_encoding", "bad_content_type", "bad_auth_config", "bad_response", "cursor_loop"):
        return "security_blocked"
    if low == "circuit_open":
        return "circuit_open"
    return "transient"


_BOLD_STRIP_RE = re.compile(r"\*\*|__|</?(?:b|strong)(?:\s[^<>]*)?>", re.IGNORECASE)
_SENSITIVE_HABIT_KEY_RE = re.compile(
    r"(?:city|location|secret|password|token)",
    re.IGNORECASE,
)
_SENSITIVE_HABIT_VAL_RE = re.compile(
    r"(?:secret|password|token)",
    re.IGNORECASE,
)
_OWNER_KEYS = ("owner", "user_id", "username", "owner_username")
_EXT_WHISPER_MIN_INTERVAL_MS = 1200.0


def _strip_bold_text(text: str) -> str:
    if text is None:
        return ""
    out = text if isinstance(text, str) else str(text)
    if not out:
        return ""
    for _ in range(16):
        nxt = _BOLD_STRIP_RE.sub("", out)
        if nxt == out:
            break
        out = nxt
    return out


def _is_finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _sub_owner_ok(obj: dict, user: str) -> bool:
    for key in _OWNER_KEYS:
        if key in obj and obj.get(key) != user:
            return False
    return True


def _is_external_tools_enabled() -> bool:
    if os.getenv("CHLOE_EXTERNAL_TOOLS", "0") == "1":
        try:
            from services import external_tools_store
            return bool(external_tools_store.external_tools_enabled())
        except Exception:
            return False
    mod = sys.modules.get("services.external_tools_store")
    if mod is not None:
        try:
            return bool(mod.external_tools_enabled())
        except Exception:
            return False
    return False


def _load_ext_intent_bridge():
    if "services.ext_intent_bridge" in sys.modules:
        return sys.modules["services.ext_intent_bridge"]
    try:
        from services import ext_intent_bridge
        return ext_intent_bridge
    except ImportError:
        return None


def _load_stream_fluency_core():
    if "services.stream_fluency_core" in sys.modules:
        return sys.modules["services.stream_fluency_core"]
    try:
        from services import stream_fluency_core
        return stream_fluency_core
    except ImportError:
        return None


def _has_owner_valid_entries(items, user: str) -> bool:
    if not isinstance(items, list) or not items:
        return False
    for entry in items:
        if isinstance(entry, dict):
            if _sub_owner_ok(entry, user) and bool(entry):
                return True
        elif entry:
            return True
    return False


def _positive_count_or_items(val, user: str) -> bool:
    if _is_finite_number(val):
        return float(val) > 0.0
    if isinstance(val, list):
        return _has_owner_valid_entries(val, user)
    return False


def _has_nonempty_latest_alert(val, user: str) -> bool:
    if isinstance(val, str):
        return bool(val.strip())
    if isinstance(val, dict):
        if not _sub_owner_ok(val, user):
            return False
        for k, v in val.items():
            if k in _OWNER_KEYS:
                continue
            if isinstance(v, str) and v.strip():
                return True
            if v is not None and not isinstance(v, (str, bool)) and bool(v):
                return True
    return False


def adapt_pulse_and_habits_for_external(
    pulse_snapshot,
    user_habits,
    *,
    user,
) -> tuple[dict | None, list[dict]]:
    if not isinstance(user, str) or not user.strip():
        return None, []

    adapted_pulse: dict | None = None
    if isinstance(pulse_snapshot, dict) and pulse_snapshot.get("owner") == user:
        buckets: dict[str, list[str]] = {
            "recent_tools": [],
            "active_servers": [],
            "active_domains": [],
        }
        seen_sets: dict[str, set[str]] = {k: set() for k in buckets}

        def _push_item(bucket_key: str, raw_val) -> None:
            if len(buckets[bucket_key]) >= 16:
                return
            if not isinstance(raw_val, str):
                return
            clean = _strip_bold_text(raw_val).strip()[:80]
            if not clean or clean in seen_sets[bucket_key]:
                return
            seen_sets[bucket_key].add(clean)
            buckets[bucket_key].append(clean)

        def _collect_direct_fields(source: dict) -> None:
            for field_key in ("recent_tools", "active_servers", "active_domains"):
                vals = source.get(field_key)
                if isinstance(vals, (list, tuple)):
                    for item in vals:
                        _push_item(field_key, item)

        _collect_direct_fields(pulse_snapshot)
        snap = pulse_snapshot.get("snapshot")
        if isinstance(snap, dict) and _sub_owner_ok(snap, user):
            _collect_direct_fields(snap)

            novel_blk = snap.get("novel")
            if isinstance(novel_blk, dict) and _sub_owner_ok(novel_blk, user):
                if _has_owner_valid_entries(novel_blk.get("books"), user):
                    _push_item("active_domains", "novel")

            studio_blk = snap.get("studio")
            if isinstance(studio_blk, dict) and _sub_owner_ok(studio_blk, user):
                if _has_owner_valid_entries(studio_blk.get("projects"), user):
                    _push_item("active_domains", "studio")

            discuss_blk = snap.get("discuss")
            if isinstance(discuss_blk, dict) and _sub_owner_ok(discuss_blk, user):
                if _has_owner_valid_entries(discuss_blk.get("groups"), user):
                    _push_item("active_domains", "discuss")

            song_blk = snap.get("song")
            if isinstance(song_blk, dict) and _sub_owner_ok(song_blk, user):
                proj = song_blk.get("project")
                if isinstance(proj, dict) and _sub_owner_ok(proj, user) and bool(proj):
                    _push_item("active_domains", "song")
                elif isinstance(proj, str) and proj.strip():
                    _push_item("active_domains", "song")

            lw_blk = snap.get("local_watch")
            if isinstance(lw_blk, dict) and _sub_owner_ok(lw_blk, user):
                if (
                    _positive_count_or_items(lw_blk.get("active_rules"), user)
                    or _positive_count_or_items(lw_blk.get("unread_alerts"), user)
                    or _positive_count_or_items(lw_blk.get("capture_issues"), user)
                    or _has_nonempty_latest_alert(lw_blk.get("latest_alert"), user)
                ):
                    _push_item("active_domains", "local_watch")

        if any(buckets.values()):
            adapted_pulse = buckets

    adapted_habits: list[dict] = []
    if isinstance(user_habits, list):
        for item in user_habits:
            if len(adapted_habits) >= 24:
                break
            if isinstance(item, str):
                clean = _strip_bold_text(item).strip()[:64]
                if clean and not _SENSITIVE_HABIT_KEY_RE.search(clean):
                    adapted_habits.append({"domain": clean, "weight": 0.5})
                continue
            if not isinstance(item, dict):
                continue
            if not _sub_owner_ok(item, user):
                continue

            cat_raw = str(item.get("category") or "")
            key_raw = str(item.get("key") or "")
            dom_raw = str(item.get("domain") or "")
            val_raw = str(item.get("value") or "")
            if (
                (cat_raw and _SENSITIVE_HABIT_KEY_RE.search(cat_raw))
                or (key_raw and _SENSITIVE_HABIT_KEY_RE.search(key_raw))
                or (dom_raw and _SENSITIVE_HABIT_KEY_RE.search(dom_raw))
                or (val_raw and _SENSITIVE_HABIT_VAL_RE.search(val_raw))
            ):
                continue

            raw_weight = item.get("weight")
            if raw_weight is None:
                raw_weight = item.get("score")
            if raw_weight is None:
                raw_weight = item.get("confidence")
            if raw_weight is None:
                weight = 0.5
            else:
                if isinstance(raw_weight, bool):
                    continue
                try:
                    weight = float(raw_weight)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(weight):
                    continue
                weight = max(0.0, min(1.0, weight))

            entry: dict = {"weight": weight}

            for tk in ("namespaced_name", "tool", "tool_name"):
                v = item.get(tk)
                if isinstance(v, str) and v.strip():
                    clean_v = _strip_bold_text(v).strip()[:80]
                    if clean_v:
                        entry["namespaced_name"] = clean_v
                        break

            for sk in ("server_slug", "server", "server_name", "connector", "connector_id"):
                v = item.get(sk)
                if isinstance(v, str) and v.strip():
                    clean_v = _strip_bold_text(v).strip()[:80]
                    if clean_v:
                        entry["server_slug"] = clean_v
                        break

            for dk in ("domain", "category"):
                v = item.get(dk)
                if isinstance(v, str) and v.strip():
                    clean_v = _strip_bold_text(v).strip()[:64]
                    if clean_v and not _SENSITIVE_HABIT_KEY_RE.search(clean_v):
                        entry["domain"] = clean_v
                        break

            tag_val = ""
            for gk in ("tag", "value", "key"):
                v = item.get(gk)
                if isinstance(v, str) and v.strip():
                    clean_v = _strip_bold_text(v).strip()[:64]
                    if clean_v and not _SENSITIVE_HABIT_VAL_RE.search(clean_v):
                        tag_val = clean_v
                        break
            if tag_val:
                entry["tag"] = tag_val

            if len(entry) > 1:
                adapted_habits.append(entry)

    return adapted_pulse, adapted_habits


def collect_user_habits_for_external(ctx, state) -> list:
    try:
        if isinstance(state, dict):
            st_habits = state.get("_user_habits")
        else:
            st_habits = getattr(state, "_user_habits", None)
        if isinstance(st_habits, list):
            return st_habits
    except Exception:
        pass
    try:
        if isinstance(ctx, dict):
            ctx_habits = ctx.get("user_habits")
        else:
            ctx_habits = getattr(ctx, "user_habits", None)
        if isinstance(ctx_habits, list):
            return ctx_habits
    except Exception:
        pass
    try:
        user = ctx.get("user") if isinstance(ctx, dict) else getattr(ctx, "user", None)
        if not isinstance(user, str) or not user.strip():
            return []
        raw_msgs = ctx.get("messages") if isinstance(ctx, dict) else getattr(ctx, "messages", None)
        if not isinstance(raw_msgs, list) or not raw_msgs:
            raw_msgs = ctx.get("history") if isinstance(ctx, dict) else getattr(ctx, "history", None)
        if not isinstance(raw_msgs, list) or not raw_msgs:
            return []
        from services import habit_memory
        extracted = habit_memory.extract_habits(raw_msgs, user_id=user)
        return extracted if isinstance(extracted, list) else []
    except Exception:
        return []


def format_external_tool_resolution_guidance(
    resolution: dict | None,
    requested_name: str = "",
) -> str:
    res = resolution if isinstance(resolution, dict) else {}
    action = str(res.get("action") or "").strip().lower()
    clean_req = _strip_bold_text(str(requested_name or "")).strip()[:80]
    clean_query = _strip_bold_text(str(res.get("search_query") or "")).strip()[:120]

    if action == "suggest_search":
        name_part = f"「{clean_req}」" if clean_req else "该外部工具"
        if clean_query:
            msg = (
                f"当前尚未挂载外部工具{name_part}，"
                f"请先调用 search_external_tools（query=\"{clean_query}\"）查找并挂载对应外部能力，或先向主人确认。"
            )
        else:
            msg = (
                f"当前尚未挂载外部工具{name_part}，"
                "请先调用 search_external_tools 查找并挂载对应外部能力，或先向主人确认。"
            )
        return _strip_bold_text(msg)

    if action == "ambiguous":
        name_part = f"「{clean_req}」" if clean_req else "该工具名"
        if clean_query:
            msg = (
                f"名称{name_part}匹配到多个名称相近的外部工具，无法直接判断应调用哪一个，"
                f"请先调用 search_external_tools（query=\"{clean_query}\"）确认精确工具名，或向主人澄清。"
            )
        else:
            msg = (
                f"名称{name_part}匹配到多个名称相近的外部工具，无法直接判断应调用哪一个，"
                "请先调用 search_external_tools 确认精确工具名，或向主人澄清。"
            )
        return _strip_bold_text(msg)

    name_part = f"「{clean_req}」" if clean_req else "该外部工具"
    return _strip_bold_text(
        f"未找到可直接调用的外部工具{name_part}，请先调用 search_external_tools 确认可用外部能力，或向主人说明。"
    )


def _whisper_seen_contains(seen, value: str) -> bool:
    if seen is None or isinstance(seen, (str, bytes)):
        return False
    try:
        return value in seen
    except TypeError:
        return False


def _whisper_record_seen(state: dict, key: str, value: str, seen) -> None:
    if isinstance(seen, set):
        seen.add(value)
        return
    if isinstance(seen, list):
        seen.append(value)
        return
    if seen is None or isinstance(seen, (str, bytes)):
        state[key] = {value}
        return
    try:
        state[key] = set(seen) | {value}
    except TypeError:
        state[key] = {value}


def _emit_external_whisper(
    tool_name: str,
    entry: dict | None,
    whisper_state: dict,
    *,
    is_search: bool = False,
    is_confirm_card: bool = False,
) -> dict | None:
    if not isinstance(tool_name, str) or not tool_name:
        return None
    sfc = _load_stream_fluency_core()
    if sfc is None:
        return None
    selector = getattr(sfc, "select_external_whisper", None)
    if not callable(selector):
        return None
    try:
        ev = selector(
            tool_name,
            entry,
            is_search=is_search,
            is_confirm_card=is_confirm_card,
        )
    except Exception:
        return None
    if not isinstance(ev, dict):
        return None
    raw_msg = ev.get("message")
    if not isinstance(raw_msg, str):
        return None
    clean_msg = _strip_bold_text(raw_msg).strip()
    if not clean_msg:
        return None

    status_val = ev.get("status")
    status = status_val if isinstance(status_val, str) and status_val.strip() else tool_name
    out = {"status": status, "source": "tool", "message": clean_msg}
    if not isinstance(whisper_state, dict):
        return out
    try:
        seen_tools = whisper_state.get("seen_tools")
        if _whisper_seen_contains(seen_tools, tool_name):
            return None
        seen_messages = whisper_state.get("seen_messages")
        if _whisper_seen_contains(seen_messages, clean_msg):
            return None
        now_val = whisper_state.get("now_ms")
        now_ms = float(now_val) if _is_finite_number(now_val) else time.monotonic() * 1000.0
        last_ms = whisper_state.get("last_whisper_ms")
        if _is_finite_number(last_ms) and (now_ms - float(last_ms)) < _EXT_WHISPER_MIN_INTERVAL_MS:
            return None
        _whisper_record_seen(whisper_state, "seen_tools", tool_name, seen_tools)
        _whisper_record_seen(whisper_state, "seen_messages", clean_msg, seen_messages)
        whisper_state["last_whisper_ms"] = now_ms
    except Exception:
        return None
    return out


async def _iter_external_tool_branch(
    name: str,
    args: dict,
    *,
    ctx,
    state,
    turn_state: TurnToolState,
    chat,
    deadline: float,
    wait_task,
    heartbeat_seconds: float,
    propagate_exc: tuple[type[BaseException], ...],
    mode: str,
    crisis_active: bool,
    crisis_level: str | None,
    step_count: int,
    max_calls: int,
):
    from services import ext_tool_intelligence, ext_tool_security
    from services import external_mcp_client, external_tools_store, tool_envelope

    repairs: list[str] = []
    safe_entry_args = args

    if name == "search_external_tools":
        if step_count >= max_calls:
            _count_tool_error(state)
            yield ("done", ("本轮工具调用次数已达上限，请直接总结答复。", repairs, safe_entry_args, []))
            return
        query = args.get("query")
        if not isinstance(query, str) or not query.strip():
            _count_tool_error(state)
            yield ("done", ("请告诉我你想查找哪类外部能力。", repairs, safe_entry_args, []))
            return
        raw_pulse = (
            state.get("_workspace_pulse_snapshot")
            if isinstance(state, dict)
            else getattr(state, "_workspace_pulse_snapshot", None)
        )
        raw_habits = collect_user_habits_for_external(ctx, state)
        adapted_pulse, adapted_habits = adapt_pulse_and_habits_for_external(
            raw_pulse,
            raw_habits,
            user=getattr(ctx, "user", ""),
        )
        disc = ext_tool_intelligence.discover_relevant_tools(
            query.strip(),
            turn_state.ext_catalog,
            history=getattr(ctx, "history", None),
            workspace_pulse=adapted_pulse,
            user_habits=adapted_habits,
            health_map=turn_state.ext_health_map,
            max_k=8,
            crisis=crisis_active,
            crisis_level=crisis_level,
            mode=mode,
        )
        found = disc.get("tools") or []
        lines: list[str] = []
        for item in found:
            ns = item.get("namespaced_name")
            if not isinstance(ns, str) or not ns:
                continue
            if ns not in turn_state.external_tool_map and len(turn_state.external_tool_map) < _MAX_EXT_MAP_SIZE:
                turn_state.external_tool_map[ns] = item
            title = _strip_bold_text(str(item.get("title") or ns))
            desc = _strip_bold_text(str(item.get("description") or ""))[:120]
            risk = str(item.get("risk_level") or "confirm_write")
            lines.append(f"- {ns}（{title}，风险：{risk}）：{desc}")
        if not lines:
            text = "未找到匹配的已启用外部能力。"
        else:
            text = "找到以下可用外部能力（已挂载，可在下一轮调用）：\n" + "\n".join(lines)
        wrapped = tool_envelope.wrap_tool_output("search_external_tools", text, untrusted=True)
        yield ("done", (wrapped, repairs, safe_entry_args, []))
        return

    entry = turn_state.external_tool_map.get(name)
    if not isinstance(entry, dict):
        _count_tool_error(state)
        yield ("done", ("工具暂时不可用", repairs, safe_entry_args, []))
        return

    # Step A: JSON-schema validation & lossless repair
    vr = ext_tool_intelligence.validate_and_repair_external_args(
        entry,
        args,
        user_message=getattr(ctx, "message", "") or "",
        history=getattr(ctx, "history", None),
    )
    if not vr.get("accepted"):
        _count_tool_error(state)
        prompt = str(vr.get("clarification_prompt") or "").strip()
        msg = prompt or "工具参数不完整，请先向主人确认后再继续。"
        yield ("done", (msg, repairs, safe_entry_args, []))
        return
    args = vr.get("args") if isinstance(vr.get("args"), dict) else {}
    safe_entry_args = args
    repairs = list(vr.get("repairs_applied") or [])

    # Step B: Decrypt connector credential (never echoed or logged)
    cred = None
    if entry.get("auth_type") and entry.get("auth_type") != "none":
        try:
            cred = external_tools_store.decrypt_credential(
                entry.get("cred_ciphertext"),
                entry.get("cred_key_id"),
                ctx.user,
                entry.get("endpoint_url") or "",
                entry.get("auth_type") or "none",
                entry.get("auth_header_name"),
            )
        except (external_tools_store.ExtMcpUnavailableError, external_tools_store.ExtMcpNeedsReentryError):
            _count_tool_error(state)
            yield ("done", ("该外部连接凭据不可用，请到设置页重新填写。", repairs, {}, []))
            return
    cred_str = str(cred) if cred is not None else None
    sensitive_tokens = [cred_str] if cred_str else None

    # Step C: Security guard (crisis -> mirror -> owner -> budget -> fingerprint -> risk -> exfil -> trifecta)
    guard = ext_tool_security.evaluate_external_call_guard(
        ctx.user,
        str(entry.get("server_owner") or ""),
        entry,
        args,
        mode=mode,
        crisis=crisis_active,
        crisis_level=crisis_level,
        turn_tainted=turn_state.turn_tainted,
        user_message=getattr(ctx, "message", "") or "",
        sensitive_tokens=sensitive_tokens,
        pinned_fingerprint=entry.get("approved_fingerprint"),
        calls_so_far=step_count,
        max_calls=max_calls,
        now=time.time(),
    )
    decision = guard.get("decision")
    reason = str(guard.get("reason") or "")
    if decision == "deny":
        _count_tool_error(state)
        safe_entry_args = {}
        if reason == "block_budget_exceeded":
            msg = "本轮工具调用次数已达上限，请直接总结答复。"
        else:
            msg = "该外部操作未通过安全检查，已拦截。"
        yield ("done", (msg, repairs, safe_entry_args, []))
        return

    if decision == "require_confirm_card":
        dedup_key = (
            str(entry.get("namespaced_name") or name),
            external_tools_store.canonical_args_sha256(args),
        )
        if dedup_key in turn_state.ext_confirm_cards_seen:
            msg = "已向主人发送过相同的确认卡片，请直接提醒主人确认或取消，不要重复发起，也不要声称已执行。"
            yield ("done", (msg, repairs, safe_entry_args, []))
            return
        conv_id = str(turn_state.conversation_id or "")
        risk_info = {"risk_level": str(entry.get("risk_level") or "confirm_write")}
        summary = ext_tool_security.build_external_action_card_summary(
            str(entry.get("server_display_name") or "外部服务"),
            entry,
            args,
            risk_info,
            turn_tainted=turn_state.turn_tainted,
        )
        try:
            card = await external_tools_store.create_action_card(ctx.user, conv_id, entry, args, summary)
        except Exception:
            _count_tool_error(state)
            msg = "生成确认卡片时遇到问题，尚未执行任何外部操作，请稍后再试。"
            yield ("done", (msg, repairs, safe_entry_args, []))
            return
        turn_state.ext_confirm_cards_seen.add(dedup_key)
        msg = "已生成外部操作确认卡等待主人点击确认；目前尚未实际执行，请如实告知主人待其确认，切勿声称已经完成。"
        yield ("done", (msg, repairs, safe_entry_args, [card]))
        return

    if decision != "allow_auto":
        _count_tool_error(state)
        yield ("done", ("该外部操作未通过安全检查，已拦截。", repairs, safe_entry_args, []))
        return

    # Step D: Circuit-breaker pre-check + remote MCP call + monotonic taint
    now_ms = int(time.time() * 1000)
    slug = str(entry.get("server_slug") or "")
    server_id = str(entry.get("server_id") or "")
    hs = turn_state.ext_health_map.get(slug)
    alts = [t for t in turn_state.ext_catalog if t.get("server_slug") != slug]
    if isinstance(hs, dict) and hs.get("state") in ("open", "half_open"):
        pre = ext_tool_intelligence.diagnose_and_recover_tool_failure(
            entry, "circuit_check", "", alternatives=alts, health_state=hs, now_ms=now_ms,
        )
        if pre.get("action") in ("degrade_and_report", "fallback_tool"):
            _count_tool_error(state)
            msg = str(pre.get("user_message") or "外部服务暂时不可用，请稍后再试。")
            yield ("done", (msg, repairs, safe_entry_args, []))
            return
        if pre.get("action") == "probe" and isinstance(pre.get("health_state"), dict):
            hs = pre["health_state"]
            turn_state.ext_health_map[slug] = hs

    task = asyncio.create_task(
        external_mcp_client.call_tool(
            str(entry.get("endpoint_url") or ""),
            str(entry.get("name") or ""),
            args,
            auth_type=str(entry.get("auth_type") or "none"),
            auth_header_name=entry.get("auth_header_name"),
            credential=cred_str,
        )
    )
    try:
        async with aclosing(wait_task(task, deadline, ": tool\n\n", heartbeat_seconds)) as waiting:
            async for ev in waiting:
                yield ("sse", ev)
        resp = task.result()
    except propagate_exc:
        raise
    except Exception as exc:
        resp = {"ok": False, "error": type(exc).__name__}

    if isinstance(resp, dict) and resp.get("ok"):
        rec = ext_tool_intelligence.diagnose_and_recover_tool_failure(
            entry, "ok", "", health_state=hs, now_ms=now_ms,
        )
        new_hs = rec.get("health_state") or {"state": "closed", "consecutive_failures": 0, "cooldown_ms": 0, "open_until_ms": 0}
        turn_state.ext_health_map[slug] = new_hs
        try:
            await external_tools_store.update_server_health(ctx.user, server_id, new_hs, error_code=None)
        except Exception:
            pass
        turn_state.turn_tainted = True
        wrapped = tool_envelope.wrap_tool_output(name, resp.get("text") or "", untrusted=True)
        yield ("done", (wrapped, repairs, safe_entry_args, []))
        return

    raw_err = str((resp or {}).get("error") or "transient")
    err_kind = _map_ext_error_kind(raw_err)
    rec = ext_tool_intelligence.diagnose_and_recover_tool_failure(
        entry, err_kind, "", alternatives=alts, health_state=hs, now_ms=now_ms,
    )
    new_hs = rec.get("health_state") or hs or {"state": "closed", "consecutive_failures": 1, "cooldown_ms": 0, "open_until_ms": 0}
    turn_state.ext_health_map[slug] = new_hs
    try:
        await external_tools_store.update_server_health(ctx.user, server_id, new_hs, error_code=err_kind)
    except Exception:
        pass
    _count_tool_error(state)
    msg = str(rec.get("user_message") or "外部服务暂时没能完成，稍后再试一次吧。")
    yield ("done", (msg, repairs, safe_entry_args, []))


async def execute_agent_tool(
    name: str,
    args: dict,
    *,
    ctx,
    state,
    turn_state: TurnToolState,
    chat,
    client_names: set[str] | frozenset[str],
    song_tool_names: set[str] | frozenset[str],
    deadline: float,
    wait_task,
    heartbeat_seconds: float,
    allow_web_tools: bool = False,
    resolve_web_tool=None,
    max_visible_chars: int = 8000,
    clear_pulse_cache=None,
    required_fields: dict[str, tuple[str, ...]] | None = None,
    novel_intents: dict[str, str] | None = None,
    discuss_intents: dict[str, str] | None = None,
    client_intents: dict[str, str] | None = None,
    city_is_allowed=None,
    novel_tool_params=None,
    discuss_tool_params=None,
    tool_result_text=None,
    city_privacy_result: str | None = None,
    image_limit_result: str | None = None,
    budget_exc_types: tuple[type[BaseException], ...] = (),
    autonomy_enabled: bool = False,
    permissions=None,
    mode: str = "friend",
    crisis_level: str | None = None,
    max_calls: int = 4,
    calls_so_far: int | None = None,
    record_agent_tool: bool = False,
    whisper_state: dict | None = None,
):
    args = args if isinstance(args, dict) else {}
    orig_name = name if isinstance(name, str) else str(name or "")
    orig_tool = orig_name
    repaired_to = orig_name
    repairs: list[str] = []
    repaired = None
    trace = getattr(state, "trace", None)
    errors_before = trace.get("agent_tool_errors", 0) if isinstance(trace, dict) else 0
    propagate_exc = tuple(budget_exc_types)
    resource_not_found = getattr(chat, "ResourceNotFound", None)
    if resource_not_found is not None:
        propagate_exc += (resource_not_found,)
    result_text = "工具暂时不可用"

    privacy_msg = (
        city_privacy_result
        if city_privacy_result is not None
        else _claude_module()._CITY_PRIVACY_RESULT
    )
    crisis_active = bool(getattr(state, "crisis", False) or crisis_level is not None)
    is_ext_call = (name == "search_external_tools") or (name in turn_state.external_tool_map)
    step_count = (
        calls_so_far
        if calls_so_far is not None
        else (
            max(0, turn_state.tools_executed - 1)
            if type(turn_state.tools_executed) is int
            else turn_state.tools_executed
        )
    )
    ext_guidance_msg: str | None = None
    ext_confirm_emitted = False
    if (
        not is_ext_call
        and name not in client_names
        and not crisis_active
        and mode != "mirror"
        and (turn_state.ext_catalog or turn_state.external_tool_map)
        and _is_external_tools_enabled()
    ):
        bridge = _load_ext_intent_bridge()
        if bridge is not None:
            try:
                res = bridge.resolve_external_tool_call_name(
                    name,
                    turn_state.external_tool_map,
                    turn_state.ext_catalog,
                    user_message=getattr(ctx, "message", "") or "",
                )
            except Exception:
                res = None
            if isinstance(res, dict):
                action = str(res.get("action") or "").strip().lower()
                resolved_name = res.get("tool_name")
                if (
                    action in ("exact", "repaired")
                    and isinstance(resolved_name, str)
                    and resolved_name in turn_state.external_tool_map
                ):
                    name = resolved_name
                    repaired_to = name
                    repairs.append(f"ext_name:{orig_name}->{name}")
                    is_ext_call = True
                elif action in ("suggest_search", "ambiguous"):
                    ext_guidance_msg = format_external_tool_resolution_guidance(res, orig_name)

    if ext_guidance_msg is None and not is_ext_call and autonomy_enabled and mode == "friend" and not crisis_active:
        try:
            from services import tool_autonomy
            repaired = tool_autonomy.repair_tool_call(
                name,
                args,
                client_names=client_names,
                permissions=permissions,
                user_message=getattr(ctx, "message", "") or "",
                history=getattr(ctx, "history", None),
                mode=mode,
                crisis_level=crisis_level,
            )
            if isinstance(repaired, dict):
                orig_tool = repaired.get("repaired_from") or orig_name
                repaired_to = repaired.get("tool_name") or orig_name
                raw_repairs = repaired.get("repairs_applied")
                if isinstance(raw_repairs, list):
                    repairs = list(raw_repairs)
                target = repaired.get("tool_name")
                if repaired.get("accepted") and target in client_names:
                    name = target
                    args = repaired.get("arguments") if isinstance(repaired.get("arguments"), dict) else {}
                elif target in client_names:
                    name = target
                    is_privacy_msg = (
                        name == "get_weather"
                        and repaired.get("error_message") == privacy_msg
                    )
                    if (
                        not is_privacy_msg
                        and isinstance(repaired.get("arguments"), dict)
                        and repaired.get("arguments")
                    ):
                        args = repaired["arguments"]
        except Exception:
            repaired = None

    if record_agent_tool and isinstance(trace, dict):
        trace.setdefault("agent_tools", []).append(name)

    is_privacy_intercept = (
        isinstance(repaired, dict)
        and name == "get_weather"
        and repaired.get("error_message") == privacy_msg
    )
    skip_execution = False

    if ext_guidance_msg is not None:
        _count_tool_error(state)
        result_text = ext_guidance_msg
        skip_execution = True
    elif is_ext_call:
        if (
            not _is_external_tools_enabled()
            or crisis_active
            or mode == "mirror"
            or name not in client_names
        ):
            _count_tool_error(state)
            result_text = "工具暂时不可用"
            skip_execution = True
    elif name not in client_names:
        _count_tool_error(state)
        result_text = "工具暂时不可用"
        skip_execution = True
    elif (
        isinstance(repaired, dict)
        and not repaired.get("accepted")
        and repaired.get("recoverable")
        and not is_privacy_intercept
    ):
        from services import tool_autonomy
        _count_tool_error(state)
        result_text = tool_autonomy.format_tool_recovery(repaired)
        skip_execution = True
    else:
        from services import tool_envelope
        guard = tool_envelope.guard_action_card(
            name,
            _tool_access_mode(name),
            False,
            calls_so_far=step_count,
            max_calls=max_calls,
        )
        if not guard.get("allowed"):
            _count_tool_error(state)
            result_text = str(guard.get("message") or "工具暂时不可用")
            skip_execution = True

    if not skip_execution and not is_ext_call and whisper_state is not None and name != "generate_image":
        from services import tool_whispers
        ev = tool_whispers.whisper_for_tool(name, whisper_state)
        if ev is not None:
            yield chat._sse(ev)
    elif not skip_execution and is_ext_call and whisper_state is not None:
        is_search_call = name == "search_external_tools"
        ext_entry = turn_state.external_tool_map.get(name)
        is_confirm = (
            not is_search_call
            and isinstance(ext_entry, dict)
            and str(ext_entry.get("risk_level") or ext_entry.get("access_mode") or "").strip().lower() != "read_only"
        )
        ev = _emit_external_whisper(
            name,
            ext_entry if isinstance(ext_entry, dict) else None,
            whisper_state,
            is_search=is_search_call,
            is_confirm_card=is_confirm,
        )
        if ev is not None:
            yield chat._sse(ev)

    if skip_execution:
        pass
    elif is_ext_call:
        async with aclosing(_iter_external_tool_branch(
            name,
            args,
            ctx=ctx,
            state=state,
            turn_state=turn_state,
            chat=chat,
            deadline=deadline,
            wait_task=wait_task,
            heartbeat_seconds=heartbeat_seconds,
            propagate_exc=propagate_exc,
            mode=mode,
            crisis_active=crisis_active,
            crisis_level=crisis_level,
            step_count=step_count,
            max_calls=max_calls,
        )) as ext_events:
            async for kind, payload in ext_events:
                if kind == "sse":
                    yield payload
                elif kind == "done":
                    result_text, ext_repairs, args, pending_cards = payload
                    if ext_repairs:
                        repairs = repairs + list(ext_repairs)
                    for card in pending_cards:
                        if isinstance(card, dict) and str(card.get("subtype") or "").strip().lower() == "external_action":
                            ext_confirm_emitted = True
                        yield _record_card(state, turn_state, chat, card)
    elif name in song_tool_names:
        if turn_state.song_conversation_id is None:
            try:
                await _resolve_conversation(ctx, turn_state, "song_conversation_id")
            except Exception:
                turn_state.song_conversation_id = None
        if turn_state.song_conversation_id is None:
            result_text = "写歌工具暂时不可用"
            _count_tool_error(state)
        else:
            song_context = {}
            try:
                from song import tools as song_tools
                result_text = await song_tools.execute(
                    name, args, ctx=ctx,
                    conversation_id=turn_state.song_conversation_id,
                    context=song_context,
                )
            except Exception:
                result_text = "写歌工具暂时不可用"
                _count_tool_error(state)
            else:
                if song_context.get("project_id"):
                    turn_state.touched_song_project = song_context["project_id"]
    elif name in (novel_intents if novel_intents is not None else _claude_module()._NOVEL_CLIENT_INTENTS):
        try:
            try:
                parser = novel_tool_params
                if parser is None:
                    parser = _claude_module()._novel_tool_params
                parsed = parser(name, args)
                if isinstance(parsed, tuple) and len(parsed) == 2:
                    params, error = parsed
                else:
                    params, error = parsed, None
            except Exception:
                params, error = None, "小说暂时无法读取，请稍后再试。"
            if error:
                result_text = error
                _count_tool_error(state)
            else:
                intent = (novel_intents if novel_intents is not None else _claude_module()._NOVEL_CLIENT_INTENTS)[name]
                task = asyncio.create_task(chat.run_slow(
                    chat.execute_intent, intent, params,
                    username=ctx.user, auth_method=getattr(ctx, "auth_method", None),
                ))
                try:
                    async with aclosing(wait_task(task, deadline, ": tool\n\n", heartbeat_seconds)) as waiting:
                        async for event in waiting:
                            yield event
                    result = task.result()
                except propagate_exc:
                    raise
                except Exception:
                    result = "小说暂时无法读取，请稍后再试。"
                    _count_tool_error(state)
                if isinstance(result, dict) and result.get("type") == "card":
                    result_text = _card_text(result)
                    if result.get("error"):
                        _count_tool_error(state)
                    yield _record_card(state, turn_state, chat, result)
                else:
                    result_text = (
                        result.get("model_text", result.get("text", ""))
                        if isinstance(result, dict) else result
                    )
                    if isinstance(result, dict) and not result.get("success"):
                        _count_tool_error(state)
        finally:
            if name == "start_film":
                try:
                    if callable(clear_pulse_cache):
                        clear_pulse_cache(state)
                    else:
                        clear_pulse_studio_cache(state)
                except Exception:
                    pass
    elif name in (discuss_intents if discuss_intents is not None else _claude_module()._DISCUSS_CLIENT_INTENTS):
        try:
            parser = discuss_tool_params
            if parser is None:
                parser = _claude_module()._discuss_tool_params
            parsed = parser(name, args)
            if isinstance(parsed, tuple) and len(parsed) == 2:
                params, error = parsed
            else:
                params, error = parsed, None
        except Exception:
            params, error = None, "讨论群暂时无法读取，请稍后再试。"
        if error:
            result_text = error
            _count_tool_error(state)
        else:
            intent = (discuss_intents if discuss_intents is not None else _claude_module()._DISCUSS_CLIENT_INTENTS)[name]
            task = asyncio.create_task(chat.run_slow(
                chat.execute_intent, intent, params,
                username=ctx.user, auth_method=getattr(ctx, "auth_method", None),
            ))
            try:
                async with aclosing(wait_task(task, deadline, ": tool\n\n", heartbeat_seconds)) as waiting:
                    async for event in waiting:
                        yield event
                result = task.result()
            except propagate_exc:
                raise
            except Exception:
                result = "讨论群暂时无法读取，请稍后再试。"
                _count_tool_error(state)
            if isinstance(result, dict) and result.get("type") == "card":
                result_text = _card_text(result)
                if result.get("error"):
                    _count_tool_error(state)
                yield _record_card(state, turn_state, chat, result)
            else:
                result_text = (
                    result.get("model_text", result.get("text", ""))
                    if isinstance(result, dict) else result
                )
                if isinstance(result, dict) and not result.get("success"):
                    _count_tool_error(state)
    elif name == "draft_novel":
        if turn_state.draft_written:
            result_text = "本轮已写过一份草稿，请直接回答主人"
        else:
            try:
                from novel.drafts import count_open_drafts, create_draft, validate_draft_args
                clean, error = await validate_draft_args(args)
                if error:
                    result_text = error
                    _count_tool_error(state)
                else:
                    conversation_id = await _resolve_conversation(
                        ctx, turn_state, "draft_conversation_id",
                    )
                    open_drafts = await count_open_drafts(ctx.user)
                    if open_drafts >= 50:
                        result_text = "未使用的草稿太多，请先到书斋建书或删除"
                    else:
                        draft = await create_draft(
                            ctx.user, conversation_id, clean["title"], clean["seed_idea"],
                            clean["target"],
                        )
                        draft_id = draft["id"]
                        card = {
                            "type": "card", "subtype": "novel_draft", "source": "书斋",
                            "points": [f"草稿《{clean['title']}》已送到书斋", "到书斋确认智能体与预算后开始写作"],
                            "draft_id": draft_id, "url": f"/novels/new?draft={draft_id}", "error": False,
                        }
                        result_text = "\n".join(card["points"])
                        turn_state.draft_written = True
                        state.novel_draft_id = draft_id
                        yield _record_card(state, turn_state, chat, card)
            except Exception:
                result_text = "书斋草稿暂时不可用"
                _count_tool_error(state)
    elif name == "draft_novel_feedback":
        if turn_state.feedback_written:
            result_text = "本轮已写过一张修改意见卡，请直接回答主人"
        else:
            try:
                from studio import novel_chat
                from novel import service
                from novel.feedback import create_feedback, validate_feedback_args
                book, error = await novel_chat._resolve(ctx.user, args.get("book"))
                if error:
                    result_text = error
                    _count_tool_error(state)
                else:
                    detail = await service.detail(ctx.user, book["id"])
                    clean, error = validate_feedback_args(args, detail)
                    if error:
                        result_text = error
                        _count_tool_error(state)
                    else:
                        conversation_id = await _resolve_conversation(
                            ctx, turn_state, "feedback_conversation_id",
                        )
                        created = await create_feedback(
                            ctx.user, conversation_id, detail, clean,
                        )
                        card = {"type": "card", "subtype": "novel_feedback", "source": "书斋",
                                "points": [f"修改意见《{clean['title']}》", "交给编辑部、重新定稿都要作者在卡片上点按钮"],
                                "feedback_id": created["id"], "error": False}
                        turn_state.feedback_written = True
                        state.novel_feedback_id = created["id"]
                        yield _record_card(state, turn_state, chat, card)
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
                _count_tool_error(state)
    elif name == "draft_discuss_task":
        if turn_state.discuss_task_written:
            result_text = "本轮已写过一张任务卡，请直接回答主人"
        else:
            try:
                from discuss import cards as discuss_cards
                clean, error = await discuss_cards.validate_task_args(args)
                if error:
                    result_text = error
                    _count_tool_error(state)
                else:
                    conversation_id = await _resolve_conversation(
                        ctx, turn_state, "discuss_task_conversation_id",
                    )
                    open_tasks = await discuss_cards.count_open_task_cards(ctx.user)
                    if open_tasks >= 50:
                        result_text = "未使用的任务卡太多，请先到讨论群建群"
                    else:
                        created = await discuss_cards.create_task_card(
                            ctx.user, conversation_id, clean["request"],
                            clean["materials"], clean["max_rounds"], clean["budget_strawberries"],
                        )
                        task_id = created["id"]
                        card = {
                            "type": "card", "subtype": "discuss_task", "source": "讨论群",
                            "points": ["讨论群任务卡已备好", "作者在卡片上确认后才建群"],
                            "task_id": task_id, "error": False,
                        }
                        result_text = "讨论群任务卡已放进聊天。还没有建群，也没有扣费，要等作者自己在卡片上确认。请如实告诉作者，不要说已经建群或已经开工。"
                        turn_state.discuss_task_written = True
                        state.discuss_task_id = task_id
                        yield _record_card(state, turn_state, chat, card)
            except Exception:
                result_text = "讨论群任务卡暂时不可用"
                _count_tool_error(state)
    elif name == "draft_discuss_note":
        if turn_state.discuss_note_written:
            result_text = "本轮已写过一张意见卡，请直接回答主人"
        else:
            try:
                from discuss import cards as discuss_cards
                from discuss import chat as discuss_chat
                group, error = await discuss_chat.resolve_group(ctx.user, args.get("group"))
                if error:
                    result_text = error
                    _count_tool_error(state)
                else:
                    clean, error = discuss_cards.validate_note_text(args.get("text"))
                    if error:
                        result_text = error
                        _count_tool_error(state)
                    else:
                        title = discuss_chat.display_title(group)
                        if group.get("status") in ("closed", "failed"):
                            result_text = f"《{title}》已经结束，不能再插话"
                            _count_tool_error(state)
                        else:
                            conversation_id = await _resolve_conversation(
                                ctx, turn_state, "discuss_note_conversation_id",
                            )
                            created = await discuss_cards.create_note_card(
                                ctx.user, conversation_id, group["id"], title, clean,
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
                            turn_state.discuss_note_written = True
                            state.discuss_note_id = note_id
                            yield _record_card(state, turn_state, chat, card)
            except Exception:
                result_text = "意见卡暂时不可用"
                _count_tool_error(state)
    elif name == "generate_image":
        from services import image_tool
        validated = image_tool.validate_image_tool_call({"name": name, "arguments": args})
        if turn_state.image_success:
            result_text = image_limit_result if image_limit_result is not None else _claude_module()._IMAGE_LIMIT_RESULT
        elif validated is None:
            result_text = "这次没能生成图片，请再描述一次想画的画面。"
            _count_tool_error(state)
            yield chat._sse({"status": "image_failed", "source": "tool"})
        else:
            result = {}
            turn_state.owned_image_result = result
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
                        async with aclosing(wait_task(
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
                                turn_state.image_success = True
                                turn_state.image_path = payload["generated_image"]["image_path"]
                                chat.claim_pending_generated_image(ctx.user, turn_state.image_path)
                                turn_state.delivered = True
                                turn_state.billable_pending = True
                                state.full_response = image_prefix
                            if "text" in payload:
                                text = payload["text"][:max(0, max_visible_chars - turn_state.visible_chars)]
                                turn_state.visible_chars += len(text)
                                image_text += text
                                state.full_response = image_prefix + image_text
                                if not text:
                                    continue
                                event = chat._sse({**payload, "text": text})
                        yield event
            except propagate_exc:
                raise
            except Exception:
                result["error"] = "图片生成失败，请稍后再试"
            finally:
                if previous_error is None:
                    state.trace.pop("error", None)
                else:
                    state.trace["error"] = previous_error
            turn_state.image_success = turn_state.image_success or bool(result.get("success"))
            if turn_state.image_success:
                turn_state.image_path = result.get("image_path", turn_state.image_path)
                turn_state.billable_pending = True
                turn_state.delivered = True
                result_text = f"图片已生成并展示给主人（模型：{result.get('model', '')}，比例：{result.get('aspect_ratio', '')}）"
            else:
                result_text = result.get("error") or "图片生成失败，请稍后再试"
                _count_tool_error(state)
                yield chat._sse({"status": "image_failed", "source": "tool"})
    elif name == "list_studio_projects":
        from studio import gate as studio_gate
        if not studio_gate.allow_studio(ctx.user, getattr(ctx, "auth_method", None)):
            result_text = "你没有短片工作室的使用权限。"
            _count_tool_error(state)
        else:
            try:
                from studio import store as studio_store
                projects = None
                cached = getattr(state, "_workspace_pulse_studio_projects", None)
                if cached is None and isinstance(state, dict):
                    cached = state.get("_workspace_pulse_studio_projects")
                if (
                    isinstance(cached, dict)
                    and cached.get("owner") == ctx.user
                    and isinstance(cached.get("projects"), list)
                ):
                    projects = cached["projects"]
                if projects is None:
                    projects = await studio_store.list_projects(ctx.user)
                from services import unified_tools
                result_text = await unified_tools.format_studio_projects_result(projects)
            except Exception as exc:
                from services import tool_envelope
                result_text = tool_envelope.sanitize_tool_error("list_studio_projects", str(exc))
                _count_tool_error(state)
    elif name == "read_studio_project":
        try:
            from services import unified_tools
            result_text, is_error = await unified_tools.execute_read_studio_project(
                ctx.user, getattr(ctx, "auth_method", None), args,
            )
            if is_error:
                _count_tool_error(state)
        except Exception as exc:
            from services import tool_envelope
            result_text = tool_envelope.sanitize_tool_error("read_studio_project", str(exc))
            _count_tool_error(state)
    elif name == "read_local_watch":
        try:
            from services import unified_tools
            result_text, is_error = await unified_tools.execute_read_local_watch(ctx.user, args)
            if is_error:
                _count_tool_error(state)
        except Exception as exc:
            from services import tool_envelope
            result_text = tool_envelope.sanitize_tool_error("read_local_watch", str(exc))
            _count_tool_error(state)
    elif name in ("web_search", "fetch_card"):
        if not allow_web_tools or not callable(resolve_web_tool):
            result_text = "工具暂时不可用"
            _count_tool_error(state)
        else:
            query = args.get("query")
            if not isinstance(query, str) or not query.strip():
                result_text = "工具参数不完整，请先向主人询问"
                _count_tool_error(state)
            else:
                function = resolve_web_tool(name)
                task = asyncio.create_task(chat.run_slow(function, query.strip()))
                try:
                    async with aclosing(wait_task(task, deadline, ": tool\n\n", heartbeat_seconds)) as waiting:
                        async for event in waiting:
                            yield event
                    card = task.result()
                except propagate_exc:
                    raise
                except Exception:
                    card = {"type": "card", "source": name, "points": [], "error": True, "message": "工具暂时不可用，请稍后再试"}
                formatter = tool_result_text
                if formatter is None:
                    formatter = _claude_module()._tool_result_text
                result_text = formatter(name, card)
                if isinstance(card, dict) and card.get("error"):
                    _count_tool_error(state)
                if isinstance(card, dict) and card.get("type") == "card":
                    turn_state.billable_pending = turn_state.billable_pending or chat._tool_billable(name, card)
                    yield _record_card(state, turn_state, chat, card)
    else:
        intents = client_intents if client_intents is not None else _claude_module()._CLIENT_INTENTS
        required = required_fields if required_fields is not None else _DEFAULT_REQUIRED_FIELDS
        fields = required.get(name)
        if fields is None and name not in intents:
            result_text = "工具暂时不可用"
            _count_tool_error(state)
        else:
            fields = fields or ()
            params = {key: args.get(key) for key in fields}
            valid = all(isinstance(value, str) and value.strip() for value in params.values())
            if name == "get_weather":
                checker = city_is_allowed
                if checker is None:
                    checker = _claude_module()._city_is_allowed
                city = checker(ctx, params.get("city"))
                valid = valid and bool(city)
                params = {"city": city}
                if not city:
                    valid = False
                    result_text = privacy_msg
                else:
                    result_text = "工具参数不完整，请先向主人询问"
            else:
                result_text = "工具参数不完整，请先向主人询问"
            if name == "get_hot_topics" and params.get("source") not in _HOT_TOPIC_SOURCES:
                valid = False
            if not valid:
                _count_tool_error(state)
            if valid:
                cap = chat.check_chat_daily_cap("weather", ctx.user, hit=True) if name == "get_weather" else None
                if cap:
                    result_text = cap
                    _count_tool_error(state)
                else:
                    intent = intents[name]
                    task = asyncio.create_task(chat.run_slow(chat.execute_intent, intent, params))
                    try:
                        async with aclosing(wait_task(task, deadline, ": tool\n\n", heartbeat_seconds)) as waiting:
                            async for event in waiting:
                                yield event
                        card = task.result()
                    except propagate_exc:
                        raise
                    except Exception:
                        card = {"type": "card", "source": name, "points": [], "error": True, "message": "工具暂时不可用，请稍后再试"}
                    formatter = tool_result_text
                    if formatter is None:
                        formatter = _claude_module()._tool_result_text
                    result_text = formatter(name, card)
                    if isinstance(card, dict) and card.get("error"):
                        _count_tool_error(state)
                    if isinstance(card, dict) and card.get("type") == "card":
                        turn_state.billable_pending = turn_state.billable_pending or chat._tool_billable(intent, card)
                        yield _record_card(state, turn_state, chat, card)

    final_text = str(result_text) if result_text is not None else ""
    turn_state.last_result_text = final_text
    errors_after = trace.get("agent_tool_errors", 0) if isinstance(trace, dict) else errors_before
    tool_ok = errors_after == errors_before
    if not skip_execution and tool_ok and name in _UNTRUSTED_INTERNAL_READS:
        turn_state.turn_tainted = True
    last_entry = {
        "tool": orig_tool,
        "name": name,
        "orig_tool": orig_tool,
        "repaired_to": repaired_to,
        "repairs": repairs,
        "args": args if isinstance(args, dict) else {},
        "ok": tool_ok,
        "error": "" if tool_ok else final_text,
    }
    if ext_confirm_emitted:
        last_entry["requires_confirmation_card"] = True
    turn_state.last_tool_entry = last_entry
