# Dialogix — Intelligent Conversation Orchestration
## Project blueprint — v1.1 | 17 November 2026

**Product:** Dialogix  
**Company:** Datawizable  
**Category:** AI Conversation Management Platform  
**Initial integration:** Telegram  
**Services:** `dialogix-api`, `dialogix-web`, `dialogix-intelligence`

### 1. Purpose and operating boundaries
Build Dialogix, a standalone web application for the owner of five **regular Telegram user accounts** to manage topic-driven group discussions, prepared messages, AI-assisted drafts, review, scheduling, and reporting. It must not fabricate apparently independent grassroots engagement: AI-assisted contributions must be clearly disclosed, and there is no autonomous undisclosed multi-account conversation generation or quota-filling. Only authorized groups, accounts and compliant publishing workflows are supported.

### 2. Definitive business requirements
- Five initial user accounts; architecture supports more. Each can be added, connected, paused, disconnected, or removed.
- Campaign has `starts_at`, `ends_at`, IANA `timezone` (default `Africa/Lagos`), target minimum and maximum, selected group, and selected account IDs.
- Example: 17:00–22:00; **100–120 messages TOTAL across all enabled accounts**. This is never per-account. Target is a planning goal, not a requirement to generate messages.
- A campaign has its own message library: exact prepared messages, topic prompts, supporting facts, constraints and allowed rewrite settings.
- Hybrid mode produces AI draft responses and follow-ups from allowed context. Exact prepared messages must remain unchanged unless explicitly marked editable.
- Preview entire proposed discussion; edit, approve/reject individually, or approve a bounded immutable batch. No approval of open-ended future generations.
- Schedule and publish only reviewed messages, using authorized personal-account integrations where Telegram policies and permissions allow. Disclose AI assistance to the group appropriately.
- Remove an account mid-campaign: immediately stop its queued posts; previously approved items return to review rather than silently reallocating.
- Pause/resume/stop campaign; monitor posted, pending, failed, skipped and approved counts.

### 3. User journeys
**Setup:** Admin creates workspace, registers a Telegram group, connects an account using official authorization, verifies group permissions, enables disclosure settings.
**Campaign:** Admin sets time window, combined target, selected accounts, message inputs, then generates draft plan.
**Review:** Admin previews, edits and approves specific messages. Scheduler only handles approved, fixed content.
**Execution:** Worker validates campaign and account state, scheduled time, authorization, disclosure, group and remaining global quota immediately before publishing.
**Interruption:** New group activity or manual pause can suspend further scheduled content; AI may suggest a new draft, but never publish it without approval.
**Removal:** Disabling an account cancels its pending jobs and invalidates its pending approvals for reassignment.

### 4. Architecture
- Frontend (`dialogix-web`): Next.js + TypeScript + Tailwind CSS; responsive admin UI.
- API (`dialogix-api`): FastAPI + Pydantic; RBAC and workspace authorization.
- Persistence: PostgreSQL + SQLAlchemy + Alembic.
- Jobs: Redis + worker (RQ/Celery/Arq, choose one and document tradeoffs).
- AI (`dialogix-intelligence`): model-provider adapter, structured draft output, cost caps, prompt/version tracking.
- Telegram: isolated adapter using maintained MTProto client (e.g. Telethon) **only for authorized, policy-compliant user-account functions**; no BotFather login for personal accounts; no session export in logs; no account farming, stealth or restriction evasion.
- Hosting: Docker Compose on Ubuntu VPS, Nginx TLS reverse proxy; dev environment runs without Telegram or paid AI API.

### 5. Component contracts
**Campaign service:** validate windows, target range, timezone, membership; state machine `draft -> ready -> active -> paused -> completed/cancelled`; atomic quota enforcement.
**Message library:** content, provenance (`prepared`, `ai_draft`), immutable source, rewrite permission, tags.
**AI orchestrator:** context retrieval, role/task prompts, grounded responses, repetition check, disclosure metadata; return drafts only.
**Approval service:** content hash, reviewer ID, approved version, expiration, batch ID; editing after approval revokes approval.
**Scheduler:** fixed approved items only; no send when account/group/campaign state changes; idempotency keys and retry policies.
**Telegram adapter:** capability checks, login flow, session encryption, send status, Telegram flood-wait compliance, disconnect/revoke.
**Analytics:** aggregate campaign counts, account contributions, errors, no deceptive engagement scoring.

### 6. Suggested data model
`users`, `workspaces`, `workspace_members`, `telegram_accounts`, `telegram_groups`, `group_memberships`, `campaigns`, `campaign_accounts`, `topics`, `source_messages`, `conversation_events`, `draft_messages`, `approvals`, `approved_batches`, `scheduled_messages`, `delivery_attempts`, `audit_events`, `ai_usage`.

Important fields:
- `campaigns`: `id`, `group_id`, `start_at_utc`, `end_at_utc`, `timezone`, `target_min`, `target_max`, `state`, `created_by`, `version`.
- `telegram_accounts`: `id`, `owner_id`, `display_name`, `status`, `encrypted_session_ref`, `last_verified_at`.
- `draft_messages`: `id`, `campaign_id`, `account_id`, `body`, `origin`, `source_message_id`, `context_version`, `status`, `content_hash`.
- `scheduled_messages`: `id`, `campaign_id`, `account_id`, `approved_draft_id`, `scheduled_at_utc`, `state`, `idempotency_key`.
- `delivery_attempts`: `id`, `scheduled_message_id`, `attempt`, `telegram_message_id`, `outcome`, `error_code`, `created_at`.
- `audit_events`: actor, action, target, timestamp, minimal redacted metadata.

### 7. Global target logic
`target_min` and `target_max` are **campaign-wide**. Use successful sends across all accounts as the delivered count; failed, pending, drafts and approvals do not count as delivered. Before sending, lock campaign/quota row or use equivalent transaction-safe reservation to ensure concurrent workers cannot exceed `target_max`. Count confirmed sends once, keyed by unique message/attempt identifiers. On ambiguous Telegram outcomes, reconcile rather than blindly retry. A target does not override review, relevance, group permissions, flood waits, or posting policy. If the target cannot be met, report shortfall.

### 8. Example API surface
- `POST /api/v1/campaigns`, `GET /api/v1/campaigns/{id}`, `PATCH /api/v1/campaigns/{id}`
- `POST /api/v1/campaigns/{id}/simulate`, `POST /api/v1/campaigns/{id}/drafts`
- `POST /api/v1/drafts/{id}/approve`, `POST /api/v1/drafts/{id}/reject`
- `POST /api/v1/approval-batches`, `POST /api/v1/campaigns/{id}/schedule`
- `POST /api/v1/campaigns/{id}/pause`, `/resume`, `/cancel`
- `GET /api/v1/campaigns/{id}/metrics`, `GET /api/v1/audit-events`
- `POST /api/v1/accounts/{id}/disable`, `/disconnect`; account authorization via protected adapter routes.
All writes validate authorization, CSRF/session security where applicable, input schemas, and auditability.

### 9. UI screens
Overview; Account Connections; Telegram Groups; Campaign Builder; Message Library; AI Draft Studio; Conversation Simulator; Approval Queue; Calendar/Timeline; Live Campaign Monitor; Audit & Settings. Include clear labels distinguishing AI-assisted vs user-authored content and simulation vs live posting.

### 10. Security, privacy and compliance
Encrypt Telegram sessions at rest, store keys separately, mask identifiers, protect login codes and 2FA, never print session strings, require explicit consent for connected accounts, minimize retained group data, set retention controls, enforce RBAC, HTTPS, rate limits and audit trails. Respect Telegram terms and group rules. No evasion of anti-spam controls, hidden automation, synthetic endorsement, impersonation or stealth detection avoidance. Do not claim the Telegram personal-account integration is officially supported by Bot API.

### 11. Development phases
**Phase 0:** repository audit, architecture decision record, threat model, API contracts, DB schema.
**Phase 1:** backend/frontend scaffold, migrations, seeded fake data, campaign CRUD, account enable/disable (mock), message library, simulator, aggregate metrics, tests. No real Telegram connection.
**Phase 2:** AI draft adapter, context memory, review and immutable batch approval, usage budgets, test fixtures.
**Phase 3:** deterministic scheduler, idempotent job handling, pause/cancel/reassignment safety, dry-run worker.
**Phase 4:** single-account authorized Telegram adapter behind feature flag, verification, restricted pilot, manual approval; expand only after compliance review.
**Phase 5:** monitoring, backup/restore, deployment, documentation and security review.

### 12. Acceptance criteria
1. 100–120 means aggregate across selected accounts, never per-account.
2. Concurrency tests prove no more than 120 confirmed posts in example campaign.
3. Disabling an account prevents future sends from that account.
4. No AI draft can be sent without approval of that exact content version.
5. No posting occurs outside the window or after campaign pause/cancel.
6. Duplicate and uncertain-outcome handling prevents blind retries.
7. Simulated mode works offline with mock AI and mock Telegram.
8. All important state transitions have audit entries.
9. Credentials and sessions never appear in logs or client payloads.
10. UI explicitly labels AI-assisted contributions and transparent automation.

### 13. Out of scope
Autonomous undisclosed five-person conversations; forced engagement quotas; stealth/human-impersonation features; spam; Telegram restriction bypass; purchasing or creating bulk accounts; covert manipulation of groups.

### 14. Commercial multi-tenant requirements
- Dialogix has two role-driven experiences: Datawizable Platform Admin and Customer Workspace.
- Platform administrators manage customers, workspaces, plans, access codes, suspensions and aggregate usage.
- Customers authenticate normally, then redeem a Datawizable-issued access code to activate or extend a workspace plan.
- Access codes are random, hashed, revocable, expirable and redemption-limited. They grant entitlements and never replace authentication.
- Plan entitlements include subscription days, connected-account count, active campaigns, maximum campaign-window duration, workspace members and monthly AI drafts.
- Every resource is workspace-scoped and every request verifies membership to prevent cross-customer data access.
- Conversation tone controls, reply/quote relationships and external group-message context are planned extensions. External messages may update context and produce reviewable drafts, but never authorize automatic posting.

### 15. Conversation variation and restricted pilot
- AI-generated drafts vary by account persona/tone and scheduled hour; each account has an explicit hourly message limit. These controls are for relevance and pacing, not for disguising automation.
- Exact prepared messages remain unchanged even when general variation is enabled.
- A bounded recent-message sync may ingest minimal context from an authorized group. Contextual replies retain the Telegram reply relationship and enter review as unapproved drafts.
- The first live test is limited to one authorized account, one private authorized group, a short campaign window (approximately ten minutes), visible AI-assistance disclosure and manually confirmed exact-message sends.
- Telegram authorization sessions are encrypted at rest. Login codes, passwords, API hashes and session strings are never logged or returned after verification.
- Flood waits are honored and ambiguous outcomes are not blindly retried.

### 16. Verified customer onboarding
- Customer creation uses email and password followed by a six-digit Resend verification code.
- Verification codes are hashed, single-use, expire after ten minutes, allow at most five attempts and have a resend cooldown.
- Verified customers log in, select an active plan and submit a workspace access request.
- Datawizable Platform Admin approves or rejects the request. Approval creates a single-use plan access code and emails it to the verified customer.
- The customer redeems the access code to activate the time-bound subscription and enter guided onboarding.
- Access codes remain commercial entitlements, not login credentials. Resend and OpenAI credentials are server-only.
- OpenAI contextual drafts use the Responses API through a provider adapter with configurable model, output cap, prompt version and token-usage records.
