import time
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_role, ROLE_ADMIN
from app.models.audit import AuditLog
from app.models.document import Connector, DocumentChunk
from app.models.governance import Collection, ConnectorSyncRun
from app.models.user import User
from app.services.cache import get_cache_stats

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("/")
def get_pipeline_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    pg_start = time.perf_counter()
    db_size_bytes = db.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0
    pg_latency_ms = round((time.perf_counter() - pg_start) * 1000, 1)

    total_chunks = int(db.query(func.count(DocumentChunk.id)).scalar() or 0)
    total_sources = int(db.query(func.count(func.distinct(DocumentChunk.source_name))).scalar() or 0)

    total_collections = int(db.query(func.count(Collection.id)).scalar() or 0)
    active_collections = int(
        db.query(func.count(Collection.id)).filter(Collection.is_active == True).scalar() or 0
    )

    total_connectors = int(db.query(func.count(Connector.id)).scalar() or 0)
    active_connectors = int(
        db.query(func.count(Connector.id)).filter(Connector.is_active == True).scalar() or 0
    )
    connector_types = [
        row[0]
        for row in db.query(func.distinct(Connector.source_type))
        .filter(Connector.is_active == True)
        .all()
    ]

    running_jobs = int(
        db.query(func.count(ConnectorSyncRun.id))
        .filter(ConnectorSyncRun.status == "running")
        .scalar()
        or 0
    )
    total_sync_runs = int(db.query(func.count(ConnectorSyncRun.id)).scalar() or 0)
    failed_syncs = int(
        db.query(func.count(ConnectorSyncRun.id))
        .filter(ConnectorSyncRun.status == "failed")
        .scalar()
        or 0
    )

    since_24h = datetime.utcnow() - timedelta(hours=24)
    guardrail_triggers_24h = int(
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.guardrail_triggered != None, AuditLog.created_at >= since_24h)
        .scalar()
        or 0
    )
    rbac_intercepts = int(
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.rbac_intercepted == True)
        .scalar()
        or 0
    )

    cache = get_cache_stats()

    return {
        "kpis": {
            "total_chunks": total_chunks,
            "total_sources": total_sources,
            "active_collections": active_collections,
            "total_collections": total_collections,
            "active_connectors": active_connectors,
            "total_connectors": total_connectors,
            "cache_hit_rate_pct": cache["hit_rate_pct"],
            "cache_entries": cache["entries"],
            "running_jobs": running_jobs,
            "guardrail_triggers_24h": guardrail_triggers_24h,
            "rbac_intercepts": rbac_intercepts,
        },
        "architecture_layers": [
            {
                "layer": "L1",
                "name": "Source Connectors",
                "subtitle": "Drive, DB, Gmail, SaaS & Session Upload adapters",
                "tags": connector_types or ["session_upload"],
                "metric": f"{len(connector_types)} active types",
                "status": "HEALTHY",
            },
            {
                "layer": "L2",
                "name": "Pipeline Processing",
                "subtitle": "Chunking, embeddings, PII & guardrail checks",
                "tags": ["MiniLM-L6-v2", "Presidio", "Sync Tracker"],
                "metric": f"{total_sync_runs} sync runs ({running_jobs} running)",
                "status": "DEGRADED" if failed_syncs > 0 and active_connectors > 0 and failed_syncs == total_sync_runs else "HEALTHY",
            },
            {
                "layer": "L3",
                "name": "Knowledge Stores",
                "subtitle": "PostgreSQL pgvector index + RBAC Collections",
                "tags": ["pgvector", f"{active_collections} collections"],
                "metric": f"{total_chunks:,} chunks",
                "status": "HEALTHY",
            },
        ],
        "infrastructure": [
            {
                "name": "PostgreSQL + pgvector",
                "role": "VECTOR & METADATA",
                "status": "OK",
                "latency_ms": pg_latency_ms,
                "metrics": {
                    "Chunks": f"{total_chunks:,}",
                    "Collections": total_collections,
                    "DB Size": f"{round(db_size_bytes / (1024 * 1024), 1)} MB",
                },
            },
            {
                "name": "Semantic Cache",
                "role": cache["backend"].upper(),
                "status": "OK" if cache["healthy"] else "DEGRADED",
                "latency_ms": cache["latency_ms"],
                "metrics": {
                    "Hit Rate": f"{cache['hit_rate_pct']}%",
                    "Hits / Misses": f"{cache['hits']} / {cache['misses']}",
                    "Entries": cache["entries"],
                },
            },
        ],
    }


@router.get("/status")
def get_global_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lightweight global status telemetry for the persistent bottom status bar."""
    running_jobs = int(
        db.query(func.count(ConnectorSyncRun.id))
        .filter(ConnectorSyncRun.status == "running")
        .scalar()
        or 0
    )
    since_24h = datetime.utcnow() - timedelta(hours=24)
    guardrail_triggers_24h = int(
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.guardrail_triggered != None, AuditLog.created_at >= since_24h)
        .scalar()
        or 0
    )
    rbac_intercepts = int(
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.rbac_intercepted == True)
        .scalar()
        or 0
    )
    return {
        "operational": True,
        "running_jobs": running_jobs,
        "guardrail_triggers_24h": guardrail_triggers_24h,
        "rbac_intercepts": rbac_intercepts,
        "role": current_user.role.upper(),
    }
