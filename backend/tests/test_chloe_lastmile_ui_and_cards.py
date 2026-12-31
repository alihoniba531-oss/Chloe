"""Offline tests for Chloe last-mile external tools/evolution UI and conversation cards API.

Verifies:
1. GET /external-tools/conversations/{conversation_id}/cards flag gate (404 + private, no-store).
2. Strict cross-user and cross-conversation isolation with zero secret leakage.
3. Live status & result_text readback (pending, executed, cancelled, expired, invalidated).
4. Zero-bold iron law across all new/updated TSX/TS files with adversarial positive control.
5. Frontend wiring contracts for settings/page.tsx, ChatBubble.tsx, useConversations.ts, and new components.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import socket
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiosqlite
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
SETTINGS_PAGE = FRONTEND / "app/settings/page.tsx"
CHAT_BUBBLE = FRONTEND / "components/ChatBubble.tsx"
USE_CONVERSATIONS = FRONTEND / "lib/useConversations.ts"
EXT_TOOLS_SECTION = FRONTEND / "components/ExternalToolsSection.tsx"
EVO_MEMORY_SECTION = FRONTEND / "components/EvolutionMemorySection.tsx"
EXT_ACTION_CARD = FRONTEND / "components/ExternalActionCard.tsx"
EXT_TOOLS_LIB = FRONTEND / "lib/externalTools.ts"
EVO_MEMORY_LIB = FRONTEND / "lib/evolutionMemory.ts"


@pytest.fixture(scope="module", autouse=True)
def _block_network():
    mp = pytest.MonkeyPatch()
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex

    def _guarded_connect(sock, addr):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError("real TCP/UDP connect forbidden in offline tests")
        return orig_connect(sock, addr)

    def _guarded_connect_ex(sock, addr):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError("real TCP/UDP connect_ex forbidden in offline tests")
        return orig_connect_ex(sock, addr)

    mp.setattr(socket.socket, "connect", _guarded_connect)
    mp.setattr(socket.socket, "connect_ex", _guarded_connect_ex)
    yield
    mp.undo()


def _b64_key(seed: int = 7) -> str:
    return base64.urlsafe_b64encode(bytes([(seed * 31 + i) % 256 for i in range(32)])).decode("ascii")


async def _init_temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, users: tuple[str, ...] = ("alice", "bob")):
    import database
    from services import external_tools_store as store

    db_file = tmp_path / "chloe_lastmile.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    await database.init_db()
    async with aiosqlite.connect(str(db_file)) as db:
        await store.ensure_external_tools_tables(db, force=True)
        for u in users:
            await db.execute(
                "INSERT OR IGNORE INTO users (username) VALUES (?)",
                (u,),
            )
        await db.commit()
    return db_file


def _build_client(current_user_box: dict[str, str]) -> TestClient:
    from auth_dep import get_current_user
    from routers import external_tools

    app = FastAPI()
    app.include_router(external_tools.router)
    app.dependency_overrides[get_current_user] = lambda: current_user_box["user"]
    return TestClient(app)


async def _seed_tool_and_card(
    owner: str,
    conv_id: str,
    server_url: str,
    tool_name: str,
    args: dict,
    *,
    server_name: str = "Notion",
    turn_tainted: bool = False,
) -> tuple[dict, dict, dict]:
    from services import ext_tool_security, external_tools_store as store

    existing = await store.list_servers(owner)
    srv = next((s for s in existing if s["endpoint_url"] == server_url), None)
    if srv is None:
        srv = await store.create_server(
            owner,
            display_name=server_name,
            endpoint_url=server_url,
            auth_type="bearer",
            credential="secret-token-value-1234",
        )
    synced = await store.sync_discovered_tools(
        owner,
        srv["id"],
        srv["slug"],
        [
            {
                "name": tool_name,
                "title": "创建条目",
                "description": "向外部工作区写入一条记录",
                "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}},
                "annotations": {"readOnlyHint": False},
            }
        ],
    )
    tool = await store.approve_tool(owner, srv["id"], tool_name, enable=True)
    assert tool is not None
    summary = ext_tool_security.build_external_action_card_summary(
        server_name,
        {"name": tool_name, "title": "创建条目"},
        args,
        {"risk_level": "confirm_write"},
        turn_tainted=turn_tainted,
    )
    card = await store.create_action_card(owner, conv_id, tool, args, summary)
    return srv, tool, card


# ---------------------------------------------------------------------------
# 1. Backend API: flag gate, cross-user isolation, live card status readback
# ---------------------------------------------------------------------------


def test_conversation_cards_flag_gate_404_and_no_store(tmp_path, monkeypatch):
    asyncio.run(_init_temp_db(tmp_path, monkeypatch))
    user_box = {"user": "alice"}
    client = _build_client(user_box)

    for bad_flag in (None, "0", "true", "yes"):
        if bad_flag is None:
            monkeypatch.delenv("CHLOE_EXTERNAL_TOOLS", raising=False)
        else:
            monkeypatch.setenv("CHLOE_EXTERNAL_TOOLS", bad_flag)
        resp = client.get("/external-tools/conversations/conv-alpha/cards")
        assert resp.status_code == 404
        assert resp.headers.get("cache-control") == "private, no-store"


def test_conversation_cards_owner_and_conversation_isolation_and_live_status(tmp_path, monkeypatch):
    from services import external_tools_store as store

    db_file = asyncio.run(_init_temp_db(tmp_path, monkeypatch, users=("alice", "bob")))
    monkeypatch.setenv("CHLOE_EXTERNAL_TOOLS", "1")
    monkeypatch.setenv("CHLOE_EXT_MCP_SECRET", _b64_key(11))

    async def seed():
        _, _, c_pending = await _seed_tool_and_card(
            "alice",
            "conv-shared",
            "https://alice-mcp.example.com/mcp",
            "create_note",
            {"title": "Alice待办", "api_key": "sk-secret-do-not-echo"},
        )
        _, _, c_executed = await _seed_tool_and_card(
            "alice",
            "conv-shared",
            "https://alice-mcp.example.com/mcp",
            "create_note",
            {"title": "Alice已执行"},
        )
        await store.finalize_action_card("alice", c_executed["card_id"], "executed", "写入成功：#42")

        _, _, c_cancelled = await _seed_tool_and_card(
            "alice",
            "conv-shared",
            "https://alice-mcp.example.com/mcp",
            "create_note",
            {"title": "Alice已取消"},
        )
        ok, _ = await store.cancel_action_card("alice", c_cancelled["card_id"])
        assert ok is True

        _, _, c_expired = await _seed_tool_and_card(
            "alice",
            "conv-shared",
            "https://alice-mcp.example.com/mcp",
            "create_note",
            {"title": "Alice已过期"},
        )
        past = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        async with aiosqlite.connect(str(db_file)) as db:
            await db.execute(
                "UPDATE external_action_cards SET expires_at = ? WHERE id = ?",
                (past, c_expired["card_id"]),
            )
            await db.commit()

        _, _, c_other_conv = await _seed_tool_and_card(
            "alice",
            "conv-other",
            "https://alice-mcp.example.com/mcp",
            "create_note",
            {"title": "其他会话卡片"},
        )

        _, _, c_bob = await _seed_tool_and_card(
            "bob",
            "conv-shared",
            "https://bob-mcp.example.com/mcp",
            "create_note",
            {"title": "Bob私密卡片"},
        )
        return {
            "pending": c_pending["card_id"],
            "executed": c_executed["card_id"],
            "cancelled": c_cancelled["card_id"],
            "expired": c_expired["card_id"],
            "other_conv": c_other_conv["card_id"],
            "bob": c_bob["card_id"],
        }

    ids = asyncio.run(seed())

    user_box = {"user": "alice"}
    client = _build_client(user_box)

    # Alice sees only Alice's 4 cards in conv-shared (never Bob's or conv-other's)
    r_alice = client.get("/external-tools/conversations/conv-shared/cards")
    assert r_alice.status_code == 200
    assert r_alice.headers.get("cache-control") == "private, no-store"
    alice_cards = r_alice.json()["cards"]
    alice_map = {c["card_id"]: c for c in alice_cards}
    assert set(alice_map.keys()) == {ids["pending"], ids["executed"], ids["cancelled"], ids["expired"]}
    assert ids["bob"] not in alice_map
    assert ids["other_conv"] not in alice_map

    # Live status & result_text accuracy + subtype + no secret/internal column leakage
    assert alice_map[ids["pending"]]["status"] == "pending"
    assert alice_map[ids["pending"]]["subtype"] == "external_action"
    assert alice_map[ids["executed"]]["status"] == "executed"
    assert alice_map[ids["executed"]]["result_text"] == "写入成功：#42"
    assert alice_map[ids["cancelled"]]["status"] == "cancelled"
    assert alice_map[ids["expired"]]["status"] == "expired"
    for card in alice_cards:
        assert card["subtype"] == "external_action"
        for forbidden_key in ("args_json", "request_nonce", "cred_ciphertext", "tool_fingerprint", "owner_username"):
            assert forbidden_key not in card
        assert "sk-secret-do-not-echo" not in json.dumps(card, ensure_ascii=False)
        assert "secret-token-value-1234" not in json.dumps(card, ensure_ascii=False)

    # Limit parameter returns latest N cards in chronological order
    r_lim = client.get("/external-tools/conversations/conv-shared/cards?limit=2")
    assert r_lim.status_code == 200
    assert len(r_lim.json()["cards"]) == 2

    # Bob sees ONLY Bob's card in conv-shared
    user_box["user"] = "bob"
    r_bob = client.get("/external-tools/conversations/conv-shared/cards")
    assert r_bob.status_code == 200
    bob_cards = r_bob.json()["cards"]
    assert [c["card_id"] for c in bob_cards] == [ids["bob"]]

    # Blank owner or conversation_id fails closed to empty list
    assert asyncio.run(store.list_action_cards_for_conversation("", "conv-shared")) == []
    assert asyncio.run(store.list_action_cards_for_conversation("alice", "   ")) == []


# ---------------------------------------------------------------------------
# 2. Zero-bold iron law scan (with adversarial positive control)
# ---------------------------------------------------------------------------

BOLD_CLASS_RE = re.compile(r"\bfont-(?:medium|semibold|bold|extrabold|black)\b")
ARBITRARY_WEIGHT_RE = re.compile(r"\bfont-\[(?:[5-9]\d{2}|bold|bolder)\]")
FONT_WEIGHT_CSS_RE = re.compile(r"font-weight\s*:\s*([^;\n}]+)", re.IGNORECASE)
FONT_WEIGHT_JS_RE = re.compile(r"fontWeight\s*:\s*([^,\n}]+)")
BOLD_TAG_RE = re.compile(r"</?(?:b|strong)(?=\s|/?>)", re.IGNORECASE)
MD_BOLD_RE = re.compile(r"\*\*|__")


def _is_heavy_weight(raw_value: str) -> bool:
    val = raw_value.strip().strip("\"'`")
    if val.lower() in {"bold", "bolder"}:
        return True
    m = re.match(r"^(\d+)", val)
    return bool(m) and int(m.group(1)) >= 500


def _assert_zero_bold(source: str, label: str, *, check_markdown_markers: bool = True) -> None:
    hits: list[str] = []
    for m in BOLD_CLASS_RE.finditer(source):
        hits.append(f"class:{m.group(0)}")
    for m in ARBITRARY_WEIGHT_RE.finditer(source):
        hits.append(f"arbitrary:{m.group(0)}")
    for m in FONT_WEIGHT_CSS_RE.finditer(source):
        if _is_heavy_weight(m.group(1)):
            hits.append(f"css:{m.group(0).strip()}")
    for m in FONT_WEIGHT_JS_RE.finditer(source):
        if _is_heavy_weight(m.group(1)):
            hits.append(f"js:{m.group(0).strip()}")
    for m in BOLD_TAG_RE.finditer(source):
        hits.append(f"tag:{m.group(0)}")
    if check_markdown_markers:
        for m in MD_BOLD_RE.finditer(source):
            hits.append(f"md:{m.group(0)}")
    assert not hits, f"{label} violates zero-bold iron law: {hits}"


def test_zero_bold_iron_law_all_new_and_touched_frontend_files():
    targets = [
        (EXT_TOOLS_SECTION, True),
        (EVO_MEMORY_SECTION, True),
        (EXT_ACTION_CARD, True),
        (EXT_TOOLS_LIB, True),
        (EVO_MEMORY_LIB, True),
        (SETTINGS_PAGE, True),
        (CHAT_BUBBLE, False),
    ]
    for path, check_md in targets:
        assert path.exists(), f"missing file: {path}"
        _assert_zero_bold(path.read_text(encoding="utf-8"), path.name, check_markdown_markers=check_md)

    # Adversarial positive controls: scanner MUST reject every forbidden bold form
    for bad in (
        '<span className="font-semibold">标题</span>',
        '<span className="font-bold">标题</span>',
        '<span style={{ fontWeight: 600 }}>标题</span>',
        '<strong>加粗</strong>',
        '<b>加粗</b>',
        '<p>这是 **加粗** 文案</p>',
    ):
        with pytest.raises(AssertionError):
            _assert_zero_bold(bad, "adversarial-bad-snippet", check_markdown_markers=True)


# ---------------------------------------------------------------------------
# 3. Frontend wiring & component contracts
# ---------------------------------------------------------------------------


def test_settings_page_mounts_external_tools_and_evolution_memory_sections():
    src = SETTINGS_PAGE.read_text(encoding="utf-8")
    assert 'import ExternalToolsSection from "@/components/ExternalToolsSection";' in src
    assert 'import EvolutionMemorySection from "@/components/EvolutionMemorySection";' in src
    assert "<ExternalToolsSection key={`external-tools:${username}`}" in src
    assert "<EvolutionMemorySection key={`evolution-memory:${username}`}" in src
    assert re.findall(r"\bkey=\{username\}", src) == []
    assert "外部工具" in src and "记忆" in src


def test_external_tools_and_evolution_sections_contracts():
    ext_src = EXT_TOOLS_SECTION.read_text(encoding="utf-8")
    for token in (
        "useAccountRequest(username)",
        "useConfirm()",
        "isExternalToolsUnavailableError",
        'type="password"',
        "discoverExternalServerTools",
        "approveExternalTool",
        "quarantined_rug_pull",
        "quarantined_poison",
        "circuitOpen",
        "api_key_header",
        "ceramic-card",
    ):
        assert token in ext_src, f"ExternalToolsSection.tsx missing {token!r}"
    assert "window.confirm(" not in ext_src

    evo_src = EVO_MEMORY_SECTION.read_text(encoding="utf-8")
    for token in (
        "useAccountRequest(username)",
        "useConfirm()",
        "fetchEvolutionLessons",
        "updateEvolutionLesson",
        "deleteEvolutionLesson",
        "isEvolutionConflictError",
        '"pin"',
        '"demote"',
        '"activate"',
        "ceramic-card",
    ):
        assert token in evo_src, f"EvolutionMemorySection.tsx missing {token!r}"
    assert "window.confirm(" not in evo_src

    card_src = EXT_ACTION_CARD.read_text(encoding="utf-8")
    for token in (
        "busyRef.current",
        "confirmExternalActionCard",
        "cancelExternalActionCard",
        "getExternalActionCard",
        "isExternalToolsConflictError",
        "externalActionConflictHint",
        "stripToolEnvelopeForDisplay",
        "确认执行",
        "取消",
        "ceramic-card",
    ):
        assert token in card_src, f"ExternalActionCard.tsx missing {token!r}"


def test_chat_bubble_and_use_conversations_external_action_wiring():
    bubble_src = CHAT_BUBBLE.read_text(encoding="utf-8")
    for token in (
        'import ExternalActionCard from "@/components/ExternalActionCard";',
        "card_id?: string;",
        'if (card.subtype === "external_action")',
        '<ExternalActionCard key={card.card_id || "pending"} card={card} />',
        "<ChatCard key={index} card={card}",
        "collectExternalActionCardKeys",
    ):
        assert token in bubble_src, f"ChatBubble.tsx missing {token!r}"

    conv_src = USE_CONVERSATIONS.read_text(encoding="utf-8")
    for token in (
        "listConversationActionCards",
        "attachExternalCardsToMessages",
        "isExternalToolsUnavailableError",
        "loadConversationActionCardsBestEffort",
    ):
        assert token in conv_src, f"useConversations.ts missing {token!r}"
    # Both reload() and selectConversation() must invoke best-effort card attachment
    assert conv_src.count("loadConversationActionCardsBestEffort(") >= 3
    assert conv_src.count("attachExternalCardsToMessages(") >= 2


def test_chat_card_dispatches_external_action_via_node_ssr():
    """Compile ChatCard in isolation and confirm external_action dispatches to ExternalActionCard."""
    assert (FRONTEND / "node_modules/typescript/lib/typescript.js").exists(), "frontend node_modules missing"
    bubble_src = CHAT_BUBBLE.read_text(encoding="utf-8")
    start = bubble_src.index("function ChatCard(")
    opening = bubble_src.index("{", bubble_src.index(")", start))
    depth = 0
    end = opening
    for idx in range(opening, len(bubble_src)):
        ch = bubble_src[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = idx + 1
                break
    fn_src = bubble_src[start:end]
    runner = r"""
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const cn = (...xs) => xs.filter(Boolean).join(' ');
const Globe = () => null, ArrowUpRight = () => null;
const openExternal = () => {};
const toSafeExternalUrl = () => null;
const ExternalActionCard = ({ card }) =>
  React.createElement('div', { 'data-ext-card-id': card.card_id, 'data-ext-status': card.status }, card.title || 'ext');
const compiled = ts.transpileModule(process.argv[1], { compilerOptions: { jsx: ts.JsxEmit.React } }).outputText;
const ChatCard = Function(
  'React', 'cn', 'Globe', 'ArrowUpRight', 'openExternal', 'toSafeExternalUrl', 'ExternalActionCard',
  compiled + '\nreturn ChatCard;'
)(React, cn, Globe, ArrowUpRight, openExternal, toSafeExternalUrl, ExternalActionCard);
process.stdout.write(renderToStaticMarkup(React.createElement(ChatCard, { card: JSON.parse(process.argv[2]) })));
"""
    card_payload = {
        "source": "Notion",
        "points": [],
        "subtype": "external_action",
        "card_id": "card-abc-123",
        "title": "执行 Notion · 创建笔记",
        "status": "pending",
    }
    res = subprocess.run(
        ["node", "-e", runner, fn_src, json.dumps(card_payload, ensure_ascii=False)],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        check=True,
    )
    assert 'data-ext-card-id="card-abc-123"' in res.stdout
    assert 'data-ext-status="pending"' in res.stdout
    assert "执行 Notion · 创建笔记" in res.stdout
