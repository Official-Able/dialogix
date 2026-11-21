"""Bind paid entitlements to verified payment checkouts."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0016"
down_revision = "20261118_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    checkout_columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("payment_checkouts")}
    if "payment_link_email_sent_at" not in checkout_columns: op.add_column("payment_checkouts", sa.Column("payment_link_email_sent_at", sa.DateTime(timezone=True)))
    if "activation_email_sent_at" not in checkout_columns: op.add_column("payment_checkouts", sa.Column("activation_email_sent_at", sa.DateTime(timezone=True)))
    access_columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("access_codes")}
    if "payment_checkout_id" not in access_columns:
        with op.batch_alter_table("access_codes") as batch:
            batch.add_column(sa.Column("payment_checkout_id", sa.String(36)))
            batch.create_foreign_key("fk_access_codes_payment_checkout", "payment_checkouts", ["payment_checkout_id"], ["id"])
            batch.create_unique_constraint("uq_access_codes_payment_checkout", ["payment_checkout_id"])
    subscription_columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("subscriptions")}
    if "payment_checkout_id" not in subscription_columns:
        with op.batch_alter_table("subscriptions") as batch:
            batch.add_column(sa.Column("payment_checkout_id", sa.String(36)))
            batch.create_foreign_key("fk_subscriptions_payment_checkout", "payment_checkouts", ["payment_checkout_id"], ["id"])
            batch.create_unique_constraint("uq_subscriptions_payment_checkout", ["payment_checkout_id"])


def downgrade() -> None:
    with op.batch_alter_table("subscriptions") as batch: batch.drop_column("payment_checkout_id")
    with op.batch_alter_table("access_codes") as batch: batch.drop_column("payment_checkout_id")
    op.drop_column("payment_checkouts", "activation_email_sent_at")
    op.drop_column("payment_checkouts", "payment_link_email_sent_at")
