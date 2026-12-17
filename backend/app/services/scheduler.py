"""
APScheduler-based job scheduler for recurring agent queries.
"""
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.models.audit import ScheduledJob
from app.agents.orchestrator import run_query
from app.services.notifications import send_notification
import logging

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()


async def execute_scheduled_job(job_id: int):
    """Run a scheduled query and send notification with results."""
    db: Session = SessionLocal()
    try:
        job = db.query(ScheduledJob).filter(ScheduledJob.id == job_id).first()
        if not job or not job.is_active:
            return

        logger.info(f"[Scheduler] Running job {job_id}: {job.name}")

        # Run through orchestrator (viewer-level, all connectors for now)
        result = await run_query(
            query=job.query,
            user_id=job.user_id,
            user_role="analyst",
            allowed_connector_ids=[],   # populate from job config in production
        )

        answer = result.get("final_answer", "No answer generated.")
        sources = result.get("sources", [])
        source_names = [s["source_name"] for s in sources[:3]]

        # Notify
        await send_notification(
            notify_via=job.notify_via,
            target=job.notify_target,
            subject=f"[Enterprise Intelligent Agent] Scheduled Report: {job.name}",
            body=f"**Query:** {job.query}\n\n**Answer:**\n{answer}\n\n**Sources:** {', '.join(source_names)}",
        )

        # Update last_run_at
        from sqlalchemy import func
        job.last_run_at = func.now()
        db.commit()
        logger.info(f"[Scheduler] Job {job_id} completed.")

    except Exception as e:
        logger.error(f"[Scheduler] Job {job_id} failed: {e}")
    finally:
        db.close()


def register_job(job: ScheduledJob):
    """Add a job to the scheduler."""
    scheduler.add_job(
        execute_scheduled_job,
        trigger=CronTrigger.from_crontab(job.cron_expression),
        args=[job.id],
        id=f"job_{job.id}",
        replace_existing=True,
        name=job.name,
    )
    logger.info(f"[Scheduler] Registered job {job.id}: '{job.name}' [{job.cron_expression}]")


def unregister_job(job_id: int):
    job_key = f"job_{job_id}"
    if scheduler.get_job(job_key):
        scheduler.remove_job(job_key)


def load_all_jobs():
    """Load all active jobs from DB on startup."""
    db = SessionLocal()
    try:
        jobs = db.query(ScheduledJob).filter(ScheduledJob.is_active == True).all()
        for job in jobs:
            register_job(job)
        logger.info(f"[Scheduler] Loaded {len(jobs)} jobs from DB.")
    finally:
        db.close()


def start_scheduler():
    load_all_jobs()
    scheduler.start()
    logger.info("[Scheduler] Started.")


def stop_scheduler():
    scheduler.shutdown()
