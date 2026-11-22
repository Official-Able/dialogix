"""Add controlled Professional waivers and globally unique Telegram identities."""
from alembic import op
import sqlalchemy as sa

revision = "20261119_0017"
down_revision = "20261118_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    access_columns = {item["name"] for item in inspector.get_columns("access_codes")}
    if "code_type" not in access_columns:
        with op.batch_alter_table("access_codes") as batch:
            batch.add_column(sa.Column("code_type", sa.String(32), nullable=False, server_default="free_pilot"))
    account_columns = {item["name"] for item in inspector.get_columns("telegram_accounts")}
    if "telegram_user_id" not in account_columns:
        with op.batch_alter_table("telegram_accounts") as batch:
            batch.add_column(sa.Column("telegram_user_id", sa.String(80)))
            batch.create_unique_constraint("uq_telegram_accounts_user_id", ["telegram_user_id"])
            batch.create_index("ix_telegram_accounts_telegram_user_id", ["telegram_user_id"])


def downgrade() -> None:
    with op.batch_alter_table("telegram_accounts") as batch:
        batch.drop_index("ix_telegram_accounts_telegram_user_id")
        batch.drop_constraint("uq_telegram_accounts_user_id", type_="unique")
        batch.drop_column("telegram_user_id")
    with op.batch_alter_table("access_codes") as batch:
        batch.drop_column("code_type")
