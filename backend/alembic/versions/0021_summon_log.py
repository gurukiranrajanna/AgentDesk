"""AD-44: a log of agents summoned across projects, run or refused.

Revision ID: 0021_summon_log
Revises: 0020_summons
"""
import sqlalchemy as sa

from alembic import op

revision = "0021_summon_log"
down_revision = "0020_summons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "summons",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("workspace_id", sa.Integer, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_project_name", sa.String(120), nullable=False),
        sa.Column("target_project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("target_project_name", sa.String(120), nullable=False),
        sa.Column("agent_id", sa.Integer, sa.ForeignKey("agents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agent_handle", sa.String(32), nullable=False),
        sa.Column("by_user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("by_agent_id", sa.Integer, sa.ForeignKey("agents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("by_agent_mention", sa.String(160), nullable=False),
        sa.Column("message_id", sa.Integer, sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("outcome", sa.String(10), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint("outcome IN ('ran', 'refused')", name="outcome"),
    )
    for column in ("workspace_id", "source_project_id", "target_project_id", "agent_id", "created_at"):
        op.create_index(f"ix_summons_{column}", "summons", [column])


def downgrade() -> None:
    op.drop_table("summons")
