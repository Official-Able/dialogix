# Dialogix development plan

## Phase 1 (current)

1. Establish the modular monolith, configuration, contracts, schema, migration, and demo seed.
2. Implement campaign and simulated account management.
3. Implement message library, deterministic simulator, exact-content approval, metrics, and audit events.
4. Provide a responsive administration UI and focused tests.

## Deferred

- Phase 2: provider-backed AI drafts, context memory, immutable batch approvals, budgets.
- Phase 3: Redis worker, deterministic scheduling, reservations, retries, reconciliation.
- Phase 4: one authorized Telegram account behind a disabled-by-default feature flag and compliance review.
- Phase 5: production deployment, observability, backup/restore, security review.

## Defaults

One seeded workspace, one simulated group, five simulated accounts, Africa/Lagos timezone, and a 17:00–22:00 campaign with a combined 100–120 message target.

