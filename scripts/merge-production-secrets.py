"""Copy an explicit allowlist of provider settings between dotenv files.

This utility never prints values and deliberately excludes database URLs,
application authentication secrets, origins, hosts and demo settings.
"""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path


ALLOWED_KEYS = {
    "RESEND_API_KEY",
    "DIALOGIX_RESEND_FROM_EMAIL",
    "DIALOGIX_ADMIN_NOTIFICATION_EMAIL",
    "OPENAI_API_KEY",
    "DIALOGIX_OPENAI_MODEL",
    "PAYSTACK_PUBLIC_KEY",
    "PAYSTACK_SECRET_KEY",
    "PAYSTACK_WEBHOOK_SECRET",
    "DIALOGIX_TELEGRAM_API_ID",
    "DIALOGIX_TELEGRAM_API_HASH",
}

REQUIRED_KEYS = {
    "RESEND_API_KEY",
    "DIALOGIX_RESEND_FROM_EMAIL",
    "DIALOGIX_ADMIN_NOTIFICATION_EMAIL",
    "OPENAI_API_KEY",
    "PAYSTACK_PUBLIC_KEY",
    "PAYSTACK_SECRET_KEY",
}


def read_env(path: Path) -> tuple[list[str], dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    values: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name:
            values[name] = value
    return lines, values


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    args = parser.parse_args()

    if not args.source.is_file() or not args.target.is_file():
        raise SystemExit("Source and target dotenv files must already exist")

    source_lines, source = read_env(args.source)
    del source_lines
    target_lines, target = read_env(args.target)
    missing = sorted(key for key in REQUIRED_KEYS if not source.get(key, "").strip())
    if missing:
        raise SystemExit("Source is missing required provider settings: " + ", ".join(missing))
    copied = {key: source[key] for key in ALLOWED_KEYS if key in source}
    output: list[str] = []
    seen: set[str] = set()
    for line in target_lines:
        if "=" in line and not line.lstrip().startswith("#"):
            name = line.split("=", 1)[0].strip()
            if name in copied:
                output.append(f"{name}={copied[name]}")
                seen.add(name)
                continue
        output.append(line)
    for name in sorted(copied.keys() - seen):
        output.append(f"{name}={copied[name]}")

    target_parent = args.target.resolve().parent
    descriptor, temporary_name = tempfile.mkstemp(prefix=".dialogix-env-", dir=target_parent, text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(output) + "\n")
        os.chmod(temporary_name, 0o600)
        os.replace(temporary_name, args.target)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)

    target.update(copied)
    still_missing = sorted(key for key in REQUIRED_KEYS if not target.get(key, "").strip())
    if still_missing:
        raise SystemExit("Target validation failed for: " + ", ".join(still_missing))
    print(f"Merged {len(copied)} approved provider settings; no values were displayed.")


if __name__ == "__main__":
    main()
