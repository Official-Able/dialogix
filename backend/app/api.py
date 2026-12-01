from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app import models, schemas, services
from app.core.config import settings
from app.core.database import get_db
from app.core.entitlements import active_subscription, enforce_account_limit, enforce_campaign_limits, require_workspace_entitlement
from app.core.security import WorkspaceContext, enforce_workspace_role, get_current_user, get_workspace_context

health_router = APIRouter(prefix="/api/v1")
router = APIRouter(prefix="/api/v1", dependencies=[Depends(get_current_user), Depends(require_workspace_entitlement), Depends(enforce_workspace_role)])


def campaign_or_404(db: Session, campaign_id: str, workspace_id: str) -> models.Campaign:
    item = db.get(models.Campaign, campaign_id)
    if not item or item.workspace_id != workspace_id:
        raise HTTPException(404, "Campaign not found")
    return item


def draft_dict(item: models.DraftMessage) -> dict:
    return {
        "id": item.id, "campaign_id": item.campaign_id, "account_id": item.account_id,
        "account_name": item.account.display_name, "body": item.body, "origin": item.origin,
        "sequence": item.sequence, "scheduled_at_utc": services.as_utc(item.scheduled_at_utc),
        "status": item.status, "content_hash": item.content_hash,
        "reply_to_draft_id": item.reply_to_draft_id, "length_class": item.length_class,
        "emoji_hint": item.emoji_hint,
    }


def account_dict(item: models.TelegramAccount) -> dict:
    return schemas.AccountOut.model_validate(item).model_dump(mode="json")


def group_dict(item: models.TelegramGroup) -> dict:
    return schemas.GroupOut.model_validate(item).model_dump(mode="json")


def audit_event_dict(item: models.AuditEvent) -> dict:
    return {
        "id": item.id,
        "campaign_id": item.campaign_id,
        "actor": item.actor,
        "action": item.action,
        "target_type": item.target_type,
        "target_id": item.target_id,
        "metadata_json": item.metadata_json,
        "created_at": item.created_at.isoformat(),
    }


@health_router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "dialogix-api", "telegram_enabled": settings.telegram_enabled}


@health_router.get("/health/ready")
def readiness(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    failed_email_count = db.scalar(select(func.count()).select_from(models.EmailOutbox).where(models.EmailOutbox.status == "failed")) or 0
    heartbeat = db.get(models.ServiceHeartbeat, "dialogix-worker")
    worker_seen_at = heartbeat.updated_at if heartbeat else None
    return {"status": "ready", "service": "dialogix-api", "database": "ok", "failed_email_jobs": failed_email_count, "worker_last_seen_at": worker_seen_at}


@router.get("/bootstrap")
def bootstrap(ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)) -> dict:
    ws = ctx.workspace
    subscription = active_subscription(db, ws.id)
    now = datetime.now(timezone.utc); month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used_messages = db.scalar(select(func.coalesce(func.sum(models.AIUsage.message_count), 0)).where(models.AIUsage.workspace_id == ws.id, models.AIUsage.created_at >= month_start)) or 0
    return {
        "product": "Dialogix", "company": "Datawizable",
        "descriptor": "Intelligent Conversation Orchestration", "simulation_only": not settings.telegram_enabled,
        "workspace": {"id": ws.id, "name": ws.name},
        "usage": {"processed_messages_used": used_messages, "processed_messages_limit": subscription.plan.monthly_ai_drafts, "processed_messages_remaining": max(0, subscription.plan.monthly_ai_drafts - used_messages), "period_ends_at": subscription.ends_at},
        "accounts": [account_dict(item) for item in db.scalars(select(models.TelegramAccount).where(models.TelegramAccount.workspace_id == ws.id))],
        "groups": [group_dict(item) for item in db.scalars(select(models.TelegramGroup).where(models.TelegramGroup.workspace_id == ws.id))],
        "campaigns": [services.campaign_dict(c) for c in db.scalars(select(models.Campaign).where(models.Campaign.workspace_id == ws.id).order_by(models.Campaign.created_at.desc()))],
    }


@router.get("/accounts", response_model=list[schemas.AccountOut])
def accounts(ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    return list(db.scalars(select(models.TelegramAccount).where(models.TelegramAccount.workspace_id == ctx.workspace.id)))


@router.post("/accounts", response_model=schemas.AccountOut, status_code=201)
def create_account(data: schemas.AccountCreate, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    enforce_account_limit(db, ctx.workspace.id)
    values = data.model_dump()
    item = models.TelegramAccount(workspace_id=ctx.workspace.id, **values, connection_state="simulated" if values["is_simulated"] else "disconnected")
    db.add(item); db.flush(); services.audit(db, "account.created", "account", item.id, simulated=True); db.commit(); db.refresh(item)
    return item


@router.patch("/accounts/{account_id}", response_model=schemas.AccountOut)
def update_account(account_id: str, data: schemas.AccountUpdate, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    item = db.get(models.TelegramAccount, account_id)
    if not item or item.workspace_id != ctx.workspace.id or item.status == models.AccountStatus.removed: raise HTTPException(404, "Account not found")
    for key, value in data.model_dump(exclude_unset=True).items(): setattr(item, key, value)
    services.audit(db, "account.updated", "account", item.id); db.commit(); db.refresh(item); return item


def set_account_status(account_id: str, status: models.AccountStatus, db: Session):
    item = db.get(models.TelegramAccount, account_id)
    if not item or item.status == models.AccountStatus.removed: raise HTTPException(404, "Account not found")
    item.status = status
    if status == models.AccountStatus.disabled:
        campaign_ids = list(db.scalars(select(models.CampaignAccount.campaign_id).where(models.CampaignAccount.account_id == account_id)))
        db.execute(delete(models.Approval).where(models.Approval.draft_id.in_(select(models.DraftMessage.id).where(models.DraftMessage.account_id == account_id))))
        db.query(models.DraftMessage).filter(models.DraftMessage.account_id == account_id, models.DraftMessage.status == models.DraftStatus.approved).update({"status": models.DraftStatus.pending})
        for campaign_id in campaign_ids: services.audit(db, "account.disabled", "account", account_id, campaign_id, approvals_revoked=True)
    else: services.audit(db, "account.enabled", "account", account_id)
    db.commit(); db.refresh(item); return item


@router.post("/accounts/{account_id}/enable", response_model=schemas.AccountOut)
def enable_account(account_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    item = db.get(models.TelegramAccount, account_id)
    if not item or item.workspace_id != ctx.workspace.id: raise HTTPException(404, "Account not found")
    return set_account_status(account_id, models.AccountStatus.enabled, db)


@router.post("/accounts/{account_id}/disable", response_model=schemas.AccountOut)
def disable_account(account_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    item = db.get(models.TelegramAccount, account_id)
    if not item or item.workspace_id != ctx.workspace.id: raise HTTPException(404, "Account not found")
    return set_account_status(account_id, models.AccountStatus.disabled, db)


@router.delete("/accounts/{account_id}", status_code=204)
def remove_account(account_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    item = db.get(models.TelegramAccount, account_id)
    if not item or item.workspace_id != ctx.workspace.id: raise HTTPException(404, "Account not found")
    item = set_account_status(account_id, models.AccountStatus.disabled, db); item.status = models.AccountStatus.removed
    db.execute(delete(models.CampaignAccount).where(models.CampaignAccount.account_id == account_id))
    services.audit(db, "account.removed", "account", account_id); db.commit(); return Response(status_code=204)


@router.get("/campaigns", response_model=list[schemas.CampaignOut])
def campaigns(ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return [services.campaign_dict(c) for c in db.scalars(select(models.Campaign).where(models.Campaign.workspace_id == ctx.workspace.id))]


@router.post("/campaigns", response_model=schemas.CampaignOut, status_code=201)
def create_campaign(data: schemas.CampaignInput, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    if services.as_utc(data.start_at_utc) <= datetime.now(timezone.utc):
        raise HTTPException(422, "Choose a start time in the future")
    enforce_campaign_limits(db, ctx.workspace.id, data.start_at_utc, data.end_at_utc, data.target_max)
    group = db.get(models.TelegramGroup, data.group_id)
    if not group or group.workspace_id != ctx.workspace.id:
        raise HTTPException(404, "Group not found")
    if not group.is_simulated:
        live_accounts = list(db.scalars(select(models.TelegramAccount).where(models.TelegramAccount.workspace_id == ctx.workspace.id, models.TelegramAccount.id.in_(data.account_ids), models.TelegramAccount.is_simulated.is_(False))))
        live_ids = [item.id for item in live_accounts]
        verified = set(db.scalars(select(models.TelegramGroupMembership.account_id).where(models.TelegramGroupMembership.group_id == group.id, models.TelegramGroupMembership.account_id.in_(live_ids)))) if live_ids else set()
        missing = [item.display_name for item in live_accounts if item.id not in verified]
        if missing:
            raise HTTPException(409, f"All selected accounts must belong to the group. Missing verification: {', '.join(missing)}")
    return services.campaign_dict(services.create_campaign(db, ctx.workspace.id, data))


@router.get("/campaigns/{campaign_id}", response_model=schemas.CampaignOut)
def get_campaign(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return services.campaign_dict(campaign_or_404(db, campaign_id, ctx.workspace.id))


@router.patch("/campaigns/{campaign_id}", response_model=schemas.CampaignOut)
def patch_campaign(campaign_id: str, data: schemas.CampaignPatch, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign = campaign_or_404(db, campaign_id, ctx.workspace.id)
    target_max = data.target_max if data.target_max is not None else campaign.target_max
    subscription = active_subscription(db, ctx.workspace.id)
    if target_max > subscription.plan.max_campaign_messages:
        raise HTTPException(409, f"Plan limit reached: campaigns may contain at most {subscription.plan.max_campaign_messages} combined messages")
    return services.campaign_dict(services.update_campaign(db, campaign, data))


def run_campaign_action(campaign_id: str, action: str, db: Session, workspace_id: str):
    return services.campaign_dict(services.transition(db, campaign_or_404(db, campaign_id, workspace_id), action))


@router.post("/campaigns/{campaign_id}/ready", response_model=schemas.CampaignOut)
def ready_campaign(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return run_campaign_action(campaign_id, "ready", db, ctx.workspace.id)


@router.post("/campaigns/{campaign_id}/approve-all-and-schedule")
def approve_all_and_schedule(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign = campaign_or_404(db, campaign_id, ctx.workspace.id)
    end_at = campaign.end_at_utc if campaign.end_at_utc.tzinfo else campaign.end_at_utc.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) >= end_at:
        raise HTTPException(409, "This campaign window has ended. Adjust its timing or create a new conversation before starting delivery")
    if services.as_utc(campaign.start_at_utc) <= datetime.now(timezone.utc):
        raise HTTPException(409, "The start time has passed. Reuse the saved preview with a new time before scheduling")
    if campaign.state not in {models.CampaignState.draft, models.CampaignState.ready, models.CampaignState.active}:
        raise HTTPException(409, f"Campaign cannot be scheduled from {campaign.state.value}")
    drafts = list(db.scalars(select(models.DraftMessage).where(models.DraftMessage.campaign_id == campaign.id).order_by(models.DraftMessage.sequence)))
    if not drafts:
        raise HTTPException(409, "Create and review a conversation preview before scheduling")
    for draft in drafts:
        if draft.account.status != models.AccountStatus.enabled:
            raise HTTPException(409, f"{draft.account.display_name} is disabled; update the plan before scheduling")
        draft.status = models.DraftStatus.approved
        approval = db.scalar(select(models.Approval).where(models.Approval.draft_id == draft.id))
        if approval:
            approval.content_hash = draft.content_hash
        else:
            db.add(models.Approval(draft_id=draft.id, content_hash=draft.content_hash))
    live_accounts = [item.account for item in campaign.accounts if not item.account.is_simulated]
    if live_accounts:
        disconnected = [item.display_name for item in live_accounts if item.connection_state != "connected"]
        if disconnected:
            raise HTTPException(409, f"Reconnect these Telegram accounts before scheduling: {', '.join(disconnected)}")
        if len(live_accounts) != len(campaign.accounts):
            raise HTTPException(409, "A live schedule cannot mix simulated and real Telegram accounts")
        if not campaign.group.is_authorized or not campaign.group.telegram_chat_id:
            raise HTTPException(409, "Authorize the selected Telegram group before scheduling")
        campaign.auto_delivery_enabled = True
    else:
        campaign.auto_delivery_enabled = False
    campaign.state = models.CampaignState.active
    services.audit(db, "campaign.approved_all_and_scheduled", "campaign", campaign.id, campaign.id, approved_count=len(drafts), starts_at=campaign.start_at_utc.isoformat())
    db.commit(); db.refresh(campaign)
    return {"status": "scheduled", "campaign": services.campaign_dict(campaign), "approved_count": len(drafts), "starts_at_utc": campaign.start_at_utc, "auto_delivery_enabled": campaign.auto_delivery_enabled}


@router.post("/campaigns/{campaign_id}/activate", response_model=schemas.CampaignOut)
def activate_campaign(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return run_campaign_action(campaign_id, "activate", db, ctx.workspace.id)


@router.post("/campaigns/{campaign_id}/pause", response_model=schemas.CampaignOut)
def pause_campaign(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return run_campaign_action(campaign_id, "pause", db, ctx.workspace.id)


@router.post("/campaigns/{campaign_id}/resume", response_model=schemas.CampaignOut)
def resume_campaign(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return run_campaign_action(campaign_id, "resume", db, ctx.workspace.id)


@router.post("/campaigns/{campaign_id}/cancel", response_model=schemas.CampaignOut)
def cancel_campaign(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return run_campaign_action(campaign_id, "cancel", db, ctx.workspace.id)


@router.delete("/campaigns/{campaign_id}", status_code=204)
def delete_campaign(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign = campaign_or_404(db, campaign_id, ctx.workspace.id)
    if campaign.state in {models.CampaignState.active, models.CampaignState.paused}:
        raise HTTPException(409, "Pause and cancel this campaign before deleting it")
    db.delete(campaign)
    db.commit()
    return Response(status_code=204)


@router.post("/campaigns/{campaign_id}/reschedule", response_model=schemas.CampaignOut, status_code=201)
def reschedule_campaign(campaign_id: str, data: schemas.CampaignReschedule, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    source = campaign_or_404(db, campaign_id, ctx.workspace.id)
    enforce_campaign_limits(db, ctx.workspace.id, data.start_at_utc, data.end_at_utc, source.target_max)
    if source.state in {models.CampaignState.active, models.CampaignState.paused}:
        raise HTTPException(409, "Pause and cancel the running campaign before rescheduling it")
    old_start = source.start_at_utc if source.start_at_utc.tzinfo else source.start_at_utc.replace(tzinfo=timezone.utc)
    old_end = source.end_at_utc if source.end_at_utc.tzinfo else source.end_at_utc.replace(tzinfo=timezone.utc)
    new_start = data.start_at_utc if data.start_at_utc.tzinfo else data.start_at_utc.replace(tzinfo=timezone.utc)
    new_end = data.end_at_utc if data.end_at_utc.tzinfo else data.end_at_utc.replace(tzinfo=timezone.utc)
    if new_start <= datetime.now(timezone.utc):
        raise HTTPException(422, "Choose a reschedule start time in the future")
    old_seconds = max(1.0, (old_end - old_start).total_seconds())
    new_seconds = (new_end - new_start).total_seconds()
    campaign = models.Campaign(workspace_id=source.workspace_id, group_id=source.group_id, name=f"{source.name} (rescheduled)", start_at_utc=data.start_at_utc, end_at_utc=data.end_at_utc, timezone=source.timezone, target_min=source.target_min, target_max=source.target_max, max_words_per_message=source.max_words_per_message, state=models.CampaignState.draft, auto_delivery_enabled=False)
    campaign.accounts = [models.CampaignAccount(account_id=item.account_id) for item in source.accounts]
    db.add(campaign); db.flush()
    for topic in db.scalars(select(models.Topic).where(models.Topic.campaign_id == source.id)):
        db.add(models.Topic(campaign_id=campaign.id, title=topic.title, prompt=topic.prompt))
    for message in db.scalars(select(models.SourceMessage).where(models.SourceMessage.campaign_id == source.id)):
        db.add(models.SourceMessage(campaign_id=campaign.id, body=message.body, editable=message.editable, tags=message.tags))
    mapping: dict[str, models.DraftMessage] = {}
    originals = list(db.scalars(select(models.DraftMessage).where(models.DraftMessage.campaign_id == source.id).order_by(models.DraftMessage.sequence)))
    hourly_counts: dict[tuple[str, datetime], int] = {}
    for original in originals:
        scheduled = original.scheduled_at_utc if original.scheduled_at_utc.tzinfo else original.scheduled_at_utc.replace(tzinfo=timezone.utc)
        progress = min(1.0, max(0.0, (scheduled - old_start).total_seconds() / old_seconds))
        new_time = new_start + timedelta(seconds=new_seconds * progress)
        bucket = (original.account_id, services.as_utc(new_time).replace(minute=0, second=0, microsecond=0))
        hourly_counts[bucket] = hourly_counts.get(bucket, 0) + 1
        if hourly_counts[bucket] > original.account.hourly_message_limit:
            raise HTTPException(422, "The saved plan exceeds an account's hourly limit at the new times. Choose a wider or different window")
        copy = models.DraftMessage(campaign_id=campaign.id, account_id=original.account_id, body=original.body, origin=original.origin, context_version=original.context_version, sequence=original.sequence, scheduled_at_utc=new_time, status=models.DraftStatus.pending, content_hash=original.content_hash, length_class=original.length_class, emoji_hint=original.emoji_hint, reply_to_event_id=original.reply_to_event_id)
        db.add(copy); db.flush(); mapping[original.id] = copy
    for original in originals:
        if original.reply_to_draft_id and original.reply_to_draft_id in mapping:
            mapping[original.id].reply_to_draft_id = mapping[original.reply_to_draft_id].id
    services.audit(db, "campaign.rescheduled", "campaign", campaign.id, campaign.id, source_campaign_id=source.id)
    db.commit(); db.refresh(campaign)
    return services.campaign_dict(campaign)


@router.get("/campaigns/{campaign_id}/report")
def campaign_report(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign = campaign_or_404(db, campaign_id, ctx.workspace.id)
    if campaign.report_expires_at and (campaign.report_expires_at if campaign.report_expires_at.tzinfo else campaign.report_expires_at.replace(tzinfo=timezone.utc)) <= datetime.now(timezone.utc):
        raise HTTPException(410, "This campaign report has reached its plan retention limit")
    summary = services.metrics(db, campaign)
    deliveries = []
    for delivery in db.scalars(select(models.PilotDelivery).where(models.PilotDelivery.campaign_id == campaign.id).order_by(models.PilotDelivery.sent_at)):
        draft = db.get(models.DraftMessage, delivery.draft_id)
        account = db.get(models.TelegramAccount, delivery.account_id)
        deliveries.append({"draft_id": delivery.draft_id, "participant": account.display_name if account else "Removed account", "sequence": draft.sequence if draft else None, "body": draft.body if draft else "", "planned_at_utc": draft.scheduled_at_utc if draft else None, "sent_at_utc": delivery.sent_at, "telegram_message_id": delivery.telegram_message_id, "outcome": delivery.outcome})
    return {"campaign": services.campaign_dict(campaign), "summary": summary, "deliveries": deliveries, "report_expires_at": campaign.report_expires_at}


@router.get("/campaigns/{campaign_id}/topics", response_model=list[schemas.TopicOut])
def topics(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign_or_404(db, campaign_id, ctx.workspace.id); return list(db.scalars(select(models.Topic).where(models.Topic.campaign_id == campaign_id)))


@router.post("/campaigns/{campaign_id}/topics", response_model=schemas.TopicOut, status_code=201)
def create_topic(campaign_id: str, data: schemas.TopicCreate, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign_or_404(db, campaign_id, ctx.workspace.id); item = models.Topic(campaign_id=campaign_id, **data.model_dump()); db.add(item); db.flush(); services.audit(db, "topic.created", "topic", item.id, campaign_id); db.commit(); db.refresh(item); return item


@router.get("/campaigns/{campaign_id}/messages", response_model=list[schemas.MessageOut])
def messages(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign_or_404(db, campaign_id, ctx.workspace.id); return list(db.scalars(select(models.SourceMessage).where(models.SourceMessage.campaign_id == campaign_id)))


@router.post("/campaigns/{campaign_id}/messages", response_model=schemas.MessageOut, status_code=201)
def create_message(campaign_id: str, data: schemas.MessageCreate, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign_or_404(db, campaign_id, ctx.workspace.id); item = models.SourceMessage(campaign_id=campaign_id, **data.model_dump()); db.add(item); db.flush(); services.audit(db, "message.created", "source_message", item.id, campaign_id, editable=item.editable); db.commit(); db.refresh(item); return item


@router.get("/campaigns/{campaign_id}/saved-match")
def saved_campaign_match(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign = campaign_or_404(db, campaign_id, ctx.workspace.id)

    def inputs(plan_id: str):
        topics = db.execute(select(models.Topic.title, models.Topic.prompt).where(models.Topic.campaign_id == plan_id)).all()
        messages = db.execute(select(models.SourceMessage.body, models.SourceMessage.tags, models.SourceMessage.editable).where(models.SourceMessage.campaign_id == plan_id)).all()
        return sorted(topics), sorted(messages)

    def participants(plan):
        return {entry.account_id for entry in plan.accounts}

    candidates = db.scalars(select(models.Campaign).where(
        models.Campaign.workspace_id == campaign.workspace_id, models.Campaign.group_id == campaign.group_id,
        models.Campaign.id != campaign.id, models.Campaign.target_min == campaign.target_min,
        models.Campaign.target_max == campaign.target_max, models.Campaign.max_words_per_message == campaign.max_words_per_message,
        select(models.DraftMessage.id).where(models.DraftMessage.campaign_id == models.Campaign.id).exists(),
    ).order_by(models.Campaign.created_at.desc()).limit(30))
    expected = inputs(campaign.id)
    for candidate in candidates:
        if participants(candidate) == participants(campaign) and inputs(candidate.id) == expected:
            return {"campaign": services.campaign_dict(candidate)}
    return {"campaign": None}


@router.post("/campaigns/{campaign_id}/simulate", response_model=list[schemas.DraftOut])
def simulate(campaign_id: str, data: schemas.SimulateRequest, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign = campaign_or_404(db, campaign_id, ctx.workspace.id)
    return [draft_dict(x) for x in services.simulate(db, campaign, data.message_count, data.use_group_history)]


@router.get("/campaigns/{campaign_id}/drafts", response_model=list[schemas.DraftOut])
def drafts(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign_or_404(db, campaign_id, ctx.workspace.id); return [draft_dict(x) for x in db.scalars(select(models.DraftMessage).where(models.DraftMessage.campaign_id == campaign_id).order_by(models.DraftMessage.sequence))]


@router.patch("/drafts/{draft_id}", response_model=schemas.DraftOut)
def edit_draft(draft_id: str, data: schemas.DraftPatch, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    item = db.get(models.DraftMessage, draft_id)
    if not item: raise HTTPException(404, "Draft not found")
    campaign = campaign_or_404(db, item.campaign_id, ctx.workspace.id)
    values = data.model_dump(exclude_unset=True)
    if "account_id" in values:
        account = db.get(models.TelegramAccount, values["account_id"])
        if not account or account.workspace_id != ctx.workspace.id or account.status != models.AccountStatus.enabled:
            raise HTTPException(422, "Selected account is unavailable")
    scheduled = services.as_utc(values.get("scheduled_at_utc") or item.scheduled_at_utc)
    if "scheduled_at_utc" in values and not services.as_utc(campaign.start_at_utc) <= scheduled <= services.as_utc(campaign.end_at_utc):
        raise HTTPException(422, "The message time must be within the conversation window")
    if "reply_to_draft_id" in values or "scheduled_at_utc" in values:
        parent_id = values.get("reply_to_draft_id", item.reply_to_draft_id)
        if parent_id:
            parent = db.get(models.DraftMessage, parent_id)
            if not parent or parent.campaign_id != item.campaign_id or parent.sequence >= item.sequence or services.as_utc(parent.scheduled_at_utc) > scheduled:
                raise HTTPException(422, "Schedule the reply after its original message in this conversation")
    if "scheduled_at_utc" in values:
        for child in db.scalars(select(models.DraftMessage).where(models.DraftMessage.reply_to_draft_id == item.id)):
            if services.as_utc(child.scheduled_at_utc) < scheduled:
                raise HTTPException(422, "Move the replies first, or keep this message before them")
    for key, value in values.items():
        setattr(item, key, value)
    if "body" in values:
        item.content_hash = services.content_hash(item.body)
    item.status = models.DraftStatus.pending
    db.execute(delete(models.Approval).where(models.Approval.draft_id == draft_id)); services.audit(db, "draft.edited", "draft", draft_id, item.campaign_id, approval_revoked=True); db.commit(); db.refresh(item); return draft_dict(item)


@router.post("/drafts/{draft_id}/{action}", response_model=schemas.DraftOut)
def review_draft(draft_id: str, action: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    if action not in {"approve", "reject"}: raise HTTPException(404, "Unknown review action")
    item = db.get(models.DraftMessage, draft_id)
    if not item: raise HTTPException(404, "Draft not found")
    campaign_or_404(db, item.campaign_id, ctx.workspace.id)
    if action == "approve":
        if item.account.status != models.AccountStatus.enabled: raise HTTPException(409, "Disabled account drafts cannot be approved")
        item.status = models.DraftStatus.approved
        existing = db.scalar(select(models.Approval).where(models.Approval.draft_id == draft_id))
        if existing: existing.content_hash = item.content_hash
        else: db.add(models.Approval(draft_id=draft_id, content_hash=item.content_hash))
    else:
        item.status = models.DraftStatus.rejected; db.execute(delete(models.Approval).where(models.Approval.draft_id == draft_id))
    audit_action = "draft.approved" if action == "approve" else "draft.rejected"
    services.audit(db, audit_action, "draft", draft_id, item.campaign_id, content_hash=item.content_hash); db.commit(); db.refresh(item); return draft_dict(item)


@router.get("/campaigns/{campaign_id}/metrics")
def metrics(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)): return services.metrics(db, campaign_or_404(db, campaign_id, ctx.workspace.id))


@router.get("/campaigns/{campaign_id}/audit-events")
def audit_events(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign_or_404(db, campaign_id, ctx.workspace.id)
    events = db.scalars(select(models.AuditEvent).where(models.AuditEvent.campaign_id == campaign_id).order_by(models.AuditEvent.created_at.desc()))
    return [audit_event_dict(item) for item in events]

