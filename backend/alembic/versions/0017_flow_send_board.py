"""AD-34: a flow can ask for the task board in its payload (the daily standup does).

Revision ID: 0017_flow_send_board
Revises: 0016_run_flow
"""
import sqlalchemy as sa

from alembic import op

revision = "0017_flow_send_board"
down_revision = "0016_run_flow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("flows") as batch:
        batch.add_column(sa.Column("send_board", sa.Boolean, nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("flows") as batch:
        batch.drop_column("send_board")
