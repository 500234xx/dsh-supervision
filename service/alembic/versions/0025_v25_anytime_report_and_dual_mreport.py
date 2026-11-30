"""0025: 督办 2.5 常态随时填报、流转撤回重填与周报+月报双周期公文汇报数据库演进。

1. sup_reports：移除原先锁死单周期单条记录的唯一约束/索引
   （sup_reports_task_dept_period_key / uq_sup_reports_period 等），改为仅对未完结的
   open 状态生效的部分唯一索引，确保同一自然周/月/季内审结一轮后可随时再次填报进展或报结。
2. sup_mreport_issues：新增 period_type VARCHAR(16) NOT NULL DEFAULT 'monthly'，
   将原单列 month 唯一约束升级为 (period_type, month) 联合唯一约束。
3. sup_mreport_templates：新增 period_type VARCHAR(16) NOT NULL DEFAULT 'monthly'，
   幂等预置月报与周报两套五列公文默认模板。
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


_MONTHLY_OFFICIAL_CFG = {
    "sections": [
        "上月工作开展情况",
        "本月工作计划",
        "工作提醒",
        "存在问题及建议",
    ],
    "tables": [
        {
            "name": "年度重点工作开展情况表",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": ["Ⅰ级分类", "Ⅱ级分类", "任务内容", "牵头部门（中心）", "工作进展"],
        },
        {
            "name": "配合重点工作开展情况表",
            "role_kind": "coop",
            "layout": "official_5col",
            "columns": ["Ⅰ级分类", "Ⅱ级分类", "任务内容", "牵头部门（中心）", "工作进展"],
        },
    ],
}

_WEEKLY_OFFICIAL_CFG = {
    "sections": [
        "本周工作开展情况",
        "下周工作计划",
        "工作提醒",
        "存在问题及建议",
    ],
    "tables": [
        {
            "name": "重点工作开展情况表",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": ["Ⅰ级分类", "Ⅱ级分类", "任务内容", "牵头部门（中心）", "工作进展"],
        },
        {
            "name": "配合重点工作开展情况表",
            "role_kind": "coop",
            "layout": "official_5col",
            "columns": ["Ⅰ级分类", "Ⅱ级分类", "任务内容", "牵头部门（中心）", "工作进展"],
        },
    ],
}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    is_sqlite = bind.dialect.name == "sqlite"

    # 1. sup_reports：移除单周期单条死锁唯一约束，改为仅对 open 待填单生效的部分唯一索引
    if insp.has_table("sup_reports"):
        target_col_sets = (
            {"task_id", "dept_id", "period_kind", "period_start"},
            {"task_id", "period_kind", "period_start"},
            {"task_id", "period_start"},
        )
        ucs = insp.get_unique_constraints("sup_reports")
        if is_sqlite:
            drop_ucs = [
                uc["name"]
                for uc in ucs
                if uc.get("name") and set(uc.get("column_names") or []) in target_col_sets
            ]
            if drop_ucs:
                with op.batch_alter_table("sup_reports") as batch_op:
                    for uc_name in drop_ucs:
                        batch_op.drop_constraint(uc_name, type_="unique")
        else:
            for uc in ucs:
                uc_name = uc.get("name")
                if uc_name and set(uc.get("column_names") or []) in target_col_sets:
                    op.drop_constraint(uc_name, "sup_reports", type_="unique")

        for idx in insp.get_indexes("sup_reports"):
            idx_name = idx.get("name")
            if (
                idx.get("unique")
                and idx_name
                and idx_name != "uq_sup_reports_open_period"
                and set(idx.get("column_names") or []) in target_col_sets
            ):
                op.drop_index(idx_name, table_name="sup_reports")

        bind.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_sup_reports_open_period"
                " ON sup_reports (task_id, dept_id, period_kind, period_start)"
                " WHERE status = 'open'"
            )
        )

    # 2. sup_mreport_templates：增加 period_type 并预置月报/周报标准公文模板
    if insp.has_table("sup_mreport_templates"):
        tpl_cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
        if "period_type" not in tpl_cols:
            op.add_column(
                "sup_mreport_templates",
                sa.Column(
                    "period_type",
                    sa.String(16),
                    nullable=False,
                    server_default="monthly",
                ),
            )

        # 将旧默认模板（若存在且表配置仍含裸露“任务编号”列）升级为 5 列公文结构
        rows = bind.execute(
            sa.text("SELECT id, name, config FROM sup_mreport_templates ORDER BY id")
        ).mappings().all()
        has_monthly = False
        has_weekly = False
        for r in rows:
            try:
                cfg_obj = json.loads(r["config"] or "{}")
            except Exception:
                cfg_obj = {}
            pt = "weekly" if "周报" in str(r["name"] or "") else "monthly"
            if pt == "weekly":
                has_weekly = True
            else:
                has_monthly = True
            tbs = cfg_obj.get("tables") if isinstance(cfg_obj, dict) else None
            if (
                r["name"] in ("公司标准部门工作月报模板", "标准主配分章月报模板", "标准公文月报模板")
                and isinstance(tbs, list)
                and any("任务编号" in (t.get("columns") or []) for t in tbs if isinstance(t, dict))
            ):
                bind.execute(
                    sa.text(
                        "UPDATE sup_mreport_templates SET name = :n, config = :c, period_type = 'monthly'"
                        " WHERE id = :i"
                    ),
                    {
                        "n": "标准公文月报模板",
                        "c": json.dumps(_MONTHLY_OFFICIAL_CFG, ensure_ascii=False),
                        "i": r["id"],
                    },
                )

        def _seed_tpl(t_name: str, pt: str, cfg: dict) -> None:
            cols = ["name", "period_type", "config"]
            vals = [":n", ":pt", ":c"]
            params = {
                "n": t_name,
                "pt": pt,
                "c": json.dumps(cfg, ensure_ascii=False),
            }
            if "enabled" in tpl_cols:
                cols.append("enabled")
                vals.append("true")
            if "created_by" in tpl_cols:
                cols.append("created_by")
                vals.append("'system'")
            if "created_at" in tpl_cols:
                cols.append("created_at")
                vals.append("CURRENT_TIMESTAMP")
            bind.execute(
                sa.text(
                    f"INSERT INTO sup_mreport_templates ({', '.join(cols)})"
                    f" VALUES ({', '.join(vals)})"
                ),
                params,
            )

        if not has_monthly:
            _seed_tpl("标准公文月报模板", "monthly", _MONTHLY_OFFICIAL_CFG)
        if not has_weekly:
            _seed_tpl("标准公文周报模板", "weekly", _WEEKLY_OFFICIAL_CFG)

    # 3. sup_mreport_issues：增加 period_type 并将单列 month 唯一约束替换为 (period_type, month)
    if insp.has_table("sup_mreport_issues"):
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        if "period_type" not in iss_cols:
            op.add_column(
                "sup_mreport_issues",
                sa.Column(
                    "period_type",
                    sa.String(16),
                    nullable=False,
                    server_default="monthly",
                ),
            )
        bind.execute(
            sa.text(
                "UPDATE sup_mreport_issues SET period_type = 'weekly'"
                " WHERE month LIKE '____-W__' AND period_type = 'monthly'"
            )
        )

        insp = sa.inspect(bind)
        iss_ucs = insp.get_unique_constraints("sup_mreport_issues")
        has_pair_uc = any(
            set(uc.get("column_names") or []) == {"period_type", "month"}
            for uc in iss_ucs
        )
        single_month_ucs = [
            uc["name"]
            for uc in iss_ucs
            if uc.get("name") and set(uc.get("column_names") or []) == {"month"}
        ]
        if is_sqlite:
            if single_month_ucs or not has_pair_uc:
                with op.batch_alter_table("sup_mreport_issues") as batch_op:
                    for uc_name in single_month_ucs:
                        batch_op.drop_constraint(uc_name, type_="unique")
                    if not has_pair_uc:
                        batch_op.create_unique_constraint(
                            "uq_mreport_issue_period", ["period_type", "month"]
                        )
        else:
            for uc_name in single_month_ucs:
                op.drop_constraint(uc_name, "sup_mreport_issues", type_="unique")
            if not has_pair_uc:
                op.create_unique_constraint(
                    "uq_mreport_issue_period",
                    "sup_mreport_issues",
                    ["period_type", "month"],
                )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    is_sqlite = bind.dialect.name == "sqlite"

    if insp.has_table("sup_mreport_issues"):
        iss_ucs = insp.get_unique_constraints("sup_mreport_issues")
        pair_ucs = [
            uc["name"]
            for uc in iss_ucs
            if uc.get("name") and set(uc.get("column_names") or []) == {"period_type", "month"}
        ]
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        if is_sqlite:
            with op.batch_alter_table("sup_mreport_issues") as batch_op:
                for uc_name in pair_ucs:
                    batch_op.drop_constraint(uc_name, type_="unique")
                if "period_type" in iss_cols:
                    batch_op.drop_column("period_type")
                batch_op.create_unique_constraint("uq_mreport_issue_month", ["month"])
        else:
            for uc_name in pair_ucs:
                op.drop_constraint(uc_name, "sup_mreport_issues", type_="unique")
            if "period_type" in iss_cols:
                op.drop_column("sup_mreport_issues", "period_type")
            op.create_unique_constraint(
                "uq_mreport_issue_month", "sup_mreport_issues", ["month"]
            )

    if insp.has_table("sup_mreport_templates"):
        tpl_cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
        if "period_type" in tpl_cols:
            op.drop_column("sup_mreport_templates", "period_type")

    if insp.has_table("sup_reports"):
        bind.execute(sa.text("DROP INDEX IF EXISTS uq_sup_reports_open_period"))
