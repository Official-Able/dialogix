import asyncio
from datetime import datetime, timedelta, timezone

from app import models
from app.commercial_api import activate_verified_checkout, verified_checkout_matches
from tests.conftest import TestingSession


def test_verified_payment_activates_exact_purchased_plan_once():
    with TestingSession() as db:
        user = db.query(models.User).filter(models.User.email == "owner@example.com").one()
        workspace = db.query(models.Workspace).one()
        plan = db.query(models.Plan).filter(models.Plan.slug == "professional").one()
        request = models.PlanRequest(user_id=user.id, workspace_id=workspace.id, plan_id=plan.id, status="payment_pending", quoted_price_minor=2500000, quoted_currency="NGN")
        db.add(request); db.flush()
        checkout = models.PaymentCheckout(plan_request_id=request.id, provider_reference="release-gate-payment", amount_minor=2500000, currency="NGN", customer_email=user.email, authorization_url="https://paystack.example/checkout")
        db.add(checkout); db.commit(); checkout_id = checkout.id
    verified = {"status": "success", "reference": "release-gate-payment", "amount": 2500000, "currency": "NGN", "customer": {"email": "owner@example.com"}}
    with TestingSession() as db:
        checkout = db.get(models.PaymentCheckout, checkout_id)
        assert verified_checkout_matches(checkout, verified)
        subscription = asyncio.run(activate_verified_checkout(db, checkout))
        assert subscription.plan_id == checkout.plan_request.plan_id
    with TestingSession() as db:
        checkout = db.get(models.PaymentCheckout, checkout_id)
        first = asyncio.run(activate_verified_checkout(db, checkout))
        assert db.query(models.Subscription).filter(models.Subscription.payment_checkout_id == checkout_id).count() == 1
        assert first.payment_checkout_id == checkout_id


def test_payment_mismatch_never_matches_checkout():
    with TestingSession() as db:
        user = db.query(models.User).filter(models.User.email == "owner@example.com").one()
        workspace = db.query(models.Workspace).one()
        plan = db.query(models.Plan).filter(models.Plan.slug == "professional").one()
        request = models.PlanRequest(user_id=user.id, workspace_id=workspace.id, plan_id=plan.id, status="payment_pending")
        db.add(request); db.flush()
        checkout = models.PaymentCheckout(plan_request_id=request.id, provider_reference="mismatch-payment", amount_minor=500000, currency="NGN", customer_email=user.email, authorization_url="https://paystack.example/checkout")
        db.add(checkout); db.flush()
        wrong = {"status": "success", "reference": "mismatch-payment", "amount": 100, "currency": "NGN", "customer": {"email": user.email}}
        assert verified_checkout_matches(checkout, wrong) is False


def test_logout_revokes_server_session(client):
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_cookie_mutation_requires_csrf(client):
    original = client.headers.pop("X-CSRF-Token")
    try:
        response = client.patch("/api/v1/auth/me", json={"display_name": "Blocked CSRF"})
        assert response.status_code == 403
    finally:
        client.headers["X-CSRF-Token"] = original


def test_security_headers_are_present(client):
    response = client.get("/api/v1/auth/me")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_admin_otp_can_be_securely_resent_after_cooldown():
    from fastapi.testclient import TestClient
    from tests.conftest import app

    with TestClient(app) as anonymous:
        started = anonymous.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "AdminPassword!2026"})
        assert started.status_code == 200
        original_id = started.json()["challenge_id"]
        with TestingSession() as db:
            original = db.get(models.AdminLoginChallenge, original_id)
            original.expires_at = datetime.now(timezone.utc) + timedelta(minutes=8)
            db.commit()
        resent = anonymous.post("/api/v1/auth/admin-otp/resend", json={"challenge_id": original_id})
        assert resent.status_code == 202
        assert resent.json()["challenge_id"] != original_id
        with TestingSession() as db:
            assert db.get(models.AdminLoginChallenge, original_id).consumed_at is not None
            assert db.query(models.EmailOutbox).filter(models.EmailOutbox.subject == "Your Dialogix admin login code").count() == 2


def test_login_prioritizes_workspace_with_active_subscription():
    with TestingSession() as db:
        user = db.query(models.User).filter(models.User.email == "owner@example.com").one()
        empty = models.Workspace(name="Empty imported duplicate")
        db.add(empty)
        db.flush()
        db.add(models.WorkspaceMembership(workspace_id=empty.id, user_id=user.id, role=models.MembershipRole.owner))
        db.commit()
    from fastapi.testclient import TestClient
    from tests.conftest import app
    with TestClient(app) as anonymous:
        response = anonymous.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "TestPassword!2026"})
        assert response.status_code == 200
        assert response.json()["user"]["workspaces"][0]["subscription"]["status"] == "active"


def test_expired_report_is_not_available(client):
    bootstrap = client.get("/api/v1/bootstrap").json()
    start = datetime.now(timezone.utc) + timedelta(hours=1)
    created = client.post("/api/v1/campaigns", json={
        "name": "Expired report fixture",
        "group_id": bootstrap["groups"][0]["id"],
        "start_at_utc": start.isoformat(),
        "end_at_utc": (start + timedelta(hours=1)).isoformat(),
        "timezone": "Africa/Lagos",
        "target_min": 1,
        "target_max": 2,
        "account_ids": [bootstrap["accounts"][0]["id"]],
    })
    assert created.status_code == 201
    with TestingSession() as db:
        campaign = db.get(models.Campaign, created.json()["id"])
        campaign.state = models.CampaignState.completed
        campaign.report_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        campaign_id = campaign.id
        db.commit()
    response = client.get(f"/api/v1/campaigns/{campaign_id}/report")
    assert response.status_code == 410
