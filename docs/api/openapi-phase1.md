# Phase 1 API contract

All routes are under `/api/v1`. FastAPI publishes the executable OpenAPI document at `/openapi.json` and interactive docs at `/docs`.

Customer routes require `Authorization: Bearer <token>` and `X-Workspace-ID: <workspace-id>`. Platform administration routes require a platform-admin token.

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Service health |
| POST | `/auth/login` | Authenticate a user |
| POST | `/auth/signup` | Create an unverified customer account and email an OTP |
| POST | `/auth/verify-email` | Verify the six-digit, single-use email code |
| POST | `/auth/resend-verification` | Request another code subject to cooldown |
| POST | `/auth/register` | Create a workspace by redeeming an access code |
| GET | `/auth/me` | Current user, memberships and subscription |
| POST | `/auth/workspaces/{id}/redeem` | Activate or extend a workspace plan |
| GET/POST | `/admin/plans` | List or create commercial plans |
| GET/POST | `/admin/access-codes` | List masked codes or create a new code |
| POST | `/admin/access-codes/{id}/revoke` | Revoke an unused code |
| GET | `/admin/users` | List platform users |
| POST | `/admin/users/{id}/{suspend|activate}` | Manage user access |
| GET | `/admin/workspaces` | List customer workspaces and subscriptions |
| GET | `/plans` | Public active plan catalog |
| GET/POST | `/plan-requests` | Customer plan-request status or submission |
| GET | `/admin/plan-requests` | Datawizable approval queue |
| POST | `/admin/plan-requests/{id}/{approve|reject}` | Decide request; approval emails a one-use code |
| POST | `/telegram/connect/start` | Start restricted MTProto authorization; pilot flag required |
| POST | `/telegram/connect/verify` | Verify ownership and store an encrypted session |
| GET | `/telegram/accounts/{id}/groups` | List groups visible to the connected account |
| POST | `/telegram/groups/authorize` | Authorize a private test group with disclosure |
| POST | `/telegram/pilot/context/sync` | Read a bounded set of recent test-group messages |
| POST | `/telegram/pilot/context/{id}/draft` | Create an unapproved contextual reply draft |
| POST | `/telegram/pilot/send` | Manually send one exact approved pilot draft |
| POST | `/telegram/accounts/{id}/disconnect` | Remove the locally encrypted account session |
| GET | `/bootstrap` | Workspace, group, account, and campaign UI bootstrap |
| GET/POST | `/accounts` | List/create simulated accounts |
| PATCH | `/accounts/{id}` | Update simulated account metadata/status |
| POST | `/accounts/{id}/enable` | Enable a simulated account |
| POST | `/accounts/{id}/disable` | Disable and remove participation from future simulation |
| DELETE | `/accounts/{id}` | Soft-remove a simulated account |
| GET/POST | `/campaigns` | List/create campaigns |
| GET/PATCH | `/campaigns/{id}` | Read/update campaign |
| POST | `/campaigns/{id}/{ready|activate|pause|resume|cancel}` | Validated state transition |
| GET/POST | `/campaigns/{id}/topics` | Campaign topics |
| GET/POST | `/campaigns/{id}/messages` | Prepared-message library |
| POST | `/campaigns/{id}/simulate` | Replace unreviewed drafts with a deterministic bounded plan |
| GET | `/campaigns/{id}/drafts` | Simulation and approval queue |
| POST | `/drafts/{id}/{approve|reject}` | Review exact content version |
| GET | `/campaigns/{id}/metrics` | Aggregate and per-account counts |
| GET | `/campaigns/{id}/audit-events` | Campaign audit trail |

Mutations return `400/409/422` for invariant or state conflicts. The simulator never publishes, never marks content approved, and caps requested draft count at the campaign-wide `target_max`.

