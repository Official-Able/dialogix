# Dialogix production-readiness milestones

Deployment remains blocked until Milestones 1–5 are complete and the staging gate passes.

## Milestone 1 — Payment and entitlement integrity

Status: **implemented in source; awaiting the user's local build and test run.**

- Paid access originates only from an independently verified Paystack checkout.
- Match reference, amount, currency and customer email before activation.
- Activate the purchased plan atomically for the intended workspace.
- Prevent administrator access codes from activating paid plans.
- Support upgrades without creating duplicate workspaces.
- Preserve the current plan until upgrade payment succeeds.
- Record the payment source on every paid subscription.
- Make payment processing idempotent and auditable.
- Add customer Profile & Billing, upgrade status and payment history.

Implementation note: paid plans are activated by the verified Paystack webhook itself. Dialogix does not issue a paid-plan activation code. Free Pilot codes remain separate and cannot grant a paid plan.

## Milestone 2 — Identity and application security

Status: **implemented in source; awaiting the user's local build and security test run.**

- Rate-limit login, signup, reset, OTP, support and Telegram authorization.
- Replace browser local-storage tokens with secure server-managed sessions.
- Add session revocation, change-password and sign-out-all-devices controls.
- Enforce workspace roles on every mutation.
- Add security headers, request-size limits and strict production CORS.
- Remove demo credentials, unsafe fallbacks and public API documentation.

Additional controls implemented during this milestone:

- A verified Telegram user ID can be linked to only one Dialogix account across the platform.
- Customer-specific prices are fixed by the administrator before Paystack checkout creation.
- Professional waivers are separate from payment, single-use, expiring, administrator-only and audited.
- Browser authentication uses revocable server-side sessions with HttpOnly cookies and CSRF protection; workspace selection alone remains in local storage.

## Milestone 3 — Durable production infrastructure

Status: **implemented in source; awaiting migration, restart, backup and restore tests.**

- Move production data from SQLite to PostgreSQL.
- Run migrations as a controlled one-shot release task.
- Separate scheduled delivery into a single durable worker.
- Persist pending Telegram authorization outside process memory.
- Add transactional email outbox, retries and failure visibility.
- Add database backups, restore rehearsal, monitoring and structured logs.

Implementation note: the local SQLite volume remains available for development. Production uses the separate `compose.production.yaml` PostgreSQL stack. Existing SQLite data is deliberately not imported automatically.

## Milestone 4 — Product and operations quality

Status: **implemented in source; awaiting responsive, accessibility and operational acceptance tests.**

- Complete the administrator workspace and operational queues.
- Implement plan editing, payment reconciliation and customer detail views.
- Enforce report-retention settings and customer data deletion/export.
- Replace technical/AI-heavy interface wording while retaining required disclosure.
- Complete branded confirmations, loading states and empty states.
- Finish mobile, keyboard, screen-reader and contrast reviews.

Implementation note: legally or financially relevant records are not silently destroyed during personal-data erasure. Dialogix removes direct identifiers and Telegram credentials while retaining pseudonymized payment and campaign records for audit and the configured retention period.

## Milestone 5 — Verification and compliance

Status: **source, test cases, policy drafts and runbooks prepared; execution evidence, legal review and external security checks remain release blockers.**

- Update automated backend, frontend and end-to-end tests.
- Add payment, upgrade, entitlement, restart and concurrency tests.
- Publish Privacy, Terms, Responsible Use, Refund and Retention policies.
- Complete security review and staging penetration checks.
- Exercise backup restoration and rollback.

See `SECURITY_REVIEW.md`, `RELEASE_ACCEPTANCE_CHECKLIST.md`, `ROLLBACK_RUNBOOK.md` and `LOCAL_VALIDATION_COMMANDS.md`. Milestone 5 cannot be marked complete merely because the source files exist.

## Milestone 6 — Staging and controlled launch

- Deploy production-equivalent staging on the VPS.
- Verify DNS, HTTPS, Resend, Paystack test mode, OpenAI and Telegram.
- Run a real multi-account scheduled pilot and restart-recovery test.
- Approve the launch checklist before enabling production payments.
