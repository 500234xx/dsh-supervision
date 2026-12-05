"""0023: 智能督察督办 2.0 核心数据结构重构。

1. 全局唯一固定任务编号（code）与递增流水号（seq_no），补充一二三级分类、
   有序任务下达领导列表（issue_leaders）、同人后置合并标识（lead_eq_issue）、
   主办合并进度与配合独立进度/滞后点名列。
2. 新增一、二级分类标准词库表 sup_l1_l2_dict 并预置国网信通标准分类词条。
3. 规范预置 5 大标准任务类别（周月会部署任务 / 年度目标任务 / “1388”“235”落地举措 /
   月度目标任务 / 领导指示批示任务）及字段显隐矩阵、驾驶舱统计环图开关（in_cockpit_chart）。
4. 同构对称部门办理支线表 sup_task_depts（kind='resp'|'coop'）：支持可选任务监管主任
   （supervisor_head）、有序牵头领导列表（lead_leaders）、量化完成标准（standard）、
   反馈频率（freq: weekly|monthly|quarterly）、支线生命周期状态（line_status）与四档评分。
5. 新增双向任务编号关联表 sup_task_links、通用佐证附件表 sup_attachments、
   最新要求双推签收目标表 sup_directive_targets，扩展变更频率列 new_freq，清理 1.0 废弃表列。
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


SEED_L1_L2 = [
    ("安全生产", "安全管理", 10),
    ("安全生产", "运行管理", 20),
    ("安全生产", "应急演练", 30),
    ("安全生产", "网络安全", 40),
    ("电力保供", "迎峰度冬", 50),
    ("电力保供", "通信运维", 60),
    ("电力保供", "设备检修", 70),
    ("电力保供", "重保值守", 80),
    ("数智赋能", "平台建设", 90),
    ("数智赋能", "人工智能", 100),
    ("数智赋能", "基层减负", 110),
    ("数智赋能", "数据治理", 120),
    ("企业治理", "经营管理", 130),
    ("企业治理", "合规审计", 140),
    ("企业治理", "队伍建设", 150),
    ("企业治理", "综合行政", 160),
    ("党建引领", "学习教育", 170),
    ("党建引领", "党风廉政", 180),
    ("党建引领", "群团工会", 190),
    ("党建引领", "宣传文化", 200),
]


def _preset_cfg(
    *,
    standard: bool,
    progress_pct: bool,
    dept_head: bool,
    lead_leader: bool,
    issue_leader: bool,
    default_freq: str,
    cockpit_collapse: bool,
    custom_fields: list | None = None,
) -> str:
    return json.dumps(
        {
            "fields": {
                "assign_date": True,
                "l1_l2_l3": True,
                "standard": standard,
                "progress_pct": progress_pct,
                "supervisor_head": True,
                "dept_head": dept_head,
                "lead_leader": lead_leader,
                "issue_leader": issue_leader,
                "coop_depts": True,
                "remark": True,
            },
            "in_cockpit_chart": True,
            "cockpit_collapse": cockpit_collapse,
            "default_freq": default_freq,
            "sources": ["upload", "sheet", "manual"],
            "custom_fields": custom_fields or [],
        },
        ensure_ascii=False,
    )


PRESET_5_CATEGORIES = [
    (
        1,
        "周月会部署任务",
        "ZYH",
        _preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="weekly",
            cockpit_collapse=False,
        ),
    ),
    (
        2,
        "年度目标任务",
        "NDMB",
        _preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="monthly",
            cockpit_collapse=True,
        ),
    ),
    (
        3,
        "“1388”“235”落地举措",
        "L1388_235",
        _preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="quarterly",
            cockpit_collapse=True,
        ),
    ),
    (
        4,
        "月度目标任务",
        "YDMB",
        _preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=False,
            default_freq="monthly",
            cockpit_collapse=True,
        ),
    ),
    (
        5,
        "领导指示批示任务",
        "LDZS",
        _preset_cfg(
            standard=False,
            progress_pct=False,
            dept_head=True,
            lead_leader=False,
            issue_leader=False,
            default_freq="weekly",
            cockpit_collapse=False,
        ),
    ),
]


def upgrade() -> None:
    # 1. 一、二级分类标准词库表
    op.create_table(
        "sup_l1_l2_dict",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("l1_name", sa.Text(), nullable=False),
        sa.Column("l2_name", sa.Text(), nullable=False),
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Text(), nullable=False, server_default="system"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("l1_name", "l2_name", name="uq_sup_l1_l2_dict"),
    )
    conn = op.get_bind()
    for l1, l2, sno in SEED_L1_L2:
        conn.execute(
            sa.text(
                "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, sort_no, created_by)"
                " VALUES (:l1, :l2, :s, 'system')"
                " ON CONFLICT (l1_name, l2_name) DO NOTHING"
            ),
            {"l1": l1, "l2": l2, "s": sno},
        )

    # 2. sup_categories 扩展与 5 大标准类别归一
    op.add_column(
        "sup_categories",
        sa.Column("sort_no", sa.Integer(), nullable=False, server_default="100"),
    )
    op.add_column(
        "sup_categories",
        sa.Column(
            "in_cockpit_chart",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )

    for sort_no, name, code, cfg in PRESET_5_CATEGORIES:
        existing = conn.execute(
            sa.text(
                "SELECT id FROM sup_categories WHERE code = :c OR name = :n LIMIT 1"
            ),
            {"c": code, "n": name},
        ).scalar()
        if existing:
            conn.execute(
                sa.text(
                    "UPDATE sup_categories SET name = :n, code = :c,"
                    " config = :cfg, sort_no = :s, in_cockpit_chart = true,"
                    " enabled = true WHERE id = :i"
                ),
                {"n": name, "c": code, "cfg": cfg, "s": sort_no, "i": existing},
            )
        else:
            conn.execute(
                sa.text(
                    "INSERT INTO sup_categories"
                    " (name, code, enabled, config, sort_no, in_cockpit_chart, created_at)"
                    " VALUES (:n, :c, true, :cfg, :s, true, now()::text)"
                ),
                {"n": name, "c": code, "cfg": cfg, "s": sort_no},
            )

    l1388_id = conn.execute(
        sa.text("SELECT id FROM sup_categories WHERE code = 'L1388_235'")
    ).scalar()
    old_ids = [
        r[0]
        for r in conn.execute(
            sa.text(
                "SELECT id FROM sup_categories"
                " WHERE code IN ('A1388', 'A235')"
                " OR name IN ('\"1388\"落地举措', '\"235\"落地举措', '“1388”落地举措', '“235”落地举措')"
            )
        ).all()
    ]
    if l1388_id and old_ids:
        conn.execute(
            sa.text(
                "UPDATE sup_tasks SET category_id = :target WHERE category_id = ANY(:olds)"
            ),
            {"target": l1388_id, "olds": old_ids},
        )
        conn.execute(
            sa.text(
                "UPDATE sup_imports SET category_id = :target WHERE category_id = ANY(:olds)"
            ),
            {"target": l1388_id, "olds": old_ids},
        )
        conn.execute(
            sa.text("DELETE FROM sup_categories WHERE id = ANY(:olds)"),
            {"olds": old_ids},
        )

    # 3. sup_tasks 升级：seq_no、一二三级分类、有序任务下达领导、同人合并标、主配聚合进度与滞后点名
    op.alter_column("sup_tasks", "dept_id", existing_type=sa.Integer(), nullable=True)
    op.alter_column(
        "sup_tasks",
        "assign_date",
        existing_type=sa.Text(),
        nullable=False,
        server_default="",
    )
    op.alter_column(
        "sup_tasks",
        "deadline",
        existing_type=sa.Text(),
        nullable=False,
        server_default="",
    )
    op.add_column(
        "sup_tasks",
        sa.Column("seq_no", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("l1_name", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("l2_name", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("l3_name", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("issue_leaders", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "sup_tasks",
        sa.Column(
            "lead_eq_issue",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("progress_pct", sa.Float(), nullable=True),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("coop_progress_pct", sa.Float(), nullable=True),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("overdue_resp_depts", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("coop_lag_depts", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("activated_at", sa.Text(), nullable=True),
    )
    op.add_column(
        "sup_tasks",
        sa.Column("archived_at", sa.Text(), nullable=True),
    )
    op.execute("UPDATE sup_tasks SET seq_no = id WHERE seq_no = 0")
    op.execute(
        "UPDATE sup_tasks SET issue_leaders = json_build_array(issue_leader)::text"
        " WHERE issue_leader IS NOT NULL AND issue_leader <> '' AND issue_leaders = '[]'"
    )
    op.execute(
        "UPDATE sup_tasks SET activated_at = created_at"
        " WHERE stage IN ('active', 'archived') AND activated_at IS NULL"
    )
    op.execute(
        "UPDATE sup_tasks SET archived_at = created_at"
        " WHERE stage = 'archived' AND archived_at IS NULL"
    )
    op.drop_column("sup_tasks", "self_declared")

    # 4. sup_task_depts 主配同构对称支线升级
    op.execute("UPDATE sup_task_depts SET kind = 'coop' WHERE kind = 'assist'")
    op.add_column(
        "sup_task_depts",
        sa.Column("supervisor_head", sa.Text(), nullable=True),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column("lead_leaders", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column("standard", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column("freq", sa.Text(), nullable=False, server_default="weekly"),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column(
            "line_status",
            sa.Text(),
            nullable=False,
            server_default="pending_assign",
        ),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column("progress_pct", sa.Float(), nullable=True),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column("progress_note", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column(
            "report_status", sa.Text(), nullable=False, server_default="推进中"
        ),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column("score", sa.Text(), nullable=True),
    )
    op.add_column(
        "sup_task_depts",
        sa.Column("plan_submitted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE sup_task_depts SET"
        " standard = COALESCE(accept_criteria, ''),"
        " lead_leaders = CASE WHEN lead_leader IS NOT NULL AND lead_leader <> ''"
        "   THEN json_build_array(lead_leader)::text ELSE '[]' END,"
        " freq = CASE WHEN feedback_freq IN ('weekly', 'monthly', 'quarterly')"
        "   THEN feedback_freq ELSE 'weekly' END,"
        " line_status = CASE status"
        "   WHEN 'done' THEN 'line_completed'"
        "   WHEN 'active' THEN 'active'"
        "   ELSE 'pending_assign' END"
    )
    op.execute(
        "UPDATE sup_task_depts d SET line_status = 'archived'"
        " FROM sup_tasks t WHERE d.task_id = t.id AND t.stage = 'archived'"
    )

    # 5. sup_steps 增加 step_group（branch | summary）支持上下分区汇总终审
    op.add_column(
        "sup_steps",
        sa.Column("step_group", sa.Text(), nullable=False, server_default="branch"),
    )

    # 6. sup_changes 增加 new_freq 支持反馈频率变更
    op.add_column(
        "sup_changes",
        sa.Column("new_freq", sa.Text(), nullable=True),
    )

    # 7. 通用佐证附件表 sup_attachments（填报佐证 / 变更附件 / 考核佐证在线预览与下载）
    op.create_table(
        "sup_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("task_code", sa.Text(), nullable=False, server_default=""),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column(
            "mime_type",
            sa.Text(),
            nullable=False,
            server_default="application/octet-stream",
        ),
        sa.Column("file_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("file_data", sa.Text(), nullable=False),
        sa.Column("uploaded_by", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_sup_attachments_entity",
        "sup_attachments",
        ["entity_type", "entity_id"],
    )

    # 8. 双向任务编号关联表 sup_task_links（以固定 code 为唯一关联键，替代旧 sup_similar）
    op.create_table(
        "sup_task_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code_a", sa.Text(), nullable=False),
        sa.Column("code_b", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("code_a", "code_b", name="uq_sup_task_links_codes"),
    )
    if conn.execute(sa.text("SELECT to_regclass('sup_similar')")).scalar():
        conn.execute(
            sa.text(
                "INSERT INTO sup_task_links (code_a, code_b, reason, created_by)"
                " SELECT LEAST(t1.code, t2.code), GREATEST(t1.code, t2.code),"
                " COALESCE(s.reason, ''), COALESCE(s.created_by, '')"
                " FROM sup_similar s"
                " JOIN sup_tasks t1 ON t1.id = s.task_id"
                " JOIN sup_tasks t2 ON t2.id = s.other_id"
                " WHERE s.status = 'confirmed' AND t1.code <> t2.code"
                " ON CONFLICT (code_a, code_b) DO NOTHING"
            )
        )
        op.drop_table("sup_similar")

    # 9. 领导最新要求双推签收目标表 sup_directive_targets（督办专责 + 各支线执行人独立签收）
    op.create_table(
        "sup_directive_targets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "directive_id",
            sa.Integer(),
            sa.ForeignKey("sup_directives.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("target_role", sa.Text(), nullable=False, server_default="executor"),
        sa.Column("acked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "directive_id", "username", name="uq_sup_directive_target_user"
        ),
    )
    op.add_column("sup_steps", sa.Column("score", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("sup_steps", "score")
    op.drop_table("sup_directive_targets")
    op.create_table(
        "sup_similar",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("other_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("origin", sa.Text(), nullable=False, server_default="model"),
        sa.Column("created_by", sa.Text()),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.UniqueConstraint("task_id", "other_id", name="uq_sup_similar_pair"),
    )
    op.drop_table("sup_task_links")
    op.drop_index("ix_sup_attachments_entity", table_name="sup_attachments")
    op.drop_table("sup_attachments")
    op.drop_column("sup_changes", "new_freq")
    op.drop_column("sup_steps", "step_group")
    for col in (
        "plan_submitted_at",
        "score",
        "report_status",
        "progress_note",
        "progress_pct",
        "line_status",
        "freq",
        "standard",
        "lead_leaders",
        "supervisor_head",
    ):
        op.drop_column("sup_task_depts", col)
    op.add_column(
        "sup_tasks",
        sa.Column(
            "self_declared", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    for col in (
        "archived_at",
        "activated_at",
        "coop_lag_depts",
        "overdue_resp_depts",
        "coop_progress_pct",
        "progress_pct",
        "lead_eq_issue",
        "issue_leaders",
        "l3_name",
        "l2_name",
        "l1_name",
        "seq_no",
    ):
        op.drop_column("sup_tasks", col)
    op.drop_column("sup_categories", "in_cockpit_chart")
    op.drop_column("sup_categories", "sort_no")
    op.drop_table("sup_l1_l2_dict")
