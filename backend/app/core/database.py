from sqlalchemy import create_engine, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initialize pgvector extension, all tables, and baseline governance data."""
    # Ensure all ORM models are registered on Base.metadata before create_all
    from app.models import user, document, audit, governance  # noqa: F401

    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    Base.metadata.create_all(bind=engine)

    # Idempotent column migrations for existing tables
    with engine.connect() as conn:
        conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS rbac_intercepted BOOLEAN DEFAULT FALSE"))
        conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS collection_id INTEGER"))
        conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS prompt_tokens INTEGER DEFAULT 0"))
        conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS completion_tokens INTEGER DEFAULT 0"))
        conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS estimated_cost VARCHAR DEFAULT '0.0000'"))
        conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS latency_ms INTEGER DEFAULT 0"))
        conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS agent_id INTEGER"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS agent_type VARCHAR DEFAULT 'conversational'"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS agent_pattern VARCHAR DEFAULT 'orchestrator'"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS guardrail_profile_ids JSON DEFAULT '[]'"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS allowed_roles JSON DEFAULT '[]'"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS allowed_departments JSON DEFAULT '[]'"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS scheduling_enabled BOOLEAN DEFAULT FALSE"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS sample_questions JSON DEFAULT '[]'"))
        conn.execute(text("ALTER TABLE agents ADD COLUMN IF NOT EXISTS version INTEGER DEFAULT 1"))
        conn.commit()

    from app.core.security import ROLE_ADMIN, get_password_hash
    from app.models.user import User
    from app.services.guardrails import seed_default_guardrails
    from app.services.collections import seed_default_collection
    from app.services.agents import seed_default_agents
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            db.add(User(
                email="admin@nexus.ai",
                full_name="Enterprise Admin",
                hashed_password=get_password_hash("admin123"),
                role=ROLE_ADMIN,
                department="Platform",
                is_active=True,
            ))
            db.commit()
        seed_default_guardrails(db)
        seed_default_collection(db)
        seed_default_agents(db)
    finally:
        db.close()
