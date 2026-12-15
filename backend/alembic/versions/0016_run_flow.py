"""AD-30: a flow run records which flow it called.

Revision ID: 0016_run_flow
Revises: 0015_flows
"""
import sqlalchemy as sa

from alembic import op

revision = "0016_run_flow"
down_revision = "0015_flows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("flow_id", sa.Integer, nullable=True))
        batch.create_foreign_key("fk_runs_flow_id_flows", "flows", ["flow_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_runs_flow_id", ["flow_id"])


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_index("ix_runs_flow_id")
        batch.drop_constraint("fk_runs_flow_id_flows", type_="foreignkey")
        batch.drop_column("flow_id")
