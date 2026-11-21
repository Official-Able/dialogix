# Dialogix VPS deployment

Target: `https://dialogix.datawizable.com`

This is a staged deployment. Keep Telegram delivery and Paystack live mode disabled until staging acceptance, payment test-mode verification, backup restoration and the restricted Telegram pilot have all passed.

## 1. Server prerequisites

- Ubuntu 24.04 with Docker Engine, Docker Compose v2, Git, Nginx and Certbot.
- DNS `A`/`AAAA` records for `dialogix.datawizable.com` pointing only to this VPS.
- Inbound TCP 80 and 443 open. Ports 3073, 8073 and PostgreSQL must remain closed externally.
- At least one off-server destination for encrypted database backups and checksums.

## 2. Prepare secrets on the VPS

Copy `.env.production.example` to `.env.production`, set permissions to `600`, and replace every placeholder. Never copy `.env.production` into chat, Git, build output or support logs.

Keep `DIALOGIX_TELEGRAM_ENABLED=false`. Begin with Paystack test keys. `DIALOGIX_DATABASE_URL` must contain the URL-encoded database password while `POSTGRES_PASSWORD` contains the original password.

Generate secrets on the VPS:

```bash
openssl rand -hex 48
docker run --rm python:3.12-slim python -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Use the first value for `DIALOGIX_AUTH_SECRET` and the Fernet value for `DIALOGIX_TELEGRAM_SESSION_KEY`. Back up the Fernet key separately; losing it invalidates connected Telegram sessions.

## 3. Validate without starting services

From a PowerShell administration workstation in the repository:

```powershell
.\scripts\preflight-production.ps1
```

On Linux, run the equivalent Compose validation:

```bash
docker compose --env-file .env.production -f compose.production.yaml config --quiet
```

## 4. Configure the Nginx origin

Install `deploy/dialogix.nginx.conf` as `/etc/nginx/sites-available/dialogix`, enable it, validate Nginx, and reload. It sends `/api/*` to loopback port 8073 and all other traffic to loopback port 3073. Both application ports are bound to `127.0.0.1` by Compose.

```bash
sudo cp deploy/dialogix.nginx.conf /etc/nginx/sites-available/dialogix
sudo ln -s /etc/nginx/sites-available/dialogix /etc/nginx/sites-enabled/dialogix
sudo nginx -t
sudo systemctl reload nginx
```

The domain is proxied by Cloudflare. Temporarily switch only the Dialogix DNS record to DNS-only while obtaining the first origin certificate, confirm its `A` record points to `185.252.235.64`, then run `sudo certbot --nginx -d dialogix.datawizable.com`. Re-enable the Cloudflare proxy only after direct HTTPS validation succeeds, and use Cloudflare Full (strict) SSL mode.

## 5. First staged start

```bash
docker compose --env-file .env.production -f compose.production.yaml build
docker compose --env-file .env.production -f compose.production.yaml up -d postgres
docker compose --env-file .env.production -f compose.production.yaml run --rm dialogix-migrate
docker compose --env-file .env.production -f compose.production.yaml up -d dialogix-api dialogix-worker dialogix-web
docker compose --env-file .env.production -f compose.production.yaml ps
docker compose --env-file .env.production -f compose.production.yaml logs --tail 150 dialogix-migrate dialogix-api dialogix-worker dialogix-web
```

Create the first administrator interactively:

```bash
docker compose --env-file .env.production -f compose.production.yaml run --rm dialogix-api python -m app.provision_admin
```

Do not pass the administrator password as a command-line argument.

## 6. Verify staging

From Windows:

```powershell
.\scripts\verify-production.ps1
```

Then verify registration, email OTP, administrator OTP, plan request, support notification and Paystack test-mode payment manually. Configure the Paystack webhook as:

`https://dialogix.datawizable.com/api/v1/payments/paystack/webhook`

Do not enable live Paystack keys until amount, currency, email and reference mismatch cases and webhook replay have been observed to remain non-activating/idempotent.

## 7. Backup and restore gate

Create a backup and record its SHA-256 checksum:

```powershell
.\scripts\backup-postgres.ps1 -Destination ".\backups\dialogix-$(Get-Date -Format yyyyMMdd-HHmmss).dump"
```

Restore it into a disposable PostgreSQL instance/database, never over the only production copy. Compare user, workspace, subscription, checkout, campaign and delivery counts before approval. Follow `POSTGRES_BACKUP_RESTORE.md` and `ROLLBACK_RUNBOOK.md`.

## 8. Telegram pilot gate

Only after the non-Telegram staging checks pass, set `DIALOGIX_TELEGRAM_ENABLED=true`, recreate API and worker, connect two authorized test accounts, verify common group membership and run a small private campaign. Pause immediately on any ambiguous delivery. Do not automatically resend an uncertain Telegram outcome.

## Release decision

Production is approved only when every applicable item in `RELEASE_ACCEPTANCE_CHECKLIST.md` has evidence. A passing unit-test suite is necessary but is not by itself production approval.
