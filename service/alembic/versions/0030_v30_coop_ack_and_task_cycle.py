"""0030: 督办 2.2.1 主配职责拆分、配合极简知晓、全量纳入驾驶舱及任务级周履约。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_task_depts"):
        cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
        if "acked_at" not in cols:
            op.add_column("sup_task_depts", sa.Column("acked_at", sa.Text(), nullable=True))
        if "acked_by" not in cols:
            op.add_column("sup_task_depts", sa.Column("acked_by", sa.Text(), nullable=True))

        # 清理历史配合支线领导/完成标准/评定，并迁移至新配合状态机
        bind.execute(
            sa.text(
                "UPDATE sup_task_depts"
                " SET lead_leader = NULL, lead_leaders = '[]',"
                " standard = '', accept_criteria = '', score = NULL"
                " WHERE kind = 'coop'"
            )
        )
        # 父任务已归档的配合支线统一标为 archived
        bind.execute(
            sa.text(
                "UPDATE sup_task_depts SET line_status = 'archived'"
                " WHERE kind = 'coop' AND task_id IN ("
                "   SELECT id FROM sup_tasks WHERE stage = 'archived'"
                " )"
            )
        )
        # 在办配合支线：无执行人保持 pending_assign（returned_inspector 保留）
        bind.execute(
            sa.text(
                "UPDATE sup_task_depts SET line_status = 'pending_assign'"
                " WHERE kind = 'coop'"
                " AND task_id IN (SELECT id FROM sup_tasks WHERE stage != 'archived')"
                " AND (executor IS NULL OR TRIM(executor) = '')"
                " AND line_status != 'returned_inspector'"
            )
        )
        # 在办配合支线：已有执行人且曾生效/完成者直接迁移为 coop_acked，否则待知晓 pending_ack
        bind.execute(
            sa.text(
                "UPDATE sup_task_depts SET line_status = 'coop_acked'"
                " WHERE kind = 'coop'"
                " AND task_id IN (SELECT id FROM sup_tasks WHERE stage != 'archived')"
                " AND executor IS NOT NULL AND TRIM(executor) != ''"
                " AND line_status IN ('active', 'branch_approved', 'line_completed', 'coop_acked')"
            )
        )
        bind.execute(
            sa.text(
                "UPDATE sup_task_depts SET line_status = 'pending_ack'"
                " WHERE kind = 'coop'"
                " AND task_id IN (SELECT id FROM sup_tasks WHERE stage != 'archived')"
                " AND executor IS NOT NULL AND TRIM(executor) != ''"
                " AND line_status NOT IN ('coop_acked', 'archived', 'returned_inspector')"
            )
        )

    if insp.has_table("sup_tasks"):
        bind.execute(sa.text("UPDATE sup_tasks SET included = :t WHERE included = :f"), {"t": True, "f": False})

    # 作废配合支线在途周期填报与在途审批步骤
    if insp.has_table("sup_reports") and insp.has_table("sup_task_depts"):
        bind.execute(
            sa.text(
                "UPDATE sup_reports SET status = 'voided', report_status = '已作废'"
                " WHERE status IN ('open', 'flow')"
                " AND EXISTS ("
                "   SELECT 1 FROM sup_task_depts d"
                "   WHERE d.task_id = sup_reports.task_id"
                "     AND d.dept_id = sup_reports.dept_id"
                "     AND d.kind = 'coop'"
                " )"
            )
        )
    if insp.has_table("sup_steps") and insp.has_table("sup_task_depts"):
        bind.execute(
            sa.text(
                "UPDATE sup_steps SET status = 'voided'"
                " WHERE status IN ('active', 'pending')"
                " AND dept_id IS NOT NULL"
                " AND EXISTS ("
                "   SELECT 1 FROM sup_task_depts d"
                "   WHERE d.task_id = sup_steps.task_id"
                "     AND d.dept_id = sup_steps.dept_id"
                "     AND d.kind = 'coop'"
                " )"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_task_depts"):
        cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
        if "acked_by" in cols:
            op.drop_column("sup_task_depts", "acked_by")
        if "acked_at" in cols:
            op.drop_column("sup_task_depts", "acked_at")
