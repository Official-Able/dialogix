import hashlib
import json
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import models
from app.intelligence.openai_provider import generate_campaign_batch
from app.schemas import CampaignInput, CampaignPatch


def content_hash(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def audit(db: Session, action: str, target_type: str, target_id: str, campaign_id: str | None = None, **metadata) -> None:
    db.add(models.AuditEvent(action=action, target_type=target_type, target_id=target_id, campaign_id=campaign_id, metadata_json=json.dumps(metadata)))


def campaign_dict(campaign: models.Campaign) -> dict:
    return {
        "id": campaign.id, "name": campaign.name, "group_id": campaign.group_id,
        "start_at_utc": campaign.start_at_utc, "end_at_utc": campaign.end_at_utc,
        "timezone": campaign.timezone, "target_min": campaign.target_min,
        "target_max": campaign.target_max, "max_words_per_message": campaign.max_words_per_message, "state": campaign.state, "auto_delivery_enabled": campaign.auto_delivery_enabled, "version": campaign.version,
        "account_ids": [item.account_id for item in campaign.accounts],
        "report_expires_at": campaign.report_expires_at,
    }


def validate_accounts(db: Session, account_ids: list[str], workspace_id: str) -> list[models.TelegramAccount]:
    accounts = list(db.scalars(select(models.TelegramAccount).where(models.TelegramAccount.id.in_(account_ids), models.TelegramAccount.workspace_id == workspace_id)))
    if len(accounts) != len(set(account_ids)):
        raise HTTPException(422, "One or more accounts do not exist")
    if any(account.status != models.AccountStatus.enabled for account in accounts):
        raise HTTPException(409, "Only enabled accounts can participate")
    return accounts


def create_campaign(db: Session, workspace_id: str, data: CampaignInput) -> models.Campaign:
    validate_accounts(db, data.account_ids, workspace_id)
    group = db.get(models.TelegramGroup, data.group_id)
    if not group or group.workspace_id != workspace_id:
        raise HTTPException(422, "Group does not exist")
    campaign = models.Campaign(workspace_id=workspace_id, **data.model_dump(exclude={"account_ids"}))
    campaign.accounts = [models.CampaignAccount(account_id=value) for value in data.account_ids]
    db.add(campaign)
    db.flush()
    audit(db, "campaign.created", "campaign", campaign.id, campaign.id, target_min=data.target_min, target_max=data.target_max)
    db.commit()
    db.refresh(campaign)
    return campaign


def update_campaign(db: Session, campaign: models.Campaign, patch: CampaignPatch) -> models.Campaign:
    if campaign.state not in {models.CampaignState.draft, models.CampaignState.ready, models.CampaignState.paused}:
        raise HTTPException(409, "Campaign cannot be edited in its current state")
    values = patch.model_dump(exclude_unset=True)
    account_ids = values.pop("account_ids", None)
    merged = {
        "name": values.get("name", campaign.name), "group_id": campaign.group_id,
        "start_at_utc": values.get("start_at_utc", campaign.start_at_utc),
        "end_at_utc": values.get("end_at_utc", campaign.end_at_utc),
        "timezone": values.get("timezone", campaign.timezone),
        "target_min": values.get("target_min", campaign.target_min),
        "target_max": values.get("target_max", campaign.target_max),
        "max_words_per_message": values.get("max_words_per_message", campaign.max_words_per_message),
        "account_ids": account_ids if account_ids is not None else [item.account_id for item in campaign.accounts],
    }
    checked = CampaignInput(**merged)
    validate_accounts(db, checked.account_ids, campaign.workspace_id)
    for key, value in values.items():
        setattr(campaign, key, value)
    if account_ids is not None:
        campaign.accounts = [models.CampaignAccount(account_id=value) for value in account_ids]
    campaign.version += 1
    audit(db, "campaign.updated", "campaign", campaign.id, campaign.id, version=campaign.version)
    db.commit()
    db.refresh(campaign)
    return campaign


TRANSITIONS = {
    "ready": ({models.CampaignState.draft}, models.CampaignState.ready),
    "activate": ({models.CampaignState.ready, models.CampaignState.paused}, models.CampaignState.active),
    "pause": ({models.CampaignState.active}, models.CampaignState.paused),
    "resume": ({models.CampaignState.paused}, models.CampaignState.active),
    "cancel": ({models.CampaignState.draft, models.CampaignState.ready, models.CampaignState.active, models.CampaignState.paused}, models.CampaignState.cancelled),
}


def transition(db: Session, campaign: models.Campaign, action: str) -> models.Campaign:
    allowed, target = TRANSITIONS[action]
    if campaign.state not in allowed:
        raise HTTPException(409, f"Cannot {action} campaign from {campaign.state.value}")
    campaign.state = target
    audit(db, f"campaign.{action}", "campaign", campaign.id, campaign.id)
    db.commit()
    db.refresh(campaign)
    return campaign

def simulate(db: Session, campaign: models.Campaign, requested_count: int | None) -> list[models.DraftMessage]:
    enabled = [item.account for item in campaign.accounts if item.account.status == models.AccountStatus.enabled]
    if not enabled:
        raise HTTPException(409, "Campaign has no enabled accounts")
    count = requested_count or campaign.target_min
    if count > campaign.target_max:
        raise HTTPException(422, "Simulation count cannot exceed the campaign-wide target_max")
    topics = list(db.scalars(select(models.Topic).where(models.Topic.campaign_id == campaign.id)))
    sources = list(db.scalars(select(models.SourceMessage).where(models.SourceMessage.campaign_id == campaign.id)))
    # Customer material is adaptable by default. Only content explicitly tagged
    # exact/verbatim is locked against AI rewriting.
    exact_sources = [item for item in sources if "exact" in {tag.strip().lower() for tag in item.tags.split(",")}]
    if len(exact_sources) > count:
        raise HTTPException(422, f"The plan contains {len(exact_sources)} exact prepared messages but the combined target is only {count}")
    topic_statement = "\n".join(f"{item.title}: {item.prompt}" for item in topics) or "Create a useful, relevant group conversation."
    exact_source_ids = {item.id for item in exact_sources}
    adaptable_sources = [item.body for item in sources if item.id not in exact_source_ids]
    if adaptable_sources:
        topic_statement += "\n\nCustomer-supplied material to analyse, rewrite and distribute naturally:\n" + "\n".join(f"- {body}" for body in adaptable_sources)
    duration = campaign.end_at_utc - campaign.start_at_utc
    if duration.total_seconds() <= 0:
        raise HTTPException(422, "Campaign duration must be positive")

    # Use stable, deliberately unequal weights so participation reflects roles
    # without making every account contribute the same number of messages.
    weights = []
    for index, account in enumerate(enabled):
        identity = sum(ord(char) for char in f"{account.id}:{account.persona}:{account.tone_profile}")
        role_factor = 1.18 if index == 0 else 1.0
        weights.append(role_factor * (0.82 + (identity % 37) / 100))
    total_weight = sum(weights)
    raw_quotas = [count * weight / total_weight for weight in weights]
    quotas = [int(value) for value in raw_quotas]
    for index in sorted(range(len(enabled)), key=lambda item: raw_quotas[item] - quotas[item], reverse=True)[:count - sum(quotas)]:
        quotas[index] += 1

    db.execute(delete(models.Approval).where(models.Approval.draft_id.in_(select(models.DraftMessage.id).where(models.DraftMessage.campaign_id == campaign.id))))
    db.execute(delete(models.DraftMessage).where(models.DraftMessage.campaign_id == campaign.id))
    remaining = {account.id: quotas[index] for index, account in enumerate(enabled)}
    hourly_counts: dict[tuple[str, str], int] = {}
    slot_specs = []
    previous_account = None
    previous_scheduled = None
    for index in range(count):
        base = campaign.start_at_utc + timedelta(seconds=duration.total_seconds() * (index + 1) / (count + 1))
        spacing = duration.total_seconds() / (count + 1)
        jitter_seed = sum(ord(char) for char in f"{campaign.id}:{index}")
        jitter = ((jitter_seed % 41) - 20) / 100 * spacing
        scheduled = base + timedelta(seconds=jitter)
        bucket = scheduled.strftime("%Y-%m-%dT%H")
        candidates = [account for account in enabled if remaining[account.id] > 0 and hourly_counts.get((account.id, bucket), 0) < account.hourly_message_limit]
        if not candidates:
            raise HTTPException(422, "Requested plan exceeds the selected accounts' combined hourly capacity")
        burst = previous_account in candidates and index % 11 == 6
        account = previous_account if burst else max(candidates, key=lambda item: (remaining[item.id] / max(1, quotas[enabled.index(item)]), -hourly_counts.get((item.id, bucket), 0)))
        if burst and previous_scheduled:
            scheduled = min(campaign.end_at_utc - timedelta(seconds=1), previous_scheduled + timedelta(seconds=4 + jitter_seed % 15))
            bucket = scheduled.strftime("%Y-%m-%dT%H")
        remaining[account.id] -= 1
        hourly_counts[(account.id, bucket)] = hourly_counts.get((account.id, bucket), 0) + 1
        previous_account = account
        previous_scheduled = scheduled
        rhythm = (jitter_seed + index) % 20
        length_class = "reaction" if rhythm < 2 else "micro" if rhythm < 7 else "short" if rhythm < 14 else "medium" if rhythm < 19 else "long"
        target_words = min(campaign.max_words_per_message, {"reaction": 1, "micro": 3, "short": 12, "medium": 36, "long": 75}[length_class])
        exact_body = exact_sources[index].body if index < len(exact_sources) else None
        emoji_choices = ["🙂", "👍", "💡", "🤔", "👏", "😄"]
        emoji_hint = emoji_choices[(jitter_seed + index) % len(emoji_choices)] if index % 5 == 0 else None
        slot_specs.append({
            "sequence": index + 1,
            "account": account,
            "scheduled_at": scheduled,
            "length_class": length_class,
            "target_words": target_words,
            "max_words": campaign.max_words_per_message,
            "exact_body": exact_body,
            "suggested_reply_to": index if index > 0 and index % 2 == 0 else None,
            "emoji_hint": emoji_hint,
        })

    drafts: list[models.DraftMessage] = []
    sequence_map: dict[int, models.DraftMessage] = {}
    recent_context: list[str] = []
    for batch_start in range(0, len(slot_specs), 20):
        batch = slot_specs[batch_start:batch_start + 20]
        request_slots = [{
            "sequence": slot["sequence"],
            "account_id": slot["account"].id,
            "account_name": slot["account"].display_name,
            "account_handle": slot["account"].handle,
            "persona": slot["account"].persona,
            "tone": slot["account"].tone_profile.replace("_", " "),
            "length_class": slot["length_class"],
            "target_words": slot["target_words"],
            "max_words": slot["max_words"],
            "exact_body": slot["exact_body"],
            "suggested_reply_to": slot["suggested_reply_to"],
            "emoji_hint": slot["emoji_hint"],
            "participant_directory": [{"name": account.display_name, "handle": account.handle, "persona": account.persona} for account in enabled],
        } for slot in batch]
        plans, usage = generate_campaign_batch(topic_statement, request_slots, recent_context)
        db.add(models.AIUsage(workspace_id=campaign.workspace_id, campaign_id=campaign.id, provider=usage["provider"], model=usage["model"], prompt_version=usage["prompt_version"], input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"], message_count=len(batch)))
        for slot, plan in zip(batch, plans):
            draft = models.DraftMessage(
                campaign_id=campaign.id,
                account_id=slot["account"].id,
                body=plan.body,
                origin="prepared" if slot["exact_body"] else "ai_draft",
                sequence=slot["sequence"],
                scheduled_at_utc=slot["scheduled_at"],
                content_hash=content_hash(plan.body),
                length_class=plan.length_class,
                emoji_hint=plan.emoji_hint,
            )
            db.add(draft)
            db.flush()
            if plan.reply_to_sequence and plan.reply_to_sequence in sequence_map:
                draft.reply_to_draft_id = sequence_map[plan.reply_to_sequence].id
            sequence_map[slot["sequence"]] = draft
            drafts.append(draft)
            recent_context.append(f"{slot['account'].display_name}: {plan.body}")
    audit(db, "orchestration.generated", "campaign", campaign.id, campaign.id, count=count, combined_target=True, allocation={account.display_name: quotas[index] for index, account in enumerate(enabled)})
    db.commit()
    for draft in drafts:
        db.refresh(draft)
    return drafts

def metrics(db: Session, campaign: models.Campaign) -> dict:
    rows = db.execute(select(models.DraftMessage.account_id, models.DraftMessage.status, func.count()).where(models.DraftMessage.campaign_id == campaign.id).group_by(models.DraftMessage.account_id, models.DraftMessage.status)).all()
    names = {item.account_id: item.account.display_name for item in campaign.accounts}
    per = {key: {"account_id": key, "account_name": name, "drafts": 0, "approved": 0, "rejected": 0, "delivered": 0} for key, name in names.items()}
    for account_id, status, count in rows:
        per.setdefault(account_id, {"account_id": account_id, "account_name": "Removed account", "drafts": 0, "approved": 0, "rejected": 0, "delivered": 0})
        per[account_id]["drafts"] += count
        if status == models.DraftStatus.approved:
            per[account_id]["approved"] += count
        if status == models.DraftStatus.rejected:
            per[account_id]["rejected"] += count
    deliveries = db.execute(select(models.PilotDelivery.account_id, func.count()).where(models.PilotDelivery.campaign_id == campaign.id, models.PilotDelivery.outcome == "confirmed").group_by(models.PilotDelivery.account_id)).all()
    for account_id, count in deliveries:
        if account_id in per: per[account_id]["delivered"] = count
    totals = {"drafts": sum(x["drafts"] for x in per.values()), "approved": sum(x["approved"] for x in per.values()), "rejected": sum(x["rejected"] for x in per.values()), "delivered": sum(x["delivered"] for x in per.values())}
    return {"campaign_id": campaign.id, "state": campaign.state, "target_min": campaign.target_min, "target_max": campaign.target_max, "combined_target": True, "totals": totals, "shortfall": max(0, campaign.target_min - totals["delivered"]), "per_account": list(per.values())}
