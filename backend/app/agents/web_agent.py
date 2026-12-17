"""
Web Research Agent — searches public web via Tavily (standard Web Search or Deep Research).
"""
import asyncio
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from app.agents.state import AgentState
from app.agents.llm_factory import get_llm
from app.core.config import settings


WEB_SYSTEM_PROMPT = """You are Enterprise Intelligent Agent Web Research Agent.
You synthesize information from public web search results to answer questions.
Always cite sources inline using [1], [2] or [Source: <title> - <url>].
When comparing multiple facts or entities, use structured Markdown tables.
Be factual and concise. Note if information may be outdated.
"""

WEB_USER_PROMPT = """
Question: {query}

Web Search Results:
{results}

Synthesize the above into a clear, cited answer.
"""


async def search_web(query: str, max_results: int = 5) -> list[dict]:
    """Search web using Tavily API."""
    if not settings.TAVILY_API_KEY or settings.TAVILY_API_KEY.startswith("tvly-..."):
        return [{"title": "Tavily API key not configured", "content": "Set TAVILY_API_KEY in backend/.env to enable live web search.", "url": ""}]
    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=settings.TAVILY_API_KEY)
        response = client.search(
            query=query,
            max_results=max_results,
            search_depth="advanced",
            include_raw_content=True,
        )
        return response.get("results", [])
    except Exception as e:
        return [{"title": "Search unavailable", "content": str(e), "url": ""}]


async def _deep_research_queries(query: str, endpoint_id: int | None) -> list[str]:
    try:
        llm = get_llm(temperature=0.2, endpoint_id=endpoint_id)
        prompt = ChatPromptTemplate.from_messages([
            ("human", "Break this research question into 3 focused web search queries, one per line, no numbering:\n{query}"),
        ])
        raw = await (prompt | llm | StrOutputParser()).ainvoke({"query": query})
        queries = [q.strip("- •0123456789. ") for q in raw.splitlines() if q.strip()]
        return ([query] + queries[:2]) if queries else [query]
    except Exception:
        return [query]


def format_web_results(results: list[dict]) -> str:
    formatted = []
    for i, r in enumerate(results, 1):
        formatted.append(
            f"[{i}] {r.get('title', 'No title')} ({r.get('url', '')})\n"
            f"{(r.get('content') or r.get('raw_content') or '')[:800]}"
        )
    return "\n\n---\n\n".join(formatted)


async def run_web_agent(state: AgentState) -> dict:
    """LangGraph node: search web (standard or deep research) + synthesize."""
    mode = (state.get("web_search_mode") or "web").lower()
    endpoint_id = state.get("llm_endpoint_id")
    trace = [f"[WebAgent] Starting ({mode}) search for: {state['query'][:80]}..."]

    if mode == "deep_research":
        sub_queries = await _deep_research_queries(state["query"], endpoint_id)
        trace.append(f"[WebAgent] Deep Research running {len(sub_queries)} queries in parallel...")
        batches = await asyncio.gather(*(search_web(q, max_results=4) for q in sub_queries))
        seen_urls = set()
        results = []
        for batch in batches:
            for r in batch:
                url = r.get("url", "")
                if url and url in seen_urls:
                    continue
                if url:
                    seen_urls.add(url)
                results.append(r)
        results = results[:10]
    else:
        results = await search_web(state["query"], max_results=5)

    trace.append(f"[WebAgent] Got {len(results)} results from Tavily.")

    if not results:
        return {
            "web_results": [],
            "web_answer": "No web results found.",
            "reasoning_trace": trace,
            "sources": [],
        }

    results_text = format_web_results(results)
    llm = get_llm(endpoint_id=endpoint_id)
    prompt = ChatPromptTemplate.from_messages([
        ("system", WEB_SYSTEM_PROMPT),
        ("human", WEB_USER_PROMPT),
    ])
    chain = prompt | llm | StrOutputParser()
    answer = await chain.ainvoke({"query": state["query"], "results": results_text})

    sources = [
        {
            "source_name": r.get("title", "Web Result"),
            "source_type": "web",
            "source_url": r.get("url", ""),
            "page_number": None,
            "similarity": r.get("score", 0),
            "agent": "web",
        }
        for r in results
    ]

    trace.append(f"[WebAgent] Answer generated from {len(results)} sources.")

    return {
        "web_results": results,
        "web_answer": answer,
        "reasoning_trace": trace,
        "sources": sources,
    }
