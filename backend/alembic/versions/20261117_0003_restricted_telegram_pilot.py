"""Restricted single-account Telegram pilot and conversation profiles."""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0003"
down_revision = "20261117_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("telegram_accounts")}
    if "tone_profile" not in columns:
        op.add_column("telegram_accounts", sa.Column("tone_profile", sa.String(80), nullable=False, server_default="professional"))
        op.add_column("telegram_accounts", sa.Column("hourly_message_limit", sa.Integer(), nullable=False, server_default="12"))
        op.add_column("telegram_accounts", sa.Column("connection_state", sa.String(32), nullable=False, server_default="simulated"))
        op.add_column("telegram_accounts", sa.Column("phone_masked", sa.String(32)))
        op.add_column("telegram_groups", sa.Column("telegram_chat_id", sa.String(80)))
        op.add_column("telegram_groups", sa.Column("is_authorized", sa.Boolean(), nullable=False, server_default=sa.false()))
        op.add_column("telegram_groups", sa.Column("disclosure_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
        op.create_index("ix_telegram_groups_telegram_chat_id", "telegram_groups", ["telegram_chat_id"])
    tables = sa.inspect(op.get_bind()).get_table_names()
    if "telegram_sessions" not in tables:
        op.create_table("telegram_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("account_id", sa.String(36), sa.ForeignKey("telegram_accounts.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("encrypted_blob", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_telegram_sessions_account_id", "telegram_sessions", ["account_id"], unique=True)
        op.create_table("pilot_deliveries",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
            sa.Column("draft_id", sa.String(36), sa.ForeignKey("draft_messages.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("account_id", sa.String(36), sa.ForeignKey("telegram_accounts.id"), nullable=False),
            sa.Column("telegram_message_id", sa.String(80), nullable=False, unique=True),
            sa.Column("outcome", sa.String(24), nullable=False),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_pilot_deliveries_campaign_id", "pilot_deliveries", ["campaign_id"])
        op.create_index("ix_pilot_deliveries_account_id", "pilot_deliveries", ["account_id"])
        op.create_table("conversation_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
            sa.Column("group_id", sa.String(36), sa.ForeignKey("telegram_groups.id"), nullable=False),
            sa.Column("telegram_message_id", sa.String(80), nullable=False),
            sa.Column("author_label", sa.String(160), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("reply_to_telegram_message_id", sa.String(80)),
            sa.Column("is_external", sa.Boolean(), nullable=False),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("group_id", "telegram_message_id"),
        )
        op.create_index("ix_conversation_events_campaign_id", "conversation_events", ["campaign_id"])
        op.create_index("ix_conversation_events_group_id", "conversation_events", ["group_id"])
        if op.get_bind().dialect.name == "sqlite":
            with op.batch_alter_table("draft_messages", recreate="always") as batch:
                batch.add_column(sa.Column("reply_to_event_id", sa.String(36), nullable=True))
                batch.create_foreign_key("fk_draft_messages_reply_event", "conversation_events", ["reply_to_event_id"], ["id"])
        else:
            op.add_column("draft_messages", sa.Column("reply_to_event_id", sa.String(36), sa.ForeignKey("conversation_events.id")))


def downgrade() -> None:
    op.drop_column("draft_messages", "reply_to_event_id")
    op.drop_table("conversation_events")
    op.drop_table("pilot_deliveries")
    op.drop_table("telegram_sessions")
    op.drop_index("ix_telegram_groups_telegram_chat_id", table_name="telegram_groups")
    for table, name in [("telegram_groups", "disclosure_enabled"), ("telegram_groups", "is_authorized"), ("telegram_groups", "telegram_chat_id"), ("telegram_accounts", "phone_masked"), ("telegram_accounts", "connection_state"), ("telegram_accounts", "hourly_message_limit"), ("telegram_accounts", "tone_profile")]:
        op.drop_column(table, name)
