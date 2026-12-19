"""AD-58: Slack channels linked to projects, Slack threads as project conversations, and each message's place in Slack.

Revision ID: 0027_slack_channels_threads
Revises: 0026_slack_installs
"""
import sqlalchemy as sa

from alembic import op

revision = "0027_slack_channels_threads"
down_revision = "0026_slack_installs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "slack_channels",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("install_id", sa.Integer, sa.ForeignKey("slack_installs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_id", sa.String(32), nullable=False),
        sa.Column("channel_name", sa.String(120), nullable=False),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("install_id", "channel_id", name="uq_slack_channels_install_id"),
        sa.UniqueConstraint("project_id", name="uq_slack_channels_project_id"),
    )
    op.create_index("ix_slack_channels_install_id", "slack_channels", ["install_id"])
    op.create_table(
        "slack_threads",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("install_id", sa.Integer, sa.ForeignKey("slack_installs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_id", sa.String(32), nullable=False),
        sa.Column("thread_ts", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("install_id", "channel_id", "thread_ts", name="uq_slack_threads_install_id"),
    )
    op.create_index("ix_slack_threads_install_id", "slack_threads", ["install_id"])
    op.create_index("ix_slack_threads_project_id", "slack_threads", ["project_id"])
    with op.batch_alter_table("messages") as batch:
        batch.add_column(sa.Column("slack_thread_id", sa.Integer, nullable=True))
        batch.add_column(sa.Column("slack_ts", sa.String(32), nullable=True))
        batch.create_foreign_key(
            "fk_messages_slack_thread_id_slack_threads", "slack_threads", ["slack_thread_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_index("ix_messages_slack_thread_id", ["slack_thread_id"])


def downgrade() -> None:
    with op.batch_alter_table("messages") as batch:
        batch.drop_index("ix_messages_slack_thread_id")
        batch.drop_constraint("fk_messages_slack_thread_id_slack_threads", type_="foreignkey")
        batch.drop_column("slack_ts")
        batch.drop_column("slack_thread_id")
    op.drop_table("slack_threads")
    op.drop_table("slack_channels")
