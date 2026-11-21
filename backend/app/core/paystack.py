import secrets
import httpx
from fastapi import HTTPException
from app.core.config import settings

BASE_URL = "https://api.paystack.co"

def headers() -> dict[str, str]:
    if not settings.paystack_secret_key: raise HTTPException(503, "Paystack is not configured")
    return {"Authorization": f"Bearer {settings.paystack_secret_key}", "Content-Type": "application/json"}

async def initialize_checkout(*, email: str, amount_minor: int, currency: str, request_id: str, plan_name: str) -> dict:
    reference = f"dialogix-{secrets.token_urlsafe(18)}"
    payload = {"email": email, "amount": amount_minor, "currency": currency.upper(), "reference": reference, "callback_url": f"{settings.public_web_url.rstrip('/')}/?payment=return", "metadata": {"plan_request_id": request_id, "product": "Dialogix", "plan": plan_name}}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(f"{BASE_URL}/transaction/initialize", headers=headers(), json=payload); response.raise_for_status()
    except httpx.HTTPError as exc: raise HTTPException(503, "Paystack checkout could not be initialized") from exc
    result = response.json()
    if not result.get("status") or not isinstance(result.get("data"), dict): raise HTTPException(502, "Paystack returned an invalid checkout")
    return result["data"]

async def verify_checkout(reference: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(f"{BASE_URL}/transaction/verify/{reference}", headers=headers()); response.raise_for_status()
    except httpx.HTTPError as exc: raise HTTPException(503, "Paystack payment verification is temporarily unavailable") from exc
    result = response.json()
    if not result.get("status") or not isinstance(result.get("data"), dict): raise HTTPException(400, "Paystack could not verify this payment")
    return result["data"]
