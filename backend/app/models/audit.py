from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, func, ForeignKey, Boolean
from app.core.database import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user_email = Column(String, nullable=False)
    query = Column(Text, nullable=False)
    agent_used = Column(String, nullable=True)          # internal | web | orchestrator
    response_summary = Column(Text, nullable=True)
    sources_cited = Column(JSON, default=list)          # list of source metadata
    tokens_used = Column(Integer, default=0)
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    estimated_cost = Column(String, default="0.0000")
    latency_ms = Column(Integer, default=0)
    agent_id = Column(Integer, nullable=True)
    pii_flagged = Column(String, nullable=True)         # what PII was detected/masked
    guardrail_triggered = Column(String, nullable=True) # which guardrail fired
    rbac_intercepted = Column(Boolean, default=False)   # whether RBAC blocked access
    collection_id = Column(Integer, nullable=True)      # collection queried if scoped
    status = Column(String, default="completed")        # completed | blocked | pending_approval
    created_at = Column(DateTime, server_default=func.now())


class ScheduledJob(Base):
    __tablename__ = "scheduled_jobs"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    query = Column(Text, nullable=False)
    cron_expression = Column(String, nullable=False)    # e.g. "0 9 * * 1" = Mon 9am
    notify_via = Column(String, default="email")        # email | slack | both
    notify_target = Column(String, nullable=True)       # email addr or slack channel
    is_active = Column(Boolean, default=True)
    last_run_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
