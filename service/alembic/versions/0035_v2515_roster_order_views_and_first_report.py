"""0035: 督办 2.5.15 通讯录排序号、按人可配置驾驶舱视角及周月会首次填报合标标记。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_members"):
        sm_cols = {c["name"] for c in insp.get_columns("sup_members")}
        if "sort_no" not in sm_cols:
            op.add_column(
                "sup_members",
                sa.Column("sort_no", sa.Integer(), nullable=False, server_default="1000"),
            )
        if "dashboard_views" not in sm_cols:
            op.add_column(
                "sup_members",
                sa.Column("dashboard_views", sa.Text(), nullable=True),
            )

    if insp.has_table("sup_reports"):
        rep_cols = {c["name"] for c in insp.get_columns("sup_reports")}
        if "is_first_report" not in rep_cols:
            op.add_column(
                "sup_reports",
                sa.Column(
                    "is_first_report",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )

    if insp.has_table("departments"):
        d_cols = {c["name"] for c in insp.get_columns("departments")}
        if "head_users" not in d_cols:
            op.add_column(
                "departments",
                sa.Column("head_users", sa.Text(), nullable=False, server_default="[]"),
            )

    if insp.has_table("sup_task_depts"):
        td_cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
        if "dept_heads" not in td_cols:
            op.add_column(
                "sup_task_depts",
                sa.Column("dept_heads", sa.Text(), nullable=False, server_default="[]"),
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    is_sqlite = bind.dialect.name == "sqlite"

    for tbl, col in (
        ("sup_task_depts", "dept_heads"),
        ("departments", "head_users"),
        ("sup_reports", "is_first_report"),
    ):
        if insp.has_table(tbl) and col in {c["name"] for c in insp.get_columns(tbl)}:
            if is_sqlite:
                with op.batch_alter_table(tbl) as batch_op:
                    batch_op.drop_column(col)
            else:
                op.drop_column(tbl, col)

    if insp.has_table("sup_members"):
        sm_cols = {c["name"] for c in insp.get_columns("sup_members")}
        for col in ("dashboard_views", "sort_no"):
            if col in sm_cols:
                if is_sqlite:
                    with op.batch_alter_table("sup_members") as batch_op:
                        batch_op.drop_column(col)
                else:
                    op.drop_column("sup_members", col)
