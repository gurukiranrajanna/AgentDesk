"""AD-161: an approval records what kind of step it is and why it needed approval.

Revision ID: 0035_action_kinds
Revises: 0034_evaluator
"""
import sqlalchemy as sa

from alembic import op

revision = "0035_action_kinds"
down_revision = "0034_evaluator"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("approvals") as batch:
        batch.add_column(sa.Column("action_type", sa.String(40), nullable=True))
        batch.add_column(sa.Column("reason", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("approvals") as batch:
        batch.drop_column("reason")
        batch.drop_column("action_type")
