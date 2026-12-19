"""AD-47: workflows, a project's own ordered steps, kept as a draft and a published copy.

Revision ID: 0022_workflows
Revises: 0021_summon_log
"""
import sqlalchemy as sa

from alembic import op

revision = "0022_workflows"
down_revision = "0021_summon_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflows",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("definition", sa.Text, nullable=False),
        sa.Column("published_definition", sa.Text, nullable=True),
        sa.Column("published_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("project_id", "name", name="uq_workflows_project_id"),
    )
    op.create_index("ix_workflows_project_id", "workflows", ["project_id"])


def downgrade() -> None:
    op.drop_table("workflows")
