"""
Internal RAG Agent — queries vectorized organizational data.
"""
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from sqlalchemy.orm import Session
from app.agents.state import AgentState
from app.agents.llm_factory import get_llm, get_embeddings
from app.core.database import SessionLocal
from app.models.document import DocumentChunk
from sqlalchemy import text
import json


INTERNAL_SYSTEM_PROMPT = """You are Enterprise Intelligent Agent, an enterprise AI assistant.
{agent_instructions}
You answer questions strictly based on the provided internal documents.
Always cite your sources using [1], [2] matching the retrieved document numbers or [Source: <filename>, Page <n>] inline.
When comparing plans, tiers, metrics, or multiple items, format them cleanly as a Markdown table.
If the documents do not contain enough information, say so clearly — do not hallucinate.
Organizational context: {org_context}
"""

INTERNAL_USER_PROMPT = """
Recent Conversation:
{history}

Question: {query}

Retrieved Documents:
{docs}

Provide a comprehensive answer with inline citations. At the end, list all sources used.
"""


def retrieve_chunks(
    query: str,
    allowed_connector_ids: list,
    top_k: int = 6,
    db: Session = None
) -> list[dict]:
    """Vector similarity search with RBAC filter on connector IDs."""
    if not allowed_connector_ids:
        return []

    embeddings = get_embeddings()
    query_vector = embeddings.embed_query(query)
    vector_literal = f"[{','.join(map(str, query_vector))}]"

    # pgvector cosine similarity search
    sql = text("""
        SELECT
            dc.id,
            dc.source_name,
            dc.source_type,
            dc.source_url,
            dc.page_number,
            dc.content,
            1 - (dc.embedding <=> CAST(:query_vec AS vector)) AS similarity
        FROM document_chunks dc
        WHERE dc.connector_id = ANY(:connector_ids)
        ORDER BY dc.embedding <=> CAST(:query_vec AS vector)
        LIMIT :top_k
    """)

    result = db.execute(sql, {
        "query_vec": vector_literal,
        "connector_ids": allowed_connector_ids,
        "top_k": top_k
    })

    chunks = []
    for row in result:
        chunks.append({
            "id": row.id,
            "source_name": row.source_name,
            "source_type": row.source_type,
            "source_url": row.source_url,
            "page_number": row.page_number,
            "content": row.content,
            "similarity": float(row.similarity),
        })
    return chunks


def format_docs_for_prompt(chunks: list[dict]) -> str:
    formatted = []
    for i, chunk in enumerate(chunks, 1):
        page_info = f", Page {chunk['page_number']}" if chunk['page_number'] else ""
        formatted.append(
            f"[{i}] Source: {chunk['source_name']}{page_info} "
            f"(similarity: {chunk['similarity']:.2f})\n{chunk['content']}"
        )
    return "\n\n---\n\n".join(formatted)


async def run_internal_agent(state: AgentState) -> dict:
    """LangGraph node: retrieve + synthesize from internal docs."""
    db = SessionLocal()
    try:
        quality = (state.get("quality") or "medium").lower()
        top_k = {"low": 3, "medium": 6, "high": 10}.get(quality, 6)
        trace = [f"[InternalAgent] Starting retrieval (quality={quality}, top_k={top_k}) for: {state['query'][:80]}..."]

        chunks = retrieve_chunks(
            query=state["query"],
            allowed_connector_ids=state["allowed_connector_ids"],
            top_k=top_k,
            db=db
        )

        if not chunks:
            return {
                "internal_docs": [],
                "internal_answer": "No relevant internal documents found for this query.",
                "reasoning_trace": trace + ["[InternalAgent] No chunks retrieved."],
                "sources": [],
                "tokens_used": 0,
            }

        trace.append(f"[InternalAgent] Retrieved {len(chunks)} chunks from vector DB.")

        docs_text = format_docs_for_prompt(chunks)
        temp = {"low": 0.0, "medium": 0.1, "high": 0.2}.get(quality, 0.1)
        llm = get_llm(temperature=temp, endpoint_id=state.get("llm_endpoint_id"))
        prompt = ChatPromptTemplate.from_messages([
            ("system", INTERNAL_SYSTEM_PROMPT),
            ("human", INTERNAL_USER_PROMPT),
        ])
        chain = prompt | llm | StrOutputParser()

        history_lines = [
            f"{m.get('role', 'user')}: {str(m.get('content', ''))[:300]}"
            for m in (state.get("chat_history") or [])[-6:]
        ]
        answer = await chain.ainvoke({
            "agent_instructions": state.get("agent_system_prompt") or "",
            "org_context": "Enterprise knowledge base — answer based solely on retrieved documents.",
            "history": "\n".join(history_lines) if history_lines else "None.",
            "query": state["query"],
            "docs": docs_text,
        })

        sources = [
            {
                "source_name": c["source_name"],
                "source_type": c["source_type"],
                "source_url": c["source_url"],
                "page_number": c["page_number"],
                "similarity": c["similarity"],
                "agent": "internal",
            }
            for c in chunks
        ]

        trace.append(f"[InternalAgent] Answer generated. Sources: {[s['source_name'] for s in sources]}")

        return {
            "internal_docs": chunks,
            "internal_answer": answer,
            "reasoning_trace": trace,
            "sources": sources,
            "tokens_used": 0,  # update with actual token count from callback if needed
        }
    finally:
        db.close()
