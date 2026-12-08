"""0033: 督办 2.4.0 九大业务治理模块（只读监督视野、配合随手记、里程碑、无损草稿、周月报回写联动提醒、期次统计窗/截稿/总报告与经办人素材征集表）。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1. sup_members: 全公司只读监督视野开关 company_readonly_view (P0-3)
    if insp.has_table("sup_members"):
        cols = {c["name"] for c in insp.get_columns("sup_members")}
        if "company_readonly_view" not in cols:
            op.add_column(
                "sup_members",
                sa.Column(
                    "company_readonly_view",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )

    # 2. sup_task_depts: 配合随手记、阶段里程碑、变更无损草稿与周月报回写状态提示 (P0-1, P0-2, P1-2, P1-3)
    if insp.has_table("sup_task_depts"):
        cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
        for col_name in (
            "coop_note",
            "coop_note_by",
            "coop_note_at",
            "milestones",
            "saved_draft",
            "mreport_sync_hint",
        ):
            if col_name not in cols:
                op.add_column(
                    "sup_task_depts",
                    sa.Column(col_name, sa.Text(), nullable=True),
                )

    # 3. sup_mreport_issues: 期次报送截稿时间、例会实绩统计时间窗与公司级综合总报告草稿 (P1-1, P2-1)
    if insp.has_table("sup_mreport_issues"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col_name in (
            "submit_deadline",
            "stats_from",
            "stats_to",
            "master_sections",
        ):
            if col_name not in cols:
                op.add_column(
                    "sup_mreport_issues",
                    sa.Column(col_name, sa.Text(), nullable=True),
                )

    # 4. sup_mreport_inputs: 部门内周月报向经办人一键征集素材表 (P0-4)
    if not insp.has_table("sup_mreport_inputs"):
        op.create_table(
            "sup_mreport_inputs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("mreport_id", sa.Integer(), nullable=False),
            sa.Column("issue_id", sa.Integer(), nullable=False),
            sa.Column("dept_id", sa.Integer(), nullable=False),
            sa.Column("assignee", sa.Text(), nullable=False),
            sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
            sa.Column("task_updates", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("next_plan_note", sa.Text(), nullable=False, server_default=""),
            sa.Column("requested_by", sa.Text(), nullable=False, server_default=""),
            sa.Column("requested_at", sa.Text(), nullable=False, server_default=""),
            sa.Column("submitted_at", sa.Text(), nullable=True),
            sa.Column("adopted_at", sa.Text(), nullable=True),
            sa.UniqueConstraint(
                "mreport_id",
                "assignee",
                name="uq_sup_mreport_inputs_mr_assignee",
            ),
        )
        op.create_index(
            "ix_sup_mreport_inputs_mreport_id",
            "sup_mreport_inputs",
            ["mreport_id"],
        )
        op.create_index(
            "ix_sup_mreport_inputs_assignee",
            "sup_mreport_inputs",
            ["assignee"],
        )
    else:
        idx_names = {ix.get("name") for ix in insp.get_indexes("sup_mreport_inputs")}
        if "ix_sup_mreport_inputs_mreport_id" not in idx_names:
            op.create_index(
                "ix_sup_mreport_inputs_mreport_id",
                "sup_mreport_inputs",
                ["mreport_id"],
            )
        if "ix_sup_mreport_inputs_assignee" not in idx_names:
            op.create_index(
                "ix_sup_mreport_inputs_assignee",
                "sup_mreport_inputs",
                ["assignee"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_mreport_inputs"):
        idx_names = {ix.get("name") for ix in insp.get_indexes("sup_mreport_inputs")}
        if "ix_sup_mreport_inputs_assignee" in idx_names:
            op.drop_index("ix_sup_mreport_inputs_assignee", table_name="sup_mreport_inputs")
        if "ix_sup_mreport_inputs_mreport_id" in idx_names:
            op.drop_index("ix_sup_mreport_inputs_mreport_id", table_name="sup_mreport_inputs")
        op.drop_table("sup_mreport_inputs")

    if insp.has_table("sup_mreport_issues"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col in ("master_sections", "stats_to", "stats_from", "submit_deadline"):
            if col in cols:
                op.drop_column("sup_mreport_issues", col)

    if insp.has_table("sup_task_depts"):
        cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
        for col in (
            "mreport_sync_hint",
            "saved_draft",
            "milestones",
            "coop_note_at",
            "coop_note_by",
            "coop_note",
        ):
            if col in cols:
                op.drop_column("sup_task_depts", col)

    if insp.has_table("sup_members"):
        cols = {c["name"] for c in insp.get_columns("sup_members")}
        if "company_readonly_view" in cols:
            op.drop_column("sup_members", "company_readonly_view")
