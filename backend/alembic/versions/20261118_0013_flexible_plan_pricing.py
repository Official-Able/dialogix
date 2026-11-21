"""Add negotiated plan pricing controls."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0013"
down_revision = "20261118_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    plan_columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("plans")}
    if "show_price" not in plan_columns:
        op.add_column("plans", sa.Column("show_price", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "is_custom" not in plan_columns:
        op.add_column("plans", sa.Column("is_custom", sa.Boolean(), nullable=False, server_default=sa.false()))
    request_columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("plan_requests")}
    if "quoted_price_minor" not in request_columns:
        op.add_column("plan_requests", sa.Column("quoted_price_minor", sa.Integer()))
    if "quoted_currency" not in request_columns:
        op.add_column("plan_requests", sa.Column("quoted_currency", sa.String(3)))


def downgrade() -> None:
    op.drop_column("plan_requests", "quoted_currency")
    op.drop_column("plan_requests", "quoted_price_minor")
    op.drop_column("plans", "is_custom")
    op.drop_column("plans", "show_price")
