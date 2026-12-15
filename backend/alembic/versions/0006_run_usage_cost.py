"""AD-85: token counts and cost on each run.

Revision ID: 0006_run_usage_cost
Revises: 0005_usage_table
"""
import sqlalchemy as sa

from alembic import op

revision = "0006_run_usage_cost"
down_revision = "0005_usage_table"
branch_labels = None
depends_on = None

COLUMNS = ("model", "tokens_in", "tokens_out", "cost_micros")


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("model", sa.String(80), nullable=False, server_default=""))
        batch.add_column(sa.Column("tokens_in", sa.Integer, nullable=False, server_default="0"))
        batch.add_column(sa.Column("tokens_out", sa.Integer, nullable=False, server_default="0"))
        batch.add_column(sa.Column("cost_micros", sa.Integer, nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        for name in reversed(COLUMNS):
            batch.drop_column(name)
