import re
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_role, ROLE_ADMIN
from app.models.governance import GuardrailProfile, PatternRule
from app.models.user import User
from app.services.guardrails import test_regex_pattern

router = APIRouter(prefix="/guardrails", tags=["guardrails"])


class ProfileCreate(BaseModel):
    name: str
    description: Optional[str] = None
    action: str = "block"
    pii_enabled: bool = True
    is_default: bool = False


class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    action: Optional[str] = None
    pii_enabled: Optional[bool] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None


class RuleCreate(BaseModel):
    name: str
    category: str
    regex_pattern: str
    severity: str = "high"
    is_active: bool = True


class RuleUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    regex_pattern: Optional[str] = None
    severity: Optional[str] = None
    is_active: Optional[bool] = None


class PatternTestRequest(BaseModel):
    regex_pattern: str
    sample_text: str


def _serialize_rule(r: PatternRule) -> dict:
    return {
        "id": r.id,
        "profile_id": r.profile_id,
        "name": r.name,
        "category": r.category,
        "regex_pattern": r.regex_pattern,
        "severity": r.severity,
        "is_active": r.is_active,
        "created_at": r.created_at,
    }


def _serialize_profile(p: GuardrailProfile) -> dict:
    rules = sorted(p.rules, key=lambda r: r.id)
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "action": p.action,
        "pii_enabled": p.pii_enabled,
        "is_default": p.is_default,
        "is_active": p.is_active,
        "rule_count": len(rules),
        "rules": [_serialize_rule(r) for r in rules],
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


def _validate_regex(pattern: str) -> None:
    try:
        re.compile(pattern)
    except re.error as exc:
        raise HTTPException(400, f"Invalid regex pattern: {exc}")


@router.get("/profiles")
def list_profiles(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    rows = db.query(GuardrailProfile).order_by(GuardrailProfile.is_default.desc(), GuardrailProfile.id.asc()).all()
    return [_serialize_profile(p) for p in rows]


@router.post("/profiles", status_code=201)
def create_profile(
    req: ProfileCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "Profile name is required.")
    if db.query(GuardrailProfile).filter(GuardrailProfile.name == name).first():
        raise HTTPException(409, f"Profile '{name}' already exists.")

    profile = GuardrailProfile(
        name=name,
        description=req.description,
        action=req.action,
        pii_enabled=req.pii_enabled,
        is_default=req.is_default,
        created_by=current_user.id,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return _serialize_profile(profile)


@router.patch("/profiles/{profile_id}")
def update_profile(
    profile_id: int,
    req: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    profile = db.query(GuardrailProfile).filter(GuardrailProfile.id == profile_id).first()
    if not profile:
        raise HTTPException(404, "Guardrail profile not found.")

    for field in ("name", "description", "action", "pii_enabled", "is_default", "is_active"):
        val = getattr(req, field)
        if val is not None:
            setattr(profile, field, val.strip() if isinstance(val, str) and field == "name" else val)

    db.commit()
    db.refresh(profile)
    return _serialize_profile(profile)


@router.delete("/profiles/{profile_id}")
def delete_profile(
    profile_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    profile = db.query(GuardrailProfile).filter(GuardrailProfile.id == profile_id).first()
    if not profile:
        raise HTTPException(404, "Guardrail profile not found.")
    db.delete(profile)
    db.commit()
    return {"status": "deleted", "id": profile_id}


@router.post("/profiles/{profile_id}/rules", status_code=201)
def create_rule(
    profile_id: int,
    req: RuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    profile = db.query(GuardrailProfile).filter(GuardrailProfile.id == profile_id).first()
    if not profile:
        raise HTTPException(404, "Guardrail profile not found.")
    _validate_regex(req.regex_pattern)

    rule = PatternRule(
        profile_id=profile_id,
        name=req.name.strip(),
        category=req.category.strip(),
        regex_pattern=req.regex_pattern,
        severity=req.severity,
        is_active=req.is_active,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return _serialize_rule(rule)


@router.patch("/rules/{rule_id}")
def update_rule(
    rule_id: int,
    req: RuleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    rule = db.query(PatternRule).filter(PatternRule.id == rule_id).first()
    if not rule:
        raise HTTPException(404, "Pattern rule not found.")
    if req.regex_pattern is not None:
        _validate_regex(req.regex_pattern)

    for field in ("name", "category", "regex_pattern", "severity", "is_active"):
        val = getattr(req, field)
        if val is not None:
            setattr(rule, field, val)

    db.commit()
    db.refresh(rule)
    return _serialize_rule(rule)


@router.delete("/rules/{rule_id}")
def delete_rule(
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    rule = db.query(PatternRule).filter(PatternRule.id == rule_id).first()
    if not rule:
        raise HTTPException(404, "Pattern rule not found.")
    db.delete(rule)
    db.commit()
    return {"status": "deleted", "id": rule_id}


@router.post("/test-pattern")
def test_pattern(
    req: PatternTestRequest,
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    return test_regex_pattern(req.regex_pattern, req.sample_text)
