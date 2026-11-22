"""Remove empty duplicate workspaces while preserving a customer's active workspace."""

import argparse
import json
from datetime import datetime, timezone

from sqlalchemy import func, select

from app import models
from app.core.database import SessionLocal


CONFIRMATION = "REMOVE-EMPTY-DUPLICATES"


def count(db, model, workspace_id: str) -> int:
    return db.scalar(select(func.count()).select_from(model).where(model.workspace_id == workspace_id)) or 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Safely remove empty duplicate customer workspaces")
    parser.add_argument("email")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm")
    args = parser.parse_args()
    email = args.email.strip().lower()

    with SessionLocal() as db:
        user = db.scalar(select(models.User).where(models.User.email == email))
        if not user:
            raise SystemExit("Customer was not found")
        memberships = list(db.scalars(select(models.WorkspaceMembership).where(models.WorkspaceMembership.user_id == user.id)))
        now = datetime.now(timezone.utc)
        summaries = []
        active_ids = []
        removable = []
        for membership in memberships:
            workspace = membership.workspace
            subscription = db.scalar(select(models.Subscription).where(models.Subscription.workspace_id == workspace.id).order_by(models.Subscription.ends_at.desc()).limit(1))
            ends_at = subscription.ends_at if subscription else None
            if ends_at and ends_at.tzinfo is None:
                ends_at = ends_at.replace(tzinfo=timezone.utc)
            active = bool(subscription and subscription.status == models.SubscriptionStatus.active and ends_at and ends_at > now)
            related = {
                "members": count(db, models.WorkspaceMembership, workspace.id),
                "subscriptions": count(db, models.Subscription, workspace.id),
                "plan_requests": count(db, models.PlanRequest, workspace.id),
                "telegram_accounts": count(db, models.TelegramAccount, workspace.id),
                "telegram_groups": count(db, models.TelegramGroup, workspace.id),
                "campaigns": count(db, models.Campaign, workspace.id),
                "usage_records": count(db, models.AIUsage, workspace.id),
            }
            summaries.append({"id": workspace.id, "name": workspace.name, "active_subscription": active, "related": related})
            if active:
                active_ids.append(workspace.id)
            if not active and related == {"members": 1, "subscriptions": 0, "plan_requests": 0, "telegram_accounts": 0, "telegram_groups": 0, "campaigns": 0, "usage_records": 0}:
                removable.append((membership, workspace))

        print(json.dumps({"email": email, "workspaces": summaries, "empty_duplicates": [workspace.id for _, workspace in removable]}, indent=2))
        if len(active_ids) != 1:
            raise SystemExit("Refusing cleanup: exactly one currently active workspace is required")
        if not removable:
            raise SystemExit("No safely removable empty duplicate workspace was found")
        if not args.apply:
            print(f"Dry run only. Re-run with --apply --confirm {CONFIRMATION} after reviewing the workspace IDs.")
            return
        if args.confirm != CONFIRMATION:
            raise SystemExit(f"Refusing cleanup without --confirm {CONFIRMATION}")

        kept_id = active_ids[0]
        removed_ids = []
        for membership, workspace in removable:
            removed_ids.append(workspace.id)
            db.delete(membership)
            db.flush()
            db.delete(workspace)
        db.add(models.AuditEvent(
            actor="production-maintenance",
            action="customer.empty_duplicate_workspaces_removed",
            target_type="workspace",
            target_id=kept_id,
            metadata_json=json.dumps({"customer_email": email, "removed_workspace_ids": removed_ids}),
        ))
        db.commit()
        print(json.dumps({"status": "complete", "kept_workspace_id": kept_id, "removed_workspace_ids": removed_ids}))


if __name__ == "__main__":
    main()
