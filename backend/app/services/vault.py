"""
Secret Vault encryption service — Fernet symmetric encryption keyed from SECRET_KEY.
"""
import base64
import hashlib
from typing import Optional
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
from app.core.config import settings


def _get_fernet() -> Fernet:
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain_value: str) -> str:
    """Encrypt a plaintext API key or credential for DB storage."""
    return _get_fernet().encrypt(plain_value.encode("utf-8")).decode("utf-8")


def decrypt_secret(encrypted_value: str) -> str:
    """Decrypt a stored SecretVault token back to plaintext."""
    return _get_fernet().decrypt(encrypted_value.encode("utf-8")).decode("utf-8")


def mask_secret(plain_value: str) -> str:
    """Return a non-reversible masked preview (e.g. sk-a••••y7tg)."""
    trimmed = plain_value.strip()
    if len(trimmed) <= 8:
        return "••••"
    return f"{trimmed[:4]}••••{trimmed[-4:]}"


def get_secret_value_by_id(secret_id: Optional[int], db: Session) -> Optional[str]:
    """Resolve and decrypt a secret by ID, returning None if unset or missing."""
    if not secret_id:
        return None
    from app.models.governance import SecretVault

    row = db.query(SecretVault).filter(SecretVault.id == secret_id).first()
    if not row:
        return None
    return decrypt_secret(row.encrypted_value)
