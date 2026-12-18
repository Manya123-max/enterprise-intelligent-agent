from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_role, ROLE_ADMIN
from app.connectors.gmail_mcp import (
    DEFAULT_GMAIL_TOOL_NAMES,
    GMAIL_MCP_TOOLS,
    execute_gmail_mcp_tool,
)
from app.connectors.registry import ADAPTER_CATALOG, run_tracked_sync
from app.models.document import Connector, DocumentChunk
from app.models.governance import Collection, CollectionConnector, ConnectorSyncRun, GmailMcpConfig
from app.models.user import User
from app.services.vault import get_secret_value_by_id

router = APIRouter(prefix="/connectors", tags=["connectors"])


class ConnectorCreate(BaseModel):
    name: str
    source_type: str
    config: dict = {}
    allowed_roles: list[str] = ["admin", "analyst"]
    schedule: Optional[str] = None
    collection_id: Optional[int] = None


class McpUpdateRequest(BaseModel):
    mcp_enabled: Optional[bool] = None
    enabled_tools: Optional[list[str]] = None


class ConnectorUpdate(BaseModel):
    name: Optional[str] = None
    config: Optional[dict] = None
    allowed_roles: Optional[list[str]] = None
    schedule: Optional[str] = None
    sync_now: bool = False


class McpExecuteRequest(BaseModel):
    tool_name: str
    params: dict = {}


@router.get("/adapters")
def list_adapters(current_user: User = Depends(get_current_user)):
    return ADAPTER_CATALOG


@router.get("/gdrive/browse")
def browse_gdrive(
    parent_id: str = "root",
    search: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Browse folders and sub-documents inside Google Drive using authorized OAuth token."""
    from app.connectors.gdrive import list_gdrive_items

    try:
        return list_gdrive_items(parent_id=parent_id, search=search)
    except Exception as exc:
        raise HTTPException(400, f"Google Drive browse failed: {exc}")


@router.get("/")
def list_connectors(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    connectors = db.query(Connector).filter(Connector.is_active == True).order_by(Connector.id.asc()).all()
    chunk_counts = {
        cid: int(cnt)
        for cid, cnt in db.query(DocumentChunk.connector_id, func.count(DocumentChunk.id))
        .group_by(DocumentChunk.connector_id)
        .all()
    }

    items = []
    for c in connectors:
        if current_user.role != ROLE_ADMIN and current_user.role not in (c.allowed_roles or []):
            continue

        latest = (
            db.query(ConnectorSyncRun)
            .filter(ConnectorSyncRun.connector_id == c.id)
            .order_by(ConnectorSyncRun.id.desc())
            .first()
        )
        mcp_info = None
        if c.source_type == "gmail":
            mcp_cfg = db.query(GmailMcpConfig).filter(GmailMcpConfig.connector_id == c.id).first()
            enabled_tools = mcp_cfg.enabled_tools if mcp_cfg else DEFAULT_GMAIL_TOOL_NAMES
            mcp_info = {
                "enabled": mcp_cfg.mcp_enabled if mcp_cfg else True,
                "enabled_count": len(enabled_tools),
                "total_count": len(GMAIL_MCP_TOOLS),
            }

        raw_cfg = c.config or {}
        config_summary = {
            k: raw_cfg[k]
            for k in ("folder_id", "folder_name", "file_ids", "file_names", "url")
            if k in raw_cfg
        }

        items.append({
            "id": c.id,
            "name": c.name,
            "source_type": c.source_type,
            "allowed_roles": c.allowed_roles,
            "schedule": c.schedule,
            "last_synced_at": c.last_synced_at,
            "chunk_count": chunk_counts.get(c.id, 0),
            "config_summary": config_summary,
            "latest_sync": {
                "status": latest.status,
                "synced_count": latest.synced_count,
                "skipped_count": latest.skipped_count,
                "failed_count": latest.failed_count,
                "error_message": latest.error_message,
                "started_at": latest.started_at,
                "finished_at": latest.finished_at,
            } if latest else None,
            "mcp": mcp_info,
        })
    return items


@router.post("/", status_code=201)
async def create_connector(
    req: ConnectorCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    stype = req.source_type.lower().strip()
    connector = Connector(
        name=req.name.strip(),
        source_type=stype,
        config=req.config or {},
        allowed_roles=req.allowed_roles,
        schedule=req.schedule,
        created_by=current_user.id,
    )
    db.add(connector)
    db.flush()

    if stype == "gmail":
        db.add(
            GmailMcpConfig(
                connector_id=connector.id,
                mcp_enabled=True,
                enabled_tools=DEFAULT_GMAIL_TOOL_NAMES,
            )
        )

    if req.collection_id and db.query(Collection).filter(Collection.id == req.collection_id).first():
        db.add(CollectionConnector(collection_id=req.collection_id, connector_id=connector.id))

    db.commit()
    db.refresh(connector)

    if stype not in ("postgres", "session_upload"):
        background_tasks.add_task(run_tracked_sync, connector.id)

    return {"id": connector.id, "name": connector.name, "status": "ingestion_started"}


@router.post("/{connector_id}/sync")
async def trigger_sync(
    connector_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    connector = db.query(Connector).filter(Connector.id == connector_id).first()
    if not connector:
        raise HTTPException(404, "Connector not found")

    background_tasks.add_task(run_tracked_sync, connector.id)
    return {"status": "sync_started", "connector_id": connector_id}


@router.patch("/{connector_id}")
def update_connector(
    connector_id: int,
    req: ConnectorUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    connector = db.query(Connector).filter(Connector.id == connector_id).first()
    if not connector:
        raise HTTPException(404, "Connector not found")

    if req.name is not None:
        connector.name = req.name.strip()
    if req.allowed_roles is not None:
        connector.allowed_roles = req.allowed_roles
    if req.schedule is not None:
        connector.schedule = req.schedule
    if req.config is not None:
        merged = dict(connector.config or {})
        for k, v in req.config.items():
            if v is None:
                merged.pop(k, None)
            else:
                merged[k] = v
        connector.config = merged

    db.commit()
    db.refresh(connector)
    if req.sync_now:
        background_tasks.add_task(run_tracked_sync, connector.id)
    return {"status": "updated", "id": connector.id, "sync_started": req.sync_now}


@router.delete("/{connector_id}")
def delete_connector(
    connector_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    connector = db.query(Connector).filter(Connector.id == connector_id).first()
    if not connector:
        raise HTTPException(404, "Connector not found")

    db.query(DocumentChunk).filter(DocumentChunk.connector_id == connector_id).delete(synchronize_session=False)
    db.query(ConnectorSyncRun).filter(ConnectorSyncRun.connector_id == connector_id).delete(synchronize_session=False)
    db.query(CollectionConnector).filter(CollectionConnector.connector_id == connector_id).delete(synchronize_session=False)
    db.query(GmailMcpConfig).filter(GmailMcpConfig.connector_id == connector_id).delete(synchronize_session=False)
    db.delete(connector)
    db.commit()
    return {"status": "deleted", "id": connector_id}


@router.get("/{connector_id}/mcp")
def get_connector_mcp(
    connector_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    connector = db.query(Connector).filter(Connector.id == connector_id).first()
    if not connector or connector.source_type != "gmail":
        raise HTTPException(404, "Gmail connector not found")

    cfg = db.query(GmailMcpConfig).filter(GmailMcpConfig.connector_id == connector_id).first()
    if not cfg:
        cfg = GmailMcpConfig(
            connector_id=connector_id,
            mcp_enabled=True,
            enabled_tools=DEFAULT_GMAIL_TOOL_NAMES,
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)

    return {
        "connector_id": connector.id,
        "connector_name": connector.name,
        "mcp_enabled": cfg.mcp_enabled,
        "enabled_tools": cfg.enabled_tools or [],
        "available_tools": GMAIL_MCP_TOOLS,
    }


@router.put("/{connector_id}/mcp")
def update_connector_mcp(
    connector_id: int,
    req: McpUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    connector = db.query(Connector).filter(Connector.id == connector_id).first()
    if not connector or connector.source_type != "gmail":
        raise HTTPException(404, "Gmail connector not found")

    cfg = db.query(GmailMcpConfig).filter(GmailMcpConfig.connector_id == connector_id).first()
    if not cfg:
        cfg = GmailMcpConfig(connector_id=connector_id, mcp_enabled=True, enabled_tools=DEFAULT_GMAIL_TOOL_NAMES)
        db.add(cfg)

    if req.mcp_enabled is not None:
        cfg.mcp_enabled = req.mcp_enabled
    if req.enabled_tools is not None:
        valid = {t["name"] for t in GMAIL_MCP_TOOLS}
        cfg.enabled_tools = [t for t in req.enabled_tools if t in valid]

    db.commit()
    db.refresh(cfg)
    return {
        "connector_id": connector.id,
        "mcp_enabled": cfg.mcp_enabled,
        "enabled_tools": cfg.enabled_tools,
    }


@router.post("/{connector_id}/mcp/execute")
def run_connector_mcp_tool(
    connector_id: int,
    req: McpExecuteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    connector = db.query(Connector).filter(Connector.id == connector_id).first()
    if not connector or connector.source_type != "gmail":
        raise HTTPException(404, "Gmail connector not found")

    cfg = db.query(GmailMcpConfig).filter(GmailMcpConfig.connector_id == connector_id).first()
    if cfg and not cfg.mcp_enabled:
        raise HTTPException(400, "MCP is disabled for this Gmail connector.")
    if cfg and req.tool_name not in (cfg.enabled_tools or []):
        raise HTTPException(403, f"Tool '{req.tool_name}' is not enabled on this connector.")

    c_cfg = connector.config or {}
    token = (
        get_secret_value_by_id(int(c_cfg["secret_id"]), db)
        if c_cfg.get("secret_id")
        else c_cfg.get("access_token", "")
    )
    try:
        return {"tool": req.tool_name, "result": execute_gmail_mcp_tool(req.tool_name, token, req.params)}
    except Exception as exc:
        raise HTTPException(400, f"Gmail MCP tool failed: {exc}")
