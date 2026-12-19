"""AD-49: an approval step remembers the approval it waits on.

Revision ID: 0024_workflow_step_approval
Revises: 0023_workflow_runs
"""
import sqlalchemy as sa

from alembic import op

revision = "0024_workflow_step_approval"
down_revision = "0023_workflow_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("workflow_step_runs") as batch:
        batch.add_column(sa.Column("approval_id", sa.Integer, nullable=True))
        batch.create_foreign_key(
            "fk_workflow_step_runs_approval_id_approvals", "approvals", ["approval_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_index("ix_workflow_step_runs_approval_id", ["approval_id"])


def downgrade() -> None:
    with op.batch_alter_table("workflow_step_runs") as batch:
        batch.drop_index("ix_workflow_step_runs_approval_id")
        batch.drop_constraint("fk_workflow_step_runs_approval_id_approvals", type_="foreignkey")
        batch.drop_column("approval_id")
