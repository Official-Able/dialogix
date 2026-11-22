"""Add durable security throttle events."""
from alembic import op
import sqlalchemy as sa

revision = "20261119_0019"
down_revision = "20261119_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "security_throttle_events" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "security_throttle_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("subject_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_security_throttle_events_action", "security_throttle_events", ["action"])
    op.create_index("ix_security_throttle_events_subject_hash", "security_throttle_events", ["subject_hash"])
    op.create_index("ix_security_throttle_events_created_at", "security_throttle_events", ["created_at"])


def downgrade() -> None:
    op.drop_table("security_throttle_events")
