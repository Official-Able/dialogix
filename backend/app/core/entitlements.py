from datetime import datetime, timezone

from fastapi import Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models
from app.core.database import get_db
from app.core.security import WorkspaceContext, get_workspace_context


def active_subscription(db: Session, workspace_id: str) -> models.Subscription:
    item = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == workspace_id, models.Subscription.status == models.SubscriptionStatus.active).order_by(models.Subscription.ends_at.desc()).limit(1))
    if not item:
        raise HTTPException(402, "An active Dialogix plan is required")
    ends = item.ends_at if item.ends_at.tzinfo else item.ends_at.replace(tzinfo=timezone.utc)
    if ends <= datetime.now(timezone.utc):
        item.status = models.SubscriptionStatus.expired; db.commit()
        raise HTTPException(402, "Your Dialogix plan has expired")
    if not item.plan.is_free_trial:
        checkout = db.get(models.PaymentCheckout, item.payment_checkout_id) if item.payment_checkout_id else None
        waiver = db.get(models.AccessCode, item.access_code_id) if item.access_code_id else None
        waiver_valid = bool(waiver and waiver.code_type == "professional_waiver" and item.plan.slug == "professional" and waiver.revoked_at is None)
        if (not checkout or checkout.status != "paid") and not waiver_valid:
            raise HTTPException(402, "This paid plan has no confirmed payment entitlement")
    return item


def require_workspace_entitlement(ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)) -> models.Subscription:
    """Reject every protected product route unless its workspace has a valid entitlement."""
    return active_subscription(db, ctx.workspace.id)


def enforce_account_limit(db: Session, workspace_id: str) -> None:
    subscription = active_subscription(db, workspace_id)
    count = db.scalar(select(func.count()).select_from(models.TelegramAccount).where(models.TelegramAccount.workspace_id == workspace_id, models.TelegramAccount.status != models.AccountStatus.removed)) or 0
    if count >= subscription.plan.max_accounts:
        raise HTTPException(409, f"Plan limit reached: {subscription.plan.max_accounts} accounts")


def enforce_campaign_limits(db: Session, workspace_id: str, start_at, end_at, target_max: int) -> None:
    subscription = active_subscription(db, workspace_id)
    active_states = [models.CampaignState.ready, models.CampaignState.active, models.CampaignState.paused]
    count = db.scalar(select(func.count()).select_from(models.Campaign).where(models.Campaign.workspace_id == workspace_id, models.Campaign.state.in_(active_states))) or 0
    if count >= subscription.plan.max_active_campaigns:
        raise HTTPException(409, f"Plan limit reached: {subscription.plan.max_active_campaigns} active campaigns")
    hours = (end_at - start_at).total_seconds() / 3600
    if hours > subscription.plan.max_campaign_hours:
        raise HTTPException(409, f"Plan limit reached: campaign windows may be at most {subscription.plan.max_campaign_hours} hours")
    if target_max > subscription.plan.max_campaign_messages:
        raise HTTPException(409, f"Plan limit reached: campaigns may contain at most {subscription.plan.max_campaign_messages} combined messages")


def enforce_ai_draft_limit(db: Session, workspace_id: str, requested_messages: int = 1) -> None:
    subscription = active_subscription(db, workspace_id)
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    count = db.scalar(select(func.coalesce(func.sum(models.AIUsage.message_count), 0)).where(models.AIUsage.workspace_id == workspace_id, models.AIUsage.created_at >= month_start)) or 0
    remaining = max(0, subscription.plan.monthly_ai_drafts - count)
    if requested_messages > remaining:
        raise HTTPException(409, f"Plan allowance exceeded: {remaining} of {subscription.plan.monthly_ai_drafts} processed messages remain this month")
