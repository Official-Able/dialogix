"""Add explicit opt-in for scheduled Telegram delivery."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0010"
down_revision = "20261118_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("campaigns")}
    if "auto_delivery_enabled" not in columns:
        op.add_column("campaigns", sa.Column("auto_delivery_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("campaigns")}
    if "auto_delivery_enabled" in columns:
        op.drop_column("campaigns", "auto_delivery_enabled")
