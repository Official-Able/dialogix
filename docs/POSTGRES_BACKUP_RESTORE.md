# PostgreSQL backup and restore

Production deployment must not begin until a backup has been created and restored successfully into a disposable database.

## Backup from Windows PowerShell

Load the non-secret database names used by Compose, then run:

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix
$env:POSTGRES_USER = "dialogix"
$env:POSTGRES_DB = "dialogix"
.\scripts\backup-postgres.ps1 -Destination ".\backups\dialogix-$(Get-Date -Format yyyyMMdd-HHmmss).dump"
```

The command prints the SHA-256 checksum. Store the dump and checksum outside the VPS as well as on encrypted storage.

## Restore rehearsal

Restore is intentionally guarded because it replaces database objects. Use only against a confirmed disposable or recovery database:

```powershell
Set-Location C:\Users\DEVABLE\Documents\dialogix
$env:POSTGRES_USER = "dialogix"
$env:POSTGRES_DB = "dialogix_restore_test"
.\scripts\restore-postgres.ps1 -Backup ".\backups\YOUR_BACKUP.dump" -ConfirmRestore
```

After restoration, verify migrations, user counts, workspaces, subscriptions, payment checkouts, connected Telegram identities, campaigns and email-outbox state.

The existing SQLite database is not migrated automatically. It must remain untouched until a separate export/import rehearsal has passed.
