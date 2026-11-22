# Dialogix release acceptance checklist

No production payment or Telegram delivery should be enabled until every required item is checked and evidence is saved.

## Build and automated tests

- [x] Backend image builds without dependency conflicts (validated 21 November 2026).
- [x] Frontend lint, typecheck and production build pass (validated 21 November 2026).
- [x] Backend test suite passes, including a fresh-database migration to Alembic head (31 tests, 22 November 2026).
- [ ] Migration upgrades a fresh PostgreSQL database to head.
- [ ] Migration upgrades a representative restored database to head.
- [ ] API, worker and web start without automatic duplicate migrations.

## Security

- [ ] No development secret or demo credential is present.
- [ ] HTTPS and HSTS are verified.
- [ ] Production CORS and allowed hosts are exact.
- [ ] Cookies are Secure, HttpOnly where appropriate and SameSite=Lax.
- [ ] CSRF, throttling, logout-all and administrator OTP are exercised.
- [ ] Dependency and container vulnerability scans are reviewed.
- [ ] External security test findings are resolved or accepted.

## Payments

- [ ] Successful Paystack test payment activates exactly one subscription.
- [ ] Wrong amount, currency, email and reference do not activate.
- [ ] Replayed webhook is idempotent.
- [ ] Administrator reconciliation cannot force an unmatched payment.
- [ ] Customer-specific price is preserved.
- [ ] Professional waiver works once, expires and cannot unlock another plan.
- [ ] Refund support process and Paystack records are verified.

## Telegram and campaigns

- [ ] Two or more authorized test accounts connect and survive API restart.
- [ ] Duplicate Telegram identity is rejected across workspaces.
- [ ] Common group membership is verified for all selected accounts.
- [ ] Preview, editing, approval and scheduling work on mobile and desktop.
- [ ] Replies, mentions, emoji-only reactions and varied message lengths appear naturally.
- [ ] Worker restart resumes only unsent scheduled drafts.
- [ ] Ambiguous delivery is blocked from automatic retry.
- [ ] Pause, resume, cancel, report and retention behavior are verified.

## Operations and recovery

- [ ] Email retry and failed-email visibility are verified.
- [ ] Support notification reaches the administrator inbox.
- [ ] PostgreSQL backup is created and checksum recorded.
- [ ] Backup is restored into a disposable database.
- [ ] Restored counts, subscriptions, payments and campaigns match.
- [ ] Application rollback is rehearsed.
- [ ] Monitoring alerts for API, worker, database, disk and TLS are configured.

## Product and compliance

- [ ] Privacy, Terms, Responsible Use and Refund pages receive legal review.
- [ ] Data export excludes credentials and secret references.
- [ ] Erasure cancels pending checkout and removes Telegram credentials.
- [ ] Keyboard, screen reader, contrast and reduced-motion checks pass.
- [ ] Datawizable approves the final staging pilot.
