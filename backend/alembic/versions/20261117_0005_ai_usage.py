"""OpenAI usage and prompt version tracking."""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0005"
down_revision = "20261117_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "ai_usage" in sa.inspect(op.get_bind()).get_table_names(): return
    op.create_table("ai_usage", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False), sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id", ondelete="SET NULL")), sa.Column("provider", sa.String(40), nullable=False), sa.Column("model", sa.String(120), nullable=False), sa.Column("prompt_version", sa.String(80), nullable=False), sa.Column("input_tokens", sa.Integer(), nullable=False), sa.Column("output_tokens", sa.Integer(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_ai_usage_workspace_id", "ai_usage", ["workspace_id"])
    op.create_index("ix_ai_usage_campaign_id", "ai_usage", ["campaign_id"])


def downgrade() -> None:
    op.drop_table("ai_usage")
