import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models, schemas, services
from app.core.database import get_db
from app.core.email import send_payment_link_email
from app.core.paystack import initialize_checkout
from app.core.security import generate_access_code, hash_access_code, hash_password, require_platform_admin

router = APIRouter(prefix="/api/v1/admin", tags=["platform administration"])


def plan_dict(item: models.Plan) -> dict:
    return {key: getattr(item, key) for key in ("id", "slug", "name", "duration_days", "max_accounts", "max_active_campaigns", "max_campaign_hours", "max_workspace_members", "monthly_ai_drafts", "max_campaign_messages", "report_retention_days", "is_free_trial", "price_minor", "currency", "show_price", "is_custom", "is_active")}


def code_dict(item: models.AccessCode) -> dict:
    return {
        "id": item.id, "code_hint": item.code_hint, "code_type": item.code_type, "plan": plan_dict(item.plan),
        "max_redemptions": item.max_redemptions, "redemption_count": item.redemption_count,
        "expires_at": item.expires_at, "revoked_at": item.revoked_at, "created_at": item.created_at,
    }


@router.get("/overview")
def overview(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return {
        "users": db.scalar(select(func.count()).select_from(models.User)),
        "workspaces": db.scalar(select(func.count()).select_from(models.Workspace)),
        "active_subscriptions": db.scalar(select(func.count()).select_from(models.Subscription).where(models.Subscription.status == models.SubscriptionStatus.active)),
        "access_codes": db.scalar(select(func.count()).select_from(models.AccessCode)),
        "email_pending": db.scalar(select(func.count()).select_from(models.EmailOutbox).where(models.EmailOutbox.status.in_(["pending", "retry", "sending"]))) or 0,
        "email_failed": db.scalar(select(func.count()).select_from(models.EmailOutbox).where(models.EmailOutbox.status == "failed")) or 0,
    }


@router.get("/plans")
def plans(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return [plan_dict(item) for item in db.scalars(select(models.Plan).order_by(models.Plan.name))]


@router.get("/email-outbox")
def email_outbox(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    items = db.scalars(select(models.EmailOutbox).order_by(models.EmailOutbox.created_at.desc()).limit(250))
    return [{"id": item.id, "recipient": item.recipient, "subject": item.subject, "status": item.status, "attempts": item.attempts, "next_attempt_at": item.next_attempt_at, "last_error": item.last_error, "created_at": item.created_at, "sent_at": item.sent_at} for item in items]


@router.post("/email-outbox/{job_id}/retry")
def retry_email(job_id: str, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    item = db.get(models.EmailOutbox, job_id)
    if not item: raise HTTPException(404, "Email job not found")
    if item.status == "sent": raise HTTPException(409, "This email was already delivered")
    item.status = "retry"; item.next_attempt_at = datetime.now(timezone.utc); item.locked_at = None; item.last_error = None
    services.audit(db, "email.retry_requested", "email_outbox", item.id, administrator_id=admin.id)
    db.commit()
    return {"id": item.id, "status": item.status}


@router.post("/plans", status_code=201)
def create_plan(data: schemas.PlanCreate, _: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    if db.scalar(select(models.Plan).where(models.Plan.slug == data.slug)):
        raise HTTPException(409, "A plan already uses this slug")
    item = models.Plan(**data.model_dump()); db.add(item); db.commit(); db.refresh(item); return plan_dict(item)


@router.patch("/plans/{plan_id}")
def update_plan(plan_id: str, data: schemas.PlanUpdate, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    item = db.get(models.Plan, plan_id)
    if not item: raise HTTPException(404, "Plan not found")
    changes = data.model_dump(exclude_unset=True)
    if "currency" in changes and changes["currency"]: changes["currency"] = changes["currency"].upper()
    for key, value in changes.items(): setattr(item, key, value)
    services.audit(db, "plan.updated", "plan", item.id, administrator_id=admin.id, fields=sorted(changes))
    db.commit(); db.refresh(item)
    return plan_dict(item)


@router.get("/access-codes")
def access_codes(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return [code_dict(item) for item in db.scalars(select(models.AccessCode).order_by(models.AccessCode.created_at.desc()))]


@router.post("/access-codes", status_code=201)
def create_access_code(data: schemas.AccessCodeCreate, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    plan = db.get(models.Plan, data.plan_id)
    if not plan or not plan.is_active: raise HTTPException(422, "Plan does not exist or is inactive")
    if data.code_type == "free_pilot" and not plan.is_free_trial:
        raise HTTPException(409, "Free Pilot codes cannot activate a paid plan")
    if data.code_type == "professional_waiver":
        if plan.slug != "professional": raise HTTPException(409, "Waiver codes are restricted to the Professional plan")
        if data.max_redemptions != 1: raise HTTPException(422, "A Professional waiver must be single-use")
        if not data.expires_at: raise HTTPException(422, "A Professional waiver must have an expiry date")
    raw = generate_access_code()
    item = models.AccessCode(code_hash=hash_access_code(raw), code_hint=f"{raw[:10]}…{raw[-4:]}", code_type=data.code_type, plan_id=plan.id, max_redemptions=data.max_redemptions, expires_at=data.expires_at, created_by=admin.id)
    db.add(item); db.flush(); services.audit(db, "access_code.created", "access_code", item.id, code_type=item.code_type, plan_id=plan.id, administrator_id=admin.id); db.commit(); db.refresh(item)
    return {**code_dict(item), "access_code": raw, "notice": "This plaintext code is shown once. Store and share it securely."}


@router.post("/access-codes/{code_id}/revoke")
def revoke_access_code(code_id: str, _: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    item = db.get(models.AccessCode, code_id)
    if not item: raise HTTPException(404, "Access code not found")
    item.revoked_at = datetime.now(timezone.utc); db.commit(); db.refresh(item); return code_dict(item)


@router.get("/workspaces")
def workspaces(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    rows = []
    for workspace in db.scalars(select(models.Workspace).order_by(models.Workspace.name)):
        member_count = db.scalar(select(func.count()).select_from(models.WorkspaceMembership).where(models.WorkspaceMembership.workspace_id == workspace.id))
        subscription = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == workspace.id).order_by(models.Subscription.ends_at.desc()).limit(1))
        rows.append({"id": workspace.id, "name": workspace.name, "members": member_count, "subscription": None if not subscription else {"status": subscription.status.value, "plan": subscription.plan.name, "ends_at": subscription.ends_at}})
    return rows


@router.get("/workspaces/{workspace_id}")
def workspace_detail(workspace_id: str, _: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    workspace = db.get(models.Workspace, workspace_id)
    if not workspace: raise HTTPException(404, "Workspace not found")
    memberships = list(db.scalars(select(models.WorkspaceMembership).where(models.WorkspaceMembership.workspace_id == workspace_id)))
    subscriptions = list(db.scalars(select(models.Subscription).where(models.Subscription.workspace_id == workspace_id).order_by(models.Subscription.starts_at.desc())))
    campaigns = list(db.scalars(select(models.Campaign).where(models.Campaign.workspace_id == workspace_id).order_by(models.Campaign.created_at.desc())))
    accounts = list(db.scalars(select(models.TelegramAccount).where(models.TelegramAccount.workspace_id == workspace_id)))
    used = db.scalar(select(func.coalesce(func.sum(models.AIUsage.message_count), 0)).where(models.AIUsage.workspace_id == workspace_id)) or 0
    return {
        "id": workspace.id, "name": workspace.name, "processed_messages": used,
        "members": [{"id": item.user_id, "email": db.get(models.User, item.user_id).email, "name": db.get(models.User, item.user_id).display_name, "role": item.role.value} for item in memberships],
        "subscriptions": [{"id": item.id, "plan": item.plan.name, "status": item.status.value, "starts_at": item.starts_at, "ends_at": item.ends_at, "source": "payment" if item.payment_checkout_id else "waiver" if item.access_code_id and not item.plan.is_free_trial else "free"} for item in subscriptions],
        "accounts": [{"id": item.id, "display_name": item.display_name, "handle": item.handle, "connection_state": item.connection_state, "status": item.status.value} for item in accounts],
        "campaigns": [{"id": item.id, "name": item.name, "state": item.state.value, "start_at_utc": item.start_at_utc, "end_at_utc": item.end_at_utc} for item in campaigns],
    }


@router.get("/payments")
def payments(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    items = db.scalars(select(models.PaymentCheckout).order_by(models.PaymentCheckout.created_at.desc()).limit(500))
    return [{"id": item.id, "reference_hint": f"…{item.provider_reference[-10:]}", "customer_email": item.customer_email, "workspace": item.plan_request.workspace.name, "plan": item.plan_request.plan.name, "amount_minor": item.amount_minor, "currency": item.currency, "status": item.status, "created_at": item.created_at, "paid_at": item.paid_at} for item in items]


@router.post("/payments/{checkout_id}/reconcile")
async def reconcile_payment(checkout_id: str, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    from app.commercial_api import activate_verified_checkout, verified_checkout_matches
    from app.core.paystack import verify_checkout
    checkout = db.get(models.PaymentCheckout, checkout_id)
    if not checkout: raise HTTPException(404, "Payment checkout not found")
    verified = await verify_checkout(checkout.provider_reference)
    if not verified_checkout_matches(checkout, verified):
        services.audit(db, "payment.manual_reconciliation_failed", "payment_checkout", checkout.id, administrator_id=admin.id)
        db.commit(); raise HTTPException(409, "Paystack details do not match this Dialogix checkout")
    subscription = await activate_verified_checkout(db, checkout)
    services.audit(db, "payment.manually_reconciled", "payment_checkout", checkout.id, administrator_id=admin.id, subscription_id=subscription.id)
    db.commit()
    return {"id": checkout.id, "status": checkout.status, "subscription_id": subscription.id, "paid_at": checkout.paid_at}


@router.get("/privacy-requests")
def privacy_requests(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    items = db.scalars(select(models.PrivacyRequest).order_by(models.PrivacyRequest.created_at.desc()).limit(250))
    return [{"id": item.id, "user_id": item.user_id, "request_type": item.request_type, "status": item.status, "created_at": item.created_at, "completed_at": item.completed_at, "note": item.note} for item in items]


@router.post("/privacy-requests/{request_id}/complete")
def complete_privacy_request(request_id: str, data: schemas.PrivacyRequestDecision, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    item = db.get(models.PrivacyRequest, request_id)
    if not item or item.status != "pending": raise HTTPException(409, "Privacy request is not pending")
    user = db.get(models.User, item.user_id)
    if not user: raise HTTPException(404, "Customer no longer exists")
    if item.request_type == "export":
        item.status = "completed"; item.completed_at = datetime.now(timezone.utc); item.decided_by = admin.id; item.note = "Customer can download the self-service export from Profile & Billing."
    else:
        active_paid = db.scalar(select(models.Subscription).join(models.WorkspaceMembership, models.WorkspaceMembership.workspace_id == models.Subscription.workspace_id).join(models.Plan, models.Plan.id == models.Subscription.plan_id).where(models.WorkspaceMembership.user_id == user.id, models.Subscription.status == models.SubscriptionStatus.active, models.Plan.is_free_trial.is_(False)))
        if active_paid: raise HTTPException(409, "End or expire active paid subscriptions before erasing this customer")
        old_email = user.email
        account_ids = list(db.scalars(select(models.TelegramAccount.id).join(models.WorkspaceMembership, models.WorkspaceMembership.workspace_id == models.TelegramAccount.workspace_id).where(models.WorkspaceMembership.user_id == user.id)))
        if account_ids:
            db.query(models.TelegramSession).filter(models.TelegramSession.account_id.in_(account_ids)).delete(synchronize_session=False)
            db.query(models.TelegramAuthorizationAttempt).filter(models.TelegramAuthorizationAttempt.account_id.in_(account_ids)).delete(synchronize_session=False)
            db.query(models.TelegramAccount).filter(models.TelegramAccount.id.in_(account_ids)).update({"telegram_user_id": None, "phone_masked": None, "connection_state": "disconnected", "display_name": "Removed participant", "handle": "@removed", "persona": ""}, synchronize_session=False)
        now = datetime.now(timezone.utc)
        db.query(models.AuthSession).filter(models.AuthSession.user_id == user.id, models.AuthSession.revoked_at.is_(None)).update({"revoked_at": now}, synchronize_session=False)
        db.query(models.EmailOutbox).filter(models.EmailOutbox.recipient == old_email).delete(synchronize_session=False)
        db.query(models.SupportTicket).filter(models.SupportTicket.email == old_email).update({"email": f"erased-{user.id}@invalid.local", "name": "Erased customer", "message": "Personal content erased at customer request."}, synchronize_session=False)
        pending_request_ids = list(db.scalars(select(models.PlanRequest.id).where(models.PlanRequest.user_id == user.id, models.PlanRequest.status.in_(["pending", "payment_pending"]))))
        if pending_request_ids:
            db.query(models.PaymentCheckout).filter(models.PaymentCheckout.plan_request_id.in_(pending_request_ids), models.PaymentCheckout.status == "initialized").update({"status": "cancelled"}, synchronize_session=False)
            db.query(models.PlanRequest).filter(models.PlanRequest.id.in_(pending_request_ids)).update({"status": "cancelled", "decided_at": now}, synchronize_session=False)
        db.query(models.PaymentCheckout).filter(models.PaymentCheckout.customer_email == old_email).update({"customer_email": f"erased-{user.id}@invalid.local"}, synchronize_session=False)
        user.email = f"erased-{user.id}@invalid.local"; user.display_name = "Erased customer"; user.password_hash = hash_password(secrets.token_urlsafe(48)); user.is_active = False
        item.status = "completed"; item.completed_at = now; item.decided_by = admin.id; item.note = "Personal identifiers and Telegram credentials erased; financial and campaign records retained for audit and configured retention."
    services.audit(db, "privacy_request.completed", "privacy_request", item.id, administrator_id=admin.id, request_type=item.request_type)
    db.commit()
    return {"id": item.id, "status": item.status, "completed_at": item.completed_at, "note": item.note}


@router.get("/users")
def users(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    rows = []
    for user in db.scalars(select(models.User).order_by(models.User.created_at.desc())):
        membership_count = db.scalar(select(func.count()).select_from(models.WorkspaceMembership).where(models.WorkspaceMembership.user_id == user.id))
        rows.append({"id": user.id, "email": user.email, "display_name": user.display_name, "is_platform_admin": user.is_platform_admin, "is_active": user.is_active, "workspace_count": membership_count, "created_at": user.created_at})
    return rows


@router.post("/users/{user_id}/{action}")
def set_user_status(user_id: str, action: str, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    if action not in {"suspend", "activate"}: raise HTTPException(404, "Unknown user action")
    user = db.get(models.User, user_id)
    if not user: raise HTTPException(404, "User not found")
    if user.id == admin.id and action == "suspend": raise HTTPException(409, "You cannot suspend your own administrator account")
    user.is_active = action == "activate"; db.commit(); db.refresh(user)
    return {"id": user.id, "is_active": user.is_active}


@router.get("/plan-requests")
def plan_requests(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return [{"id": item.id, "status": item.status, "customer": {"name": item.user.display_name, "email": item.user.email}, "workspace": {"id": item.workspace.id, "name": item.workspace.name}, "plan": plan_dict(item.plan), "created_at": item.created_at} for item in db.scalars(select(models.PlanRequest).order_by(models.PlanRequest.created_at.desc()))]


@router.post("/plan-requests/{request_id}/approve")
async def approve_plan_request(request_id: str, quote: schemas.PlanQuote, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    request = db.get(models.PlanRequest, request_id)
    if not request: raise HTTPException(404, "Plan request not found")
    if request.status != "pending": raise HTTPException(409, "Plan request has already been decided")
    request.quoted_price_minor = quote.price_minor
    request.quoted_currency = quote.currency.upper()
    checkout_data = await initialize_checkout(email=request.user.email, amount_minor=quote.price_minor, currency=quote.currency.upper(), request_id=request.id, plan_name=request.plan.name)
    reference, authorization_url = checkout_data.get("reference"), checkout_data.get("authorization_url")
    if not reference or not authorization_url: raise HTTPException(502, "Paystack returned an incomplete checkout")
    checkout = models.PaymentCheckout(plan_request_id=request.id, provider_reference=reference, amount_minor=quote.price_minor, currency=quote.currency.upper(), customer_email=request.user.email, authorization_url=authorization_url)
    db.add(checkout); db.flush()
    request.status = "payment_pending"; request.decided_at = datetime.now(timezone.utc)
    services.audit(db, "payment.checkout_created", "payment_checkout", checkout.id, plan_request_id=request.id, workspace_id=request.workspace_id, amount_minor=quote.price_minor, currency=quote.currency.upper(), administrator_id=admin.id)
    db.commit()
    await send_payment_link_email(db, request.user, request.plan, authorization_url)
    checkout.payment_link_email_sent_at = datetime.now(timezone.utc); db.commit()
    return {"id": request.id, "status": request.status, "payment_link_queued": True}


@router.post("/plan-requests/{request_id}/resend-payment-link")
async def resend_payment_link(request_id: str, admin: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    request = db.get(models.PlanRequest, request_id)
    if not request or request.status != "payment_pending":
        raise HTTPException(409, "This plan request has no pending payment")
    checkout = db.scalar(select(models.PaymentCheckout).where(models.PaymentCheckout.plan_request_id == request.id))
    if not checkout or checkout.status != "initialized":
        raise HTTPException(409, "This checkout is not awaiting payment")
    await send_payment_link_email(db, request.user, request.plan, checkout.authorization_url)
    checkout.payment_link_email_sent_at = datetime.now(timezone.utc)
    services.audit(db, "payment.link_resent", "payment_checkout", checkout.id, plan_request_id=request.id, administrator_id=admin.id)
    db.commit()
    return {"id": request.id, "status": request.status, "payment_link_queued": True}


@router.post("/plan-requests/{request_id}/reject")
def reject_plan_request(request_id: str, _: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    request = db.get(models.PlanRequest, request_id)
    if not request: raise HTTPException(404, "Plan request not found")
    if request.status != "pending": raise HTTPException(409, "Plan request has already been decided")
    request.status = "rejected"; request.decided_at = datetime.now(timezone.utc); db.commit()
    return {"id": request.id, "status": request.status}

