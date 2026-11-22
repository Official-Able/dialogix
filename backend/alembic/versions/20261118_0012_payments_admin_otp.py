"""Add Paystack checkout ledger, plan pricing, and admin OTP challenges."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0012"
down_revision = "20261118_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {item["name"] for item in inspector.get_columns("plans")}
    if "price_minor" not in columns: op.add_column("plans", sa.Column("price_minor", sa.Integer(), nullable=False, server_default="0"))
    if "currency" not in columns: op.add_column("plans", sa.Column("currency", sa.String(3), nullable=False, server_default="NGN"))
    tables = set(inspector.get_table_names())
    if "payment_checkouts" not in tables:
        op.create_table("payment_checkouts", sa.Column("id", sa.String(36), primary_key=True), sa.Column("plan_request_id", sa.String(36), sa.ForeignKey("plan_requests.id", ondelete="CASCADE"), nullable=False), sa.Column("provider_reference", sa.String(160), nullable=False), sa.Column("amount_minor", sa.Integer(), nullable=False), sa.Column("currency", sa.String(3), nullable=False), sa.Column("customer_email", sa.String(254), nullable=False), sa.Column("authorization_url", sa.Text(), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("paid_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("plan_request_id"), sa.UniqueConstraint("provider_reference"))
        op.create_index("ix_payment_checkouts_plan_request_id", "payment_checkouts", ["plan_request_id"])
        op.create_index("ix_payment_checkouts_provider_reference", "payment_checkouts", ["provider_reference"])
        op.create_index("ix_payment_checkouts_status", "payment_checkouts", ["status"])
    if "payment_webhook_events" not in tables:
        op.create_table("payment_webhook_events", sa.Column("id", sa.String(36), primary_key=True), sa.Column("event_key", sa.String(255), nullable=False), sa.Column("event_type", sa.String(100), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("received_at", sa.DateTime(timezone=True), nullable=False), sa.Column("processed_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("event_key"))
        op.create_index("ix_payment_webhook_events_event_key", "payment_webhook_events", ["event_key"])
    if "admin_login_challenges" not in tables:
        op.create_table("admin_login_challenges", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("code_hash", sa.String(64), nullable=False), sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("consumed_at", sa.DateTime(timezone=True)))
        op.create_index("ix_admin_login_challenges_user_id", "admin_login_challenges", ["user_id"])


def downgrade() -> None:
    op.drop_table("admin_login_challenges")
    op.drop_table("payment_webhook_events")
    op.drop_table("payment_checkouts")
    op.drop_column("plans", "currency")
    op.drop_column("plans", "price_minor")
