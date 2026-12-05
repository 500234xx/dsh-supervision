"""0028: 督办 2.8 填报线下汇报/无进展标识、质检可见范围策略与多中心支线分管领导 1 对 1 修正。

1. sup_reports：新增 offline_reported（已线下汇报领导，跳过 AI 空话套话检测）与
   no_progress（本周期无新进展，免往上推、免审批直接完成本期）。
2. sup_task_depts：修复多主办中心任务因顶层合并导致各支线串入他中心分管领导的历史记录，
   使各中心支线严格仅绑定本中心自己的分管领导（dept_roles.role = 'leader'）。
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_reports"):
        cols = {c["name"] for c in insp.get_columns("sup_reports")}
        if "offline_reported" not in cols:
            op.add_column(
                "sup_reports",
                sa.Column(
                    "offline_reported",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.text("false"),
                ),
            )
        if "no_progress" not in cols:
            op.add_column(
                "sup_reports",
                sa.Column(
                    "no_progress",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.text("false"),
                ),
            )

    if insp.has_table("sup_task_depts") and insp.has_table("dept_roles"):
        dept_ldr_map = {
            int(r["dept_id"]): str(r["username"]).strip()
            for r in bind.execute(
                sa.text("SELECT dept_id, username FROM dept_roles WHERE role = 'leader'")
            ).mappings().all()
            if r.get("username")
        }
        if dept_ldr_map:
            resp_rows = bind.execute(
                sa.text(
                    "SELECT id, task_id, dept_id, lead_leaders"
                    " FROM sup_task_depts WHERE kind = 'resp' ORDER BY task_id, id"
                )
            ).mappings().all()
            by_task: dict[int, list[dict]] = {}
            for row in resp_rows:
                by_task.setdefault(int(row["task_id"]), []).append(dict(row))

            for _tid, t_lines in by_task.items():
                if len(t_lines) < 2:
                    continue
                expected_union: list[str] = []
                for ln in t_lines:
                    dl = dept_ldr_map.get(int(ln["dept_id"]))
                    if dl and dl not in expected_union:
                        expected_union.append(dl)
                if len(expected_union) < 2:
                    continue
                for ln in t_lines:
                    own_ldr = dept_ldr_map.get(int(ln["dept_id"]))
                    if not own_ldr:
                        continue
                    try:
                        cur_lls = json.loads(ln.get("lead_leaders") or "[]")
                    except Exception:
                        cur_lls = []
                    if isinstance(cur_lls, list) and cur_lls == expected_union:
                        bind.execute(
                            sa.text(
                                "UPDATE sup_task_depts"
                                " SET lead_leader = :u, lead_leaders = :uls"
                                " WHERE id = :id"
                            ),
                            {
                                "u": own_ldr,
                                "uls": json.dumps([own_ldr], ensure_ascii=False),
                                "id": ln["id"],
                            },
                        )


def downgrade() -> None:
    pass
