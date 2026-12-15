"""AD-119: link messages and runs to the task they are about.

Revision ID: 0010_task_links
Revises: 0009_tasks
"""
import sqlalchemy as sa

from alembic import op

revision = "0010_task_links"
down_revision = "0009_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("messages", "runs"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("task_id", sa.Integer, nullable=True))
            batch.create_foreign_key(f"fk_{table}_task_id_tasks", "tasks", ["task_id"], ["id"], ondelete="SET NULL")
            batch.create_index(f"ix_{table}_task_id", ["task_id"])


def downgrade() -> None:
    for table in ("runs", "messages"):
        with op.batch_alter_table(table) as batch:
            batch.drop_index(f"ix_{table}_task_id")
            batch.drop_constraint(f"fk_{table}_task_id_tasks", type_="foreignkey")
            batch.drop_column("task_id")
