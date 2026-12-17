from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.governance import ChatSession, ChatMessage
from app.models.user import User

router = APIRouter(prefix="/chats", tags=["chats"])


class ChatCreate(BaseModel):
    title: str = "New Chat"
    agent_id: Optional[int] = None
    collection_id: Optional[int] = None
    is_saved: bool = False


class ChatUpdate(BaseModel):
    title: Optional[str] = None
    is_saved: Optional[bool] = None


def _serialize_session(s: ChatSession) -> dict:
    return {
        "id": s.id,
        "title": s.title,
        "agent_id": s.agent_id,
        "agent_name": s.agent.name if s.agent else None,
        "collection_id": s.collection_id,
        "is_saved": s.is_saved,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }


def _serialize_message(m: ChatMessage) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "sources": m.sources or [],
        "trace": m.reasoning_trace or [],
        "route": m.route,
        "pii": m.pii_detected,
        "guardrail": m.guardrail_triggered,
        "metrics": m.metrics or {},
        "created_at": m.created_at,
    }


@router.get("/")
def list_chats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
        .limit(60)
        .all()
    )
    saved = [_serialize_session(s) for s in rows if s.is_saved]
    recent = [_serialize_session(s) for s in rows if not s.is_saved]
    return {"saved": saved, "recent": recent}


@router.post("/", status_code=201)
def create_chat(
    req: ChatCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = ChatSession(
        user_id=current_user.id,
        agent_id=req.agent_id,
        collection_id=req.collection_id,
        title=req.title.strip() or "New Chat",
        is_saved=req.is_saved,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return _serialize_session(session)


@router.get("/{session_id}")
def get_chat(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(404, "Chat session not found.")
    return {
        **_serialize_session(session),
        "messages": [_serialize_message(m) for m in session.messages],
    }


@router.patch("/{session_id}")
def update_chat(
    session_id: int,
    req: ChatUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(404, "Chat session not found.")
    if req.title is not None:
        session.title = req.title.strip() or session.title
    if req.is_saved is not None:
        session.is_saved = req.is_saved
    db.commit()
    db.refresh(session)
    return _serialize_session(session)


@router.delete("/{session_id}")
def delete_chat(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(404, "Chat session not found.")
    db.delete(session)
    db.commit()
    return {"status": "deleted", "id": session_id}
