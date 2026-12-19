"""AD-61: a Slack channel for notifications, and what has been posted there.

Revision ID: 0029_slack_notify
Revises: 0028_approval_decided_by
"""
import sqlalchemy as sa

from alembic import op

revision = "0029_slack_notify"
down_revision = "0028_approval_decided_by"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("slack_installs") as batch:
        batch.add_column(sa.Column("notify_channel_id", sa.String(32), nullable=True))
        batch.add_column(sa.Column("notify_channel_name", sa.String(120), nullable=False, server_default=""))
        batch.add_column(sa.Column("notify_since", sa.DateTime, nullable=True))
    op.create_table(
        "slack_posts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("install_id", sa.Integer, sa.ForeignKey("slack_installs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("ref_id", sa.Integer, nullable=False),
        sa.Column("channel_id", sa.String(32), nullable=False),
        sa.Column("ts", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("install_id", "kind", "ref_id", name="uq_slack_posts_install_id"),
    )
    op.create_index("ix_slack_posts_install_id", "slack_posts", ["install_id"])


def downgrade() -> None:
    op.drop_table("slack_posts")
    with op.batch_alter_table("slack_installs") as batch:
        batch.drop_column("notify_since")
        batch.drop_column("notify_channel_name")
        batch.drop_column("notify_channel_id")
