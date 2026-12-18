"""AD-42: who may summon a project's agents from other projects, and who posted each message.

Revision ID: 0020_summons
Revises: 0019_project_workspace_invites
"""
import sqlalchemy as sa

from alembic import op

revision = "0020_summons"
down_revision = "0019_project_workspace_invites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("summons", sa.String(10), nullable=False, server_default="anyone"))
        batch.create_check_constraint("summons", "summons IN ('anyone', 'managers', 'off')")
    with op.batch_alter_table("messages") as batch:
        batch.add_column(sa.Column("user_id", sa.Integer, nullable=True))
        batch.create_foreign_key("fk_messages_user_id_users", "users", ["user_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("messages") as batch:
        batch.drop_constraint("fk_messages_user_id_users", type_="foreignkey")
        batch.drop_column("user_id")
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint("summons", type_="check")
        batch.drop_column("summons")
