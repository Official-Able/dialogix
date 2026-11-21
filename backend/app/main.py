from contextlib import asynccontextmanager

import hmac
import hashlib
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import health_router, router
from app.admin_api import router as admin_router
from app.auth_api import router as auth_router
from app.telegram_api import router as telegram_router
from app.commercial_api import public_router as commercial_public_router, router as commercial_router
from app.core.config import settings, validate_production_settings
from app.core.database import SessionLocal
from app.core.security import hash_session_secret
from app import models
from sqlalchemy import func, select
from app.support_api import public_router as support_public_router, admin_router as support_admin_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_production_settings()
    yield


production = settings.env.lower() == "production"
logging.basicConfig(level=logging.INFO, format="%(message)s" if production else "%(asctime)s %(levelname)s %(name)s %(message)s")
request_logger = logging.getLogger("dialogix.http")
app = FastAPI(title="Dialogix API", description="Datawizable — Intelligent Conversation Orchestration (verified SaaS onboarding and restricted Telegram pilot)", version="0.5.0", lifespan=lifespan, docs_url=None if production else "/docs", redoc_url=None if production else "/redoc", openapi_url=None if production else "/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Content-Type", "Authorization", "X-Workspace-ID", "X-CSRF-Token"])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)


@app.middleware("http")
async def application_security(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    started = time.perf_counter()
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > settings.max_request_bytes:
        return JSONResponse({"detail": "Request body is too large"}, status_code=413)
    throttle_limits = {
        "/api/v1/auth/login": 20,
        "/api/v1/auth/signup": 8,
        "/api/v1/auth/verify-email": 12,
        "/api/v1/auth/resend-verification": 6,
        "/api/v1/auth/password-reset/request": 6,
        "/api/v1/auth/password-reset/confirm": 12,
        "/api/v1/auth/admin-otp/verify": 12,
        "/api/v1/support/tickets": 8,
        "/api/v1/telegram/connect/start": 8,
        "/api/v1/telegram/connect/verify": 12,
    }
    limit = throttle_limits.get(request.url.path) if request.method == "POST" else None
    if limit:
        forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        remote = forwarded if settings.trust_proxy_headers and forwarded else (request.client.host if request.client else "unknown")
        subject_hash = hashlib.sha256(f"{settings.auth_secret}:{request.url.path}:{remote}".encode()).hexdigest()
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=10)
        with SessionLocal() as db:
            count = db.scalar(select(func.count()).select_from(models.SecurityThrottleEvent).where(models.SecurityThrottleEvent.action == request.url.path, models.SecurityThrottleEvent.subject_hash == subject_hash, models.SecurityThrottleEvent.created_at >= cutoff)) or 0
            if count >= limit:
                return JSONResponse({"detail": "Too many attempts. Please wait before trying again."}, status_code=429, headers={"Retry-After": "600"})
            db.add(models.SecurityThrottleEvent(action=request.url.path, subject_hash=subject_hash)); db.commit()
    unsafe = request.method not in {"GET", "HEAD", "OPTIONS"}
    exempt = request.url.path in {"/api/v1/auth/login", "/api/v1/auth/signup", "/api/v1/auth/verify-email", "/api/v1/auth/resend-verification", "/api/v1/auth/password-reset/request", "/api/v1/auth/password-reset/confirm", "/api/v1/auth/admin-otp/verify", "/api/v1/payments/paystack/webhook"}
    session_token = request.cookies.get("dialogix_session")
    if unsafe and session_token and not exempt:
        csrf = request.cookies.get("dialogix_csrf") or ""
        supplied = request.headers.get("X-CSRF-Token") or ""
        with SessionLocal() as db:
            session = db.scalar(select(models.AuthSession).where(models.AuthSession.token_hash == hash_session_secret(session_token)))
        if not session or not csrf or not supplied or not hmac.compare_digest(csrf, supplied) or not hmac.compare_digest(session.csrf_hash, hash_session_secret(csrf)):
            return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    if production: response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    request_logger.info(json.dumps({"event": "http_request", "request_id": request_id, "method": request.method, "path": request.url.path, "status": response.status_code, "duration_ms": round((time.perf_counter() - started) * 1000, 2)}))
    return response
app.include_router(health_router)
app.include_router(commercial_public_router)
app.include_router(router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(telegram_router)
app.include_router(commercial_router)
app.include_router(support_public_router)
app.include_router(support_admin_router)


@app.get("/")
def root(): return {"product": "Dialogix", "descriptor": "Intelligent Conversation Orchestration", "docs": "/docs"}

