# Dialogix security review

Review date: 19 November 2026

Current verdict: **not approved for production payments yet.** All 31 backend tests (including a fresh-database migration gate) and both container builds pass, but PostgreSQL restore, HTTPS staging and live-provider evidence remain outstanding.

## Implemented controls

- Paid entitlements require a matching Paystack-verified checkout, except for audited Professional waivers.
- Session tokens are random, hashed in the database, revocable and stored in HttpOnly cookies.
- Unsafe cookie-authenticated requests require CSRF validation.
- Administrator authentication requires an emailed one-time code.
- Sensitive public routes use durable throttling.
- Workspace mutations require owner or administrator roles.
- Telegram sessions and pending authorization payloads are encrypted.
- A Telegram numeric user ID is globally unique across Dialogix.
- Transactional email uses a durable outbox with bounded retries and operational visibility.
- Production refuses SQLite, demo data, mock AI, weak secrets, insecure cookies, localhost CORS and wildcard hosts.
- API documentation is disabled in production.
- Request-size, trusted-host, CSP, HSTS, frame, MIME and browser-permission protections are configured.
- Logs exclude request bodies, credentials, Telegram sessions and payment secrets.

## Open release blockers

1. The backend test image passes all 31 tests, including migration from an empty database to Alembic head, and both revised non-root images build successfully. VPS staging behavior still requires validation.
2. PostgreSQL migration and rollback have not been rehearsed.
3. A backup has not been restored into a disposable database and validated.
4. Paystack test-mode webhook, replay, mismatch and reconciliation scenarios have not been exercised through HTTPS.
5. Telegram restart recovery and uncertain-delivery reconciliation have not been exercised with authorized test accounts.
6. Reverse-proxy TLS, request limits, timeouts and forwarded-header trust have not been reviewed on the VPS.
7. The legal pages require review by qualified counsel before launch.
8. Dependency vulnerability, container image and external penetration scans have not been completed.
9. Mobile, keyboard and screen-reader acceptance testing still requires real-device evidence.

## Required secret handling

- Store `.env.production` only on the VPS with restricted file permissions.
- Never commit or paste Paystack, OpenAI, Resend, Telegram or database secrets into support messages or logs.
- Use different Paystack test and live keys and confirm the active mode before enabling checkout.
- Back up the Telegram Fernet key separately. Rotating it without a migration invalidates stored Telegram sessions.
- Rotate the Dialogix authentication secret through a planned all-session logout.

## Payment threat checks

- Webhooks must have a valid signature.
- Dialogix must independently retrieve the Paystack transaction.
- Status, reference, amount, currency and customer email must all match.
- Duplicate events must create only one subscription.
- An unmatched event must not change checkout, request or subscription state.
- Administrator reconciliation must use the same verified activation path and cannot force success.
- Erasure cancels pending checkouts before pseudonymizing customer identifiers.

## Telegram threat checks

- Only verified Telegram identities may become connected.
- The same Telegram user ID cannot be linked twice.
- Pending authorization expires after ten minutes and remains encrypted at rest.
- Groups require explicit authorization, common membership and visible assistance disclosure.
- Ambiguous sends must not be retried automatically.

Production approval requires every blocker above to be resolved or explicitly accepted in a signed release record.
