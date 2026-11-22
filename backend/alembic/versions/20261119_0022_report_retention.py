"""Store immutable campaign report expiry dates."""
from alembic import op
import sqlalchemy as sa

revision = "20261119_0022"
down_revision = "20261119_0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("campaigns")}
    if "report_expires_at" not in columns:
        op.add_column("campaigns", sa.Column("report_expires_at", sa.DateTime(timezone=True)))
        op.create_index("ix_campaigns_report_expires_at", "campaigns", ["report_expires_at"])


def downgrade() -> None:
    op.drop_index("ix_campaigns_report_expires_at", table_name="campaigns")
    op.drop_column("campaigns", "report_expires_at")
