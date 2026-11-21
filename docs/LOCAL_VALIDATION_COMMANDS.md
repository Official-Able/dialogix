# Local validation commands — Windows PowerShell

Run these only when you are ready. They do not deploy Dialogix.

## Source validation without Docker

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix

Set-Location .\frontend
npm run lint
npm run typecheck
npm run build

Set-Location ..\backend
python -m pytest
```

## Local Docker validation

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix
docker compose config --quiet
docker compose up -d --build dialogix-migrate dialogix-api dialogix-worker dialogix-web
docker compose ps
docker compose logs --tail 150 dialogix-migrate dialogix-api dialogix-worker dialogix-web
```

## Isolated backend test image

This does not start Telegram, Paystack, Resend or the application stack:

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix
docker build --target test -t dialogix-api-test .\backend
docker run --rm dialogix-api-test
```

## Isolated frontend production build

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix
docker build --target builder -t dialogix-web-build .\frontend
```

Open `http://localhost:3073` and test with local development settings only.

## Stop without deleting data

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix
docker compose stop
```

Do not use `docker compose down -v`; it would delete the local Dialogix data volume.
