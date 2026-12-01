import asyncio
import base64
import json
import secrets
from io import BytesIO
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
import qrcode
from qrcode.image.svg import SvgPathImage
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from telethon import TelegramClient, errors, functions
from telethon.sessions import StringSession
from telethon.tl.types import auth

from app import models, schemas, services
from app.core.config import settings
from app.core.database import get_db
from app.core.entitlements import enforce_ai_draft_limit, require_workspace_entitlement
from app.core.security import WorkspaceContext, enforce_workspace_role, get_current_user, get_workspace_context
from app.intelligence.openai_provider import generate_context_reply

router = APIRouter(prefix="/api/v1/telegram", tags=["restricted Telegram pilot"], dependencies=[Depends(get_current_user), Depends(require_workspace_entitlement), Depends(enforce_workspace_role)])


def require_pilot() -> None:
    if not settings.telegram_enabled:
        raise HTTPException(503, "The restricted Telegram pilot is disabled")
    if not settings.telegram_api_id or not settings.telegram_api_hash or not settings.telegram_session_key:
        raise HTTPException(503, "Telegram pilot credentials or session encryption key are not configured")


def cipher() -> Fernet:
    try:
        return Fernet(settings.telegram_session_key.encode())
    except (ValueError, AttributeError) as exc:
        raise HTTPException(503, "Telegram session encryption key is invalid") from exc


def mask_phone(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    return f"+***{digits[-4:]}" if len(digits) >= 4 else "+***"


def account_for_workspace(db: Session, account_id: str, workspace_id: str) -> models.TelegramAccount:
    account = db.get(models.TelegramAccount, account_id)
    if not account or account.workspace_id != workspace_id or account.status == models.AccountStatus.removed:
        raise HTTPException(404, "Account not found")
    return account


def encrypted_session(db: Session, account_id: str) -> str:
    record = db.scalar(select(models.TelegramSession).where(models.TelegramSession.account_id == account_id))
    if not record:
        raise HTTPException(409, "Account is not connected")
    try:
        return cipher().decrypt(record.encrypted_blob.encode()).decode()
    except InvalidToken as exc:
        raise HTTPException(503, "Stored Telegram session cannot be decrypted") from exc


def telegram_client(session: str = "") -> TelegramClient:
    try:
        api_id = int(settings.telegram_api_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(503, "Telegram API ID is invalid") from exc
    return TelegramClient(StringSession(session), api_id, settings.telegram_api_hash)


def code_type_delivery(code_type) -> tuple[str, str]:
    kind = type(code_type).__name__ if code_type else ""
    if kind in {"SentCodeTypeApp", "CodeTypeApp"}:
        return "telegram_app", "Open the official Telegram service chat inside the Telegram app on a device where this account is already signed in."
    if kind in {"SentCodeTypeSms", "SentCodeTypeFirebaseSms", "SentCodeTypeFragmentSms", "SentCodeTypeSmsPhrase", "SentCodeTypeSmsWord", "CodeTypeSms", "CodeTypeFragmentSms"}:
        return "sms", "Telegram selected SMS delivery. Check the phone number's text messages."
    if kind in {"SentCodeTypeCall", "SentCodeTypeFlashCall", "SentCodeTypeMissedCall", "CodeTypeCall", "CodeTypeFlashCall", "CodeTypeMissedCall"}:
        return "phone_call", "Telegram selected phone-call verification. Follow the incoming-call instructions."
    if kind == "SentCodeTypeEmailCode":
        return "email", "Telegram selected email delivery. Check the email address configured for this Telegram account."
    if kind == "SentCodeTypeSetUpEmailRequired":
        return "email_setup", "Telegram requires recovery-email setup before it can deliver a login code. Open Telegram and complete the requested email setup."
    return "telegram", "Check Telegram on a device where this account is already signed in."


def code_delivery(sent) -> tuple[str, str]:
    return code_type_delivery(getattr(sent, "type", None))


def next_delivery(sent) -> tuple[str | None, str | None]:
    next_type = getattr(sent, "next_type", None)
    if not next_type:
        return None, None
    method, hint = code_type_delivery(next_type)
    return method, hint


@router.post("/connect/start")
async def connect_start(data: schemas.TelegramConnectStart, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot()
    account = account_for_workspace(db, data.account_id, ctx.workspace.id)
    if account.is_simulated:
        raise HTTPException(409, "Create a real account profile before starting Telegram authorization")
    connected_count = db.scalar(select(func.count()).select_from(models.TelegramAccount).where(models.TelegramAccount.workspace_id == ctx.workspace.id, models.TelegramAccount.is_simulated.is_(False), models.TelegramAccount.connection_state == "connected", models.TelegramAccount.id != account.id)) or 0
    if connected_count >= 10:
        raise HTTPException(409, "A workspace can connect at most 10 verified Telegram accounts")
    client = telegram_client()
    try:
        await client.connect()
        sent = await client.send_code_request(data.phone_number)
        phone_code_hash = getattr(sent, "phone_code_hash", None)
        if not phone_code_hash:
            raise HTTPException(502, "Telegram did not create a usable authorization code. Open Telegram, confirm the account is active, and retry.")
        delivery_method, delivery_hint = code_delivery(sent)
        next_delivery_method, next_delivery_hint = next_delivery(sent)
        resend_wait = max(0, int(getattr(sent, "timeout", None) or 60))
        resend_available_at = datetime.now(timezone.utc) + timedelta(seconds=resend_wait)
        connection_id = secrets.token_urlsafe(24)
        payload = json.dumps({"phone": data.phone_number, "phone_code_hash": phone_code_hash, "session": client.session.save(), "resend_available_at": resend_available_at.isoformat(), "resend_count": 0})
        db.add(models.TelegramAuthorizationAttempt(id=connection_id, account_id=account.id, workspace_id=ctx.workspace.id, encrypted_payload=cipher().encrypt(payload.encode()).decode(), expires_at=datetime.now(timezone.utc) + timedelta(minutes=10)))
        account.connection_state = "awaiting_code"; account.phone_masked = mask_phone(data.phone_number)
        services.audit(db, "telegram.authorization_started", "account", account.id, simulated=False)
        db.commit()
        return {"connection_id": connection_id, "phone_masked": account.phone_masked, "expires_in_seconds": 600, "delivery_method": delivery_method, "delivery_hint": delivery_hint, "next_delivery_method": next_delivery_method, "next_delivery_hint": next_delivery_hint, "resend_available_in_seconds": resend_wait}
    except errors.PhoneNumberInvalidError as exc:
        raise HTTPException(422, "Telegram rejected this phone number. Enter it in full international format, for example +234…") from exc
    except errors.PhoneNumberBannedError as exc:
        raise HTTPException(403, "Telegram reports that this phone number is banned. Resolve the account status with Telegram before connecting it.") from exc
    except errors.PhoneNumberFloodError as exc:
        raise HTTPException(429, "Telegram has temporarily limited login attempts for this phone number. Wait before trying again.") from exc
    except errors.ApiIdInvalidError as exc:
        raise HTTPException(503, "Dialogix Telegram application credentials were rejected. Contact the platform administrator.") from exc
    except errors.AuthRestartError as exc:
        raise HTTPException(409, "Telegram restarted this authorization attempt. Wait a moment and request a new code.") from exc
    except errors.FloodWaitError as exc:
        raise HTTPException(429, f"Telegram requires waiting {exc.seconds} seconds before another authorization attempt") from exc
    except errors.RPCError as exc:
        raise HTTPException(502, "Telegram could not start authorization. Confirm the number and retry shortly.") from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(502, "Telegram is temporarily unreachable from Dialogix. Retry shortly.") from exc
    finally:
        await client.disconnect()


@router.post("/connect/resend")
async def connect_resend(data: schemas.TelegramConnectResend, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot()
    attempt = db.get(models.TelegramAuthorizationAttempt, data.connection_id)
    now = datetime.now(timezone.utc)
    if not attempt or attempt.workspace_id != ctx.workspace.id or attempt.consumed_at or aware(attempt.expires_at) <= now:
        raise HTTPException(410, "Authorization attempt expired; start again")
    try:
        pending = json.loads(cipher().decrypt(attempt.encrypted_payload.encode()).decode())
        available_at = datetime.fromisoformat(pending["resend_available_at"])
        available_at = aware(available_at)
    except (InvalidToken, json.JSONDecodeError, KeyError, ValueError) as exc:
        raise HTTPException(410, "This authorization attempt cannot be resent; start again") from exc
    if available_at > now:
        wait = max(1, int((available_at - now).total_seconds()) + 1)
        raise HTTPException(429, f"Telegram allows another delivery method in {wait} seconds")
    if int(pending.get("resend_count", 0)) >= 2:
        raise HTTPException(429, "Telegram fallback has already been requested twice. Wait before starting a new authorization.")
    account = account_for_workspace(db, attempt.account_id, ctx.workspace.id)
    client = telegram_client(pending["session"])
    try:
        await client.connect()
        sent = await client(functions.auth.ResendCodeRequest(pending["phone"], pending["phone_code_hash"]))
        phone_code_hash = getattr(sent, "phone_code_hash", None)
        if not phone_code_hash:
            raise HTTPException(502, "Telegram did not provide another usable delivery method")
        delivery_method, delivery_hint = code_delivery(sent)
        next_delivery_method, next_delivery_hint = next_delivery(sent)
        resend_wait = max(0, int(getattr(sent, "timeout", None) or 60))
        pending.update({"phone_code_hash": phone_code_hash, "session": client.session.save(), "resend_available_at": (now + timedelta(seconds=resend_wait)).isoformat(), "resend_count": int(pending.get("resend_count", 0)) + 1})
        attempt.encrypted_payload = cipher().encrypt(json.dumps(pending).encode()).decode()
        attempt.expires_at = now + timedelta(minutes=10)
        services.audit(db, "telegram.authorization_delivery_retried", "account", account.id, delivery_method=delivery_method, resend_count=pending["resend_count"])
        db.commit()
        return {"connection_id": attempt.id, "phone_masked": account.phone_masked, "expires_in_seconds": 600, "delivery_method": delivery_method, "delivery_hint": delivery_hint, "next_delivery_method": next_delivery_method, "next_delivery_hint": next_delivery_hint, "resend_available_in_seconds": resend_wait}
    except errors.SendCodeUnavailableError as exc:
        raise HTTPException(409, "Telegram has no additional delivery method available for this attempt") from exc
    except errors.PhoneCodeExpiredError as exc:
        raise HTTPException(410, "Telegram authorization expired; start again after the cooldown") from exc
    except errors.FloodWaitError as exc:
        raise HTTPException(429, f"Telegram requires waiting {exc.seconds} seconds before another delivery attempt") from exc
    except errors.RPCError as exc:
        raise HTTPException(502, "Telegram could not provide another delivery method. Retry after the cooldown.") from exc
    finally:
        await client.disconnect()


@router.post("/connect/verify")
async def connect_verify(data: schemas.TelegramConnectVerify, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot()
    attempt = db.get(models.TelegramAuthorizationAttempt, data.connection_id)
    if not attempt or attempt.workspace_id != ctx.workspace.id or attempt.consumed_at or aware(attempt.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(410, "Authorization attempt expired; start again")
    try:
        pending = json.loads(cipher().decrypt(attempt.encrypted_payload.encode()).decode())
    except (InvalidToken, json.JSONDecodeError) as exc:
        raise HTTPException(410, "Authorization attempt is no longer valid; start again") from exc
    account = account_for_workspace(db, attempt.account_id, ctx.workspace.id)
    client = telegram_client(pending["session"])
    try:
        await client.connect()
        if attempt.password_needed:
            if not data.password:
                raise HTTPException(409, "Two-step verification password is required")
            await client.sign_in(password=data.password)
        else:
            try:
                await client.sign_in(phone=pending["phone"], code=data.code, phone_code_hash=pending["phone_code_hash"])
            except errors.SessionPasswordNeededError:
                pending["session"] = client.session.save()
                attempt.encrypted_payload = cipher().encrypt(json.dumps(pending).encode()).decode()
                attempt.password_needed = True
                db.commit()
                if not data.password:
                    raise HTTPException(409, "Two-step verification password is required")
                await client.sign_in(password=data.password)
        identity = await client.get_me()
        telegram_user_id = str(identity.id)
        linked = db.scalar(select(models.TelegramAccount).where(models.TelegramAccount.telegram_user_id == telegram_user_id, models.TelegramAccount.id != account.id))
        if linked:
            raise HTTPException(409, "This Telegram account is already linked to another Dialogix customer")
        session_string = client.session.save()
        encrypted = cipher().encrypt(session_string.encode()).decode()
        record = db.scalar(select(models.TelegramSession).where(models.TelegramSession.account_id == account.id))
        if record:
            record.encrypted_blob = encrypted; record.updated_at = datetime.now(timezone.utc)
        else:
            db.add(models.TelegramSession(account_id=account.id, encrypted_blob=encrypted))
        account.connection_state = "connected"
        account.telegram_user_id = telegram_user_id
        attempt.consumed_at = datetime.now(timezone.utc)
        services.audit(db, "telegram.account_connected", "account", account.id, simulated=False)
        db.commit()
        return {"account_id": account.id, "connection_state": account.connection_state, "phone_masked": account.phone_masked}
    except errors.PhoneCodeInvalidError as exc:
        raise HTTPException(422, "Telegram verification code is invalid") from exc
    finally:
        await client.disconnect()


class QrConfirmation(BaseModel):
    connection_id: str = Field(max_length=64)
    password: str | None = Field(default=None, max_length=128)


@router.post("/accounts/{account_id}/qr")
async def start_qr(account_id: str, response: Response, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot()
    account = account_for_workspace(db, account_id, ctx.workspace.id)
    if account.is_simulated or account.status != models.AccountStatus.enabled or account.connection_state == "connected":
        raise HTTPException(409, "Choose an enabled, unlinked real account profile.")
    client = telegram_client()
    try:
        await client.connect()
        login = await client.qr_login()
        image = BytesIO()
        qrcode.make(login.url, image_factory=SvgPathImage).save(image)
        attempt = models.TelegramAuthorizationAttempt(
            id=secrets.token_urlsafe(24), account_id=account.id, workspace_id=ctx.workspace.id,
            encrypted_payload=cipher().encrypt(json.dumps({"qr_session": client.session.save()}).encode()).decode(),
            expires_at=login.expires + timedelta(minutes=2),
        )
        db.add(attempt)
        db.commit()
        response.headers["Cache-Control"] = "no-store"
        return {"connection_id": attempt.id, "expires_at": login.expires, "image": "data:image/svg+xml;base64," + base64.b64encode(image.getvalue()).decode()}
    except errors.FloodWaitError as exc:
        raise HTTPException(429, f"Telegram requires waiting {exc.seconds} seconds.") from exc
    except (errors.RPCError, OSError) as exc:
        raise HTTPException(502, "Telegram could not create a QR login. Try again shortly.") from exc
    finally:
        await client.disconnect()


@router.post("/accounts/{account_id}/qr/confirm")
async def confirm_qr(account_id: str, data: QrConfirmation, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot()
    attempt = db.get(models.TelegramAuthorizationAttempt, data.connection_id, with_for_update=True)
    if not attempt or attempt.workspace_id != ctx.workspace.id or attempt.account_id != account_id or attempt.consumed_at or aware(attempt.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(410, "This QR login expired. Generate a new QR code.")
    pending = json.loads(cipher().decrypt(attempt.encrypted_payload.encode()))
    if "qr_session" not in pending:
        raise HTTPException(409, "Generate a QR code first.")
    account = account_for_workspace(db, account_id, ctx.workspace.id)
    db.refresh(account, with_for_update=True)
    if account.is_simulated or account.status != models.AccountStatus.enabled or account.connection_state == "connected":
        raise HTTPException(409, "Choose an enabled, unlinked real account profile.")
    client = telegram_client(pending["qr_session"])
    try:
        await client.connect()
        try:
            if attempt.password_needed:
                if not data.password:
                    return {"status": "password_required"}
                identity = await client.sign_in(password=data.password)
            else:
                result = await client(functions.auth.ExportLoginTokenRequest(client.api_id, client.api_hash, []))
                if isinstance(result, auth.LoginTokenMigrateTo):
                    # Same DC transition used by Telethon's QRLogin.wait.
                    await client._switch_dc(result.dc_id)
                    result = await client(functions.auth.ImportLoginTokenRequest(result.token))
                if not isinstance(result, auth.LoginTokenSuccess):
                    return {"status": "pending"}
                identity = result.authorization.user
        except errors.SessionPasswordNeededError:
            pending["qr_session"] = client.session.save()
            attempt.encrypted_payload = cipher().encrypt(json.dumps(pending).encode()).decode()
            attempt.password_needed = True
            db.commit()
            return {"status": "password_required"}
        identity_id = str(identity.id)
        linked = db.scalar(select(models.TelegramAccount.id).where(models.TelegramAccount.telegram_user_id == identity_id, models.TelegramAccount.id != account.id))
        if linked:
            raise HTTPException(409, "This Telegram account is already linked to a Dialogix profile.")
        count = db.scalar(select(func.count()).select_from(models.TelegramAccount).where(models.TelegramAccount.workspace_id == ctx.workspace.id, models.TelegramAccount.connection_state == "connected"))
        if count >= 10:
            raise HTTPException(409, "This workspace already has 10 connected accounts.")
        db.add(models.TelegramSession(account_id=account.id, encrypted_blob=cipher().encrypt(client.session.save().encode()).decode()))
        account.telegram_user_id = identity_id
        account.phone_masked = mask_phone(identity.phone) if identity.phone else None
        account.connection_state = "connected"
        attempt.consumed_at = datetime.now(timezone.utc)
        services.audit(db, "telegram.account_connected", "account", account.id, method="qr")
        db.commit()
        return {"status": "connected"}
    except errors.PasswordHashInvalidError as exc:
        raise HTTPException(422, "The Telegram two-step verification password is incorrect.") from exc
    except errors.FloodWaitError as exc:
        raise HTTPException(429, f"Telegram requires waiting {exc.seconds} seconds.") from exc
    except (errors.RPCError, OSError) as exc:
        raise HTTPException(502, "Telegram could not finish QR approval. Try again shortly.") from exc
    finally:
        await client.disconnect()


@router.get("/accounts/{account_id}/groups")
async def available_groups(account_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot(); account = account_for_workspace(db, account_id, ctx.workspace.id)
    if account.is_simulated or account.connection_state != "connected":
        raise HTTPException(409, "Connect and verify this Telegram account before loading groups")
    client = telegram_client(encrypted_session(db, account.id))
    try:
        await client.connect()
        dialogs = await client.get_dialogs(limit=100)
        groups = [{"telegram_chat_id": str(item.id), "title": item.name or "Untitled Telegram group"} for item in dialogs if item.is_group]
        groups.sort(key=lambda item: item["title"].lower())
        return groups
    except errors.AuthKeyError as exc:
        raise HTTPException(409, "The Telegram session is no longer valid. Disconnect and reconnect the account.") from exc
    except errors.FloodWaitError as exc:
        raise HTTPException(429, f"Telegram requires waiting {exc.seconds} seconds before loading groups") from exc
    except errors.RPCError as exc:
        raise HTTPException(502, "Telegram could not provide the account's groups. Please retry shortly.") from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(502, "Telegram is temporarily unreachable. Check the network and retry.") from exc
    finally:
        await client.disconnect()


@router.post("/groups/common")
async def common_groups(data: schemas.TelegramCommonGroups, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot()
    if len(set(data.account_ids)) != len(data.account_ids):
        raise HTTPException(422, "Select each account only once")
    common: dict[str, str] | None = None
    membership: dict[str, list[str]] = {}
    for account_id in data.account_ids:
        account = account_for_workspace(db, account_id, ctx.workspace.id)
        if account.is_simulated or account.connection_state != "connected":
            raise HTTPException(409, f"{account.display_name} must be connected and verified first")
        client = telegram_client(encrypted_session(db, account.id))
        try:
            await client.connect()
            dialogs = await client.get_dialogs(limit=100)
            visible = {str(item.id): item.name or "Untitled Telegram group" for item in dialogs if item.is_group}
            membership[account.id] = list(visible)
            common = visible if common is None else {group_id: common[group_id] for group_id in common.keys() & visible.keys()}
        except errors.FloodWaitError as exc:
            raise HTTPException(429, f"Telegram requires waiting {exc.seconds} seconds before checking shared groups") from exc
        except errors.RPCError as exc:
            raise HTTPException(502, f"Telegram could not load groups for {account.display_name}") from exc
        finally:
            await client.disconnect()
    return {"account_count": len(data.account_ids), "groups": [{"telegram_chat_id": group_id, "title": title, "member_account_ids": data.account_ids} for group_id, title in sorted((common or {}).items(), key=lambda item: item[1].lower())], "membership": membership}


@router.post("/accounts/{account_id}/disconnect")
def disconnect_account(account_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    account = account_for_workspace(db, account_id, ctx.workspace.id)
    session = db.scalar(select(models.TelegramSession).where(models.TelegramSession.account_id == account.id))
    if session: db.delete(session)
    account.connection_state = "disconnected"; account.phone_masked = None; account.telegram_user_id = None
    services.audit(db, "telegram.account_disconnected", "account", account.id, simulated=False); db.commit()
    return {"account_id": account.id, "connection_state": account.connection_state}


@router.post("/groups/authorize", status_code=201)
def authorize_group(data: schemas.TelegramGroupAuthorize, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot(); account_for_workspace(db, data.account_id, ctx.workspace.id)
    group = db.scalar(select(models.TelegramGroup).where(models.TelegramGroup.workspace_id == ctx.workspace.id, models.TelegramGroup.telegram_chat_id == data.telegram_chat_id))
    if not group:
        group = models.TelegramGroup(workspace_id=ctx.workspace.id, title=data.title, disclosure_text=data.disclosure_text, is_simulated=False, telegram_chat_id=data.telegram_chat_id, is_authorized=True, disclosure_enabled=True); db.add(group)
    else:
        group.title = data.title; group.disclosure_text = data.disclosure_text; group.is_authorized = True; group.disclosure_enabled = True
    db.flush()
    verified_ids = list(dict.fromkeys(data.account_ids or [data.account_id]))
    for account_id in verified_ids:
        account = account_for_workspace(db, account_id, ctx.workspace.id)
        if account.is_simulated or account.connection_state != "connected":
            raise HTTPException(409, f"{account.display_name} must be connected before group authorization")
        membership = db.scalar(select(models.TelegramGroupMembership).where(models.TelegramGroupMembership.group_id == group.id, models.TelegramGroupMembership.account_id == account.id))
        if membership:
            membership.verified_at = datetime.now(timezone.utc)
        else:
            db.add(models.TelegramGroupMembership(group_id=group.id, account_id=account.id))
    services.audit(db, "telegram.group_authorized", "group", group.id, disclosure_enabled=True, verified_account_ids=verified_ids); db.commit(); db.refresh(group)
    return {"id": group.id, "title": group.title, "is_authorized": group.is_authorized, "disclosure_enabled": group.disclosure_enabled}


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def deliver_approved_draft(db: Session, draft: models.DraftMessage, campaign: models.Campaign | None = None) -> dict:
    """Deliver one approved draft after applying every campaign, approval and rate-limit guard."""
    require_pilot()
    campaign = campaign or db.get(models.Campaign, draft.campaign_id)
    if not campaign: raise HTTPException(404, "Campaign not found")
    if campaign.state != models.CampaignState.active: raise HTTPException(409, "Campaign must be active")
    now = datetime.now(timezone.utc)
    if not aware(campaign.start_at_utc) <= now <= aware(campaign.end_at_utc): raise HTTPException(409, "Current time is outside the campaign window")
    account = account_for_workspace(db, draft.account_id, campaign.workspace_id)
    if account.is_simulated or account.connection_state != "connected": raise HTTPException(409, "Draft must belong to a connected real account")
    group = db.get(models.TelegramGroup, campaign.group_id)
    if not group or not group.is_authorized or not group.disclosure_enabled or not group.telegram_chat_id: raise HTTPException(409, "Campaign group is not authorized with disclosure enabled")
    approval = db.scalar(select(models.Approval).where(models.Approval.draft_id == draft.id))
    if not approval or approval.content_hash != draft.content_hash or draft.status != models.DraftStatus.approved: raise HTTPException(409, "Exact current content has not been approved")
    if db.scalar(select(models.PilotDelivery).where(models.PilotDelivery.draft_id == draft.id)): raise HTTPException(409, "This approved draft was already delivered")
    delivered = db.scalar(select(func.count()).select_from(models.PilotDelivery).where(models.PilotDelivery.campaign_id == campaign.id)) or 0
    if delivered >= campaign.target_max: raise HTTPException(409, "Campaign-wide target_max has been reached")
    hour_start = now.replace(minute=0, second=0, microsecond=0)
    hourly = db.scalar(select(func.count()).select_from(models.PilotDelivery).where(models.PilotDelivery.account_id == account.id, models.PilotDelivery.sent_at >= hour_start)) or 0
    if hourly >= account.hourly_message_limit: raise HTTPException(409, "This account's hourly message limit has been reached")
    from telethon.tl.types import PeerChat
    from telethon.utils import resolve_id

    chat_id = int(group.telegram_chat_id)
    basic_group = resolve_id(chat_id)[1] is PeerChat
    reply_to = None
    parent_delivery = None
    if draft.reply_to_draft_id:
        parent_delivery = db.scalar(select(models.PilotDelivery).where(
            models.PilotDelivery.draft_id == draft.reply_to_draft_id,
            models.PilotDelivery.campaign_id == campaign.id,
            models.PilotDelivery.outcome == "confirmed",
        ))
        if not parent_delivery:
            raise HTTPException(409, "This reply is waiting for its original Telegram message to be delivered")
        reply_to = int(parent_delivery.telegram_message_id)
    elif draft.reply_to_event_id:
        event = db.get(models.ConversationEvent, draft.reply_to_event_id)
        if not event or event.group_id != group.id:
            raise HTTPException(409, "The original Telegram message is unavailable")
        if basic_group:
            raise HTTPException(409, "Imported message replies require a Telegram supergroup because basic-group message IDs are account-specific")
        reply_to = int(event.telegram_message_id)
    delivery = None
    client = telegram_client(encrypted_session(db, account.id))
    try:
        await client.connect()
        if basic_group and parent_delivery and parent_delivery.account_id != account.id:
            parent = db.get(models.DraftMessage, parent_delivery.draft_id)
            sender = db.get(models.TelegramAccount, parent_delivery.account_id)
            if not parent or not sender or not sender.telegram_user_id:
                raise HTTPException(409, "The original message sender could not be verified")
            sent_at = aware(parent_delivery.sent_at)
            matches = []
            async for message in client.iter_messages(chat_id, limit=100, offset_date=sent_at + timedelta(seconds=60)):
                if message.date < sent_at - timedelta(seconds=10):
                    break
                if str(message.sender_id) == sender.telegram_user_id and message.raw_text == parent.body:
                    matches.append(message.id)
            if len(matches) != 1:
                raise HTTPException(409, "Telegram reply target could not be uniquely matched in the sending account's history")
            reply_to = matches[0]
        delivery = models.PilotDelivery(campaign_id=campaign.id, draft_id=draft.id, account_id=account.id, telegram_message_id=f"pending:{secrets.token_hex(16)}", outcome="sending")
        db.add(delivery); db.commit()
        # Show Telegram's standard typing state while preparing an approved
        # AI-assisted message. The duration is bounded and deterministic.
        typing_seconds = min(4.0, max(0.8, len(draft.body) / 45))
        async with client.action(int(group.telegram_chat_id), "typing"):
            await asyncio.sleep(typing_seconds)
            sent = await client.send_message(int(group.telegram_chat_id), draft.body, reply_to=reply_to)
        delivery.telegram_message_id = str(sent.id); delivery.outcome = "confirmed"
        services.audit(db, "telegram.pilot_message_sent", "draft", draft.id, campaign.id, telegram_message_id=str(sent.id)); db.commit()
        return {"status": "sent", "telegram_message_id": str(sent.id), "campaign_delivered": delivered + 1, "campaign_target_max": campaign.target_max}
    except errors.FloodWaitError as exc:
        if delivery is not None:
            db.delete(delivery); db.commit()
        raise HTTPException(429, f"Telegram flood wait: retry after {exc.seconds} seconds") from exc
    except HTTPException:
        raise
    except Exception as exc:
        if delivery is None:
            raise HTTPException(502, "Telegram could not prepare the message for delivery") from exc
        delivery.outcome = "ambiguous"; db.commit()
        raise HTTPException(502, "Telegram outcome is uncertain. Sending is blocked until this delivery is reconciled manually.") from exc
    finally:
        await client.disconnect()


@router.post("/pilot/send")
async def pilot_send(data: schemas.PilotSendInput, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    draft = db.get(models.DraftMessage, data.draft_id)
    if not draft: raise HTTPException(404, "Approved draft not found")
    campaign = db.get(models.Campaign, draft.campaign_id)
    if not campaign or campaign.workspace_id != ctx.workspace.id: raise HTTPException(404, "Approved draft not found")
    return await deliver_approved_draft(db, draft, campaign)


def event_dict(item: models.ConversationEvent) -> dict:
    return {"id": item.id, "campaign_id": item.campaign_id, "telegram_message_id": item.telegram_message_id, "author_label": item.author_label, "body": item.body, "reply_to_telegram_message_id": item.reply_to_telegram_message_id, "is_external": item.is_external, "occurred_at": item.occurred_at}


@router.post("/pilot/context/sync")
async def sync_context(data: schemas.PilotContextSync, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot()
    campaign = db.get(models.Campaign, data.campaign_id)
    if not campaign or campaign.workspace_id != ctx.workspace.id: raise HTTPException(404, "Campaign not found")
    account = account_for_workspace(db, data.account_id, ctx.workspace.id)
    if account.is_simulated or account.connection_state != "connected": raise HTTPException(409, "A connected real account is required")
    group = db.get(models.TelegramGroup, campaign.group_id)
    if not group or not group.is_authorized or not group.telegram_chat_id: raise HTTPException(409, "Campaign must use an authorized Telegram group")
    client = telegram_client(encrypted_session(db, account.id))
    try:
        await client.connect(); me = await client.get_me()
        messages = await client.get_messages(int(group.telegram_chat_id), limit=data.limit)
        for message in reversed(messages):
            if not message.message: continue
            message_id = str(message.id)
            if db.scalar(select(models.ConversationEvent).where(models.ConversationEvent.group_id == group.id, models.ConversationEvent.telegram_message_id == message_id)): continue
            sender = await message.get_sender()
            author = getattr(sender, "first_name", None) or getattr(sender, "title", None) or getattr(sender, "username", None) or "Group participant"
            db.add(models.ConversationEvent(campaign_id=campaign.id, group_id=group.id, telegram_message_id=message_id, author_label=author, body=message.message[:4000], reply_to_telegram_message_id=str(message.reply_to_msg_id) if message.reply_to_msg_id else None, is_external=getattr(sender, "id", None) != me.id, occurred_at=message.date))
        services.audit(db, "telegram.context_synced", "campaign", campaign.id, campaign.id, limit=data.limit); db.commit()
        events = db.scalars(select(models.ConversationEvent).where(models.ConversationEvent.campaign_id == campaign.id).order_by(models.ConversationEvent.occurred_at.desc()).limit(data.limit))
        return [event_dict(item) for item in events]
    finally:
        await client.disconnect()


@router.get("/pilot/campaigns/{campaign_id}/context")
def campaign_context(campaign_id: str, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    campaign = db.get(models.Campaign, campaign_id)
    if not campaign or campaign.workspace_id != ctx.workspace.id: raise HTTPException(404, "Campaign not found")
    return [event_dict(item) for item in db.scalars(select(models.ConversationEvent).where(models.ConversationEvent.campaign_id == campaign_id).order_by(models.ConversationEvent.occurred_at.desc()).limit(50))]


@router.post("/pilot/context/{event_id}/draft", status_code=201)
def draft_context_reply(event_id: str, data: schemas.ContextDraftCreate, ctx: WorkspaceContext = Depends(get_workspace_context), db: Session = Depends(get_db)):
    require_pilot(); event = db.get(models.ConversationEvent, event_id)
    if not event: raise HTTPException(404, "Context message not found")
    campaign = db.get(models.Campaign, event.campaign_id)
    if not campaign or campaign.workspace_id != ctx.workspace.id: raise HTTPException(404, "Context message not found")
    account = account_for_workspace(db, data.account_id, ctx.workspace.id)
    if account.is_simulated or account.connection_state != "connected": raise HTTPException(409, "A connected real account is required")
    enforce_ai_draft_limit(db, ctx.workspace.id)
    tone = (data.tone_profile or account.tone_profile).replace("_", " ")
    context_events = list(db.scalars(select(models.ConversationEvent).where(models.ConversationEvent.campaign_id == campaign.id).order_by(models.ConversationEvent.occurred_at.desc()).limit(8)))
    generated = generate_context_reply(event.author_label, event.body, [item.body for item in reversed(context_events)], account.persona, tone)
    body = generated.body
    sequence = (db.scalar(select(func.max(models.DraftMessage.sequence)).where(models.DraftMessage.campaign_id == campaign.id)) or 0) + 1
    draft = models.DraftMessage(campaign_id=campaign.id, account_id=account.id, body=body, origin="ai_draft", context_version=1, sequence=sequence, scheduled_at_utc=datetime.now(timezone.utc), status=models.DraftStatus.pending, content_hash=services.content_hash(body), reply_to_event_id=event.id)
    db.add(draft)
    db.add(models.AIUsage(workspace_id=ctx.workspace.id, campaign_id=campaign.id, provider=generated.provider, model=generated.model, prompt_version=generated.prompt_version, input_tokens=generated.input_tokens, output_tokens=generated.output_tokens, message_count=1))
    services.audit(db, "telegram.context_reply_drafted", "draft", draft.id, campaign.id, reply_to_event_id=event.id, provider=generated.provider, prompt_version=generated.prompt_version); db.commit(); db.refresh(draft)
    return {"id": draft.id, "body": draft.body, "status": draft.status.value, "content_hash": draft.content_hash, "reply_to_event_id": event.id}
