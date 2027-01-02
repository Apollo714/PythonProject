"""Configurable model-provider catalog and API adapters."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
import os
import re
import time
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from app.llm_settings import load_settings as load_ui_settings

MODEL_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SUPPORTED_APIS = {"openai", "anthropic", "gemini", "ollama"}
API_ALIASES = {
    "openai-compatible": "openai",
    "openai_compatible": "openai",
    "claude": "anthropic",
    "google": "gemini",
}

DEFAULTS = {
    "openai": ("https://api.openai.com/v1", "gpt-4.1-mini", "OPENAI_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1", "claude-sonnet-4-5", "ANTHROPIC_API_KEY"),
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta",
        "gemini-2.5-flash",
        "GEMINI_API_KEY",
    ),
    "ollama": ("http://127.0.0.1:11434", "qwen2.5:7b", None),
}

_OLLAMA_PROBE_CACHE: dict[str, tuple[float, bool]] = {}


class ModelConfigError(ValueError):
    """Raised when a requested model is unknown or unavailable."""


@dataclass(frozen=True)
class ProviderConfig:
    id: str
    label: str
    api: str
    base_url: str
    model: str
    api_key_env: str | None
    enabled: bool = True
    timeout_seconds: float = 120.0
    connect_timeout_seconds: float = 5.0
    temperature: float | None = 0.2
    max_tokens: int = 1024
    extra_headers: tuple[tuple[str, str], ...] = ()
    api_key_value: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ProviderReply:
    text: str
    provider: str


def _truthy(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off", "disabled"}


def _number(
    value: Any,
    name: str,
    *,
    default: float,
    minimum: float,
    maximum: float,
    nullable: bool = False,
) -> float | None:
    if value is None:
        if nullable:
            return None
        value = default
    if isinstance(value, bool):
        raise ValueError(f"{name} 必须是数字")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} 必须是数字") from error
    if not minimum <= parsed <= maximum:
        raise ValueError(f"{name} 必须在 {minimum:g} 到 {maximum:g} 之间")
    return parsed


def _integer(value: Any, name: str, *, default: int, minimum: int, maximum: int) -> int:
    if value is None:
        value = default
    if isinstance(value, bool):
        raise ValueError(f"{name} 必须是整数")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} 必须是整数") from error
    if str(parsed) != str(value).strip() and not isinstance(value, int):
        raise ValueError(f"{name} 必须是整数")
    if not minimum <= parsed <= maximum:
        raise ValueError(f"{name} 必须在 {minimum} 到 {maximum} 之间")
    return parsed


def _normalize_api(value: Any) -> str:
    api = str(value or "").strip().lower()
    api = API_ALIASES.get(api, api)
    if api not in SUPPORTED_APIS:
        supported = "、".join(sorted(SUPPORTED_APIS))
        raise ValueError(f"api 仅支持 {supported}")
    return api


def _validate_base_url(value: Any) -> str:
    base_url = str(value or "").strip().rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("base_url 必须是有效的 http 或 https 地址")
    return base_url


def _extra_headers(value: Any) -> tuple[tuple[str, str], ...]:
    if value is None:
        return ()
    if not isinstance(value, dict):
        raise ValueError("headers 必须是字符串键值对象")
    headers: list[tuple[str, str]] = []
    for key, item in value.items():
        header = str(key).strip()
        if not header or any(char in header for char in "\r\n:"):
            raise ValueError("headers 中包含无效名称")
        text = str(item).strip()
        if "\r" in text or "\n" in text:
            raise ValueError("headers 中包含无效值")
        headers.append((header, text))
    return tuple(headers)


def _profile(
    item: dict[str, Any],
    *,
    default_id: str | None = None,
    default_label: str | None = None,
    default_api: str | None = None,
    default_base_url: str | None = None,
    default_model: str | None = None,
    default_key_env: str | None | object = ...,
) -> ProviderConfig:
    profile_id = str(item.get("id", default_id or "")).strip().lower()
    if not MODEL_ID_PATTERN.fullmatch(profile_id) or profile_id in {"auto", "local"}:
        raise ValueError("id 必须是小写字母、数字、点、短横线或下划线，不能使用 auto/local")

    api = _normalize_api(item.get("api", default_api))
    base_url = _validate_base_url(item.get("base_url", default_base_url or DEFAULTS[api][0]))
    model = str(item.get("model", default_model or DEFAULTS[api][1])).strip()
    if not model:
        raise ValueError("model 不能为空")

    if "api_key_env" in item:
        key_env_value = item["api_key_env"]
    elif default_key_env is not ...:
        key_env_value = default_key_env
    else:
        key_env_value = DEFAULTS[api][2]
    api_key_env = str(key_env_value).strip() if key_env_value else None

    enabled = item.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError("enabled 必须是布尔值")

    return ProviderConfig(
        id=profile_id,
        label=str(item.get("label", default_label or profile_id)).strip() or profile_id,
        api=api,
        base_url=base_url,
        model=model,
        api_key_env=api_key_env,
        enabled=enabled,
        timeout_seconds=float(_number(
            item.get("timeout_seconds"),
            "timeout_seconds",
            default=120.0,
            minimum=1,
            maximum=600,
        )),
        connect_timeout_seconds=float(_number(
            item.get("connect_timeout_seconds"),
            "connect_timeout_seconds",
            default=2.0 if api == "ollama" else 5.0,
            minimum=0.2,
            maximum=60,
        )),
        temperature=_number(
            item["temperature"] if "temperature" in item else 0.2,
            "temperature",
            default=0.2,
            minimum=0,
            maximum=2,
            nullable=True,
        ),
        max_tokens=_integer(
            item.get("max_tokens"),
            "max_tokens",
            default=1024,
            minimum=1,
            maximum=32000,
        ),
        extra_headers=_extra_headers(item.get("headers")),
    )


def _legacy_profiles() -> list[ProviderConfig]:
    mode = os.environ.get("LIFE_LIBRARY_LLM", "auto").strip().lower()
    profiles: list[ProviderConfig] = []

    if _truthy(os.environ.get("OLLAMA_ENABLED"), default=True):
        profiles.append(_profile(
            {
                "base_url": os.environ.get("OLLAMA_BASE_URL", DEFAULTS["ollama"][0]),
                "model": os.environ.get("OLLAMA_MODEL", DEFAULTS["ollama"][1]),
            },
            default_id="ollama",
            default_label="Ollama",
            default_api="ollama",
            default_key_env=None,
        ))

    if os.environ.get("OPENAI_API_KEY") or mode == "openai":
        profiles.append(_profile(
            {
                "base_url": os.environ.get("OPENAI_BASE_URL", DEFAULTS["openai"][0]),
                "model": os.environ.get("OPENAI_MODEL", DEFAULTS["openai"][1]),
            },
            default_id="openai",
            default_label="OpenAI",
            default_api="openai",
            default_key_env="OPENAI_API_KEY",
        ))

    if os.environ.get("ANTHROPIC_API_KEY") or mode in {"anthropic", "claude"}:
        profiles.append(_profile(
            {
                "base_url": os.environ.get("ANTHROPIC_BASE_URL", DEFAULTS["anthropic"][0]),
                "model": os.environ.get("ANTHROPIC_MODEL", DEFAULTS["anthropic"][1]),
            },
            default_id="anthropic",
            default_label="Anthropic",
            default_api="anthropic",
            default_key_env="ANTHROPIC_API_KEY",
        ))

    gemini_key_env = (
        "GEMINI_API_KEY"
        if os.environ.get("GEMINI_API_KEY")
        else "GOOGLE_API_KEY"
        if os.environ.get("GOOGLE_API_KEY")
        else "GEMINI_API_KEY"
    )
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or mode in {"gemini", "google"}:
        profiles.append(_profile(
            {
                "base_url": os.environ.get("GEMINI_BASE_URL", DEFAULTS["gemini"][0]),
                "model": os.environ.get("GEMINI_MODEL", DEFAULTS["gemini"][1]),
            },
            default_id="gemini",
            default_label="Google Gemini",
            default_api="gemini",
            default_key_env=gemini_key_env,
        ))

    if os.environ.get("DEEPSEEK_API_KEY") or mode == "deepseek":
        profiles.append(_profile(
            {
                "base_url": os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
                "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
            },
            default_id="deepseek",
            default_label="DeepSeek",
            default_api="openai",
            default_key_env="DEEPSEEK_API_KEY",
        ))

    return profiles


def _custom_profiles(warnings: list[str]) -> list[ProviderConfig]:
    raw = os.environ.get("LIFE_LIBRARY_MODELS", "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        warnings.append(f"LIFE_LIBRARY_MODELS 不是有效 JSON：{error.msg}")
        return []

    if isinstance(parsed, dict):
        parsed = parsed.get("models")
    if not isinstance(parsed, list):
        warnings.append("LIFE_LIBRARY_MODELS 必须是模型配置数组")
        return []

    profiles: list[ProviderConfig] = []
    for index, item in enumerate(parsed):
        if not isinstance(item, dict):
            warnings.append(f"LIFE_LIBRARY_MODELS[{index}] 必须是对象")
            continue
        try:
            profiles.append(_profile(item))
        except ValueError as error:
            warnings.append(f"LIFE_LIBRARY_MODELS[{index}]：{error}")
    return profiles


def _registry() -> tuple[list[ProviderConfig], list[str]]:
    warnings: list[str] = []
    try:
        profiles = _legacy_profiles()
    except ValueError as error:
        warnings.append(f"内置模型配置无效：{error}")
        profiles = []

    for custom in _custom_profiles(warnings):
        existing = next((index for index, profile in enumerate(profiles) if profile.id == custom.id), None)
        if existing is None:
            profiles.append(custom)
        else:
            profiles[existing] = custom
    for item in load_ui_settings().get("providers", []):
        if not isinstance(item, dict):
            continue
        try:
            payload = {
                key: item.get(key)
                for key in ("id", "label", "api", "base_url", "model")
            }
            payload["api_key_env"] = None
            custom = replace(
                _profile(payload),
                api_key_value=str(item.get("api_key") or "").strip() or None,
            )
        except ValueError as error:
            warnings.append(f"界面模型配置 {item.get('id', '?')} 无效：{error}")
            continue
        existing = next((index for index, profile in enumerate(profiles) if profile.id == custom.id), None)
        if existing is None:
            profiles.append(custom)
        else:
            profiles[existing] = custom
    return profiles, warnings


def _is_available(profile: ProviderConfig) -> bool:
    if _models_disabled():
        return False
    if not profile.enabled:
        return False
    if profile.api_key_value:
        return True
    if profile.api_key_env is None:
        return True
    return bool(os.environ.get(profile.api_key_env, "").strip())


def _ollama_reachable(base_url: str) -> bool:
    now = time.monotonic()
    cached = _OLLAMA_PROBE_CACHE.get(base_url)
    if cached and now - cached[0] < 10:
        return cached[1]
    hostname = (urlparse(base_url).hostname or "").lower()
    try:
        with httpx.Client(
            timeout=httpx.Timeout(0.8, connect=0.35),
            trust_env=hostname not in {"127.0.0.1", "localhost", "::1"},
        ) as client:
            response = client.get(_join_url(base_url, "/api/tags"))
            reachable = response.status_code < 500
    except httpx.HTTPError:
        reachable = False
    _OLLAMA_PROBE_CACHE[base_url] = (now, reachable)
    return reachable


def _profile_ready(profile: ProviderConfig, probe_ollama: bool) -> bool:
    if not _is_available(profile):
        return False
    if profile.api == "ollama" and probe_ollama:
        return _ollama_reachable(profile.base_url)
    return True


def _models_disabled() -> bool:
    if load_ui_settings().get("default_model"):
        return False
    if os.environ.get("LIFE_LIBRARY_DEFAULT_MODEL", "").strip():
        return False
    mode = os.environ.get("LIFE_LIBRARY_LLM", "auto").strip().lower()
    return mode in {"off", "none", "disabled"}


def _profile_by_id(profiles: list[ProviderConfig], profile_id: str) -> ProviderConfig | None:
    return next((profile for profile in profiles if profile.id == profile_id), None)


def _default_selection(profiles: list[ProviderConfig], warnings: list[str]) -> str:
    stored_default = load_ui_settings().get("default_model")
    if stored_default:
        normalized = str(stored_default).strip().lower()
        if normalized in {"auto", "local"} or _profile_by_id(profiles, normalized):
            return normalized
    explicit = os.environ.get("LIFE_LIBRARY_DEFAULT_MODEL", "").strip().lower()
    if explicit:
        if explicit in {"auto", "local"} or _profile_by_id(profiles, explicit):
            return explicit
        warnings.append(f"LIFE_LIBRARY_DEFAULT_MODEL 指向未配置的模型：{explicit}")

    mode = os.environ.get("LIFE_LIBRARY_LLM", "auto").strip().lower()
    if mode in {"off", "none", "disabled"}:
        return "local"
    if mode in {"auto", ""}:
        return "auto"
    mode = API_ALIASES.get(mode, mode)
    if _profile_by_id(profiles, mode):
        return mode
    if mode in SUPPORTED_APIS:
        return mode
    return "local"


def _effective_default(
    profiles: list[ProviderConfig],
    warnings: list[str],
    *,
    probe_ollama: bool = True,
) -> str:
    selected = _default_selection(profiles, warnings)
    if selected == "local":
        return "local"
    if selected == "auto":
        return "auto" if any(_profile_ready(p, probe_ollama) for p in profiles) else "local"
    profile = _profile_by_id(profiles, selected)
    return selected if profile and _profile_ready(profile, probe_ollama) else "local"


def model_catalog(*, probe_ollama: bool = True) -> dict[str, Any]:
    profiles, warnings = _registry()
    models: list[dict[str, Any]] = [
        {
            "id": "auto",
            "label": "自动选择",
            "api": "auto",
            "model": None,
            "available": True,
            "kind": "auto",
        },
        {
            "id": "local",
            "label": "仅本地检索",
            "api": "local",
            "model": None,
            "available": True,
            "kind": "local",
        },
    ]
    for profile in profiles:
        models.append({
            "id": profile.id,
            "label": profile.label,
            "api": profile.api,
            "model": profile.model,
            "available": _profile_ready(profile, probe_ollama),
            "kind": "model",
        })
    return {
        "default_model": _effective_default(profiles, warnings),
        "models": models,
        "warnings": warnings,
    }


def resolve_model_id(model_id: str | None) -> str:
    profiles, warnings = _registry()
    if model_id is None:
        return _effective_default(profiles, warnings)

    normalized = model_id.strip().lower()
    if normalized in {"auto", "local"}:
        return normalized
    if _models_disabled():
        raise ModelConfigError("模型调用已关闭")
    profile = _profile_by_id(profiles, normalized)
    if profile is None:
        raise ModelConfigError(f"未找到模型：{normalized}")
    if not _is_available(profile):
        missing = profile.api_key_env if profile.api_key_env else "配置"
        raise ModelConfigError(f"模型 {normalized} 尚未配置（缺少 {missing}）")
    return normalized


def provider_name(model_id: str | None = None) -> str:
    try:
        selected = resolve_model_id(model_id)
    except ModelConfigError:
        return "local"
    if selected in {"auto", "local"}:
        return selected
    profiles, _ = _registry()
    profile = _profile_by_id(profiles, selected)
    if profile is None:
        return "local"
    return f"{profile.id}:{profile.model}"


def _api_key(profile: ProviderConfig) -> str | None:
    if profile.api_key_value:
        return profile.api_key_value
    if profile.api_key_env is None:
        return None
    value = os.environ.get(profile.api_key_env, "").strip()
    if not value:
        raise ValueError(f"未配置 {profile.api_key_env}")
    return value


def _headers(profile: ProviderConfig, api_key: str | None = None) -> dict[str, str]:
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    headers.update(dict(profile.extra_headers))
    return headers


def _join_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def _is_loopback(base_url: str) -> bool:
    hostname = (urlparse(base_url).hostname or "").lower()
    return hostname in {"127.0.0.1", "localhost", "::1"}


def _http_client(profile: ProviderConfig) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(
            profile.timeout_seconds,
            connect=profile.connect_timeout_seconds,
        ),
        trust_env=not _is_loopback(profile.base_url),
    )


def _content_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts).strip()
    return ""


async def _openai_request(profile: ProviderConfig, messages: list[dict]) -> ProviderReply:
    api_key = _api_key(profile)
    payload: dict[str, Any] = {"model": profile.model, "messages": messages}
    if profile.temperature is not None:
        payload["temperature"] = profile.temperature
    async with _http_client(profile) as client:
        response = await client.post(
            _join_url(profile.base_url, "/chat/completions"),
            headers=_headers(profile, api_key),
            json=payload,
        )
        response.raise_for_status()
        body = response.json()
    text = _content_text(body["choices"][0]["message"].get("content"))
    if not text:
        raise ValueError("模型返回了空内容")
    return ProviderReply(text, f"{profile.id}:{profile.model}")


def _anthropic_messages(messages: list[dict]) -> tuple[str, list[dict[str, str]]]:
    system_parts: list[str] = []
    converted: list[dict[str, str]] = []
    for message in messages:
        role = str(message.get("role", "")).lower()
        content = str(message.get("content", ""))
        if role == "system":
            if content:
                system_parts.append(content)
            continue
        if role not in {"user", "assistant"}:
            raise ValueError(f"Anthropic 不支持消息角色：{role or 'unknown'}")
        converted.append({"role": role, "content": content})
    return "\n\n".join(system_parts), converted


async def _anthropic_request(profile: ProviderConfig, messages: list[dict]) -> ProviderReply:
    api_key = _api_key(profile)
    system, converted = _anthropic_messages(messages)
    headers = _headers(profile)
    headers.pop("Authorization", None)
    if api_key:
        headers["x-api-key"] = api_key
    if not any(name.lower() == "anthropic-version" for name in headers):
        headers["anthropic-version"] = "2023-06-01"
    payload: dict[str, Any] = {
        "model": profile.model,
        "max_tokens": profile.max_tokens,
        "messages": converted,
    }
    if system:
        payload["system"] = system
    if profile.temperature is not None:
        payload["temperature"] = profile.temperature
    async with _http_client(profile) as client:
        response = await client.post(
            _join_url(profile.base_url, "/messages"),
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        body = response.json()
    text = "".join(
        str(item.get("text", ""))
        for item in body.get("content", [])
        if item.get("type") == "text"
    ).strip()
    if not text:
        raise ValueError("模型返回了空内容")
    return ProviderReply(text, f"{profile.id}:{profile.model}")


def _gemini_messages(messages: list[dict]) -> tuple[str, list[dict[str, Any]]]:
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []
    for message in messages:
        role = str(message.get("role", "")).lower()
        content = str(message.get("content", ""))
        if role == "system":
            if content:
                system_parts.append(content)
            continue
        if role not in {"user", "assistant"}:
            raise ValueError(f"Gemini 不支持消息角色：{role or 'unknown'}")
        contents.append({
            "role": "model" if role == "assistant" else "user",
            "parts": [{"text": content}],
        })
    return "\n\n".join(system_parts), contents


async def _gemini_request(profile: ProviderConfig, messages: list[dict]) -> ProviderReply:
    api_key = _api_key(profile)
    system, contents = _gemini_messages(messages)
    model_name = quote(profile.model.removeprefix("models/"), safe="")
    payload: dict[str, Any] = {"contents": contents}
    generation: dict[str, Any] = {"maxOutputTokens": profile.max_tokens}
    if profile.temperature is not None:
        generation["temperature"] = profile.temperature
    payload["generationConfig"] = generation
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    params = {"key": api_key} if api_key else None
    async with _http_client(profile) as client:
        response = await client.post(
            _join_url(profile.base_url, f"/models/{model_name}:generateContent"),
            headers=_headers(profile),
            params=params,
            json=payload,
        )
        response.raise_for_status()
        body = response.json()
    candidates = body.get("candidates") or []
    if not candidates:
        block = (body.get("promptFeedback") or {}).get("blockReason")
        raise ValueError(f"Gemini 未返回候选内容：{block or 'unknown'}")
    parts = ((candidates[0].get("content") or {}).get("parts") or [])
    text = "".join(
        str(part.get("text", ""))
        for part in parts
        if not part.get("thought")
    ).strip()
    if not text:
        raise ValueError("模型返回了空内容")
    return ProviderReply(text, f"{profile.id}:{profile.model}")


async def _ollama_request(profile: ProviderConfig, messages: list[dict]) -> ProviderReply:
    api_key = _api_key(profile)
    payload: dict[str, Any] = {
        "model": profile.model,
        "messages": messages,
        "stream": False,
    }
    if profile.temperature is not None:
        payload["options"] = {"temperature": profile.temperature}
    async with _http_client(profile) as client:
        response = await client.post(
            _join_url(profile.base_url, "/api/chat"),
            headers=_headers(profile, api_key),
            json=payload,
        )
        response.raise_for_status()
        body = response.json()
    text = _content_text(body.get("message", {}).get("content") or body.get("response"))
    if not text:
        raise ValueError("模型返回了空内容")
    return ProviderReply(text, f"{profile.id}:{profile.model}")


async def call_provider(profile: ProviderConfig, messages: list[dict]) -> ProviderReply:
    if profile.api == "openai":
        return await _openai_request(profile, messages)
    if profile.api == "anthropic":
        return await _anthropic_request(profile, messages)
    if profile.api == "gemini":
        return await _gemini_request(profile, messages)
    if profile.api == "ollama":
        return await _ollama_request(profile, messages)
    raise ValueError(f"不支持的模型 API：{profile.api}")


async def generate(messages: list[dict], model_id: str | None = None) -> ProviderReply | None:
    profiles, warnings = _registry()
    try:
        selected = (
            _effective_default(profiles, warnings)
            if model_id is None
            else resolve_model_id(model_id)
        )
    except ModelConfigError:
        return None

    if selected == "local":
        return None
    if selected == "auto":
        candidates = [profile for profile in profiles if _is_available(profile)]
    else:
        profile = _profile_by_id(profiles, selected)
        candidates = [profile] if profile and _is_available(profile) else []

    for profile in candidates:
        try:
            return await call_provider(profile, messages)
        except (httpx.HTTPError, AttributeError, KeyError, ValueError, IndexError, TypeError):
            continue
    return None
