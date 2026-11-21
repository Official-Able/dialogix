"""Commercial multi-tenant foundation."""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0002"
down_revision = "20261117_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The original Phase 1 migration used metadata.create_all(). On a brand-new
    # database it sees the current metadata, so the commercial tables may
    # already exist. Existing Phase 1 databases still need the explicit upgrade.
    if "users" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table("users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_platform_admin", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_table("workspace_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.Enum("owner", "admin", "member", name="membershiprole"), nullable=False),
        sa.UniqueConstraint("workspace_id", "user_id"),
    )
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"])
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])
    op.create_table("plans",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("name", sa.String(120), nullable=False), sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("max_accounts", sa.Integer(), nullable=False), sa.Column("max_active_campaigns", sa.Integer(), nullable=False),
        sa.Column("max_campaign_hours", sa.Integer(), nullable=False), sa.Column("max_workspace_members", sa.Integer(), nullable=False),
        sa.Column("monthly_ai_drafts", sa.Integer(), nullable=False), sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("ix_plans_slug", "plans", ["slug"])
    op.create_table("access_codes",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("code_hint", sa.String(24), nullable=False), sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.id"), nullable=False),
        sa.Column("max_redemptions", sa.Integer(), nullable=False), sa.Column("redemption_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)), sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("code_hash"),
    )
    op.create_index("ix_access_codes_code_hash", "access_codes", ["code_hash"])
    op.create_table("subscriptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.id"), nullable=False),
        sa.Column("access_code_id", sa.String(36), sa.ForeignKey("access_codes.id")),
        sa.Column("status", sa.Enum("active", "expired", "suspended", name="subscriptionstatus"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False), sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_subscriptions_workspace_id", "subscriptions", ["workspace_id"])


def downgrade() -> None:
    op.drop_table("subscriptions")
    op.drop_table("access_codes")
    op.drop_table("plans")
    op.drop_table("workspace_members")
    op.drop_table("users")
