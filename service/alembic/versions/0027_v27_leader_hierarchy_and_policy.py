"""0027: 督办 2.7 两级领导权责闭环、向任务下达领导阶段专报与全类别开启下达领导演进。

1. sup_leader_reports：新增牵头领导向任务下达领导随时发起「阶段汇报」表，
   支持大领导待办审阅批复与全生命周期留痕。
2. sup_categories：升级存量预置类别「月度目标任务 (YDMB)」与「领导指示批示任务 (LDZS)」，
   默认开启 fields.issue_leader = true（支持督办专责后续在规则配置按需调整）。
3. sup_tasks：对存量未配置 issue_leaders 且系统已设单位主要负责人（principal）的任务，
   回填默认任务下达领导，对齐「任务牵头领导向任务下达领导汇报负责」闭环。
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not insp.has_table("sup_leader_reports"):
        op.create_table(
            "sup_leader_reports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_id", sa.Integer(), nullable=False, index=True),
            sa.Column("author", sa.Text(), nullable=False),
            sa.Column("target_leaders", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
            sa.Column("reply_comment", sa.Text(), nullable=False, server_default=""),
            sa.Column("replied_by", sa.Text(), nullable=True),
            sa.Column("replied_at", sa.Text(), nullable=True),
            sa.Column("created_at", sa.Text(), nullable=False),
        )

    if insp.has_table("sup_categories"):
        rows = bind.execute(
            sa.text("SELECT id, code, name, config FROM sup_categories")
        ).mappings().all()
        for r in rows:
            if r["code"] not in ("YDMB", "LDZS") and r["name"] not in ("月度目标任务", "领导指示批示任务"):
                continue
            try:
                cfg = json.loads(r["config"] or "{}")
            except Exception:
                cfg = {}
            if not isinstance(cfg, dict):
                cfg = {}
            fields = cfg.get("fields") if isinstance(cfg.get("fields"), dict) else {}
            fields["issue_leader"] = True
            cfg["fields"] = fields
            bind.execute(
                sa.text("UPDATE sup_categories SET config = :c WHERE id = :i"),
                {"c": json.dumps(cfg, ensure_ascii=False), "i": r["id"]},
            )

    if insp.has_table("sup_tasks") and insp.has_table("platform_roles"):
        prow = bind.execute(
            sa.text("SELECT username FROM platform_roles WHERE role = 'principal' LIMIT 1")
        ).first()
        prin_u = prow[0] if prow and prow[0] else None
        if prin_u:
            ils_json = json.dumps([prin_u], ensure_ascii=False)
            bind.execute(
                sa.text(
                    "UPDATE sup_tasks SET issue_leader = :u, issue_leaders = :ils,"
                    " principal = COALESCE(principal, :u)"
                    " WHERE (issue_leader IS NULL OR issue_leader = '')"
                    " AND (issue_leaders IS NULL OR issue_leaders = '' OR issue_leaders = '[]')"
                ),
                {"u": prin_u, "ils": ils_json},
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_leader_reports"):
        op.drop_table("sup_leader_reports")
