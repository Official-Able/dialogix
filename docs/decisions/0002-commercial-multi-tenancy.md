# ADR 0002: Commercial multi-tenant foundation

- Status: Accepted
- Date: 2026-11-17

## Decision

Dialogix uses one application with two role-driven interfaces:

1. Datawizable Platform Admin manages plans, customers, workspaces and access codes.
2. Customer Workspace manages authorized accounts, campaigns, simulations and reviews.

Users authenticate independently of access codes. An access code is a hashed, revocable commercial entitlement which redeems into a time-bound workspace subscription. It is never a login credential. Every customer resource remains scoped to a workspace membership and every object lookup verifies the active workspace.

## Initial entitlements

Plans control duration, connected-account count, active campaigns, maximum campaign-window hours, workspace members and monthly AI draft allowance. Enforcement is server-side. The seeded Professional development plan permits five accounts, three active campaigns, six-hour windows, five members and 10,000 monthly drafts.

## Security consequences

- Passwords use Argon2 through `pwdlib`.
- Access codes are generated with cryptographic randomness and stored only as SHA-256 hashes.
- The plaintext access code is returned only once at creation.
- Signed access tokens are short-lived and workspace membership is checked per request.
- Production must provide a unique `DIALOGIX_AUTH_SECRET` and non-default seed credentials.
- Payment processing and live Telegram authorization remain out of scope for this milestone.

