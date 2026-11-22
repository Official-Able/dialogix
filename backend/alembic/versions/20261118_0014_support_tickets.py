"""Add customer support inbox."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0014"
down_revision = "20261118_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "support_tickets" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table("support_tickets", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="SET NULL")), sa.Column("name", sa.String(120), nullable=False), sa.Column("email", sa.String(254), nullable=False), sa.Column("category", sa.String(40), nullable=False), sa.Column("subject", sa.String(160), nullable=False), sa.Column("message", sa.Text(), nullable=False), sa.Column("page_url", sa.String(500), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("resolved_at", sa.DateTime(timezone=True)))
    op.create_index("ix_support_tickets_user_id", "support_tickets", ["user_id"])
    op.create_index("ix_support_tickets_workspace_id", "support_tickets", ["workspace_id"])
    op.create_index("ix_support_tickets_email", "support_tickets", ["email"])
    op.create_index("ix_support_tickets_status", "support_tickets", ["status"])
    op.create_index("ix_support_tickets_created_at", "support_tickets", ["created_at"])


def downgrade() -> None:
    op.drop_table("support_tickets")
