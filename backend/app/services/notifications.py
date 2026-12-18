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


def smtp_is_configured() -> bool:
    """Return True only when real (non-placeholder) SMTP credentials are configured."""
    host = (settings.SMTP_HOST or "").strip()
    user = (settings.SMTP_USER or "").strip()
    pw = (settings.SMTP_PASSWORD or "").strip()
    if not host or not user or not pw:
        return False
    if user in ("your@email.com", "user@company.com") or pw == "app-password":
        return False
    return True


async def send_email(to: str, subject: str, body: str, raise_on_error: bool = False) -> bool:
    if not settings.SMTP_HOST or not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        msg = "[Notify] SMTP not configured."
        logger.warning(msg)
        if raise_on_error:
            raise ValueError(msg)
        return False
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_USER
    msg["To"] = to
    msg.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(settings.SMTP_USER, to, msg.as_string())
        logger.info(f"[Notify] Email sent to {to}")
        return True
    except Exception as e:
        logger.error(f"[Notify] Email error: {e}")
        if raise_on_error:
            raise
        return False


async def send_notification(notify_via: str, target: str, subject: str, body: str):
    """Route notification to configured channel(s)."""
    if notify_via in ("slack", "both"):
        await send_slack(f"*{subject}*\n{body}")
    if notify_via in ("email", "both") and target:
        await send_email(to=target, subject=subject, body=body)
