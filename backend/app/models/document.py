from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, func, ForeignKey, Boolean
from sqlalchemy.dialects.postgresql import ARRAY
from pgvector.sqlalchemy import Vector
from app.core.database import Base


class DocumentChunk(Base):
    """Stores vectorized chunks of ingested documents."""
    __tablename__ = "document_chunks"

    id = Column(Integer, primary_key=True, index=True)
    connector_id = Column(Integer, ForeignKey("connectors.id"), nullable=False)
    source_name = Column(String, nullable=False)        # filename or table name
    source_type = Column(String, nullable=False)        # gdrive | email | postgres | web
    source_url = Column(String, nullable=True)          # original URL or path
    page_number = Column(Integer, nullable=True)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(Vector(384))                     # all-MiniLM-L6-v2 dim
    chunk_metadata = Column("metadata", JSON, default=dict)
    created_at = Column(DateTime, server_default=func.now())


class Connector(Base):
    """Registered data source connectors."""
    __tablename__ = "connectors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    source_type = Column(String, nullable=False)        # gdrive | postgres | email | web
    config = Column(JSON, default=dict)                 # connection params (encrypted in prod)
    allowed_roles = Column(JSON, default=["admin"])     # RBAC: which roles can query this
    schedule = Column(String, nullable=True)            # cron for re-ingestion
    last_synced_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())
