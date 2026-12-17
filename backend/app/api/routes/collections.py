from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_role, ROLE_ADMIN
from app.models.document import Connector, DocumentChunk
from app.models.governance import (
    Collection,
    CollectionConnector,
    CollectionRoleAccess,
    GuardrailProfile,
)
from app.models.user import User
from app.services.collections import DEFAULT_ROLES, slugify

router = APIRouter(prefix="/collections", tags=["collections"])


class CollectionCreate(BaseModel):
    name: str
    description: Optional[str] = None
    guardrail_profile_id: Optional[int] = None
    tags: list[str] = []
    cache_ttl_seconds: int = 300
    connector_ids: list[int] = []


class CollectionUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    guardrail_profile_id: Optional[int] = None
    tags: Optional[list[str]] = None
    cache_ttl_seconds: Optional[int] = None
    is_active: Optional[bool] = None


class ConnectorAssignmentRequest(BaseModel):
    connector_ids: list[int]


class RoleAccessItem(BaseModel):
    role: str
    can_read: bool
    can_cite_sources: bool


class RbacUpdateRequest(BaseModel):
    rules: list[RoleAccessItem]


def _serialize_collection(col: Collection, db: Session) -> dict:
    assigned_ids = [cc.connector_id for cc in col.connectors]
    chunk_count = (
        db.query(func.count(DocumentChunk.id))
        .filter(DocumentChunk.connector_id.in_(assigned_ids))
        .scalar()
        if assigned_ids
        else 0
    )
    user_counts = {
        role: count
        for role, count in db.query(User.role, func.count(User.id)).group_by(User.role).all()
    }
    rbac_map = {r.role: r for r in col.role_access}
    all_roles = sorted(set(DEFAULT_ROLES) | set(rbac_map.keys()) | set(user_counts.keys()))

    return {
        "id": col.id,
        "name": col.name,
        "slug": col.slug,
        "description": col.description,
        "guardrail_profile_id": col.guardrail_profile_id,
        "guardrail_profile_name": col.guardrail_profile.name if col.guardrail_profile else None,
        "tags": col.tags or [],
        "cache_ttl_seconds": col.cache_ttl_seconds,
        "is_active": col.is_active,
        "connector_ids": assigned_ids,
        "connector_count": len(assigned_ids),
        "chunk_count": int(chunk_count or 0),
        "rbac": [
            {
                "role": role,
                "members": int(user_counts.get(role, 0)),
                "can_read": rbac_map[role].can_read if role in rbac_map else False,
                "can_cite_sources": rbac_map[role].can_cite_sources if role in rbac_map else False,
            }
            for role in all_roles
        ],
        "created_at": col.created_at,
        "updated_at": col.updated_at,
    }


@router.get("/")
def list_collections(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = db.query(Collection).order_by(Collection.id.asc()).all()
    if current_user.role == ROLE_ADMIN:
        return [_serialize_collection(c, db) for c in rows]

    visible = []
    for col in rows:
        if not col.is_active:
            continue
        access = next((r for r in col.role_access if r.role == current_user.role), None)
        if access and access.can_read:
            visible.append(_serialize_collection(col, db))
    return visible


@router.post("/", status_code=201)
def create_collection(
    req: CollectionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "Collection name is required.")
    if db.query(Collection).filter(Collection.name == name).first():
        raise HTTPException(409, f"Collection '{name}' already exists.")

    base_slug = slugify(name)
    slug = base_slug
    idx = 2
    while db.query(Collection).filter(Collection.slug == slug).first():
        slug = f"{base_slug}-{idx}"
        idx += 1

    if req.guardrail_profile_id:
        if not db.query(GuardrailProfile).filter(GuardrailProfile.id == req.guardrail_profile_id).first():
            raise HTTPException(404, "Guardrail profile not found.")

    col = Collection(
        name=name,
        slug=slug,
        description=req.description,
        guardrail_profile_id=req.guardrail_profile_id,
        tags=req.tags,
        cache_ttl_seconds=req.cache_ttl_seconds,
        created_by=current_user.id,
    )
    db.add(col)
    db.flush()

    for role in DEFAULT_ROLES:
        db.add(
            CollectionRoleAccess(
                collection_id=col.id,
                role=role,
                can_read=(role == "admin"),
                can_cite_sources=(role == "admin"),
            )
        )

    for cid in req.connector_ids:
        if db.query(Connector).filter(Connector.id == cid).first():
            db.add(CollectionConnector(collection_id=col.id, connector_id=cid))

    db.commit()
    db.refresh(col)
    return _serialize_collection(col, db)


@router.get("/{collection_id}")
def get_collection(
    collection_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    col = db.query(Collection).filter(Collection.id == collection_id).first()
    if not col:
        raise HTTPException(404, "Collection not found.")
    return _serialize_collection(col, db)


@router.patch("/{collection_id}")
def update_collection(
    collection_id: int,
    req: CollectionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    col = db.query(Collection).filter(Collection.id == collection_id).first()
    if not col:
        raise HTTPException(404, "Collection not found.")

    if req.name is not None:
        col.name = req.name.strip()
    if req.description is not None:
        col.description = req.description
    if req.guardrail_profile_id is not None:
        if req.guardrail_profile_id == 0:
            col.guardrail_profile_id = None
        else:
            if not db.query(GuardrailProfile).filter(GuardrailProfile.id == req.guardrail_profile_id).first():
                raise HTTPException(404, "Guardrail profile not found.")
            col.guardrail_profile_id = req.guardrail_profile_id
    if req.tags is not None:
        col.tags = req.tags
    if req.cache_ttl_seconds is not None:
        col.cache_ttl_seconds = max(0, req.cache_ttl_seconds)
    if req.is_active is not None:
        col.is_active = req.is_active

    db.commit()
    db.refresh(col)
    return _serialize_collection(col, db)


@router.put("/{collection_id}/connectors")
def assign_connectors(
    collection_id: int,
    req: ConnectorAssignmentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    col = db.query(Collection).filter(Collection.id == collection_id).first()
    if not col:
        raise HTTPException(404, "Collection not found.")

    db.query(CollectionConnector).filter(CollectionConnector.collection_id == collection_id).delete()
    for cid in set(req.connector_ids):
        if db.query(Connector).filter(Connector.id == cid).first():
            db.add(CollectionConnector(collection_id=collection_id, connector_id=cid))

    db.commit()
    db.refresh(col)
    return _serialize_collection(col, db)


@router.put("/{collection_id}/rbac")
def update_rbac(
    collection_id: int,
    req: RbacUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    col = db.query(Collection).filter(Collection.id == collection_id).first()
    if not col:
        raise HTTPException(404, "Collection not found.")

    db.query(CollectionRoleAccess).filter(CollectionRoleAccess.collection_id == collection_id).delete()
    for item in req.rules:
        db.add(
            CollectionRoleAccess(
                collection_id=collection_id,
                role=item.role.strip().lower(),
                can_read=item.can_read,
                can_cite_sources=item.can_cite_sources,
            )
        )

    db.commit()
    db.refresh(col)
    return _serialize_collection(col, db)


@router.delete("/{collection_id}")
def delete_collection(
    collection_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    col = db.query(Collection).filter(Collection.id == collection_id).first()
    if not col:
        raise HTTPException(404, "Collection not found.")
    db.delete(col)
    db.commit()
    return {"status": "deleted", "id": collection_id}
