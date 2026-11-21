import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select

from app import models, services
from app.core.config import settings
from app.core.database import SessionLocal
from app.telegram_api import aware, deliver_approved_draft

logger = logging.getLogger("dialogix.scheduled_delivery")


async def dispatch_due_messages() -> None:
    if not settings.telegram_enabled:
        return
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        campaigns = list(db.scalars(select(models.Campaign).where(
            models.Campaign.state == models.CampaignState.active,
            models.Campaign.auto_delivery_enabled.is_(True),
        )))
        for campaign in campaigns:
            if now > aware(campaign.end_at_utc):
                campaign.state = models.CampaignState.completed
                campaign.auto_delivery_enabled = False
                subscription = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == campaign.workspace_id, models.Subscription.status == models.SubscriptionStatus.active).order_by(models.Subscription.ends_at.desc()).limit(1))
                retention_days = subscription.plan.report_retention_days if subscription else 30
                campaign.report_expires_at = now + timedelta(days=retention_days)
                services.audit(db, "campaign.schedule_completed", "campaign", campaign.id, campaign.id)
                db.commit()
                continue
            if now < aware(campaign.start_at_utc):
                continue
            due = list(db.scalars(select(models.DraftMessage).where(
                models.DraftMessage.campaign_id == campaign.id,
                models.DraftMessage.status == models.DraftStatus.approved,
                models.DraftMessage.scheduled_at_utc <= now,
                ~select(models.PilotDelivery.id).where(models.PilotDelivery.draft_id == models.DraftMessage.id).exists(),
            ).order_by(models.DraftMessage.scheduled_at_utc, models.DraftMessage.sequence).limit(10)))
            for draft in due:
                try:
                    await deliver_approved_draft(db, draft, campaign)
                except HTTPException as exc:
                    logger.warning("Scheduled draft %s was not delivered: %s", draft.id, exc.detail)
                    if exc.status_code in {429, 502}:
                        break
