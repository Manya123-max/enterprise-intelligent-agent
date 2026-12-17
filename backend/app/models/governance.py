from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Boolean,
    DateTime,
    JSON,
    ForeignKey,
    func,
)
from sqlalchemy.orm import relationship
from app.core.database import Base


class SecretVault(Base):
    """Encrypted API keys and credentials referenced by name."""

    __tablename__ = "secret_vault"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    encrypted_value = Column(Text, nullable=False)
    masked_preview = Column(String, nullable=False)
    provider_hint = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    endpoints = relationship("LlmEndpoint", back_populates="secret")


class LlmEndpoint(Base):
    """Registered LLM provider endpoints configurable from the UI."""

    __tablename__ = "llm_endpoints"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    provider = Column(String, nullable=False)  # openai | anthropic | gemini | bedrock | ollama | azure_openai | vllm | custom
    model_id = Column(String, nullable=False)
    base_url = Column(String, nullable=True)
    secret_id = Column(Integer, ForeignKey("secret_vault.id"), nullable=True)
    config = Column(JSON, default=dict)        # temperature, max_tokens, api_version, region
    is_default = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    secret = relationship("SecretVault", back_populates="endpoints")


class GuardrailProfile(Base):
    """Named safety policy profiles assignable to collections or global defaults."""

    __tablename__ = "guardrail_profiles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    description = Column(Text, nullable=True)
    action = Column(String, default="block")   # block | warn
    pii_enabled = Column(Boolean, default=True)
    is_default = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    rules = relationship(
        "PatternRule",
        back_populates="profile",
        cascade="all, delete-orphan",
    )


class PatternRule(Base):
    """Individual regex guardrail rules belonging to a GuardrailProfile."""

    __tablename__ = "pattern_rules"

    id = Column(Integer, primary_key=True, index=True)
    profile_id = Column(Integer, ForeignKey("guardrail_profiles.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    regex_pattern = Column(Text, nullable=False)
    severity = Column(String, default="high")  # high | medium | low
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())

    profile = relationship("GuardrailProfile", back_populates="rules")


class Collection(Base):
    """Logical knowledge collection grouping connectors with per-role RBAC & guardrails."""

    __tablename__ = "collections"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    slug = Column(String, unique=True, index=True, nullable=False)
    description = Column(Text, nullable=True)
    guardrail_profile_id = Column(Integer, ForeignKey("guardrail_profiles.id"), nullable=True)
    tags = Column(JSON, default=list)
    cache_ttl_seconds = Column(Integer, default=300)
    is_active = Column(Boolean, default=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    guardrail_profile = relationship("GuardrailProfile")
    connectors = relationship(
        "CollectionConnector",
        back_populates="collection",
        cascade="all, delete-orphan",
    )
    role_access = relationship(
        "CollectionRoleAccess",
        back_populates="collection",
        cascade="all, delete-orphan",
    )


class CollectionConnector(Base):
    """Many-to-many assignment between Collections and Connectors."""

    __tablename__ = "collection_connectors"

    id = Column(Integer, primary_key=True, index=True)
    collection_id = Column(Integer, ForeignKey("collections.id", ondelete="CASCADE"), nullable=False)
    connector_id = Column(Integer, ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False)

    collection = relationship("Collection", back_populates="connectors")


class CollectionRoleAccess(Base):
    """Per-role READ and SOURCE CITATION permissions for a Collection."""

    __tablename__ = "collection_role_access"

    id = Column(Integer, primary_key=True, index=True)
    collection_id = Column(Integer, ForeignKey("collections.id", ondelete="CASCADE"), nullable=False)
    role = Column(String, nullable=False)
    can_read = Column(Boolean, default=True)
    can_cite_sources = Column(Boolean, default=True)

    collection = relationship("Collection", back_populates="role_access")


class ConnectorSyncRun(Base):
    """Execution history and item counts for connector sync jobs."""

    __tablename__ = "connector_sync_runs"

    id = Column(Integer, primary_key=True, index=True)
    connector_id = Column(Integer, ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False)
    status = Column(String, default="running")  # running | completed | failed
    synced_count = Column(Integer, default=0)
    skipped_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)


class GmailMcpConfig(Base):
    """Stores enabled Gmail MCP tools per Gmail connector."""

    __tablename__ = "gmail_mcp_configs"

    id = Column(Integer, primary_key=True, index=True)
    connector_id = Column(Integer, ForeignKey("connectors.id", ondelete="CASCADE"), unique=True, nullable=False)
    mcp_enabled = Column(Boolean, default=True)
    enabled_tools = Column(JSON, default=list)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class Agent(Base):
    """Published AI agent with custom prompt, scoped collections, LLM, guardrails, RBAC, and versioning."""

    __tablename__ = "agents"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String, default="Custom")
    agent_type = Column(String, default="conversational")
    agent_pattern = Column(String, default="orchestrator")
    system_prompt = Column(Text, nullable=False)
    llm_endpoint_id = Column(Integer, ForeignKey("llm_endpoints.id"), nullable=True)
    collection_ids = Column(JSON, default=list)
    enabled_tools = Column(JSON, default=list)
    guardrail_profile_ids = Column(JSON, default=list)
    allowed_roles = Column(JSON, default=list)
    allowed_departments = Column(JSON, default=list)
    scheduling_enabled = Column(Boolean, default=False)
    sample_questions = Column(JSON, default=list)
    version = Column(Integer, default=1)
    is_pinned = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    chat_count = Column(Integer, default=0)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    llm_endpoint = relationship("LlmEndpoint")


class ChatSession(Base):
    """Persistent conversation thread (Saved or Recent) optionally bound to an Agent."""

    __tablename__ = "chat_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("agents.id"), nullable=True)
    collection_id = Column(Integer, nullable=True)
    title = Column(String, nullable=False)
    is_saved = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    agent = relationship("Agent")
    messages = relationship(
        "ChatMessage",
        back_populates="session",
        order_by="ChatMessage.id",
        cascade="all, delete-orphan",
    )


class ChatMessage(Base):
    """Individual turn within a ChatSession with sources, trace, and run metrics."""

    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String, nullable=False)  # user | assistant | error
    content = Column(Text, nullable=False)
    sources = Column(JSON, default=list)
    reasoning_trace = Column(JSON, default=list)
    route = Column(String, nullable=True)
    pii_detected = Column(String, nullable=True)
    guardrail_triggered = Column(String, nullable=True)
    metrics = Column(JSON, default=dict)
    created_at = Column(DateTime, server_default=func.now())

    session = relationship("ChatSession", back_populates="messages")


class DemoRecord(Base):
    """Tracks record IDs created by Demo Mode so they can be cleanly removed."""

    __tablename__ = "demo_records"

    id = Column(Integer, primary_key=True, index=True)
    table_name = Column(String, nullable=False, index=True)
    record_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, server_default=func.now())
