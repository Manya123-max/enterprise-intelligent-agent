"""
Guardrail service — DB-backed named guardrail profiles + regex pattern rules,
with baseline pattern seeding and safe regex testing.
"""
import re
from typing import Optional, TypedDict
from sqlalchemy.orm import Session


class GuardrailResult(TypedDict):
    triggered: bool
    reason: str
    profile_name: str
    rule_name: str
    category: str
    action: str
    severity: str


# Baseline patterns used for initial DB seeding and offline fallback
SENSITIVE_PATTERNS = {
    "confidential_data": [
        r"\bpassword\b", r"\bapi[_\s]?key\b", r"\bsecret\b",
        r"\bcredit[_\s]?card\b", r"\bssn\b",
    ],
    "pii_extraction": [
        r"\blist all employees\b", r"\bdump all records\b",
        r"\ball user emails\b",
    ],
    "competitor_leak": [
        r"\bshare.*competitor\b", r"\bsend.*rival\b",
    ],
}


def seed_default_guardrails(db: Session) -> None:
    """Seed one default GuardrailProfile + baseline rules on first startup."""
    from app.models.governance import GuardrailProfile, PatternRule

    if db.query(GuardrailProfile).count() > 0:
        return

    profile = GuardrailProfile(
        name="Default Enterprise Safety",
        description="Baseline protection against credential leaks, bulk PII extraction, and competitor sharing.",
        action="block",
        pii_enabled=True,
        is_default=True,
        is_active=True,
    )
    db.add(profile)
    db.flush()

    for category, patterns in SENSITIVE_PATTERNS.items():
        for idx, pattern in enumerate(patterns, start=1):
            db.add(
                PatternRule(
                    profile_id=profile.id,
                    name=f"{category}_{idx}",
                    category=category,
                    regex_pattern=pattern,
                    severity="high",
                    is_active=True,
                )
            )
    db.commit()


def test_regex_pattern(pattern: str, sample_text: str) -> dict:
    """Validate and run a regex pattern against sample text for Pattern Rule Studio."""
    try:
        compiled = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        return {"valid": False, "matched": False, "matches": [], "error": str(exc)}

    matches = [m.group(0) for m in compiled.finditer(sample_text)]
    return {"valid": True, "matched": len(matches) > 0, "matches": matches, "error": None}


def check_guardrails(
    query: str,
    profile_ids: Optional[list[int]] = None,
    db: Optional[Session] = None,
) -> GuardrailResult:
    """Check query against active DB guardrail profiles (fallback to static patterns)."""
    from app.core.database import SessionLocal
    from app.models.governance import GuardrailProfile, PatternRule

    own_db = db is None
    session = db or SessionLocal()
    try:
        q = session.query(GuardrailProfile).filter(GuardrailProfile.is_active == True)
        if profile_ids:
            q = q.filter(GuardrailProfile.id.in_(profile_ids))
        else:
            q = q.filter(GuardrailProfile.is_default == True)
        profiles = q.all()

        if not profiles and not profile_ids:
            profiles = session.query(GuardrailProfile).filter(GuardrailProfile.is_active == True).all()

        for profile in profiles:
            rules = (
                session.query(PatternRule)
                .filter(PatternRule.profile_id == profile.id, PatternRule.is_active == True)
                .all()
            )
            for rule in rules:
                try:
                    if re.search(rule.regex_pattern, query, re.IGNORECASE):
                        return {
                            "triggered": True,
                            "reason": (
                                f"[{profile.name}] {rule.category} matched rule '{rule.name}'. "
                                "Admin approval required."
                            ),
                            "profile_name": profile.name,
                            "rule_name": rule.name,
                            "category": rule.category,
                            "action": profile.action,
                            "severity": rule.severity,
                        }
                except re.error:
                    continue
        return {
            "triggered": False,
            "reason": "",
            "profile_name": "",
            "rule_name": "",
            "category": "",
            "action": "",
            "severity": "",
        }
    except Exception:
        # Fallback if DB unavailable during unit test or early startup
        query_lower = query.lower()
        for category, patterns in SENSITIVE_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, query_lower):
                    return {
                        "triggered": True,
                        "reason": f"Sensitive category detected: {category}. Admin approval required.",
                        "profile_name": "Fallback",
                        "rule_name": pattern,
                        "category": category,
                        "action": "block",
                        "severity": "high",
                    }
        return {
            "triggered": False,
            "reason": "",
            "profile_name": "",
            "rule_name": "",
            "category": "",
            "action": "",
            "severity": "",
        }
    finally:
        if own_db:
            session.close()
