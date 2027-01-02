"""Checks for configurable model selection and provider API adapters."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

import app.agent as agent_module
from app.main import app
from app.model_api import ProviderReply, model_catalog
import app.model_api as model_api


ENV_NAMES = (
    "LIFE_LIBRARY_DEFAULT_MODEL",
    "LIFE_LIBRARY_MODELS",
    "LIFE_LIBRARY_LLM_SETTINGS",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_MODEL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_MODEL",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GEMINI_BASE_URL",
    "GEMINI_MODEL",
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
    "OLLAMA_ENABLED",
    "OLLAMA_BASE_URL",
    "OLLAMA_MODEL",
)


@pytest.fixture(autouse=True)
def isolated_model_environment(monkeypatch, tmp_path):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LIFE_LIBRARY_LLM_SETTINGS", str(tmp_path / "llm_settings.json"))
    monkeypatch.setenv("LIFE_LIBRARY_LLM", "off")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DB", str(tmp_path / "library.db"))
    with TestClient(app) as test_client:
        yield test_client


def install_mock_transport(monkeypatch, handler):
    def client_factory(_profile):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(model_api, "_http_client", client_factory)


def test_catalog_lists_custom_profiles_without_exposing_keys(monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DEFAULT_MODEL", "auto")
    monkeypatch.setenv("SECRET_MODEL_TOKEN", "super-secret-value")
    monkeypatch.setenv("LIFE_LIBRARY_MODELS", json.dumps([
        {
            "id": "local-vllm",
            "label": "本机 vLLM",
            "api": "openai",
            "base_url": "http://127.0.0.1:8001/v1",
            "model": "qwen-test",
            "api_key_env": None,
        },
        {
            "id": "claude",
            "label": "Claude",
            "api": "anthropic",
            "base_url": "https://anthropic.example/v1",
            "model": "claude-test",
            "api_key_env": "SECRET_MODEL_TOKEN",
        },
    ]))

    catalog = model_catalog()
    models = {item["id"]: item for item in catalog["models"]}
    assert models["local-vllm"]["available"] is True
    assert models["local-vllm"]["api"] == "openai"
    assert models["claude"]["available"] is True
    assert "super-secret-value" not in json.dumps(catalog)
    assert "SECRET_MODEL_TOKEN" not in json.dumps(catalog)


def test_offline_ollama_is_marked_unavailable_and_falls_back_to_local(monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DEFAULT_MODEL", "auto")
    monkeypatch.setattr(model_api, "_ollama_reachable", lambda _base_url: False)

    catalog = model_catalog()
    ollama = next(item for item in catalog["models"] if item["id"] == "ollama")
    assert ollama["available"] is False
    assert catalog["default_model"] == "local"
    assert model_api.provider_name() == "local"


def test_ui_provider_api_persists_key_without_returning_it(client):
    payload = {
        "id": "ui-openai",
        "label": "界面 OpenAI",
        "api": "openai",
        "base_url": "https://models.example/v1",
        "model": "ui-model",
        "api_key": "ui-secret-key",
        "make_default": True,
    }
    response = client.post("/api/ai/providers", json=payload)
    assert response.status_code == 200
    assert "ui-secret-key" not in response.text
    body = response.json()
    assert body["provider"]["has_api_key"] is True
    assert body["default_model"] == "ui-openai"
    assert any(
        item["id"] == "ui-openai" and item["available"] is True
        for item in body["catalog"]["models"]
    )

    providers = client.get("/api/ai/providers")
    assert providers.status_code == 200
    assert "ui-secret-key" not in providers.text
    assert providers.json()["providers"][0]["has_api_key"] is True

    edited = client.post("/api/ai/providers", json={
        **payload,
        "label": "改名后的 OpenAI",
        "api_key": None,
        "make_default": False,
    })
    assert edited.status_code == 200
    assert edited.json()["provider"]["label"] == "改名后的 OpenAI"
    assert edited.json()["provider"]["has_api_key"] is True

    removed = client.delete("/api/ai/providers/ui-openai")
    assert removed.status_code == 200
    assert all(item["id"] != "ui-openai" for item in removed.json()["catalog"]["models"])
    assert removed.json()["default_model"] == "auto"


def test_openai_compatible_adapter_sends_chat_completion_request(monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DEFAULT_MODEL", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://models.example/v1")
    monkeypatch.setenv("OPENAI_MODEL", "test-openai")
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "OpenAI 回答"}}],
        })

    install_mock_transport(monkeypatch, handler)
    reply = asyncio.run(model_api.generate(
        [{"role": "user", "content": "你好"}],
        model_id="openai",
    ))

    assert reply == ProviderReply("OpenAI 回答", "openai:test-openai")
    assert captured["url"] == "https://models.example/v1/chat/completions"
    assert captured["authorization"] == "Bearer openai-key"
    assert captured["body"]["model"] == "test-openai"
    assert captured["body"]["messages"] == [{"role": "user", "content": "你好"}]


def test_anthropic_adapter_maps_system_and_messages(monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DEFAULT_MODEL", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://anthropic.example/v1")
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-test")
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("x-api-key")
        captured["version"] = request.headers.get("anthropic-version")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "content": [{"type": "text", "text": "Anthropic 回答"}],
        })

    install_mock_transport(monkeypatch, handler)
    reply = asyncio.run(model_api.generate(
        [
            {"role": "system", "content": "系统要求"},
            {"role": "user", "content": "你好"},
        ],
        model_id="anthropic",
    ))

    assert reply == ProviderReply("Anthropic 回答", "anthropic:claude-test")
    assert captured["url"] == "https://anthropic.example/v1/messages"
    assert captured["key"] == "anthropic-key"
    assert captured["version"] == "2023-06-01"
    assert captured["body"]["system"] == "系统要求"
    assert captured["body"]["messages"] == [{"role": "user", "content": "你好"}]
    assert captured["body"]["max_tokens"] == 1024


def test_gemini_adapter_uses_generate_content_protocol(monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DEFAULT_MODEL", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.setenv("GEMINI_BASE_URL", "https://gemini.example/v1beta")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["key"] = request.url.params.get("key")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "candidates": [{
                "content": {"parts": [{"text": "Gemini 回答"}]},
            }],
        })

    install_mock_transport(monkeypatch, handler)
    reply = asyncio.run(model_api.generate(
        [
            {"role": "system", "content": "系统要求"},
            {"role": "user", "content": "你好"},
        ],
        model_id="gemini",
    ))

    assert reply == ProviderReply("Gemini 回答", "gemini:gemini-test")
    assert captured["url"].startswith(
        "https://gemini.example/v1beta/models/gemini-test:generateContent"
    )
    assert captured["key"] == "gemini-key"
    assert captured["body"]["systemInstruction"] == {"parts": [{"text": "系统要求"}]}
    assert captured["body"]["contents"][0]["role"] == "user"


def test_ollama_adapter_uses_native_chat_protocol(monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DEFAULT_MODEL", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen-test")
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "message": {"content": "Ollama 回答"},
        })

    install_mock_transport(monkeypatch, handler)
    reply = asyncio.run(model_api.generate(
        [{"role": "user", "content": "你好"}],
        model_id="ollama",
    ))

    assert reply == ProviderReply("Ollama 回答", "ollama:qwen-test")
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["body"]["model"] == "qwen-test"
    assert captured["body"]["stream"] is False
    assert captured["body"]["options"]["temperature"] == 0.2


def test_auto_mode_tries_configured_profiles_in_order(monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_LLM", "auto")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.setenv("OPENAI_MODEL", "fallback-model")
    attempted = []

    def handler(request):
        attempted.append(str(request.url))
        if request.url.host == "127.0.0.1":
            return httpx.Response(503, json={"error": "offline"})
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "云端回答"}}],
        })

    install_mock_transport(monkeypatch, handler)
    reply = asyncio.run(model_api.generate(
        [{"role": "user", "content": "你好"}],
        model_id=None,
    ))

    assert reply == ProviderReply("云端回答", "openai:fallback-model")
    assert attempted[0] == "http://127.0.0.1:11434/api/chat"
    assert attempted[-1] == "https://api.openai.com/v1/chat/completions"


def test_legacy_off_switch_disables_all_model_calls(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    attempted = []

    def handler(request):
        attempted.append(str(request.url))
        return httpx.Response(200, json={})

    install_mock_transport(monkeypatch, handler)
    reply = asyncio.run(model_api.generate(
        [{"role": "user", "content": "你好"}],
        model_id="openai",
    ))

    assert reply is None
    assert attempted == []
    assert next(
        item for item in model_catalog()["models"] if item["id"] == "openai"
    )["available"] is False


def test_agent_endpoint_uses_selected_model_and_lists_catalog(client, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_LLM", "auto")
    monkeypatch.setenv("LIFE_LIBRARY_MODELS", json.dumps([{
        "id": "local-vllm",
        "label": "本机 vLLM",
        "api": "openai",
        "base_url": "http://127.0.0.1:8001/v1",
        "model": "qwen-test",
        "api_key_env": None,
    }]))

    catalog_response = client.get("/api/ai/models")
    assert catalog_response.status_code == 200
    catalog = catalog_response.json()
    assert any(item["id"] == "local-vllm" for item in catalog["models"])

    captured = {}

    async def fake_generate(messages, model_id=None):
        captured["model_id"] = model_id
        return ProviderReply("模型回答", "local-vllm:qwen-test")

    monkeypatch.setattr(agent_module, "generate", fake_generate)
    response = client.post("/api/agent/ask", json={
        "question": "qqzxv 987654",
        "model_id": "local-vllm",
    })

    assert response.status_code == 200
    assert captured["model_id"] == "local-vllm"
    assert response.json()["provider"] == "local-vllm:qwen-test"


def test_agent_endpoint_rejects_unknown_or_unconfigured_models(client, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_LLM", "auto")
    monkeypatch.setenv("LIFE_LIBRARY_MODELS", json.dumps([{
        "id": "not-ready",
        "label": "未配置模型",
        "api": "openai",
        "base_url": "https://models.example/v1",
        "model": "test-model",
        "api_key_env": "MISSING_MODEL_KEY",
    }]))

    unknown = client.post("/api/agent/ask", json={
        "question": "你好",
        "model_id": "does-not-exist",
    })
    unavailable = client.post("/api/agent/ask", json={
        "question": "你好",
        "model_id": "not-ready",
    })

    assert unknown.status_code == 422
    assert unavailable.status_code == 422
    assert "尚未配置" in unavailable.json()["detail"]
