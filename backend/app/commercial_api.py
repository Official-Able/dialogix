import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas, services
from app.core.database import get_db
from app.core.security import get_current_user
from app.core.config import settings
from app.core.email import send_paid_plan_activated_email, send_plan_request_notice
from app.core.paystack import verify_checkout

public_router = APIRouter(prefix="/api/v1", tags=["plans"])
router = APIRouter(prefix="/api/v1", tags=["customer plan requests"])


def verified_checkout_matches(checkout: models.PaymentCheckout, verified: dict) -> bool:
    customer = verified.get("customer") if isinstance(verified.get("customer"), dict) else {}
    return verified.get("status") == "success" and verified.get("reference") == checkout.provider_reference and int(verified.get("amount") or 0) == checkout.amount_minor and str(verified.get("currency") or "").upper() == checkout.currency.upper() and str(customer.get("email") or "").lower() == checkout.customer_email.lower()


async def activate_verified_checkout(db: Session, checkout: models.PaymentCheckout, event: models.PaymentWebhookEvent | None = None) -> models.Subscription:
    if checkout.status == "paid":
        subscription = db.scalar(select(models.Subscription).where(models.Subscription.payment_checkout_id == checkout.id))
        if not subscription: raise HTTPException(409, "Paid checkout has no subscription and requires investigation")
        if event: event.status = "processed"; event.processed_at = datetime.now(timezone.utc)
        if not checkout.activation_email_sent_at:
            await send_paid_plan_activated_email(db, checkout.plan_request.user, checkout.plan_request.plan, checkout.plan_request.workspace)
            checkout.activation_email_sent_at = datetime.now(timezone.utc)
        db.commit()
        return subscription
    plan_request = checkout.plan_request
    if plan_request.status != "payment_pending":
        if event: event.status = "failed"
        db.commit(); raise HTTPException(409, "This plan request is not awaiting payment")
    for current in db.scalars(select(models.Subscription).where(models.Subscription.workspace_id == plan_request.workspace_id, models.Subscription.status == models.SubscriptionStatus.active)):
        current.status = models.SubscriptionStatus.expired
    now = datetime.now(timezone.utc)
    subscription = models.Subscription(workspace_id=plan_request.workspace_id, plan_id=plan_request.plan_id, payment_checkout_id=checkout.id, status=models.SubscriptionStatus.active, starts_at=now, ends_at=now + timedelta(days=plan_request.plan.duration_days))
    db.add(subscription); db.flush(); checkout.status = "paid"; checkout.paid_at = now; plan_request.status = "approved"
    if event: event.status = "processed"; event.processed_at = now
    services.audit(db, "payment.verified_subscription_activated", "payment_checkout", checkout.id, plan_request_id=plan_request.id, workspace_id=plan_request.workspace_id, subscription_id=subscription.id, amount_minor=checkout.amount_minor, currency=checkout.currency, provider="paystack")
    await send_paid_plan_activated_email(db, plan_request.user, plan_request.plan, plan_request.workspace)
    checkout.activation_email_sent_at = now
    db.commit()
    return subscription


def plan_dict(item: models.Plan) -> dict:
    return {key: getattr(item, key) for key in ("id", "slug", "name", "duration_days", "max_accounts", "max_active_campaigns", "max_campaign_hours", "max_workspace_members", "monthly_ai_drafts", "max_campaign_messages", "report_retention_days", "is_free_trial", "price_minor", "currency", "show_price", "is_custom")}


@public_router.get("/plans")
def public_plans(db: Session = Depends(get_db)):
    return [plan_dict(item) for item in db.scalars(select(models.Plan).where(models.Plan.is_active.is_(True)).order_by(models.Plan.name))]


@router.post("/plan-requests", status_code=201)
async def request_plan(data: schemas.PlanRequestCreate, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.email_verified_at: raise HTTPException(403, "Verify your email first")
    plan = db.get(models.Plan, data.plan_id)
    if not plan or not plan.is_active: raise HTTPException(422, "Selected plan is unavailable")
    pending = db.scalar(select(models.PlanRequest).where(models.PlanRequest.user_id == user.id, models.PlanRequest.status == "pending"))
    if pending: raise HTTPException(409, "You already have a pending plan request")
    workspace = models.Workspace(name=data.workspace_name.strip()); db.add(workspace); db.flush()
    db.add(models.WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role=models.MembershipRole.owner))
    db.add(models.TelegramGroup(workspace_id=workspace.id, title="Dialogix Simulation Room", disclosure_text="Some contributions are AI-assisted and reviewed by the administrator.", is_simulated=True))
    request = models.PlanRequest(user_id=user.id, workspace_id=workspace.id, plan_id=plan.id); db.add(request); db.flush()
    if plan.is_free_trial:
        previous_trial = db.scalar(select(models.PlanRequest).join(models.Plan, models.PlanRequest.plan_id == models.Plan.id).where(models.PlanRequest.user_id == user.id, models.Plan.is_free_trial.is_(True), models.PlanRequest.id != request.id))
        if previous_trial: raise HTTPException(409, "The one-time Dialogix Free Pilot has already been used by this account")
        request.status = "approved"; request.decided_at = datetime.now(timezone.utc)
        db.add(models.Subscription(workspace_id=workspace.id, plan_id=plan.id, status=models.SubscriptionStatus.active, starts_at=datetime.now(timezone.utc), ends_at=datetime.now(timezone.utc) + timedelta(days=plan.duration_days)))
    else:
        await send_plan_request_notice(db, user, plan, workspace)
    db.commit(); db.refresh(request)
    return {"id": request.id, "status": request.status, "workspace_id": workspace.id, "workspace": workspace.name, "plan": plan_dict(plan)}


@router.post("/workspaces/{workspace_id}/plan-requests", status_code=201)
async def request_upgrade(workspace_id: str, data: schemas.PlanUpgradeRequest, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    membership = db.scalar(select(models.WorkspaceMembership).where(models.WorkspaceMembership.workspace_id == workspace_id, models.WorkspaceMembership.user_id == user.id))
    if not membership or membership.role not in {models.MembershipRole.owner, models.MembershipRole.admin}:
        raise HTTPException(403, "Workspace owner or administrator access required")
    plan = db.get(models.Plan, data.plan_id)
    if not plan or not plan.is_active or plan.is_free_trial:
        raise HTTPException(422, "Select an available paid plan")
    current = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == workspace_id, models.Subscription.status == models.SubscriptionStatus.active).order_by(models.Subscription.ends_at.desc()).limit(1))
    if current and current.plan_id == plan.id:
        raise HTTPException(409, "This workspace already uses the selected plan")
    pending = db.scalar(select(models.PlanRequest).where(models.PlanRequest.workspace_id == workspace_id, models.PlanRequest.status.in_(["pending", "payment_pending"])))
    if pending: raise HTTPException(409, "This workspace already has a plan request in progress")
    request = models.PlanRequest(user_id=user.id, workspace_id=workspace_id, plan_id=plan.id)
    db.add(request); db.flush(); await send_plan_request_notice(db, user, plan, membership.workspace); db.commit(); db.refresh(request)
    return {"id": request.id, "status": request.status, "workspace_id": workspace_id, "workspace": membership.workspace.name, "plan": plan_dict(plan)}


@router.get("/workspaces/{workspace_id}/billing")
def workspace_billing(workspace_id: str, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    membership = db.scalar(select(models.WorkspaceMembership).where(models.WorkspaceMembership.workspace_id == workspace_id, models.WorkspaceMembership.user_id == user.id))
    if not membership: raise HTTPException(403, "Workspace access required")
    subscriptions = list(db.scalars(select(models.Subscription).where(models.Subscription.workspace_id == workspace_id).order_by(models.Subscription.starts_at.desc())))
    requests = list(db.scalars(select(models.PlanRequest).where(models.PlanRequest.workspace_id == workspace_id).order_by(models.PlanRequest.created_at.desc())))
    return {
        "subscriptions": [{"id": item.id, "plan": plan_dict(item.plan), "status": item.status.value, "starts_at": item.starts_at, "ends_at": item.ends_at, "payment_confirmed": item.plan.is_free_trial or bool(item.payment_checkout_id and db.get(models.PaymentCheckout, item.payment_checkout_id) and db.get(models.PaymentCheckout, item.payment_checkout_id).status == "paid")} for item in subscriptions],
        "requests": [{"id": item.id, "plan": plan_dict(item.plan), "status": item.status, "created_at": item.created_at, "quoted_price_minor": item.quoted_price_minor, "quoted_currency": item.quoted_currency} for item in requests],
    }


@router.get("/plan-requests")
def my_plan_requests(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [{"id": item.id, "status": item.status, "workspace_id": item.workspace_id, "workspace": item.workspace.name, "plan": plan_dict(item.plan), "created_at": item.created_at} for item in db.scalars(select(models.PlanRequest).where(models.PlanRequest.user_id == user.id).order_by(models.PlanRequest.created_at.desc()))]


@public_router.post("/payments/paystack/webhook")
async def paystack_webhook(request: Request, paystack_signature: str | None = Header(default=None), x_paystack_signature: str | None = Header(default=None), db: Session = Depends(get_db)):
    body = await request.body()
    valid_signature = False
    if paystack_signature and settings.paystack_webhook_secret:
        fields = [part.strip() for part in paystack_signature.split(",")]
        timestamp = next((part[2:] for part in fields if part.startswith("t=")), "")
        signatures = [part[3:].split(":", 1)[-1] for part in fields if part.startswith("v1=")]
        if timestamp.isdigit() and abs(datetime.now(timezone.utc).timestamp() - int(timestamp)) <= 300:
            expected = hmac.new(settings.paystack_webhook_secret.encode(), timestamp.encode() + b"." + body, hashlib.sha512).hexdigest()
            valid_signature = any(hmac.compare_digest(expected, candidate) for candidate in signatures)
    elif x_paystack_signature and settings.paystack_secret_key:
        expected = hmac.new(settings.paystack_secret_key.encode(), body, hashlib.sha512).hexdigest()
        valid_signature = hmac.compare_digest(expected, x_paystack_signature)
    if not valid_signature: raise HTTPException(401, "Invalid or missing Paystack signature")
    try: payload = json.loads(body)
    except json.JSONDecodeError as exc: raise HTTPException(400, "Invalid webhook payload") from exc
    if not isinstance(payload, dict): raise HTTPException(400, "Invalid webhook payload")
    data = payload.get("data")
    if payload.get("event") != "charge.success" or not isinstance(data, dict): return {"status": "ignored"}
    reference = str(data.get("reference") or "")
    event_key = f"charge.success:{reference}"
    existing = db.scalar(select(models.PaymentWebhookEvent).where(models.PaymentWebhookEvent.event_key == event_key))
    if existing and existing.status == "processed": return {"status": "success"}
    event = existing or models.PaymentWebhookEvent(event_key=event_key, event_type="charge.success", status="pending")
    if not existing: db.add(event); db.flush()
    checkout = db.scalar(select(models.PaymentCheckout).where(models.PaymentCheckout.provider_reference == reference))
    if not checkout: event.status = "ignored"; db.commit(); return {"status": "ignored"}
    verified = await verify_checkout(reference)
    matches = verified_checkout_matches(checkout, verified)
    if not matches:
        event.status = "failed"
        services.audit(db, "payment.verification_failed", "payment_checkout", checkout.id, plan_request_id=checkout.plan_request_id, provider="paystack")
        db.commit()
        raise HTTPException(400, "Verified Paystack payment does not match this checkout")
    await activate_verified_checkout(db, checkout, event)
    return {"status": "success"}
