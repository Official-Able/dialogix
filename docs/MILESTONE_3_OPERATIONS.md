# Milestone 3 durable operations

## Service boundaries

- `dialogix-migrate` is a one-shot release task. API and worker wait for it to finish successfully.
- `dialogix-api` serves HTTP only. It does not execute scheduled Telegram deliveries.
- `dialogix-worker` delivers scheduled messages, sends queued email and runs retention cleanup.
- `postgres` is the durable production database.
- `dialogix-web` serves the customer and administrator interface.

## Durable Telegram authorization

Telegram authorization attempts are encrypted with the configured Fernet key and stored in PostgreSQL for ten minutes. API restarts no longer lose an in-progress code challenge. Successful attempts are marked consumed. Expired attempts are purged automatically.

The Telegram session encryption key must remain stable across API and worker restarts. Losing or changing it invalidates stored Telegram sessions and pending authorization attempts.

## Email outbox

Application transactions add email to `email_outbox`. The worker claims jobs using database row locks, sends through Resend and retries temporary failures with exponential delay. Jobs stop retrying after eight attempts and become visible to administrators through the email-outbox API. A stale worker lock is recoverable after fifteen minutes.

## Scheduling

Only the dedicated worker runs scheduled delivery. A delivery record is committed before contacting Telegram and its draft ID is unique. An uncertain Telegram response is marked ambiguous and is not automatically resent.

## Production database

Production startup rejects SQLite. PostgreSQL connections use health checking, bounded pooling and recycling. Migrations are executed exactly once by the migration service before API and worker startup.

If the PostgreSQL password contains reserved URL characters, percent-encode it in `DIALOGIX_DATABASE_URL`; keep the unencoded value in `POSTGRES_PASSWORD`.

Demo administrators are never created in production. After the first migration, create the initial administrator interactively inside the API image:

```powershell
docker compose --env-file .env.production -f compose.production.yaml run --rm dialogix-api python -m app.provision_admin
```

This command prompts for the email, name and password and does not place the password in shell history.

## Observability

- `/api/v1/health` is the liveness endpoint.
- `/api/v1/health/ready` checks the database and reports failed email jobs.
- HTTP requests emit structured JSON containing request ID, method, path, response status and duration. Request bodies, credentials and secrets are not logged.
- The API returns `X-Request-ID` for support correlation.

## Safety boundary

Do not delete or replace the current SQLite volume. Export/import to PostgreSQL is a separate deployment step requiring record-count checks, payment-entitlement checks and a rollback copy.
