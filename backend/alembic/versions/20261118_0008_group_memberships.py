"""Record verified Telegram group membership per account."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0008"
down_revision = "20261118_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "telegram_group_memberships" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "telegram_group_memberships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("group_id", sa.String(36), sa.ForeignKey("telegram_groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("telegram_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("group_id", "account_id"),
    )
    op.create_index("ix_telegram_group_memberships_group_id", "telegram_group_memberships", ["group_id"])
    op.create_index("ix_telegram_group_memberships_account_id", "telegram_group_memberships", ["account_id"])


def downgrade() -> None:
    op.drop_table("telegram_group_memberships")
