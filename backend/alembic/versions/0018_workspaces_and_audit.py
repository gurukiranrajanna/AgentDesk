"""AD-74: workspaces, workspace members and the audit log. An existing owner gets a workspace of their own.

Revision ID: 0018_workspaces_and_audit
Revises: 0017_flow_send_board
"""
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision = "0018_workspaces_and_audit"
down_revision = "0017_flow_send_board"
branch_labels = None
depends_on = None


def upgrade() -> None:
    workspaces = op.create_table(
        "workspaces",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("created_by_user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    members = op.create_table(
        "workspace_members",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("workspace_id", sa.Integer, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_workspace_user"),
        sa.CheckConstraint("role IN ('owner', 'admin', 'member')", name="role"),
    )
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"])
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("workspace_id", sa.Integer, sa.ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("entity", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(60), nullable=False),
        sa.Column("fields", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint("action IN ('create', 'update', 'delete')", name="action"),
    )
    op.create_index("ix_audit_log_workspace_id", "audit_log", ["workspace_id"])
    op.create_index("ix_audit_log_user_id", "audit_log", ["user_id"])
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])

    # V1 had one owner. Give each existing user a workspace they own, so their data has a home in V2.
    conn = op.get_bind()
    now = datetime.now(UTC).replace(tzinfo=None)
    for (user_id,) in conn.execute(sa.text("SELECT id FROM users ORDER BY id")).all():
        ws_id = conn.execute(
            workspaces.insert().values(name="My workspace", created_by_user_id=user_id, created_at=now).returning(workspaces.c.id)
        ).scalar_one()
        conn.execute(members.insert().values(workspace_id=ws_id, user_id=user_id, role="owner", created_at=now))


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_table("workspace_members")
    op.drop_table("workspaces")
