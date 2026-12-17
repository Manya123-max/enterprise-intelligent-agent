"""
Collections RBAC service — resolves connector access, source citation permissions,
and collection-level guardrail profiles.
"""
import re
from typing import Optional
from sqlalchemy.orm import Session

DEFAULT_ROLES = ["admin", "analyst", "viewer"]


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().strip()).strip("-")
    return slug or "collection"


def seed_default_collection(db: Session) -> None:
    """Ensure a baseline collection exists for existing connectors on first startup."""
    from app.models.document import Connector
    from app.models.governance import (
        Collection,
        CollectionConnector,
        CollectionRoleAccess,
        GuardrailProfile,
    )

    if db.query(Collection).count() > 0:
        return

    default_profile = (
        db.query(GuardrailProfile)
        .filter(GuardrailProfile.is_default == True)
        .first()
    )
    col = Collection(
        name="Default Organization Docs",
        slug="default-organization-docs",
        description="Baseline collection grouping organization documents and session uploads.",
        guardrail_profile_id=default_profile.id if default_profile else None,
        tags=["default", "internal"],
        cache_ttl_seconds=300,
        is_active=True,
    )
    db.add(col)
    db.flush()

    for role in DEFAULT_ROLES:
        db.add(
            CollectionRoleAccess(
                collection_id=col.id,
                role=role,
                can_read=True,
                can_cite_sources=True,
            )
        )

    for conn in db.query(Connector).filter(Connector.is_active == True).all():
        db.add(CollectionConnector(collection_id=col.id, connector_id=conn.id))

    db.commit()


def resolve_collection_query_context(
    db: Session,
    user_role: str,
    collection_id: Optional[int] = None,
) -> dict:
    """
    Resolve allowed connector IDs, citation visibility, guardrail profile IDs,
    and cache TTL for a query. Returns {"allowed": False, ...} when RBAC denies access.
    """
    from app.models.document import Connector
    from app.models.governance import Collection, CollectionConnector, CollectionRoleAccess

    all_active_connectors = db.query(Connector).filter(Connector.is_active == True).all()
    role_connector_ids = {
        c.id for c in all_active_connectors if user_role in (c.allowed_roles or [])
    }

    if collection_id is not None:
        col = db.query(Collection).filter(Collection.id == collection_id, Collection.is_active == True).first()
        if not col:
            return {"allowed": False, "reason": "Collection not found or inactive."}

        access = (
            db.query(CollectionRoleAccess)
            .filter(
                CollectionRoleAccess.collection_id == collection_id,
                CollectionRoleAccess.role == user_role,
            )
            .first()
        )
        if not access or not access.can_read:
            return {
                "allowed": False,
                "reason": f"RBAC intercepted: role '{user_role}' cannot read collection '{col.name}'.",
            }

        assigned_ids = {
            cc.connector_id
            for cc in db.query(CollectionConnector)
            .filter(CollectionConnector.collection_id == collection_id)
            .all()
        }
        # Always preserve session uploads belonging to the user's role alongside assigned connectors
        session_ids = {
            c.id for c in all_active_connectors
            if c.source_type == "session_upload" and c.id in role_connector_ids
        }
        allowed_ids = sorted((assigned_ids & role_connector_ids) | session_ids)
        return {
            "allowed": True,
            "collection": col,
            "allowed_connector_ids": allowed_ids,
            "can_cite_sources": bool(access.can_cite_sources),
            "guardrail_profile_ids": [col.guardrail_profile_id] if col.guardrail_profile_id else None,
            "cache_ttl_seconds": col.cache_ttl_seconds or 300,
        }

    # Unscoped query: include role-accessible connectors and any readable collections
    readable_cols = (
        db.query(CollectionRoleAccess)
        .filter(CollectionRoleAccess.role == user_role, CollectionRoleAccess.can_read == True)
        .all()
    )
    can_cite = any(r.can_cite_sources for r in readable_cols) if readable_cols else True
    return {
        "allowed": True,
        "collection": None,
        "allowed_connector_ids": sorted(role_connector_ids),
        "can_cite_sources": can_cite,
        "guardrail_profile_ids": None,
        "cache_ttl_seconds": 300,
    }
