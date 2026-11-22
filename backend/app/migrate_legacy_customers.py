"""Import customer identities from a legacy Dialogix SQLite database.

This intentionally does not migrate subscriptions, payments, access codes,
Telegram sessions, campaigns, messages, or usage. Production entitlements must
still be granted through the production commercial workflow.
"""

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app import models
from app.core.database import SessionLocal


CONFIRMATION = "IMPORT-IDENTITIES-ONLY"


def parse_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def read_customers(source: Path, requested_emails: set[str]) -> list[dict]:
    if source.suffix.lower() == ".json":
        payload = json.loads(source.read_text(encoding="utf-8"))
        rows = payload.get("customers", [])
        required = {"email", "display_name", "password_hash", "is_active", "email_verified_at", "created_at", "workspace_name", "role"}
        if not isinstance(rows, list) or any(not isinstance(row, dict) or not required.issubset(row) for row in rows):
            raise SystemExit("Customer export has an invalid structure")
        customers = []
        for row in rows:
            email = row["email"].strip().lower()
            if not requested_emails or email in requested_emails:
                customers.append(row)
        return customers
    connection = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            """
            SELECT u.email, u.display_name, u.password_hash, u.is_active,
                   u.email_verified_at, u.created_at,
                   w.name AS workspace_name, m.role
              FROM users u
              JOIN workspace_members m ON m.user_id = u.id
              JOIN workspaces w ON w.id = m.workspace_id
             WHERE u.is_platform_admin = 0
               AND u.email NOT LIKE '%@dialogix.local'
             ORDER BY u.email
            """
        ).fetchall()
    finally:
        connection.close()
    customers = []
    for row in rows:
        email = row["email"].strip().lower()
        if requested_emails and email not in requested_emails:
            continue
        customers.append(dict(row))
    return customers


def main() -> None:
    parser = argparse.ArgumentParser(description="Safely migrate legacy Dialogix customer identities")
    parser.add_argument("source", type=Path, help="Read-only legacy SQLite database")
    parser.add_argument("--email", action="append", default=[], help="Limit import to an email; may be repeated")
    parser.add_argument("--export-json", type=Path, help="Create a minimal customer export instead of accessing the target database")
    parser.add_argument("--apply", action="store_true", help="Write the displayed identities and workspaces")
    parser.add_argument("--confirm", help=f"Required with --apply: {CONFIRMATION}")
    args = parser.parse_args()

    if not args.source.is_file():
        raise SystemExit(f"Source database does not exist: {args.source}")
    requested = {item.strip().lower() for item in args.email}
    customers = read_customers(args.source.resolve(), requested)
    if not customers:
        raise SystemExit("No eligible customer identities were found")

    if args.export_json:
        destination = args.export_json.resolve()
        destination.write_text(json.dumps({"format": "dialogix-customer-identities-v1", "customers": customers}, indent=2), encoding="utf-8")
        print(json.dumps({"status": "exported", "customers": len(customers), "destination": str(destination)}))
        print("The export contains password hashes and personal data. Transfer it securely and delete it after import.")
        return

    preview = [
        {
            "email": item["email"],
            "display_name": item["display_name"],
            "workspace": item["workspace_name"],
            "role": item["role"],
            "verified": bool(item["email_verified_at"]),
        }
        for item in customers
    ]
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "customers": preview}, indent=2))
    if not args.apply:
        print(f"Dry run only. Re-run with --apply --confirm {CONFIRMATION} after reviewing this list.")
        return
    if args.confirm != CONFIRMATION:
        raise SystemExit(f"Refusing to write without --confirm {CONFIRMATION}")

    imported = 0
    skipped = 0
    with SessionLocal() as db:
        try:
            for item in customers:
                email = item["email"].strip().lower()
                if db.scalar(select(models.User).where(models.User.email == email)):
                    print(f"SKIP existing customer: {email}")
                    skipped += 1
                    continue
                user = models.User(
                    email=email,
                    display_name=item["display_name"].strip(),
                    password_hash=item["password_hash"],
                    is_active=bool(item["is_active"]),
                    email_verified_at=parse_datetime(item["email_verified_at"]),
                    created_at=parse_datetime(item["created_at"]) or datetime.now(timezone.utc),
                )
                workspace = models.Workspace(name=item["workspace_name"].strip())
                db.add_all([user, workspace])
                db.flush()
                role = models.MembershipRole(item["role"])
                db.add(models.WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role=role))
                db.add(models.AuditEvent(
                    actor="production-migration",
                    action="customer.identity_imported",
                    target_type="user",
                    target_id=user.id,
                    metadata_json=json.dumps({"email": email, "workspace_id": workspace.id, "scope": "identity_and_workspace_only"}),
                ))
                imported += 1
            db.commit()
        except Exception:
            db.rollback()
            raise
    print(json.dumps({"status": "complete", "imported": imported, "skipped": skipped}))


if __name__ == "__main__":
    main()
