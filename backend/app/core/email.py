import hashlib
import hmac
import html
import secrets
from datetime import datetime, timedelta, timezone

import resend
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.core.config import settings


def code_hash(user_id: str, code: str) -> str:
    return hmac.new(settings.auth_secret.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


async def deliver_email(to: str, subject: str, body: str) -> None:
    if not settings.resend_api_key:
        raise HTTPException(503, "Resend email delivery is not configured")
    resend.api_key = settings.resend_api_key
    try:
        await resend.Emails.send_async({"from": settings.resend_from_email, "to": [to], "subject": subject, "html": body})
    except Exception as exc:
        raise HTTPException(502, "Verification email could not be delivered") from exc


# Compatibility seam for existing test/integration monkeypatches. New application
# flows enqueue mail and the worker calls deliver_email.
send_email = deliver_email


def queue_email(db: Session, to: str, subject: str, body: str) -> models.EmailOutbox:
    item = models.EmailOutbox(recipient=to.strip().lower(), subject=subject, html_body=body)
    db.add(item)
    return item


async def issue_verification(db: Session, user: models.User) -> None:
    now = datetime.now(timezone.utc)
    recent = db.scalar(select(models.EmailVerification).where(models.EmailVerification.user_id == user.id).order_by(models.EmailVerification.last_sent_at.desc()).limit(1))
    if recent:
        sent = recent.last_sent_at if recent.last_sent_at.tzinfo else recent.last_sent_at.replace(tzinfo=timezone.utc)
        if sent > now - timedelta(seconds=60):
            raise HTTPException(429, "Please wait 60 seconds before requesting another code")
    for item in db.scalars(select(models.EmailVerification).where(models.EmailVerification.user_id == user.id, models.EmailVerification.consumed_at.is_(None))):
        item.consumed_at = now
    code = f"{secrets.randbelow(1_000_000):06d}"
    record = models.EmailVerification(user_id=user.id, code_hash=code_hash(user.id, code), expires_at=now + timedelta(minutes=settings.verification_code_minutes), last_sent_at=now)
    db.add(record)
    safe_name = html.escape(user.display_name)
    queue_email(db, user.email, "Your Dialogix verification code", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>Verify your Dialogix account</h2><p>Hello {safe_name},</p><p>Your verification code is:</p><p style='font-size:32px;font-weight:700;letter-spacing:8px;color:#d51e35'>{code}</p><p>This code expires in {settings.verification_code_minutes} minutes. If you did not create this account, ignore this email.</p><p>Datawizable · Intelligent Conversation Orchestration</p></div>")


async def issue_password_reset(db: Session, user: models.User) -> None:
    now = datetime.now(timezone.utc)
    recent = db.scalar(select(models.PasswordReset).where(models.PasswordReset.user_id == user.id).order_by(models.PasswordReset.last_sent_at.desc()).limit(1))
    if recent:
        sent = recent.last_sent_at if recent.last_sent_at.tzinfo else recent.last_sent_at.replace(tzinfo=timezone.utc)
        if sent > now - timedelta(seconds=60):
            raise HTTPException(429, "Please wait 60 seconds before requesting another code")
    for item in db.scalars(select(models.PasswordReset).where(models.PasswordReset.user_id == user.id, models.PasswordReset.consumed_at.is_(None))):
        item.consumed_at = now
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(models.PasswordReset(user_id=user.id, code_hash=code_hash(user.id, code), expires_at=now + timedelta(minutes=settings.verification_code_minutes), last_sent_at=now))
    safe_name = html.escape(user.display_name)
    queue_email(db, user.email, "Reset your Dialogix password", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>Reset your Dialogix password</h2><p>Hello {safe_name},</p><p>Your password reset code is:</p><p style='font-size:32px;font-weight:700;letter-spacing:8px;color:#d51e35'>{code}</p><p>This code expires in {settings.verification_code_minutes} minutes. If you did not request a reset, ignore this email; your password remains unchanged.</p><p>Datawizable · Intelligent Conversation Orchestration</p></div>")


async def send_access_code_email(db: Session, user: models.User, plan: models.Plan, workspace: models.Workspace, access_code: str) -> None:
    queue_email(db, user.email, f"Your Dialogix {plan.name} access code", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>Your plan request was approved</h2><p>Your {html.escape(plan.name)} plan for {html.escape(workspace.name)} is ready.</p><p>Access code:</p><p style='font-size:22px;font-weight:700;color:#d51e35'>{html.escape(access_code)}</p><p>Sign in to Dialogix and redeem this code in your workspace. Do not share it publicly.</p></div>")


async def send_paid_plan_activated_email(db: Session, user: models.User, plan: models.Plan, workspace: models.Workspace) -> None:
    queue_email(db, user.email, f"Dialogix {plan.name} activated", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>Your payment is confirmed</h2><p>Your <strong>{html.escape(plan.name)}</strong> plan for <strong>{html.escape(workspace.name)}</strong> is now active.</p><p>Sign in to Dialogix to view your plan, usage and workspace.</p><p>Datawizable · Intelligent Conversation Orchestration</p></div>")


async def send_plan_request_notice(db: Session, user: models.User, plan: models.Plan, workspace: models.Workspace) -> None:
    if not settings.admin_notification_email:
        return
    queue_email(db, settings.admin_notification_email, "New Dialogix plan request", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>New customer plan request</h2><p><strong>{html.escape(user.display_name)}</strong> ({html.escape(user.email)}) requested <strong>{html.escape(plan.name)}</strong> for {html.escape(workspace.name)}.</p><p>Sign in to the Dialogix Platform Admin portal to review and create the payment link.</p></div>")


async def send_support_ticket_notice(db: Session, ticket: models.SupportTicket) -> None:
    if not settings.admin_notification_email:
        raise HTTPException(503, "Support email delivery is not configured")
    queue_email(db, settings.admin_notification_email, f"Dialogix support: {ticket.subject}", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>New Dialogix support request</h2><p><strong>{html.escape(ticket.name)}</strong> ({html.escape(ticket.email)})</p><p>Category: {html.escape(ticket.category.title())}</p><h3>{html.escape(ticket.subject)}</h3><p style='white-space:pre-wrap'>{html.escape(ticket.message)}</p><p>Page: {html.escape(ticket.page_url or 'Not supplied')}</p><p>Ticket: {html.escape(ticket.id)}</p></div>")


async def send_payment_link_email(db: Session, user: models.User, plan: models.Plan, authorization_url: str) -> None:
    queue_email(db, user.email, f"Complete payment for Dialogix {plan.name}", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>Your secure payment link is ready</h2><p>Your request for {html.escape(plan.name)} has been reviewed.</p><p><a style='display:inline-block;background:#d51e35;color:white;padding:12px 20px;text-decoration:none;border-radius:8px' href='{html.escape(authorization_url)}'>Pay securely with Paystack</a></p><p>Dialogix will activate the plan only after independently confirming the payment reference, amount, currency and customer email with Paystack.</p></div>")


async def issue_admin_login_otp(db: Session, user: models.User) -> str:
    now = datetime.now(timezone.utc)
    for item in db.scalars(select(models.AdminLoginChallenge).where(models.AdminLoginChallenge.user_id == user.id, models.AdminLoginChallenge.consumed_at.is_(None))):
        item.consumed_at = now
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge = models.AdminLoginChallenge(user_id=user.id, code_hash=code_hash(user.id, code), expires_at=now + timedelta(minutes=settings.admin_otp_minutes))
    db.add(challenge); db.flush()
    queue_email(db, user.email, "Your Dialogix admin login code", f"<div style='font-family:Arial,sans-serif;color:#0b1d3d'><h2>Complete your admin sign-in</h2><p>Your one-time code is:</p><p style='font-size:32px;font-weight:700;letter-spacing:8px;color:#d51e35'>{code}</p><p>It expires in {settings.admin_otp_minutes} minutes.</p></div>")
    return challenge.id
