from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_role, ROLE_ADMIN
from app.models.governance import SecretVault, LlmEndpoint
from app.models.user import User
from app.services.vault import encrypt_secret, mask_secret

router = APIRouter(prefix="/vault", tags=["vault"])


class SecretCreate(BaseModel):
    name: str
    value: str
    provider_hint: Optional[str] = None
    description: Optional[str] = None


class SecretUpdate(BaseModel):
    value: Optional[str] = None
    provider_hint: Optional[str] = None
    description: Optional[str] = None


def _serialize_secret(secret: SecretVault, endpoint_count: int) -> dict:
    return {
        "id": secret.id,
        "name": secret.name,
        "masked_preview": secret.masked_preview,
        "provider_hint": secret.provider_hint,
        "description": secret.description,
        "endpoint_count": endpoint_count,
        "created_at": secret.created_at,
        "updated_at": secret.updated_at,
    }


@router.get("/")
def list_secrets(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    secrets = db.query(SecretVault).order_by(SecretVault.name.asc()).all()
    counts = {
        s.id: db.query(LlmEndpoint).filter(LlmEndpoint.secret_id == s.id).count()
        for s in secrets
    }
    return [_serialize_secret(s, counts[s.id]) for s in secrets]


@router.post("/", status_code=201)
def create_secret(
    req: SecretCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    name = req.name.strip()
    if not name or not req.value.strip():
        raise HTTPException(400, "Secret name and value are required.")
    if db.query(SecretVault).filter(SecretVault.name == name).first():
        raise HTTPException(409, f"Secret '{name}' already exists.")

    plain = req.value.strip()
    secret = SecretVault(
        name=name,
        encrypted_value=encrypt_secret(plain),
        masked_preview=mask_secret(plain),
        provider_hint=req.provider_hint,
        description=req.description,
        created_by=current_user.id,
    )
    db.add(secret)
    db.commit()
    db.refresh(secret)
    return _serialize_secret(secret, 0)


@router.patch("/{secret_id}")
def update_secret(
    secret_id: int,
    req: SecretUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    secret = db.query(SecretVault).filter(SecretVault.id == secret_id).first()
    if not secret:
        raise HTTPException(404, "Secret not found.")

    if req.value is not None:
        plain = req.value.strip()
        if not plain:
            raise HTTPException(400, "Secret value cannot be empty.")
        secret.encrypted_value = encrypt_secret(plain)
        secret.masked_preview = mask_secret(plain)
    if req.provider_hint is not None:
        secret.provider_hint = req.provider_hint
    if req.description is not None:
        secret.description = req.description

    db.commit()
    db.refresh(secret)
    endpoint_count = db.query(LlmEndpoint).filter(LlmEndpoint.secret_id == secret.id).count()
    return _serialize_secret(secret, endpoint_count)


@router.delete("/{secret_id}")
def delete_secret(
    secret_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    secret = db.query(SecretVault).filter(SecretVault.id == secret_id).first()
    if not secret:
        raise HTTPException(404, "Secret not found.")

    in_use = db.query(LlmEndpoint).filter(LlmEndpoint.secret_id == secret_id).count()
    if in_use > 0:
        raise HTTPException(
            409,
            f"Secret '{secret.name}' is referenced by {in_use} LLM endpoint(s). Unlink or delete them first.",
        )

    db.delete(secret)
    db.commit()
    return {"status": "deleted", "id": secret_id}
