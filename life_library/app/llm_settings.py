"""Local model-provider settings managed by the web UI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from threading import RLock
from urllib.parse import urlparse

SUPPORTED_APIS = {"openai", "anthropic", "gemini", "ollama"}
PROFILE_FIELDS = ("id", "label", "api", "base_url", "model", "api_key")
_LOCK = RLock()


def settings_path() -> Path:
    override = os.environ.get("LIFE_LIBRARY_LLM_SETTINGS", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / "data" / "llm_settings.json"


def _empty_settings() -> dict:
    return {"default_model": None, "providers": []}


def load_settings() -> dict:
    path = settings_path()
    if not path.exists():
        return _empty_settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_settings()
    if not isinstance(data, dict):
        return _empty_settings()
    providers = []
    for item in data.get("providers") or []:
        if isinstance(item, dict) and item.get("id"):
            providers.append({
                key: item.get(key)
                for key in PROFILE_FIELDS
                if item.get(key) not in (None, "")
            })
    default_model = data.get("default_model")
    return {
        "default_model": str(default_model).strip() if default_model else None,
        "providers": providers,
    }


def _write_settings(data: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        # Windows does not fully implement POSIX permissions.
        pass


def public_provider(provider: dict) -> dict:
    return {
        "id": provider["id"],
        "label": provider.get("label") or provider["id"],
        "api": provider.get("api") or "openai",
        "base_url": provider.get("base_url") or "",
        "model": provider.get("model") or "",
        "has_api_key": bool(provider.get("api_key")),
    }


def list_public_providers() -> list[dict]:
    return [public_provider(item) for item in load_settings()["providers"]]


def get_default_model() -> str | None:
    return load_settings().get("default_model")


def _validated_provider(item: dict) -> dict:
    profile_id = str(item.get("id") or "").strip().lower()
    if not profile_id or profile_id in {"auto", "local"}:
        raise ValueError("配置 ID 无效，且不能使用 auto 或 local")
    api = str(item.get("api") or "").strip().lower()
    if api not in SUPPORTED_APIS:
        raise ValueError("服务类型仅支持 openai、anthropic、gemini 或 ollama")
    label = str(item.get("label") or profile_id).strip()
    model = str(item.get("model") or "").strip()
    if not model:
        raise ValueError("模型名称不能为空")
    base_url = str(item.get("base_url") or "").strip().rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Base URL 必须是有效的 http 或 https 地址")
    return {
        "id": profile_id,
        "label": label,
        "api": api,
        "base_url": base_url,
        "model": model,
    }


def upsert_provider(item: dict, *, make_default: bool = False) -> dict:
    with _LOCK:
        settings = load_settings()
        provider = _validated_provider(item)
        existing = next(
            (entry for entry in settings["providers"] if entry["id"] == provider["id"]),
            None,
        )
        new_key = str(item.get("api_key") or "").strip()
        if new_key:
            provider["api_key"] = new_key
        elif existing and existing.get("api_key"):
            provider["api_key"] = existing["api_key"]
        if existing is None:
            settings["providers"].append(provider)
        else:
            settings["providers"] = [
                provider if entry["id"] == provider["id"] else entry
                for entry in settings["providers"]
            ]
        if make_default:
            settings["default_model"] = provider["id"]
        _write_settings(settings)
        return public_provider(provider)


def delete_provider(profile_id: str) -> bool:
    with _LOCK:
        settings = load_settings()
        providers = settings["providers"]
        remaining = [item for item in providers if item["id"] != profile_id]
        if len(remaining) == len(providers):
            return False
        settings["providers"] = remaining
        if settings.get("default_model") == profile_id:
            settings["default_model"] = "auto"
        _write_settings(settings)
        return True


def set_default_model(model_id: str) -> str:
    normalized = model_id.strip().lower()
    if not normalized:
        raise ValueError("模型 ID 不能为空")
    with _LOCK:
        settings = load_settings()
        settings["default_model"] = normalized
        _write_settings(settings)
        return normalized
