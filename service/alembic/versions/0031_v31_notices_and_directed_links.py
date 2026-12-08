"""0031: 督办 2.2.2 任务退回全链路知晓表（sup_task_notices）与有向任务关联关系（sup_task_links.relation_type）。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_task_links"):
        cols = {c["name"] for c in insp.get_columns("sup_task_links")}
        if "relation_type" not in cols:
            op.add_column(
                "sup_task_links",
                sa.Column("relation_type", sa.Text(), nullable=False, server_default="equal"),
            )

    if not insp.has_table("sup_task_notices"):
        op.create_table(
            "sup_task_notices",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("task_id", sa.Integer(), nullable=False),
            sa.Column("dept_id", sa.Integer(), nullable=True),
            sa.Column("notice_kind", sa.Text(), nullable=False, server_default="return_notice"),
            sa.Column("ref_stage", sa.Text(), nullable=False, server_default=""),
            sa.Column("ref_id", sa.Integer(), nullable=True),
            sa.Column("actor", sa.Text(), nullable=False, server_default=""),
            sa.Column("comment", sa.Text(), nullable=False, server_default=""),
            sa.Column("target_username", sa.Text(), nullable=False),
            sa.Column("target_role", sa.Text(), nullable=False, server_default=""),
            sa.Column("acked_at", sa.Text(), nullable=True),
            sa.Column("created_at", sa.Text(), nullable=False),
        )
        op.create_index(
            "ix_sup_task_notices_user_ack",
            "sup_task_notices",
            ["target_username", "acked_at"],
        )
        op.create_index(
            "ix_sup_task_notices_task",
            "sup_task_notices",
            ["task_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_task_notices"):
        op.drop_table("sup_task_notices")
    if insp.has_table("sup_task_links"):
        cols = {c["name"] for c in insp.get_columns("sup_task_links")}
        if "relation_type" in cols:
            op.drop_column("sup_task_links", "relation_type")
