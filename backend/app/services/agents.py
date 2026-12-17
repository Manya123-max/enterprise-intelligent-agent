"""
Starter agent seeding for the Agent Gallery.
"""
from sqlalchemy.orm import Session


def seed_default_agents(db: Session) -> None:
    """Seed starter published agents if none exist yet."""
    from app.models.governance import Agent, Collection

    if db.query(Agent).count() > 0:
        return

    default_col = db.query(Collection).order_by(Collection.id.asc()).first()
    col_ids = [default_col.id] if default_col else []

    starters = [
        {
            "name": "Enterprise Knowledge Analyst",
            "description": "Synthesizes internal docs, uploaded plans, and policies with inline citations and structured tables.",
            "category": "Custom",
            "agent_type": "analytical",
            "agent_pattern": "orchestrator",
            "system_prompt": "You are an Enterprise Knowledge Analyst. Provide concise, evidence-backed summaries using tables when comparing items and cite all sources inline.",
            "collection_ids": col_ids,
            "enabled_tools": ["internal", "web"],
            "allowed_roles": ["admin", "analyst", "viewer"],
            "allowed_departments": [],
            "scheduling_enabled": True,
            "sample_questions": [
                "Summarize key findings and risks from our latest internal plans",
                "Compare vendor SLA commitments in a structured table",
            ],
            "version": 1,
            "is_pinned": True,
        },
        {
            "name": "Inbox Intelligence",
            "description": "Intelligent email assistant for finding, summarizing, and acting on Gmail threads with MCP tools.",
            "category": "Support",
            "agent_type": "workflow",
            "agent_pattern": "react_tools",
            "system_prompt": "You are Inbox Intelligence. Summarize email threads clearly, highlight action items and owners, and use Gmail tools responsibly when requested.",
            "collection_ids": col_ids,
            "enabled_tools": ["internal", "gmail_mcp"],
            "allowed_roles": ["admin", "analyst"],
            "allowed_departments": ["Engineering", "Sales", "Operations"],
            "scheduling_enabled": False,
            "sample_questions": [
                "Summarize executive email threads from the last 14 days",
                "Which renewal blockers were raised via Gmail this week?",
            ],
            "version": 1,
            "is_pinned": True,
        },
        {
            "name": "CRM Pipeline Advisor",
            "description": "Analyzes Salesforce accounts, opportunities, and revenue risk alongside internal account notes.",
            "category": "Client",
            "agent_type": "analytical",
            "agent_pattern": "parallel_synthesis",
            "system_prompt": "You are a CRM Pipeline Advisor. Correlate pipeline metrics with internal documents, highlight deal risks, and recommend concrete next actions.",
            "collection_ids": col_ids,
            "enabled_tools": ["salesforce", "internal"],
            "allowed_roles": ["admin", "analyst"],
            "allowed_departments": ["Sales", "Finance"],
            "scheduling_enabled": True,
            "sample_questions": [
                "Summarize Q4 enterprise pipeline deals and primary blockers",
                "Which accounts require security questionnaire sign-off before close?",
            ],
            "version": 1,
            "is_pinned": False,
        },
    ]

    for item in starters:
        db.add(Agent(**item))
    db.commit()
