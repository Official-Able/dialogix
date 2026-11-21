# Dialogix

**Intelligent Conversation Orchestration**, developed by Datawizable.

Dialogix is a modular AI Conversation Management Platform. The current restricted pilot supports simulated planning plus explicitly authorized Telegram accounts and groups, fixed-message approval, scheduled delivery, reporting, commercial onboarding, and Paystack checkout. AI assistance must remain disclosed; account and group authorization, exact-content approval, timing, rate and campaign limits are enforced before delivery.

The campaign target is shared: `target_min=100` and `target_max=120` means 100–120 messages total across all participating accounts.

## Phase 1 features

- FastAPI service (`dialogix-api`) with SQLAlchemy models and Alembic migration
- Campaign CRUD and lifecycle controls
- Five seeded simulated accounts with enable, disable, and remove actions
- Per-campaign topics and prepared message library
- Deterministic conversation planning (`dialogix-intelligence` mock provider)
- Exact-content approval and aggregate campaign metrics
- Next.js dashboard (`dialogix-web`) for all Phase 1 workflows
- SQLite local development by default; PostgreSQL-ready configuration
- Audit trail for material state changes
- Multi-tenant authentication and workspace isolation
- Platform Admin and Customer Workspace interfaces
- Plans, hashed access codes, subscriptions and server-side entitlement limits
- Resend-backed email verification and plan-request approval
- OpenAI Responses API adapter for contextual live-pilot drafts

## Recommended: run everything with Docker

Prerequisite: Docker Desktop with Linux containers enabled.

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix
docker compose up --build
```

The first run builds both services, applies the database migration, seeds the five simulated accounts and sample campaign, and starts:

- Dialogix web: http://localhost:3073
- Dialogix API: http://localhost:8073
- Interactive API docs: http://localhost:8073/docs

Local development sign-ins use values from `.env` or the Compose defaults:

- Platform Admin: `admin@datawizable.com` / `ChangeMe-Dialogix-2026!`
- Customer Workspace: `owner@dialogix.local` / `ChangeMe-Customer-2026!`

Change the passwords and `DIALOGIX_AUTH_SECRET` before any shared or production deployment.

For real onboarding, configure `RESEND_API_KEY` and `DIALOGIX_RESEND_FROM_EMAIL` in `.env`. For real contextual AI drafts, configure `OPENAI_API_KEY`, set `DIALOGIX_MOCK_AI=false`, and choose `DIALOGIX_OPENAI_MODEL`. Secrets are passed only to `dialogix-api`.

Subsequent starts do not need a rebuild:

```powershell
docker compose up
```

Stop the stack while preserving demo data:

```powershell
docker compose down
```

Run the backend tests in a disposable container:

```powershell
docker compose run --rm dialogix-api sh -c "python -m pip install -e '.[dev]' && pytest"
```

## Native local setup (optional)

Prerequisites: Python 3.12+, Node.js 20+, and npm. PostgreSQL is optional for Phase 1 because local development defaults to SQLite.

```powershell
Copy-Item .env.example .env

Set-Location backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8000
```

In a second PowerShell window:

```powershell
Set-Location frontend
Copy-Item .env.local.example .env.local
npm install
npm run dev
```

Open http://localhost:3000. API docs are at http://localhost:8000/docs.

## Test and quality commands

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
pytest
ruff check app tests

Set-Location ..\frontend
npm run lint
npm run typecheck
npm run build
```

See `docs/DEVELOPMENT_PLAN.md`, `docs/api/openapi-phase1.md`, and `docs/QA_CHECKLIST.md`.

## Boundaries

Phase 1 uses only simulated accounts and deterministic mock content. Live Telegram authorization, sending, AI provider calls, background workers, and deployment are deliberately deferred. Generated content is always labeled AI-assisted and never implicitly approved.

An optional restricted single-account Telegram pilot is now scaffolded behind `DIALOGIX_TELEGRAM_ENABLED=false`. It supports encrypted MTProto authorization, explicit group authorization, bounded recent-context sync, contextual reply drafts, exact approval and manually confirmed sending. Read `docs/security/RESTRICTED_TELEGRAM_PILOT.md` before enabling it.
## Current customer workflow

1. Register, verify email, select a priced plan, and submit a workspace request.
2. The configured Datawizable administrator receives an email notification.
3. Admin approval initializes a Paystack checkout and emails the hosted payment link.
4. Paystack calls `POST /api/v1/payments/paystack/webhook`. Dialogix verifies the HMAC signature, then independently verifies the transaction and matches its reference, amount, currency, and customer email.
5. A successful, idempotently processed payment creates a single-use access code and emails it to the customer.
6. The customer redeems the code and enters the guided workspace.

Platform administrators must complete password authentication and a six-digit emailed OTP before receiving an access token.

## Paystack configuration

Set these only in `.env`; never commit real values:

```env
PAYSTACK_SECRET_KEY=
PAYSTACK_PUBLIC_KEY=
PAYSTACK_WEBHOOK_SECRET=
DIALOGIX_ADMIN_NOTIFICATION_EMAIL=
DIALOGIX_PUBLIC_WEB_URL=http://localhost:3073
```

Configure the Paystack webhook as:

```text
https://dialogix.datawizable.com/api/v1/payments/paystack/webhook
```

For production, `DIALOGIX_PUBLIC_WEB_URL` should be `https://dialogix.datawizable.com`. HTTPS and a public webhook are required for the live payment flow.

## Installable application

The frontend includes a web manifest, app icon, theme metadata, and a network-first service worker. On a production HTTPS domain, supported browsers can install Dialogix from the browser’s install-app control.

## Production deployment

The production stack uses PostgreSQL, a dedicated migration task, API, durable worker and web containers behind an HTTPS reverse proxy. Follow [docs/VPS_DEPLOYMENT.md](docs/VPS_DEPLOYMENT.md); do not expose ports 3073, 8073 or PostgreSQL publicly, and do not enable live Paystack or Telegram delivery before the release acceptance gates pass.
