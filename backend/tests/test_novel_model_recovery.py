"""Tests for actionable novel step errors, recoverable ConfigurationError, and model selection UX."""
from __future__ import annotations

import asyncio
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from novel import runner, service
from novel.fake_llm import FakeLLM
from novel.llm_router import LLMRouter, StepFailed, describe_step_failure
from novel.run_store import ConfigurationError, RunStore
from novel.store_db import get_db

from test_novel_p1_runner import create_book as create, drain, prepare, request


ROOT = Path(__file__).resolve().parents[2]


def _make_fake_with_missing_writer_key(monkeypatch):
    """Fail with real ConfigurationError when writer uses platform deepseek without key."""
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("ANTHROPIC_CUSTOM_HEADERS", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)


def test_missing_platform_key_pauses_resumable_and_explains_exact_location(monkeypatch, tmp_path):
    async def scenario():
        fake = await prepare(monkeypatch, tmp_path)
        _make_fake_with_missing_writer_key(monkeypatch)
        class StubBridge:
            def __init__(self, username):
                self.username = username

            async def describe(self):
                return {"provider": "deepseek", "model": "deepseek-flash", "model_spec": "byok:self"}

            async def resolve(self):
                return {
                    "provider": "deepseek",
                    "model": "deepseek-flash",
                    "base_url": "https://api.deepseek.com",
                    "api_key": "sk-stub-not-real",
                }

        from novel import byok_bridge
        monkeypatch.setattr(byok_bridge, "ByokBridge", StubBridge)
        monkeypatch.setattr(runner, "ByokBridge", StubBridge)

        agents = {
            "editor": "byok:self",
            "writer": "deepseek:deepseek-flash",
            "archivist": "byok:self",
        }
        req = request(chapters=1)
        req.agents = agents
        book = await create(req)
        novel_id = book["id"]

        orig_single = LLMRouter._single_real_call

        async def guarded_single(self, req_payload):
            if req_payload["model"] == "deepseek:deepseek-flash":
                return await orig_single(self, req_payload)
            return await fake(req_payload)

        def make_router(store, username, nid, token):
            router = LLMRouter(store, fake=fake, dry_run=False, byok_bridge=StubBridge(username))
            router._single_real_call = guarded_single.__get__(router, LLMRouter)
            return router

        monkeypatch.setattr(runner, "router_factory", make_router)
        await service.approve_setup("author", novel_id, service.SetupApproval())
        await drain(novel_id)

        paused = await service.detail("author", novel_id)
        assert (paused["status"], paused["pause_reason"]) == ("paused", "model_unavailable")
        err = paused["last_error"] or ""
        assert "第 1 章" in err
        assert "正文写作" in err
        assert "写手" in err
        assert "DeepSeek Flash（平台版）" in err
        assert "当前服务器未配置该平台模型密钥" in err
        assert "sk-stub-not-real" not in err
        assert "DEEPSEEK_API_KEY" not in err
        assert paused["chapters_done"] == 0
        assert paused["reserved_strawberries"] == 0

        # Switch writer to my model and resume from checkpoint without re-running setup/decision.
        fixed_agents = {**agents, "writer": "byok:self"}
        await service.patch("author", novel_id, service.PatchNovel(agents=fixed_agents))
        await service.transition("author", novel_id, "resume")
        await drain(novel_id)

        done = await service.detail("author", novel_id)
        assert (done["status"], done["chapters_done"], done["last_error"]) == ("awaiting_end", 1, None)
        counts = Counter(call["step_key"] for call in fake.calls)
        assert counts["setup/steps/00-setup-editor.json"] == 1
        assert counts["arm-solo/ch001/03-decision-editor.json"] == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("exc,expected_phrase", [
    (type("AuthenticationError", (Exception,), {"status_code": 401})("secret-token-xyz"), "鉴权失败"),
    (type("RateLimitError", (Exception,), {"status_code": 429})("secret-body-abc"), "限流或额度不足"),
    (type("APITimeoutError", (Exception,), {})("raw-timeout-trace"), "响应超时"),
    (type("APIConnectionError", (Exception,), {"status_code": 502})("raw-502-html"), "连不上或内部异常"),
])
def test_step_failed_messages_localize_role_stage_and_hide_provider_body(tmp_path, exc, expected_phrase):
    async def scenario():
        store = RunStore(tmp_path / "run", {"experiment": "P1"})
        router = LLMRouter(store, dry_run=False)
        router.retry_delay = 0

        async def boom(_req):
            raise exc

        router._single_real_call = boom
        with pytest.raises(StepFailed) as raised:
            await router.call(
                step_key="arm-solo/ch002/04-write-writer-r0-a0.json",
                role="writer",
                model="deepseek:deepseek-flash",
                messages=[{"role": "user", "content": "prompt-secret"}],
                max_tokens=100,
                output="text",
                chapter=2,
            )
        msg = raised.value.user_message or ""
        assert "第 2 章" in msg
        assert "正文写作" in msg
        assert "写手" in msg
        assert "DeepSeek Flash（平台版）" in msg
        assert expected_phrase in msg
        for forbidden in ("secret-token-xyz", "secret-body-abc", "raw-timeout-trace", "raw-502-html", "prompt-secret"):
            assert forbidden not in msg

    asyncio.run(scenario())


def test_refusal_max_tokens_and_validation_user_messages():
    req_refusal = {"chapter": 1, "role": "editor", "model": "dashscope:qwen3.8-max", "task": "decide", "step_key": "ch001/03-decision-editor.json"}
    assert "细纲推演" in describe_step_failure(req_refusal, category="refusal")
    assert "拒绝了本次生成" in describe_step_failure(req_refusal, category="refusal")
    assert "超过长度上限被截断" in describe_step_failure(req_refusal, category="max_tokens")
    assert "未通过结构校验" in describe_step_failure(req_refusal, category="validation")


def test_failed_book_supports_model_patch_and_resume_while_character_edit_stays_blocked(monkeypatch, tmp_path):
    async def scenario():
        fake = await prepare(monkeypatch, tmp_path)
        book = await create(request(chapters=1))
        novel_id = book["id"]
        await service.approve_setup("author", novel_id, service.SetupApproval())
        await drain(novel_id)
        async with get_db() as db:
            await db.execute(
                "UPDATE novels SET status='failed', pause_reason='step_failed' WHERE id=?",
                (novel_id,),
            )
            await db.commit()

        # Character edit redline on failed book stays intact.
        with pytest.raises(Exception, match="这本书已出错，不能修改人物"):
            await service.update_character("author", novel_id, "C1", service.CharacterEdit(personality="沉稳"))

        # Patch models and resume cleanly.
        new_agents = {
            "editor": "dashscope:qwen3.8-max",
            "writer": "dashscope:qwen3.8-max",
            "archivist": "dashscope:qwen3.8-max",
        }
        await service.patch("author", novel_id, service.PatchNovel(agents=new_agents))
        await service.transition("author", novel_id, "resume")
        await drain(novel_id)
        done = await service.detail("author", novel_id)
        assert (done["status"], done["chapters_done"]) == ("awaiting_end", 1)

    asyncio.run(scenario())


def test_catalog_reports_platform_model_availability(monkeypatch, tmp_path):
    async def scenario():
        await prepare(monkeypatch, tmp_path)
        monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-configured")
        monkeypatch.delenv("ARK_API_KEY", raising=False)
        for var in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_CUSTOM_HEADERS", "OPENAI_BASE_URL"):
            monkeypatch.delenv(var, raising=False)

        cat = await service.catalog("author")
        by_id = {m["id"]: m for m in cat["models"]}
        assert by_id["dashscope:qwen3.8-max"]["available"] is False
        assert "未配置" in (by_id["dashscope:qwen3.8-max"]["unavailable_reason"] or "")
        assert by_id["deepseek:deepseek-flash"]["available"] is True
        assert by_id["deepseek:deepseek-flash"]["unavailable_reason"] is None
        assert by_id["ark:doubao-seed-2-1-pro-260915"]["available"] is False

    asyncio.run(scenario())


def test_frontend_novel_recovery_ui_contracts_and_zero_bold():
    files = [
        "frontend/lib/novels.ts",
        "frontend/components/novel/GateBanner.tsx",
        "frontend/components/novel/NovelSettingsDialog.tsx",
        "frontend/components/novel/NovelModelFields.tsx",
        "frontend/components/novel/NovelWizard.tsx",
    ]
    joined = "\n".join((ROOT / rel).read_text(encoding="utf-8") for rel in files)
    for phrase in (
        "重新选择模型并继续",
        "更换模型并继续",
        "全部设为我的模型",
        "当前环境未配置，不可用",
        "模型暂不可用",
        "去设置查看自带模型",
    ):
        assert phrase in joined
    # Zero bold redline & no raw colors / max-md
    assert not re.search(r"\bfont-(?:medium|semibold|bold|extrabold|black)\b|<\s*(?:b|strong)\b|font-weight\s*:\s*[5-9]\d\d", joined)
    assert "max-md:" not in joined
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|font-mono", joined)

    # Probe defaultNovelAgents prefers BYOK when all platform models are unavailable.
    wizard = (ROOT / "frontend/components/novel/NovelWizard.tsx").read_text(encoding="utf-8")
    fn = re.search(r"export function defaultNovelAgents\(catalog: NovelCatalog\): Record<string, string> \{(.*?)\n\}", wizard, re.S)
    assert fn
    node_bin = shutil.which("node")
    if node_bin:
        body = fn.group(1)
        script = f"""
const catalog = {{
  agents: [
    {{ id: 'editor', required: true }},
    {{ id: 'writer', required: true }},
    {{ id: 'archivist', required: true }},
    {{ id: 'reviewer', required: false }},
    {{ id: 'plot_architect', required: false }},
  ],
  byok: {{ provider: 'deepseek', model: 'deepseek-flash' }},
}};
const novelModelOptions = () => [
  {{ value: 'dashscope:qwen3.8-max', available: false }},
  {{ value: 'deepseek:deepseek-flash', available: false }},
  {{ value: 'byok:self', available: true }},
];
const result = (() => {{{body}}})();
process.stdout.write(JSON.stringify(result));
"""
        proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False, timeout=10)
        assert proc.returncode == 0, proc.stderr
        chosen = json.loads(proc.stdout)
        assert all(val == "byok:self" for val in chosen.values()), chosen


def test_settings_dialog_resume_budget_and_unavailable_model_validation():
    from test_novel_p2_r1 import probe

    assert probe(r"""
function plain(node){if(Array.isArray(node))return node.map(plain).join('');if(node==null||typeof node==='boolean')return '';if(typeof node!=='object')return String(node);return plain(node.props?.children);}
const Dialog = load('components/novel/NovelSettingsDialog.tsx').default;
const saveBtn = d => all(d.tree, n => n.type === 'button' && n.props.className?.includes('btn-primary'))[0];

// 1. paused/model_unavailable with 0 spent and 10000 budget saves and resumes without raising budget.
{
  const calls = [];
  env.book.status = 'paused';
  env.book.pause_reason = 'model_unavailable';
  env.book.budget_strawberries = 10000;
  env.book.spent_strawberries = 0;
  delete env.book.config._budget_at_pause;
  const dialog = mount(Dialog, {
    book: env.book, catalog: env.catalog, busy: false, resumeAfter: true,
    onSave: async (patch, resume) => { calls.push({ patch, resume }); }, onClose() {},
  });
  assert.equal(id(dialog, 'novel-adjust-budget-error'), undefined);
  saveBtn(dialog).props.onClick();
  await flush();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].resume, true);
  assert.deepEqual(calls[0].patch, {});
  assert.equal(id(dialog, 'novel-adjust-budget-error'), undefined);
}

// 2. failed/step_failed with 0 spent and 10000 budget saves and resumes without raising budget.
{
  const calls = [];
  env.book.status = 'failed';
  env.book.pause_reason = 'step_failed';
  env.book.budget_strawberries = 10000;
  env.book.spent_strawberries = 0;
  delete env.book.config._budget_at_pause;
  const dialog = mount(Dialog, {
    book: env.book, catalog: env.catalog, busy: false, resumeAfter: true,
    onSave: async (patch, resume) => { calls.push({ patch, resume }); }, onClose() {},
  });
  saveBtn(dialog).props.onClick();
  await flush();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].resume, true);
  assert.deepEqual(calls[0].patch, {});
}

// 3. paused/model_unavailable with active role on unavailable model blocks save and renders inline alert.
{
  let saves = 0;
  const cat = JSON.parse(JSON.stringify(env.catalog));
  cat.models = cat.models.map(m => m.id === 'deepseek:deepseek-flash'
    ? { ...m, available: false, unavailable_reason: '当前环境未配置' }
    : { ...m, available: true });
  env.book.status = 'paused';
  env.book.pause_reason = 'model_unavailable';
  env.book.budget_strawberries = 10000;
  env.book.spent_strawberries = 0;
  env.book.config.panel_mode = 'critique';
  env.book.config.agents = {
    editor: 'dashscope:qwen3.8-max',
    writer: 'deepseek:deepseek-flash',
    archivist: 'dashscope:qwen3.8-max',
  };
  const dialog = mount(Dialog, {
    book: env.book, catalog: cat, busy: false, resumeAfter: true,
    onSave: async () => { saves++; }, onClose() {},
  });
  saveBtn(dialog).props.onClick();
  await flush();
  assert.equal(saves, 0);
  const alerts = all(dialog.tree, n => n.props?.role === 'alert').map(plain);
  assert(alerts.some(text => text.includes('「writer」当前选择的模型暂不可用')), JSON.stringify(alerts));
}

// 4. paused/budget_80 still enforces minimumNovelResumeBudget and shows error near submit button too.
{
  let saves = 0;
  env.book.status = 'paused';
  env.book.pause_reason = 'budget_80';
  env.book.budget_strawberries = 100;
  env.book.spent_strawberries = 50;
  env.book.config._budget_at_pause = 1000;
  const dialog = mount(Dialog, {
    book: env.book, catalog: env.catalog, busy: false, resumeAfter: true,
    onSave: async () => { saves++; }, onClose() {},
  });
  saveBtn(dialog).props.onClick();
  await flush();
  assert.equal(saves, 0);
  assert.equal(id(dialog, 'novel-adjust-budget-error').props.children, '预算至少要 1001 草莓才能继续');
  const alerts = all(dialog.tree, n => n.props?.role === 'alert').map(plain);
  assert.equal(alerts.filter(text => text === '预算至少要 1001 草莓才能继续').length, 2);
}

process.stdout.write(JSON.stringify(true));
""") is True
