"""AD-156: the Discord server connected to a workspace, and Discord channels linked to projects.

Revision ID: 0030_discord
Revises: 0029_slack_notify
"""
import sqlalchemy as sa

from alembic import op

revision = "0030_discord"
down_revision = "0029_slack_notify"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discord_installs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("workspace_id", sa.Integer, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("guild_id", sa.String(32), nullable=False),
        sa.Column("guild_name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("error", sa.Text, nullable=False),
        sa.Column("installed_by_user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint("status IN ('active', 'broken')", name="status"),
        sa.UniqueConstraint("workspace_id", name="uq_discord_installs_workspace_id"),
        sa.UniqueConstraint("guild_id", name="uq_discord_installs_guild_id"),
    )
    op.create_table(
        "discord_channels",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("install_id", sa.Integer, sa.ForeignKey("discord_installs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_id", sa.String(32), nullable=False),
        sa.Column("channel_name", sa.String(120), nullable=False),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("install_id", "channel_id", name="uq_discord_channels_install_id"),
        sa.UniqueConstraint("project_id", name="uq_discord_channels_project_id"),
    )
    op.create_index("ix_discord_channels_install_id", "discord_channels", ["install_id"])


def downgrade() -> None:
    op.drop_table("discord_channels")
    op.drop_table("discord_installs")
