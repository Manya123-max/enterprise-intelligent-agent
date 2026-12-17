from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, ROLE_ADMIN
from app.models.governance import Agent, GuardrailProfile, LlmEndpoint, PatternRule
from app.models.user import User

router = APIRouter(prefix="/agents", tags=["agents"])

BASE_CATEGORIES = ["Custom", "Support", "HR", "Client", "Finance", "Engineering"]


class AgentCreate(BaseModel):
    name: str
    description: Optional[str] = None
    category: str = "Custom"
    agent_type: str = "conversational"
    agent_pattern: str = "orchestrator"
    system_prompt: str
    llm_endpoint_id: Optional[int] = None
    collection_ids: list[int] = []
    enabled_tools: list[str] = []
    guardrail_profile_ids: list[int] = []
    allowed_roles: list[str] = []
    allowed_departments: list[str] = []
    scheduling_enabled: bool = False
    sample_questions: list[str] = []
    is_pinned: bool = False


class AgentUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    agent_type: Optional[str] = None
    agent_pattern: Optional[str] = None
    system_prompt: Optional[str] = None
    llm_endpoint_id: Optional[int] = None
    collection_ids: Optional[list[int]] = None
    enabled_tools: Optional[list[str]] = None
    guardrail_profile_ids: Optional[list[int]] = None
    allowed_roles: Optional[list[str]] = None
    allowed_departments: Optional[list[str]] = None
    scheduling_enabled: Optional[bool] = None
    sample_questions: Optional[list[str]] = None
    is_pinned: Optional[bool] = None
    is_active: Optional[bool] = None


def _serialize_agent(a: Agent) -> dict:
    return {
        "id": a.id,
        "name": a.name,
        "description": a.description,
        "category": a.category or "Custom",
        "agent_type": a.agent_type or "conversational",
        "agent_pattern": a.agent_pattern or "orchestrator",
        "system_prompt": a.system_prompt,
        "llm_endpoint_id": a.llm_endpoint_id,
        "llm_endpoint_name": a.llm_endpoint.name if a.llm_endpoint else "Platform Default",
        "collection_ids": a.collection_ids or [],
        "enabled_tools": a.enabled_tools or [],
        "guardrail_profile_ids": a.guardrail_profile_ids or [],
        "allowed_roles": a.allowed_roles or [],
        "allowed_departments": a.allowed_departments or [],
        "scheduling_enabled": bool(a.scheduling_enabled),
        "sample_questions": a.sample_questions or [],
        "version": a.version or 1,
        "is_pinned": a.is_pinned,
        "is_active": a.is_active,
        "chat_count": a.chat_count or 0,
        "created_by": a.created_by,
        "created_at": a.created_at,
        "updated_at": a.updated_at,
    }


@router.get("/categories")
def list_categories(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    db_cats = [row[0] for row in db.query(Agent.category).distinct().all() if row[0]]
    seen = []
    for c in BASE_CATEGORIES + db_cats:
        if c not in seen:
            seen.append(c)
    return seen


@router.get("/endpoints")
def list_available_endpoints(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lightweight endpoint names for Agent Builder dropdown (no secret values)."""
    rows = db.query(LlmEndpoint).filter(LlmEndpoint.is_active == True).all()
    return [
        {"id": ep.id, "name": ep.name, "provider": ep.provider, "model_id": ep.model_id, "is_default": ep.is_default}
        for ep in rows
    ]


@router.get("/options")
def list_builder_options(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Metadata options (guardrail profiles, roles, departments) for the Agent Wizard."""
    profiles = (
        db.query(GuardrailProfile)
        .filter(GuardrailProfile.is_active == True)
        .order_by(GuardrailProfile.id.asc())
        .all()
    )
    profile_list = []
    for p in profiles:
        rule_count = db.query(PatternRule).filter(PatternRule.profile_id == p.id, PatternRule.is_active == True).count()
        profile_list.append(
            {"id": p.id, "name": p.name, "description": p.description, "action": p.action, "rule_count": rule_count}
        )

    db_depts = [row[0] for row in db.query(User.department).distinct().all() if row[0]]
    default_depts = ["Engineering", "Finance", "HR", "Sales", "Operations"]
    departments = []
    for d in default_depts + db_depts:
        if d not in departments:
            departments.append(d)

    return {
        "guardrail_profiles": profile_list,
        "roles": ["admin", "analyst", "viewer"],
        "departments": departments,
    }


@router.get("/")
def list_agents(
    tab: str = Query("all"),
    category: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Agent).filter(Agent.is_active == True)
    if tab == "pinned":
        q = q.filter(Agent.is_pinned == True)
    if category and category != "All":
        q = q.filter(Agent.category == category)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter((Agent.name.ilike(term)) | (Agent.description.ilike(term)))

    if tab == "popular":
        q = q.order_by(Agent.chat_count.desc(), Agent.id.asc())
    elif tab == "recent":
        q = q.order_by(Agent.updated_at.desc(), Agent.id.desc())
    else:
        q = q.order_by(Agent.is_pinned.desc(), Agent.chat_count.desc(), Agent.id.asc())

    return [_serialize_agent(a) for a in q.all()]


@router.post("/", status_code=201)
def create_agent(
    req: AgentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    name = req.name.strip()
    if not name or not req.system_prompt.strip():
        raise HTTPException(400, "Agent name and system_prompt are required.")
    if db.query(Agent).filter(Agent.name == name).first():
        raise HTTPException(409, f"Agent '{name}' already exists.")

    agent = Agent(
        name=name,
        description=req.description,
        category=req.category or "Custom",
        agent_type=req.agent_type or "conversational",
        agent_pattern=req.agent_pattern or "orchestrator",
        system_prompt=req.system_prompt.strip(),
        llm_endpoint_id=req.llm_endpoint_id or None,
        collection_ids=req.collection_ids,
        enabled_tools=req.enabled_tools,
        guardrail_profile_ids=req.guardrail_profile_ids,
        allowed_roles=req.allowed_roles,
        allowed_departments=req.allowed_departments,
        scheduling_enabled=req.scheduling_enabled,
        sample_questions=[q.strip() for q in req.sample_questions if q.strip()],
        version=1,
        is_pinned=req.is_pinned,
        created_by=current_user.id,
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return _serialize_agent(agent)


@router.patch("/{agent_id}")
def update_agent(
    agent_id: int,
    req: AgentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(404, "Agent not found.")

    if req.name is not None:
        clean_name = req.name.strip()
        if not clean_name:
            raise HTTPException(400, "Agent name cannot be empty.")
        conflict = db.query(Agent).filter(Agent.name == clean_name, Agent.id != agent_id).first()
        if conflict:
            raise HTTPException(409, f"Agent '{clean_name}' already exists.")

    versioned_fields = (
        "name",
        "description",
        "category",
        "agent_type",
        "agent_pattern",
        "system_prompt",
        "llm_endpoint_id",
        "collection_ids",
        "enabled_tools",
        "guardrail_profile_ids",
        "allowed_roles",
        "allowed_departments",
        "scheduling_enabled",
        "sample_questions",
    )
    bump_version = False
    for field in versioned_fields + ("is_pinned", "is_active"):
        val = getattr(req, field)
        if val is not None:
            if field == "name":
                val = val.strip()
            elif field == "system_prompt":
                val = val.strip()
            elif field == "llm_endpoint_id" and val == 0:
                val = None
            elif field == "sample_questions":
                val = [q.strip() for q in val if q.strip()]
            if field in versioned_fields and getattr(agent, field) != val:
                bump_version = True
            setattr(agent, field, val)

    if bump_version:
        agent.version = (agent.version or 1) + 1

    db.commit()
    db.refresh(agent)
    return _serialize_agent(agent)


@router.delete("/{agent_id}")
def delete_agent(
    agent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(404, "Agent not found.")
    if current_user.role != ROLE_ADMIN and agent.created_by not in (None, current_user.id):
        raise HTTPException(403, "Only admins or the agent creator can delete this agent.")
    db.delete(agent)
    db.commit()
    return {"status": "deleted", "id": agent_id}
