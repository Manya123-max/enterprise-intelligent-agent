"""
Notification service — Slack webhook + SMTP email.
"""
import smtplib
import httpx
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)


async def send_slack(message: str):
    if not settings.SLACK_WEBHOOK_URL:
        logger.warning("[Notify] Slack webhook not configured.")
        return
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            settings.SLACK_WEBHOOK_URL,
            json={"text": message},
        )
        if resp.status_code != 200:
            logger.error(f"[Notify] Slack error: {resp.text}")


async def send_email(to: str, subject: str, body: str):
    if not settings.SMTP_HOST:
        logger.warning("[Notify] SMTP not configured.")
        return
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_USER
    msg["To"] = to
    msg.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(settings.SMTP_USER, to, msg.as_string())
        logger.info(f"[Notify] Email sent to {to}")
    except Exception as e:
        logger.error(f"[Notify] Email error: {e}")


async def send_notification(notify_via: str, target: str, subject: str, body: str):
    """Route notification to configured channel(s)."""
    if notify_via in ("slack", "both"):
        await send_slack(f"*{subject}*\n{body}")
    if notify_via in ("email", "both") and target:
        await send_email(to=target, subject=subject, body=body)
