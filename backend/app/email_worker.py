import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import or_, select

from app import models
from app.core.database import SessionLocal
from app.core.email import deliver_email

logger = logging.getLogger("dialogix.email_worker")


async def process_email_outbox(batch_size: int = 10) -> int:
    now = datetime.now(timezone.utc)
    stale = now - timedelta(minutes=15)
    with SessionLocal() as db:
        jobs = list(db.scalars(
            select(models.EmailOutbox)
            .where(
                models.EmailOutbox.status.in_(["pending", "retry", "sending"]),
                models.EmailOutbox.next_attempt_at <= now,
                or_(models.EmailOutbox.locked_at.is_(None), models.EmailOutbox.locked_at < stale),
            )
            .order_by(models.EmailOutbox.created_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        ))
        ids = []
        for job in jobs:
            job.status = "sending"
            job.locked_at = now
            job.attempts += 1
            ids.append(job.id)
        db.commit()
    for job_id in ids:
        with SessionLocal() as db:
            job = db.get(models.EmailOutbox, job_id)
            if not job or job.status != "sending":
                continue
            try:
                await deliver_email(job.recipient, job.subject, job.html_body)
                job.status = "sent"
                job.sent_at = datetime.now(timezone.utc)
                job.last_error = None
                job.locked_at = None
            except HTTPException as exc:
                job.status = "failed" if job.attempts >= 8 else "retry"
                job.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=min(60, 2 ** min(job.attempts, 6)))
                job.last_error = str(exc.detail)[:500]
                job.locked_at = None
                logger.warning("Email job %s failed on attempt %s", job.id, job.attempts)
            except Exception as exc:
                job.status = "failed" if job.attempts >= 8 else "retry"
                job.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=min(60, 2 ** min(job.attempts, 6)))
                job.last_error = type(exc).__name__[:500]
                job.locked_at = None
                logger.exception("Unexpected email job failure: %s", job.id)
            db.commit()
    return len(ids)
