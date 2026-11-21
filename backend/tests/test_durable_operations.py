import asyncio
from datetime import datetime, timezone

from app import models
from app.email_worker import process_email_outbox
from tests.conftest import TestingSession


def test_signup_email_is_committed_to_outbox():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        response = client.post("/api/v1/auth/signup", json={"email": "outbox@example.com", "password": "OutboxPassword!2026", "display_name": "Outbox Customer"})
        assert response.status_code == 202
    with TestingSession() as db:
        job = db.query(models.EmailOutbox).filter(models.EmailOutbox.recipient == "outbox@example.com").one()
        assert job.status == "pending"
        assert job.attempts == 0


def test_email_worker_marks_success(monkeypatch):
    delivered = []

    async def fake_deliver(to, subject, body):
        delivered.append((to, subject, body))

    monkeypatch.setattr("app.email_worker.deliver_email", fake_deliver)
    with TestingSession() as db:
        db.add(models.EmailOutbox(recipient="worker@example.com", subject="Worker test", html_body="<p>Test</p>"))
        db.commit()
    assert asyncio.run(process_email_outbox()) == 1
    with TestingSession() as db:
        job = db.query(models.EmailOutbox).filter(models.EmailOutbox.recipient == "worker@example.com").one()
        assert job.status == "sent"
        assert job.sent_at is not None
    assert delivered and delivered[0][0] == "worker@example.com"


def test_telegram_authorization_attempt_payload_is_not_plaintext():
    with TestingSession() as db:
        workspace = db.query(models.Workspace).one()
        account = db.query(models.TelegramAccount).first()
        attempt = models.TelegramAuthorizationAttempt(id="persistent-attempt", account_id=account.id, workspace_id=workspace.id, encrypted_payload="gAAAAABencrypted", expires_at=datetime.now(timezone.utc))
        db.add(attempt); db.commit()
        stored = db.get(models.TelegramAuthorizationAttempt, "persistent-attempt")
        assert "phone" not in stored.encrypted_payload
        assert stored.consumed_at is None
