import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.core.config import settings
from app.core.database import get_db

password_hash = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    return password_hash.verify(password, encoded)


def _token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def create_access_token(db: Session, user: models.User) -> tuple[str, str, models.AuthSession]:
    now = datetime.now(timezone.utc)
    token = secrets.token_urlsafe(48)
    csrf = secrets.token_urlsafe(32)
    session = models.AuthSession(user_id=user.id, token_hash=_token_hash(token), csrf_hash=_token_hash(csrf), expires_at=now + timedelta(minutes=settings.access_token_minutes), last_seen_at=now)
    db.add(session); db.flush()
    return token, csrf, session


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), dialogix_session: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> models.User:
    raw_token = dialogix_session or (credentials.credentials if credentials else None)
    if not raw_token:
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    session = db.scalar(select(models.AuthSession).where(models.AuthSession.token_hash == _token_hash(raw_token)))
    now = datetime.now(timezone.utc)
    if not session or session.revoked_at:
        raise HTTPException(401, "Invalid or revoked session")
    expires = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=timezone.utc)
    if expires <= now:
        raise HTTPException(401, "Session has expired")
    user = db.get(models.User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "User is inactive or no longer exists")
    if not session.last_seen_at or (now - (session.last_seen_at if session.last_seen_at.tzinfo else session.last_seen_at.replace(tzinfo=timezone.utc))).total_seconds() >= 300:
        session.last_seen_at = now; db.commit()
    return user


def hash_session_secret(value: str) -> str:
    return _token_hash(value)


def require_platform_admin(user: models.User = Depends(get_current_user)) -> models.User:
    if not user.is_platform_admin:
        raise HTTPException(403, "Platform administrator access required")
    return user


@dataclass
class WorkspaceContext:
    user: models.User
    workspace: models.Workspace
    role: models.MembershipRole


def get_workspace_context(
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-ID"),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceContext:
    query = select(models.WorkspaceMembership).where(models.WorkspaceMembership.user_id == user.id)
    if x_workspace_id:
        query = query.where(models.WorkspaceMembership.workspace_id == x_workspace_id)
    membership = db.scalar(query.order_by(models.WorkspaceMembership.id).limit(1))
    if not membership:
        raise HTTPException(403, "You do not have access to this workspace")
    return WorkspaceContext(user=user, workspace=membership.workspace, role=membership.role)


def enforce_workspace_role(request: Request, ctx: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceContext:
    if request.method not in {"GET", "HEAD", "OPTIONS"} and ctx.role not in {models.MembershipRole.owner, models.MembershipRole.admin}:
        raise HTTPException(403, "Workspace owner or administrator access required")
    return ctx


def normalize_code(value: str) -> str:
    return value.strip().upper().replace(" ", "")


def hash_access_code(value: str) -> str:
    return hashlib.sha256(normalize_code(value).encode()).hexdigest()


def generate_access_code() -> str:
    raw = secrets.token_hex(9).upper()
    return f"DLGX-{raw[:6]}-{raw[6:12]}-{raw[12:18]}"

