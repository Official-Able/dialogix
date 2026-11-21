# Restricted Telegram pilot

This pilot exists only to validate one authorized personal account in a private group controlled by the tester. It is disabled by default.

## Required safeguards

- Use one account initially; do not run a coordinated live multi-account conversation.
- Use a private test group owned by or explicitly authorized for the tester.
- Display the configured AI-assistance disclosure to participants.
- Keep the campaign window to about ten minutes and the target small.
- Every live message must be an exact approved draft. Editing revokes approval.
- External messages may be read only as bounded recent context. A response becomes a pending draft and never sends automatically.
- Respect Telegram flood waits. Dialogix returns the wait interval and does not bypass or blindly retry it.
- Do not paste API hashes, login codes, passwords or session strings into chat, logs or screenshots.

## Configuration

Obtain an API ID and API hash for the account owner from `my.telegram.org`. These are MTProto application credentials, not a BotFather token.

Generate the session-encryption key inside the API container after rebuilding:

```powershell
docker compose run --rm dialogix-api python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Put the resulting value and the Telegram application credentials in the local `.env` file:

```text
DIALOGIX_TELEGRAM_ENABLED=true
DIALOGIX_TELEGRAM_API_ID=12345678
DIALOGIX_TELEGRAM_API_HASH=replace-locally
DIALOGIX_TELEGRAM_SESSION_KEY=replace-locally
```

Never commit `.env`.

## Ten-minute test flow

1. Create a real-account profile under Accounts with a conservative hourly limit.
2. Start authorization and enter the code only in the Dialogix UI.
3. Select and authorize the private test group with disclosure enabled.
4. Disable unrelated simulated accounts.
5. Create a campaign using the authorized group and a ten-minute window.
6. Keep the combined target small, add a topic, mark the campaign ready, then active.
7. Use Live Pilot to sync up to 20 recent messages.
8. Create a contextual reply draft, review it, approve the exact hash, then manually confirm sending.
9. Pause or cancel the campaign when the test ends and disconnect the account if desired.
