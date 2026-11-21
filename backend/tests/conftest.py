import os
os.environ["DIALOGIX_DATABASE_URL"] = "sqlite://"
os.environ["DIALOGIX_ALLOWED_HOSTS"] = "testserver,localhost,127.0.0.1,dialogix-api"

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
import app.email_worker as email_worker_module
import app.main as main_module
import app.maintenance as maintenance_module
import app.scheduled_delivery as scheduled_delivery_module
from app.core.database import get_db
from app.core.security import create_access_token, hash_password

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, expire_on_commit=False)

# Routes use FastAPI's dependency override below, while middleware and workers
# deliberately open their own sessions in production. Point those direct
# session factories at the same isolated in-memory database during tests.
main_module.SessionLocal = TestingSession
email_worker_module.SessionLocal = TestingSession
maintenance_module.SessionLocal = TestingSession
scheduled_delivery_module.SessionLocal = TestingSession
app = main_module.app


def override_db():
    with TestingSession() as session:
        yield session


app.dependency_overrides[get_db] = override_db


@pytest.fixture(autouse=True)
def database():
    models.Base.metadata.drop_all(engine)
    models.Base.metadata.create_all(engine)
    with TestingSession() as db:
        ws = models.Workspace(name="Test Workspace"); db.add(ws); db.flush()
        user = models.User(email="owner@example.com", display_name="Test Owner", password_hash=hash_password("TestPassword!2026"), email_verified_at=datetime.now(timezone.utc))
        admin = models.User(email="admin@example.com", display_name="Platform Admin", password_hash=hash_password("AdminPassword!2026"), is_platform_admin=True, email_verified_at=datetime.now(timezone.utc))
        plan = models.Plan(slug="test-free", name="Test Free Pilot", duration_days=30, max_accounts=5, max_active_campaigns=3, max_campaign_hours=6, max_workspace_members=5, monthly_ai_drafts=10000, is_free_trial=True)
        paid_plan = models.Plan(slug="professional", name="Professional", duration_days=30, max_accounts=5, max_active_campaigns=3, max_campaign_hours=6, max_workspace_members=5, monthly_ai_drafts=10000, is_free_trial=False)
        db.add_all([user, admin, plan, paid_plan]); db.flush()
        db.add(models.WorkspaceMembership(workspace_id=ws.id, user_id=user.id, role=models.MembershipRole.owner))
        db.add(models.Subscription(workspace_id=ws.id, plan_id=plan.id, starts_at=datetime.now(timezone.utc), ends_at=datetime.now(timezone.utc) + timedelta(days=30)))
        group = models.TelegramGroup(workspace_id=ws.id, title="Test Simulation", disclosure_text="AI-assisted", is_simulated=True); db.add(group)
        accounts = [models.TelegramAccount(workspace_id=ws.id, display_name=f"Account {i}", handle=f"@sim{i}") for i in range(5)]
        db.add_all(accounts); db.commit()
    yield


@pytest.fixture
def client():
    with TestClient(app) as value:
        response = value.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "TestPassword!2026"})
        payload = response.json()
        value.headers.update({"Authorization": f"Bearer {payload['access_token']}", "X-CSRF-Token": response.cookies.get("dialogix_csrf"), "X-Workspace-ID": payload["user"]["workspaces"][0]["id"]})
        yield value


@pytest.fixture
def admin_client():
    with TestClient(app) as value:
        with TestingSession() as db:
            admin = db.query(models.User).filter(models.User.email == "admin@example.com").one()
            token, _, _ = create_access_token(db, admin); db.commit()
        value.headers.update({"Authorization": f"Bearer {token}"})
        yield value

