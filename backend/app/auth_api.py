import hmac
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas, services
from app.core.config import settings
from app.core.database import get_db
from app.core.email import code_hash, issue_admin_login_otp, issue_password_reset, issue_verification
from app.core.security import create_access_token, get_current_user, hash_access_code, hash_password, hash_session_secret, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


def set_session_cookies(response: Response, token: str, csrf: str) -> None:
    common = {"secure": settings.session_cookie_secure, "samesite": "lax", "path": "/", "max_age": settings.access_token_minutes * 60}
    response.set_cookie("dialogix_session", token, httponly=True, **common)
    response.set_cookie("dialogix_csrf", csrf, httponly=False, **common)


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie("dialogix_session", path="/")
    response.delete_cookie("dialogix_csrf", path="/")


def subscription_dict(item: models.Subscription | None) -> dict | None:
    if not item:
        return None
    return {
        "id": item.id, "status": item.status.value, "starts_at": item.starts_at,
        "ends_at": item.ends_at, "plan": {
            "id": item.plan.id, "slug": item.plan.slug, "name": item.plan.name,
            "duration_days": item.plan.duration_days, "max_accounts": item.plan.max_accounts,
            "max_active_campaigns": item.plan.max_active_campaigns,
            "max_campaign_hours": item.plan.max_campaign_hours,
            "max_workspace_members": item.plan.max_workspace_members,
            "monthly_ai_drafts": item.plan.monthly_ai_drafts,
            "max_campaign_messages": item.plan.max_campaign_messages,
            "report_retention_days": item.plan.report_retention_days,
            "is_free_trial": item.plan.is_free_trial,
        },
    }


def redeem_code(db: Session, workspace_id: str, user_id: str, raw_code: str) -> models.Subscription:
    now = datetime.now(timezone.utc)
    code = db.scalar(select(models.AccessCode).where(models.AccessCode.code_hash == hash_access_code(raw_code)))
    if not code or code.revoked_at or code.redemption_count >= code.max_redemptions:
        raise HTTPException(422, "Access code is invalid, revoked, or fully redeemed")
    if code.expires_at:
        expires = code.expires_at if code.expires_at.tzinfo else code.expires_at.replace(tzinfo=timezone.utc)
        if expires <= now:
            raise HTTPException(422, "Access code has expired")
    if code.code_type == "professional_waiver":
        if code.plan.slug != "professional" or code.max_redemptions != 1:
            raise HTTPException(422, "Waiver code configuration is invalid")
    elif not code.plan.is_free_trial:
        checkout = db.get(models.PaymentCheckout, code.payment_checkout_id) if code.payment_checkout_id else None
        if not checkout or checkout.status != "paid": raise HTTPException(402, "Paid access requires a confirmed Paystack payment")
    else:
        prior_trial = db.scalar(select(models.Subscription).join(models.Plan, models.Subscription.plan_id == models.Plan.id).join(models.WorkspaceMembership, models.WorkspaceMembership.workspace_id == models.Subscription.workspace_id).where(models.WorkspaceMembership.user_id == user_id, models.Plan.is_free_trial.is_(True)))
        if prior_trial: raise HTTPException(409, "This account has already used its one-time Free Pilot")
    current = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == workspace_id, models.Subscription.status == models.SubscriptionStatus.active).order_by(models.Subscription.ends_at.desc()))
    if current:
        if code.plan.is_free_trial and not current.plan.is_free_trial:
            raise HTTPException(409, "A Free Pilot cannot replace an active paid plan")
        current.status = models.SubscriptionStatus.expired
    subscription = models.Subscription(workspace_id=workspace_id, plan_id=code.plan_id, access_code_id=code.id, starts_at=now, ends_at=now + timedelta(days=code.plan.duration_days))
    code.redemption_count += 1
    db.add(subscription)
    return subscription


def user_payload(db: Session, user: models.User) -> dict:
    memberships = list(db.scalars(select(models.WorkspaceMembership).where(models.WorkspaceMembership.user_id == user.id)))
    workspaces = []
    now = datetime.now(timezone.utc)
    for membership in memberships:
        subscription = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == membership.workspace_id).order_by(models.Subscription.ends_at.desc()).limit(1))
        workspaces.append({"id": membership.workspace.id, "name": membership.workspace.name, "role": membership.role.value, "subscription": subscription_dict(subscription)})
    def workspace_priority(item: dict) -> tuple[int, datetime]:
        subscription = item["subscription"]
        if not subscription:
            return (0, datetime.min.replace(tzinfo=timezone.utc))
        ends_at = subscription["ends_at"]
        if ends_at.tzinfo is None:
            ends_at = ends_at.replace(tzinfo=timezone.utc)
        is_active = subscription["status"] == models.SubscriptionStatus.active.value and ends_at > now
        return (1 if is_active else 0, ends_at)
    workspaces.sort(key=workspace_priority, reverse=True)
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "is_platform_admin": user.is_platform_admin, "workspaces": workspaces}


@router.post("/login")
async def login(data: schemas.LoginInput, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == data.email.strip().lower()))
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    if not user.email_verified_at:
        raise HTTPException(403, "Verify your email before signing in")
    if user.is_platform_admin:
        challenge_id = await issue_admin_login_otp(db, user); db.commit()
        return {"admin_otp_required": True, "challenge_id": challenge_id, "email_hint": f"{user.email[:2]}***@{user.email.split('@')[-1]}"}
    token, csrf, _ = create_access_token(db, user); db.commit(); set_session_cookies(response, token, csrf)
    return {"access_token": token, "token_type": "session", "user": user_payload(db, user)}


@router.post("/admin-otp/verify")
def verify_admin_otp(data: schemas.AdminOtpInput, response: Response, db: Session = Depends(get_db)):
    challenge = db.get(models.AdminLoginChallenge, data.challenge_id)
    now = datetime.now(timezone.utc)
    if not challenge or challenge.consumed_at or challenge.attempts >= 5: raise HTTPException(422, "Admin login code is invalid or expired")
    expires = challenge.expires_at if challenge.expires_at.tzinfo else challenge.expires_at.replace(tzinfo=timezone.utc)
    if expires <= now: raise HTTPException(422, "Admin login code is invalid or expired")
    user = db.get(models.User, challenge.user_id)
    if not user or not user.is_platform_admin or not hmac.compare_digest(challenge.code_hash, code_hash(user.id, data.code)):
        challenge.attempts += 1; db.commit(); raise HTTPException(422, "Admin login code is invalid or expired")
    challenge.consumed_at = now; db.commit()
    token, csrf, _ = create_access_token(db, user); db.commit(); set_session_cookies(response, token, csrf)
    return {"access_token": token, "token_type": "session", "user": user_payload(db, user)}


@router.post("/admin-otp/resend", status_code=202)
async def resend_admin_otp(data: schemas.AdminOtpResendInput, db: Session = Depends(get_db)):
    challenge = db.get(models.AdminLoginChallenge, data.challenge_id)
    now = datetime.now(timezone.utc)
    if not challenge or challenge.consumed_at:
        raise HTTPException(422, "Start a new admin sign-in to request another code")
    expires = challenge.expires_at if challenge.expires_at.tzinfo else challenge.expires_at.replace(tzinfo=timezone.utc)
    created_at = expires - timedelta(minutes=settings.admin_otp_minutes)
    if created_at > now - timedelta(seconds=60):
        raise HTTPException(429, "Please wait 60 seconds before requesting another code")
    user = db.get(models.User, challenge.user_id)
    if not user or not user.is_platform_admin:
        raise HTTPException(422, "Start a new admin sign-in to request another code")
    challenge_id = await issue_admin_login_otp(db, user)
    db.commit()
    return {"status": "accepted", "challenge_id": challenge_id, "email_hint": f"{user.email[:2]}***@{user.email.split('@')[-1]}"}


@router.post("/signup", status_code=202)
async def signup(data: schemas.SignupInput, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    if db.scalar(select(models.User).where(models.User.email == email)):
        raise HTTPException(409, "An account already exists for this email")
    user = models.User(email=email, display_name=data.display_name.strip(), password_hash=hash_password(data.password))
    db.add(user); db.flush(); await issue_verification(db, user); db.commit()
    return {"status": "verification_required", "email": email, "expires_in_minutes": settings.verification_code_minutes}


@router.post("/verify-email")
def verify_email(data: schemas.VerifyEmailInput, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == data.email.strip().lower()))
    if not user: raise HTTPException(422, "Verification code is invalid or expired")
    now = datetime.now(timezone.utc)
    record = db.scalar(select(models.EmailVerification).where(models.EmailVerification.user_id == user.id, models.EmailVerification.consumed_at.is_(None)).order_by(models.EmailVerification.last_sent_at.desc()).limit(1))
    if not record: raise HTTPException(422, "Verification code is invalid or expired")
    expires = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    if expires <= now or record.attempts >= 5: raise HTTPException(422, "Verification code is invalid or expired")
    if not hmac.compare_digest(record.code_hash, code_hash(user.id, data.code)):
        record.attempts += 1; db.commit(); raise HTTPException(422, "Verification code is invalid or expired")
    record.consumed_at = now; user.email_verified_at = now; db.commit()
    return {"status": "verified"}


@router.post("/resend-verification", status_code=202)
async def resend_verification(data: schemas.ResendVerificationInput, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == data.email.strip().lower()))
    if user and not user.email_verified_at:
        await issue_verification(db, user); db.commit()
    return {"status": "accepted"}


@router.post("/password-reset/request", status_code=202)
async def request_password_reset(data: schemas.PasswordResetRequestInput, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == data.email.strip().lower()))
    if user and user.is_active:
        await issue_password_reset(db, user)
        db.commit()
    return {"status": "accepted"}


@router.post("/password-reset/confirm")
def confirm_password_reset(data: schemas.PasswordResetConfirmInput, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == data.email.strip().lower()))
    if not user:
        raise HTTPException(422, "Password reset code is invalid or expired")
    now = datetime.now(timezone.utc)
    record = db.scalar(select(models.PasswordReset).where(models.PasswordReset.user_id == user.id, models.PasswordReset.consumed_at.is_(None)).order_by(models.PasswordReset.last_sent_at.desc()).limit(1))
    if not record:
        raise HTTPException(422, "Password reset code is invalid or expired")
    expires = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    if expires <= now or record.attempts >= 5:
        raise HTTPException(422, "Password reset code is invalid or expired")
    if not hmac.compare_digest(record.code_hash, code_hash(user.id, data.code)):
        record.attempts += 1; db.commit(); raise HTTPException(422, "Password reset code is invalid or expired")
    record.consumed_at = now
    user.password_hash = hash_password(data.new_password)
    db.commit()
    return {"status": "password_reset"}


@router.post("/register", status_code=201)
def register(data: schemas.RegisterInput, db: Session = Depends(get_db)):
    raise HTTPException(410, "Use /auth/signup, verify the email, then request and redeem a plan")


@router.get("/me")
def me(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_payload(db, user)


@router.patch("/me")
def update_profile(data: schemas.ProfileUpdate, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.display_name = data.display_name.strip(); db.commit(); db.refresh(user)
    return user_payload(db, user)


@router.post("/change-password", status_code=204)
def change_password(data: schemas.PasswordChange, dialogix_session: str | None = Cookie(default=None), user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash): raise HTTPException(422, "Current password is incorrect")
    if data.current_password == data.new_password: raise HTTPException(422, "Choose a different new password")
    user.password_hash = hash_password(data.new_password)
    current_hash = hash_session_secret(dialogix_session) if dialogix_session else None
    now = datetime.now(timezone.utc)
    for session in db.scalars(select(models.AuthSession).where(models.AuthSession.user_id == user.id, models.AuthSession.revoked_at.is_(None))):
        if session.token_hash != current_hash: session.revoked_at = now
    db.commit()


@router.post("/logout", status_code=204)
def logout(response: Response, dialogix_session: str | None = Cookie(default=None), user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if dialogix_session:
        session = db.scalar(select(models.AuthSession).where(models.AuthSession.token_hash == hash_session_secret(dialogix_session), models.AuthSession.user_id == user.id))
        if session: session.revoked_at = datetime.now(timezone.utc); db.commit()
    clear_session_cookies(response)


@router.post("/logout-all", status_code=204)
def logout_all(response: Response, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    for session in db.scalars(select(models.AuthSession).where(models.AuthSession.user_id == user.id, models.AuthSession.revoked_at.is_(None))): session.revoked_at = now
    db.commit(); clear_session_cookies(response)


@router.get("/data-export")
def data_export(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = list(db.scalars(select(models.WorkspaceMembership).where(models.WorkspaceMembership.user_id == user.id)))
    workspaces = []
    for membership in memberships:
        workspace = membership.workspace
        subscriptions = list(db.scalars(select(models.Subscription).where(models.Subscription.workspace_id == workspace.id)))
        accounts = list(db.scalars(select(models.TelegramAccount).where(models.TelegramAccount.workspace_id == workspace.id)))
        campaigns = list(db.scalars(select(models.Campaign).where(models.Campaign.workspace_id == workspace.id)))
        workspaces.append({
            "id": workspace.id,
            "name": workspace.name,
            "role": membership.role.value,
            "subscriptions": [{"plan": item.plan.name, "status": item.status.value, "starts_at": item.starts_at, "ends_at": item.ends_at} for item in subscriptions],
            "telegram_accounts": [{"display_name": item.display_name, "handle": item.handle, "phone_masked": item.phone_masked, "connection_state": item.connection_state, "created_at": item.created_at} for item in accounts],
            "campaigns": [{"id": item.id, "name": item.name, "state": item.state.value, "start_at_utc": item.start_at_utc, "end_at_utc": item.end_at_utc, "target_min": item.target_min, "target_max": item.target_max} for item in campaigns],
        })
    return {"exported_at": datetime.now(timezone.utc), "product": "Dialogix", "customer": {"id": user.id, "email": user.email, "display_name": user.display_name, "created_at": user.created_at}, "workspaces": workspaces}


@router.post("/privacy-requests", status_code=201)
def create_privacy_request(data: schemas.PrivacyRequestCreate, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if data.confirmation.strip().lower() != user.email.lower():
        raise HTTPException(422, "Enter your verified email address to confirm this request")
    existing = db.scalar(select(models.PrivacyRequest).where(models.PrivacyRequest.user_id == user.id, models.PrivacyRequest.request_type == data.request_type, models.PrivacyRequest.status == "pending"))
    if existing: raise HTTPException(409, "A matching privacy request is already pending")
    item = models.PrivacyRequest(user_id=user.id, request_type=data.request_type)
    db.add(item); db.commit(); db.refresh(item)
    return {"id": item.id, "request_type": item.request_type, "status": item.status, "created_at": item.created_at}


@router.get("/privacy-requests")
def privacy_requests(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [{"id": item.id, "request_type": item.request_type, "status": item.status, "created_at": item.created_at, "completed_at": item.completed_at, "note": item.note} for item in db.scalars(select(models.PrivacyRequest).where(models.PrivacyRequest.user_id == user.id).order_by(models.PrivacyRequest.created_at.desc()))]


@router.post("/workspaces/{workspace_id}/redeem")
def redeem(workspace_id: str, data: schemas.RedeemInput, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    membership = db.scalar(select(models.WorkspaceMembership).where(models.WorkspaceMembership.workspace_id == workspace_id, models.WorkspaceMembership.user_id == user.id))
    if not membership or membership.role not in {models.MembershipRole.owner, models.MembershipRole.admin}:
        raise HTTPException(403, "Workspace owner or administrator access required")
    subscription = redeem_code(db, workspace_id, user.id, data.access_code); db.flush()
    access_code = db.get(models.AccessCode, subscription.access_code_id)
    if access_code and access_code.code_type == "professional_waiver":
        request = db.scalar(select(models.PlanRequest).where(models.PlanRequest.workspace_id == workspace_id, models.PlanRequest.plan_id == subscription.plan_id, models.PlanRequest.status == "pending").order_by(models.PlanRequest.created_at.desc()).limit(1))
        if request:
            request.status = "waived"; request.access_code_id = access_code.id; request.decided_at = datetime.now(timezone.utc)
    services.audit(db, "access_code.redeemed", "subscription", subscription.id, workspace_id=workspace_id, user_id=user.id, plan_id=subscription.plan_id, access_code_id=subscription.access_code_id)
    db.commit(); db.refresh(subscription)
    return subscription_dict(subscription)
