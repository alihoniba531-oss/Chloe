"""后端慢工具 SSE 过程轻语（Phase 2）。

保留生图/改图 SSE 既有契约，为其它耗时工具提供克制中文轻语、
同轮去重与多工具链节流（被节流抑制的工具不写入 seen_tools）。
"""

from __future__ import annotations

import time
from typing import Any


WHISPER_MIN_INTERVAL_MS = 1200

SLOW_TOOL_WHISPERS: dict[str, str] = {
    "web_search": "正在查阅相关资料，请稍候…",
    "fetch_card": "正在读取这条内容，请稍候…",
    "draft_novel": "正在整理小说草稿，请稍候…",
    "draft_novel_feedback": "正在整理修改意见，请稍候…",
    "list_novels": "正在查看书斋书目，请稍候…",
    "read_novel": "正在翻看原文，请稍候…",
    "list_studio_projects": "正在核对工作室项目，请稍候…",
    "draft_discuss_task": "正在整理讨论任务，请稍候…",
    "draft_discuss_note": "正在整理讨论便签，请稍候…",
    "list_discuss_groups": "正在查看讨论群，请稍候…",
    "get_weather": "正在查询当地天气，请稍候…",
    "get_hot_topics": "正在获取热点榜单，请稍候…",
    "plan_travel": "正在规划行程，请稍候…",
    "plan_route": "正在查询路线，请稍候…",
    "novel_draft": "正在梳理章节细纲，请稍候…",
    "novel_write": "正在斟酌本段正文，请稍候…",
    "studio_breakdown": "正在拆解分镜结构，请稍候…",
    "studio_cast": "正在核对角色设定，请稍候…",
    "memory_recall": "正在回翻先前约定，请稍候…",
    "weather": "正在查看当地天气，请稍候…",
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _seen_contains(seen: Any, tool_name: str) -> bool:
    if seen is None or isinstance(seen, (str, bytes)):
        return False
    try:
        return tool_name in seen
    except TypeError:
        return False


def _record_seen(state: dict[str, Any], tool_name: str, seen: Any) -> None:
    if isinstance(seen, set):
        seen.add(tool_name)
        return
    if isinstance(seen, list):
        seen.append(tool_name)
        return
    if seen is None or isinstance(seen, (str, bytes)):
        state["seen_tools"] = {tool_name}
        return
    try:
        state["seen_tools"] = set(seen) | {tool_name}
    except TypeError:
        state["seen_tools"] = {tool_name}


def whisper_for_tool(
    tool_name: str,
    state: dict[str, Any] | None = None,
    *,
    min_interval_ms: int = WHISPER_MIN_INTERVAL_MS,
) -> dict[str, Any] | None:
    if not isinstance(tool_name, str):
        return None
    message = SLOW_TOOL_WHISPERS.get(tool_name)
    if not message and tool_name != "generate_image":
        try:
            from services import tool_registry
            fallback = tool_registry.whisper_map().get(tool_name)
        except Exception:
            fallback = None
        if isinstance(fallback, str) and fallback:
            message = fallback
    if not isinstance(message, str) or not message or tool_name == "generate_image":
        return None
    event = {"status": tool_name, "message": message, "source": "tool"}
    if state is None:
        return event
    try:
        if not isinstance(state, dict):
            return event
        seen = state.get("seen_tools")
        if _seen_contains(seen, tool_name):
            return None
        now_value = state.get("now_ms")
        now_ms = now_value if _is_number(now_value) else time.monotonic() * 1000
        last_ms = state.get("last_whisper_ms")
        interval = min_interval_ms if _is_number(min_interval_ms) else WHISPER_MIN_INTERVAL_MS
        if _is_number(last_ms) and (now_ms - last_ms) < interval:
            # 被节流抑制时不得写入 seen_tools，窗口到点后仍可放行。
            return None
        _record_seen(state, tool_name, seen)
        state["last_whisper_ms"] = now_ms
    except Exception:
        return None
    return event
