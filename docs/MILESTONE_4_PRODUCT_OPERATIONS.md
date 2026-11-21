# Milestone 4 product and operations quality

## Administrator workspace

The administrator interface now separates customer operations, payments, plans, email delivery, privacy requests and support. Operational APIs provide workspace details including members, subscriptions, connected accounts, usage and campaigns.

Plans can be edited without rewriting historical payment records. Changes to allowances affect subsequent entitlement checks; customer-specific payable prices remain attached to individual payment checkouts.

## Payment reconciliation

An administrator can ask Dialogix to reconcile a checkout. Dialogix retrieves the transaction directly from Paystack and again matches reference, status, amount, currency and customer email. The control cannot manually force a checkout to paid. A successful reconciliation uses the same entitlement activation function as a verified webhook and records an audit event.

## Reports and retention

When a campaign completes, Dialogix fixes its report-expiry date using the plan’s report-retention allowance at that time. The API returns the expiry date with the report. Expired completed campaigns and their dependent report data are purged by the durable worker. Existing completed campaigns without an expiry receive one during maintenance.

## Customer data controls

Customers can download a JSON export containing their profile, workspaces, subscription periods, masked Telegram account details and campaign summaries. Password hashes, session secrets, Telegram session data and full Paystack references are excluded.

Customers can submit an erasure request by confirming their verified email address. Administrator completion requires an explicit confirmation phrase and is blocked while a paid subscription is active. Completion revokes sessions, deletes Telegram credentials and pending authorization, removes direct identifiers, disables login and pseudonymizes support and payment email fields. Financial and campaign audit records remain for their applicable retention periods.

## Interface quality

- Administrator sections use a responsive horizontally scrollable navigation bar.
- Operational tables retain horizontal scrolling on narrow screens.
- Buttons meet a minimum mobile touch height.
- Keyboard focus is clearly visible.
- Reduced-motion preferences continue to disable decorative animation.
- Empty and error states use readable status messaging.
- Required AI-assistance disclosure remains visible where content is prepared or delivered; unnecessary technical wording is avoided elsewhere.
