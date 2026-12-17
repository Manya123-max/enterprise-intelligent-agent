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

    trace.append(f"[Orchestrator] Route → {route} (web_search={mode})")
    return {
        "route": route,
        "query": masked_query,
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

    graph.add_edge("merge", END)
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
        "route": "",
        "internal_docs": [],
        "internal_answer": None,
        "web_results": [],
        "web_answer": None,
        "sf_answer": None,
        "sf_sources": [],
        "final_answer": "",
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
