"""AD-69: artifact versions, and the artifact's current version.

Revision ID: 0012_artifact_versions
Revises: 0011_artifacts
"""
import sqlalchemy as sa

from alembic import op

revision = "0012_artifact_versions"
down_revision = "0011_artifacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artifact_versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("artifact_id", sa.Integer, sa.ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("created_by_agent_id", sa.Integer, sa.ForeignKey("agents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("artifact_id", "version_number", name="uq_artifact_versions_artifact_id"),
    )
    op.create_index("ix_artifact_versions_artifact_id", "artifact_versions", ["artifact_id"])
    with op.batch_alter_table("artifacts") as batch:
        batch.add_column(sa.Column("current_version_id", sa.Integer, nullable=True))
        batch.create_foreign_key(
            "fk_artifacts_current_version_id_artifact_versions", "artifact_versions",
            ["current_version_id"], ["id"], ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("artifacts") as batch:
        batch.drop_constraint("fk_artifacts_current_version_id_artifact_versions", type_="foreignkey")
        batch.drop_column("current_version_id")
    op.drop_index("ix_artifact_versions_artifact_id", table_name="artifact_versions")
    op.drop_table("artifact_versions")
