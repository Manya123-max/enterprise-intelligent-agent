"""
LLM factory — resolves active DB-registered endpoints (with encrypted SecretVault keys)
and falls back to environment settings when no default endpoint is configured.
"""
from typing import Optional
from langchain_core.language_models import BaseChatModel
from app.core.config import settings


def build_llm(
    provider: str,
    model_id: str,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    config: Optional[dict] = None,
    temperature: float = 0.1,
) -> BaseChatModel:
    """Instantiate a LangChain BaseChatModel from explicit provider config."""
    p = provider.lower().strip()
    cfg = config or {}
    temp = cfg.get("temperature", temperature)
    max_tokens = cfg.get("max_tokens")

    if p == "anthropic":
        from langchain_anthropic import ChatAnthropic
        kwargs = {
            "model": model_id,
            "anthropic_api_key": api_key,
            "temperature": temp,
        }
        if max_tokens:
            kwargs["max_tokens"] = int(max_tokens)
        return ChatAnthropic(**kwargs)

    if p in ("openai", "vllm", "custom", "huggingface"):
        from langchain_openai import ChatOpenAI
        kwargs = {
            "model": model_id,
            "openai_api_key": api_key or "not-required",
            "temperature": temp,
        }
        if base_url:
            kwargs["base_url"] = base_url
        if max_tokens:
            kwargs["max_tokens"] = int(max_tokens)
        return ChatOpenAI(**kwargs)

    if p == "azure_openai":
        from langchain_openai import AzureChatOpenAI
        return AzureChatOpenAI(
            azure_deployment=model_id,
            azure_endpoint=base_url or "",
            api_key=api_key,
            api_version=cfg.get("api_version", "2024-06-01"),
            temperature=temp,
        )

    if p == "ollama":
        from langchain_ollama import ChatOllama
        return ChatOllama(
            model=model_id,
            base_url=base_url or settings.OLLAMA_BASE_URL,
            temperature=temp,
        )

    if p == "gemini":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise RuntimeError(
                "Gemini support requires 'langchain-google-genai'. Rebuild backend or install it."
            ) from exc
        return ChatGoogleGenerativeAI(
            model=model_id,
            google_api_key=api_key,
            temperature=temp,
        )

    if p == "bedrock":
        try:
            from langchain_aws import ChatBedrock
        except ImportError as exc:
            raise RuntimeError(
                "AWS Bedrock support requires 'langchain-aws'. Rebuild backend or install it."
            ) from exc
        return ChatBedrock(
            model_id=model_id,
            region_name=cfg.get("region", "us-east-1"),
            model_kwargs={"temperature": temp},
        )

    raise ValueError(f"Unsupported LLM provider: {provider}")


def get_llm(temperature: float = 0.1, endpoint_id: Optional[int] = None) -> BaseChatModel:
    """Resolve an LLM from DB registry (explicit or default), falling back to .env settings."""
    from app.core.database import SessionLocal
    from app.models.governance import LlmEndpoint
    from app.services.vault import get_secret_value_by_id

    db = SessionLocal()
    try:
        query = db.query(LlmEndpoint).filter(LlmEndpoint.is_active == True)
        endpoint = (
            query.filter(LlmEndpoint.id == endpoint_id).first()
            if endpoint_id is not None
            else query.filter(LlmEndpoint.is_default == True).first()
        )
        if endpoint is not None:
            api_key = get_secret_value_by_id(endpoint.secret_id, db)
            return build_llm(
                provider=endpoint.provider,
                model_id=endpoint.model_id,
                api_key=api_key,
                base_url=endpoint.base_url,
                config=endpoint.config,
                temperature=temperature,
            )
    finally:
        db.close()

    # Fallback to .env settings
    provider = settings.LLM_PROVIDER.lower()
    fallback_keys = {
        "anthropic": settings.ANTHROPIC_API_KEY,
        "openai": settings.OPENAI_API_KEY,
    }
    return build_llm(
        provider=provider,
        model_id=settings.LLM_MODEL,
        api_key=fallback_keys.get(provider),
        base_url=settings.OLLAMA_BASE_URL if provider == "ollama" else None,
        temperature=temperature,
    )


from functools import lru_cache


@lru_cache(maxsize=1)
def get_embeddings():
    from langchain_huggingface import HuggingFaceEmbeddings
    return HuggingFaceEmbeddings(model_name=settings.EMBEDDING_MODEL)
