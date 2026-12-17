from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_role, ROLE_ADMIN
from app.models.user import User
from app.services.demo_data import clear_demo_data, get_demo_status, seed_demo_data

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("/status")
def demo_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    return get_demo_status(db)


@router.post("/seed")
def enable_demo_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    return seed_demo_data(db, current_user)


@router.delete("/reset")
def reset_demo_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    return clear_demo_data(db)
