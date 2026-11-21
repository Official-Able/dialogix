# ADR 0001: Phase 1 modular monolith

- Status: Accepted
- Date: 2026-11-17

## Context

Dialogix needs campaign, account, library, approval, simulation, and monitoring workflows while preserving a path to PostgreSQL, background jobs, model providers, and an authorized Telegram adapter.

## Decision

Use a modular monolith: `dialogix-api` (FastAPI, Pydantic, SQLAlchemy, Alembic), `dialogix-web` (Next.js, TypeScript, Tailwind), and an in-process deterministic `dialogix-intelligence` mock. SQLite is the zero-service local default; the same ORM schema supports PostgreSQL. Account and delivery adapters are interfaces, and no live Telegram implementation exists in Phase 1.

Redis and a worker are deferred to Phase 3. This avoids an idle infrastructure dependency while all Phase 1 work is synchronous simulation and CRUD.

## Consequences

- Fast local onboarding and deterministic tests.
- Service boundaries remain explicit without premature network services.
- PostgreSQL-specific locking and concurrent delivery reservations must be implemented and proven before real scheduling.
- Authentication is represented by a local development actor in Phase 1; production RBAC is not yet complete.

## ERD

```mermaid
erDiagram
  WORKSPACE ||--o{ TELEGRAM_ACCOUNT : owns
  WORKSPACE ||--o{ TELEGRAM_GROUP : registers
  WORKSPACE ||--o{ CAMPAIGN : contains
  TELEGRAM_GROUP ||--o{ CAMPAIGN : hosts
  CAMPAIGN ||--o{ CAMPAIGN_ACCOUNT : selects
  TELEGRAM_ACCOUNT ||--o{ CAMPAIGN_ACCOUNT : participates
  CAMPAIGN ||--o{ TOPIC : defines
  CAMPAIGN ||--o{ SOURCE_MESSAGE : provides
  CAMPAIGN ||--o{ DRAFT_MESSAGE : simulates
  TELEGRAM_ACCOUNT ||--o{ DRAFT_MESSAGE : speaks_as
  DRAFT_MESSAGE ||--o| APPROVAL : exact_version
  CAMPAIGN ||--o{ AUDIT_EVENT : records
```

