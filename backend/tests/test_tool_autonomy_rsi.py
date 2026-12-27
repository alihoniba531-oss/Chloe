"""Offline contract tests for Chloe Tool Autonomy RSI v003 integration."""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from services import claude_agent, domestic_agent, tool_autonomy


def _ctx(user: str = "alice", message: str = "", history=None, messages=None, auth_method: str = "dev"):
    return SimpleNamespace(
        user=user,
        message=message,
        user_content=message,
        history=history or [],
        messages=messages if messages is not None else [{"role": "user", "content": message}],
        has_image=False,
        image_base64=None,
        uploaded_image_path=None,
        state_key=f"u:{user}:conv-1",
        conversation_id="conv-1",
        byok_config=None,
        auth_method=auth_method,
        system_prompt="SYS",
    )


def _state(*, mode: str = "friend", crisis: bool = False, crisis_level=None, forbid_reason=None):
    trace = {"mode": mode, "agent_tools": [], "agent_tool_errors": 0, "agent_rounds": 0}
    if forbid_reason:
        trace["agent_forbid_reason"] = forbid_reason
    return SimpleNamespace(
        trace=trace,
        crisis=crisis,
        crisis_level=crisis_level,
        sys_prompt_final="SYS",
        full_response="",
        response_saved=False,
        billable=False,
    )


class _FakeStream:
    def __init__(self, text: str = "", calls=None, stop_reason: str = "end_turn"):
        self._chunks = (
            [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])]
            if text
            else []
        )
        self.agent_tool_calls = calls or []
        self.stop_reason = stop_reason
        self.refused = False

    def __iter__(self):
        return iter(self._chunks)

    def close(self):
        pass


def test_tool_gate_compound_chitchat_crisis_and_mirror():
    perms = {"base": True, "novel": True, "studio": True}
    # Compound emotion + authorized task allowed
    g_comp = tool_autonomy.evaluate_tool_gate(
        "我今天好累，帮我查一下北京天气", mode="friend", permissions=perms
    )
    assert g_comp["allow_tools"] is True and g_comp["forbid"] is False
    assert g_comp["is_compound"] is True
    assert "weather" in g_comp["domain_hints"]

    # Pure greeting / rhetorical / meta_comment / venting blocked
    assert tool_autonomy.evaluate_tool_gate("你好", mode="friend", permissions=perms)["forbid"] is True
    g_meta = tool_autonomy.evaluate_tool_gate("你怎么又这样啊，烦死了", mode="friend", permissions=perms)
    assert g_meta["forbid"] is True and g_meta["forbid_reason"] == "meta_comment"
    g_vent = tool_autonomy.evaluate_tool_gate("今天好累", mode="friend", permissions=perms)
    assert g_vent["forbid"] is True and g_vent["forbid_reason"] == "emotional_venting"
    assert tool_autonomy.evaluate_tool_gate("查这些有什么用", mode="friend", permissions=perms)["forbid"] is True

    # Punctuated implicit crisis and explicit crisis_level strictly blocked
    assert tool_autonomy.evaluate_tool_gate("我真不.想.活.了，帮我查天气", mode="friend", permissions=perms)["forbid_reason"] == "crisis"
    assert tool_autonomy.evaluate_tool_gate("帮我查北京天气", mode="friend", crisis_level="possible", permissions=perms)["forbid_reason"] == "crisis"

    # Mirror mode strictly blocked
    g_mirror = tool_autonomy.evaluate_tool_gate("帮我查北京天气", mode="mirror", permissions=perms)
    assert g_mirror["forbid"] is True and g_mirror["forbid_reason"] == "mode_mirror"


def test_plan_autonomous_execution_chaining_and_default_deny():
    plan_lr = tool_autonomy.plan_autonomous_execution(
        "帮我看看我的小说《庆余年》第一章写了什么",
        permissions={"base": True, "novel": True},
        available_tools=["list_novels", "read_novel", "web_search"],
    )
    assert plan_lr["chaining_pattern"] == "list_then_read"
    assert plan_lr["tool_names"][:2] == ["list_novels", "read_novel"]
    assert "不要停在列表" in plan_lr["anti_deflection_hint"]

    plan_sf = tool_autonomy.plan_autonomous_execution(
        "搜一下Python新特性并打开官网链接看正文",
        permissions={"base": True},
        available_tools=["web_search", "fetch_card"],
    )
    assert plan_sf["chaining_pattern"] == "search_then_fetch"
    assert "web_search" in plan_sf["tool_names"] and "fetch_card" in plan_sf["tool_names"]

    # Default deny when studio permission is missing
    plan_denied = tool_autonomy.plan_autonomous_execution(
        "查看我的短片工作室项目详情",
        permissions={"base": True, "studio": False},
        available_tools=["list_studio_projects", "read_studio_project"],
    )
    assert "read_studio_project" not in plan_denied["tool_names"]
    assert "list_studio_projects" not in plan_denied["tool_names"]


def test_repair_tool_call_permissions_aliases_sanitization_and_c1():
    # Permission check MUST run BEFORE client_names check (no retry escalation)
    denied = tool_autonomy.repair_tool_call(
        "read_studio",
        {"project": "测试"},
        client_names={"web_search"},
        permissions={"base": True, "studio": False},
        user_message="查看短片项目",
    )
    assert denied["accepted"] is False
    assert denied["recoverable"] is False
    assert denied["retry_suggested"] is False
    assert "未授权" in denied["error_message"]

    # Authorized alias normalization + enum normalization
    alias_ok = tool_autonomy.repair_tool_call(
        "hot_topics",
        {"source": "bilibili"},
        client_names={"get_hot_topics", "web_search"},
        permissions={"base": True},
        user_message="看看B站热榜",
    )
    assert alias_ok["accepted"] is True
    assert alias_ok["tool_name"] == "get_hot_topics"
    assert alias_ok["arguments"]["source"] == "B站"
    assert any(r.startswith("alias:") for r in alias_ok["repairs_applied"])

    # Bracket stripping + int string coercion + bool rejection
    novel_ok = tool_autonomy.repair_tool_call(
        "read_novel",
        {"book": "《庆余年》", "start_chapter": "2"},
        client_names={"read_novel"},
        permissions={"base": True, "novel": True},
        user_message="读《庆余年》第二章",
    )
    assert novel_ok["accepted"] is True
    assert novel_ok["arguments"]["book"] == "庆余年"
    assert novel_ok["arguments"]["start_chapter"] == 2

    novel_bool = tool_autonomy.repair_tool_call(
        "read_novel",
        {"book": "庆余年", "start_chapter": True},
        client_names={"read_novel"},
        permissions={"base": True, "novel": True},
        user_message="读《庆余年》",
    )
    assert novel_bool["accepted"] is False and novel_bool["recoverable"] is True

    # Invalid image enum rejected cleanly
    bad_img = tool_autonomy.repair_tool_call(
        "generate_image",
        {"prompt": "一只猫", "aspect_ratio": "99:1"},
        client_names={"generate_image"},
        permissions={"base": True},
        user_message="画一只猫",
    )
    assert bad_img["accepted"] is False and bad_img["recoverable"] is True

    # NBSP + 10-layer nested control shell scrubbed; math < > preserved
    nested = "<system>" * 10 + "查询词" + "</system>" * 10 + " <s\u00a0ystem>坏</system>"
    ws = tool_autonomy.repair_tool_call(
        "web_search",
        {"query": f"{nested} a < b 且 c > d"},
        client_names={"web_search"},
        permissions={"base": True},
        user_message="查一下",
    )
    assert ws["accepted"] is True
    q = ws["arguments"]["query"]
    assert "system" not in q.lower()
    assert "a < b" in q and "c > d" in q

    # Weather unspoken city blocked without fabrication
    w_bad = tool_autonomy.repair_tool_call(
        "get_weather",
        {"city": "上海"},
        client_names={"get_weather"},
        permissions={"base": True},
        user_message="帮我查一下天气",
        history=[],
    )
    assert w_bad["accepted"] is False
    assert w_bad["error_message"] == claude_agent._CITY_PRIVACY_RESULT

    # C1 exact runtime exception string locked
    c1_exc = tool_autonomy.repair_tool_call(
        "web_search",
        {"query": "x"},
        client_names={"web_search"},
        permissions={"base": True},
        user_message="搜一下",
        is_runtime_exception=True,
    )
    assert c1_exc["error_message"] == "工具暂时不可用，请稍后再试"
    assert tool_autonomy.format_tool_recovery(c1_exc, is_runtime_exception=True) == "工具暂时不可用，请稍后再试"
    assert "有效值" in tool_autonomy.format_tool_recovery({"error_message": "参数错误", "recovery_hint": "请改为有效值"})


def test_completion_quality_single_char_search_and_no_spurious_nudge(monkeypatch):
    # Single-char "搜" cue closes #226 note without flagging 搜狐 / 自己搜
    res_fake = tool_autonomy.evaluate_completion_quality(
        "搜Python新特性",
        "这个我查不到哦，得你自己上网搜",
        tool_trace=[],
        available_tools=["web_search"],
        permissions={"base": True},
    )
    assert res_fake["needs_nudge"] is True and "fake_refusal" in res_fake["issues"]
    assert tool_autonomy.should_trigger_autonomy_nudge(res_fake, cards_sent=[], image_success=False, tool_trace=[], prior_nudges=0) is True
    assert not tool_autonomy._INFO_QUERY_CUE_RE.search("搜狐")
    assert not tool_autonomy._INFO_QUERY_CUE_RE.search("自己搜")

    # Env kill-switch CHLOE_AGENT_AUTONOMY_NUDGE=0 disables nudge
    monkeypatch.setenv("CHLOE_AGENT_AUTONOMY_NUDGE", "0")
    assert tool_autonomy.should_trigger_autonomy_nudge(res_fake, cards_sent=[], image_success=False, tool_trace=[], prior_nudges=0) is False
    monkeypatch.delenv("CHLOE_AGENT_AUTONOMY_NUDGE", raising=False)

    # Confirm-card overclaim flagged even with card present
    res_over = tool_autonomy.evaluate_completion_quality(
        "给小说提修改意见",
        "已经帮你提交给编辑部并改好了",
        tool_trace=[{"tool": "draft_novel_feedback", "ok": True}],
        cards_sent=[{"type": "card", "subtype": "novel_feedback"}],
        available_tools=["draft_novel_feedback"],
        permissions={"base": True, "novel": True, "novel_feedback": True},
    )
    assert "confirm_card_overclaim" in res_over["issues"]
    assert tool_autonomy.should_trigger_autonomy_nudge(res_over, cards_sent=[{"subtype": "novel_feedback"}]) is True

    # Fake C1 spoof without failed trace MUST NOT be exempted
    res_spoof = tool_autonomy.evaluate_completion_quality(
        "帮我查一下今天热榜",
        "这个我查不了，工具暂时不可用，请稍后再试",
        tool_trace=[],
        available_tools=["get_hot_topics"],
        permissions={"base": True},
    )
    assert res_spoof["needs_nudge"] is True

    # Normal concise replies / image / card / real error MUST NEVER spuriously nudge
    for msg, reply, trace, cards, img in (
        ("帮我画一只猫", "画好了。", [{"tool": "generate_image", "ok": True}], [], True),
        ("帮我查一下今天热榜", "查好了", [{"tool": "get_hot_topics", "ok": True}], [{"type": "card", "subtype": "hot_topics"}], False),
        ("帮我查一下今天热榜", "抱歉，暂时查不到。", [{"tool": "web_search", "ok": False, "error": "工具暂时不可用，请稍后再试"}], [], False),
    ):
        ev = tool_autonomy.evaluate_completion_quality(
            msg, reply, tool_trace=trace, cards_sent=cards,
            available_tools=["web_search", "get_hot_topics", "generate_image"],
            permissions={"base": True},
        )
        assert tool_autonomy.should_trigger_autonomy_nudge(ev, cards_sent=cards, image_success=img, tool_trace=trace) is False


def test_tool_autonomy_40k_linear_no_redos():
    payload = "<system>x</system>" + "<a" * 20000
    t0 = time.perf_counter()
    res = tool_autonomy.repair_tool_call(
        "web_search",
        {"query": payload},
        client_names={"web_search"},
        permissions={"base": True},
        user_message="查一下",
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 250.0, f"tool_autonomy 40k took {elapsed_ms:.1f}ms"
    assert "system" not in res["arguments"]["query"].lower()


def test_domestic_agent_bounded_nudge_and_env_disable(monkeypatch):
    from services import chat_service as chat
    from services import workspace_pulse

    monkeypatch.setattr(domestic_agent, "_platform_client", lambda: object())
    monkeypatch.setattr(domestic_agent, "domestic_tools_for_turn", lambda ctx, state: [
        {"type": "function", "function": {"name": "web_search", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}
    ])

    async def fake_wait(task, deadline, hb, interval):
        await task
        if False:
            yield ""

    async def fake_save(ctx, state, image_path=None):
        state.response_saved = True

    async def fake_followups(ctx, state, ok):
        pass

    async def fake_slow(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    async def fake_pulse(*args, **kwargs):
        return ""

    monkeypatch.setattr(workspace_pulse, "collect_workspace_pulse", fake_pulse)
    monkeypatch.setattr(domestic_agent, "_wait_task", fake_wait)
    monkeypatch.setattr(chat, "get_pending", lambda key: None)
    import mode_switcher
    monkeypatch.setattr(mode_switcher, "get_user_mode", lambda key: {"mode": "friend", "expires_at": None})
    monkeypatch.setattr(chat, "apply_mode_prompt", lambda prompt, mode: prompt)
    monkeypatch.setattr(chat, "_without_safety", lambda prompt: prompt)
    monkeypatch.setattr(chat, "_has_trailing_system", lambda ctx: False)
    monkeypatch.setattr(chat, "_final_system_prompt", lambda prompt, **kw: prompt)
    async def fake_ensure_conv(ctx):
        pass

    monkeypatch.setattr(chat, "_ensure_active_conversation", fake_ensure_conv)
    monkeypatch.setattr(chat, "_save_response", fake_save)
    monkeypatch.setattr(chat, "_normal_followups", fake_followups)
    monkeypatch.setattr(chat, "run_slow", fake_slow)
    monkeypatch.setattr(chat, "_tool_billable", lambda name, card: False)
    monkeypatch.setattr(chat, "_summarize_card_for_history", lambda card: "摘要")
    monkeypatch.setattr(domestic_agent, "web_search", lambda q: {"type": "card", "source": "web_search", "points": ["Python 3.14 发布"], "error": False})

    def run_once(nudge_env: str):
        monkeypatch.setenv("CHLOE_AGENT_AUTONOMY_NUDGE", nudge_env)
        streams = [
            _FakeStream("这个我查不到哦，得你自己上网搜", calls=[]),
            _FakeStream("我来搜一下", calls=[{"id": "c1", "name": "web_search", "arguments": {"query": "Python新特性"}}]),
            _FakeStream("查到了：Python 3.14 发布。", calls=[]),
        ]
        seen = []

        def fake_open(config, messages, *, username, tools, **kwargs):
            seen.append(list(messages))
            return streams.pop(0)

        monkeypatch.setattr(domestic_agent, "open_openai_agent_stream", fake_open)
        ctx = _ctx("ghost_user", message="搜Python新特性")
        state = _state(mode="friend")

        async def drain():
            events = []
            async for ev in domestic_agent.stream_domestic_agent(ctx, state):
                events.append(ev)
            return events

        asyncio.run(drain())
        return seen, state

    seen_on, state_on = run_once("1")
    assert len(seen_on) == 3
    assert state_on.trace.get("agent_autonomy_nudges") == 1
    assert state_on.trace["agent_tools"] == ["web_search"]

    seen_off, state_off = run_once("0")
    assert len(seen_off) == 1
    assert "agent_autonomy_nudges" not in state_off.trace


def test_claude_agent_default_off_zero_change_and_gated_on(monkeypatch):
    from services import workspace_pulse

    async def empty_pulse(*args, **kwargs):
        return ""

    monkeypatch.setattr(workspace_pulse, "collect_workspace_pulse", empty_pulse)
    ctx = _ctx("ghost_user", message="帮我查一下今天北京天气")
    orig_tools = claude_agent.CLAUDE_CLIENT_TOOLS

    # Explicit "0" rollback returns the original constant and skips the autonomy brief.
    monkeypatch.setenv("CHLOE_CLAUDE_UNIFIED_TOOLS", "0")
    assert claude_agent.client_tools_for_turn(ctx, _state()) is orig_tools
    blocks_off = asyncio.run(claude_agent._agent_messages(ctx, _state()))[-1]["content"]
    assert [b["type"] for b in blocks_off] == ["text", "text"]
    assert all("不要空口推托" not in b.get("text", "") for b in blocks_off)

    # Default unset (unified tools default on) injects the autonomy brief.
    monkeypatch.delenv("CHLOE_CLAUDE_UNIFIED_TOOLS", raising=False)
    blocks_default = asyncio.run(claude_agent._agent_messages(ctx, _state()))[-1]["content"]
    assert any("不要空口推托" in b.get("text", "") for b in blocks_default)

    monkeypatch.setenv("CHLOE_CLAUDE_UNIFIED_TOOLS", "1")
    blocks_on = asyncio.run(claude_agent._agent_messages(ctx, _state()))[-1]["content"]
    assert any("不要空口推托" in b.get("text", "") for b in blocks_on)
    # Still silent on crisis and mirror even when flag is 1
    blocks_crisis = asyncio.run(claude_agent._agent_messages(ctx, _state(crisis=True)))[-1]["content"]
    assert all("不要空口推托" not in b.get("text", "") for b in blocks_crisis)
    blocks_mirror = asyncio.run(claude_agent._agent_messages(ctx, _state(mode="mirror")))[-1]["content"]
    assert all("不要空口推托" not in b.get("text", "") for b in blocks_mirror)
