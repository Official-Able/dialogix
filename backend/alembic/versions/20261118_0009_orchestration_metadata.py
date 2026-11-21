"""Add reviewable orchestration metadata to draft messages."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0009"
down_revision = "20261118_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("draft_messages")}
    if "reply_to_draft_id" not in columns:
        op.add_column("draft_messages", sa.Column("reply_to_draft_id", sa.String(36)))
        op.create_index("ix_draft_messages_reply_to_draft_id", "draft_messages", ["reply_to_draft_id"])
    if "length_class" not in columns:
        op.add_column("draft_messages", sa.Column("length_class", sa.String(16), nullable=False, server_default="medium"))
    if "emoji_hint" not in columns:
        op.add_column("draft_messages", sa.Column("emoji_hint", sa.String(16)))


def downgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("draft_messages")}
    if "emoji_hint" in columns: op.drop_column("draft_messages", "emoji_hint")
    if "length_class" in columns: op.drop_column("draft_messages", "length_class")
    if "reply_to_draft_id" in columns:
        op.drop_index("ix_draft_messages_reply_to_draft_id", table_name="draft_messages")
        op.drop_column("draft_messages", "reply_to_draft_id")
