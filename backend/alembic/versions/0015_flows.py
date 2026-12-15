"""AD-72: flows (saved n8n webhooks per project).

Revision ID: 0015_flows
Revises: 0014_message_approval_card
"""
import sqlalchemy as sa

from alembic import op

revision = "0015_flows"
down_revision = "0014_message_approval_card"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "flows",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("webhook_url", sa.String(2000), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("inputs", sa.Text, nullable=False),
        sa.Column("needs_approval", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("project_id", "name", name="uq_flows_project_id"),
    )
    op.create_index("ix_flows_project_id", "flows", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_flows_project_id", table_name="flows")
    op.drop_table("flows")
