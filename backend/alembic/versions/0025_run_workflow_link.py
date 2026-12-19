"""AD-117: a chat run that started one of the project's workflows points at that workflow run.

Revision ID: 0025_run_workflow_link
Revises: 0024_workflow_step_approval
"""
import sqlalchemy as sa

from alembic import op

revision = "0025_run_workflow_link"
down_revision = "0024_workflow_step_approval"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("workflow_run_id", sa.Integer, nullable=True))
        batch.create_foreign_key(
            "fk_runs_workflow_run_id_workflow_runs", "workflow_runs", ["workflow_run_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_index("ix_runs_workflow_run_id", ["workflow_run_id"])


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_index("ix_runs_workflow_run_id")
        batch.drop_constraint("fk_runs_workflow_run_id_workflow_runs", type_="foreignkey")
        batch.drop_column("workflow_run_id")
