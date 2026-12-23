"""Phase C1 offline contracts: domestic defaults, OpenAI agent loop, guards, policy RSI, frontend SSR."""
import asyncio
import base64
import inspect
import json
import logging
import re
import shutil
import socket
import sqlite3
import subprocess
import urllib.request
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS

import httpcore
import httpx
import pytest
import requests

import auth
import database
import llm
from _fakes import FakeStream
from byok import client as byok_client
from byok import providers as byok_providers
from byok.crypto import FORBIDDEN_ENV
from byok.errors import ByokUnavailableError
from byok.url_safety import PinnedTransport
from services import agent_intent_policy as policy
from services import chat_service as chat
from services import claude_agent as claude
from services import domestic_agent as agent
from services.image_tool import OpenAIToolCallAccumulator, _INVALID_STOPS
from utils import safe_http


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND_FILES = [
    "frontend/lib/chatModel.ts",
    "frontend/components/ChatModelSection.tsx",
    "frontend/components/studio/BrainTrial.tsx",
    "frontend/components/studio/StudioBudget.tsx",
    "frontend/components/studio/StudioWorkbench.tsx",
    "frontend/lib/studio-kb.ts",
    "frontend/components/studio/kb/ReviewProviderPicker.tsx",
]
TRACKED_TOOLS = (
    "web_search", "fetch_card", "get_weather", "plan_travel", "plan_route",
    "get_hot_topics", "generate_image", "list_novels", "read_novel", "start_film",
    "draft_novel", "draft_novel_feedback", "list_discuss_groups", "read_discuss_group",
    "draft_discuss_task", "draft_discuss_note", "list_studio_projects",
)
DISCLOSURE = (
    "选 Claude 时，Claude 可以直接查看你本轮发送的图片，自行调用天气、旅行、路线、热榜和生图工具"
    "（工具由平台执行，天气只查询你亲口说过的城市，使用工具的回合按次扣草莓），并可使用 Anthropic 的联网搜索和网页读取"
    "（由 Anthropic 执行，按其价格计入你的 API 额度，搜索约每 1000 次 10 美元）。图片和工具结果会发送给 Anthropic。"
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    attempted = []

    def blocked(*args, **kwargs):
        attempted.append(True)
        raise AssertionError("Phase C1 tests forbid real network access")

    targets = [
        (urllib.request, "urlopen"),
        (requests, "get"),
        (safe_http, "_open_pinned"),
        (socket, "getaddrinfo"),
        (socket, "gethostbyname"),
        (socket, "gethostbyname_ex"),
        (socket, "create_connection"),
        (httpcore.SyncBackend, "connect_tcp"),
        (httpcore.SyncBackend, "connect_unix_socket"),
        (httpx.HTTPTransport, "handle_request"),
        (httpx.AsyncHTTPTransport, "handle_async_request"),
    ]
    try:
        import httpcore2
    except ImportError:
        httpcore2 = None
    try:
        import httpx2
    except ImportError:
        httpx2 = None
    if httpcore2 is not None:
        targets.extend([
            (httpcore2.SyncBackend, "connect_tcp"),
            (httpcore2.SyncBackend, "connect_unix_socket"),
        ])
    if httpx2 is not None:
        targets.extend([
            (httpx2.HTTPTransport, "handle_request"),
            (httpx2.AsyncHTTPTransport, "handle_async_request"),
        ])
    for target, name in targets:
        monkeypatch.setattr(target, name, blocked)
    monkeypatch.delenv("FIONA_BYOK_SECRET", raising=False)
    for name in FORBIDDEN_ENV:
        monkeypatch.delenv(name, raising=False)
    yield
    assert not attempted, "real network attempted"


def _chat_chunk(*, text=None, calls=None, finish=None):
    delta = NS(content=text)
    if calls is not None:
        delta.tool_calls = calls
    return NS(choices=[NS(delta=delta, finish_reason=finish)])


def _tool_delta(index=0, identity=None, name=None, arguments=None):
    return NS(index=index, id=identity, function=NS(name=name, arguments=arguments))


def _scripted_round(*, text=None, calls=None, finish=None):
    chunks = []
    if text is not None:
        chunks.append(_chat_chunk(text=text))
    if calls:
        deltas = []
        for position, call in enumerate(calls):
            arguments = call.get("arguments", {})
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments, ensure_ascii=False)
            deltas.append(_tool_delta(call.get("index", position), call.get("id"), call["name"], arguments))
        chunks.append(_chat_chunk(calls=deltas))
    chunks.append(_chat_chunk(finish=finish if finish is not None else ("tool_calls" if calls else "stop")))
    return chunks


def _final_round(text):
    return _scripted_round(text=text)


def _tool_round(*calls, text=None):
    return _scripted_round(text=text, calls=list(calls))


class _FakeStream:
    def __init__(self, chunks, recorder):
        self._iterator = iter(chunks)
        self.closed = False
        recorder.streams.append(self)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._iterator)

    def close(self):
        self.closed = True


class _Recorder:
    def __init__(self):
        self.rounds = []
        self.requests = []
        self.constructor_kwargs = []
        self.clients = []
        self.streams = []


class _FakeSDKClient:
    def __init__(self, recorder):
        self.recorder = recorder
        self.closed = False
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.recorder.requests.append(kwargs)
        if not self.recorder.rounds:
            raise AssertionError("unexpected extra model request")
        item = self.recorder.rounds.pop(0)
        if isinstance(item, BaseException):
            raise item
        return _FakeStream(item, self.recorder)

    def close(self):
        self.closed = True


def _fake_openai_constructor(recorder):
    def constructor(**kwargs):
        recorder.constructor_kwargs.append(kwargs)
        client = _FakeSDKClient(recorder)
        recorder.clients.append(client)
        return client
    return constructor


class _Harness:
    def __init__(self):
        self.agent = agent
        self.chat = chat
        self.recorder = _Recorder()
        self.platform_client = _FakeSDKClient(self.recorder)
        self.ctx = None
        self.state = None
        self.executions = []
        self.caps = []
        self.saves = []
        self.followups = []
        self.clears = []
        self.summaries = []
        self.deleted = []
        self.image_calls = []
        self.monkeypatch = None

    def queue(self, *rounds):
        self.recorder.rounds = list(rounds)

    def run(self):
        async def collect():
            events = []
            async for event in self.agent.stream_domestic_agent(self.ctx, self.state):
                events.append(json.loads(event[6:]) if isinstance(event, str) and event.startswith("data: ") else event)
            return events
        return asyncio.run(collect())


@pytest.fixture
def domestic(monkeypatch):
    h = _Harness()
    h.monkeypatch = monkeypatch
    monkeypatch.setenv("FIONA_BYOK_SECRET", base64.urlsafe_b64encode(b"d" * 32).decode())
    message = "帮我查一下北京天气，再搜索今天的新闻"
    h.ctx = chat.ChatContext(
        user="dom-user",
        message=message,
        has_image=False,
        image_base64=None,
        user_content=message,
        history=[],
        message_count=0,
        system_prompt="你是 dom-user 的助手",
        messages=[{"role": "user", "content": message}],
        conversation_id="dom-conv",
        auth_method="jwt",
    )
    h.state = chat.ChatState(trace={}, sys_prompt_final="")
    monkeypatch.setattr(agent, "_platform_client", lambda: h.platform_client)
    monkeypatch.setattr(byok_client.openai, "OpenAI", _fake_openai_constructor(h.recorder))
    monkeypatch.setattr(chat, "_BYOK_USERS", set())
    monkeypatch.setattr(chat, "_BYOK_ACTIVE", 0)

    def execute_intent(intent, params, **kwargs):
        h.executions.append((intent, dict(params), kwargs))
        if intent == "weather":
            city = params.get("city", "")
            return {
                "type": "card", "subtype": "weather", "source": city, "error": False, "stale": False,
                "points": ["晴天"],
                "weather": {"location": city, "forecast": [
                    {"day": "今天", "dayWeather": "晴", "nightWeather": "晴",
                     "low": 12, "high": 24, "dayWind": "北风"},
                ]},
            }
        if intent == "hot_topics":
            return {
                "type": "card", "subtype": "hot_topics", "source": params.get("source", "微博"),
                "error": False, "stale": False, "points": ["热点一"],
                "items": [{"title": "热点一"}],
            }
        return {"type": "card", "source": intent, "error": False, "stale": False, "points": ["结果"]}

    def check_chat_daily_cap(name, user, hit):
        h.caps.append((name, hit))
        return None

    async def save_response(ctx_, state_, image_path=None):
        h.saves.append((state_.full_response, image_path))
        state_.response_saved = True

    async def followups(*args):
        h.followups.append(args)

    async def active(*args):
        return None

    async def summary(*args):
        h.summaries.append(args)

    async def run_slow(func, *args, **kwargs):
        value = func(*args, **kwargs)
        if inspect.isawaitable(value):
            value = await value
        return value

    async def stream_image(ctx_, state_, prompt, *, agent_result=None, **kwargs):
        h.image_calls.append((prompt, kwargs))
        if agent_result is not None:
            agent_result.update(
                success=True,
                image_path="/uploads/cat.png",
                model=kwargs.get("model_id") or "Seedream 5.0 Flash",
                aspect_ratio=kwargs.get("aspect_ratio") or "1:1",
            )
        yield chat._sse({"generated_image": {"image_path": "/uploads/cat.png"}})
        yield chat._sse({"text": "图片已生成。"})

    monkeypatch.setattr(chat, "execute_intent", execute_intent)
    monkeypatch.setattr(chat, "check_chat_daily_cap", check_chat_daily_cap)
    monkeypatch.setattr(chat, "_save_response", save_response)
    monkeypatch.setattr(chat, "_normal_followups", followups)
    monkeypatch.setattr(chat, "_ensure_active_conversation", active)
    monkeypatch.setattr(chat, "set_message_image_summary", summary)
    monkeypatch.setattr(chat, "delete_uploaded_files", h.deleted.extend)
    monkeypatch.setattr(chat, "get_pending", lambda key: None)
    monkeypatch.setattr(chat, "clear_pending", h.clears.append)
    monkeypatch.setattr(chat, "detect_mode", lambda *args: "friend")
    monkeypatch.setattr(chat, "run_slow", run_slow)
    monkeypatch.setattr(chat, "_stream_image_execution", stream_image)
    return h


def _set_message(h, message):
    h.ctx.message = message
    h.ctx.user_content = message
    h.ctx.messages = [{"role": "user", "content": message}]


def _byok_config(provider="deepseek", model="deepseek-flash", *, base_url=None):
    return {
        "enabled": True, "provider": provider, "model": model,
        "api_key": "sk-offline-1234", "base_url": base_url,
    }


def _request_tool_messages(request):
    messages = request["messages"]
    assistant_indices = [
        index for index, item in enumerate(messages)
        if item.get("role") == "assistant" and item.get("tool_calls")
    ]
    assistant_index = assistant_indices[-1]
    assistant = messages[assistant_index]
    tool_messages = []
    for item in messages[assistant_index + 1:]:
        if item.get("role") != "tool":
            break
        tool_messages.append(item)
    assert tool_messages
    return assistant, tool_messages


def _registered_tools(request):
    return [tool["function"]["name"] for tool in request.get("tools", [])]


# ────────────────────────── T1: BYOK 国产预设 + 保留接口 ──────────────────────────


def test_t1_provider_metadata_defaults_domestic_and_overseas(monkeypatch):
    monkeypatch.delenv("FIONA_BYOK_INCLUDE_OVERSEAS", raising=False)
    default = byok_providers.public_provider_metadata()
    assert [item["id"] for item in default] == ["dashscope", "deepseek", "ark", "moonshot", "zhipu", "custom"]
    assert "anthropic" not in {item["id"] for item in default}
    assert all(isinstance(item["builtin"], bool) and isinstance(item["overseas"], bool) for item in default)
    by_id = {item["id"]: item for item in default}
    for provider in ("dashscope", "deepseek", "ark", "moonshot", "zhipu", "custom"):
        assert by_id[provider]["builtin"] is True
        assert by_id[provider]["overseas"] is False
    assert by_id["dashscope"]["recommended_models"][0] == "qwen4-max"
    assert "qwen4-max" in by_id["dashscope"]["recommended_models"]
    assert by_id["deepseek"]["recommended_models"][:2] == ["deepseek-flash", "deepseek-v4-pro"]
    assert "deepseek-flash" in by_id["deepseek"]["recommended_models"]
    assert "deepseek-v4-pro" in by_id["deepseek"]["recommended_models"]
    ark = by_id["ark"]
    ark_spec = byok_providers.PROVIDERS["ark"]
    assert ark["name"] == "豆包（火山方舟）"
    assert ark["base_url"] == "https://ark.cn-beijing.volces.com/api/v3"
    assert ark["recommended_models"] == ["doubao-seed-2-1-pro-260915"]
    assert ark["builtin"] is True and ark["overseas"] is False
    assert ark_spec["extra_body"] == {"thinking": {"type": "disabled"}}
    assert ark_spec["kind"] == "openai"
    assert byok_providers.validate_provider("anthropic") == "anthropic"
    assert byok_providers.provider_label("anthropic", "claude-opus-5-5") == "Claude · claude-opus-5-5"

    monkeypatch.setenv("FIONA_BYOK_INCLUDE_OVERSEAS", "1")
    from_env = byok_providers.public_provider_metadata()
    assert [item["id"] for item in from_env] == [
        "dashscope", "deepseek", "ark", "moonshot", "zhipu", "anthropic", "custom",
    ]
    anthropic = next(item for item in from_env if item["id"] == "anthropic")
    assert anthropic["builtin"] is False and anthropic["overseas"] is True
    explicit = byok_providers.public_provider_metadata(include_overseas=True)
    assert next(item for item in explicit if item["id"] == "anthropic")["overseas"] is True
    without = byok_providers.public_provider_metadata(include_overseas=False)
    assert "anthropic" not in {item["id"] for item in without}


def test_t1_chat_model_api_default_six_overseas_flag_and_saved_anthropic(client, dev_headers, monkeypatch):
    from rate_limit import limiter

    monkeypatch.setenv("FIONA_BYOK_SECRET", base64.urlsafe_b64encode(b"c" * 32).decode())
    monkeypatch.delenv("FIONA_BYOK_INCLUDE_OVERSEAS", raising=False)
    limiter.reset()
    try:
        first = client.get("/chat-model", headers=dev_headers)
        assert first.status_code == 200, first.text
        assert first.headers["cache-control"] == "private, no-store"
        payload = first.json()
        assert payload["available"] is True and payload["config"] is None
        providers = payload["providers"]
        assert [item["id"] for item in providers] == ["dashscope", "deepseek", "ark", "moonshot", "zhipu", "custom"]
        assert "anthropic" not in {item["id"] for item in providers}
        assert all(isinstance(item.get("builtin"), bool) and isinstance(item.get("overseas"), bool) for item in providers)
        by_id = {item["id"]: item for item in providers}
        assert "qwen4-max" in by_id["dashscope"]["recommended_models"]
        assert {"deepseek-flash", "deepseek-v4-pro"} <= set(by_id["deepseek"]["recommended_models"])
        assert by_id["ark"]["builtin"] is True and by_id["ark"]["overseas"] is False

        query_true = client.get("/chat-model?include_overseas=true", headers=dev_headers)
        assert query_true.status_code == 200, query_true.text
        anthropic = next(item for item in query_true.json()["providers"] if item["id"] == "anthropic")
        assert anthropic["builtin"] is False and anthropic["overseas"] is True

        monkeypatch.setenv("FIONA_BYOK_INCLUDE_OVERSEAS", "1")
        env_payload = client.get("/chat-model", headers=dev_headers)
        assert env_payload.status_code == 200
        assert any(item["id"] == "anthropic" for item in env_payload.json()["providers"])
        monkeypatch.delenv("FIONA_BYOK_INCLUDE_OVERSEAS")

        secret = "sk-c1-offline-key"
        saved = client.put("/chat-model", headers=dev_headers, json={
            "provider": "anthropic", "model": "claude-opus-5-5", "api_key": secret,
        })
        assert saved.status_code == 200, saved.text
        after = client.get("/chat-model", headers=dev_headers)
        assert after.status_code == 200, after.text
        data = after.json()
        assert data["config"]["provider"] == "anthropic"
        assert secret not in after.text
        attached = next(item for item in data["providers"] if item["id"] == "anthropic")
        assert attached["builtin"] is False and attached["overseas"] is True
        assert [item["id"] for item in data["providers"]] == [
            "dashscope", "deepseek", "ark", "moonshot", "zhipu", "custom", "anthropic",
        ]
    finally:
        limiter.reset()


# ────────────────────────── T2: 工作室默认 + qwen4-max 同源 ──────────────────────────


@pytest.fixture
def studio_owner(client, monkeypatch):
    monkeypatch.setenv("FIONA_STUDIO", "1")
    monkeypatch.setenv("FIONA_STUDIO_OWNERS", "c1-studio-owner")
    monkeypatch.setenv("FIONA_STUDIO_REQUIRE_JWT", "1")
    monkeypatch.delenv("FIONA_STUDIO_BRAIN_DEFAULT", raising=False)
    monkeypatch.delenv("FIONA_STUDIO_DEEPSEEK_MODEL", raising=False)
    monkeypatch.delenv("FIONA_STUDIO_QWEN_MODEL", raising=False)
    user = asyncio.run(database.get_or_create_user("c1-studio-owner"))
    return {"Authorization": "Bearer " + auth.create_token("c1-studio-owner", user["session_version"])}


def test_t2_studio_defaults_and_qwen4_max_pricing(studio_owner, client, monkeypatch):
    from studio import pricing
    from studio.config import get_settings

    response = client.post("/studio/projects", headers=studio_owner, json={"title": "国产默认项目"})
    assert response.status_code == 201, response.text
    project = response.json()
    assert project["brain_provider"] == "deepseek"
    assert get_settings().deepseek_model == "deepseek-flash"
    assert get_settings().qwen_model == "qwen4-max"

    assert pricing.BRAIN_PRICES["qwen4-max"] == ("CNY", "10.2", "30.6", "10.2")
    price = pricing.brain_price("qwen4-max")
    assert price["currency"] == "CNY"
    assert str(price["input"]) == "10.2"
    assert str(price["output"]) == "30.6"
    assert str(price["cache_read"]) == "10.2"
    monkeypatch.setenv("FIONA_STUDIO_PRICE_QWEN4_MAX", '{"input": 1, "output": 2, "cache_read": 0.5}')
    overridden = pricing.brain_price("qwen4-max")
    assert overridden["currency"] == "CNY"
    assert [str(overridden[key]) for key in ("input", "output", "cache_read")] == ["1", "2", "0.5"]


def test_t2_qwen_model_validation_warn_once_and_dynamic_default_models(monkeypatch, capsys):
    from studio import config as studio_config
    from studio import cross_review, kb_trial
    from studio.brain import QwenProvider

    monkeypatch.setenv("FIONA_STUDIO_QWEN_MODEL", "qwen3.8-max")
    assert studio_config.get_settings().qwen_model == "qwen3.8-max"
    monkeypatch.setenv("FIONA_STUDIO_QWEN_MODEL", "qwen4-max")
    assert studio_config.get_settings().qwen_model == "qwen4-max"
    monkeypatch.delenv("FIONA_STUDIO_QWEN_MODEL", raising=False)
    assert studio_config.get_settings().qwen_model == "qwen4-max"
    provider = QwenProvider(api_key="offline-key")
    assert provider.model == "qwen4-max"
    assert set(QwenProvider.allowed_models) == {"qwen4-max", "qwen3.8-max"}
    monkeypatch.setenv("FIONA_STUDIO_QWEN_MODEL", "qwen3.8-max")
    assert QwenProvider(api_key="offline-key").model == "qwen3.8-max"
    monkeypatch.delenv("FIONA_STUDIO_QWEN_MODEL", raising=False)

    studio_config._INVALID_SETTINGS_WARNED.discard("FIONA_STUDIO_QWEN_MODEL")
    monkeypatch.setenv("FIONA_STUDIO_QWEN_MODEL", "qwen-illegal")
    assert studio_config.get_settings().qwen_model == "qwen4-max"
    assert studio_config.get_settings().qwen_model == "qwen4-max"
    assert capsys.readouterr().out.count("FIONA_STUDIO_QWEN_MODEL") == 1
    studio_config._INVALID_SETTINGS_WARNED.discard("FIONA_STUDIO_QWEN_MODEL")
    monkeypatch.delenv("FIONA_STUDIO_QWEN_MODEL", raising=False)

    assert cross_review.DEFAULT_MODEL["qwen"] == "qwen4-max"
    assert kb_trial.DEFAULT_MODEL["qwen"] == "qwen4-max"
    assert cross_review._default_model("qwen") == "qwen4-max"
    assert kb_trial._default_model("qwen") == "qwen4-max"
    assert cross_review._default_model("deepseek") == "deepseek-flash"
    assert kb_trial._default_model("deepseek") == "deepseek-flash"
    monkeypatch.setenv("FIONA_STUDIO_QWEN_MODEL", "qwen3.8-max")
    assert cross_review.DEFAULT_MODEL["qwen"] == "qwen3.8-max"
    assert kb_trial.DEFAULT_MODEL["qwen"] == "qwen3.8-max"
    assert cross_review.DEFAULT_MODEL.get("qwen") == "qwen3.8-max"
    assert kb_trial.DEFAULT_MODEL.get("qwen") == "qwen3.8-max"
    assert cross_review._default_model("qwen") == "qwen3.8-max"
    assert kb_trial._default_model("qwen") == "qwen3.8-max"
    from studio import storyboard
    monkeypatch.delenv("FIONA_STUDIO_QWEN_MODEL", raising=False)
    assert storyboard._require_provider_option({"qwen": {"available": True, "model": ""}}, "qwen") == "qwen4-max"
    monkeypatch.setenv("FIONA_STUDIO_QWEN_MODEL", "qwen3.8-max")
    assert storyboard._require_provider_option({"qwen": {"available": True, "model": ""}}, "qwen") == "qwen3.8-max"


def test_t2_provider_options_eval_provider_and_novel_router(monkeypatch):
    from novel import byok_bridge, llm_router
    from scripts import studio_brain_eval as evaluation
    from studio import brain

    async def options_for(username):
        return await brain.provider_options(username)

    monkeypatch.delenv("FIONA_BYOK_SECRET", raising=False)
    monkeypatch.setenv("FIONA_STUDIO_QWEN_MODEL", "qwen3.8-max")
    options = asyncio.run(options_for("c1-options-user"))
    assert [item["id"] for item in options] == ["claude", "qwen", "deepseek"]
    assert all(isinstance(item.get("builtin"), bool) and isinstance(item.get("overseas"), bool) for item in options)
    assert options[0]["builtin"] is False and options[0]["overseas"] is True
    assert options[1]["builtin"] is True and options[1]["overseas"] is False
    assert options[2]["builtin"] is True and options[2]["overseas"] is False
    from studio.config import get_settings
    assert options[1]["model"] == get_settings().qwen_model == "qwen3.8-max"
    assert options[2]["model"] == get_settings().deepseek_model == "deepseek-flash"

    recorded = []

    class FakeQwen:
        def __init__(self, **kwargs):
            recorded.append(kwargs)
            self.kwargs = kwargs
            self.pinned = None

        def pin_vision_model(self, model):
            self.pinned = model

    class FakeDeepSeek:
        def __init__(self, **kwargs):
            recorded.append(kwargs)

    class Args:
        claude_model = "claude-opus-5-5"

    fake_brain = NS(QwenProvider=FakeQwen, DeepSeekProvider=FakeDeepSeek)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-dashscope-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-deepseek-key")
    evaluation._provider(fake_brain, Args(), "qwen", "read_through")
    assert evaluation.MODELS["qwen"] == "qwen3.8-max"
    assert recorded[-1]["model"] == "qwen3.8-max"
    assert recorded[-1]["api_key"] == "offline-dashscope-key"
    evaluation._provider(fake_brain, Args(), "qwen", "frame_qc", vision_model="qwen3-vl-plus")
    assert recorded[-1]["model"] == "qwen3.8-max"
    evaluation._provider(fake_brain, Args(), "deepseek", "read_through")
    assert recorded[-1]["api_key"] == "offline-deepseek-key"

    assert llm_router.parse_model("dashscope:qwen4-max") == ("dashscope", "qwen4-max")
    assert "qwen4-max" in llm_router.KNOWN_MODELS["dashscope"]
    assert "anthropic" in llm_router.PROVIDERS
    assert llm_router.PROVIDERS["anthropic"][0] == "https://api.anthropic.com"
    assert llm_router.parse_model("anthropic:claude-opus-5-5") == ("anthropic", "claude-opus-5-5")
    llm_router.validate_model_settings(["anthropic:claude-opus-5-5"], announce=False)
    assert byok_bridge.validate_config({
        "enabled": True, "status": "ok", "provider": "dashscope", "model": "qwen4-max",
    })["model_spec"] == "byok:self"
    assert byok_bridge.validate_config({
        "enabled": True, "status": "ok", "provider": "anthropic", "model": "claude-sonnet-5-5",
    })["provider"] == "anthropic"


# ────────────────────────── T3: accumulator + open_openai_agent_stream ──────────────────────────


def test_t3_all_calls_contract_and_legacy_result_preserved():
    accumulator = OpenAIToolCallAccumulator()
    accumulator.add([
        _tool_delta(1, "call_b", "get_weather", '{"ci'),
        _tool_delta(2, "call_c", "generate_image", '{"prompt":"猫"}'),
    ])
    accumulator.add([_tool_delta(0, None, "web_search", '{"query":"x"}')])
    accumulator.add([_tool_delta(1, None, None, 'ty":"北京"}')])
    calls, invalid = accumulator.all_calls("tool_calls")
    assert invalid is False
    assert calls == [
        {"id": "call_0", "name": "web_search", "arguments": {"query": "x"}},
        {"id": "call_b", "name": "get_weather", "arguments": {"city": "北京"}},
        {"id": "call_c", "name": "generate_image", "arguments": {"prompt": "猫"}},
    ]
    for stop in sorted(_INVALID_STOPS):
        assert accumulator.all_calls(stop) == ([], True)
    assert accumulator.all_calls("stop") == ([], False)

    malformed = OpenAIToolCallAccumulator()
    malformed.add([_tool_delta(0, "x", "generate_image", '{"prompt":')])
    assert malformed.all_calls("tool_calls") == ([], True)
    for bad in ('["猫"]', "null", "42"):
        non_dict = OpenAIToolCallAccumulator()
        non_dict.add([_tool_delta(0, "x", "get_weather", bad)])
        assert non_dict.all_calls("tool_calls") == ([], True)

    legacy = OpenAIToolCallAccumulator()
    legacy.add([
        _tool_delta(0, "other", "web_search", '{"query":"x"}'),
        _tool_delta(1, "img", "generate_image", '{"prompt":"一只猫"}'),
    ])
    assert legacy.result("tool_calls") == ({"name": "generate_image", "arguments": {"prompt": "一只猫"}}, False)
    for stop in sorted(_INVALID_STOPS):
        assert legacy.result(stop) == (None, True)
    assert legacy.result("stop") == (None, False)
    broken_legacy = OpenAIToolCallAccumulator()
    broken_legacy.add([_tool_delta(0, "img", "generate_image", '{"prompt":')])
    assert broken_legacy.result("tool_calls") == (None, True)
    no_image = OpenAIToolCallAccumulator()
    no_image.add([_tool_delta(0, "other", "web_search", '{"query":"x"}')])
    assert no_image.result("tool_calls") == (None, False)


def test_t3_openai_agent_stream_platform_mode_redaction_and_tools_shape(monkeypatch):
    recorder = _Recorder()
    platform = _FakeSDKClient(recorder)
    monkeypatch.delenv("FIONA_BYOK_SECRET", raising=False)
    monkeypatch.setattr(byok_client, "ensure_available", lambda: (_ for _ in ()).throw(AssertionError("must not decrypt")))
    messages = [
        {"role": "system", "content": "账号 alice 的分身设定"},
        {"role": "user", "content": "查北京天气"},
        {"role": "assistant", "content": "", "tool_calls": [{
            "id": "call_1", "type": "function",
            "function": {"name": "get_weather", "arguments": '{"city":"北京"}'},
        }]},
        {"role": "tool", "tool_call_id": "call_1", "content": "北京 今天 晴 12~24℃"},
        {"role": "user", "content": "谢谢"},
    ]
    recorder.rounds = [_final_round("好")]
    reply = byok_client.open_openai_agent_stream(
        {}, messages, username="alice", tools=[], deadline_seconds=10,
        platform_client=platform, platform_model="agent-platform-model",
    )
    chunks = list(reply)
    assert "".join(chunk.choices[0].delta.content or "" for chunk in chunks) == "好"
    request = recorder.requests[0]
    assert request["model"] == "agent-platform-model"
    assert request["extra_body"] == llm.MAIN_EXTRA_BODY
    assert request["extra_body"] is not llm.MAIN_EXTRA_BODY
    assert request["stream"] is True
    assert "tools" not in request and "tool_choice" not in request
    assert reply.character_limit == 8000
    assert request["messages"][0]["role"] == "system"
    assert "alice" not in request["messages"][0]["content"]
    assert "（账号已隐藏）" in request["messages"][0]["content"]
    assert request["messages"][1:] == messages[1:]
    assert request["messages"][2]["tool_calls"][0]["id"] == "call_1"
    assert request["messages"][3] == {"role": "tool", "tool_call_id": "call_1", "content": "北京 今天 晴 12~24℃"}
    assert messages[0]["content"] == "账号 alice 的分身设定"

    tools = [{"type": "function", "function": {
        "name": "get_weather", "description": "天气",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    }}]
    recorder.rounds = [_final_round("好")]
    with_tools = byok_client.open_openai_agent_stream(
        None, [{"role": "user", "content": "查天气"}], username="alice", tools=tools,
        deadline_seconds=10, platform_client=platform, platform_model="agent-platform-model",
    )
    list(with_tools)
    request = recorder.requests[1]
    assert request["tools"] == tools
    assert request["tools"] is not tools
    assert request["tool_choice"] == "auto"
    assert with_tools.character_limit == 8000


@pytest.mark.parametrize("provider,model,base_url,extra_body", [
    ("deepseek", "deepseek-flash", "https://api.deepseek.com", {"thinking": {"type": "disabled"}}),
    ("ark", "doubao-seed-2-1-pro-260915", "https://ark.cn-beijing.volces.com/api/v3", {"thinking": {"type": "disabled"}}),
    ("custom", "custom-model", "https://api.example.net/v1", None),
])
def test_t3_openai_agent_stream_byok_providers_and_custom_pinning(
    monkeypatch, provider, model, base_url, extra_body,
):
    monkeypatch.setenv("FIONA_BYOK_SECRET", base64.urlsafe_b64encode(b"b" * 32).decode())
    recorder = _Recorder()
    recorder.rounds = [_final_round("好")]
    monkeypatch.setattr(byok_client.openai, "OpenAI", _fake_openai_constructor(recorder))
    custom_http_kwargs = []

    class FakeHttpClient:
        def close(self):
            pass

    def fake_httpx_client(**kwargs):
        custom_http_kwargs.append(kwargs)
        return FakeHttpClient()

    monkeypatch.setattr(byok_client.httpx, "Client", fake_httpx_client)
    config = _byok_config(provider, model, base_url=base_url if provider == "custom" else None)
    reply = byok_client.open_openai_agent_stream(
        config, [{"role": "user", "content": "你好"}], username="alice", tools=[], deadline_seconds=10,
    )
    chunks = list(reply)
    assert "".join(chunk.choices[0].delta.content or "" for chunk in chunks) == "好"
    assert reply.character_limit == 8000
    request = recorder.requests[0]
    assert request["model"] == model
    assert request["stream"] is True
    assert "tools" not in request and "tool_choice" not in request
    if extra_body is None:
        assert "extra_body" not in request
    else:
        assert request["extra_body"] == extra_body
    constructor = recorder.constructor_kwargs[0]
    assert constructor["base_url"] == base_url
    assert constructor["api_key"] == "sk-offline-1234"
    assert constructor["timeout"] == 60.0
    assert constructor["max_retries"] == 0
    if provider == "custom":
        assert len(custom_http_kwargs) == 1
        http_kwargs = custom_http_kwargs[0]
        assert isinstance(http_kwargs["transport"], PinnedTransport)
        assert http_kwargs["follow_redirects"] is False
        assert http_kwargs["trust_env"] is False
        assert http_kwargs["timeout"] == 60.0
        assert constructor["http_client"] is not None
    else:
        assert custom_http_kwargs == []
        assert "http_client" not in constructor
    assert recorder.clients[0].closed
    assert recorder.streams[0].closed


def test_t3_openai_agent_stream_rejects_anthropic_and_preserves_tool_messages(monkeypatch):
    with pytest.raises(ValueError, match="OpenAI agent does not handle Anthropic"):
        byok_client.open_openai_agent_stream(
            {"provider": "anthropic", "model": "claude-opus-5-5", "api_key": "sk-offline"},
            [{"role": "user", "content": "你好"}], username="alice", tools=[], deadline_seconds=10,
        )
    messages = [
        {"role": "system", "content": "账号 alice 的分身设定"},
        {"role": "user", "content": "查北京天气"},
        {"role": "assistant", "content": "", "tool_calls": [{
            "id": "call_1", "type": "function",
            "function": {"name": "get_weather", "arguments": '{"city":"北京"}'},
        }]},
        {"role": "tool", "tool_call_id": "call_1", "content": "晴天"},
        {"role": "user", "content": "谢谢"},
    ]
    system, preserved = byok_client.convert_messages(
        "dashscope", messages, "alice", preserve_tool_messages=True,
    )
    assert "alice" not in system and "（账号已隐藏）" in system
    assert preserved[0]["content"] == "账号 alice 的分身设定".replace("alice", "（账号已隐藏）")
    assert preserved[1:] == messages[1:]
    legacy_system, legacy = byok_client.convert_messages("deepseek", messages, "alice")
    assert "alice" not in legacy_system and "（账号已隐藏）" in legacy_system
    assert legacy[0] == {"role": "system", "content": legacy_system}
    assert all(item["role"] in {"system", "user", "assistant"} for item in legacy)
    assert not any(item.get("tool_calls") for item in legacy)
    dash_system, dash_legacy = byok_client.convert_messages("dashscope", messages, "alice")
    assert dash_system == ""
    assert dash_legacy[0]["content"] == preserved[0]["content"]
    assert dash_legacy[3] == messages[3]


def test_t3_openai_agent_stream_byok_requires_available_config_and_platform_skips(monkeypatch):
    constructed = []

    def forbidden_constructor(**kwargs):
        constructed.append(kwargs)
        raise AssertionError("OpenAI client must not be constructed when BYOK is unavailable")

    monkeypatch.setattr(byok_client.openai, "OpenAI", forbidden_constructor)
    config = _byok_config("deepseek", "deepseek-flash")

    monkeypatch.delenv("FIONA_BYOK_SECRET", raising=False)
    monkeypatch.delenv("OPENAI_ORG_ID", raising=False)
    with pytest.raises(ByokUnavailableError):
        byok_client.open_openai_agent_stream(
            config, [{"role": "user", "content": "你好"}], username="alice",
            tools=[], deadline_seconds=10,
        )
    assert constructed == []

    monkeypatch.setenv("FIONA_BYOK_SECRET", base64.urlsafe_b64encode(b"b" * 32).decode())
    monkeypatch.setenv("OPENAI_ORG_ID", "org-forbidden")
    with pytest.raises(ByokUnavailableError):
        byok_client.open_openai_agent_stream(
            config, [{"role": "user", "content": "你好"}], username="alice",
            tools=[], deadline_seconds=10,
        )
    assert constructed == []

    monkeypatch.delenv("FIONA_BYOK_SECRET", raising=False)
    monkeypatch.delenv("OPENAI_ORG_ID", raising=False)
    monkeypatch.setattr(
        byok_client, "ensure_available",
        lambda: (_ for _ in ()).throw(AssertionError("platform path must not call ensure_available")),
    )
    recorder = _Recorder()
    platform = _FakeSDKClient(recorder)
    recorder.rounds = [_final_round("好")]
    reply = byok_client.open_openai_agent_stream(
        {}, [{"role": "user", "content": "你好"}], username="alice", tools=[],
        deadline_seconds=10, platform_client=platform, platform_model="agent-platform-model",
    )
    assert "".join(chunk.choices[0].delta.content or "" for chunk in reply) == "好"
    assert constructed == []


def test_t3_reply_stream_agent_tool_calls_and_legacy_image_tool(monkeypatch):
    recorder = _Recorder()
    platform = _FakeSDKClient(recorder)
    recorder.rounds = [[
        _chat_chunk(calls=[_tool_delta(1, "call_b", "get_weather", '{"ci')]),
        _chat_chunk(calls=[_tool_delta(1, None, None, 'ty":"北京"}')]),
        _chat_chunk(calls=[_tool_delta(0, None, "web_search", '{"query":"x"}')]),
        _chat_chunk(finish="tool_calls"),
    ]]
    reply = byok_client.open_openai_agent_stream(
        {}, [{"role": "user", "content": "查天气"}], username="alice", tools=[], deadline_seconds=10,
        platform_client=platform, platform_model="agent-model",
    )
    assert list(reply) == []
    assert reply.stop_reason == "tool_calls"
    assert reply.agent_tool_calls == [
        {"id": "call_0", "name": "web_search", "arguments": {"query": "x"}},
        {"id": "call_b", "name": "get_weather", "arguments": {"city": "北京"}},
    ]
    assert reply.agent_tool_invalid is False

    legacy_recorder = _Recorder()
    legacy_recorder.rounds = [_tool_round({"id": "img", "name": "generate_image", "arguments": {"prompt": "一只猫"}})]
    monkeypatch.setenv("FIONA_BYOK_SECRET", base64.urlsafe_b64encode(b"t" * 32).decode())
    monkeypatch.setattr(byok_client.openai, "OpenAI", _fake_openai_constructor(legacy_recorder))
    config = _byok_config("dashscope", "qwen3.8-flash")
    legacy = byok_client.open_reply_stream(
        config, [{"role": "user", "content": "画一只猫"}], mirror=False, username="", tools="generate_image",
    )
    assert list(legacy) == []
    assert legacy.tool_call == {"name": "generate_image", "arguments": {"prompt": "一只猫"}}
    assert legacy.tool_call_invalid is False
    assert legacy.agent_tool_calls == []
    assert legacy.agent_tool_invalid is False
    assert legacy_recorder.requests[0]["tools"][0]["function"]["name"] == "generate_image"
    assert legacy_recorder.requests[0]["tool_choice"] == "auto"


# ────────────────────────── T4: 国产多步工具引擎主流程 ──────────────────────────


def test_t4_platform_domestic_agent_multistep_pairs_tool_calls(domestic, monkeypatch):
    h = domestic
    monkeypatch.delenv("FIONA_CHAT_AGENT_MODEL", raising=False)
    web_queries = []

    def fake_web_search(query):
        web_queries.append(query)
        return {
            "type": "card", "source": "联网搜索", "points": ["要闻一"],
            "sources": [{"title": "来源", "url": "https://example.com/a"}],
            "error": False, "stale": False,
        }

    monkeypatch.setattr(agent, "web_search", fake_web_search)
    h.queue(
        _tool_round(
            {"id": "call_weather", "name": "get_weather", "arguments": {"city": "北京"}},
            {"id": "call_search", "name": "web_search", "arguments": {"query": "今天新闻"}},
            text="我先查一下。",
        ),
        _final_round("北京今天晴，新闻要点如下。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert any(event.get("done") is True for event in events if isinstance(event, dict))
    assert h.executions == [("weather", {"city": "北京"}, {})]
    assert web_queries == ["今天新闻"]
    assert len(h.recorder.requests) == 2
    first = h.recorder.requests[0]
    assert first["model"] == llm.MAIN_MODEL
    assert first["extra_body"] == llm.MAIN_EXTRA_BODY
    assert first["stream"] is True
    assert first["tool_choice"] == "auto"
    assert {"web_search", "fetch_card", "get_weather", "generate_image"} <= set(_registered_tools(first))
    assert "dom-user" not in first["messages"][0]["content"]
    assert "（账号已隐藏）" in first["messages"][0]["content"]
    assistant, tool_messages = _request_tool_messages(h.recorder.requests[1])
    assert [call["id"] for call in assistant["tool_calls"]] == ["call_weather", "call_search"]
    assert [call["function"]["name"] for call in assistant["tool_calls"]] == ["get_weather", "web_search"]
    assert json.loads(assistant["tool_calls"][0]["function"]["arguments"]) == {"city": "北京"}
    assert json.loads(assistant["tool_calls"][1]["function"]["arguments"]) == {"query": "今天新闻"}
    assert assistant["content"] == "我先查一下。"
    assert len(tool_messages) == 2
    assert [item["tool_call_id"] for item in tool_messages] == ["call_weather", "call_search"]
    assert "北京" in tool_messages[0]["content"] and "晴" in tool_messages[0]["content"]
    assert "12~24℃" in tool_messages[0]["content"]
    assert "联网搜索" in tool_messages[1]["content"] and "要闻一" in tool_messages[1]["content"]
    trace = h.state.trace
    assert trace["model"] == "platform"
    assert "byok_provider" not in trace
    assert trace["agent"] is True
    assert trace["agent_engine"] == "domestic"
    assert trace["agent_policy_version"] == "v1"
    assert trace["agent_tools"] == ["get_weather", "web_search"]
    assert trace["agent_rounds"] == 2
    assert trace["agent_tool_errors"] == 0
    assert trace["agent_stop"] == "end_turn"
    assert h.state.billable is True and h.state.response_saved is True
    assert len(h.saves) == 1
    assert len(h.followups) == 1
    assert h.caps == [("weather", True)]
    assert h.image_calls == []
    assert not h.chat._BYOK_USERS and h.chat._BYOK_ACTIVE == 0


def test_t4_platform_agent_model_env_override(domestic, monkeypatch):
    h = domestic
    _set_message(h, "帮我查一下北京天气")
    monkeypatch.setenv("FIONA_CHAT_AGENT_MODEL", "qwen-agent-custom")
    h.queue(_final_round("好"))
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert h.recorder.requests[0]["model"] == "qwen-agent-custom"
    assert h.state.trace["model"] == "platform"
    assert h.state.billable is True


def test_t4_byok_deepseek_agent_multistep_billable_and_daily_cap_once(domestic, monkeypatch):
    h = domestic
    message = "帮我搜索今天的科技新闻"
    _set_message(h, message)
    h.ctx.byok_config = _byok_config("deepseek", "deepseek-flash")
    queries = []

    def fake_web_search(query):
        assert h.ctx.user in h.chat._BYOK_USERS
        assert h.chat._BYOK_ACTIVE == 0
        queries.append(query)
        return {
            "type": "card", "source": "联网搜索", "points": ["科技要闻"],
            "sources": [], "error": False, "stale": False,
        }

    monkeypatch.setattr(agent, "web_search", fake_web_search)
    h.queue(
        _tool_round({"id": "call_s1", "name": "web_search", "arguments": {"query": "今天科技新闻"}}, text="我查一下。"),
        _final_round("今天的科技新闻如下。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert any(event.get("done") is True for event in events if isinstance(event, dict))
    labels = [event["reply_model"] for event in events if isinstance(event, dict) and "reply_model" in event]
    assert labels == [{"source": "byok", "label": "DeepSeek · deepseek-flash"}]
    assert queries == ["今天科技新闻"]
    assert len(h.recorder.requests) == 2
    first = h.recorder.requests[0]
    assert first["model"] == "deepseek-flash"
    assert first["extra_body"] == {"thinking": {"type": "disabled"}}
    assert first["stream"] is True
    assert first["tool_choice"] == "auto"
    assert {"web_search", "get_weather"} <= set(_registered_tools(first))
    constructor = h.recorder.constructor_kwargs[0]
    assert constructor["base_url"] == "https://api.deepseek.com"
    assert constructor["api_key"] == "sk-offline-1234"
    assert "http_client" not in constructor
    assistant, tool_messages = _request_tool_messages(h.recorder.requests[1])
    assert [call["id"] for call in assistant["tool_calls"]] == ["call_s1"]
    assert assistant["tool_calls"][0]["function"]["name"] == "web_search"
    assert len(tool_messages) == 1
    assert tool_messages[0]["tool_call_id"] == "call_s1"
    assert "联网搜索" in tool_messages[0]["content"] and "科技要闻" in tool_messages[0]["content"]
    trace = h.state.trace
    assert trace["model"] == "byok"
    assert trace["byok_provider"] == "deepseek"
    assert trace["agent"] is True and trace["agent_engine"] == "domestic"
    assert trace["agent_policy_version"] == "v1"
    assert trace["agent_tools"] == ["web_search"]
    assert trace["agent_rounds"] == 2
    assert trace["agent_tool_errors"] == 0
    assert trace["agent_stop"] == "end_turn"
    assert h.state.billable is True and h.state.response_saved is True
    assert h.caps == [("byok_chat", True)]
    assert h.chat._BYOK_USERS == set() and h.chat._BYOK_ACTIVE == 0
    assert len(h.followups) == 1
    assert h.image_calls == []


def test_t4_byok_pure_text_is_not_billable(domestic):
    h = domestic
    message = "跟我说说今天的事"
    _set_message(h, message)
    h.ctx.byok_config = _byok_config("deepseek", "deepseek-flash")
    h.queue(_final_round("好呀，今天过得不错。"))
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert any(event.get("done") is True for event in events if isinstance(event, dict))
    assert h.state.trace["model"] == "byok"
    assert h.state.trace["byok_provider"] == "deepseek"
    assert h.state.trace["agent_stop"] == "end_turn"
    assert h.state.billable is False
    assert h.state.response_saved is True
    assert h.caps == [("byok_chat", True)]
    assert h.chat._BYOK_USERS == set() and h.chat._BYOK_ACTIVE == 0


def test_t4_byok_concurrency_lock_blocks(domestic):
    h = domestic
    h.ctx.byok_config = _byok_config("deepseek", "deepseek-flash")
    h.chat._BYOK_USERS.add(h.ctx.user)
    h.queue(_final_round("不应到达"))
    busy_events = h.run()
    assert busy_events == [{"error": "你的模型正在回复上一条消息，请稍候"}]
    assert h.recorder.requests == []
    assert h.saves == []
    assert h.state.trace["agent_stop"] == "busy"
    assert h.state.trace["error"] == "ByokLimitExceeded"
    assert h.state.trace["agent_policy_version"] == "v1"
    assert h.ctx.user in h.chat._BYOK_USERS
    assert h.chat._BYOK_ACTIVE == 0


def test_t4_list_studio_projects_guard_and_slim_owner_only_summary(domestic, monkeypatch):
    from studio import store as studio_store

    h = domestic
    monkeypatch.setenv("FIONA_STUDIO", "1")
    monkeypatch.setenv("FIONA_STUDIO_OWNERS", "dom-user,other-user")
    monkeypatch.setenv("FIONA_STUDIO_REQUIRE_JWT", "1")
    h.ctx.auth_method = "jwt"
    _set_message(h, "帮我列出我的短片工作室项目")
    owners_seen = []

    async def fake_list_projects(owner):
        owners_seen.append(owner)
        return [
            {"id": "p-1", "owner": "dom-user", "title": "我的短片", "aspect": "16:9",
             "updated_at": "2026-12-23 01:02:03", "source_json": '{"secret":1}',
             "rel_path": "/private/secret", "owner_secret": "hidden-owner"},
            {"id": "p-2", "owner": "dom-user", "title": "第二部", "aspect": "9:16",
             "updated_at": "2026-12-23 02:00:00"},
        ]

    monkeypatch.setattr(studio_store, "list_projects", fake_list_projects)
    tool_names = [item["function"]["name"] for item in agent.domestic_tools_for_turn(h.ctx, h.state)]
    assert "list_studio_projects" in tool_names
    h.queue(
        _tool_round({"id": "call_studio", "name": "list_studio_projects", "arguments": {}}, text="我看看。"),
        _final_round("你有两个项目。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert owners_seen == ["dom-user"]
    _, tool_messages = _request_tool_messages(h.recorder.requests[1])
    assert len(tool_messages) == 1 and tool_messages[0]["tool_call_id"] == "call_studio"
    summary = tool_messages[0]["content"]
    assert "《我的短片》" in summary and "id=p-1" in summary
    assert "画幅 16:9" in summary and "更新于 2026-12-23 01:02:03" in summary
    assert "《第二部》" in summary and "id=p-2" in summary
    for forbidden in ("owner", "other-user", "rel_path", "/private/secret", "source_json", "hidden-owner"):
        assert forbidden not in summary
    assert h.state.trace["agent_tools"] == ["list_studio_projects"]
    assert h.state.trace["agent_tool_errors"] == 0


def test_t4_list_studio_projects_direct_guard_denies_execution(domestic, monkeypatch):
    from studio import store as studio_store

    h2 = domestic
    monkeypatch.setenv("FIONA_STUDIO", "1")
    monkeypatch.setenv("FIONA_STUDIO_OWNERS", "dom-user,other-user")
    monkeypatch.setenv("FIONA_STUDIO_REQUIRE_JWT", "1")
    h2.ctx.auth_method = "dev"
    _set_message(h2, "帮我列出我的短片工作室项目")
    denied_tools = [item["function"]["name"] for item in agent.domestic_tools_for_turn(h2.ctx, h2.state)]
    assert "list_studio_projects" not in denied_tools
    called = []

    async def forbidden_list(owner):
        called.append(owner)
        raise AssertionError("denied studio listing must not query projects")

    monkeypatch.setattr(studio_store, "list_projects", forbidden_list)
    fake_tools = [{"type": "function", "function": {
        "name": "list_studio_projects", "description": "只读",
        "parameters": {"type": "object", "properties": {}},
    }}]
    monkeypatch.setattr(agent, "domestic_tools_for_turn", lambda ctx_, state_: deepcopy(fake_tools))
    h2.queue(
        _tool_round({"id": "call_denied", "name": "list_studio_projects", "arguments": {}}),
        _final_round("没有权限。"),
    )
    h2.run()
    assert called == []
    _, denied_messages = _request_tool_messages(h2.recorder.requests[1])
    assert denied_messages[0]["tool_call_id"] == "call_denied"
    assert denied_messages[0]["content"] == "你没有短片工作室的使用权限。"
    assert h2.state.trace["agent_tool_errors"] == 1


def test_t4_draft_cards_are_free_and_do_not_create_paid_rows(client, domestic, monkeypatch):
    h = domestic
    user = "dom-user"
    asyncio.run(database.get_or_create_user(user))
    with sqlite3.connect(database.DB_PATH) as db:
        balance_before = db.execute(
            "SELECT strawberry_balance FROM users WHERE username=?", (user,),
        ).fetchone()[0]
    monkeypatch.setenv("FIONA_NOVEL", "1")
    monkeypatch.setenv("FIONA_NOVEL_USERS", user)
    monkeypatch.setenv("FIONA_NOVEL_CHAT", "1")
    monkeypatch.setenv("FIONA_NOVEL_CHAT_CREATE", "1")
    monkeypatch.setenv("FIONA_DISCUSS", "1")
    monkeypatch.setenv("FIONA_DISCUSS_USERS", user)
    monkeypatch.setenv("FIONA_DISCUSS_CHAT", "1")
    monkeypatch.setenv("FIONA_DISCUSS_CHAT_CARDS", "1")
    h.ctx.byok_config = _byok_config("deepseek", "deepseek-flash")
    _set_message(h, "帮我准备建书草稿和讨论群任务卡")
    monkeypatch.setattr(
        chat, "execute_intent",
        lambda *args, **kwargs: pytest.fail("draft cards must not call paid intents"),
    )
    tool_names = [item["function"]["name"] for item in agent.domestic_tools_for_turn(h.ctx, h.state)]
    assert "draft_novel" in tool_names and "draft_discuss_task" in tool_names
    h.queue(
        _tool_round(
            {"id": "call_draft", "name": "draft_novel", "arguments": {
                "title": "归墟来信",
                "seed_idea": "一位替亡人修补家书的匠人，在无名信里读到自己的明天。",
                "min_chapters": 40, "max_chapters": 60, "chapter_words": 1800,
            }},
            {"id": "call_task", "name": "draft_discuss_task", "arguments": {
                "request": "帮我调研东南亚短剧市场",
                "materials": "已有样例",
                "max_rounds": 2,
                "budget_strawberries": 500,
            }},
            text="两张卡片都备好。",
        ),
        _final_round("卡片已经放进聊天，等你确认。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    cards = [event["card"] for event in events if isinstance(event, dict) and "card" in event]
    assert [card["subtype"] for card in cards] == ["novel_draft", "discuss_task"]
    assert all(event.get("append") is True for event in events if isinstance(event, dict) and "card" in event)
    assert h.state.novel_draft_id == cards[0]["draft_id"]
    assert h.state.discuss_task_id == cards[1]["task_id"]
    assert h.state.trace["agent_tools"] == ["draft_novel", "draft_discuss_task"]
    assert h.state.trace["agent_tool_errors"] == 0
    assert h.state.trace["agent_stop"] == "end_turn"
    assert h.state.billable is False
    assert h.state.response_saved is True
    assert h.image_calls == []
    with sqlite3.connect(database.DB_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM novels").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM discuss_groups").fetchone()[0] == 0
        drafts = db.execute("SELECT id, title, novel_id FROM novel_drafts WHERE owner_username=?", (user,)).fetchall()
        tasks = db.execute("SELECT id, group_id FROM discuss_task_cards WHERE owner_username=?", (user,)).fetchall()
        balance_after = db.execute(
            "SELECT strawberry_balance FROM users WHERE username=?", (user,),
        ).fetchone()[0]
    assert drafts == [(cards[0]["draft_id"], "归墟来信", None)]
    assert tasks == [(cards[1]["task_id"], None)]
    assert balance_before == balance_after


# ────────────────────────── T5: 护栏与隐私红线 ──────────────────────────


def test_t5_should_forbid_tools_boundaries():
    assert policy.should_forbid_tools("帮我查一下北京天气", mode="mirror") == (True, "mode_mirror")
    for level in ("high", "possible"):
        assert policy.should_forbid_tools("帮我查一下北京天气", crisis_level=level) == (True, "crisis")
    for text in ("今天好烦，不想上班", "烦死了，真倒霉", "你怎么又这样啊，烦死了", "你刚才为什么那么说？"):
        forbidden, reason = policy.should_forbid_tools(text)
        assert forbidden is True and reason and isinstance(reason, str), text
    assert policy.should_forbid_tools("今天好累，想哭")[0] is True
    assert policy.should_forbid_tools(
        "你上次也是这样", history=[{"role": "assistant", "content": "抱歉"}],
    )[0] is True
    for text in ("帮我查一下北京天气", "画一只猫", "帮我搜索今天的新闻", "帮我写一首歌"):
        assert policy.should_forbid_tools(text) == (False, ""), text
    for text in ("今天北京天气怎么样？", "上海天气", "帮我查一下天气"):
        assert policy.should_forbid_tools(text) == (False, ""), text


def test_t5_mirror_never_calls_agent_stream(domestic, monkeypatch):
    h = domestic
    monkeypatch.setattr(h.chat, "detect_mode", lambda *args: "mirror")

    async def mirror_reply(ctx_, state_):
        yield h.chat._sse({"text": "镜子回复"})
        yield h.chat._sse({"done": True})

    monkeypatch.setattr(h.chat, "stream_mirror", mirror_reply)
    spy_calls = []

    def spy_open(*args, **kwargs):
        spy_calls.append((args, kwargs))
        raise AssertionError("mirror must never call open_openai_agent_stream")

    monkeypatch.setattr(agent, "open_openai_agent_stream", spy_open)
    h.queue(_final_round("不应被调用"))
    events = h.run()
    assert events == [{"text": "镜子回复"}, {"done": True}]
    assert spy_calls == []
    assert h.recorder.requests == []
    assert h.saves == []
    assert h.state.trace == {"mode": "mirror"}
    assert h.chat._BYOK_USERS == set() and h.chat._BYOK_ACTIVE == 0


def test_t5_has_image_direct_domestic_stream_releases_lock_and_delegates_to_stream_image(domestic, monkeypatch):
    h = domestic
    monkeypatch.setenv("FIONA_DOMESTIC_AGENT", "1")
    h.ctx.has_image = True
    h.ctx.image_base64 = "data:image/png;base64,AAAA"
    h.ctx.byok_config = _byok_config("deepseek", "deepseek-flash")
    seen = []

    async def image_reply(ctx_, state_):
        seen.append((ctx_.user, ctx_.has_image, set(h.chat._BYOK_USERS), h.chat._BYOK_ACTIVE))
        yield h.chat._sse({"text": "看图回复"})
        yield h.chat._sse({"done": True})

    monkeypatch.setattr(h.chat, "stream_image", image_reply)

    def spy_open(*args, **kwargs):
        raise AssertionError("has_image must delegate to stream_image")

    monkeypatch.setattr(agent, "open_openai_agent_stream", spy_open)
    h.queue(_final_round("不应被调用"))
    events = h.run()
    assert events == [{"text": "看图回复"}, {"done": True}]
    assert seen == [("dom-user", True, set(), 0)]
    assert h.recorder.requests == []
    assert h.chat._BYOK_USERS == set() and h.chat._BYOK_ACTIVE == 0
    assert h.state.trace.get("mode") == "friend"
    assert h.saves == []


def test_t5_prefilter_forbids_tools_and_records_reason(domestic, monkeypatch):
    h2 = domestic
    _set_message(h2, "你怎么又这样啊，烦死了")
    observed_tools = []
    original_open = agent.open_openai_agent_stream

    def observing_open(config, messages, *, username, tools, **kwargs):
        observed_tools.append(tools)
        return original_open(config, messages, username=username, tools=tools, **kwargs)

    monkeypatch.setattr(agent, "open_openai_agent_stream", observing_open)
    h2.queue(
        _tool_round({"id": "must_not_run", "name": "web_search", "arguments": {"query": "x"}}, text="先抱抱你。"),
        _final_round("不该有第二轮"),
    )
    events = h2.run()
    assert observed_tools and observed_tools[0] == []
    request = h2.recorder.requests[0]
    assert "tools" not in request and "tool_choice" not in request
    assert h2.state.trace["agent_forbid_reason"] == "meta_comment"
    assert h2.state.trace["agent_tools"] == []
    assert h2.state.trace["agent_tool_errors"] == 0
    assert h2.state.trace["agent_stop"] == "end_turn"
    assert h2.executions == []
    assert any(event.get("text") == "先抱抱你。" for event in events if isinstance(event, dict))
    assert h2.state.billable is True


def test_t5_weather_city_privacy_rejects_unspoken_city(domestic):
    h = domestic
    _set_message(h, "帮我查一下天气")
    h.queue(
        _tool_round({"id": "call_bad_weather", "name": "get_weather", "arguments": {"city": "上海"}}),
        _final_round("请告诉我你在哪个城市。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert h.executions == []
    _, tool_messages = _request_tool_messages(h.recorder.requests[1])
    assert len(tool_messages) == 1 and tool_messages[0]["tool_call_id"] == "call_bad_weather"
    assert tool_messages[0]["content"] == claude._CITY_PRIVACY_RESULT
    assert h.state.trace["agent_tools"] == ["get_weather"]
    assert h.state.trace["agent_tool_errors"] == 1
    assert h.state.trace["agent_stop"] == "end_turn"
    assert any(event.get("text") == "请告诉我你在哪个城市。" for event in events if isinstance(event, dict))


def test_t5_tool_limit_four_and_pairs_every_tool_id(domestic):
    h = domestic
    _set_message(h, "帮我查一下今天的热点")
    calls = [
        {"id": f"call_{index}", "name": "get_hot_topics", "arguments": {"source": "微博"}}
        for index in range(1, 6)
    ]
    h.queue(
        _tool_round(*calls, text="我连续查一下。"),
        _tool_round({"id": "call_6", "name": "get_hot_topics", "arguments": {"source": "知乎"}}, text="还在查。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert len(h.executions) == 4
    assert all(item[0] == "hot_topics" and item[1] == {"source": "微博"} for item in h.executions)
    assert len(h.recorder.requests) == 2
    assistant, tool_messages = _request_tool_messages(h.recorder.requests[1])
    assert [call["id"] for call in assistant["tool_calls"]] == [f"call_{index}" for index in range(1, 6)]
    assert len(tool_messages) == 5
    assert [item["tool_call_id"] for item in tool_messages] == [f"call_{index}" for index in range(1, 6)]
    assert tool_messages[4]["content"] == claude._TOOL_LIMIT_RESULT
    assert all("热点一" in item["content"] for item in tool_messages[:4])
    assert h.state.trace["agent_stop"] == "tool_limit"
    assert h.state.trace["agent_tools"] == ["get_hot_topics"] * 4
    assert h.state.trace["agent_tool_errors"] == 0


def test_t5_image_limit_one_per_turn(domestic):
    h = domestic
    _set_message(h, "帮我画一只猫")
    h.queue(
        _tool_round({"id": "img_1", "name": "generate_image", "arguments": {"prompt": "一只猫"}}, text="画一只。"),
        _tool_round({"id": "img_2", "name": "generate_image", "arguments": {"prompt": "第二只猫"}}, text="再画。"),
        _final_round("画好了。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    assert len(h.image_calls) == 1 and h.image_calls[0][0] == "一只猫"
    assert len(h.recorder.requests) == 3
    _, first_tools = _request_tool_messages(h.recorder.requests[1])
    assert first_tools[0]["tool_call_id"] == "img_1"
    assert "图片已生成并展示给主人" in first_tools[0]["content"]
    _, second_tools = _request_tool_messages(h.recorder.requests[2])
    assert second_tools[-1]["tool_call_id"] == "img_2"
    assert second_tools[-1]["content"] == claude._IMAGE_LIMIT_RESULT
    assert h.state.trace["agent_tools"] == ["generate_image", "generate_image"]
    assert h.state.trace["agent_tool_errors"] == 0
    assert h.state.trace["agent_stop"] == "end_turn"
    assert h.state.billable is True
    assert h.saves == [(h.state.full_response, "/uploads/cat.png")]
    assert h.deleted == []
    assert (h.ctx.user, "/uploads/cat.png") not in chat._PENDING_GENERATED_IMAGES
    assert any("generated_image" in event for event in events if isinstance(event, dict))
    assert any(event.get("text") == "画好了。" for event in events if isinstance(event, dict))


def test_t5_visible_text_limit_8000_across_rounds(domestic):
    h = domestic
    _set_message(h, "帮我查一下北京天气")
    h.queue(
        _tool_round({"id": "call_weather", "name": "get_weather", "arguments": {"city": "北京"}}, text="甲" * 7000),
        _final_round("乙" * 2000),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    text = "".join(event.get("text", "") for event in events if isinstance(event, dict))
    assert len(text) == 8000
    assert text == "甲" * 7000 + "\n\n" + "乙" * 998
    assert h.state.trace["agent_stop"] == "text_limit"
    assert h.state.billable is True
    assert len(h.recorder.requests) == 2
    assert len(h.saves) == 1


@pytest.mark.parametrize("mode", ["error_card", "exception"])
def test_t5_tool_errors_are_reported_honestly(domestic, monkeypatch, mode):
    h = domestic
    _set_message(h, "帮我查一下今天的热榜")
    h.ctx.byok_config = _byok_config("deepseek", "deepseek-flash")
    if mode == "error_card":
        def failing_intent(intent, params, **kwargs):
            h.executions.append((intent, dict(params), kwargs))
            return {
                "type": "card", "subtype": "hot_topics", "source": "微博",
                "points": ["热榜服务暂时不可用", "请稍后重试"], "error": True, "stale": False,
            }
        monkeypatch.setattr(h.chat, "execute_intent", failing_intent)
    else:
        def failing_web_search(query):
            raise RuntimeError("私有上游错误细节")
        monkeypatch.setattr(agent, "web_search", failing_web_search)
    tool_name = "get_hot_topics" if mode == "error_card" else "web_search"
    arguments = {"source": "微博"} if mode == "error_card" else {"query": "今天热榜"}
    h.queue(
        _tool_round({"id": "call_err", "name": tool_name, "arguments": arguments}, text="我查一下。"),
        _final_round("抱歉，暂时查不到。"),
    )
    events = h.run()
    assert not any("error" in event for event in events if isinstance(event, dict))
    _, tool_messages = _request_tool_messages(h.recorder.requests[1])
    content = tool_messages[0]["content"]
    if mode == "error_card":
        assert "热榜服务暂时不可用" in content and "请稍后重试" in content
    else:
        assert content == "工具暂时不可用，请稍后再试"
        assert "私有上游错误细节" not in content
    assert "已查到" not in content and "热点一" not in content
    assert h.state.trace["agent_tool_errors"] == 1
    assert h.state.trace["agent_stop"] == "end_turn"
    assert h.state.billable is False
    assert h.state.response_saved is True


# ────────────────────────── T6: agent_intent_policy RSI 契约 ──────────────────────────


def test_t6_agent_intent_policy_contract_and_ast_zero_side_effects():
    import ast

    assert policy.POLICY_VERSION == "v1"
    assert policy.MAX_POLICY_CHARS == 6000
    assert isinstance(policy.DOMESTIC_TOOL_INSTRUCTIONS, str) and policy.DOMESTIC_TOOL_INSTRUCTIONS.strip()
    assert re.search(r"[\u4e00-\u9fff]", policy.DOMESTIC_TOOL_INSTRUCTIONS)
    expected_count = len(policy.DOMESTIC_TOOL_INSTRUCTIONS) + sum(
        len(value) for value in policy.TOOL_DESCRIPTIONS.values()
    )
    assert policy.policy_char_count() == expected_count
    assert policy.policy_char_count() <= policy.MAX_POLICY_CHARS
    assert set(policy.TOOL_DESCRIPTIONS) == set(TRACKED_TOOLS)
    assert len(policy.TOOL_DESCRIPTIONS) == 17
    for name, description in policy.TOOL_DESCRIPTIONS.items():
        assert isinstance(description, str) and description.strip(), name
        assert re.search(r"[\u4e00-\u9fff]", description), name

    source_path = BACKEND / "services/agent_intent_policy.py"
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    docstring = ast.get_docstring(tree) or ""
    for phrase in ("Phase C2", "intent-rsi", "唯一可改面"):
        assert phrase in docstring, phrase
    forbidden_roots = {
        "os", "sys", "socket", "httpx", "requests", "sqlite3", "aiosqlite",
        "subprocess", "pathlib", "urllib", "http", "shutil", "io", "tempfile",
        "openai", "anthropic", "dotenv", "importlib", "builtins", "pickle",
        "marshal", "ctypes", "multiprocessing",
    }
    allowed_roots = {
        "re", "__future__", "typing", "unicodedata", "math", "string",
        "dataclasses", "collections", "itertools", "functools",
    }
    forbidden_call_names = {
        "open", "eval", "exec", "compile", "__import__", "input", "print",
        "globals", "locals", "vars", "getattr", "setattr", "delattr", "breakpoint",
    }
    forbidden_call_attrs = {
        "getenv", "environ", "putenv", "unsetenv", "system", "popen", "remove",
        "unlink", "rename", "mkdir", "makedirs", "write", "write_text",
        "write_bytes", "connect", "urlopen", "request", "execute", "commit",
        "cursor", "fetchall", "fetchone",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                assert root not in forbidden_roots and root in allowed_roots, alias.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            root = module.split(".")[0] if module else ""
            assert node.level == 0 and root and root not in forbidden_roots and root in allowed_roots, module
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in forbidden_call_names, node.func.id
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in forbidden_call_attrs, node.func.attr
        elif isinstance(node, ast.Name):
            assert node.id not in forbidden_roots and node.id not in {"open", "__import__"}, node.id
        elif isinstance(node, ast.Attribute):
            assert node.attr not in {"environ"}, node.attr


# ────────────────────────── T7: 路由互斥与开关 ──────────────────────────


def _routing_ctx_state(*, request_mode="chat", crisis_level=None, byok_config=None,
                       byok_error=None, byok_unreserved=False, has_image=False):
    ctx = chat.ChatContext(
        user="dom-user", message="你好", has_image=has_image,
        image_base64="data:image/png;base64,AAAA" if has_image else None,
        user_content="你好",
        history=[], message_count=0, system_prompt="persona", messages=[],
        request_mode=request_mode, byok_config=byok_config,
        byok_error=byok_error, byok_unreserved=byok_unreserved,
    )
    state = chat.ChatState(trace={}, crisis_level=crisis_level)
    return ctx, state


def test_t7_routing_mutual_exclusion_and_conditions(monkeypatch):
    monkeypatch.setenv("FIONA_CLAUDE_AGENT", "1")
    monkeypatch.setenv("FIONA_DOMESTIC_AGENT", "1")
    configs = [
        None,
        {"enabled": False, "provider": "anthropic"},
        {"enabled": True, "provider": "anthropic"},
        {"enabled": True, "provider": "deepseek"},
        {"enabled": True, "provider": "dashscope"},
        {"enabled": True, "provider": "custom"},
    ]
    for request_mode in ("chat", "image_edit", "mirror"):
        for crisis_level in (None, "high", "possible"):
            for config in configs:
                for byok_error in (None, RuntimeError("broken")):
                    for byok_unreserved in (False, True):
                        ctx, state = _routing_ctx_state(
                            request_mode=request_mode, crisis_level=crisis_level,
                            byok_config=config, byok_error=byok_error,
                            byok_unreserved=byok_unreserved,
                        )
                        claude_enabled = chat._claude_agent_enabled(ctx, state)
                        domestic_enabled = chat._domestic_agent_enabled(ctx, state)
                        assert not (claude_enabled and domestic_enabled)
                        if not domestic_enabled:
                            continue
                        assert request_mode == "chat"
                        assert crisis_level is None
                        assert not claude_enabled
                        assert byok_error is None and byok_unreserved is False
                        assert not (config and config.get("enabled") and config.get("provider") == "anthropic")
    ctx, state = _routing_ctx_state(byok_config={"enabled": True, "provider": "anthropic"})
    assert chat._claude_agent_enabled(ctx, state) is True
    assert chat._domestic_agent_enabled(ctx, state) is False
    ctx, state = _routing_ctx_state(byok_config={"enabled": False, "provider": "anthropic"})
    assert chat._claude_agent_enabled(ctx, state) is False
    assert chat._domestic_agent_enabled(ctx, state) is True
    monkeypatch.setenv("FIONA_CLAUDE_AGENT", "0")
    ctx, state = _routing_ctx_state(byok_config={"enabled": True, "provider": "anthropic"})
    assert chat._claude_agent_enabled(ctx, state) is False
    assert chat._domestic_agent_enabled(ctx, state) is False
    monkeypatch.setenv("FIONA_CLAUDE_AGENT", "1")
    ctx, state = _routing_ctx_state(has_image=True)
    assert chat._domestic_agent_enabled(ctx, state) is False
    ctx, state = _routing_ctx_state(has_image=True, byok_config={"enabled": True, "provider": "anthropic"})
    assert chat._claude_agent_enabled(ctx, state) is True
    ctx, state = _routing_ctx_state(byok_config={"enabled": True, "provider": "deepseek"})
    assert chat._claude_agent_enabled(ctx, state) is False
    assert chat._domestic_agent_enabled(ctx, state) is True
    ctx, state = _routing_ctx_state(crisis_level="high")
    assert chat._domestic_agent_enabled(ctx, state) is False
    ctx, state = _routing_ctx_state(request_mode="image_edit")
    assert chat._domestic_agent_enabled(ctx, state) is False
    ctx, state = _routing_ctx_state(byok_error=RuntimeError("bad"))
    assert chat._domestic_agent_enabled(ctx, state) is False
    ctx, state = _routing_ctx_state(byok_unreserved=True)
    assert chat._domestic_agent_enabled(ctx, state) is False


def test_t7_switch_default_invalid_warn_once_and_fallback(monkeypatch, caplog):
    monkeypatch.setattr(chat, "_DOMESTIC_AGENT_ENV_WARNED", False)
    monkeypatch.setenv("FIONA_CLAUDE_AGENT", "0")
    ctx, state = _routing_ctx_state()
    monkeypatch.delenv("FIONA_DOMESTIC_AGENT", raising=False)
    assert chat._domestic_agent_enabled(ctx, state) is True
    monkeypatch.setenv("FIONA_DOMESTIC_AGENT", "1")
    assert chat._domestic_agent_enabled(ctx, state) is True
    monkeypatch.setenv("FIONA_DOMESTIC_AGENT", "0")
    assert chat._domestic_agent_enabled(ctx, state) is False
    monkeypatch.setenv("FIONA_DOMESTIC_AGENT", "invalid-value")
    with caplog.at_level(logging.WARNING, logger="services.chat_service"):
        assert chat._domestic_agent_enabled(ctx, state) is True
        assert chat._domestic_agent_enabled(ctx, state) is True
    warnings = [
        record for record in caplog.records
        if record.name == "services.chat_service" and "FIONA_DOMESTIC_AGENT" in record.getMessage()
    ]
    assert len(warnings) == 1
    assert "按 1 处理" in warnings[0].getMessage()


def test_t7_conftest_default_env_and_chat_branch_order():
    import os

    conftest_text = (Path(__file__).resolve().parent / "conftest.py").read_text(encoding="utf-8")
    assert 'os.environ.setdefault("FIONA_DOMESTIC_AGENT", "0")' in conftest_text
    assert conftest_text.index('os.environ.setdefault("FIONA_CLAUDE_AGENT", "0")') < conftest_text.index(
        'os.environ.setdefault("FIONA_DOMESTIC_AGENT", "0")'
    ) < conftest_text.index('os.environ.setdefault("FIONA_NOVEL_CHAT", "0")')
    assert os.environ.get("FIONA_DOMESTIC_AGENT") == "0"

    service_source = (BACKEND / "services/chat_service.py").read_text(encoding="utf-8")
    branch = re.compile(
        r"if _claude_agent_enabled\(ctx, state\):\n"
        r"            async with aclosing\(stream_claude_agent\(ctx, state\)\) as reply:\n"
        r"                async for event in reply:\n"
        r"                    yield event\n"
        r"            return\n"
        r"        if _domestic_agent_enabled\(ctx, state\):\n"
        r"            async with aclosing\(stream_domestic_agent\(ctx, state\)\) as reply:\n"
        r"                async for event in reply:\n"
        r"                    yield event\n"
        r"            return\n"
        r"        image_tool_on = _image_tool_enabled\(ctx, state\)"
    )
    assert branch.search(service_source), "domestic branch must immediately follow the Claude branch"
    assert "await asyncio.to_thread(clear_pending, ctx.state_key)" in service_source


def test_t7_has_image_chat_e2e_calls_vision_and_bills_under_domestic_default(client, dev_headers, monkeypatch):
    from auth import create_token
    from byok.store import save_config
    from database import strawberry_insufficient_message

    tiny_png = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42Y"
        "AAAAASUVORK5CYII="
    )
    monkeypatch.setenv("FIONA_DOMESTIC_AGENT", "1")
    monkeypatch.setenv("FIONA_CLAUDE_AGENT", "0")
    monkeypatch.setenv("FIONA_BYOK_SECRET", base64.urlsafe_b64encode(b"i" * 32).decode())
    monkeypatch.setenv("FIONA_CHAT_VISION_MODEL", "qwen3-vl-c1-test")
    for name in FORBIDDEN_ENV:
        monkeypatch.delenv(name, raising=False)
    captured = []

    class FakeCompletions:
        def create(self, **kwargs):
            captured.append(kwargs)
            return FakeStream()

    class FakeQwen:
        chat = NS(completions=FakeCompletions())

    monkeypatch.setattr(chat, "QWEN_CLIENT", FakeQwen())
    spy_calls = []

    def spy_open(*args, **kwargs):
        spy_calls.append((args, kwargs))
        raise AssertionError("domestic agent must not run on image turns")

    monkeypatch.setattr(agent, "open_openai_agent_stream", spy_open)

    def post_image(provider, balance):
        monkeypatch.setenv("DEV_MODE", "1")
        user = f"c1-vision-{provider or 'platform'}-{balance}"
        headers = {"X-Dev-User": user}
        asyncio.run(database.get_or_create_user(user))
        conversation = client.post(
            "/conversations", headers=headers, json={},
        ).json()["conversation"]["id"]
        if provider:
            asyncio.run(save_config(
                user, provider=provider, model="deepseek-flash", api_key="sk-offline-deepseek",
            ))
        with sqlite3.connect(database.DB_PATH) as db:
            db.execute(
                "UPDATE users SET strawberry_balance = ? WHERE username = ?",
                (balance, user),
            )
        monkeypatch.setenv("DEV_MODE", "0")
        version = asyncio.run(database.get_session_version(user))
        response = client.post(
            "/chat",
            headers={"Authorization": f"Bearer {create_token(user, version)}"},
            json={
                "message": "这是啥",
                "image_base64": f"data:image/png;base64,{tiny_png}",
                "conversation_id": conversation,
            },
        )
        assert response.status_code == 200, response.text
        events = [
            json.loads(line[6:]) for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        return events, asyncio.run(database.get_strawberry_balance(user))

    captured.clear()
    events, after = post_image(None, 10)
    assert not any("error" in event for event in events)
    assert any(event.get("done") is True for event in events)
    assert len(captured) == 1
    assert captured[0]["model"] == "qwen3-vl-c1-test"
    assert captured[0]["extra_body"] == {"enable_thinking": False}
    assert after == 0

    captured.clear()
    events, after = post_image("deepseek", 10)
    assert not any("error" in event for event in events)
    assert any(event.get("done") is True for event in events)
    assert len(captured) == 1
    assert captured[0]["model"] == "qwen3-vl-c1-test"
    assert after == 0

    captured.clear()
    events, after = post_image("deepseek", 0)
    assert events == [{"error": strawberry_insufficient_message()}]
    assert captured == []
    assert after == 0
    assert spy_calls == []


# ────────────────────────── T8: 前端零加粗与国产默认静态/SSR 校验 ──────────────────────────


BOLD_PATTERN = re.compile(
    r"font-bold|font-semibold|font-medium"
    r"|fontWeight\s*[:=]\s*['\"]?\{?\s*(?:[6-9]\d{2}|bold|semibold)['\"]?"
    r"|font-weight\s*:\s*(?:[6-9]\d{2}|bold)"
    r"|<b(?:\s|>)|</b\s*>|<strong(?:\s|>)|</strong\s*>"
)


def test_t8_frontend_zero_bold_and_copy_static():
    total_lines = 0
    for relative in FRONTEND_FILES:
        path = ROOT / relative
        assert path.is_file(), relative
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) > 0, relative
        total_lines += len(lines)
        hits = BOLD_PATTERN.findall(text)
        assert hits == [], (relative, hits[:5])
    assert total_lines > 0

    settings = (ROOT / "frontend/components/ChatModelSection.tsx").read_text(encoding="utf-8")
    assert "当前为保留的兼容接口，建议切换至上方国产模型" in settings
    assert "国产原生多步工具引擎" in settings
    assert f"<p>{DISCLOSURE}</p>" in settings
    assert settings.index("<p>生图：") < settings.index(f"<p>{DISCLOSURE}</p>")
    assert settings.count("<details") == 1 and settings.count("</details>") == 1
    fold = settings[settings.index("<details"):settings.index("</details>")]
    assert fold.count("<p>") == 8 and fold.count("</p>") == 8

    kb_lib = (ROOT / "frontend/lib/studio-kb.ts").read_text(encoding="utf-8")
    for value in ("DeepSeek", "千问（qwen4-max）", "关闭", '"Claude"'):
        assert value in kb_lib, value
    picker = (ROOT / "frontend/components/studio/kb/ReviewProviderPicker.tsx").read_text(encoding="utf-8")
    assert "Claude（保留接口）" in picker
    workbench = (ROOT / "frontend/components/studio/StudioWorkbench.tsx").read_text(encoding="utf-8")
    assert 'showOverseas={project?.brain_provider === "claude"}' in workbench
    assert workbench.count('project.brain_provider ?? "deepseek"') == 2
    budget = (ROOT / "frontend/components/studio/StudioBudget.tsx").read_text(encoding="utf-8")
    assert "showOverseas" in budget and "Claude 本月" in budget
    chat_model = (ROOT / "frontend/lib/chatModel.ts").read_text(encoding="utf-8")
    for value in ('"qwen4-max"', '"Qwen4 Max"', '"doubao-seed-2-1-pro-260915"', '"豆包 Seed 2.1 Pro"'):
        assert value in chat_model, value


FRONTEND_PROBE_DRIVER = None


def _frontend_driver():
    from test_studio_frontend_components import DRIVER as COMPONENT_DRIVER

    driver = COMPONENT_DRIVER.replace(
        "if(name==='lucide-react')",
        """if(name==='@/lib/useAccountIdentity'){if(!env.c1AccountRequest)env.c1AccountRequest={beginRequest:()=>({signal:{aborted:false},isCurrent:()=>true})};return {useAccountRequest:()=>env.c1AccountRequest};}
 if(name==='@/components/ConfirmDialog')return {useConfirm:()=>async()=>true,useNotice:()=>async()=>{}};
 if(name==='@/lib/utils')return {cn:(...values)=>values.filter(Boolean).join(' ')};
 if(name==='lucide-react')""",
    )
    return driver.replace(
        "ref.current={showModal(){env.modalOpened++;},close(){env.modalClosed++;},click(){}};",
        "ref.current={showModal(){env.modalOpened++;},close(){env.modalClosed++;},click(){},"
        "contains:()=>false,querySelector:()=>null,querySelectorAll:()=>[],focus(){}};",
    )


def _frontend_probe(script):
    dependencies = {
        "typescript": "typescript/lib/typescript.js",
        "react": "react/index.js",
        "react/jsx-runtime": "react/jsx-runtime.js",
        "react-dom/server": "react-dom/server.js",
    }
    missing = [
        name for name, entry in dependencies.items()
        if not (ROOT / "frontend/node_modules" / entry).is_file()
    ]
    if missing:
        pytest.skip("frontend dependencies unavailable: " + ", ".join(missing))
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    driver = _frontend_driver()
    result = subprocess.run(
        ["node", "-e", driver + "\n(async()=>{\n" + script + "\n})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});", str(ROOT)],
        cwd=ROOT, capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "null")


def test_t8_frontend_ssr_and_hooks_probes():
    script = r"""
const access={enabled:true,caps:{daily_cny:300,brain_monthly_usd:40,brain_month_used_usd:0,inflight:{wan:1,seedance:1}},today:{committed_cny:2,remaining_cny:298}};

env.mode='ssr';cache.clear();
const Budget=load('components/studio/StudioBudget.tsx').default;
const zero=renderToStaticMarkup(realReact.createElement(Budget,{access}));
assert(!zero.includes('Claude 本月'));
const zeroFalse=renderToStaticMarkup(realReact.createElement(Budget,{access,showOverseas:false}));
assert(!zeroFalse.includes('Claude 本月'));
const used=renderToStaticMarkup(realReact.createElement(Budget,{access:{...access,caps:{...access.caps,brain_month_used_usd:1.25}}}));
assert(used.includes('Claude 本月'));
assert(used.includes('$1.25 / $40.00'));
const shown=renderToStaticMarkup(realReact.createElement(Budget,{access,showOverseas:true}));
assert(shown.includes('Claude 本月'));
assert(shown.includes('$0.00 / $40.00'));

env.mode='hooks';cache.clear();
const brain=load('components/studio/BrainTrial.tsx');
const providers=[
 {id:'claude',label:'Claude',available:true,model:'claude-sonnet-5-5',builtin:false,overseas:true},
 {id:'qwen',label:'千问',available:true,model:'qwen4-max',builtin:true,overseas:false},
 {id:'deepseek',label:'DeepSeek',available:true,model:'deepseek-flash',builtin:true,overseas:false}
];
function pickLabels(list,current){
 const page=mount(brain.BrainProviderPicker,{providers:list,current,busy:false,onChange:async()=>{}});
 const labels=all(page.tree,n=>n.type==='button').map(text);
 page.close();
 return labels;
}
assert.deepEqual(pickLabels(providers,'deepseek'),['DeepSeek（deepseek-flash）','千问（qwen4-max）']);
assert.deepEqual(pickLabels(providers,'qwen'),['DeepSeek（deepseek-flash）','千问（qwen4-max）']);
assert.deepEqual(pickLabels(providers,'claude'),['DeepSeek（deepseek-flash）','千问（qwen4-max）','Claude（claude-sonnet-5-5）']);
const legacy=providers.map(({builtin,overseas,...rest})=>rest);
assert.deepEqual(pickLabels(legacy,'claude'),['DeepSeek','千问','Claude（claude-sonnet-5-5）']);

const Review=load('components/studio/kb/ReviewProviderPicker.tsx').default;
let reviewProvider='deepseek';
agents.apiJson=async()=>({review_provider:reviewProvider,brain_provider:'deepseek',same_as_director:reviewProvider==='deepseek'});
const reviewPage=mount(Review,{projectId:'p1',owner:env.owner,brainProvider:'deepseek'});
await flush();
let select=all(reviewPage.tree,n=>n.type==='select')[0];
assert(select);
assert.deepEqual(all(select,n=>n.type==='option').map(text),['DeepSeek','千问（qwen4-max）','关闭']);
reviewPage.close();
reviewProvider='claude';
const oldPage=mount(Review,{projectId:'p1',owner:env.owner,brainProvider:'deepseek'});
await flush();
select=all(oldPage.tree,n=>n.type==='select')[0];
assert(select);
assert.deepEqual(all(select,n=>n.type==='option').map(text),['DeepSeek','千问（qwen4-max）','关闭','Claude（保留接口）']);
assert(text(oldPage.tree).includes('当前：Claude'));
oldPage.close();

const chatModel=load('lib/chatModel.ts');
assert.equal(chatModel.modelDisplayName('qwen4-max'),'Qwen4 Max');
assert.equal(chatModel.modelDisplayName('doubao-seed-2-1-pro-260915'),'豆包 Seed 2.1 Pro');

const modelProviders=[
 {id:'dashscope',name:'通义千问（阿里云百炼）',kind:'openai',base_url:'https://dashscope.aliyuncs.com/compatible-mode/v1',recommended_models:['qwen4-max','qwen3.8-flash'],allowed_models:null,default_model:null,efforts:null,default_effort:null,builtin:true,overseas:false},
 {id:'deepseek',name:'DeepSeek',kind:'openai',base_url:'https://api.deepseek.com',recommended_models:['deepseek-flash','deepseek-v4-pro'],allowed_models:null,default_model:null,efforts:null,default_effort:null,builtin:true,overseas:false},
 {id:'anthropic',name:'Claude（Anthropic）',kind:'anthropic',base_url:'https://api.anthropic.com',recommended_models:['claude-opus-5-5','claude-sonnet-5-5','claude-haiku-5-5'],allowed_models:['claude-opus-5-5','claude-sonnet-5-5','claude-haiku-5-5'],default_model:'claude-opus-5-5',efforts:['low','medium','high'],default_effort:'low',builtin:false,overseas:true}
];
function modelSettings(provider,model){
 return {available:true,providers:modelProviders,config:{provider,base_url:null,model,key_last4:'1234',enabled:true,status:'ok',updated_at:'2026-12-23 00:00:00',effort:'low'}};
}
const Section=load('components/ChatModelSection.tsx').default;
auth.apiFetch=async()=>({ok:true,status:200,json:async()=>modelSettings('anthropic','claude-opus-5-5')});
const sectionPage=mount(Section,{username:env.owner,sectionClass:'x',headingClass:'h'});
await flush();
const formElement=all(sectionPage.tree,n=>typeof n.type==='function'&&n.type.name==='ChatModelForm')[0];
assert(formElement);
const formPage=mount(formElement.type,formElement.props);
await flush();
const rendered=text(formPage.tree);
assert(rendered.includes('当前为保留的兼容接口，建议切换至上方国产模型'));
assert(rendered.includes('国产原生多步工具引擎'));
assert(rendered.includes('生图：'));
assert(rendered.includes('选 Claude 时，Claude 可以直接查看你本轮发送的图片'));
formPage.close();sectionPage.close();
auth.apiFetch=async()=>({ok:true,status:200,json:async()=>modelSettings('dashscope','qwen4-max')});
const dashPage=mount(Section,{username:env.owner,sectionClass:'x',headingClass:'h'});
await flush();
const dashForm=all(dashPage.tree,n=>typeof n.type==='function'&&n.type.name==='ChatModelForm')[0];
assert(dashForm);
const dashFormPage=mount(dashForm.type,dashForm.props);
await flush();
assert(!text(dashFormPage.tree).includes('当前为保留的兼容接口'));
dashFormPage.close();dashPage.close();
process.stdout.write('true');
"""
    assert _frontend_probe(script) is True
