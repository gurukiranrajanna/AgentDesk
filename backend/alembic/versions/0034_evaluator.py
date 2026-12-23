"""AD-160: a reviewer agent checks other agents' replies, per project, and its verdicts are kept.

Revision ID: 0034_evaluator
Revises: 0032_llm_providers
"""
import sqlalchemy as sa

from alembic import op

revision = "0034_evaluator"
down_revision = "0032_llm_providers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("evaluator_agent_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_projects_evaluator_agent_id_agents", "agents", ["evaluator_agent_id"], ["id"], ondelete="SET NULL"
        )
    op.create_table(
        "evaluations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("evaluator_agent_id", sa.Integer(), nullable=True),
        sa.Column("verdict", sa.String(10), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.Column("cost_micros", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("verdict IN ('pass', 'concern', 'unclear', 'error')", name=op.f("ck_evaluations_verdict")),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name=op.f("fk_evaluations_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_evaluations_run_id_runs"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], name=op.f("fk_evaluations_message_id_messages"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["evaluator_agent_id"], ["agents.id"], name=op.f("fk_evaluations_evaluator_agent_id_agents"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluations")),
        sa.UniqueConstraint("run_id", name=op.f("uq_evaluations_run_id")),
    )
    op.create_index(op.f("ix_evaluations_project_id"), "evaluations", ["project_id"])
    op.create_index(op.f("ix_evaluations_message_id"), "evaluations", ["message_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_evaluations_message_id"), table_name="evaluations")
    op.drop_index(op.f("ix_evaluations_project_id"), table_name="evaluations")
    op.drop_table("evaluations")
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint("fk_projects_evaluator_agent_id_agents", type_="foreignkey")
        batch.drop_column("evaluator_agent_id")
