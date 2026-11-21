"""Repair reply-to context column after SQLite partial migration."""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0006"
down_revision = "20261117_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {item["name"] for item in sa.inspect(bind).get_columns("draft_messages")}
    if "reply_to_event_id" in columns:
        return
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("draft_messages", recreate="always") as batch:
            batch.add_column(sa.Column("reply_to_event_id", sa.String(36), nullable=True))
            batch.create_foreign_key("fk_draft_messages_reply_event", "conversation_events", ["reply_to_event_id"], ["id"])
    else:
        op.add_column("draft_messages", sa.Column("reply_to_event_id", sa.String(36), sa.ForeignKey("conversation_events.id"), nullable=True))


def downgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("draft_messages")}
    if "reply_to_event_id" not in columns:
        return
    with op.batch_alter_table("draft_messages", recreate="always") as batch:
        batch.drop_column("reply_to_event_id")
