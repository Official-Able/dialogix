from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_, select

from app import models
from app.core.config import settings
from app.core.database import SessionLocal


def purge_expired_operational_data() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        for campaign in db.scalars(select(models.Campaign).where(models.Campaign.state == models.CampaignState.completed, models.Campaign.report_expires_at.is_(None))):
            subscription = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == campaign.workspace_id).order_by(models.Subscription.ends_at.desc()).limit(1))
            campaign.report_expires_at = now + timedelta(days=subscription.plan.report_retention_days if subscription else 30)
        db.execute(delete(models.TelegramAuthorizationAttempt).where(models.TelegramAuthorizationAttempt.expires_at < now - timedelta(days=1)))
        db.execute(delete(models.SecurityThrottleEvent).where(models.SecurityThrottleEvent.created_at < now - timedelta(days=1)))
        db.execute(delete(models.AuthSession).where(or_(models.AuthSession.expires_at < now - timedelta(days=30), models.AuthSession.revoked_at < now - timedelta(days=30))))
        db.execute(delete(models.EmailOutbox).where(models.EmailOutbox.status == "sent", models.EmailOutbox.sent_at < now - timedelta(days=settings.operational_log_retention_days)))
        db.execute(delete(models.Campaign).where(models.Campaign.state == models.CampaignState.completed, models.Campaign.report_expires_at.is_not(None), models.Campaign.report_expires_at < now))
        db.commit()
