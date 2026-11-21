from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import models
from tests.conftest import TestingSession


def campaign_payload(client):
    boot = client.get("/api/v1/bootstrap").json()
    start = datetime.now(timezone.utc) + timedelta(hours=1)
    return {
        "name": "Aggregate campaign", "group_id": boot["groups"][0]["id"],
        "start_at_utc": start.isoformat(), "end_at_utc": (start + timedelta(hours=5)).isoformat(),
        "timezone": "Africa/Lagos", "target_min": 100, "target_max": 120,
        "account_ids": [item["id"] for item in boot["accounts"]],
    }


def create_campaign(client): return client.post("/api/v1/campaigns", json=campaign_payload(client)).json()


def test_bootstrap_serializes_seeded_resources(client):
    response = client.get("/api/v1/bootstrap")
    assert response.status_code == 200
    payload = response.json()
    assert payload["product"] == "Dialogix"
    assert len(payload["accounts"]) == 5
    assert payload["groups"][0]["is_simulated"] is True


def test_campaign_target_is_single_aggregate(client):
    campaign = create_campaign(client)
    assert campaign["target_min"] == 100 and campaign["target_max"] == 120
    assert len(campaign["account_ids"]) == 5
    assert "target" not in client.get("/api/v1/accounts").json()[0]
    metrics = client.get(f"/api/v1/campaigns/{campaign['id']}/metrics").json()
    assert metrics["combined_target"] is True and metrics["shortfall"] == 100


def test_invalid_range_and_timezone_are_rejected(client):
    data = campaign_payload(client); data["target_min"] = 121
    assert client.post("/api/v1/campaigns", json=data).status_code == 422
    data = campaign_payload(client); data["timezone"] = "Not/AZone"
    assert client.post("/api/v1/campaigns", json=data).status_code == 422


def test_simulator_is_bounded_distributed_and_unapproved(client):
    campaign = create_campaign(client)
    response = client.post(f"/api/v1/campaigns/{campaign['id']}/simulate", json={"message_count": 120})
    assert response.status_code == 200
    drafts = response.json()
    assert len(drafts) == 120 and {d["status"] for d in drafts} == {"pending"}
    assert len({d["account_id"] for d in drafts}) == 5
    # Natural short acknowledgements and emoji-only reactions may repeat. The
    # simulator must still produce a meaningfully varied conversation rather
    # than one duplicated message body.
    assert len({d["body"] for d in drafts}) >= 5
    assert client.post(f"/api/v1/campaigns/{campaign['id']}/simulate", json={"message_count": 121}).status_code == 422


def test_exact_content_edit_revokes_approval(client):
    campaign = create_campaign(client)
    draft = client.post(f"/api/v1/campaigns/{campaign['id']}/simulate", json={"message_count": 1}).json()[0]
    approved = client.post(f"/api/v1/drafts/{draft['id']}/approve").json()
    assert approved["status"] == "approved"
    edited = client.patch(f"/api/v1/drafts/{draft['id']}", json={"body": "Changed after review"}).json()
    assert edited["status"] == "pending" and edited["content_hash"] != approved["content_hash"]
    with TestingSession() as db:
        assert db.scalar(select(models.Approval).where(models.Approval.draft_id == draft["id"])) is None


def test_disabling_account_revokes_approval_and_blocks_future_simulation(client):
    campaign = create_campaign(client)
    drafts = client.post(f"/api/v1/campaigns/{campaign['id']}/simulate", json={"message_count": 5}).json()
    chosen = drafts[0]
    client.post(f"/api/v1/drafts/{chosen['id']}/approve")
    assert client.post(f"/api/v1/accounts/{chosen['account_id']}/disable").status_code == 200
    stored = client.get(f"/api/v1/campaigns/{campaign['id']}/drafts").json()
    assert next(item for item in stored if item["id"] == chosen["id"])["status"] == "pending"
    new_drafts = client.post(f"/api/v1/campaigns/{campaign['id']}/simulate", json={"message_count": 8}).json()
    assert chosen["account_id"] not in {item["account_id"] for item in new_drafts}


def test_lifecycle_is_validated_and_audited(client):
    campaign = create_campaign(client); cid = campaign["id"]
    assert client.post(f"/api/v1/campaigns/{cid}/pause").status_code == 409
    assert client.post(f"/api/v1/campaigns/{cid}/ready").json()["state"] == "ready"
    assert client.post(f"/api/v1/campaigns/{cid}/activate").json()["state"] == "active"
    assert client.post(f"/api/v1/campaigns/{cid}/pause").json()["state"] == "paused"
    events = client.get(f"/api/v1/campaigns/{cid}/audit-events").json()
    assert {item["action"] for item in events} >= {"campaign.created", "campaign.ready", "campaign.activate", "campaign.pause"}
