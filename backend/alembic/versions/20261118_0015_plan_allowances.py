"""Add commercial message allowances and accurate usage units."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0015"
down_revision = "20261118_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    plan_columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("plans")}
    if "max_campaign_messages" not in plan_columns: op.add_column("plans", sa.Column("max_campaign_messages", sa.Integer(), nullable=False, server_default="120"))
    if "report_retention_days" not in plan_columns: op.add_column("plans", sa.Column("report_retention_days", sa.Integer(), nullable=False, server_default="30"))
    if "is_free_trial" not in plan_columns: op.add_column("plans", sa.Column("is_free_trial", sa.Boolean(), nullable=False, server_default=sa.false()))
    usage_columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("ai_usage")}
    if "message_count" not in usage_columns: op.add_column("ai_usage", sa.Column("message_count", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("ai_usage", "message_count")
    op.drop_column("plans", "is_free_trial")
    op.drop_column("plans", "report_retention_days")
    op.drop_column("plans", "max_campaign_messages")
