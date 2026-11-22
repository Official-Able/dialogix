"""Persist Telegram authorization and transactional email jobs."""
from alembic import op
import sqlalchemy as sa

revision = "20261119_0020"
down_revision = "20261119_0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "telegram_authorization_attempts" not in tables:
        op.create_table(
            "telegram_authorization_attempts",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("account_id", sa.String(36), sa.ForeignKey("telegram_accounts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("encrypted_payload", sa.Text(), nullable=False),
            sa.Column("password_needed", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_telegram_authorization_attempts_account_id", "telegram_authorization_attempts", ["account_id"])
        op.create_index("ix_telegram_authorization_attempts_workspace_id", "telegram_authorization_attempts", ["workspace_id"])
        op.create_index("ix_telegram_authorization_attempts_expires_at", "telegram_authorization_attempts", ["expires_at"])
        op.create_index("ix_telegram_authorization_attempts_consumed_at", "telegram_authorization_attempts", ["consumed_at"])
    if "email_outbox" not in tables:
        op.create_table(
            "email_outbox",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("recipient", sa.String(254), nullable=False),
            sa.Column("subject", sa.String(255), nullable=False),
            sa.Column("html_body", sa.Text(), nullable=False),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("locked_at", sa.DateTime(timezone=True)),
            sa.Column("last_error", sa.String(500)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("sent_at", sa.DateTime(timezone=True)),
        )
        for column in ("recipient", "status", "next_attempt_at", "locked_at", "sent_at"):
            op.create_index(f"ix_email_outbox_{column}", "email_outbox", [column])
    if "service_heartbeats" not in tables:
        op.create_table(
            "service_heartbeats",
            sa.Column("name", sa.String(80), primary_key=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("details_json", sa.Text(), nullable=False),
        )
        op.create_index("ix_service_heartbeats_updated_at", "service_heartbeats", ["updated_at"])


def downgrade() -> None:
    op.drop_table("service_heartbeats")
    op.drop_table("email_outbox")
    op.drop_table("telegram_authorization_attempts")
