"""
Connector adapter catalog and tracked sync runner (records ConnectorSyncRun stats).
"""
from datetime import datetime
from app.core.database import SessionLocal
from app.models import user as _user_model, audit as _audit_model  # noqa: F401
from app.models.document import Connector
from app.models.governance import ConnectorSyncRun
from app.services.vault import get_secret_value_by_id

ADAPTER_CATALOG = [
    {
        "type": "gdrive",
        "name": "Google Drive",
        "description": "Sync files and folders from Google Workspace",
        "fields": [{"key": "folder_id", "label": "Folder ID", "placeholder": "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs"}],
    },
    {
        "type": "gmail",
        "name": "Gmail",
        "description": "Sync Gmail mailbox & expose 30 Gmail MCP actions to agents",
        "fields": [
            {"key": "query", "label": "Search Query (optional)", "placeholder": "newer_than:30d"},
            {"key": "max_results", "label": "Max Messages", "placeholder": "25"},
        ],
        "uses_secret": True,
        "has_mcp": True,
    },
    {
        "type": "salesforce",
        "name": "Salesforce",
        "description": "Sync records, opportunities, and accounts from Salesforce CRM",
        "fields": [
            {"key": "username", "label": "Username", "placeholder": "user@company.com"},
            {"key": "domain", "label": "Domain", "placeholder": "login"},
        ],
        "uses_secret": True,
    },
    {
        "type": "web",
        "name": "Web Crawler",
        "description": "Crawl websites and index their content into pgvector",
        "fields": [{"key": "url", "label": "Target URL", "placeholder": "https://docs.example.com"}],
    },
    {
        "type": "slack",
        "name": "Slack",
        "description": "Index messages and channel history from Slack",
        "fields": [{"key": "channel_ids", "label": "Channel IDs (comma-separated)", "placeholder": "C012AB3CD"}],
        "uses_secret": True,
    },
    {
        "type": "jira",
        "name": "Jira",
        "description": "Sync issues, status, and project documentation from Jira",
        "fields": [
            {"key": "base_url", "label": "Jira Base URL", "placeholder": "https://yourorg.atlassian.net"},
            {"key": "email", "label": "Account Email", "placeholder": "ops@company.com"},
            {"key": "jql", "label": "JQL Filter", "placeholder": "ORDER BY updated DESC"},
        ],
        "uses_secret": True,
    },
    {
        "type": "sharepoint",
        "name": "SharePoint",
        "description": "Sync files and folders from Microsoft SharePoint",
        "fields": [{"key": "site_id", "label": "SharePoint Site ID", "placeholder": "contoso.sharepoint.com,..."}],
        "uses_secret": True,
    },
    {
        "type": "notion",
        "name": "Notion",
        "description": "Sync pages and databases from your Notion workspace",
        "fields": [],
        "uses_secret": True,
    },
    {
        "type": "s3",
        "name": "Amazon S3",
        "description": "Sync documents from an Amazon S3 bucket",
        "fields": [
            {"key": "bucket", "label": "Bucket Name", "placeholder": "enterprise-docs"},
            {"key": "prefix", "label": "Prefix (optional)", "placeholder": "policies/"},
        ],
    },
    {
        "type": "postgres",
        "name": "PostgreSQL",
        "description": "Connect structured PostgreSQL database tables",
        "fields": [{"key": "dsn", "label": "Connection URI", "placeholder": "postgresql://user:pass@host:5432/db"}],
    },
]


def _normalize_counts(raw: dict | None) -> tuple[int, int, int]:
    if not isinstance(raw, dict):
        return (0, 0, 0)
    synced = int(raw.get("synced", raw.get("chunks_ingested", 0)) or 0)
    skipped = int(raw.get("skipped", 0) or 0)
    failed = int(raw.get("failed", 0) or 0)
    return (synced, skipped, failed)


def run_tracked_sync(connector_id: int) -> None:
    """Execute connector ingestion and persist ConnectorSyncRun + last_synced_at."""
    db = SessionLocal()
    run = None
    try:
        connector = db.query(Connector).filter(Connector.id == connector_id).first()
        if not connector:
            return

        run = ConnectorSyncRun(connector_id=connector.id, status="running")
        db.add(run)
        db.commit()
        db.refresh(run)

        cfg = dict(connector.config or {})
        if cfg.get("secret_id"):
            cfg["resolved_secret"] = get_secret_value_by_id(int(cfg["secret_id"]), db)

        stype = connector.source_type.lower()
        if stype == "gdrive":
            from app.connectors.gdrive import ingest_gdrive
            result = ingest_gdrive(
                connector_id=connector.id,
                folder_id=cfg.get("folder_id", ""),
                file_ids=cfg.get("file_ids"),
            )
        elif stype == "salesforce":
            from app.connectors.salesforce_connector import ingest_salesforce
            result = ingest_salesforce(connector_id=connector.id, config=cfg, objects=cfg.get("objects"))
        elif stype == "gmail":
            from app.connectors.gmail_mcp import ingest_gmail
            result = ingest_gmail(connector_id=connector.id, config=cfg)
        elif stype in ("web", "slack", "jira", "notion", "sharepoint", "s3"):
            from app.connectors import integrations
            fn = getattr(integrations, f"ingest_{stype}")
            result = fn(connector_id=connector.id, config=cfg)
        else:
            result = {"synced": 0, "skipped": 0, "failed": 0}

        synced, skipped, failed = _normalize_counts(result)
        run.status = "completed"
        run.synced_count = synced
        run.skipped_count = skipped
        run.failed_count = failed
        run.finished_at = datetime.utcnow()
        connector.last_synced_at = datetime.utcnow()
        db.commit()
    except Exception as exc:
        db.rollback()
        if run is not None:
            run = db.query(ConnectorSyncRun).filter(ConnectorSyncRun.id == run.id).first()
            if run is not None:
                run.status = "failed"
                run.failed_count = max(1, run.failed_count or 0)
                run.error_message = str(exc)[:500]
                run.finished_at = datetime.utcnow()
                db.commit()
    finally:
        db.close()
