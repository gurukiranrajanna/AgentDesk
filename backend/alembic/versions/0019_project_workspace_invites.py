"""AD-36: projects belong to a workspace, and workspaces have invites.

Existing projects move into the first workspace (the V1 owner's, made by 0018).

Revision ID: 0019_project_workspace_invites
Revises: 0018_workspaces_and_audit
"""
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision = "0019_project_workspace_invites"
down_revision = "0018_workspaces_and_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    has_projects = conn.execute(sa.text("SELECT 1 FROM projects LIMIT 1")).first() is not None
    home = conn.execute(sa.text("SELECT id FROM workspaces ORDER BY id LIMIT 1")).scalar()
    if has_projects and home is None:
        # Projects with no user at all: keep them in a workspace of their own until someone claims it.
        now = datetime.now(UTC).replace(tzinfo=None)
        home = conn.execute(
            sa.text("INSERT INTO workspaces (name, created_at) VALUES ('My workspace', :now) RETURNING id"), {"now": now}
        ).scalar_one()

    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("workspace_id", sa.Integer, nullable=True))
    if has_projects:
        conn.execute(sa.text("UPDATE projects SET workspace_id = :ws"), {"ws": home})
    with op.batch_alter_table("projects") as batch:
        batch.alter_column("workspace_id", existing_type=sa.Integer, nullable=False)
        batch.create_foreign_key(
            "fk_projects_workspace_id_workspaces", "workspaces", ["workspace_id"], ["id"], ondelete="CASCADE"
        )
        batch.create_index("ix_projects_workspace_id", ["workspace_id"])

    op.create_table(
        "workspace_invites",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("workspace_id", sa.Integer, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("invited_by_user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("accepted_at", sa.DateTime, nullable=True),
        sa.Column("accepted_by_user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("revoked_at", sa.DateTime, nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_workspace_invites_token_hash"),
        sa.CheckConstraint("role IN ('admin', 'member')", name="role"),
    )
    op.create_index("ix_workspace_invites_workspace_id", "workspace_invites", ["workspace_id"])


def downgrade() -> None:
    op.drop_table("workspace_invites")
    with op.batch_alter_table("projects") as batch:
        batch.drop_index("ix_projects_workspace_id")
        batch.drop_constraint("fk_projects_workspace_id_workspaces", type_="foreignkey")
        batch.drop_column("workspace_id")
