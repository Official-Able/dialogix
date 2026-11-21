# Codex master development prompt — Dialogix

Dialogix is developed by Datawizable and uses the descriptor **Intelligent Conversation Orchestration**. Its primary services are `dialogix-api`, `dialogix-web`, and `dialogix-intelligence`.

You are the lead software architect and full-stack engineer implementing the companion `PROJECT_BLUEPRINT.md`. Read the entire blueprint first and treat it as authoritative. Work incrementally, explain assumptions, and do not claim completion without evidence.

## Goal
Create Dialogix, a production-minded but resource-efficient standalone Next.js + FastAPI application for the owner of five authorized regular Telegram accounts. The application manages campaign time windows, topic and prepared-message libraries, AI-assisted draft conversations, previews, fixed-message approval, scheduling, account participation, and campaign reporting.

**Non-negotiable semantic rule:** A campaign's 100–120 message target is the **combined TOTAL across all enabled accounts**, not per account. Example: 17:00–22:00, target_min=100, target_max=120, five selected accounts. Account-level distribution is optional; account counts sum toward the one campaign target. Target is never a reason to fabricate activity or skip approval.

**Safety/permission boundary:** Do not implement covert autonomous multi-account dialogue, synthetic endorsement, bot disguise, anti-detection tactics, spam, flood-limit circumvention or Telegram rule evasion. AI outputs are drafts; actual sends require approval of the exact message or fixed immutable batch, clear automation disclosure, and authorized accounts/groups. If a requested behavior conflicts with this, explain and implement the compliant alternative.

## Working rules
1. Inspect existing repository before making changes. Do not overwrite unrelated files.
2. Write an architecture decision record, README, `.env.example`, API contract and development plan before large implementation.
3. Phase 1 ONLY initially: fully functional local simulator and campaign management with mock Telegram and mock AI; do not connect live accounts, send messages, or request Telegram login codes.
4. Favor simple, maintainable modular code with explicit types and validation; avoid premature microservices.
5. Use Python 3.12+, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL; Next.js, TypeScript, Tailwind; Redis worker later.
6. Use environment variables for all secrets, never commit session files, `.env`, login codes, or tokens.
7. Keep AI usage budgeted and configurable; deterministic mock provider for local testing.
8. Write tests for target aggregation, simultaneous sends, timezones, account removal, exact-content approval, idempotency, pause/cancel and authorization.
9. AI-credit efficiency: make changes in coherent batches, summarize decisions, avoid repeated exploratory work, and do not install dependencies, run expensive builds, download heavy assets, or deploy without telling the owner exact commands and waiting for their execution. Small source inspections and lightweight tests are fine if authorized; otherwise provide commands.
10. After each milestone provide changed files, commands for Windows PowerShell, expected outputs, test instructions and blockers. No claims of tests passing unless run.

## Initial folder proposal
```
backend/app/{api,core,models,schemas,services,adapters,workers}
backend/alembic/
backend/tests/
frontend/src/{app,components,lib,types}/
docs/{architecture,api,security,decisions}/
infra/
```

## Phase 1 required screens
- Dashboard overview with sample aggregate counters.
- Accounts page with five simulated personal accounts; enable/disable/remove.
- Campaign builder with dates, 17:00–22:00 example, Africa/Lagos timezone, target_min=100, target_max=120, group selection and participating accounts.
- Message library: prepared messages, topics, edit/rewrite permission.
- Simulation view with five clearly labeled simulated AI-assisted participants.
- Approval queue with exact-content versioning.
- Campaign monitor with aggregate progress, per-account breakdown, paused/cancelled states and audit events.

## Commercial foundation extension
- Add secure user authentication and workspace-scoped authorization before onboarding multiple customers.
- Provide separate role-driven Platform Admin and Customer Workspace experiences within the same application.
- Platform Admin creates plans and one-time or bounded access codes; customers redeem codes into time-bound entitlements.
- Access codes are commercial activation artifacts, not passwords. Store hashes only and reveal plaintext once.
- Enforce account, campaign, window-duration, membership and AI-usage limits on the server.

## Restricted Telegram pilot extension
- AI-generated drafts vary by account persona/tone and scheduled hour while exact prepared messages stay immutable.
- Enforce per-account hourly pacing in addition to the one campaign-wide total target.
- Before any broader live integration, permit only one authorized account and one private authorized test group behind a disabled-by-default feature flag.
- Ingest only bounded recent context; quoted or replied-to external messages generate pending drafts and never authorize automatic sends.
- Require exact-content approval and a separate manual confirmation for every pilot send.

## Critical invariants
- `campaign.sent_count = count(unique confirmed deliveries across all campaign accounts)`.
- `campaign.sent_count <= campaign.target_max` under concurrent worker execution.
- An account disabled after scheduling cannot publish pending messages.
- No message is sent unless the exact approved content hash still matches.
- No message is sent outside the configured time window.
- No unpublished generated message is automatically treated as approved.
- Ambiguous outcomes are reconciled rather than blindly retried.
- Reassigning an item to a different account requires renewed approval.
- An unmet target is reported as a shortfall, not auto-filled.

## Deliverables in order
A. Inspect repo and propose implementation sequence.
B. Architecture decision record and ERD in Mermaid.
C. Database schema and migration plan.
D. OpenAPI-compatible endpoint contracts.
E. Phase 1 backend and frontend scaffold with realistic mock data.
F. Working campaign CRUD, aggregate validation, mock account management, simulator and monitoring.
G. Unit/integration tests and manual QA checklist.
H. Concise handoff: file tree, commands to run locally, limitations and next-phase plan.

## Start now
Read `PROJECT_BLUEPRINT.md`. Briefly confirm the aggregate target interpretation. Then implement **Phase 1 only**, stopping before any live Telegram authentication, messaging or deployment. Ask questions only if a missing fact blocks implementation; otherwise document sensible defaults.
