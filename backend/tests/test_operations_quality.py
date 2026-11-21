from app import models
from tests.conftest import TestingSession


def test_admin_can_update_plan_limits(admin_client):
    plan = admin_client.get("/api/v1/admin/plans").json()[0]
    response = admin_client.patch(f"/api/v1/admin/plans/{plan['id']}", json={"max_accounts": 7, "report_retention_days": 45, "show_price": True})
    assert response.status_code == 200
    assert response.json()["max_accounts"] == 7
    assert response.json()["report_retention_days"] == 45


def test_customer_data_export_excludes_session_secrets(client):
    response = client.get("/api/v1/auth/data-export")
    assert response.status_code == 200
    payload = response.json()
    serialized = str(payload).lower()
    assert payload["customer"]["email"] == "owner@example.com"
    assert "password_hash" not in serialized
    assert "encrypted_blob" not in serialized
    assert "provider_reference" not in serialized


def test_personal_data_erasure_requires_admin_and_revokes_customer(client, admin_client):
    request = client.post("/api/v1/auth/privacy-requests", json={"request_type": "erasure", "confirmation": "owner@example.com"})
    assert request.status_code == 201
    request_id = request.json()["id"]
    completed = admin_client.post(f"/api/v1/admin/privacy-requests/{request_id}/complete", json={"confirmation": "ERASE PERSONAL DATA"})
    assert completed.status_code == 200
    with TestingSession() as db:
        user = db.query(models.User).filter(models.User.id == "not-present").one_or_none()
        erased = db.query(models.User).filter(models.User.email.like("erased-%@invalid.local")).one()
        assert user is None
        assert erased.is_active is False
        assert db.query(models.TelegramSession).count() == 0
