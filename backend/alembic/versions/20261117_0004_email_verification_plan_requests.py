"""Email verification and customer plan request workflow."""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0004"
down_revision = "20261117_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("users")}
    if "email_verified_at" not in columns:
        op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    tables = sa.inspect(op.get_bind()).get_table_names()
    if "email_verifications" not in tables:
        op.create_table("email_verifications", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("code_hash", sa.String(64), nullable=False), sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("consumed_at", sa.DateTime(timezone=True)), sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=False))
        op.create_index("ix_email_verifications_user_id", "email_verifications", ["user_id"])
        op.create_table("plan_requests", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False), sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.id"), nullable=False), sa.Column("access_code_id", sa.String(36), sa.ForeignKey("access_codes.id")), sa.Column("status", sa.String(24), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("decided_at", sa.DateTime(timezone=True)))
        op.create_index("ix_plan_requests_user_id", "plan_requests", ["user_id"])
        op.create_index("ix_plan_requests_workspace_id", "plan_requests", ["workspace_id"])


def downgrade() -> None:
    op.drop_table("plan_requests")
    op.drop_table("email_verifications")
    op.drop_column("users", "email_verified_at")
