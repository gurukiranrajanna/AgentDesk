"""AD-70: project memory facts.

Revision ID: 0008_memory_facts
Revises: 0007_settings
"""
import sqlalchemy as sa

from alembic import op

revision = "0008_memory_facts"
down_revision = "0007_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memory_facts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("source_message_id", sa.Integer, sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_memory_facts_project_id", "memory_facts", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_memory_facts_project_id", table_name="memory_facts")
    op.drop_table("memory_facts")
