"""Offline contract tests for Track E: general passthrough, slot conflicts, pure negatives, /me/evolution, and sanitizer dedupe."""
from __future__ import annotations

import ast
import asyncio
import sys
import time
from pathlib import Path
from unittest.mock import patch

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import database
from services import context_resolver, habit_memory, runtime_evolution, text_sanitizer


def _seed_user_sync(usernames: list[str]) -> None:
    async def _run():
        await database.init_db()
        for u in usernames:
            await database.get_or_create_user(u)

    asyncio.run(_run())


def test_e1_general_passthrough_and_permission_gate():
    lesson = [
        {
            "id": "lg_1",
            "owner": "alice",
            "domain": "general",
            "kind": "preference",
            "rule": "回答先给结论",
            "status": "active",
            "hits": 2,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 100.0,
            "source_key": "pref:general:first",
        }
    ]
    for hint in ("novel", "info", "hot_topics", "studio"):
        out = runtime_evolution.render_evolved_guidance(
            lesson,
            user_id="alice",
            domain_hints=[hint],
            permissions={"base": True, "novel": True, "studio": True},
        )
        assert "回答先给结论" in out["guidance"], f"filtered for {hint}: {out}"

    # Default-deny still blocks general when base permission is missing.
    denied = runtime_evolution.render_evolved_guidance(
        lesson,
        user_id="alice",
        domain_hints=["novel"],
        permissions={"novel": True},
    )
    assert denied["guidance"] == ""


def test_e2_exact_domain_ranks_before_general_and_preserves_tiebreakers():
    lessons = [
        {
            "id": "lg_gen_hot",
            "owner": "alice",
            "domain": "general",
            "kind": "preference",
            "rule": "先给简短结论",
            "status": "active",
            "hits": 10,
            "failures": 0,
            "explicit_positive": True,
            "pinned": True,
            "updated_at": 500.0,
            "source_key": "pref:general:gen",
        },
        {
            "id": "lg_nov_old",
            "owner": "alice",
            "domain": "novel",
            "kind": "preference",
            "rule": "小说分析先列人物关系",
            "status": "active",
            "hits": 2,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 100.0,
            "source_key": "pref:novel:rel",
        },
        {
            "id": "lg_nov_high",
            "owner": "alice",
            "domain": "novel",
            "kind": "preference",
            "rule": "小说章节先核对时间线",
            "status": "active",
            "hits": 6,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 150.0,
            "source_key": "pref:novel:time",
        },
    ]
    out = runtime_evolution.render_evolved_guidance(
        lessons,
        user_id="alice",
        domain_hints=["novel"],
        permissions={"base": True, "novel": True},
    )
    g = out["guidance"]
    p_nov_high = g.find("小说章节先核对时间线")
    p_nov_old = g.find("小说分析先列人物关系")
    p_gen = g.find("先给简短结论")
    assert 0 <= p_nov_high < p_nov_old < p_gen, g


def test_b1_slot_conflict_demotes_old_and_handles_legacy_and_same_value(tmp_path, monkeypatch):
    db_file = tmp_path / "b1.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    _seed_user_sync(["alice", "bob"])

    async def scenario():
        # Bob has a hot_topics B站 lesson that Alice must never affect.
        bob_lesson = {
            "id": "lsn_bob_bili",
            "owner": "bob",
            "domain": "hot_topics",
            "kind": "preference",
            "slot": "hot_topics_source",
            "rule": "看热榜优先看B站",
            "status": "active",
            "hits": 2,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 100.0,
            "source_key": "pref:hot_topics:bob_bili",
        }
        assert await runtime_evolution.save_evolution_state("bob", {"lessons": [bob_lesson]}, expected_revision=0) is True

        # Turn 1: Alice prefers B站 + alias repair rule (A3).
        assert await runtime_evolution.record_turn_evolution(
            "alice",
            user_message="以后看热榜优先看B站",
            assistant_text="好的",
            tool_trace=[{"tool": "get_hot_topics", "orig_tool": "hot_topics", "repaired_to": "get_hot_topics", "repairs": ["alias:hot_topics->get_hot_topics"], "ok": True}],
            permissions={"base": True},
        ) is True
        s1 = await runtime_evolution.load_evolution_state("alice")
        bili_1 = [x for x in s1["lessons"] if "B站" in x["rule"] and x["status"] == "active"]
        assert bili_1 and bili_1[0].get("slot") == "hot_topics_source"
        assert any("别名hot_topics归一化为get_hot_topics" in x["rule"] for x in s1["lessons"])

        # Same slot, same value must NOT demote existing B站 preference.
        same = runtime_evolution.distill_lessons_from_trace(
            "alice",
            "以后查热榜优先看B站",
            [{"tool": "get_hot_topics", "ok": True}],
            existing_lessons=s1["lessons"],
            now_ts=200.0,
        )
        assert not any(ev.get("outcome") == "correction" for ev in same["candidates"])

        # Turn 2: Alice switches to 微博 -> old B站 demoted in same transaction, new 微博 active without lingering B站.
        assert await runtime_evolution.record_turn_evolution(
            "alice",
            user_message="以后别看B站了，优先看微博",
            assistant_text="好的",
            tool_trace=[{"tool": "get_hot_topics", "ok": True}],
            permissions={"base": True},
        ) is True
        s2 = await runtime_evolution.load_evolution_state("alice")
        assert not any("B站" in x["rule"] and "微博" not in x["rule"] and x["status"] == "active" for x in s2["lessons"])
        assert any("B站" in x["rule"] and x["status"] == "demoted" for x in s2["lessons"])
        weibo_active = [x for x in s2["lessons"] if "微博" in x["rule"] and x["status"] == "active"]
        assert weibo_active and weibo_active[0].get("slot") == "hot_topics_source"
        # A3 arg_repair rule was NOT falsely demoted by slot conflict.
        assert any("别名hot_topics归一化为get_hot_topics" in x["rule"] and x["status"] != "demoted" for x in s2["lessons"])

        rendered = runtime_evolution.render_evolved_guidance(
            s2["lessons"],
            user_id="alice",
            domain_hints=["hot_topics"],
            permissions={"base": True},
        )
        assert "微博" in rendered["guidance"] and "B站" not in rendered["guidance"]

        # Bob's lesson remains intact & active.
        bob_after = await runtime_evolution.load_evolution_state("bob")
        assert bob_after["lessons"][0]["status"] == "active"

        # Legacy record without slot field still participates in slot conflict detection.
        legacy_zhihu = {
            "id": "lsn_legacy_zh",
            "owner": "alice",
            "domain": "hot_topics",
            "kind": "preference",
            "rule": "看热榜优先看知乎",
            "status": "active",
            "hits": 2,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 50.0,
            "source_key": "pref:hot_topics:legacy_zh",
        }
        d_legacy = runtime_evolution.distill_lessons_from_trace(
            "alice",
            "以后看热榜优先看抖音",
            [{"tool": "get_hot_topics", "ok": True}],
            existing_lessons=[legacy_zhihu],
            now_ts=300.0,
        )
        u_legacy = runtime_evolution.update_lesson_store([legacy_zhihu], d_legacy["candidates"], user_id="alice", now_ts=300.0)
        assert "lsn_legacy_zh" in u_legacy["demoted_ids"]
        assert any("抖音" in x["rule"] and x["status"] == "active" for x in u_legacy["lessons"])

        # Positive replacement without _PREFER_EXTRACT_RE keyword in clause 2.
        brief_old = {
            "id": "lsn_brief",
            "owner": "alice",
            "domain": "general",
            "kind": "preference",
            "slot": "tone_brevity",
            "rule": "回答简短",
            "status": "active",
            "hits": 2,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 100.0,
            "source_key": "pref:general:brief",
        }
        d_flip = runtime_evolution.distill_lessons_from_trace(
            "alice",
            "别再用简短回答了，以后详细一点",
            [],
            existing_lessons=[brief_old],
            now_ts=400.0,
        )
        u_flip = runtime_evolution.update_lesson_store([brief_old], d_flip["candidates"], user_id="alice", now_ts=400.0)
        assert "lsn_brief" in u_flip["demoted_ids"]
        assert any("详细" in x["rule"] and x["status"] == "active" for x in u_flip["lessons"])

    asyncio.run(scenario())


def test_b2_pure_negative_demotes_matching_without_storing_negative_rule(tmp_path, monkeypatch):
    db_file = tmp_path / "b2.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    _seed_user_sync(["alice"])

    async def scenario():
        seed_brief = {
            "id": "lsn_brief_old",
            "owner": "alice",
            "domain": "general",
            "kind": "preference",
            "slot": "tone_brevity",
            "rule": "回答简短",
            "status": "active",
            "hits": 2,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 100.0,
            "source_key": "pref:general:tone_brief",
        }
        assert await runtime_evolution.save_evolution_state("alice", {"lessons": [seed_brief]}, expected_revision=0) is True

        # Mismatched polarity ("不要这么长" targets detailed, not brief) must NOT demote brief or store negative.
        assert await runtime_evolution.record_turn_evolution(
            "alice",
            user_message="不要这么长",
            assistant_text="好的",
            tool_trace=[],
            permissions={"base": True},
        ) is False
        s_unchanged = await runtime_evolution.load_evolution_state("alice")
        assert s_unchanged["lessons"][0]["status"] == "active"

        # Matching pure negative demotes brief lesson and persists even with zero positive candidates.
        assert await runtime_evolution.record_turn_evolution(
            "alice",
            user_message="别再用简短回答了",
            assistant_text="好的，以后详细些",
            tool_trace=[],
            permissions={"base": True},
        ) is True
        s_after = await runtime_evolution.load_evolution_state("alice")
        assert len(s_after["lessons"]) == 1
        assert s_after["lessons"][0]["id"] == "lsn_brief_old"
        assert s_after["lessons"][0]["status"] == "demoted"

        # Unmatched pure negative stores nothing.
        d_unmatched = runtime_evolution.distill_lessons_from_trace(
            "alice",
            "不要再推荐冷门工具了",
            [],
            existing_lessons=s_after["lessons"],
            now_ts=200.0,
        )
        assert d_unmatched["candidates"] == []

        # Forget anaphora demotes newest active/tentative preference only.
        seed_fmt = {
            "id": "lsn_fmt",
            "owner": "alice",
            "domain": "general",
            "kind": "preference",
            "slot": "output_format",
            "rule": "默认分点列出",
            "status": "active",
            "hits": 2,
            "failures": 0,
            "explicit_positive": True,
            "updated_at": 300.0,
            "source_key": "pref:general:fmt",
        }
        d_forget = runtime_evolution.distill_lessons_from_trace(
            "alice",
            "忘掉那个偏好",
            [],
            existing_lessons=[seed_fmt],
            now_ts=350.0,
        )
        assert [ev.get("id") for ev in d_forget["candidates"]] == ["lsn_fmt"]
        assert d_forget["candidates"][0]["outcome"] == "correction"

        # Pure negative via feedback param also demotes matching rule.
        d_fb = runtime_evolution.distill_lessons_from_trace(
            "alice",
            "讲讲量子计算",
            [],
            feedback="别再用简短回答了",
            existing_lessons=[seed_brief],
            now_ts=360.0,
        )
        assert [ev.get("id") for ev in d_fb["candidates"]] == ["lsn_brief_old"]
        assert d_fb["candidates"][0]["outcome"] == "correction"

        # Mirror & crisis stay silent.
        assert runtime_evolution.distill_lessons_from_trace(
            "alice", "别再用简短回答了", [], existing_lessons=[seed_brief], mode="mirror", now_ts=370.0
        )["candidates"] == []
        assert runtime_evolution.distill_lessons_from_trace(
            "alice", "我不想活了，别再用简短回答了", [], existing_lessons=[seed_brief], now_ts=380.0
        )["crisis_suppressed"] is True

    asyncio.run(scenario())


def test_b3_me_evolution_api_isolation_actions_and_conflict(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import main
    import studio.scheduler

    db_file = tmp_path / "b3.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    monkeypatch.setenv("DEV_MODE", "1")
    _seed_user_sync(["alice", "bob"])

    a_lesson = {
        "id": "lsn_alice_1",
        "owner": "alice",
        "domain": "general",
        "kind": "preference",
        "rule": "先给结论",
        "status": "active",
        "hits": 2,
        "failures": 0,
        "explicit_positive": True,
        "updated_at": 100.0,
        "source_key": "pref:general:a1",
    }
    b_lesson = {
        "id": "lsn_bob_1",
        "owner": "bob",
        "domain": "general",
        "kind": "preference",
        "rule": "分点列举",
        "status": "active",
        "hits": 2,
        "failures": 0,
        "explicit_positive": True,
        "updated_at": 100.0,
        "source_key": "pref:general:b1",
    }
    asyncio.run(runtime_evolution.save_evolution_state("alice", {"lessons": [a_lesson]}, expected_revision=0))
    asyncio.run(runtime_evolution.save_evolution_state("bob", {"lessons": [b_lesson]}, expected_revision=0))

    async def idle_scheduler():
        await asyncio.Event().wait()

    with patch.object(studio.scheduler, "run_scheduler", idle_scheduler):
        with TestClient(main.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000), raise_server_exceptions=False) as client:
            r_get = client.get("/me/evolution", headers={"X-Dev-User": "alice"})
            assert r_get.status_code == 200
            data = r_get.json()
            assert data["username"] == "alice"
            assert [l["id"] for l in data["lessons"]] == ["lsn_alice_1"]

            # Cross-user and missing IDs return 404.
            assert client.delete("/me/evolution/lessons/lsn_bob_1", headers={"X-Dev-User": "alice"}).status_code == 404
            assert client.patch("/me/evolution/lessons/lsn_bob_1", json={"action": "demote"}, headers={"X-Dev-User": "alice"}).status_code == 404
            assert client.delete("/me/evolution/lessons/does_not_exist", headers={"X-Dev-User": "alice"}).status_code == 404

            # Invalid action rejected with 400/422.
            r_bad = client.patch("/me/evolution/lessons/lsn_alice_1", json={"action": "drop_all"}, headers={"X-Dev-User": "alice"})
            assert r_bad.status_code in (400, 422)

            # demote -> activate -> pin lifecycle.
            r_dem = client.patch("/me/evolution/lessons/lsn_alice_1", json={"action": "demote"}, headers={"X-Dev-User": "alice"})
            assert r_dem.status_code == 200 and r_dem.json()["lesson"]["status"] == "demoted"

            r_act = client.patch("/me/evolution/lessons/lsn_alice_1", json={"action": "activate"}, headers={"X-Dev-User": "alice"})
            assert r_act.status_code == 200 and r_act.json()["lesson"]["status"] == "active"

            r_pin = client.patch("/me/evolution/lessons/lsn_alice_1", json={"action": "pin"}, headers={"X-Dev-User": "alice"})
            assert r_pin.status_code == 200 and r_pin.json()["lesson"]["pinned"] is True

            # Real SQLite optimistic revision conflict (kills expected_revision=None mutations).
            orig_save = runtime_evolution.save_evolution_state

            async def bump_then_save(username, new_state, expected_revision=None):
                cur = await runtime_evolution.load_evolution_state(username)
                sentinel = {
                    "id": f"lsn_competing_{cur['revision']}",
                    "owner": username,
                    "domain": "general",
                    "kind": "preference",
                    "rule": "回答简洁自然",
                    "status": "active",
                    "hits": 2,
                    "failures": 0,
                    "explicit_positive": True,
                    "updated_at": 500.0 + cur["revision"],
                    "source_key": f"pref:general:comp_{cur['revision']}",
                }
                assert await orig_save(
                    username,
                    {"lessons": list(cur["lessons"]) + [sentinel]},
                    expected_revision=cur["revision"],
                )
                return await orig_save(username, new_state, expected_revision=expected_revision)

            with patch.object(runtime_evolution, "save_evolution_state", side_effect=bump_then_save):
                assert client.patch("/me/evolution/lessons/lsn_alice_1", json={"action": "demote"}, headers={"X-Dev-User": "alice"}).status_code == 409
                after_patch = asyncio.run(runtime_evolution.load_evolution_state("alice"))
                assert any(l["id"].startswith("lsn_competing_") for l in after_patch["lessons"])
                assert client.delete("/me/evolution/lessons/lsn_alice_1", headers={"X-Dev-User": "alice"}).status_code == 409
                after_del = asyncio.run(runtime_evolution.load_evolution_state("alice"))
                assert sum(1 for l in after_del["lessons"] if l["id"].startswith("lsn_competing_")) == 2
                assert any(l["id"] == "lsn_alice_1" for l in after_del["lessons"])

            # Delete Alice's lesson preserves competing sentinel lessons and leaves Bob untouched.
            assert client.delete("/me/evolution/lessons/lsn_alice_1", headers={"X-Dev-User": "alice"}).status_code == 200
            alice_after_ids = {l["id"] for l in asyncio.run(runtime_evolution.load_evolution_state("alice"))["lessons"]}
            assert "lsn_alice_1" not in alice_after_ids
            assert alice_after_ids == {l["id"] for l in after_del["lessons"] if l["id"].startswith("lsn_competing_")}
            assert [l["id"] for l in asyncio.run(runtime_evolution.load_evolution_state("bob"))["lessons"]] == ["lsn_bob_1"]


def test_s2_dedupe_bold_refusal_and_40k_redos():
    services_dir = BACKEND_ROOT / "services"
    forbidden_defs = {
        "runtime_evolution.py": {"_strip_invisibles", "_strip_bold", "_strip_fillers", "_build_invisible_table", "_build_filler_table"},
        "habit_memory.py": {"_strip_invisibles", "_strip_bold", "_build_invisible_table"},
        "context_resolver.py": {"_strip_invisibles", "_strip_bold", "_build_invisible_table"},
    }
    forbidden_assigns = {"_INVISIBLE_TABLE", "_FILLER_TABLE"}
    for fname, bad_defs in forbidden_defs.items():
        tree = ast.parse((services_dir / fname).read_text(encoding="utf-8"), filename=fname)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                assert node.name not in bad_defs, f"{fname} still defines {node.name}"
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        assert tgt.id not in forbidden_assigns, f"{fname} still assigns {tgt.id}"

    # Bold must still be strictly rejected (never strip-and-allow).
    for bold in ("**加粗**", "__下划线__", "<b>tag</b>", "<strong>tag</strong>"):
        chk = runtime_evolution.check_evolution_constitution(bold, domain="general", owner="alice")
        assert chk["allowed"] is False and chk["sanitized_rule"] == ""

    # Shared primitives are live.
    assert callable(text_sanitizer.strip_invisibles) and callable(text_sanitizer.strip_bold)

    # 40k ReDoS stress stays linear and < 150ms.
    payloads = (
        "<system>x</system>" + "<a" * 20000,
        "**" * 10000 + "payload" + "**" * 10000,
        "<b" * 10000 + "x",
        "<s\u00a0ystem>" * 2500 + "body" + "</system>" * 2500,
    )
    for payload in payloads:
        t0 = time.perf_counter()
        runtime_evolution.check_evolution_constitution(payload, domain="general", owner="alice")
        assert (time.perf_counter() - t0) * 1000.0 < 150.0

        t1 = time.perf_counter()
        habit_memory.sanitize_untrusted(payload)
        assert (time.perf_counter() - t1) * 1000.0 < 150.0

    t2 = time.perf_counter()
    habit_memory._strip_bold("<b " * 13000)
    assert (time.perf_counter() - t2) * 1000.0 < 150.0

    assert "星海" in context_resolver.prioritize_workspace_pulse(
        {"novel": {"owner": "alice", "books": [{"owner": "alice", "title": "<b>星海</b>"}]}},
        current_user="alice",
        permissions={"novel": True},
        max_chars=120,
    )


def test_b2_round2_adversarial_polarity_complaints_and_double_modifiers():
    active_bili = {
        "id": "lsn_bili",
        "owner": "alice",
        "domain": "hot_topics",
        "kind": "preference",
        "slot": "hot_topics_source",
        "rule": "看热榜优先看B站",
        "status": "active",
        "hits": 2,
        "failures": 0,
        "explicit_positive": True,
        "updated_at": 100.0,
        "source_key": "pref:hot_topics:bili",
    }
    active_brief = {
        "id": "lsn_brief",
        "owner": "alice",
        "domain": "general",
        "kind": "preference",
        "slot": "tone_brevity",
        "rule": "回答简短",
        "status": "active",
        "hits": 2,
        "failures": 0,
        "explicit_positive": True,
        "updated_at": 200.0,
        "source_key": "pref:general:brief",
    }
    active_table = {
        "id": "lsn_table",
        "owner": "alice",
        "domain": "general",
        "kind": "preference",
        "slot": "output_format",
        "rule": "默认表格展示",
        "status": "active",
        "hits": 2,
        "failures": 0,
        "explicit_positive": True,
        "updated_at": 300.0,
        "source_key": "pref:general:table",
    }
    existing = [active_bili, active_brief, active_table]

    # All 6 skeptic repro cases + complaint-with-以后 must demote target and store ZERO new rules.
    neg_cases = [
        ("别再优先看B站了，B站新闻太假", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
        ("别再用简短回答了，我觉得简短不太行", [], "lsn_brief"),
        ("不要看B站了，B站太水了", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
        ("不要用表格了，表格看着太累", [], "lsn_table"),
        ("不要用B站了，因为B站不太靠谱", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
        ("不要看B站了，以后B站太水了", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
        ("忘掉刚才那个偏好", [], "lsn_table"),
        ("忘掉我之前的那条偏好", [], "lsn_table"),
    ]
    for msg, trace, expected_demoted_id in neg_cases:
        out = runtime_evolution.distill_lessons_from_trace(
            "alice", msg, trace, existing_lessons=existing, now_ts=500.0
        )
        cands = out["candidates"]
        assert cands, f"expected demotion for {msg!r}, got empty"
        assert all(ev.get("outcome") == "correction" and "rule" not in ev for ev in cands), (
            f"spurious rule stored for {msg!r}: {cands}"
        )
        assert expected_demoted_id in [ev.get("id") for ev in cands], (
            f"expected {expected_demoted_id} demoted for {msg!r}, got {cands}"
        )

    # Same-clause negation + switch verb still extracts positive target and demotes old value.
    d_inline = runtime_evolution.distill_lessons_from_trace(
        "alice",
        "别看B站改为微博",
        [{"tool": "get_hot_topics", "ok": True}],
        existing_lessons=existing,
        now_ts=600.0,
    )
    assert any(ev.get("id") == "lsn_bili" and ev.get("outcome") == "correction" for ev in d_inline["candidates"])
    assert any("微博" in str(ev.get("rule") or "") and "B站" not in str(ev.get("rule") or "") for ev in d_inline["candidates"])

    # Natural wording polish for general tone_brevity switch.
    d_tone = runtime_evolution.distill_lessons_from_trace(
        "alice",
        "别再简短回答了，改成详细一点",
        [],
        existing_lessons=existing,
        now_ts=610.0,
    )
    assert any(ev.get("id") == "lsn_brief" and ev.get("outcome") == "correction" for ev in d_tone["candidates"])
    pos_tone = [ev for ev in d_tone["candidates"] if "rule" in ev]
    assert len(pos_tone) == 1 and pos_tone[0]["rule"] == "回答详细一点" and pos_tone[0].get("slot") == "tone_brevity"

    # Self-contradictory switch ("不要用表格了，以后改成表格") must NOT store a positive table rule.
    d_contra = runtime_evolution.distill_lessons_from_trace(
        "alice",
        "不要用表格了，以后改成表格",
        [],
        existing_lessons=existing,
        now_ts=620.0,
    )
    assert all("rule" not in ev for ev in d_contra["candidates"]), d_contra
    assert any(ev.get("id") == "lsn_table" and ev.get("outcome") == "correction" for ev in d_contra["candidates"])


def test_b2_round3_negated_persist_cues_and_switch_verbs():
    active_bili = {
        "id": "lsn_bili",
        "owner": "alice",
        "domain": "hot_topics",
        "kind": "preference",
        "slot": "hot_topics_source",
        "rule": "看热榜优先看B站",
        "status": "active",
        "hits": 2,
        "failures": 0,
        "explicit_positive": True,
        "updated_at": 100.0,
        "source_key": "pref:hot_topics:bili",
    }
    active_brief = {
        "id": "lsn_brief",
        "owner": "alice",
        "domain": "general",
        "kind": "preference",
        "slot": "tone_brevity",
        "rule": "回答简短",
        "status": "active",
        "hits": 2,
        "failures": 0,
        "explicit_positive": True,
        "updated_at": 200.0,
        "source_key": "pref:general:brief",
    }
    existing = [active_bili, active_brief]

    # Pure negated persist cues: must demote target and store ZERO new rules (even with empty existing).
    pure_neg_cases = [
        ("不要优先看B站", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
        ("以后不要优先看B站", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
        ("别默认用简短回答", [], "lsn_brief"),
        ("别总是优先看B站", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
        ("以后不要只看B站", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili"),
    ]
    for msg, trace, expected_demoted_id in pure_neg_cases:
        out_empty = runtime_evolution.distill_lessons_from_trace(
            "alice", msg, trace, existing_lessons=[], now_ts=800.0
        )
        assert out_empty["candidates"] == [], f"must not store preference on empty for {msg!r}: {out_empty}"

        out = runtime_evolution.distill_lessons_from_trace(
            "alice", msg, trace, existing_lessons=existing, now_ts=800.0
        )
        cands = out["candidates"]
        assert cands and all(ev.get("outcome") == "correction" and "rule" not in ev for ev in cands), (
            f"expected pure demotion for {msg!r}, got {cands}"
        )
        assert expected_demoted_id in [ev.get("id") for ev in cands], (
            f"expected {expected_demoted_id} demoted for {msg!r}, got {cands}"
        )

    # Negated persist cue + 改看/改用 positive replacement: demote old and emit new target only.
    switch_cases = [
        ("别优先查B站，改看知乎", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili", "知乎", "B站"),
        ("不要优先看B站，改看知乎", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili", "知乎", "B站"),
        ("别看B站，改看微博", [{"tool": "get_hot_topics", "ok": True}], "lsn_bili", "微博", "B站"),
        ("不要默认用简短，改用详细", [], "lsn_brief", "详细", "简短"),
    ]
    for msg, trace, expected_demoted_id, expect_in, expect_out in switch_cases:
        out = runtime_evolution.distill_lessons_from_trace(
            "alice", msg, trace, existing_lessons=existing, now_ts=850.0
        )
        cands = out["candidates"]
        assert any(ev.get("id") == expected_demoted_id and ev.get("outcome") == "correction" for ev in cands), (
            f"expected {expected_demoted_id} demoted for {msg!r}, got {cands}"
        )
        pos = [ev for ev in cands if "rule" in ev]
        assert len(pos) == 1, f"expected 1 positive rule for {msg!r}, got {cands}"
        assert expect_in in pos[0]["rule"] and expect_out not in pos[0]["rule"], pos[0]
