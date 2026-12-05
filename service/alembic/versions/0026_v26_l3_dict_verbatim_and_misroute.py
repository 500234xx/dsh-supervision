"""0026: 督办 2.6 一二三级标准分类词库、取消监管主任与纳入开关、错派退转留痕数据库演进。

1. sup_l1_l2_dict：新增 l3_name TEXT NOT NULL DEFAULT ''，将原 (l1_name, l2_name) 唯一约束
   升级为 (l1_name, l2_name, l3_name) 三列唯一约束，并幂等预置《公司背景材料及重点工作成效亮点》
   八大类全量一、二、三级标准分类词库。
2. sup_branch_events：新增部门支线错派退回督办专责（return_inspector）与跨部门转发（transfer_dept）
   流转事件表，支撑任务时间线留痕与督办专责待办/需关注提醒。
3. sup_categories & sup_steps & sup_tasks：
   - 预置与存量任务类别统一关闭已取消的 supervisor_head 与 remark 字段，开启领导指示批示任务的
     standard 与 lead_leader 字段；
   - 存量未处理的 supervisor_head 审批步骤自动顺延至下一启用节点；
   - 存量任务统一归一 included = true（界面移除「纳入督办统计」开关）。
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


SEED_L1_L2_L3 = [
    # 一、公司整体情况
    ("公司整体情况", "公司简介", "", 10),
    ("公司整体情况", "运行情况", "生产运行指标", 20),
    ("公司整体情况", "资产情况", "信息通信资产", 30),
    ("公司整体情况", "资产情况", "信息资产", 40),
    ("公司整体情况", "资产情况", "通信资产", 50),
    ("公司整体情况", "资产情况", "综合资产", 60),
    ("公司整体情况", "人员情况", "干部队伍", 70),
    ("公司整体情况", "人员情况", "公司员工", 80),
    ("公司整体情况", "人员情况", "专业", 90),
    ("公司整体情况", "人员情况", "用工", 100),
    ("公司整体情况", "经营情况", "规划计划", 110),
    ("公司整体情况", "经营情况", "财务状况", 120),
    # 二、国网试点任务
    ("国网试点任务", "信息", "健全系统深化应用", 130),
    ("国网试点任务", "信息", "打造统一数据底座", 140),
    ("国网试点任务", "信息", "打造统一业务底座", 150),
    ("国网试点任务", "信息", "强化电网全要素透明", 160),
    ("国网试点任务", "信息", "深化电网核心业务系统建设应用", 170),
    ("国网试点任务", "信息", "强化业务贯通协同", 180),
    ("国网试点任务", "信息", "赋能穿透式监管", 190),
    ("国网试点任务", "信息", "构建基层一系统", 200),
    ("国网试点任务", "信息", "加强企业级数据刚性管理", 210),
    ("国网试点任务", "信息", "夯实运行安全管理基础", 220),
    ("国网试点任务", "信息", "强化检修规范性管理", 230),
    ("国网试点任务", "信息", "加快运维精益化智能化提升", 240),
    ("国网试点任务", "信息", "违规分包智能审核", 250),
    ("国网试点任务", "信息", "变电运检作业智能校核决策", 260),
    ("国网试点任务", "信息", "网络安全AI实战应用", 270),
    ("国网试点任务", "信息", "智慧办公", 280),
    ("国网试点任务", "通信", "提升自动化、通信、网安支撑智能化水平", 290),
    # 三、大安全生产
    ("大安全生产", "安全管理基础", "精准落实“四个管住”", 300),
    ("大安全生产", "安全管理基础", "督查检查", 310),
    ("大安全生产", "安全管理基础", "安全管理提升", 320),
    ("大安全生产", "安全管理基础", "隐患排查", 330),
    ("大安全生产", "安全管理基础", "安全学习", 340),
    ("大安全生产", "信息通信安全运行管理", "调运检体系", 350),
    ("大安全生产", "信息通信安全运行管理", "日常运行管理", 360),
    ("大安全生产", "信息通信安全运行管理", "检修管理", 370),
    ("大安全生产", "信息通信安全运行管理", "应急演练", 380),
    ("大安全生产", "信息通信安全运行管理", "专业技防水平", 390),
    ("大安全生产", "强化网络安全防护能力", "全域网络安全防护", 400),
    ("大安全生产", "强化网络安全防护能力", "监测处置", 410),
    ("大安全生产", "强化网络安全防护能力", "组织保障", 420),
    # 四、电力保供
    ("电力保供", "特保期间重点举措", "调管组织保障", 430),
    ("电力保供", "特保期间重点举措", "信息组织保障", 440),
    ("电力保供", "特保期间重点举措", "通信组织保障", 450),
    ("电力保供", "电力保供数智赋能", "业务应用类", 460),
    ("电力保供", "电力保供数智赋能", "平台支撑类", 470),
    ("电力保供", "支撑电网应急水平提升", "数字赋能电网应急", 480),
    ("电力保供", "支撑电网应急水平提升", "通信保障电网应急", 490),
    ("电力保供", "支撑电网应急水平提升", "电网应急基础设施", 500),
    # 五、通信
    ("通信", "通信建设", "特高压配套工程", 510),
    ("通信", "通信建设", "重点工程、度夏工程", 520),
    ("通信", "通信建设", "通信系统性能优化", 530),
    ("通信", "通信建设", "老旧设备替换", 540),
    ("通信", "通信运行", "基础设施运维", 550),
    ("通信", "通信运行", "通信运行监视", 560),
    ("通信", "通信运行", "通信系统设施运行优化", 570),
    ("通信", "通信运行", "会议服务支撑保障", 580),
    ("通信", "通信运行", "自主运维、自主实施", 590),
    ("通信", "通信管理", "技术管理体系", 600),
    ("通信", "通信管理", "规划管理", 610),
    # 六、信息
    ("信息", "赋能电网发展", "输电", 620),
    ("信息", "赋能电网发展", "变电", 630),
    ("信息", "赋能电网发展", "配电", 640),
    ("信息", "赋能电网发展", "设备管理", 650),
    ("信息", "赋能企业经营", "自主运营", 660),
    ("信息", "赋能企业经营", "赋能各专业转型升级", 670),
    ("信息", "赋能企业经营", "基层减负", 680),
    ("信息", "赋能企业经营", "客户服务", 690),
    ("信息", "数字基础设施", "云平台", 700),
    ("信息", "数字基础设施", "技术中台", 710),
    ("信息", "数字基础设施", "自主可控", 720),
    ("信息", "数据管理", "能源大数据中心", 730),
    ("信息", "数据管理", "数据质量", 740),
    ("信息", "数据管理", "数据服务", 750),
    ("信息", "数据管理", "公共服务能力", 760),
    ("信息", "人工智能", "人工智能基础", 770),
    ("信息", "人工智能", "人工智能应用牵头", 780),
    ("信息", "人工智能", "各单位场景支撑", 790),
    ("信息", "人工智能", "人工智能运营", 800),
    ("信息", "信息运行提升", "信息系统运行优化", 810),
    ("信息", "信息运行提升", "自主运维", 820),
    ("信息", "信息运行提升", "智能运维", 830),
    ("信息", "信息管理", "技术管理体系", 840),
    ("信息", "信息管理", "规划管理", 850),
    ("信息", "数智信通建设", "数智工作台建设", 860),
    ("信息", "数智信通建设", "人工智能场景", 870),
    ("信息", "数智信通建设", "夯实数据底座", 880),
    ("信息", "数字化项目建设管理", "项目管理中心运转", 890),
    ("信息", "数字化项目建设管理", "项目全过程管理", 900),
    ("信息", "数字化项目建设管理", "厂商人员管理", 910),
    ("信息", "数字化项目建设管理", "数字化应用", 920),
    ("信息", "科技创新", "创新生态建设", 930),
    ("信息", "科技创新", "数智实验室", 940),
    ("信息", "科技创新", "科技", 950),
    ("信息", "专业服务支撑", "支撑数字化部", 960),
    ("信息", "专业服务支撑", "支撑市公司", 970),
    ("信息", "专业服务支撑", "服务基层单位", 980),
    # 七、企业生产经营管理
    ("企业生产经营管理", "企业经营管理", "经营效益", 990),
    ("企业生产经营管理", "企业经营管理", "工程管理", 1000),
    ("企业生产经营管理", "企业经营管理", "资产管理", 1010),
    ("企业生产经营管理", "企业经营管理", "资金支付", 1020),
    ("企业生产经营管理", "企业专业管理", "法律合规", 1030),
    ("企业生产经营管理", "企业专业管理", "后勤管理", 1040),
    ("企业生产经营管理", "企业专业管理", "物资采购", 1050),
    ("企业生产经营管理", "干部人才队伍建设", "干部管理", 1060),
    ("企业生产经营管理", "干部人才队伍建设", "专业人才培养", 1070),
    ("企业生产经营管理", "干部人才队伍建设", "绩效考评", 1080),
    # 八、党建
    ("党建", "党的建设", "组织建设", 1090),
    ("党建", "党的建设", "党员教育", 1100),
    ("党建", "党的建设", "团青工作", 1110),
    ("党建", "党的建设", "学习教育", 1120),
    ("党建", "党的建设", "宣传", 1130),
    ("党建", "巡视", "巡视问题整改整体情况", 1140),
    ("党建", "巡视", "问题整改机制", 1150),
    ("党建", "巡视", "过程跟踪管控", 1160),
    ("党建", "巡视", "强化整改举一反三", 1170),
    ("党建", "巡察", "巡察问题整改整体情况", 1180),
    ("党建", "巡察", "问题整改机制", 1190),
    ("党建", "巡察", "过程跟踪管控", 1200),
    ("党建", "巡察", "强化整改举一反三", 1210),
    ("党建", "纪检监督", "抓好政治监督", 1220),
    ("党建", "纪检监督", "纠治“四风”", 1230),
    ("党建", "纪检监督", "“四种形态”", 1240),
    ("党建", "审计", "外部审计", 1250),
    ("党建", "审计", "内部审计", 1260),
    ("党建", "工会", "", 1270),
]

LEGACY_SYSTEM_L1 = {"安全生产", "电力保供", "数智赋能", "企业治理", "党建引领"}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    is_sqlite = bind.dialect.name == "sqlite"

    # 1. sup_l1_l2_dict 扩展 l3_name 并升级三列联合唯一约束
    if insp.has_table("sup_l1_l2_dict"):
        dict_cols = {c["name"] for c in insp.get_columns("sup_l1_l2_dict")}
        if "l3_name" not in dict_cols:
            op.add_column(
                "sup_l1_l2_dict",
                sa.Column("l3_name", sa.Text(), nullable=False, server_default=""),
            )

        ucs = insp.get_unique_constraints("sup_l1_l2_dict")
        drop_names = [
            uc["name"]
            for uc in ucs
            if uc.get("name")
            and set(uc.get("column_names") or []) == {"l1_name", "l2_name"}
        ]
        has_3col_uc = any(
            set(uc.get("column_names") or []) == {"l1_name", "l2_name", "l3_name"}
            for uc in ucs
        )
        if is_sqlite:
            if drop_names or not has_3col_uc:
                with op.batch_alter_table("sup_l1_l2_dict") as batch_op:
                    for nm in drop_names:
                        batch_op.drop_constraint(nm, type_="unique")
                    if not has_3col_uc:
                        batch_op.create_unique_constraint(
                            "uq_sup_l1_l2_l3_dict",
                            ["l1_name", "l2_name", "l3_name"],
                        )
        else:
            for nm in drop_names:
                op.drop_constraint(nm, "sup_l1_l2_dict", type_="unique")
            if not has_3col_uc:
                op.create_unique_constraint(
                    "uq_sup_l1_l2_l3_dict",
                    "sup_l1_l2_dict",
                    ["l1_name", "l2_name", "l3_name"],
                )

        # 清理旧版 20 条通用系统占位词条并幂等注入八大类标准三级词库
        has_settings = insp.has_table("sup_settings")
        v26_seeded = False
        if has_settings:
            v26_seeded = (
                str(
                    bind.execute(
                        sa.text(
                            "SELECT value FROM sup_settings WHERE key = 'vocab_v26_l3_seeded' LIMIT 1"
                        )
                    ).scalar()
                    or ""
                )
                == "1"
            )
        if not v26_seeded:
            bind.execute(
                sa.text(
                    "DELETE FROM sup_l1_l2_dict"
                    " WHERE created_by = 'system' AND l3_name = ''"
                    " AND l1_name IN ('安全生产', '电力保供', '数智赋能', '企业治理', '党建引领')"
                )
            )
            for l1, l2, l3, sno in SEED_L1_L2_L3:
                bind.execute(
                    sa.text(
                        "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, l3_name, sort_no, created_by)"
                        " VALUES (:l1, :l2, :l3, :s, 'system')"
                        " ON CONFLICT (l1_name, l2_name, l3_name) DO NOTHING"
                    ),
                    {"l1": l1, "l2": l2, "l3": l3, "s": sno},
                )
            if has_settings:
                set_cols = {c["name"] for c in insp.get_columns("sup_settings")}
                for k in ("vocab_seeded", "vocab_v26_l3_seeded"):
                    if {"key", "value", "updated_by", "updated_at"} <= set_cols:
                        bind.execute(
                            sa.text(
                                "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                                " VALUES (:k, '1', 'system', CURRENT_TIMESTAMP)"
                                " ON CONFLICT (key) DO UPDATE SET value = '1'"
                            ),
                            {"k": k},
                        )
                    elif {"key", "value"} <= set_cols:
                        bind.execute(
                            sa.text(
                                "INSERT INTO sup_settings (key, value)"
                                " VALUES (:k, '1')"
                                " ON CONFLICT (key) DO UPDATE SET value = '1'"
                            ),
                            {"k": k},
                        )

    # 2. 新增部门支线错派退回/转发流转记录表 sup_branch_events
    if not insp.has_table("sup_branch_events"):
        op.create_table(
            "sup_branch_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_id", sa.Integer(), nullable=False, index=True),
            sa.Column("from_dept_id", sa.Integer(), nullable=False),
            sa.Column("to_dept_id", sa.Integer(), nullable=True),
            sa.Column("branch_kind", sa.Text(), nullable=False, server_default="resp"),
            sa.Column("action", sa.Text(), nullable=False),  # return_inspector | transfer_dept
            sa.Column("actor", sa.Text(), nullable=False),
            sa.Column("comment", sa.Text(), nullable=False, server_default=""),
            sa.Column("resolved_at", sa.Text(), nullable=True),
            sa.Column("created_at", sa.Text(), nullable=False),
        )

    # 3. 更新任务类别默认配置（取消 supervisor_head 与 remark；LDZS 开放 standard 与 lead_leader）
    if insp.has_table("sup_categories"):
        rows = bind.execute(
            sa.text("SELECT id, code, config FROM sup_categories")
        ).mappings().all()
        for r in rows:
            try:
                cfg = json.loads(r["config"] or "{}") if isinstance(r["config"], str) else dict(r["config"] or {})
            except Exception:
                cfg = {}
            fields = dict(cfg.get("fields") or {})
            fields["supervisor_head"] = False
            fields["remark"] = False
            if r["code"] == "LDZS":
                fields["standard"] = True
                fields["lead_leader"] = True
            cfg["fields"] = fields
            bind.execute(
                sa.text("UPDATE sup_categories SET config = :cfg WHERE id = :id"),
                {"cfg": json.dumps(cfg, ensure_ascii=False), "id": r["id"]},
            )

    # 4. 顺延存量未处理的 supervisor_head 审批步骤
    if insp.has_table("sup_steps"):
        active_sh = bind.execute(
            sa.text(
                "SELECT id, task_id, stage, step_group, report_id, dept_id, round, step_no"
                " FROM sup_steps WHERE role = 'supervisor_head' AND status = 'active'"
            )
        ).mappings().all()
        for st in active_sh:
            bind.execute(
                sa.text(
                    "UPDATE sup_steps SET status = 'merged', comment = '已取消任务监管主任环节自动顺延'"
                    " WHERE id = :id"
                ),
                {"id": st["id"]},
            )
            nxt = bind.execute(
                sa.text(
                    "SELECT id FROM sup_steps"
                    " WHERE task_id = :t AND stage = :s AND step_group = :sg"
                    " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
                    " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
                    " AND round = :r AND step_no > :n AND status = 'pending'"
                    " ORDER BY step_no ASC LIMIT 1"
                ),
                {
                    "t": st["task_id"],
                    "s": st["stage"],
                    "sg": st["step_group"],
                    "rid": st["report_id"],
                    "d": st["dept_id"],
                    "r": st["round"],
                    "n": st["step_no"],
                },
            ).first()
            if nxt:
                bind.execute(
                    sa.text("UPDATE sup_steps SET status = 'active' WHERE id = :id"),
                    {"id": nxt.id},
                )
        bind.execute(
            sa.text(
                "UPDATE sup_steps SET status = 'merged', comment = '已取消任务监管主任环节自动顺延'"
                " WHERE role = 'supervisor_head' AND status = 'pending'"
            )
        )

    # 5. 统一纳入统计口径
    if insp.has_table("sup_tasks"):
        bind.execute(sa.text("UPDATE sup_tasks SET included = true WHERE included = false"))


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_branch_events"):
        op.drop_table("sup_branch_events")
