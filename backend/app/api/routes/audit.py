import csv
import io
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import get_current_user, require_role, ROLE_ADMIN
from app.models.audit import AuditLog, ScheduledJob
from app.models.user import User
from app.services.scheduler import register_job, unregister_job
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/logs")
def get_audit_logs(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    offset = (page - 1) * per_page
    total = db.query(AuditLog).count()
    logs = (
        db.query(AuditLog)
        .order_by(AuditLog.created_at.desc())
        .offset(offset)
        .limit(per_page)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "logs": [
            {
                "id": l.id,
                "user_email": l.user_email,
                "query": l.query[:200],
                "agent_used": l.agent_used,
                "status": l.status,
                "pii_flagged": l.pii_flagged,
                "guardrail_triggered": l.guardrail_triggered,
                "tokens_used": l.tokens_used,
                "created_at": l.created_at,
            }
            for l in logs
        ],
    }


class ScheduleRequest(BaseModel):
    name: str
    query: str
    cron_expression: str
    notify_via: str = "email"
    notify_target: Optional[str] = None


@router.post("/schedule", status_code=201)
def create_scheduled_job(
    req: ScheduleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    job = ScheduledJob(
        name=req.name,
        user_id=current_user.id,
        query=req.query,
        cron_expression=req.cron_expression,
        notify_via=req.notify_via,
        notify_target=req.notify_target,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    register_job(job)
    return {"id": job.id, "name": job.name, "status": "scheduled"}


@router.delete("/schedule/{job_id}")
def delete_scheduled_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    job = db.query(ScheduledJob).filter(
        ScheduledJob.id == job_id,
        ScheduledJob.user_id == current_user.id,
    ).first()
    if not job:
        from fastapi import HTTPException
        raise HTTPException(404, "Job not found")
    job.is_active = False
    db.commit()
    unregister_job(job_id)
    return {"status": "deleted"}


def _compute_user_usage(
    db: Session,
    days: int = 7,
    department: Optional[str] = None,
    search: Optional[str] = None,
) -> dict:
    users_q = db.query(User)
    if department and department != "All":
        if department == "General":
            users_q = users_q.filter((User.department == None) | (User.department == "") | (User.department == "General"))
        else:
            users_q = users_q.filter(User.department == department)
    if search and search.strip():
        term = f"%{search.strip()}%"
        users_q = users_q.filter((User.full_name.ilike(term)) | (User.email.ilike(term)))

    users = users_q.order_by(User.id.asc()).all()
    all_depts = sorted(
        {(u.department or "General") for u in db.query(User).all()}
    )

    cutoff = datetime.utcnow() - timedelta(days=days) if days > 0 else None
    logs_q = db.query(AuditLog)
    if cutoff:
        logs_q = logs_q.filter(AuditLog.created_at >= cutoff)
    logs = logs_q.all()

    by_user: dict[int, list[AuditLog]] = {}
    for l in logs:
        by_user.setdefault(l.user_id, []).append(l)

    rows = []
    for u in users:
        u_logs = by_user.get(u.id, [])
        prompt_tokens = sum(int(l.prompt_tokens or 0) for l in u_logs)
        completion_tokens = sum(int(l.completion_tokens or 0) for l in u_logs)
        total_tokens = sum(int(l.tokens_used or 0) for l in u_logs)
        est_cost = sum(float(l.estimated_cost or 0.0) for l in u_logs)
        last_active = max((l.created_at for l in u_logs if l.created_at), default=None)

        route_counts: dict[str, int] = {}
        for l in u_logs:
            key = l.agent_used or "orchestrator"
            route_counts[key] = route_counts.get(key, 0) + 1
        primary_module = max(route_counts, key=route_counts.get) if route_counts else "Enterprise Chat"

        rows.append({
            "user_id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "department": u.department or "General",
            "role": u.role,
            "total_tokens": total_tokens,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "estimated_cost": round(est_cost, 4),
            "calls": len(u_logs),
            "primary_module": primary_module,
            "last_active": last_active.isoformat() if last_active else None,
        })

    rows.sort(key=lambda r: (r["total_tokens"], r["calls"]), reverse=True)
    return {
        "total_users": db.query(func.count(User.id)).scalar() or 0,
        "filtered_users": len(rows),
        "departments": all_depts,
        "totals": {
            "total_tokens": sum(r["total_tokens"] for r in rows),
            "total_cost": round(sum(r["estimated_cost"] for r in rows), 4),
            "total_calls": sum(r["calls"] for r in rows),
        },
        "users": rows,
    }


@router.get("/usage-users")
def get_user_token_usage(
    days: int = Query(7, ge=0, le=365),
    department: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    return _compute_user_usage(db, days=days, department=department, search=search)


@router.get("/usage-users/export")
def export_user_token_usage_csv(
    days: int = Query(7, ge=0, le=365),
    department: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(ROLE_ADMIN)),
):
    report = _compute_user_usage(db, days=days, department=department, search=search)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Name", "Email", "Department", "Role", "Total Tokens",
        "Prompt Tokens", "Completion Tokens", "Estimated Cost ($)",
        "Calls", "Primary Agent/Route", "Last Active",
    ])
    for r in report["users"]:
        writer.writerow([
            r["full_name"], r["email"], r["department"], r["role"],
            r["total_tokens"], r["prompt_tokens"], r["completion_tokens"],
            f"{r['estimated_cost']:.4f}", r["calls"], r["primary_module"],
            r["last_active"] or "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=enterprise_intelligent_agent_user_token_summary.csv"},
    )
