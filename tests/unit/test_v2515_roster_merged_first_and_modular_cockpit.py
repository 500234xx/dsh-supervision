"""v2.5.15 全量核心契约单测：
1. Alembic 0035 幂等升级/降级（sort_no / dashboard_views / is_first_report / head_users / dept_heads）；
2. 重复部门原子合并（resp>coop、显式别名防误判、Univer 月报重建与 collab_id 清空）；
3. 重复账号原子迁移 + 通讯录 Excel 导入与看板 sort_no 严格排序；
4. 多选部门负责人或签（任一负责人签批通过即自动将同部门其他负责人步骤置 merged 并推进至领导层）；
5. 周月会首次合并填报（含部门负责人一步代填 + 醒目首次标记 + 终审激活同步办结首期不重发）；
6. 年度任务自定义截止发起填报（本周 vs 全量待办/应办联动 + 一键撤回）；
7. 按人可配置模块化驾驶舱（领导叠加全景驾驶舱只读监督）与前端源码契约校验。
"""

from __future__ import annotations

import datetime
import io
import os
from pathlib import Path

os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")

import openpyxl
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.unit.test_v25_streamlined_contracts import (
    _browser_headers,
    _load_migration,
    _make_v25_engine,
    _patch_env,
)
from app import main

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_v2515_engine():
    eng = _make_v25_engine()
    mig_0035 = _load_migration("0035", "mig_0035_v2515")
    with eng.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0035.upgrade()
            mig_0035.upgrade()  # 幂等二跑
    return eng


def test_v2515_alembic_0035_idempotent_upgrade_and_downgrade():
    eng = _make_v2515_engine()
    mig_0035 = _load_migration("0035", "mig_0035_v2515_rt")
    with eng.begin() as conn:
        insp = sa.inspect(conn)
        assert "sort_no" in {c["name"] for c in insp.get_columns("sup_members")}
        assert "dashboard_views" in {c["name"] for c in insp.get_columns("sup_members")}
        assert "is_first_report" in {c["name"] for c in insp.get_columns("sup_reports")}
        assert "head_users" in {c["name"] for c in insp.get_columns("departments")}
        assert "dept_heads" in {c["name"] for c in insp.get_columns("sup_task_depts")}
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0035.downgrade()
            mig_0035.upgrade()
        insp2 = sa.inspect(conn)
        assert "head_users" in {c["name"] for c in insp2.get_columns("departments")}
        assert "dept_heads" in {c["name"] for c in insp2.get_columns("sup_task_depts")}


def test_v2515_dept_merge_resp_over_coop_alias_exact_and_mreport_rebuild():
    """验证精确别名防误判、重复部门原子合并（主办覆盖配合、月报附表融合与 collab_id 重置）。"""
    eng = _make_v2515_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO departments (id, name, enabled, sort_no, head_users)"
                " VALUES (60, '调控中心', 1, 60, '[\"hedong\"]'),"
                "        (61, '调度控制（网安）（保密检查检测）中心', 1, 61, '[\"duanli\"]')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status, dept_id)"
                " VALUES (901, :cid, 1, 1, 'GMERGE0001', '2026-07-01', '合并不丢主办测试任务', 'active', '推进中', 60)"
            ),
            {"cid": cat_id},
        )
        # 同一任务下：来源部门 60 是主办 active，目标部门 61 是配合 readonly
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, line_status, progress_pct, progress_note)"
                " VALUES (901, 60, 'resp', 'hedong', 'caowenzhong', 'active', 60, '调控侧推进60%'),"
                "        (901, 61, 'coop', '', '', 'readonly', NULL, '')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_mreport_issues (id, period_type, month, closed)"
                " VALUES (91, 'monthly', '2026-07', 0)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_mreports (id, issue_id, dept_id, status, collab_id, collab_rev, sections, tables)"
                " VALUES (901, 91, 60, 'editing', 'clb_src_60', 1, '{\"上月工作开展情况\":\"调控摘要\"}', '[]'),"
                "        (902, 91, 61, 'editing', 'clb_dst_61', 1, '{}', '[]')"
            )
        )

    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        # 1) 精确别名检查：已存在「技术发展部」，新建「发展部」绝不误判 409
        r_new = client.post(
            "/api/admin/departments",
            headers=_browser_headers("yikedeng"),
            json={"name": "发展部"},
        )
        assert r_new.status_code in (200, 201), r_new.text

        # 2) 将短名「调控中心」(60) 并入官方全称「调度控制（网安）（保密检查检测）中心」(61)
        r_merge = client.post(
            "/api/admin/departments/60/merge",
            headers=_browser_headers("yikedeng"),
            json={"target_dept_id": 61},
        )
        assert r_merge.status_code == 200, r_merge.text
        res = r_merge.json()
        assert res["ok"] is True

        with eng.connect() as conn:
            # 来源部门 60 已删除
            assert conn.execute(text("SELECT COUNT(*) FROM departments WHERE id = 60")).scalar() == 0
            # 目标支线 61 升格为主办 active 且保留 60% 进展
            br = conn.execute(
                text("SELECT kind, line_status, progress_pct, progress_note, executor FROM sup_task_depts WHERE task_id = 901 AND dept_id = 61")
            ).mappings().first()
            assert br is not None
            assert br["kind"] == "resp"
            assert br["line_status"] == "active"
            assert br["progress_pct"] == 60
            assert br["executor"] == "caowenzhong"
            # head_users 融合并集
            hu_raw = conn.execute(text("SELECT head_users FROM departments WHERE id = 61")).scalar()
            assert "duanli" in hu_raw and "hedong" in hu_raw
            # 月报融合并清空 collab_id 以供下次打开按合并后全量任务重建 Univer 协同文档
            mr_row = conn.execute(
                text("SELECT collab_id, collab_rev FROM sup_mreports WHERE id = 902")
            ).mappings().first()
            assert mr_row is not None
            assert mr_row["collab_id"] == ""
            assert int(mr_row["collab_rev"] or 0) == 0

        # 3) 已登记显式别名「调控中心 -> 调度控制（网安）（保密检查检测）中心」，再次新建「调控中心」应被 409 拦截防分裂
        r_dup = client.post(
            "/api/admin/departments",
            headers=_browser_headers("yikedeng"),
            json={"name": "调控中心"},
        )
        assert r_dup.status_code == 409


def test_v2515_member_merge_and_roster_sort_order():
    """验证重名旧账号无损合并与按通讯录 Excel / reorder 刷新 sort_no 控制驾驶舱看板顺序。"""
    eng = _make_v2515_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status, issue_leader, issue_leaders)"
                " VALUES (911, :cid, 1, 1, 'GMEMB0001', '2026-07-01', '账号合并测试任务1', 'active', '推进中', 'zhengyuanbing', '[\"zhengyuanbing\"]'),"
                "        (912, :cid, 2, 2, 'GMEMB0002', '2026-07-01', '账号合并测试任务2', 'active', '推进中', 'daicheng', '[\"daicheng\"]')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, dept_heads, lead_leader, lead_leaders, executor, line_status)"
                " VALUES (911, 10, 'resp', 'hedong', '[\"hedong\"]', 'zhengyuanbing', '[\"zhengyuanbing\"]', 'caowenzhong', 'active'),"
                "        (912, 20, 'resp', 'wangjizhe', '[\"wangjizhe\"]', 'daicheng', '[\"daicheng\"]', 'chenlu', 'active')"
            )
        )

    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        # 1) 合并重名账号 zhengyuanbing -> zhangjinming
        r_mm = client.post(
            "/api/admin/members/merge",
            headers=_browser_headers("yikedeng"),
            json={"source_username": "zhengyuanbing", "target_username": "zhangjinming"},
        )
        assert r_mm.status_code == 200, r_mm.text
        with eng.connect() as conn:
            t_il = conn.execute(text("SELECT issue_leader, issue_leaders FROM sup_tasks WHERE id = 911")).mappings().first()
            assert t_il["issue_leader"] == "zhangjinming"
            assert "zhangjinming" in t_il["issue_leaders"] and "zhengyuanbing" not in t_il["issue_leaders"]
            td_ll = conn.execute(text("SELECT lead_leader, lead_leaders FROM sup_task_depts WHERE task_id = 911 AND dept_id = 10")).mappings().first()
            assert td_ll["lead_leader"] == "zhangjinming"
            assert "zhangjinming" in td_ll["lead_leaders"]

        # 2) 通过通讯录 Excel 导入排序（让部门 20 排在部门 10 前面，让 daicheng 排在 zhangjinming 前面）
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["公司名称", "部门", "姓名", "岗位", "内网邮箱"])
        ws.append(["测试公司", "公司领导", "戴诚", "副总经理", "daicheng@corp.local"])
        ws.append(["测试公司", "公司领导", "张津铭", "总经理", "zhangjinming@corp.local"])
        ws.append(["测试公司", "数据中心", "陈露", "专责", "chenlu@corp.local"])
        ws.append(["测试公司", "技术发展部", "曹文中", "专责", "caowenzhong@corp.local"])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        # 确保两个成员记录存在 sup_members
        for u_nm, d_nm in (("daicheng", "戴诚"), ("zhangjinming", "张津铭")):
            client.put(
                f"/api/admin/members/{u_nm}",
                headers=_browser_headers("yikedeng"),
                json={"display_name": d_nm, "roles": ["leader"]},
            )

        r_imp = client.post(
            "/api/admin/org/import-roster",
            headers=_browser_headers("yikedeng"),
            files={"file": ("roster.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert r_imp.status_code == 200, r_imp.text
        assert r_imp.json()["dept_updated"] >= 2
        assert r_imp.json()["member_updated"] >= 2

        # 3) 验证全景驾驶舱数据集的 dept_summary 与 leaders 严格遵循 sort_no 顺序
        r_ck = client.get(
            "/api/supervision/cockpit/dataset?view_mode=company",
            headers=_browser_headers("yikedeng"),
        )
        assert r_ck.status_code == 200, r_ck.text
        ck = r_ck.json()
        dept_names_in_summary = [d["dept_name"] for d in ck["dept_summary"] if d["dept_name"] in ("数据中心", "技术发展部")]
        assert dept_names_in_summary == ["数据中心", "技术发展部"]
        leader_usernames = [l["username"] for l in ck["leaders"] if l["username"] in ("daicheng", "zhangjinming")]
        assert leader_usernames == ["daicheng", "zhangjinming"]


def test_v2515_multi_select_dept_heads_or_sign():
    """验证部门负责人可多选且审批实行或签（一人通过即关闭同层另一负责人步骤并推进至牵头领导）。"""
    eng = _make_v2515_engine()
    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        # 为部门 10 配置两位部门负责人 hedong + duanli
        r_roles = client.put(
            "/api/admin/departments/10/roles",
            headers=_browser_headers("yikedeng"),
            json={"heads": ["hedong", "duanli"], "leader": "daicheng"},
        )
        assert r_roles.status_code == 200, r_roles.text

        # 创建周月会任务，指定执行人 caowenzhong
        r_cr = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "多部门负责人或签防卡单测试",
                "deadline": "2026-07-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "branch_configs": {
                    "10": {
                        "executor": "caowenzhong",
                        "lead_leaders": ["daicheng"],
                    }
                },
            },
        )
        assert r_cr.status_code in (200, 201), r_cr.text
        tid = r_cr.json()["id"]

        # 执行人提交首次完成标准 + 首次进展
        r_plan = client.post(
            f"/api/supervision/tasks/{tid}/branches/10/plan",
            headers=_browser_headers("caowenzhong"),
            json={
                "standard": "7月底前完成双活演练并出具报告",
                "deadline": "2026-07-31",
                "freq": "weekly",
                "has_first_report": True,
                "report_status": "推进中",
                "progress_pct": 25,
                "progress_note": "已完成演练方案编制",
            },
        )
        assert r_plan.status_code == 200, r_plan.text

        with eng.connect() as conn:
            dh_steps = conn.execute(
                text(
                    "SELECT id, approver, status FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'accept' AND role = 'dept_head' ORDER BY id"
                ),
                {"t": tid},
            ).mappings().all()
        assert len(dh_steps) == 2
        assert {s["approver"] for s in dh_steps} == {"hedong", "duanli"}
        assert all(s["status"] == "active" for s in dh_steps)

        # hedong 一人审批通过 -> duanli 的 active 步骤自动置 merged，且立即激活 lead_leader(daicheng)
        hedong_step = next(s["id"] for s in dh_steps if s["approver"] == "hedong")
        r_app = client.post(
            f"/api/supervision/steps/{hedong_step}",
            headers=_browser_headers("hedong"),
            json={"action": "approve", "comment": "标准清晰同意"},
        )
        assert r_app.status_code == 200, r_app.text

        with eng.connect() as conn:
            st_rows = conn.execute(
                text(
                    "SELECT role, approver, status FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'accept' ORDER BY step_no, id"
                ),
                {"t": tid},
            ).mappings().all()
        by_user = {(s["role"], s["approver"]): s["status"] for s in st_rows}
        assert by_user[("dept_head", "hedong")] == "approved"
        assert by_user[("dept_head", "duanli")] == "merged"
        assert by_user[("lead_leader", "daicheng")] == "active"


def test_v2515_weekly_merged_first_report_and_proxy_assign():
    """验证周月会任务首次下达合并「指派执行人 + 完成标准 + 首次进展」，带醒目首次标记，终审激活后首期同步办结不重发。"""
    eng = _make_v2515_engine()
    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        # 1) 建单时不预填执行人 -> pending_assign
        r_cr = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "周月会首次合并填报全流程验证",
                "deadline": "2026-07-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "branch_configs": {"10": {"lead_leaders": ["daicheng"]}},
            },
        )
        assert r_cr.status_code in (200, 201), r_cr.text
        tid = r_cr.json()["id"]

        # 2) 部门负责人 hedong 在 pending_assign 状态下看到 is_first_report=True，且可直接一步代填「指派 + 标准 + 首次进展」
        det_dh = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("hedong")).json()
        assign_act = next(a for a in det_dh["my_actions"] if a["kind"] == "assign")
        assert assign_act["is_first_report"] is True

        r_proxy = client.post(
            f"/api/supervision/tasks/{tid}/branches/10/plan",
            headers=_browser_headers("hedong"),
            json={
                "executor": "caowenzhong",
                "dept_heads": ["hedong"],
                "standard": "7月31日前完成系统割接并验收",
                "deadline": "2026-07-31",
                "freq": "weekly",
                "has_first_report": True,
                "report_status": "推进中",
                "progress_pct": 35,
                "progress_note": "首期已完成方案评审与资源准备",
            },
        )
        assert r_proxy.status_code == 200, r_proxy.text

        # 3) 依次审批（hedong -> daicheng -> zhangjinming），校验待办与审批卡均携带 is_first_report=True 与首次进展
        for approver in ("hedong", "daicheng", "zhangjinming"):
            todos_u = client.get("/api/supervision/todos", headers=_browser_headers(approver)).json()["todos"]
            acc_td = next(td for td in todos_u if td["task_id"] == tid and td["kind"] == "accept_approve")
            assert acc_td["is_first_report"] is True
            det_u = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers(approver)).json()
            acc_act = next(a for a in det_u["my_actions"] if a["kind"] == "approve_accept")
            assert acc_act["is_first_report"] is True
            r_ok = client.post(
                f"/api/supervision/steps/{acc_act['step_id']}",
                headers=_browser_headers(approver),
                json={"action": "approve", "comment": "核定同意"},
            )
            assert r_ok.status_code == 200, r_ok.text

        # 4) 终审通过后：任务激活为 active，首次填报单 status='done'，且本周不再重复生成 open 填报单
        with eng.connect() as conn:
            st_task = conn.execute(text("SELECT stage FROM sup_tasks WHERE id = :t"), {"t": tid}).scalar()
            assert st_task == "active"
            reps = conn.execute(
                text("SELECT status, is_first_report, progress_pct FROM sup_reports WHERE task_id = :t ORDER BY id"),
                {"t": tid},
            ).mappings().all()
        assert len(reps) == 1
        assert reps[0]["status"] == "done"
        assert bool(reps[0]["is_first_report"]) is True
        assert int(reps[0]["progress_pct"]) == 35


def test_v2515_annual_dispatch_custom_deadline_week_vs_all_and_rollback():
    """验证年度任务发起填报支持自定义截止时间、本周/全量待办与应办口径联动，以及直接撤回发起。"""
    eng = _make_v2515_engine()
    # fixed_date = 2026-07-02 (周四)，本周为 2026-06-29 ~ 2026-07-05
    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        with eng.connect() as conn:
            ndmb_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'NDMB' LIMIT 1")).scalar())

        r_cr = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": ndmb_id,
                "title": "年度目标自定义截止测试任务",
                "deadline": "2026-12-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "branch_configs": {"10": {"executor": "caowenzhong", "lead_leaders": ["daicheng"]}},
            },
        )
        assert r_cr.status_code in (200, 201), r_cr.text
        tid = r_cr.json()["id"]

        # 1) 发起填报设置截止时间为下周日 2026-07-12（未来周）
        r_disp_future = client.post(
            "/api/supervision/tasks/batch-dispatch-report",
            headers=_browser_headers("yikedeng"),
            json={"task_ids": [tid], "deadline": "2026-07-12"},
        )
        assert r_disp_future.status_code == 200, r_disp_future.text
        d_fut = r_disp_future.json()
        assert d_fut["dispatched_branches"] == 1
        assert d_fut["deadline"] == "2026-07-12"
        rev_fut_id = d_fut["revision_id"]

        # 执行人：本周 todos/due 不含未来截止任务；全量 todos/due 立即可见（支持提前填报）
        t_wk = client.get("/api/supervision/todos?time_scope=week", headers=_browser_headers("caowenzhong")).json()
        t_all = client.get("/api/supervision/todos?time_scope=all", headers=_browser_headers("caowenzhong")).json()
        assert not any(td["task_id"] == tid and td["kind"] == "report_fill" for td in t_wk["todos"])
        assert any(td["task_id"] == tid and td["kind"] == "report_fill" and td["period_end"] == "2026-07-12" for td in t_all["todos"])

        ck_p = client.get("/api/supervision/cockpit/dataset?scope=personal", headers=_browser_headers("caowenzhong")).json()
        assert not any(wt["task_id"] == tid for wt in ck_p["week_due_tasks"])
        assert any(wt["task_id"] == tid for wt in ck_p["all_due_tasks"])

        # 2) 直接一键撤回该发起批次 -> 未提交 open 单被作废，全量待办清零
        r_rb = client.post(
            f"/api/supervision/ledger/revisions/{rev_fut_id}/rollback",
            headers=_browser_headers("yikedeng"),
            json={},
        )
        assert r_rb.status_code == 200, r_rb.text
        assert r_rb.json()["voided_reports"] == 1
        t_all_after = client.get("/api/supervision/todos?time_scope=all", headers=_browser_headers("caowenzhong")).json()
        assert not any(td["task_id"] == tid and td["kind"] == "report_fill" for td in t_all_after["todos"])

        # 3) 重新发起填报设置截止时间为本周日 2026-07-05 -> 本周与全量均立即可见
        r_disp_now = client.post(
            "/api/supervision/tasks/batch-dispatch-report",
            headers=_browser_headers("yikedeng"),
            json={"task_ids": [tid], "deadline": "2026-07-05"},
        )
        assert r_disp_now.status_code == 200, r_disp_now.text
        t_wk2 = client.get("/api/supervision/todos?time_scope=week", headers=_browser_headers("caowenzhong")).json()
        assert any(td["task_id"] == tid and td["kind"] == "report_fill" for td in t_wk2["todos"])
        ck_p2 = client.get("/api/supervision/cockpit/dataset?scope=personal", headers=_browser_headers("caowenzhong")).json()
        assert any(wt["task_id"] == tid for wt in ck_p2["week_due_tasks"])


def test_v2515_configurable_modular_dashboard_views_and_frontend_contracts():
    """验证按人模块化配置驾驶舱（领导叠加全景驾驶舱严格只读，领导驾驶舱严格本人视野）与前端源码契约。"""
    eng = _make_v2515_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status, issue_leader, issue_leaders)"
                " VALUES (951, :cid, 1, 1, 'GVIEW0001', '2026-07-01', '戴诚牵头任务', 'active', '推进中', 'zhangjinming', '[\"zhangjinming\"]'),"
                "        (952, :cid, 2, 2, 'GVIEW0002', '2026-07-01', '其他领导任务', 'active', '推进中', 'zhangjinming', '[\"zhangjinming\"]')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leader, lead_leaders, executor, line_status)"
                " VALUES (951, 10, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'caowenzhong', 'active'),"
                "        (952, 20, 'resp', 'wangjizhe', 'zhengyuanbing', '[\"zhengyuanbing\"]', 'chenlu', 'active')"
            )
        )

    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        # 管理员为领导 daicheng 手动叠加配置「全景驾驶舱」
        r_up = client.put(
            "/api/admin/members/daicheng",
            headers=_browser_headers("yikedeng"),
            json={
                "display_name": "戴诚",
                "roles": ["leader"],
                "dashboard_views": ["leader_cockpit", "company_cockpit"],
                "company_readonly_view": True,
            },
        )
        assert r_up.status_code == 200, r_up.text

        me_dc = client.get("/api/supervision/me", headers=_browser_headers("daicheng")).json()
        assert me_dc["inspector"] is False
        assert set(me_dc["dashboard_views"]) == {"company_cockpit", "leader_cockpit"}
        assert me_dc["company_readonly_view"] is True

        # 领导驾驶舱严格本人视野（只见 951，不见 952）
        ck_ldr = client.get(
            "/api/supervision/cockpit/dataset?view_mode=leader",
            headers=_browser_headers("daicheng"),
        ).json()
        assert ck_ldr["scope_type"] == "leader"
        assert {t["id"] for t in ck_ldr["tasks"]} == {951}

        # 全景驾驶舱全公司只读监督视角（同时见 951 与 952，且 readonly_supervision=True）
        ck_comp = client.get(
            "/api/supervision/cockpit/dataset?view_mode=company",
            headers=_browser_headers("daicheng"),
        ).json()
        assert ck_comp["scope_type"] == "company"
        assert ck_comp["readonly_supervision"] is True
        assert {951, 952}.issubset({t["id"] for t in ck_comp["tasks"]})

    # 前端源码契约核查：彻底清零旧名「指挥驾驶舱 / 督办驾驶舱」，移除「实际完成时间」，落地 ProgressBadge 与直接撤回
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"
    for p in src_root.rglob("*.js*"):
        txt = p.read_text(encoding="utf-8")
        assert "指挥驾驶舱" not in txt, f"残留旧名 指挥驾驶舱: {p}"
        assert "督办驾驶舱" not in txt, f"残留旧名 督办驾驶舱: {p}"

    rep_src = (src_root / "features/task/actions/ReportForm.jsx").read_text(encoding="utf-8")
    assert "实际完成时间" not in rep_src
    assert "ProgressPctField" in rep_src
    assert "sup-pct-field" in (src_root / "shared/ProgressBadge.jsx").read_text(encoding="utf-8")

    batch_src = (src_root / "features/ledger/BatchProcessDrawer.jsx").read_text(encoding="utf-8")
    assert "sup-dispatch-deadline" in batch_src
    assert "sup-dispatch-withdraw-" in batch_src
    assert "sup-batch-tab-leaders" in batch_src


def test_v2515_blind_review_regressions():
    """针对独立盲审 7 项 Must-Fix 的专项回归校验：
    - OR-sign 部门负责人已通过后 batch-leaders 重建不复活同层另一负责人；
    - 多负责人第 2 位在审批态不出现冲突的 withdraw_report；
    - 账号合并真实迁移 sup_directives / sup_directive_targets / sup_task_notices / sup_leader_reports；
    - 领导驾驶舱与日历 view=leader 严禁混入本人仅作为部门负责人/执行人的非牵头任务；
    - dashboard_views 与 company_readonly_view 单真相源同步；
    - 首次合并填报草稿持久化 delay_note / offline_reported / attachments 及退回重提刷新周期。
    """
    import base64

    eng = _make_v2515_engine()
    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        # 1) 多选负责人 hedong + duanli：OR-sign 审批通过后 batch-leaders 不复活 duanli
        r_roles = client.put(
            "/api/admin/departments/10/roles",
            headers=_browser_headers("yikedeng"),
            json={"heads": ["hedong", "duanli"], "leader": "daicheng"},
        )
        assert r_roles.status_code == 200, r_roles.text

        r_cr = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "回归测试-或签重建与首次草稿",
                "deadline": "2026-07-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "branch_configs": {"10": {"executor": "caowenzhong", "lead_leaders": ["daicheng"]}},
            },
        )
        assert r_cr.status_code in (200, 201), r_cr.text
        tid = r_cr.json()["id"]

        # 6) 首次合并填报：先存草稿（含 delay_note + offline_reported + 附件），验证读回完整不丢
        sample_b64 = base64.b64encode(b"first-draft-evidence").decode("ascii")
        r_draft = client.post(
            f"/api/supervision/tasks/{tid}/branches/10/plan",
            headers=_browser_headers("caowenzhong"),
            json={
                "draft": True,
                "standard": "草稿完成标准",
                "deadline": "2026-07-31",
                "freq": "weekly",
                "has_first_report": True,
                "report_status": "延期",
                "progress_pct": 15,
                "progress_note": "首期草稿进展",
                "delay_note": "等待第三方接口联调",
                "offline_reported": True,
                "attachments": [{"file_name": "draft.txt", "mime_type": "text/plain", "file_data": sample_b64}],
            },
        )
        assert r_draft.status_code == 200, r_draft.text
        det_draft = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("caowenzhong")).json()
        plan_act = next(a for a in det_draft["my_actions"] if a["kind"] == "plan")
        assert plan_act["prefill_delay_note"] == "等待第三方接口联调"
        assert plan_act["prefill_offline_reported"] is True
        assert any(att["file_name"] == "draft.txt" for att in (plan_act.get("attachments") or []))

        # 正式提交首次填报（改频率为 monthly -> 周期随之刷新为月）
        r_sub = client.post(
            f"/api/supervision/tasks/{tid}/branches/10/plan",
            headers=_browser_headers("caowenzhong"),
            json={
                "draft": False,
                "standard": "正式完成标准",
                "deadline": "2026-07-31",
                "freq": "monthly",
                "has_first_report": True,
                "report_status": "推进中",
                "progress_pct": 25,
                "progress_note": "首期正式进展",
                "delay_note": "",
                "offline_reported": False,
            },
        )
        assert r_sub.status_code == 200, r_sub.text
        with eng.connect() as conn:
            fr_row = conn.execute(
                text("SELECT period_kind, period_end, status FROM sup_reports WHERE task_id = :t AND is_first_report = TRUE"),
                {"t": tid},
            ).mappings().first()
            assert fr_row["period_kind"] == "monthly"
            assert fr_row["period_end"] == "2026-07-31"

            hedong_step = conn.execute(
                text("SELECT id FROM sup_steps WHERE task_id = :t AND stage = 'accept' AND approver = 'hedong' AND status = 'active'"),
                {"t": tid},
            ).scalar()
        assert hedong_step is not None
        assert client.post(
            f"/api/supervision/steps/{hedong_step}",
            headers=_browser_headers("hedong"),
            json={"action": "approve", "comment": "同意"},
        ).status_code == 200

        # 批量改牵头领导触发 _rebuild_unapproved_chain_steps：duanli 仍为 merged 绝不复活！
        r_bl = client.post(
            "/api/supervision/tasks/batch-leaders",
            headers=_browser_headers("yikedeng"),
            json={"task_ids": [tid], "lead_leaders": ["zhengyuanbing"]},
        )
        assert r_bl.status_code == 200, r_bl.text
        with eng.connect() as conn:
            st_after = {
                (r["role"], r["approver"]): r["status"]
                for r in conn.execute(
                    text("SELECT role, approver, status FROM sup_steps WHERE task_id = :t AND stage = 'accept'"),
                    {"t": tid},
                ).mappings().all()
            }
        assert st_after[("dept_head", "hedong")] == "approved"
        assert st_after[("dept_head", "duanli")] == "merged"
        assert st_after[("lead_leader", "zhengyuanbing")] == "active"

        # 2) 多负责人第 2 位 duanli 在推进期 report 流转中只见 approve_report，不出现 withdraw_report
        for ap_u in ("zhengyuanbing", "zhangjinming"):
            det_ap = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers(ap_u)).json()
            sid = next(a["step_id"] for a in det_ap["my_actions"] if a["kind"] == "approve_accept")
            assert client.post(f"/api/supervision/steps/{sid}", headers=_browser_headers(ap_u), json={"action": "approve"}).status_code == 200

        r_rep2 = client.post(
            f"/api/supervision/tasks/{tid}/branches/10/report",
            headers=_browser_headers("caowenzhong"),
            json={"report_status": "推进中", "progress_pct": 50, "progress_note": "第二期推进50%"},
        )
        assert r_rep2.status_code == 200, r_rep2.text
        det_duan = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("duanli")).json()
        duan_kinds = {a["kind"] for a in det_duan["my_actions"]}
        assert "approve_report" in duan_kinds
        assert "withdraw_report" not in duan_kinds

        # 3) 账号合并真实表迁移（sup_directives / sup_directive_targets / sup_task_notices / sup_leader_reports）
        with eng.begin() as conn:
            dir_id = int(
                conn.execute(
                    text("INSERT INTO sup_directives (task_id, author, role, text, created_at) VALUES (:t, 'old_u', 'leader', '批示', '2026-07-02T09:00:00') RETURNING id"),
                    {"t": tid},
                ).scalar()
            )
            conn.execute(
                text(
                    "INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role)"
                    " VALUES (:did, :t, 'old_u', 'executor'), (:did, :t, 'new_u', 'executor')"
                ),
                {"did": dir_id, "t": tid},
            )
            conn.execute(
                text(
                    "INSERT INTO sup_task_notices (task_id, dept_id, notice_kind, ref_stage, ref_id, actor, comment, target_username, target_role, created_at)"
                    " VALUES (:t, 10, 'return_notice', 'report', 1, 'old_u', '退回说明', 'old_u', 'executor', '2026-07-02T09:00:00')"
                ),
                {"t": tid},
            )
            conn.execute(
                text(
                    "INSERT INTO sup_leader_reports (task_id, author, target_leaders, summary, status, reply_comment, created_at)"
                    " VALUES (:t, 'old_u', '[\"old_u\",\"daicheng\"]', '阶段汇报', 'pending', '', '2026-07-02T09:00:00')"
                ),
                {"t": tid},
            )
        r_mm2 = client.post(
            "/api/admin/members/merge",
            headers=_browser_headers("yikedeng"),
            json={"source_username": "old_u", "target_username": "new_u"},
        )
        assert r_mm2.status_code == 200, r_mm2.text
        with eng.connect() as conn:
            assert conn.execute(text("SELECT author FROM sup_directives WHERE id = :id"), {"id": dir_id}).scalar() == "new_u"
            dt_users = [r[0] for r in conn.execute(text("SELECT username FROM sup_directive_targets WHERE directive_id = :id"), {"id": dir_id}).all()]
            assert dt_users == ["new_u"]
            nt_row = conn.execute(text("SELECT actor, target_username FROM sup_task_notices WHERE task_id = :t"), {"t": tid}).mappings().first()
            assert nt_row["actor"] == "new_u" and nt_row["target_username"] == "new_u"
            lr_row = conn.execute(text("SELECT author, target_leaders FROM sup_leader_reports WHERE task_id = :t"), {"t": tid}).mappings().first()
            assert lr_row["author"] == "new_u"
            assert "new_u" in lr_row["target_leaders"] and "old_u" not in lr_row["target_leaders"]

        # 4) 领导驾驶舱严禁混入本人仅作为部门负责人/执行人的非牵头任务；dashboard_views 单真相源同步
        r_t2 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "戴诚仅作为执行人的非牵头任务",
                "deadline": "2026-07-20",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "branch_configs": {"10": {"executor": "daicheng", "lead_leaders": ["zhengyuanbing"]}},
            },
        )
        assert r_t2.status_code in (200, 201), r_t2.text
        tid_exec_only = r_t2.json()["id"]

        ck_ldr_dc = client.get(
            "/api/supervision/cockpit/dataset?view_mode=leader",
            headers=_browser_headers("daicheng"),
        ).json()
        assert tid_exec_only not in {t["id"] for t in ck_ldr_dc["tasks"]}

        cal_ldr_dc = client.get(
            "/api/supervision/calendar?view=leader&month=2026-07",
            headers=_browser_headers("daicheng"),
        ).json()
        assert tid_exec_only not in {ev["task_id"] for ev in (cal_ldr_dc.get("events") or [])}

        # 5) dashboard_views 不含 company_cockpit 时，即使残留 company_readonly_view=True 也必须强制归零
        r_sync_off = client.put(
            "/api/admin/members/daicheng",
            headers=_browser_headers("yikedeng"),
            json={
                "display_name": "戴诚",
                "roles": ["leader"],
                "dashboard_views": ["leader_cockpit"],
                "company_readonly_view": True,
            },
        )
        assert r_sync_off.status_code == 200, r_sync_off.text
        me_dc2 = client.get("/api/supervision/me", headers=_browser_headers("daicheng")).json()
        assert me_dc2["company_readonly_view"] is False
        assert me_dc2["dashboard_views"] == ["leader_cockpit"]
