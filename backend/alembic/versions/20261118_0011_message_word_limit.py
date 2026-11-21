"""Add customer-configurable AI message word limit."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0011"
down_revision = "20261118_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("campaigns")}
    if "max_words_per_message" not in columns:
        op.add_column("campaigns", sa.Column("max_words_per_message", sa.Integer(), nullable=False, server_default="60"))


def downgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("campaigns")}
    if "max_words_per_message" in columns:
        op.drop_column("campaigns", "max_words_per_message")
