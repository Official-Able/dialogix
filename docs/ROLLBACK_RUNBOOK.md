# Dialogix deployment and rollback runbook

## Before every release

1. Record the current image identifiers and Alembic revision.
2. Create a PostgreSQL custom-format backup and store its SHA-256 checksum off the VPS.
3. Confirm the previous application images remain available.
4. Review migrations for destructive operations.
5. Run the migration service before starting the new API and worker.

## Application-only rollback

Use this when migrations remain backward compatible:

1. Stop the new worker first to prevent scheduled actions during rollback.
2. Restore the previous API and web image tags.
3. Start exactly one previous worker.
4. Verify `/api/v1/health/ready`, login, billing and campaign-monitor reads.
5. Record the rollback reason and request IDs related to the incident.

## Database rollback

Database restoration is destructive and requires an approved maintenance window.

1. Disable checkout and scheduled delivery.
2. Stop API and worker.
3. Preserve a backup of the failed state for investigation.
4. Restore the last verified backup into a new database first.
5. Validate counts and payment entitlements in the restored database.
6. Point API and worker to the restored database.
7. Start API, then one worker, then web.
8. Reconcile Paystack transactions received after the restored backup before reopening payment.

Never restore over the only database copy. Never automatically resend Telegram deliveries whose outcome is ambiguous.

## Verification after rollback

- Administrator OTP login succeeds.
- Customer login and workspace isolation succeed.
- Paid subscriptions still reference paid checkouts.
- No duplicate subscription exists for one checkout.
- Worker heartbeat advances.
- Failed email jobs remain visible.
- Active campaigns show the expected state and no ambiguous delivery is retried.
