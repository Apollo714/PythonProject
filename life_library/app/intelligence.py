"""HTTP endpoints for hybrid search and the evidence-first reading agent."""

from uuid import uuid4
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.agent import ask, get_run
from app.llm_settings import (
    delete_provider,
    get_default_model,
    list_public_providers,
    set_default_model,
    upsert_provider,
)
from app.model_api import (
    MODEL_ID_PATTERN,
    ModelConfigError,
    model_catalog,
    provider_name,
    resolve_model_id,
)
from app.retrieval import hybrid_search, index_status, rebuild_index

router = APIRouter(prefix="/api", tags=["reading intelligence"])


class AgentQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=80)
    source_id: int | None = Field(default=None, gt=0)
    model_id: str | None = Field(
        default=None,
        max_length=64,
        pattern=f"^(?:auto|local|{MODEL_ID_PATTERN.pattern[1:-1]})$",
    )


class ProviderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$",
    )
    label: str = Field(min_length=1, max_length=80)
    api: Literal["openai", "anthropic", "gemini", "ollama"]
    base_url: str = Field(min_length=8, max_length=1000)
    model: str = Field(min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=2000)
    make_default: bool = False


class DefaultModelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str = Field(min_length=1, max_length=64)


@router.get("/ai/status")
def ai_status() -> dict:
    provider = provider_name()
    catalog = model_catalog()
    return {
        **index_status(),
        "provider": provider,
        "default_model": catalog["default_model"],
        "models": catalog["models"],
        "model_warnings": catalog["warnings"],
        "mode": "local_retrieval" if provider == "local" else (
            "auto" if provider == "auto" else "model_configured"
        ),
    }


@router.get("/ai/models")
def ai_models() -> dict:
    return model_catalog()


@router.get("/ai/providers")
def ai_providers() -> dict:
    return {
        "default_model": get_default_model(),
        "providers": list_public_providers(),
        "catalog": model_catalog(),
    }


@router.post("/ai/providers")
def save_ai_provider(item: ProviderInput) -> dict:
    if item.id in {"auto", "local"}:
        raise HTTPException(422, "配置 ID 不能使用 auto 或 local")
    try:
        saved = upsert_provider(item.model_dump(), make_default=item.make_default)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {
        "provider": saved,
        "catalog": model_catalog(),
        "default_model": get_default_model(),
    }


@router.delete("/ai/providers/{profile_id}")
def remove_ai_provider(profile_id: str) -> dict:
    if not delete_provider(profile_id):
        raise HTTPException(404, "未找到该界面模型配置")
    return {
        "deleted": profile_id,
        "catalog": model_catalog(),
        "default_model": get_default_model(),
    }


@router.post("/ai/default")
def choose_default_model(item: DefaultModelInput) -> dict:
    catalog = model_catalog()
    if item.model_id not in {model["id"] for model in catalog["models"]}:
        raise HTTPException(422, "未找到该模型配置")
    try:
        selected = set_default_model(item.model_id)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {
        "default_model": selected,
        "catalog": model_catalog(),
    }


@router.post("/ai/index")
def reindex() -> dict:
    return {**rebuild_index(), "provider": provider_name()}


@router.get("/search/hybrid")
def search(
    q: str = Query(min_length=1, max_length=500),
    limit: int = Query(default=8, ge=1, le=30),
    source_id: int | None = Query(default=None, gt=0),
) -> dict:
    results = hybrid_search(q, limit=limit, source_id=source_id)
    return {"query": q, "count": len(results), "results": results}


@router.post("/agent/ask")
async def agent_ask(item: AgentQuestion) -> dict:
    conversation_id = item.conversation_id or uuid4().hex
    if not all(char.isalnum() or char in "-_" for char in conversation_id):
        raise HTTPException(422, "会话标识无效")
    model_id = item.model_id
    if model_id is not None:
        try:
            model_id = resolve_model_id(model_id)
        except ModelConfigError as error:
            raise HTTPException(422, str(error)) from error
    return await ask(item.question.strip(), conversation_id, item.source_id, model_id)


@router.get("/agent/runs/{run_id}")
def agent_run(run_id: int) -> dict:
    result = get_run(run_id)
    if result is None:
        raise HTTPException(404, "未找到这次阅读助手记录")
    return result
