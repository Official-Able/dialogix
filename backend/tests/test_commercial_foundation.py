from datetime import datetime, timedelta, timezone

from app.core.security import hash_access_code
from tests.conftest import TestingSession
from app import models


def test_customer_api_requires_authentication():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/bootstrap").status_code == 401
        assert anonymous.get("/api/v1/health").status_code == 200


def test_verified_customer_can_login_and_request_plan(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    async def fake_send(*args, **kwargs): return None
    monkeypatch.setattr("app.core.email.send_email", fake_send)
    monkeypatch.setattr("app.core.email.secrets.randbelow", lambda _: 123456)
    with TestClient(app) as customer:
        signup = customer.post("/api/v1/auth/signup", json={"email": "verified@example.com", "password": "Verified!2026", "display_name": "Verified Customer"})
        assert signup.status_code == 202
        assert customer.post("/api/v1/auth/login", json={"email": "verified@example.com", "password": "Verified!2026"}).status_code == 403
        assert customer.post("/api/v1/auth/verify-email", json={"email": "verified@example.com", "code": "123456"}).status_code == 200
        login_response = customer.post("/api/v1/auth/login", json={"email": "verified@example.com", "password": "Verified!2026"})
        login = login_response.json()
        customer.headers["Authorization"] = f"Bearer {login['access_token']}"
        customer.headers["X-CSRF-Token"] = login_response.cookies.get("dialogix_csrf")
        plan = next(item for item in customer.get("/api/v1/plans").json() if not item["is_free_trial"])
        request = customer.post("/api/v1/plan-requests", json={"plan_id": plan["id"], "workspace_name": "Verified Company"})
        assert request.status_code == 201 and request.json()["status"] == "pending"


def test_platform_admin_can_create_one_time_access_code(admin_client):
    plans = admin_client.get("/api/v1/admin/plans").json()
    free_plan = next(item for item in plans if item["is_free_trial"])
    response = admin_client.post("/api/v1/admin/access-codes", json={"plan_id": free_plan["id"], "max_redemptions": 1})
    assert response.status_code == 201
    payload = response.json()
    assert payload["access_code"].startswith("DLGX-")
    assert payload["code_hint"] != payload["access_code"]


def test_access_code_redemption_is_single_use(admin_client, client):
    plan = next(item for item in admin_client.get("/api/v1/admin/plans").json() if item["is_free_trial"])
    code = admin_client.post("/api/v1/admin/access-codes", json={"plan_id": plan["id"], "max_redemptions": 1}).json()["access_code"]
    workspace = client.get("/api/v1/auth/me").json()["workspaces"][0]
    with TestingSession() as db:
        db.query(models.Subscription).delete()
        db.commit()
    response = client.post(f"/api/v1/auth/workspaces/{workspace['id']}/redeem", json={"access_code": code})
    assert response.status_code == 200
    assert client.post(f"/api/v1/auth/workspaces/{workspace['id']}/redeem", json={"access_code": code}).status_code == 422
    with TestingSession() as db:
        stored = db.query(models.AccessCode).filter(models.AccessCode.code_hash == hash_access_code(code)).one()
        assert stored.redemption_count == 1


def test_admin_cannot_issue_paid_access_code(admin_client):
    paid_plan = next(item for item in admin_client.get("/api/v1/admin/plans").json() if not item["is_free_trial"])
    response = admin_client.post("/api/v1/admin/access-codes", json={"plan_id": paid_plan["id"], "max_redemptions": 1})
    assert response.status_code == 409
    assert "cannot activate a paid plan" in response.json()["detail"]


def test_professional_waiver_is_single_use_and_must_expire(admin_client):
    plan = next(item for item in admin_client.get("/api/v1/admin/plans").json() if item["slug"] == "professional")
    missing_expiry = admin_client.post("/api/v1/admin/access-codes", json={"plan_id": plan["id"], "code_type": "professional_waiver", "max_redemptions": 1})
    assert missing_expiry.status_code == 422
    response = admin_client.post("/api/v1/admin/access-codes", json={"plan_id": plan["id"], "code_type": "professional_waiver", "max_redemptions": 1, "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()})
    assert response.status_code == 201
    assert response.json()["code_type"] == "professional_waiver"


def test_unpaid_paid_subscription_does_not_grant_plan_features(client):
    with TestingSession() as db:
        subscription = db.query(models.Subscription).one()
        subscription.plan.is_free_trial = False
        subscription.payment_checkout_id = None
        db.commit()
    response = client.post("/api/v1/accounts", json={"display_name": "Unpaid", "handle": "@unpaid", "persona": "Unpaid participant"})
    assert response.status_code == 402
    assert "no confirmed payment entitlement" in response.json()["detail"]


def test_cross_workspace_header_is_rejected(client):
    client.headers["X-Workspace-ID"] = "00000000-0000-0000-0000-000000000000"
    assert client.get("/api/v1/bootstrap").status_code == 403


def test_account_limit_is_enforced_from_plan(client):
    response = client.post("/api/v1/accounts", json={"display_name": "Extra", "handle": "@extra", "persona": "Extra participant"})
    assert response.status_code == 409
    assert "5 accounts" in response.json()["detail"]


def test_customer_cannot_access_platform_admin(client):
    assert client.get("/api/v1/admin/overview").status_code == 403


def test_telegram_pilot_is_disabled_by_default(client):
    account = client.get("/api/v1/accounts").json()[0]
    response = client.post("/api/v1/telegram/connect/start", json={"account_id": account["id"], "phone_number": "+2348000000000"})
    assert response.status_code == 503
