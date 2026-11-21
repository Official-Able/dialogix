# Dialogix payment and entitlement security

## Rule

A paid Dialogix plan is usable only when its subscription references a Paystack checkout whose status is `paid`. The sole exception is an explicit, audited, single-use and expiring administrator waiver restricted to the Professional plan.

## Activation sequence

1. A verified customer requests a paid plan for an existing workspace.
2. A platform administrator sets the payable amount and currency.
3. The backend creates a unique Paystack checkout and stores its reference, amount, currency, customer email and target plan request.
4. The customer pays on Paystack's hosted checkout.
5. Dialogix accepts only a correctly signed `charge.success` webhook.
6. The backend independently retrieves the transaction from Paystack and matches status, reference, amount, currency and customer email.
7. In one database transaction, Dialogix expires the previous active subscription, creates the purchased subscription, marks the checkout paid and records an audit event.
8. The customer receives an activation confirmation. No paid activation code is created.

## Failure behavior

- An unsigned or incorrectly signed webhook is rejected.
- A mismatch in amount, currency, reference or email does not activate a plan.
- Free Pilot codes cannot activate paid plans, and Professional waiver codes cannot activate any other plan.
- Replayed processed webhooks are idempotent.
- The current plan stays active while an upgrade is awaiting payment.
- If payment-link email delivery fails, the checkout remains pending and an administrator can resend the same checkout link.
- If activation email delivery fails, the paid entitlement remains valid and the webhook retry can resend the confirmation.

## Operational requirements

- Keep `PAYSTACK_SECRET_KEY` and `PAYSTACK_WEBHOOK_SECRET` server-side only.
- Never place Paystack secret values in frontend environment variables, logs or support tickets.
- Use Paystack test mode in staging and live keys only after the staging payment tests pass.
- Reconcile Paystack transactions against Dialogix payment checkouts before launch and periodically after launch.
