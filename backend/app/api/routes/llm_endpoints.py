import time
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.llm_factory import build_llm
from app.core.database import get_db
from app.core.security import require_role, ROLE_ADMIN
from app.models.governance import LlmEndpoint, SecretVault
from app.models.user import User
from app.services.vault import get_secret_value_by_id

router = APIRouter(prefix="/llm-endpoints", tags=["llm-endpoints"])

PROVIDER_CATALOG = [
    {
        "id": "openai",
        "name": "OpenAI",
        "subtitle": "GPT-4o, GPT-4.1, o3-mini",
        "deployment": "CLOUD",
        "requires_secret": True,
        "requires_base_url": False,
        "default_base_url": "https://api.openai.com/v1",
        "suggested_models": ["gpt-4o", "gpt-4o-mini", "gpt-4.1"],
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "subtitle": "Claude Sonnet 4.6, Opus 4.6, Haiku",
        "deployment": "CLOUD",
        "requires_secret": True,
        "requires_base_url": False,
        "default_base_url": "",
        "suggested_models": ["claude-sonnet-4-6", "claude-haiku-4-5-20251001", "claude-opus-4-6"],
    },
    {
        "id": "gemini",
        "name": "Gemini",
        "subtitle": "Gemini 2.5 Pro, Flash",
        "deployment": "CLOUD",
        "requires_secret": True,
        "requires_base_url": False,
        "default_base_url": "",
        "suggested_models": ["gemini-2.5-pro", "gemini-2.5-flash"],
    },
    {
        "id": "bedrock",
        "name": "AWS Bedrock",
        "subtitle": "Multi-model marketplace",
        "deployment": "CLOUD",
        "requires_secret": False,
        "requires_base_url": False,
        "default_base_url": "",
        "suggested_models": ["anthropic.claude-3-5-sonnet-20241022-v2:0"],
    },
    {
        "id": "vllm",
        "name": "vLLM",
        "subtitle": "Self-hosted inference server",
        "deployment": "SELF-HOSTED",
        "requires_secret": False,
        "requires_base_url": True,
        "default_base_url": "http://localhost:8080/v1",
        "suggested_models": ["meta-llama/Llama-3.3-70B-Instruct"],
    },
    {
        "id": "azure_openai",
        "name": "Azure OpenAI",
        "subtitle": "Enterprise managed OpenAI",
        "deployment": "CLOUD",
        "requires_secret": True,
        "requires_base_url": True,
        "default_base_url": "https://your-resource.openai.azure.com",
        "suggested_models": ["gpt-4o"],
    },
    {
        "id": "ollama",
        "name": "Ollama",
        "subtitle": "Local LLM engine",
        "deployment": "LOCAL",
        "requires_secret": False,
        "requires_base_url": True,
        "default_base_url": "http://host.docker.internal:11434",
        "suggested_models": ["llama3.2", "qwen2.5:14b", "mistral"],
    },
    {
        "id": "huggingface",
        "name": "HuggingFace",
        "subtitle": "Inference Endpoints / TGI",
        "deployment": "CLOUD",
        "requires_secret": True,
        "requires_base_url": True,
        "default_base_url": "https://api-inference.huggingface.co/v1",
        "suggested_models": ["meta-llama/Llama-3.1-8B-Instruct"],
    },
    {
        "id": "custom",
        "name": "Custom",
        "subtitle": "OpenAI-compatible API",
        "deployment": "ANY",
        "requires_secret": False,
        "requires_base_url": True,
        "default_base_url": "http://localhost:8080/v1",
        "suggested_models": ["custom-model"],
    },
]


class EndpointCreate(BaseModel):
    name: str
    provider: str
    model_id: str
    base_url: Optional[str] = None
    secret_id: Optional[int] = None
    config: dict = {}
    is_default: bool = False


class EndpointUpdate(BaseModel):
    name: Optional[str] = None
    model_id: Optional[str] = None
    base_url: Optional[str] = None
    secret_id: Optional[int] = None
    config: Optional[dict] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None


class DraftTestRequest(BaseModel):
    provider: str
    model_id: str
    base_url: Optional[str] = None
    secret_id: Optional[int] = None
    config: dict = {}


def _serialize_endpoint(ep: LlmEndpoint) -> dict:
    return {
        "id": ep.id,
        "name": ep.name,
        "provider": ep.provider,
        "model_id": ep.model_id,
        "base_url": ep.base_url,
        "secret_id": ep.secret_id,
        "secret_name": ep.secret.name if ep.secret else None,
        "secret_preview": ep.secret.masked_preview if ep.secret else None,
        "config": ep.config or {},
        "is_default": ep.is_default,
        "is_active": ep.is_active,
        "created_at": ep.created_at,
        "updated_at": ep.updated_at,
    }


def _unset_defaults(db: Session, exclude_id: Optional[int] = None) -> None:
    q = db.query(LlmEndpoint).filter(LlmEndpoint.is_default == True)
    if exclude_id is not None:
        q = q.filter(LlmEndpoint.id != exclude_id)
    for row in q.all():
        row.is_default = False


@router.get("/providers")
def list_providers(current_user: User = Depends(require_role(ROLE_ADMIN))):
    return PROVIDER_CATALOG


@router.get("/")
def list_endpoints(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    rows = db.query(LlmEndpoint).order_by(LlmEndpoint.is_default.desc(), LlmEndpoint.id.asc()).all()
    return [_serialize_endpoint(r) for r in rows]


@router.post("/", status_code=201)
def create_endpoint(
    req: EndpointCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    name = req.name.strip()
    if not name or not req.model_id.strip():
        raise HTTPException(400, "Endpoint name and model_id are required.")
    if db.query(LlmEndpoint).filter(LlmEndpoint.name == name).first():
        raise HTTPException(409, f"Endpoint '{name}' already exists.")
    if req.secret_id and not db.query(SecretVault).filter(SecretVault.id == req.secret_id).first():
        raise HTTPException(404, "Selected SecretVault entry not found.")

    if req.is_default:
        _unset_defaults(db)

    ep = LlmEndpoint(
        name=name,
        provider=req.provider.lower().strip(),
        model_id=req.model_id.strip(),
        base_url=req.base_url.strip() if req.base_url else None,
        secret_id=req.secret_id,
        config=req.config or {},
        is_default=req.is_default,
        created_by=current_user.id,
    )
    db.add(ep)
    db.commit()
    db.refresh(ep)
    return _serialize_endpoint(ep)


@router.patch("/{endpoint_id}")
def update_endpoint(
    endpoint_id: int,
    req: EndpointUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    ep = db.query(LlmEndpoint).filter(LlmEndpoint.id == endpoint_id).first()
    if not ep:
        raise HTTPException(404, "Endpoint not found.")

    if req.name is not None:
        ep.name = req.name.strip()
    if req.model_id is not None:
        ep.model_id = req.model_id.strip()
    if req.base_url is not None:
        ep.base_url = req.base_url.strip() or None
    if req.secret_id is not None:
        if req.secret_id != 0 and not db.query(SecretVault).filter(SecretVault.id == req.secret_id).first():
            raise HTTPException(404, "SecretVault entry not found.")
        ep.secret_id = None if req.secret_id == 0 else req.secret_id
    if req.config is not None:
        ep.config = req.config
    if req.is_active is not None:
        ep.is_active = req.is_active
    if req.is_default is not None:
        if req.is_default:
            _unset_defaults(db, exclude_id=ep.id)
        ep.is_default = req.is_default

    db.commit()
    db.refresh(ep)
    return _serialize_endpoint(ep)


@router.delete("/{endpoint_id}")
def delete_endpoint(
    endpoint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    ep = db.query(LlmEndpoint).filter(LlmEndpoint.id == endpoint_id).first()
    if not ep:
        raise HTTPException(404, "Endpoint not found.")
    db.delete(ep)
    db.commit()
    return {"status": "deleted", "id": endpoint_id}


async def _run_ping(provider: str, model_id: str, api_key: Optional[str], base_url: Optional[str], config: dict) -> dict:
    started = time.perf_counter()
    try:
        llm = build_llm(
            provider=provider,
            model_id=model_id,
            api_key=api_key,
            base_url=base_url,
            config=config,
            temperature=0,
        )
        reply = await llm.ainvoke("Reply with the single word OK.")
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        content = getattr(reply, "content", str(reply))
        return {"ok": True, "latency_ms": elapsed_ms, "response": str(content)[:120]}
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        return {"ok": False, "latency_ms": elapsed_ms, "error": str(exc)}


@router.post("/test-draft")
async def test_draft_endpoint(
    req: DraftTestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    api_key = get_secret_value_by_id(req.secret_id, db)
    return await _run_ping(req.provider, req.model_id, api_key, req.base_url, req.config)


@router.post("/{endpoint_id}/test")
async def test_saved_endpoint(
    endpoint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    ep = db.query(LlmEndpoint).filter(LlmEndpoint.id == endpoint_id).first()
    if not ep:
        raise HTTPException(404, "Endpoint not found.")
    api_key = get_secret_value_by_id(ep.secret_id, db)
    return await _run_ping(ep.provider, ep.model_id, api_key, ep.base_url, ep.config or {})
