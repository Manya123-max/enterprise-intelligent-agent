"""
LangGraph Orchestrator — routes queries across four agents:
  - internal_agent   : RAG over internal docs (Google Drive, email, SharePoint…)
  - web_agent        : Tavily public web search
  - salesforce_agent : Salesforce CRM (pgvector RAG + live SOQL)
  - parallel combos  : any 2-of-3 or all 3 agents run concurrently

Route taxonomy
──────────────
  "internal"    → internal RAG only
  "web"         → web search only
  "salesforce"  → Salesforce only
  "sf_internal" → Salesforce + internal RAG (no web)
  "sf_web"      → Salesforce + web (no internal)
  "both"        → internal RAG + web (no Salesforce)
  "all"         → all three agents
  "blocked"     → guardrail triggered, stop immediately
"""
import asyncio
import json
import re
from typing import Literal

from langgraph.graph import StateGraph, END
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from app.agents.state import AgentState
from app.agents.internal_agent import run_internal_agent
from app.agents.web_agent import run_web_agent
from app.agents.salesforce_agent import run_salesforce_agent
from app.agents.llm_factory import get_llm
from app.services.guardrails import check_guardrails
from app.services.pii_masking import mask_pii


class TokenUsageCallback(BaseCallbackHandler):
    """Aggregates prompt and completion tokens across all LLM calls in a run."""

    def __init__(self) -> None:
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def on_llm_end(self, response, **kwargs) -> None:
        if getattr(response, "llm_output", None):
            usage = response.llm_output.get("token_usage") or response.llm_output.get("usage") or {}
            self.prompt_tokens += int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            self.completion_tokens += int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        for gen_list in getattr(response, "generations", []):
            for gen in gen_list:
                msg = getattr(gen, "message", None)
                meta = getattr(msg, "usage_metadata", None) if msg else None
                if isinstance(meta, dict):
                    self.prompt_tokens += int(meta.get("input_tokens") or 0)
                    self.completion_tokens += int(meta.get("output_tokens") or 0)

ROUTER_PROMPT = """You are a query router for an enterprise intelligence platform.
Classify the query into exactly one route:

Routes:
- "internal"    → needs internal company docs, emails, or project data only
- "web"         → needs only public internet information (news, public financials)
- "salesforce"  → needs CRM data: deals, pipeline, accounts, contacts, cases, revenue
- "sf_internal" → needs BOTH Salesforce CRM data AND internal company docs/emails
- "sf_web"      → needs BOTH Salesforce CRM data AND public web information
- "both"        → needs internal docs AND public web info, but NOT Salesforce
- "all"         → needs all three: Salesforce + internal docs + public web

Salesforce signals: pipeline, deals, opportunities, accounts, revenue, CRM,
leads, contacts, cases, sales stages, forecast, quota, Salesforce.

Query: {query}

Respond with ONLY the route name (one of: internal, web, salesforce,
sf_internal, sf_web, both, all)."""


EMAIL_INTENT_RE = re.compile(
    r"\b((send|draft|prepare|write|compose)\s+(?:an?\s+)?(?:[a-z0-9_-]+\s+){0,3}(e-?mail|mail)|e-?mail\s+to|mail\s+to|reply\s+(via\s+)?(e-?mail|gmail)|forward\s+(this\s+)?(via\s+)?(e-?mail|gmail))\b",
    re.I,
)


def _has_email_intent(query: str) -> bool:
    return bool(EMAIL_INTENT_RE.search(query or ""))


async def route_query(state: AgentState) -> dict:
    """Classify query → decide which agents to invoke."""
    trace = [f"[Orchestrator] Routing: '{state['query'][:80]}...'"]

    # Guardrail check first (scoped to collection's profile if provided)
    guardrail = check_guardrails(state["query"], profile_ids=state.get("guardrail_profile_ids"))
    if guardrail["triggered"] and guardrail.get("action", "block") == "block":
        return {
            "route": "blocked",
            "guardrail_triggered": guardrail["reason"],
            "final_answer": f"⚠️ Query blocked: {guardrail['reason']}",
            "reasoning_trace": trace + [f"[Orchestrator] BLOCKED — {guardrail['reason']}"],
            "sources": [],
        }

    if guardrail["triggered"]:
        trace.append(f"[Orchestrator] WARN — {guardrail['reason']}")

    # PII masking
    masked_query, pii_info = mask_pii(state["query"])

    llm = get_llm(temperature=0, endpoint_id=state.get("llm_endpoint_id"))
    prompt = ChatPromptTemplate.from_messages([("human", ROUTER_PROMPT)])
    chain = prompt | llm | StrOutputParser()
    route = (await chain.ainvoke({"query": masked_query})).strip().lower()

    valid_routes = {"internal", "web", "salesforce", "sf_internal", "sf_web", "both", "all"}
    if route not in valid_routes:
        route = "both"

    mode = (state.get("web_search_mode") or "off").lower()
    if mode == "off":
        route = {
            "web": "internal",
            "both": "internal",
            "sf_web": "salesforce",
            "all": "sf_internal",
        }.get(route, route)
    elif mode in ("web", "deep_research"):
        route = {
            "internal": "both",
            "salesforce": "sf_web",
            "sf_internal": "all",
        }.get(route, route)

    enabled_tools = state.get("enabled_tools")
    wants_email = _has_email_intent(masked_query)
    email_allowed = enabled_tools is None or "gmail_mcp" in enabled_tools
    email_intent = wants_email and email_allowed
    if wants_email and not email_allowed:
        trace.append("[Orchestrator] Email requested, but 'gmail_mcp' is not enabled on this agent.")
    elif email_intent:
        trace.append("[Orchestrator] Email action detected — will pause at confirmation gate before sending.")

    trace.append(f"[Orchestrator] Route → {route} (web_search={mode})")
    return {
        "route": route,
        "query": masked_query,
        "email_intent": email_intent,
        "pii_detected": pii_info or None,
        "guardrail_triggered": guardrail["reason"] if guardrail["triggered"] else None,
        "reasoning_trace": trace,
    }


# ── Conditional edge ──────────────────────────────────────────────────────────

RouteTarget = Literal[
    "internal_agent",
    "web_agent",
    "salesforce_agent",
    "sf_internal_parallel",
    "sf_web_parallel",
    "internal_web_parallel",
    "all_parallel",
    "end",
]


def decide_route(state: AgentState) -> RouteTarget:
    r = state.get("route", "both")
    return {
        "blocked":     "end",
        "internal":    "internal_agent",
        "web":         "web_agent",
        "salesforce":  "salesforce_agent",
        "sf_internal": "sf_internal_parallel",
        "sf_web":      "sf_web_parallel",
        "both":        "internal_web_parallel",
        "all":         "all_parallel",
    }.get(r, "internal_web_parallel")


# ── Parallel nodes ────────────────────────────────────────────────────────────

async def run_sf_internal_parallel(state: AgentState) -> dict:
    trace = ["[Orchestrator] Running Salesforce + Internal agents in parallel..."]
    sf_result, int_result = await asyncio.gather(
        run_salesforce_agent(state),
        run_internal_agent(state),
    )
    trace.append("[Orchestrator] SF + Internal complete.")
    return {
        **sf_result,
        **int_result,
        "reasoning_trace": trace,
        "sources": sf_result.get("sources", []) + int_result.get("sources", []),
    }


async def run_sf_web_parallel(state: AgentState) -> dict:
    trace = ["[Orchestrator] Running Salesforce + Web agents in parallel..."]
    sf_result, web_result = await asyncio.gather(
        run_salesforce_agent(state),
        run_web_agent(state),
    )
    trace.append("[Orchestrator] SF + Web complete.")
    return {
        **sf_result,
        **web_result,
        "reasoning_trace": trace,
        "sources": sf_result.get("sources", []) + web_result.get("sources", []),
    }


async def run_internal_web_parallel(state: AgentState) -> dict:
    trace = ["[Orchestrator] Running Internal + Web agents in parallel..."]
    int_result, web_result = await asyncio.gather(
        run_internal_agent(state),
        run_web_agent(state),
    )
    trace.append("[Orchestrator] Internal + Web complete.")
    return {
        **int_result,
        **web_result,
        "reasoning_trace": trace,
        "sources": int_result.get("sources", []) + web_result.get("sources", []),
    }


async def run_all_parallel(state: AgentState) -> dict:
    trace = ["[Orchestrator] Running ALL agents in parallel (Salesforce + Internal + Web)..."]
    sf_result, int_result, web_result = await asyncio.gather(
        run_salesforce_agent(state),
        run_internal_agent(state),
        run_web_agent(state),
    )
    trace.append("[Orchestrator] All 3 agents complete.")
    return {
        **sf_result,
        **int_result,
        **web_result,
        "reasoning_trace": trace,
        "sources": (
            sf_result.get("sources", [])
            + int_result.get("sources", [])
            + web_result.get("sources", [])
        ),
    }


# ── Merge node ────────────────────────────────────────────────────────────────

MERGE_PROMPT = """You are Enterprise Intelligent Agent, an enterprise AI assistant.
Synthesize the following inputs into one coherent, well-structured final answer.
Preserve ALL inline citations. Eliminate duplicates.

Priority order for conflicting facts:
  1. Salesforce live query data (most authoritative for CRM numbers)
  2. Internal documents (authoritative for company context)
  3. Web results (useful for external/market context)

Salesforce Answer:
{sf_answer}

Internal Docs Answer:
{internal_answer}

Web Research Answer:
{web_answer}

User Question: {query}

Final answer (with inline citations):"""


async def merge_answers(state: AgentState) -> dict:
    """Merge outputs from whichever agents ran."""
    trace = ["[Orchestrator] Merging agent outputs..."]

    sf = state.get("sf_answer") or ""
    internal = state.get("internal_answer") or ""
    web = state.get("web_answer") or ""

    # Single-agent shortcut — no merge needed
    populated = [a for a in [sf, internal, web] if a.strip()]
    if len(populated) == 1:
        return {
            "final_answer": populated[0],
            "reasoning_trace": trace + ["[Orchestrator] Single-agent answer, no merge needed."],
        }

    llm = get_llm(endpoint_id=state.get("llm_endpoint_id"))
    prompt = ChatPromptTemplate.from_messages([("human", MERGE_PROMPT)])
    chain = prompt | llm | StrOutputParser()
    final = await chain.ainvoke({
        "sf_answer": sf or "Not queried.",
        "internal_answer": internal or "Not queried.",
        "web_answer": web or "Not queried.",
        "query": state["query"],
    })

    trace.append("[Orchestrator] Final answer synthesized from multiple agents.")
    return {"final_answer": final, "reasoning_trace": trace}


EMAIL_DRAFT_PROMPT = """You are drafting an outbound enterprise email for human approval before sending.
Using the user's request and the retrieved context below, produce ONLY a valid JSON object with keys:
- "to": recipient email address (or empty string "" if none was specified)
- "subject": concise, professional subject line
- "body": clear, well-structured plain-text email body

Do not include markdown code fences or extra text outside the JSON.

User Request:
{query}

Context / Synthesized Findings:
{context}

JSON:"""


def _extract_email_json(raw: str, query: str, fallback_body: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I | re.S)
    parsed = {}
    try:
        parsed = json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if match:
            try:
                parsed = json.loads(match.group(0))
            except Exception:
                parsed = {}

    to_addr = (parsed.get("to") or "").strip()
    if not to_addr:
        m_email = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", query or "")
        if m_email:
            to_addr = m_email.group(0)

    subject = (parsed.get("subject") or "Enterprise Intelligent Agent Update").strip()
    body = (parsed.get("body") or fallback_body or "").strip()
    return {"to": to_addr, "subject": subject, "body": body}


async def prepare_email_action(state: AgentState) -> dict:
    """Compose a structured outbound email draft and stop at the confirmation gate."""
    context = state.get("final_answer") or ""
    llm = get_llm(temperature=0.1, endpoint_id=state.get("llm_endpoint_id"))
    prompt = ChatPromptTemplate.from_messages([("human", EMAIL_DRAFT_PROMPT)])
    chain = prompt | llm | StrOutputParser()
    raw = await chain.ainvoke({"query": state["query"], "context": context[:4000]})
    draft = _extract_email_json(raw, state["query"], context)

    preview_note = (
        "### Outbound Email Confirmation Required\n"
        "I have prepared the email draft below from your workspace context. "
        "Please review or edit the **To**, **Subject**, and **Body** fields, then click **Approve & Send Email** to dispatch it."
    )
    combined_answer = f"{context}\n\n---\n\n{preview_note}" if context.strip() else preview_note
    return {
        "route": "email_draft",
        "final_answer": combined_answer,
        "pending_action": {
            "type": "send_email",
            "to": draft["to"],
            "subject": draft["subject"],
            "body": draft["body"],
            "status": "pending_confirmation",
        },
        "reasoning_trace": ["[EmailNode] Prepared outbound email draft — awaiting human confirmation before sending."],
    }


def decide_after_merge(state: AgentState) -> Literal["email_action", "end"]:
    return "email_action" if state.get("email_intent") else "end"


# ── Build graph ───────────────────────────────────────────────────────────────

def build_orchestrator() -> StateGraph:
    graph = StateGraph(AgentState)

    # Nodes
    graph.add_node("router",               route_query)
    graph.add_node("internal_agent",       run_internal_agent)
    graph.add_node("web_agent",            run_web_agent)
    graph.add_node("salesforce_agent",     run_salesforce_agent)
    graph.add_node("sf_internal_parallel", run_sf_internal_parallel)
    graph.add_node("sf_web_parallel",      run_sf_web_parallel)
    graph.add_node("internal_web_parallel",run_internal_web_parallel)
    graph.add_node("all_parallel",         run_all_parallel)
    graph.add_node("merge",                merge_answers)
    graph.add_node("email_action",         prepare_email_action)

    # Entry
    graph.set_entry_point("router")

    # Router → agents
    graph.add_conditional_edges(
        "router",
        decide_route,
        {
            "internal_agent":        "internal_agent",
            "web_agent":             "web_agent",
            "salesforce_agent":      "salesforce_agent",
            "sf_internal_parallel":  "sf_internal_parallel",
            "sf_web_parallel":       "sf_web_parallel",
            "internal_web_parallel": "internal_web_parallel",
            "all_parallel":          "all_parallel",
            "end":                   END,
        },
    )

    # All agent nodes → merge
    for node in (
        "internal_agent",
        "web_agent",
        "salesforce_agent",
        "sf_internal_parallel",
        "sf_web_parallel",
        "internal_web_parallel",
        "all_parallel",
    ):
        graph.add_edge(node, "merge")

    graph.add_conditional_edges(
        "merge",
        decide_after_merge,
        {
            "email_action": "email_action",
            "end": END,
        },
    )
    graph.add_edge("email_action", END)
    return graph.compile()


# Singleton
orchestrator = build_orchestrator()


async def run_query(
    query: str,
    user_id: int,
    user_role: str,
    allowed_connector_ids: list[int],
    guardrail_profile_ids: list[int] | None = None,
    agent_system_prompt: str | None = None,
    llm_endpoint_id: int | None = None,
    web_search_mode: str = "off",
    quality: str = "medium",
    chat_history: list[dict] | None = None,
    enabled_tools: list[str] | None = None,
) -> dict:
    """Public entry point — run any query through the full pipeline."""
    initial: AgentState = {
        "query": query,
        "user_id": user_id,
        "user_role": user_role,
        "allowed_connector_ids": allowed_connector_ids,
        "guardrail_profile_ids": guardrail_profile_ids,
        "agent_system_prompt": agent_system_prompt,
        "llm_endpoint_id": llm_endpoint_id,
        "web_search_mode": web_search_mode,
        "quality": quality,
        "chat_history": chat_history or [],
        "enabled_tools": enabled_tools,
        "email_intent": False,
        "route": "",
        "internal_docs": [],
        "internal_answer": None,
        "web_results": [],
        "web_answer": None,
        "sf_answer": None,
        "sf_sources": [],
        "final_answer": "",
        "pending_action": None,
        "sources": [],
        "tokens_used": 0,
        "reasoning_trace": [],
        "pii_detected": None,
        "guardrail_triggered": None,
    }
    cb = TokenUsageCallback()
    result = await orchestrator.ainvoke(initial, config={"callbacks": [cb]})
    result["prompt_tokens"] = cb.prompt_tokens
    result["completion_tokens"] = cb.completion_tokens
    result["tokens_used"] = cb.prompt_tokens + cb.completion_tokens
    return result
