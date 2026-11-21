# Milestone 2 security controls

## Authentication

- Dialogix stores only a hash of each session token in the database.
- The browser receives the session token in an HttpOnly cookie, so application JavaScript cannot read it.
- Unsafe cookie-authenticated requests require a matching CSRF cookie and request header.
- Sessions expire, can be revoked individually, and can all be revoked for a user.
- Changing a password revokes every other session.
- Platform administrator login continues to require the emailed OTP.

## Abuse protection

- Sensitive authentication, support and Telegram authorization routes have durable database-backed throttling.
- Request bodies have a configured size limit.
- A verified Telegram numeric user ID is globally unique in Dialogix.
- Free Pilot usage remains one per Dialogix user. Telegram identity uniqueness adds a stronger control once a real account is linked.

## Authorization

- Workspace members can read workspace information.
- Only workspace owners and administrators can mutate accounts, campaigns, drafts or Telegram connections.
- Every protected product route requires a currently valid entitlement.

## Production safeguards

- Production startup fails for SQLite, demo seeding, mock AI, a weak authentication secret, insecure cookies, localhost CORS or wildcard host configuration.
- API documentation is disabled in production.
- Explicit CORS methods and headers, trusted hosts, CSP, HSTS, frame denial, MIME sniffing prevention and restrictive browser permissions are configured.
