"""AD-57: the Slack workspace connected to each AgentDesk workspace.

Revision ID: 0026_slack_installs
Revises: 0025_run_workflow_link
"""
import sqlalchemy as sa

from alembic import op

revision = "0026_slack_installs"
down_revision = "0025_run_workflow_link"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "slack_installs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("workspace_id", sa.Integer, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team_id", sa.String(32), nullable=False),
        sa.Column("team_name", sa.String(120), nullable=False),
        sa.Column("bot_user_id", sa.String(32), nullable=False),
        sa.Column("encrypted_token", sa.Text, nullable=False),
        sa.Column("scopes", sa.Text, nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("error", sa.Text, nullable=False),
        sa.Column("installed_by_user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint("status IN ('active', 'broken')", name="status"),
        sa.UniqueConstraint("workspace_id", name="uq_slack_installs_workspace_id"),
        sa.UniqueConstraint("team_id", name="uq_slack_installs_team_id"),
    )


def downgrade() -> None:
    op.drop_table("slack_installs")
