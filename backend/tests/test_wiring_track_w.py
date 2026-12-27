"""Track W wiring regression tests (offline).

Covers C1/C2/C3 pulse anti-starvation & owner-checked snapshot passthrough,
D2/S4_claude tool-gate ordering & zero tools on crisis/greeting/mirror,
F1/F2 autonomy-nudge replace_text SSE with card summary preservation,
F3 frontend/app/page.tsx BOM/lock/zero-bold contract,
and S2_W tool_autonomy shared text_sanitizer primitive deduplication.
"""

from __future__ import annotations

import ast
import asyncio
import json
import pathlib
import re
import socket
import time
from types import SimpleNamespace

import pytest


@pytest.fixture(scope="module", autouse=True)
def _block_network():
    patch = pytest.MonkeyPatch()

    def _deny(*args, **kwargs):
        raise AssertionError("test_wiring_track_w forbids real network access")

    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex

    def _guarded_connect(sock, addr):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError("test_wiring_track_w forbids real network connections")
        return orig_connect(sock, addr)

    def _guarded_connect_ex(sock, addr):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError("test_wiring_track_w forbids real network connections")
        return orig_connect_ex(sock, addr)

    patch.setattr(socket.socket, "connect", _guarded_connect)
    patch.setattr(socket.socket, "connect_ex", _guarded_connect_ex)
    for fn in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        patch.setattr(socket, fn, _deny)
    yield
    patch.undo()


_ALL_FIVE_PERMS = {
    "novel": True,
    "studio": True,
    "discuss_read": True,
    "song": True,
    "local_watch": True,
}


def _full_snapshot(owner: str = "alice") -> dict:
    return {
        "novel": {
            "owner": owner,
            "books": [{
                "owner": owner,
                "title": "庆余年",
                "chapters_done": 12,
                "max_chapters": 40,
                "status": "awaiting_plan",
                "awaiting_plan": True,
            }],
        },
        "studio": {
            "owner": owner,
            "projects": [{
                "owner": owner,
                "title": "雨夜短片",
                "stage": "storyboard",
                "failed_jobs": 1,
                "cost_strawberries": 12,
            }],
        },
        "discuss": {
            "owner": owner,
            "groups": [{
                "owner": owner,
                "title": "选题小组",
                "status": "awaiting_confirm",
                "awaiting_confirm": True,
                "rounds_done": 2,
                "max_rounds": 4,
            }],
        },
        "song": {
            "owner": owner,
            "project": {
                "owner": owner,
                "title": "海边慢歌",
                "version": 3,
                "errors": 0,
                "warnings": 1,
                "status": "draft",
            },
        },
        "local_watch": {
            "owner": owner,
            "active_rules": 2,
            "unread_alerts": 4,
            "capture_issues": 1,
            "latest_alert": {"owner": owner, "summary": "构建告警-42"},
        },
    }


def _make_ctx(user: str, message: str, *, byok_config=None, conv_id: str = "conv-w1"):
    return SimpleNamespace(
        user=user,
        auth_method="jwt",
        message=message,
        user_content=message,
        messages=[{"role": "user", "content": message}],
        history=[],
        has_image=False,
        image_base64="",
        uploaded_image_path=None,
        system_prompt="你是 Chloe。",
        state_key=f"u:{user}:{conv_id}",
        conversation_id=conv_id,
        byok_config=byok_config or {},
        active_workspace="novel",
    )


def _make_state(*, mode: str = "friend", crisis: bool = False, crisis_level=None):
    return SimpleNamespace(
        crisis=crisis,
        crisis_level=crisis_level,
        trace={"mode": mode, "agent_tools": [], "agent_tool_errors": 0, "agent_rounds": 0},
        sys_prompt_final="",
        full_response="",
        response_saved=False,
        billable=False,
        song_project_id=None,
    )


def _parse_sse(raw_events: list[str]) -> list[dict]:
    parsed = []
    for chunk in raw_events:
        for line in chunk.splitlines():
            if line.startswith("data: "):
                parsed.append(json.loads(line[6:]))
    return parsed


class _OpenAIFakeStream:
    def __init__(self, text: str = "", calls=None, *, stop_reason: str = "stop", refused: bool = False):
        self._items = []
        if text:
            self._items.append(SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text))]))
        self.agent_tool_calls = list(calls or [])
        self.stop_reason = "tool_calls" if self.agent_tool_calls else stop_reason
        self.refused = refused

    def __iter__(self):
        return iter(self._items)

    def close(self):
        return None


class _AnthropicFakeStream:
    def __init__(self, text: str = "", blocks=None, *, stop_reason: str = "end_turn", refused: bool = False):
        self._items = (
            [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])]
            if text
            else []
        )
        content_blocks = list(blocks or [])
        if text and not content_blocks:
            content_blocks = [{"type": "text", "text": text}]
        self.final_message = SimpleNamespace(content=content_blocks, stop_reason=stop_reason, usage=None)
        self.stop_reason = stop_reason
        self.refused = refused

    def __iter__(self):
        return iter(self._items)

    def close(self):
        return None


def _install_agent_stubs(monkeypatch, *, mode: str = "friend"):
    from contextlib import nullcontext
    from services import chat_service as chat, claude_agent, domestic_agent

    async def noop_async(*args, **kwargs):
        return None

    async def fake_byok_call(pool, fn, *args, control=None, **kwargs):
        return fn(*args, **kwargs)

    async def fake_save(ctx, state, **kwargs):
        state.response_saved = True

    async def fake_song_block(ctx, state):
        return None

    async def fake_wait(task, deadline, hb, interval):
        await task
        if False:
            yield ""

    async def fake_mirror(ctx, state):
        yield chat._sse({"text": "mirror-ok"})

    import mode_switcher
    async def fake_slow(fn, *a, **kw):
        return fn(*a, **kw)
    monkeypatch.setattr(chat, "get_pending", lambda key: None)
    monkeypatch.setattr(chat, "detect_mode", lambda *a, **kw: mode)
    monkeypatch.setattr(mode_switcher, "get_user_mode", lambda key: {"mode": mode, "expires_at": None})
    monkeypatch.setattr(chat, "run_slow", fake_slow)
    monkeypatch.setattr(chat, "_ensure_active_conversation", noop_async)
    monkeypatch.setattr(chat, "_byok_slot", lambda: nullcontext(object()))
    monkeypatch.setattr(chat, "_byok_call", fake_byok_call)
    monkeypatch.setattr(chat, "check_chat_daily_cap", lambda *a, **kw: None)
    monkeypatch.setattr(chat, "_save_response", fake_save)
    monkeypatch.setattr(chat, "_normal_followups", noop_async)
    monkeypatch.setattr(chat, "apply_mode_prompt", lambda p, m: p)
    monkeypatch.setattr(chat, "_without_safety", lambda p: p)
    monkeypatch.setattr(chat, "_final_system_prompt", lambda p, trailing_system=False: p)
    monkeypatch.setattr(chat, "_has_trailing_system", lambda ctx: False)
    monkeypatch.setattr(chat, "stream_mirror", fake_mirror)
    monkeypatch.setattr(claude_agent, "_song_project_block", fake_song_block)
    monkeypatch.setattr(claude_agent, "_wait_task", fake_wait)
    monkeypatch.setattr(claude_agent, "_song_turn_enabled", lambda ctx, state: False)
    monkeypatch.setattr(domestic_agent, "_wait_task", fake_wait)
    monkeypatch.setattr(domestic_agent, "_platform_client", lambda: object())
    monkeypatch.setattr(chat, "_BYOK_USERS", set())
    monkeypatch.setattr("services.runtime_evolution.record_turn_evolution", noop_async)
    monkeypatch.setattr("services.runtime_evolution.load_evolution_state", lambda u: asyncio.sleep(0, result={"lessons": [], "revision": 0}))
    monkeypatch.setattr("services.habit_memory.extract_turn_habit_guidance", lambda *a, **kw: "")


# ───────────────────────── C1 / C2 / C3 ─────────────────────────


def test_c1_collect_workspace_pulse_wires_prioritize_and_caches_state(monkeypatch, tmp_path):
    import database
    from routers import local_watch as lw_router
    from services import context_resolver, workspace_pulse

    db_file = tmp_path / "c1.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    monkeypatch.setenv("CHLOE_LOCAL_WATCH", "1")
    monkeypatch.setenv("CHLOE_LOCAL_WATCH_CHAT", "1")

    called = []
    orig_prio = context_resolver.prioritize_workspace_pulse

    def spy_prio(*args, **kwargs):
        called.append(kwargs)
        return orig_prio(*args, **kwargs)

    async def fake_states(user, ids):
        return {rid: {"ok": True} for rid in ids}

    async def run():
        await database.init_db()
        async with __import__("utils.db_txn", fromlist=["connect"]).connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
            await db.execute("INSERT OR IGNORE INTO users(username) VALUES(?)", ("alice",))
            await db.commit()
        rule = await database.create_watch_rule("alice", {
            "name": "W规则", "app_match": "Terminal", "title_match": "build",
            "kind": "text_change", "params": {}, "interval_seconds": 3,
            "cooldown_seconds": 60, "enabled": 1, "conversation_id": None,
        })
        async with __import__("utils.db_txn", fromlist=["connect"]).connect(database.DB_PATH, timeout=database.SQLITE_BUSY_TIMEOUT) as db:
            await db.execute(
                "INSERT INTO watch_alerts(username, rule_id, summary) VALUES(?,?,?)",
                ("alice", rule["id"], "构建告警-W"),
            )
            await db.commit()

        monkeypatch.setattr(lw_router, "rule_capture_states", fake_states)
        monkeypatch.setattr(context_resolver, "prioritize_workspace_pulse", spy_prio)

        obj_state = _make_state()
        out_obj = await workspace_pulse.collect_workspace_pulse(
            _make_ctx("alice", "本机观察有什么最新告警"), obj_state, mode="friend", forbid_tools=False, include_song=False,
        )
        dict_state = {"crisis": False, "crisis_level": None, "trace": {"mode": "friend"}, "active_workspace": "novel"}
        out_dict = await workspace_pulse.collect_workspace_pulse(
            _make_ctx("alice", "本机观察有什么最新告警"), dict_state, mode="friend", forbid_tools=False, include_song=False,
        )
        assert out_obj and len(out_obj) <= workspace_pulse.MAX_PULSE_CHARS
        assert out_dict and len(out_dict) <= workspace_pulse.MAX_PULSE_CHARS
        assert obj_state._workspace_pulse_snapshot["owner"] == "alice"
        assert "local_watch" in obj_state._workspace_pulse_snapshot["snapshot"]
        assert obj_state._workspace_pulse_snapshot["permissions"]["local_watch"] is True
        assert dict_state["_workspace_pulse_snapshot"]["owner"] == "alice"

        # Early exit must clear stale snapshot.
        cleared = await workspace_pulse.collect_workspace_pulse(
            _make_ctx("alice", "你好"), obj_state, mode="friend", forbid_tools=True, include_song=False,
        )
        assert cleared == ""
        assert obj_state._workspace_pulse_snapshot is None

        # Fallback to build_workspace_pulse when prioritize raises.
        def boom(*a, **kw):
            raise RuntimeError("boom")

        monkeypatch.setattr(context_resolver, "prioritize_workspace_pulse", boom)
        fb = await workspace_pulse.collect_workspace_pulse(
            _make_ctx("alice", "本机观察有什么最新告警"), obj_state, mode="friend", forbid_tools=False, include_song=False,
        )
        assert "本机观察" in fb and len(fb) <= workspace_pulse.MAX_PULSE_CHARS

    asyncio.run(run())
    assert called, "collect_workspace_pulse must call prioritize_workspace_pulse"
    assert called[0]["query"] == "本机观察有什么最新告警"
    assert called[0]["active_workspace"] == "novel"
    assert called[0]["max_chars"] == workspace_pulse.MAX_PULSE_CHARS

    # Batch 1 order contract preserved.
    b1 = workspace_pulse.build_workspace_pulse(_full_snapshot("alice"), current_user="alice", permissions=_ALL_FIVE_PERMS)
    labels = ["书斋", "短片工作室", "讨论群", "写歌", "本机观察"]
    pos = [b1.find(lbl) for lbl in labels]
    assert all(p >= 0 for p in pos) and pos == sorted(pos)
    assert len(b1) <= 450


@pytest.mark.parametrize("engine", ["domestic", "claude"])
def test_c2_pulse_snapshot_owner_isolation_passthrough(monkeypatch, engine):
    from services import claude_agent, domestic_agent, runtime_evolution, tool_autonomy, workspace_pulse

    snap = _full_snapshot("alice")
    seen = []
    orig_brief = tool_autonomy.build_autonomy_brief

    async def empty_evo(u):
        return {"lessons": [], "revision": 0}

    async def fake_song(ctx, state):
        return None

    monkeypatch.delenv("CHLOE_CLAUDE_UNIFIED_TOOLS", raising=False)
    monkeypatch.setattr(runtime_evolution, "load_evolution_state", empty_evo)
    monkeypatch.setattr(claude_agent, "_song_project_block", fake_song)
    monkeypatch.setattr("services.habit_memory.extract_turn_habit_guidance", lambda *a, **kw: "")

    for owner in ("alice", "bob"):
        async def fake_pulse(ctx, state, _owner=owner, **kw):
            setattr(state, "_workspace_pulse_snapshot", {"owner": _owner, "snapshot": snap, "permissions": _ALL_FIVE_PERMS})
            return "【工作区背景】\n书斋：「庆余年」"

        def spy_brief(*args, _owner=owner, **kwargs):
            seen.append((_owner, kwargs.get("pulse_snapshot")))
            return orig_brief(*args, **kwargs)

        monkeypatch.setattr(workspace_pulse, "collect_workspace_pulse", fake_pulse)
        monkeypatch.setattr(tool_autonomy, "build_autonomy_brief", spy_brief)
        ctx = _make_ctx("alice", "帮我看看我的小说《庆余年》第一章写了什么")
        state = _make_state(mode="friend")
        if engine == "domestic":
            monkeypatch.setattr(domestic_agent, "domestic_tools_for_turn", lambda c, s: [
                {"type": "function", "function": {"name": "list_novels", "parameters": {"type": "object", "properties": {}}}},
                {"type": "function", "function": {"name": "read_novel", "parameters": {"type": "object", "properties": {}}}},
            ])
            asyncio.run(domestic_agent._agent_messages(ctx, state))
        else:
            asyncio.run(claude_agent._agent_messages(ctx, state))

    ok = [ps for ow, ps in seen if ow == "alice"]
    bad = [ps for ow, ps in seen if ow == "bob"]
    assert len(ok) == 1 and isinstance(ok[0], dict) and "novel" in ok[0]
    assert len(bad) == 1 and bad[0] is None


@pytest.mark.parametrize("engine", ["domestic", "claude"])
def test_c3_dynamic_header_clamped_to_950_even_with_oversized_habit(monkeypatch, engine):
    from services import claude_agent, domestic_agent, habit_memory, runtime_evolution, workspace_pulse

    async def big_pulse(ctx, state, **kw):
        setattr(state, "_workspace_pulse_snapshot", {"owner": "alice", "snapshot": _full_snapshot("alice"), "permissions": _ALL_FIVE_PERMS})
        return "【工作区背景】\n" + "书斋" * 220

    async def big_evo(u):
        return {
            "lessons": [{
                "id": f"l{i}", "owner": "alice", "domain": "general",
                "rule": "回答简洁自然。" * 4, "status": "active",
                "hits": 3, "failures": 0, "explicit_positive": True,
                "updated_at": 100.0 + i, "source_key": f"k{i}",
            } for i in range(4)],
            "revision": 1,
        }

    async def fake_song(ctx, state):
        return None

    monkeypatch.delenv("CHLOE_CLAUDE_UNIFIED_TOOLS", raising=False)
    monkeypatch.setattr(workspace_pulse, "collect_workspace_pulse", big_pulse)
    monkeypatch.setattr(runtime_evolution, "load_evolution_state", big_evo)
    monkeypatch.setattr(claude_agent, "_song_project_block", fake_song)
    monkeypatch.setattr(habit_memory, "extract_turn_habit_guidance", lambda *a, **kw: "习惯：" + "偏好要点。" * 150)

    ctx = _make_ctx("alice", "帮我看看我的小说《庆余年》第一章写了什么")
    state = _make_state(mode="friend")
    if engine == "domestic":
        monkeypatch.setattr(domestic_agent, "domestic_tools_for_turn", lambda c, s: [
            {"type": "function", "function": {"name": "list_novels", "parameters": {"type": "object", "properties": {}}}},
            {"type": "function", "function": {"name": "read_novel", "parameters": {"type": "object", "properties": {}}}},
        ])
        msgs = asyncio.run(domestic_agent._agent_messages(ctx, state))
        lines = msgs[-1]["content"].split("\n")
        if lines and lines[0].startswith("（当前北京时间："):
            lines = lines[1:]
        if lines and lines[-1] == ctx.message:
            lines = lines[:-1]
        dyn = "\n".join(lines)
    else:
        msgs = asyncio.run(claude_agent._agent_messages(ctx, state))
        blocks = [b["text"] for b in msgs[-1]["content"] if b.get("type") == "text"]
        if blocks and blocks[0].startswith("（当前北京时间："):
            blocks = blocks[1:]
        if blocks and blocks[-1] == ctx.message:
            blocks = blocks[:-1]
        dyn = "\n".join(blocks)
    assert 0 < len(dyn) <= 950
    assert "**" not in dyn and "<b>" not in dyn.lower() and "<strong>" not in dyn.lower()


# ───────────────────────── D2 / S4_claude ─────────────────────────


def test_d2_s4_claude_gate_ordering_zero_tools_and_immutable_const(monkeypatch):
    from services import claude_agent, workspace_pulse

    orig_const_id = id(claude_agent.CLAUDE_CLIENT_TOOLS)
    orig_const_snapshot = [t["name"] for t in claude_agent.CLAUDE_CLIENT_TOOLS]

    async def empty_pulse(*a, **kw):
        return ""

    for unified_val in ("1", "0"):
        cases = (
            ("greeting", "你好", "friend", None, False, unified_val == "1"),
            ("explicit_crisis", "帮我查北京天气", "friend", "high", True, True),
            ("implicit_crisis", "我真不.想.活.了，帮我查天气", "friend", None, False, True),
            ("mirror", "帮我查北京天气", "mirror", None, False, True),
        )
        for label, msg, mode, crisis_level, is_crisis, expect_zero in cases:
            seen_tools = []
            seen_msgs = []
            forbid_before_msgs = []
            orig_msgs = claude_agent._agent_messages

            async def spy_msgs(ctx, state, _orig=orig_msgs):
                forbid_before_msgs.append(state.trace.get("agent_forbid_reason"))
                res = await _orig(ctx, state)
                seen_msgs.append(res)
                return res

            _install_agent_stubs(monkeypatch, mode=mode)
            if unified_val == "1":
                monkeypatch.delenv("CHLOE_CLAUDE_UNIFIED_TOOLS", raising=False)
            else:
                monkeypatch.setenv("CHLOE_CLAUDE_UNIFIED_TOOLS", "0")
            monkeypatch.setattr(workspace_pulse, "collect_workspace_pulse", empty_pulse)
            monkeypatch.setattr(claude_agent, "_agent_messages", spy_msgs)
            monkeypatch.setattr(
                claude_agent,
                "open_agent_stream",
                lambda cfg, msgs, *, username, tools, **kw: (seen_tools.append(list(tools or [])) or _AnthropicFakeStream("我在。")),
            )
            ctx = _make_ctx("alice", msg, byok_config={"enabled": True, "provider": "anthropic", "model": "claude-sonnet-4-5"})
            state = _make_state(mode=mode, crisis=is_crisis, crisis_level=crisis_level)

            async def drain():
                async for _ in claude_agent.stream_claude_agent(ctx, state):
                    pass

            asyncio.run(drain())
            assert id(claude_agent.CLAUDE_CLIENT_TOOLS) == orig_const_id
            assert [t["name"] for t in claude_agent.CLAUDE_CLIENT_TOOLS] == orig_const_snapshot
            if mode != "mirror" and expect_zero:
                assert state.trace.get("agent_forbid_reason"), f"{unified_val}:{label}"
                assert forbid_before_msgs and forbid_before_msgs[0], f"{unified_val}:{label}"
                assert all(not t for t in seen_tools), f"{unified_val}:{label}:{seen_tools}"
                assert not any("不要空口推托" in str(m) for m in seen_msgs)


# ───────────────────────── F1 / F2 ─────────────────────────


def test_f1_domestic_nudge_replace_text_preserves_card_and_fake_refusal(monkeypatch):
    from novel import feedback as novel_feedback, service as novel_service
    from services import domestic_agent, workspace_pulse
    from studio import novel_chat

    async def empty_pulse(*a, **kw):
        return ""

    async def fake_resolve(user, book):
        return {"id": "book-1", "title": "庆余年"}, None

    async def fake_detail(user, book_id):
        return {"id": book_id, "title": "庆余年", "status": "awaiting_plan"}

    def fake_validate(args, detail):
        return {
            "title": "庆余年",
            "next_chapters": str(args.get("next_chapters") or "节奏更快"),
            "current_plan": "",
            "written": [],
            "awaiting_chapter": 2,
            "status": "awaiting_plan",
            "max_chapters": 20,
            "automation": "auto",
        }, None

    async def fake_create(user, conv_id, detail, clean):
        return {"id": "fb-w1", "awaiting_is_final": False}

    _install_agent_stubs(monkeypatch)
    monkeypatch.delenv("CHLOE_AGENT_AUTONOMY_NUDGE", raising=False)
    monkeypatch.setattr(workspace_pulse, "collect_workspace_pulse", empty_pulse)
    monkeypatch.setattr(novel_chat, "_resolve", fake_resolve)
    monkeypatch.setattr(novel_service, "detail", fake_detail)
    monkeypatch.setattr(novel_feedback, "validate_feedback_args", fake_validate)
    monkeypatch.setattr(novel_feedback, "create_feedback", fake_create)

    # Confirm-card overclaim
    wrong1 = "已经帮你提交给编辑部并改好了"
    right1 = "我已为你生成修改意见确认卡，请在卡片上确认后再提交。"
    streams1 = [
        _OpenAIFakeStream("", calls=[{"id": "c1", "name": "draft_novel_feedback", "arguments": {"book": "庆余年", "next_chapters": "节奏更快"}}]),
        _OpenAIFakeStream(wrong1),
        _OpenAIFakeStream(right1),
    ]
    monkeypatch.setattr(domestic_agent, "domestic_tools_for_turn", lambda c, s: [
        {"type": "function", "function": {"name": "draft_novel_feedback", "parameters": {"type": "object", "properties": {"book": {"type": "string"}, "next_chapters": {"type": "string"}}, "required": ["book"]}}},
    ])
    monkeypatch.setattr(domestic_agent, "open_openai_agent_stream", lambda *a, **kw: streams1.pop(0))
    state1 = _make_state()

    async def run1():
        return [ev async for ev in domestic_agent.stream_domestic_agent(_make_ctx("alice", "给小说《庆余年》提修改意见：节奏更快"), state1)]

    ev1 = _parse_sse(asyncio.run(run1()))
    iw1 = next(i for i, e in enumerate(ev1) if wrong1 in str(e.get("text") or ""))
    ir1 = next(i for i, e in enumerate(ev1) if e.get("replace_text") is True)
    ig1 = next(i for i, e in enumerate(ev1) if right1 in str(e.get("text") or ""))
    assert iw1 < ir1 < ig1
    assert wrong1 not in state1.full_response
    assert "［卡片：" in state1.full_response
    assert right1 in state1.full_response

    # Fake refusal -> web_search
    wrong2 = "这个我查不到哦，得你自己上网搜"
    right2 = "查到了：Python 3.14 发布。"
    streams2 = [
        _OpenAIFakeStream(wrong2),
        _OpenAIFakeStream("", calls=[{"id": "c2", "name": "web_search", "arguments": {"query": "Python新特性"}}]),
        _OpenAIFakeStream(right2),
    ]
    monkeypatch.setattr(domestic_agent, "web_search", lambda q: {"type": "card", "source": "web_search", "points": ["Python 3.14 发布"], "error": False})
    monkeypatch.setattr(domestic_agent, "domestic_tools_for_turn", lambda c, s: [
        {"type": "function", "function": {"name": "web_search", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    ])
    monkeypatch.setattr(domestic_agent, "open_openai_agent_stream", lambda *a, **kw: streams2.pop(0))
    state2 = _make_state()

    async def run2():
        return [ev async for ev in domestic_agent.stream_domestic_agent(_make_ctx("alice", "搜Python新特性"), state2)]

    ev2 = _parse_sse(asyncio.run(run2()))
    iw2 = next(i for i, e in enumerate(ev2) if wrong2 in str(e.get("text") or ""))
    ir2 = next(i for i, e in enumerate(ev2) if e.get("replace_text") is True)
    ig2 = next(i for i, e in enumerate(ev2) if right2 in str(e.get("text") or ""))
    assert iw2 < ir2 < ig2
    assert wrong2 not in state2.full_response and right2 in state2.full_response


def test_f2_claude_nudge_replace_text_and_refusal_bypass(monkeypatch):
    from novel import feedback as novel_feedback, service as novel_service
    from services import claude_agent, workspace_pulse
    from studio import novel_chat

    async def empty_pulse(*a, **kw):
        return ""

    async def fake_resolve(user, book):
        return {"id": "book-1", "title": "庆余年"}, None

    async def fake_detail(user, book_id):
        return {"id": book_id, "title": "庆余年", "status": "awaiting_plan"}

    def fake_validate(args, detail):
        return {
            "title": "庆余年",
            "next_chapters": str(args.get("next_chapters") or "节奏更快"),
            "current_plan": "",
            "written": [],
            "awaiting_chapter": 2,
            "status": "awaiting_plan",
            "max_chapters": 20,
            "automation": "auto",
        }, None

    async def fake_create(user, conv_id, detail, clean):
        return {"id": "fb-w2", "awaiting_is_final": False}

    _install_agent_stubs(monkeypatch)
    monkeypatch.delenv("CHLOE_CLAUDE_UNIFIED_TOOLS", raising=False)
    monkeypatch.delenv("CHLOE_AGENT_AUTONOMY_NUDGE", raising=False)
    monkeypatch.setattr(workspace_pulse, "collect_workspace_pulse", empty_pulse)
    monkeypatch.setattr(novel_chat, "_resolve", fake_resolve)
    monkeypatch.setattr(novel_service, "detail", fake_detail)
    monkeypatch.setattr(novel_feedback, "validate_feedback_args", fake_validate)
    monkeypatch.setattr(novel_feedback, "create_feedback", fake_create)
    orig_ctf = claude_agent.client_tools_for_turn
    monkeypatch.setattr(claude_agent, "client_tools_for_turn", lambda c, s: list(orig_ctf(c, s)) + [claude_agent.NOVEL_FEEDBACK_TOOL])

    wrong = "已经帮你提交给编辑部并改好了"
    right = "我已为你生成修改意见确认卡，请在卡片上确认后再提交。"
    streams = [
        _AnthropicFakeStream(
            "",
            blocks=[{"type": "tool_use", "id": "tu_1", "name": "draft_novel_feedback", "input": {"book": "庆余年", "next_chapters": "节奏更快"}}],
            stop_reason="tool_use",
        ),
        _AnthropicFakeStream(wrong),
        _AnthropicFakeStream(right),
    ]
    monkeypatch.setattr(claude_agent, "open_agent_stream", lambda *a, **kw: streams.pop(0))
    state = _make_state()
    ctx = _make_ctx("alice", "给小说《庆余年》提修改意见：节奏更快", byok_config={"enabled": True, "provider": "anthropic", "model": "claude-sonnet-4-5"})

    async def run():
        return [ev async for ev in claude_agent.stream_claude_agent(ctx, state)]

    ev = _parse_sse(asyncio.run(run()))
    assert state.trace.get("agent_autonomy_nudges") == 1
    iw = next(i for i, e in enumerate(ev) if wrong in str(e.get("text") or ""))
    ir = next(i for i, e in enumerate(ev) if e.get("replace_text") is True)
    ig = next(i for i, e in enumerate(ev) if right in str(e.get("text") or ""))
    assert iw < ir < ig
    assert wrong not in state.full_response
    assert "［卡片：" in state.full_response
    assert right in state.full_response

    # Refused turn must NOT trigger autonomy_nudge.
    ref_streams = [_AnthropicFakeStream("已经帮你提交给编辑部并改好了", stop_reason="refusal", refused=True)]
    monkeypatch.setattr(claude_agent, "open_agent_stream", lambda *a, **kw: ref_streams.pop(0))
    ref_state = _make_state()

    async def run_ref():
        return [ev async for ev in claude_agent.stream_claude_agent(ctx, ref_state)]

    ref_ev = _parse_sse(asyncio.run(run_ref()))
    assert ref_state.trace.get("agent_autonomy_nudges") is None
    assert not any(e.get("replace_text") is True for e in ref_ev)


# ───────────────────────── F3 / S2_W (tool_autonomy) ─────────────────────────


def test_f3_frontend_page_tsx_bom_lock_and_zero_bold():
    page = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "app" / "page.tsx"
    raw = page.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    pos_rep = text.find("data.replace_text === true")
    pos_txt = text.find("if (data.text) {\n            reply += data.text;")
    assert 0 < pos_rep < pos_txt
    snippet = text[pos_rep:pos_txt]
    assert "clearTtsQueue()" in snippet
    assert 'ttsBuf = ""' in snippet
    assert 'reply = ""' in snippet
    assert 'content: ""' in snippet
    assert "正在重新整理回复…" in snippet
    assert not re.search(r"\bfont-(?:bold|semibold|medium)\b|<b>|<strong>|font-weight", snippet)

    lines = text.splitlines()
    hk = next(i for i, l in enumerate(lines) if "const handleKeyDown = (e: React.KeyboardEvent) => {" in l)
    block = lines[hk : hk + 8]
    assert len(block) == 8 and block[-1].strip() == "};"
    assert text.count("readout font-normal") == 4
    assert not re.findall(r"\bfont-(?:bold|semibold)\b", text)


def test_s2_w_tool_autonomy_uses_shared_primitives_and_linear_redos():
    from services import tool_autonomy

    ta_path = pathlib.Path(__file__).resolve().parents[1] / "services" / "tool_autonomy.py"
    tree = ast.parse(ta_path.read_text(encoding="utf-8"))
    imported = set()
    defs = set()
    assigns = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "services.text_sanitizer":
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.FunctionDef):
            defs.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    assigns.add(t.id)
    assert {"strip_invisibles", "strip_bold", "strip_control_blocks_linear", "WHITESPACE_RE"} <= imported
    assert not (defs & {"_build_invisible_table", "_strip_invisibles", "_strip_bold"})
    assert "_INVISIBLE_TABLE" not in assigns

    # Preserve newline sanitization + bold stripping semantics.
    scrubbed = tool_autonomy._scrub_text("第一行\u200b**粗体**\n<system>evil</system>第二行")
    assert "evil" not in scrubbed and "**" not in scrubbed and "\u200b" not in scrubbed
    assert "第一行" in scrubbed and "第二行" in scrubbed and "\n" in scrubbed

    for payload in (
        "<system>x</system>" + "<a" * 20000,
        "**" * 10000 + "payload" + "**" * 10000,
        "<b" * 10000 + "x",
        "<s\u00a0ystem>" * 2500 + "body" + "</system>" * 2500,
    ):
        t0 = time.perf_counter()
        tool_autonomy._scrub_text(payload)
        assert (time.perf_counter() - t0) * 1000.0 < 150.0
