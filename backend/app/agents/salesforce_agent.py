"""
Salesforce Agent — LangGraph node.

Two retrieval paths:
  1. RAG path  — similarity search over pre-ingested SF chunks in pgvector
                 (Account descriptions, Opportunity notes, Case details)
  2. Live SOQL — NL→SOQL for real-time structured queries
                 (pipeline totals, deal counts, revenue figures)

The agent picks the right path based on the query, then synthesizes
a cited answer exactly like the internal RAG agent.
"""
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.agents.state import AgentState
from app.agents.llm_factory import get_llm, get_embeddings
from app.core.database import SessionLocal
from app.models.document import Connector


# ── Prompts ──────────────────────────────────────────────────────────────────

PATH_CLASSIFIER_PROMPT = """You are routing a Salesforce query to the right retrieval method.

- "soql"  → the question asks for counts, totals, pipeline values, deal stages,
             revenue figures, rankings, or any aggregated / numerical CRM data.
- "rag"   → the question asks about descriptions, notes, history, context,
             qualitative details about accounts, contacts, or opportunities.
- "both"  → needs both structured numbers AND qualitative context.

Query: {query}

Respond with ONLY one word: soql, rag, or both."""


SF_SYNTHESIS_PROMPT = """You are Enterprise Intelligent Agent, an enterprise AI assistant.
Synthesize the Salesforce data below into a clear, cited answer.

For RAG results, cite as [SF:{{source_name}}].
For SOQL results, cite as [SF:Live Query — {soql_summary}].

RAG Context:
{rag_context}

Live Query Results:
{soql_context}

Question: {query}

Answer with inline citations:"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def get_active_sf_connector(db: Session) -> dict | None:
    """Return config of the first active Salesforce connector, or None."""
    connector = (
        db.query(Connector)
        .filter(Connector.source_type == "salesforce", Connector.is_active == True)
        .first()
    )
    return connector.config if connector else None


def get_sf_connector_id(db: Session) -> int | None:
    connector = (
        db.query(Connector)
        .filter(Connector.source_type == "salesforce", Connector.is_active == True)
        .first()
    )
    return connector.id if connector else None


async def rag_retrieve_sf(
    query: str,
    connector_id: int,
    db: Session,
    top_k: int = 5,
) -> list[dict]:
    """Vector search scoped to Salesforce connector only."""
    embeddings = get_embeddings()
    query_vector = embeddings.embed_query(query)
    vector_literal = f"[{','.join(map(str, query_vector))}]"

    sql = text("""
        SELECT
            dc.id,
            dc.source_name,
            dc.source_type,
            dc.source_url,
            dc.page_number,
            dc.content,
            dc.metadata,
            1 - (dc.embedding <=> CAST(:query_vec AS vector)) AS similarity
        FROM document_chunks dc
        WHERE dc.connector_id = :connector_id
        ORDER BY dc.embedding <=> CAST(:query_vec AS vector)
        LIMIT :top_k
    """)

    rows = db.execute(sql, {
        "query_vec": vector_literal,
        "connector_id": connector_id,
        "top_k": top_k,
    })

    return [
        {
            "source_name": r.source_name,
            "source_type": "salesforce",
            "source_url": r.source_url,
            "content": r.content,
            "metadata": r.metadata or {},
            "similarity": float(r.similarity),
            "agent": "salesforce_rag",
        }
        for r in rows
    ]


def format_soql_rows(rows: list[dict], soql: str) -> str:
    if not rows:
        return "No records returned."
    # Table-style text for the LLM
    if not rows:
        return "No records."
    headers = list(rows[0].keys())
    lines = [" | ".join(headers)]
    lines.append("-" * len(lines[0]))
    for row in rows[:20]:           # cap at 20 rows in prompt
        lines.append(" | ".join(str(row.get(h, "")) for h in headers))
    return "\n".join(lines)


# ── Main Agent Node ───────────────────────────────────────────────────────────

async def run_salesforce_agent(state: AgentState) -> dict:
    """
    LangGraph node: routes SF query → RAG and/or live SOQL → synthesizes answer.
    If no Salesforce connector is configured, returns a graceful message.
    """
    trace = [f"[SalesforceAgent] Starting for: {state['query'][:80]}..."]
    db = SessionLocal()

    try:
        sf_config = get_active_sf_connector(db)
        connector_id = get_sf_connector_id(db)

        if not sf_config and not connector_id:
            return {
                "sf_answer": "No Salesforce connector is configured. Add one via /api/v1/connectors/.",
                "sf_sources": [],
                "reasoning_trace": trace + ["[SalesforceAgent] No connector found — skipped."],
                "sources": [],
            }

        # ── Step 1: Classify retrieval path ────────────────────────────────
        llm = get_llm(temperature=0, endpoint_id=state.get("llm_endpoint_id"))
        classifier = ChatPromptTemplate.from_messages([("human", PATH_CLASSIFIER_PROMPT)])
        path = (await (classifier | llm | StrOutputParser()).ainvoke({"query": state["query"]})).strip().lower()
        if path not in ("soql", "rag", "both"):
            path = "both"
        trace.append(f"[SalesforceAgent] Retrieval path: {path}")

        rag_chunks = []
        rag_text = "Not retrieved."
        soql_text = "Not retrieved."
        soql_query = ""
        all_sources = []

        # ── Step 2a: RAG retrieval ──────────────────────────────────────────
        if path in ("rag", "both") and connector_id:
            rag_chunks = await rag_retrieve_sf(
                query=state["query"],
                connector_id=connector_id,
                db=db,
            )
            if rag_chunks:
                rag_text = "\n\n---\n\n".join(
                    f"[SF:{c['source_name']}]\n{c['content']}" for c in rag_chunks
                )
                all_sources += [
                    {
                        "source_name": c["source_name"],
                        "source_type": "salesforce",
                        "source_url": c.get("source_url"),
                        "page_number": None,
                        "similarity": c["similarity"],
                        "agent": "salesforce_rag",
                    }
                    for c in rag_chunks
                ]
                trace.append(f"[SalesforceAgent] RAG: {len(rag_chunks)} chunks retrieved.")
            else:
                rag_text = "No relevant Salesforce records found in vector store."
                trace.append("[SalesforceAgent] RAG: No chunks found.")

        # ── Step 2b: Live SOQL ──────────────────────────────────────────────
        if path in ("soql", "both") and sf_config:
            from app.connectors.salesforce_connector import nl_to_soql_query
            soql_result = await nl_to_soql_query(state["query"], sf_config)

            if "error" in soql_result:
                soql_text = f"SOQL error: {soql_result['error']}"
                trace.append(f"[SalesforceAgent] SOQL error: {soql_result['error']}")
            else:
                soql_query = soql_result.get("soql", "")
                rows = soql_result.get("records", [])
                soql_text = format_soql_rows(rows, soql_query)
                all_sources.append({
                    "source_name": f"Salesforce Live Query",
                    "source_type": "salesforce_live",
                    "source_url": None,
                    "page_number": None,
                    "similarity": 1.0,
                    "agent": "salesforce_soql",
                    "soql": soql_query,
                    "row_count": len(rows),
                })
                trace.append(f"[SalesforceAgent] SOQL returned {len(rows)} rows.")

        # ── Step 3: Synthesize ──────────────────────────────────────────────
        synth_prompt = ChatPromptTemplate.from_messages([("human", SF_SYNTHESIS_PROMPT)])
        answer = await (synth_prompt | llm | StrOutputParser()).ainvoke({
            "query": state["query"],
            "rag_context": rag_text,
            "soql_context": soql_text,
            "soql_summary": soql_query[:120] if soql_query else "N/A",
        })

        trace.append("[SalesforceAgent] Answer synthesized.")

        return {
            "sf_answer": answer,
            "sf_sources": all_sources,
            "reasoning_trace": trace,
            "sources": all_sources,
        }

    finally:
        db.close()
