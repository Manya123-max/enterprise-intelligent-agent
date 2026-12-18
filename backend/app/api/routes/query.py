import time
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.connectors.gmail_mcp import get_gmail_langchain_tools
from app.models.audit import AuditLog
from app.models.document import Connector
from app.models.governance import Agent, ChatMessage, ChatSession, GmailMcpConfig
from app.models.user import User
from app.agents.orchestrator import run_query
from app.services.collections import resolve_collection_query_context
from app.services.cache import make_cache_key, get_cached_response, set_cached_response
from app.services.guardrails import check_guardrails
from app.services.notifications import send_email, smtp_is_configured
from app.services.vault import get_secret_value_by_id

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
    pending_action: Optional[dict] = None


class ConfirmEmailRequest(BaseModel):
    session_id: Optional[int] = None
    agent_id: Optional[int] = None
    connector_id: Optional[int] = None
    to: str
    subject: str
    body: str


def _resolve_gmail_mcp_channel(db: Session, connector_id: Optional[int] = None) -> tuple[Optional[int], Optional[str], Optional[str]]:
    """Return (connector_id, access_token, error_reason) for an active Gmail MCP connector."""
    q = db.query(Connector).filter(Connector.source_type == "gmail", Connector.is_active == True)
    if connector_id:
        q = q.filter(Connector.id == connector_id)
    connectors = q.order_by(Connector.id.asc()).all()
    if not connectors:
        return None, None, "No active Gmail connector configured."

    for conn in connectors:
        cfg = db.query(GmailMcpConfig).filter(GmailMcpConfig.connector_id == conn.id).first()
        if cfg and not cfg.mcp_enabled:
            continue
        if cfg and "send_message" not in (cfg.enabled_tools or []):
            continue
        c_cfg = conn.config or {}
        token = (
            get_secret_value_by_id(int(c_cfg["secret_id"]), db)
            if c_cfg.get("secret_id")
            else c_cfg.get("access_token", "")
        ) or ""
        if not token or "8821token" in token:
            continue
        return conn.id, token, None

    return connectors[0].id, None, "Gmail connector found, but a valid OAuth access token is not configured in Secret Vault (or send_message is disabled)."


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
                enabled_tools=agent.enabled_tools if agent else None,
            )
        except Exception as e:
            db.rollback()
            raise HTTPException(status_code=502, detail=f"LLM/agent error: {e}")

        if cache_eligible and not result.get("guardrail_triggered") and not result.get("pending_action"):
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

    pending_action = result.get("pending_action")
    if pending_action:
        g_conn_id, g_token, _ = _resolve_gmail_mcp_channel(db)
        if g_token:
            pending_action["channel"] = "gmail_mcp"
            pending_action["connector_id"] = g_conn_id
        elif smtp_is_configured():
            pending_action["channel"] = "smtp"
        else:
            pending_action["channel"] = "unconfigured"

    metrics = {
        "latency_ms": latency_ms,
        "tokens_used": tokens_used,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "quality": req.quality,
        "web_search_mode": req.web_search_mode,
    }
    if pending_action:
        metrics["pending_action"] = pending_action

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
        pending_action=pending_action,
    )


@router.post("/confirm-email")
async def confirm_and_send_email(
    req: ConfirmEmailRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Human confirmation gate: dispatch an approved email via Gmail MCP (or SMTP fallback)."""
    to_addr = (req.to or "").strip()
    subject = (req.subject or "").strip()
    body = (req.body or "").strip()
    if not to_addr or "@" not in to_addr:
        raise HTTPException(400, "A valid recipient email address is required.")
    if not subject or not body:
        raise HTTPException(400, "Email subject and body cannot be empty.")

    agent = None
    if req.agent_id:
        agent = db.query(Agent).filter(Agent.id == req.agent_id, Agent.is_active == True).first()
        if not agent:
            raise HTTPException(404, "Agent not found or inactive.")
        if agent.enabled_tools and "gmail_mcp" not in agent.enabled_tools:
            raise HTTPException(403, f"Agent '{agent.name}' does not have 'gmail_mcp' enabled.")

    guardrail = check_guardrails(
        f"{subject}\n{body}",
        profile_ids=agent.guardrail_profile_ids if agent else None,
        db=db,
    )
    if guardrail["triggered"] and guardrail.get("action", "block") == "block":
        db.add(
            AuditLog(
                user_id=current_user.id,
                user_email=current_user.email,
                query=f"[Confirm Email] To: {to_addr} | Subject: {subject}",
                agent_used="gmail_mcp",
                agent_id=agent.id if agent else None,
                response_summary=guardrail["reason"],
                guardrail_triggered=guardrail["reason"],
                status="blocked",
            )
        )
        db.commit()
        raise HTTPException(403, f"Outbound email blocked by guardrail: {guardrail['reason']}")

    g_conn_id, g_token, g_reason = _resolve_gmail_mcp_channel(db, connector_id=req.connector_id)
    channel_used = None
    errors: list[str] = []

    if g_token:
        try:
            tools = get_gmail_langchain_tools(g_token, ["send_message"])
            if not tools:
                raise RuntimeError("send_message tool could not be initialized.")
            tools[0].invoke({"to": to_addr, "subject": subject, "body": body})
            channel_used = "gmail_mcp"
        except Exception as exc:
            errors.append(f"Gmail MCP: {exc}")
    elif g_reason:
        errors.append(g_reason)

    if channel_used is None and smtp_is_configured():
        try:
            await send_email(to=to_addr, subject=subject, body=body, raise_on_error=True)
            channel_used = "smtp"
        except Exception as exc:
            errors.append(f"SMTP: {exc}")

    if channel_used is None:
        detail = " | ".join(errors) if errors else "Neither Gmail MCP OAuth token nor SMTP credentials are configured."
        raise HTTPException(
            400,
            f"Unable to send email ({detail}). Configure a valid Gmail OAuth access token in Secret Vault or SMTP credentials in backend/.env.",
        )

    if req.session_id:
        sess = (
            db.query(ChatSession)
            .filter(ChatSession.id == req.session_id, ChatSession.user_id == current_user.id)
            .first()
        )
        if sess:
            for m in reversed(sess.messages):
                if m.metrics and isinstance(m.metrics, dict) and m.metrics.get("pending_action"):
                    updated_metrics = dict(m.metrics)
                    updated_action = dict(updated_metrics["pending_action"])
                    updated_action["status"] = "sent"
                    updated_action["channel"] = channel_used
                    updated_action["to"] = to_addr
                    updated_action["subject"] = subject
                    updated_action["body"] = body
                    updated_metrics["pending_action"] = updated_action
                    m.metrics = updated_metrics
                    break
            db.add(
                ChatMessage(
                    session_id=sess.id,
                    role="assistant",
                    content=f"Email sent via **{'Gmail MCP' if channel_used == 'gmail_mcp' else 'SMTP Fallback'}** to `{to_addr}` (Subject: *{subject}*).",
                    route=channel_used,
                    reasoning_trace=[f"[EmailNode] Approved by user and dispatched via {channel_used}."],
                )
            )

    db.add(
        AuditLog(
            user_id=current_user.id,
            user_email=current_user.email,
            query=f"[Confirm Email] To: {to_addr} | Subject: {subject}",
            agent_used=agent.name if agent else channel_used,
            agent_id=agent.id if agent else None,
            response_summary=f"Email sent via {channel_used} to {to_addr}",
            status="completed",
        )
    )
    db.commit()
    return {"status": "sent", "channel": channel_used, "to": to_addr, "subject": subject, "connector_id": g_conn_id}
