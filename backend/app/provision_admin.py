import getpass

from sqlalchemy import select

from app import models
from app.core.database import SessionLocal
from app.core.security import hash_password


def main() -> None:
    email = input("Administrator email: ").strip().lower()
    name = input("Administrator name: ").strip()
    password = getpass.getpass("Administrator password: ")
    if len(password) < 12:
        raise SystemExit("Administrator password must contain at least 12 characters")
    with SessionLocal() as db:
        if db.scalar(select(models.User).where(models.User.email == email)):
            raise SystemExit("A user already exists with that email")
        db.add(models.User(email=email, display_name=name, password_hash=hash_password(password), is_platform_admin=True, email_verified_at=models.utcnow()))
        db.commit()
    print("Dialogix platform administrator created")


if __name__ == "__main__":
    main()
