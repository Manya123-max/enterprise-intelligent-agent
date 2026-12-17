import time
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.audit import AuditLog
from app.models.governance import Agent, ChatMessage, ChatSession
from app.models.user import User
from app.agents.orchestrator import run_query
from app.services.collections import resolve_collection_query_context
from app.services.cache import make_cache_key, get_cached_response, set_cached_response

router = APIRouter(prefix="/query", tags=["query"])


class QueryRequest(BaseModel):
    query: str
    collection_id: Optional[int] = None
    agent_id: Optional[int] = None
    session_id: Optional[int] = None
    web_search_mode: str = "off"      # off | web | deep_research
    quality: str = "medium"           # low | medium | high
    session_files: Optional[list[str]] = []


class QueryResponse(BaseModel):
    session_id: int
    answer: str
    sources: list[dict]
    reasoning_trace: list[str]
    tokens_used: int
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    pii_detected: Optional[str]
    guardrail_triggered: Optional[str]
    route: str
    web_search_mode: str
    quality: str


def _estimate_cost(prompt_tokens: int, completion_tokens: int) -> str:
    # Conservative blended default ($3/1M input, $15/1M output)
    cost = (prompt_tokens * 3.0 + completion_tokens * 15.0) / 1_000_000.0
    return f"{cost:.4f}"


@router.post("/", response_model=QueryResponse)
async def run_agent_query(
    req: QueryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not req.query.strip():
        raise HTTPException(400, "Query cannot be empty")

    started = time.perf_counter()

    agent = None
    if req.agent_id:
        agent = db.query(Agent).filter(Agent.id == req.agent_id, Agent.is_active == True).first()
        if not agent:
            raise HTTPException(404, "Agent not found or inactive.")

        if agent.allowed_roles and current_user.role not in agent.allowed_roles:
            reason = f"RBAC denied: role '{current_user.role}' cannot invoke agent '{agent.name}'."
            db.add(
                AuditLog(
                    user_id=current_user.id,
                    user_email=current_user.email,
                    query=req.query,
                    agent_used=agent.name,
                    agent_id=agent.id,
                    response_summary=reason,
                    rbac_intercepted=True,
                    status="blocked",
                )
            )
            db.commit()
            raise HTTPException(403, reason)

        if agent.allowed_departments and (current_user.department or "") not in agent.allowed_departments:
            reason = f"RBAC denied: department '{current_user.department or 'Unassigned'}' is not authorized for '{agent.name}'."
            db.add(
                AuditLog(
                    user_id=current_user.id,
                    user_email=current_user.email,
                    query=req.query,
                    agent_used=agent.name,
                    agent_id=agent.id,
                    response_summary=reason,
                    rbac_intercepted=True,
                    status="blocked",
                )
            )
            db.commit()
            raise HTTPException(403, reason)

    effective_collection_id = req.collection_id
    if effective_collection_id is None and agent and agent.collection_ids:
        effective_collection_id = agent.collection_ids[0]

    ctx = resolve_collection_query_context(
        db=db,
        user_role=current_user.role,
        collection_id=effective_collection_id,
    )
    if not ctx["allowed"]:
        db.add(
            AuditLog(
                user_id=current_user.id,
                user_email=current_user.email,
                query=req.query,
                agent_used="rbac",
                agent_id=req.agent_id,
                response_summary=ctx["reason"],
                rbac_intercepted=True,
                collection_id=effective_collection_id,
                status="blocked",
            )
        )
        db.commit()
        raise HTTPException(403, ctx["reason"])

    # Load or create chat session
    session = None
    if req.session_id:
        session = (
            db.query(ChatSession)
            .filter(ChatSession.id == req.session_id, ChatSession.user_id == current_user.id)
            .first()
        )
    if session is None:
        title = req.query.strip()[:60]
        session = ChatSession(
            user_id=current_user.id,
            agent_id=agent.id if agent else None,
            collection_id=effective_collection_id,
            title=title,
            is_saved=False,
        )
        db.add(session)
        db.flush()
        if agent:
            agent.chat_count = (agent.chat_count or 0) + 1

    history = [
        {"role": m.role, "content": m.content}
        for m in session.messages[-6:]
        if m.role in ("user", "assistant")
    ]

    db.add(ChatMessage(session_id=session.id, role="user", content=req.query.strip()))
    db.flush()

    allowed_ids = ctx["allowed_connector_ids"]
    effective_guardrail_ids = list(
        dict.fromkeys((ctx.get("guardrail_profile_ids") or []) + ((agent.guardrail_profile_ids or []) if agent else []))
    )
    effective_web_mode = req.web_search_mode
    if agent and (agent.agent_pattern == "rag_only" or (agent.enabled_tools and "web" not in agent.enabled_tools)):
        effective_web_mode = "off"

    cache_eligible = not history and effective_web_mode == "off"
    cache_key = make_cache_key(
        f"{req.agent_id or 0}:{req.quality}:{req.query}",
        current_user.role,
        effective_collection_id,
        allowed_ids,
    )
    cached = get_cached_response(cache_key) if cache_eligible else None

    if cached is not None:
        result = cached
        result["reasoning_trace"] = ["[Cache] Semantic cache hit."] + result.get("reasoning_trace", [])
    else:
        try:
            result = await run_query(
                query=req.query,
                user_id=current_user.id,
                user_role=current_user.role,
                allowed_connector_ids=allowed_ids,
                guardrail_profile_ids=effective_guardrail_ids,
                agent_system_prompt=agent.system_prompt if agent else None,
                llm_endpoint_id=agent.llm_endpoint_id if agent else None,
                web_search_mode=effective_web_mode,
                quality=req.quality,
                chat_history=history,
            )
        except Exception as e:
            db.rollback()
            raise HTTPException(status_code=502, detail=f"LLM/agent error: {e}")

        if cache_eligible and not result.get("guardrail_triggered"):
            set_cached_response(
                cache_key,
                {
                    "final_answer": result.get("final_answer", ""),
                    "sources": result.get("sources", []),
                    "reasoning_trace": result.get("reasoning_trace", []),
                    "tokens_used": result.get("tokens_used", 0),
                    "prompt_tokens": result.get("prompt_tokens", 0),
                    "completion_tokens": result.get("completion_tokens", 0),
                    "pii_detected": result.get("pii_detected"),
                    "guardrail_triggered": result.get("guardrail_triggered"),
                    "route": result.get("route", ""),
                },
                ttl_seconds=ctx["cache_ttl_seconds"],
            )

    latency_ms = int((time.perf_counter() - started) * 1000)
    sources = result.get("sources", []) if ctx["can_cite_sources"] else []
    prompt_tokens = int(result.get("prompt_tokens", 0) or 0)
    completion_tokens = int(result.get("completion_tokens", 0) or 0)
    tokens_used = int(result.get("tokens_used", 0) or (prompt_tokens + completion_tokens))
    est_cost = _estimate_cost(prompt_tokens, completion_tokens)

    metrics = {
        "latency_ms": latency_ms,
        "tokens_used": tokens_used,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "quality": req.quality,
        "web_search_mode": req.web_search_mode,
    }

    db.add(
        ChatMessage(
            session_id=session.id,
            role="assistant",
            content=result.get("final_answer", ""),
            sources=sources,
            reasoning_trace=result.get("reasoning_trace", []),
            route=result.get("route", ""),
            pii_detected=result.get("pii_detected"),
            guardrail_triggered=result.get("guardrail_triggered"),
            metrics=metrics,
        )
    )

    db.add(
        AuditLog(
            user_id=current_user.id,
            user_email=current_user.email,
            query=req.query,
            agent_used=agent.name if agent else result.get("route"),
            agent_id=agent.id if agent else None,
            response_summary=(result.get("final_answer") or "")[:500],
            sources_cited=sources,
            tokens_used=tokens_used,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost=est_cost,
            latency_ms=latency_ms,
            pii_flagged=result.get("pii_detected"),
            guardrail_triggered=result.get("guardrail_triggered"),
            rbac_intercepted=False,
            collection_id=effective_collection_id,
            status="blocked" if result.get("guardrail_triggered") else "completed",
        )
    )
    db.commit()

    return QueryResponse(
        session_id=session.id,
        answer=result.get("final_answer", ""),
        sources=sources,
        reasoning_trace=result.get("reasoning_trace", []),
        tokens_used=tokens_used,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
        pii_detected=result.get("pii_detected"),
        guardrail_triggered=result.get("guardrail_triggered"),
        route=result.get("route", ""),
        web_search_mode=req.web_search_mode,
        quality=req.quality,
    )
