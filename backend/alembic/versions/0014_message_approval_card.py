"""AD-27: a chat message can show an approval card.

Revision ID: 0014_message_approval_card
Revises: 0013_approvals
"""
import sqlalchemy as sa

from alembic import op

revision = "0014_message_approval_card"
down_revision = "0013_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("messages") as batch:
        batch.add_column(sa.Column("approval_id", sa.Integer, nullable=True))
        batch.create_foreign_key(
            "fk_messages_approval_id_approvals", "approvals", ["approval_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("messages") as batch:
        batch.drop_constraint("fk_messages_approval_id_approvals", type_="foreignkey")
        batch.drop_column("approval_id")
