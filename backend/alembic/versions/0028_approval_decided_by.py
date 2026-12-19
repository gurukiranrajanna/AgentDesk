"""AD-59: who decided an approval, and whether on the web or in Slack.

Revision ID: 0028_approval_decided_by
Revises: 0027_slack_channels_threads
"""
import sqlalchemy as sa

from alembic import op

revision = "0028_approval_decided_by"
down_revision = "0027_slack_channels_threads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("approvals") as batch:
        batch.add_column(sa.Column("decided_by_user_id", sa.Integer, nullable=True))
        batch.add_column(sa.Column("decided_via", sa.String(10), nullable=True))
        batch.create_foreign_key(
            "fk_approvals_decided_by_user_id_users", "users", ["decided_by_user_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("approvals") as batch:
        batch.drop_constraint("fk_approvals_decided_by_user_id_users", type_="foreignkey")
        batch.drop_column("decided_via")
        batch.drop_column("decided_by_user_id")
