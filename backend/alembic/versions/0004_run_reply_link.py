"""AD-11: link each run to the reply message it produced.

Revision ID: 0004_run_reply_link
Revises: 0003_users_and_llm_keys
"""
import sqlalchemy as sa

from alembic import op

revision = "0004_run_reply_link"
down_revision = "0003_users_and_llm_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("reply_message_id", sa.Integer, nullable=True))
        batch.create_foreign_key(
            "fk_runs_reply_message_id_messages", "messages", ["reply_message_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_index("ix_runs_reply_message_id", ["reply_message_id"])


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_index("ix_runs_reply_message_id")
        batch.drop_constraint("fk_runs_reply_message_id_messages", type_="foreignkey")
        batch.drop_column("reply_message_id")
