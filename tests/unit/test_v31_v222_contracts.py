"""重点工作督办 v2.2.2（Alembic 0031）核心契约单元测试：
1. 需求 1：任务下达领导最后周期（完成时限在本周或超期）自动升级推送 + 下达领导 6 类本周已办/应办口径（中间周期两级正常推进不计入）；
2. 需求 2：多位领导并排无序号展示 + 同层多领导并行会签（全部审过才进下一层，任一人退回作废同层并退回重提）；
3. 需求 3：任务退回全链路知晓（sup_task_notices → 部门负责人/管理员、牵头领导、督办专责进待我处理，退回人自身不重复推）及单点知晓/批量处理；
4. 需求 5：有向任务关联关系（equal / contains / contained_by 双向自动互显 + 仅 equal 支持填报自动同步更新）。
"""

import asyncio
import datetime
import json
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, event, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from app import cockpit, reports, tasks_flow  # noqa: E402
from app.db import today_cn  # noqa: E402
from app.task_actions import current_natural_period  # noqa: E402


class _FakeReq:
    def __init__(self, json_body=None, method="POST", query_params=None):
        self._body = json_body if json_body is not None else {}
        self.method = method
        self.headers = {"origin": "http://localhost:31081", "referer": "http://localhost:31081/"}
        self.query_params = query_params or {}

    async def json(self):
        return self._body


def _make_v31_engine():
    eng = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(eng, "connect")
    def _on_connect(dbapi_conn, _rec):
        dbapi_conn.execute("PRAGMA foreign_keys = OFF")

    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT, enabled BOOLEAN DEFAULT 1)"))
        conn.execute(text("CREATE TABLE dept_roles (dept_id INTEGER, username TEXT, role TEXT)"))
        conn.execute(text("CREATE TABLE user_departments (dept_id INTEGER, username TEXT)"))
        conn.execute(text("CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT)"))
        conn.execute(
            text(
                "CREATE TABLE sup_categories ("
                " id INTEGER PRIMARY KEY, code TEXT, name TEXT, enabled BOOLEAN DEFAULT 1,"
                " sort_no INTEGER DEFAULT 100, in_cockpit_chart BOOLEAN DEFAULT 1, config TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_tasks ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, seq INTEGER DEFAULT 1, seq_no INTEGER DEFAULT 1,"
                " category_id INTEGER, title TEXT, stage TEXT DEFAULT 'active', status TEXT DEFAULT '推进中',"
                " dept_id INTEGER, executor TEXT, issue_leader TEXT, issue_leaders TEXT DEFAULT '[]',"
                " lead_leader TEXT, accept_criteria TEXT DEFAULT '', feedback_freq TEXT DEFAULT 'weekly',"
                " deadline TEXT, assign_date TEXT, progress TEXT DEFAULT '', progress_pct REAL,"
                " coop_progress_pct REAL, overdue_resp_depts TEXT DEFAULT '[]', coop_lag_depts TEXT DEFAULT '[]',"
                " score TEXT, included BOOLEAN DEFAULT 1, created_by TEXT DEFAULT 'yikedeng',"
                " created_at TEXT DEFAULT '2026-12-01T08:00:00', archived_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_task_depts ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER, kind TEXT DEFAULT 'resp',"
                " dept_head TEXT, dept_admin TEXT, supervisor_head TEXT, lead_leader TEXT, lead_leaders TEXT DEFAULT '[]',"
                " executor TEXT, standard TEXT DEFAULT '', accept_criteria TEXT DEFAULT '', deadline TEXT,"
                " freq TEXT DEFAULT 'weekly', feedback_freq TEXT DEFAULT 'weekly', line_status TEXT DEFAULT 'active', report_status TEXT DEFAULT '推进中',"
                " progress_note TEXT DEFAULT '', progress_pct REAL, score TEXT, acked_at TEXT, acked_by TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_reports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " period_kind TEXT DEFAULT 'weekly', period_start TEXT, period_end TEXT,"
                " status TEXT DEFAULT 'open', report_status TEXT DEFAULT '', progress_note TEXT DEFAULT '',"
                " progress_pct INTEGER, delay_note TEXT DEFAULT '', submitted_by TEXT, submitted_at TEXT,"
                " late BOOLEAN DEFAULT 0, offline_reported BOOLEAN DEFAULT 0, no_progress BOOLEAN DEFAULT 0)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_steps ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, stage TEXT, report_id INTEGER,"
                " dept_id INTEGER, step_group TEXT DEFAULT 'branch', round INTEGER DEFAULT 1, step_no INTEGER DEFAULT 1,"
                " role TEXT, approver TEXT, kind TEXT DEFAULT 'approve', status TEXT DEFAULT 'pending',"
                " score TEXT, comment TEXT DEFAULT '', acted_at TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_changes ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER, status TEXT DEFAULT 'flow',"
                " new_deadline TEXT, new_freq TEXT, new_criteria TEXT, reason TEXT, submitted_by TEXT, decided_at TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_assessments ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, status TEXT DEFAULT 'flow',"
                " note TEXT, file_name TEXT, created_by TEXT, created_at TEXT, decided_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_directives ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT, role TEXT, text TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_directive_targets ("
                " directive_id INTEGER, task_id INTEGER, username TEXT, target_role TEXT, acked_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_leader_reports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT, target_leaders TEXT DEFAULT '[]',"
                " summary TEXT, status TEXT DEFAULT 'pending', reply_comment TEXT DEFAULT '',"
                " replied_by TEXT, replied_at TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_task_links ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, code_a TEXT NOT NULL, code_b TEXT NOT NULL,"
                " relation_type TEXT NOT NULL DEFAULT 'equal', reason TEXT DEFAULT '', created_by TEXT,"
                " created_at TEXT DEFAULT '2026-12-08T10:00:00', UNIQUE(code_a, code_b))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_task_notices ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, dept_id INTEGER,"
                " notice_kind TEXT NOT NULL DEFAULT 'return_notice', ref_stage TEXT NOT NULL DEFAULT '',"
                " ref_id INTEGER, actor TEXT NOT NULL DEFAULT '', comment TEXT NOT NULL DEFAULT '',"
                " target_username TEXT NOT NULL, target_role TEXT NOT NULL DEFAULT '',"
                " acked_at TEXT, created_at TEXT NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_issues (id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, period_type TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreports (id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER, status TEXT, urged_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_attachments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, task_code TEXT,"
                " entity_type TEXT, entity_id INTEGER, file_name TEXT, mime_type TEXT, size_bytes INTEGER,"
                " storage_path TEXT, uploaded_by TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_report_checks (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, report_id INTEGER,"
                " has_issue BOOLEAN, category TEXT, opinion TEXT, checked_at TEXT)"
            )
        )

        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (10, '数字业务服务中心', 1)"))
        conn.execute(text("INSERT INTO dept_roles (dept_id, username, role) VALUES (10, 'head_a', 'head')"))
        conn.execute(text("INSERT INTO dept_roles (dept_id, username, role) VALUES (10, 'admin_a', 'admin')"))
        conn.execute(
            text(
                "INSERT INTO sup_categories (id, code, name, enabled, config)"
                " VALUES (1, 'ZYH', '周月会部署任务', 1, :cfg)"
            ),
            {
                "cfg": json.dumps(
                    {"fields": {"lead_leader": True, "issue_leader": True, "dept_head": True, "progress_pct": True}}
                )
            },
        )
    return eng


def test_parallel_countersign_approve_and_reject_voids_siblings():
    eng = _make_v31_engine()
    steps = tasks_flow.build_deduped_steps(
        [
            ("dept_head", "head_a"),
            ("lead_leader", "ldr_1"),
            ("lead_leader", "ldr_2"),
            ("issue_leader", "issuer_big"),
        ]
    )
    assert [s["status"] for s in steps] == ["active", "pending", "pending", "pending"]

    # 直接以同层两位领导起步：同步激活会签
    top_parallel = tasks_flow.build_deduped_steps(
        [("lead_leader", "ldr_1"), ("lead_leader", "ldr_2"), ("issue_leader", "issuer_big")]
    )
    assert [s["status"] for s in top_parallel] == ["active", "active", "pending"]

    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id, issue_leader, issue_leaders)"
                " VALUES (1, 'CODEPAR00001', 1, '并行会签测试任务', 'active', 10, 'issuer_big', '[\"issuer_big\"]')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, dept_admin, lead_leaders, executor, line_status)"
                " VALUES (1, 1, 10, 'resp', 'head_a', 'admin_a', '[\"ldr_1\",\"ldr_2\"]', 'exec_a', 'active')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, status, report_status, progress_note)"
                " VALUES (100, 1, 10, 'flow', '滞后', '需双领导会签')"
            )
        )
        tasks_flow.insert_step_rows(
            conn,
            task_id=1,
            stage="report",
            round_no=1,
            step_defs=steps,
            report_id=100,
            dept_id=10,
            step_group="branch",
        )

    with ExitStack() as st:
        st.enter_context(patch.object(tasks_flow, "engine", eng))
        st.enter_context(patch.object(tasks_flow, "_inspectors", return_value={"yikedeng"}))
        st.enter_context(patch.object(tasks_flow, "_real_names_map", return_value={"head_a": "主任A", "ldr_1": "谢禄江", "ldr_2": "戴诚", "issuer_big": "张津铭", "yikedeng": "易剋燈"}))

        with eng.connect() as conn:
            s_head = conn.execute(text("SELECT id FROM sup_steps WHERE approver = 'head_a'")).scalar()
            s_l1 = conn.execute(text("SELECT id FROM sup_steps WHERE approver = 'ldr_1'")).scalar()
            s_l2 = conn.execute(text("SELECT id FROM sup_steps WHERE approver = 'ldr_2'")).scalar()

        # 1) 部门负责人通过 -> 同层两位牵头领导 ldr_1 与 ldr_2 同时变为 active！
        with patch.object(tasks_flow, "_require_browser", return_value=("head_a", None)):
            res = asyncio.run(tasks_flow.sup_step_act(s_head, _FakeReq({"action": "approve", "comment": "同意"})))
            assert res["ok"] is True

        with eng.connect() as conn:
            st_map = {r.approver: r.status for r in conn.execute(text("SELECT approver, status FROM sup_steps")).all()}
            assert st_map == {"head_a": "approved", "ldr_1": "active", "ldr_2": "active", "issuer_big": "pending"}

        # 2) ldr_1 先通过 -> ldr_2 仍 active，issuer_big 仍 pending（必须全部会签完才进下一层）
        with patch.object(tasks_flow, "_require_browser", return_value=("ldr_1", None)):
            res = asyncio.run(tasks_flow.sup_step_act(s_l1, _FakeReq({"action": "approve", "comment": "同意"})))
            assert res["ok"] is True

        with eng.connect() as conn:
            st_map = {r.approver: r.status for r in conn.execute(text("SELECT approver, status FROM sup_steps")).all()}
            assert st_map == {"head_a": "approved", "ldr_1": "approved", "ldr_2": "active", "issuer_big": "pending"}

        # 3) ldr_2 也通过 -> 自动激活 issuer_big
        with patch.object(tasks_flow, "_require_browser", return_value=("ldr_2", None)):
            res = asyncio.run(tasks_flow.sup_step_act(s_l2, _FakeReq({"action": "approve", "comment": "同意"})))
            assert res["ok"] is True

        with eng.connect() as conn:
            st_map = {r.approver: r.status for r in conn.execute(text("SELECT approver, status FROM sup_steps")).all()}
            assert st_map == {"head_a": "approved", "ldr_1": "approved", "ldr_2": "approved", "issuer_big": "active"}

        # 4) 另一轮会签中任一人退回 -> 同层另一位 active 会签人立即 voided，同时全链路产生退回知晓！
        with eng.begin() as conn:
            conn.execute(text("UPDATE sup_reports SET status = 'flow' WHERE id = 100"))
            tasks_flow.insert_step_rows(
                conn,
                task_id=1,
                stage="report",
                round_no=2,
                step_defs=top_parallel,
                report_id=100,
                dept_id=10,
                step_group="branch",
            )
            r2_l1 = conn.execute(text("SELECT id FROM sup_steps WHERE round = 2 AND approver = 'ldr_1'")).scalar()

        with patch.object(tasks_flow, "_require_browser", return_value=("ldr_1", None)):
            res_rej = asyncio.run(tasks_flow.sup_step_act(r2_l1, _FakeReq({"action": "reject", "comment": "请补齐佐证数据"})))
            assert res_rej["ok"] is True

        with eng.connect() as conn:
            r2_map = {
                r.approver: r.status
                for r in conn.execute(text("SELECT approver, status FROM sup_steps WHERE round = 2")).all()
            }
            assert r2_map == {"ldr_1": "rejected", "ldr_2": "voided", "issuer_big": "voided"}
            assert conn.execute(text("SELECT status FROM sup_reports WHERE id = 100")).scalar() == "open"
            # 退回知晓通知应发给：head_a、admin_a、ldr_2（另一牵头领导）、yikedeng（专责）；不发给退回人 ldr_1，不发给已拿重提待办的 exec_a
            nt_users = {
                r.target_username
                for r in conn.execute(text("SELECT target_username FROM sup_task_notices WHERE acked_at IS NULL")).all()
            }
            assert nt_users == {"head_a", "admin_a", "ldr_2", "yikedeng"}


def test_return_notices_in_todos_and_batch_handle():
    eng = _make_v31_engine()
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id, issue_leader, issue_leaders)"
                " VALUES (2, 'CODERET00002', 1, '退回知晓链路任务', 'active', 10, 'issuer_big', '[\"issuer_big\"]')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, dept_admin, lead_leaders, executor, line_status)"
                " VALUES (2, 2, 10, 'resp', 'head_a', 'admin_a', '[\"ldr_1\"]', 'exec_a', 'active')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, status, report_status, progress_note, period_start, period_end)"
                " VALUES (200, 2, 10, 'flow', '推进中', '原填报', '2026-12-07', '2026-12-13')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_steps (id, task_id, stage, report_id, dept_id, step_group, round, step_no, role, approver, kind, status)"
                " VALUES (301, 2, 'report', 200, 10, 'branch', 1, 1, 'lead_leader', 'ldr_1', 'approve', 'active')"
            )
        )

    with ExitStack() as st:
        st.enter_context(patch.object(tasks_flow, "engine", eng))
        st.enter_context(patch.object(tasks_flow, "_inspectors", return_value={"yikedeng"}))
        st.enter_context(patch.object(tasks_flow, "_is_inspector", side_effect=lambda u: u == "yikedeng"))
        st.enter_context(patch.object(tasks_flow, "_is_admin", return_value=False))
        st.enter_context(patch.object(tasks_flow, "_is_sup_admin", return_value=False))
        st.enter_context(patch.object(tasks_flow, "_my_dept_roles", side_effect=lambda u: {10} if u in ("head_a", "admin_a") else set()))
        st.enter_context(patch.object(tasks_flow, "_user_member_depts", side_effect=lambda u: {10} if u in ("head_a", "admin_a", "exec_a") else set()))
        st.enter_context(patch.object(tasks_flow, "_my_leader_depts", return_value=set()))
        st.enter_context(patch.object(tasks_flow, "_my_supervisor_depts", return_value=set()))
        st.enter_context(patch.object(tasks_flow, "_has_task_leadership", return_value=True))
        st.enter_context(patch.object(tasks_flow, "_has_task_execution", return_value=True))
        st.enter_context(patch.object(tasks_flow, "_real_names_map", return_value={"ldr_1": "戴诚", "head_a": "主任A", "admin_a": "管理员A", "yikedeng": "易剋燈"}))

        with patch.object(tasks_flow, "_require_browser", return_value=("ldr_1", None)):
            res = asyncio.run(tasks_flow.sup_step_act(301, _FakeReq({"action": "reject", "comment": "未附整改佐证"})))
            assert res["ok"] is True

        # 执行人待我处理看到 is_returned=True 与退回意见
        exec_todos = tasks_flow._my_todos("exec_a")
        rf = next(t for t in exec_todos if t["kind"] == "report_fill" and t["task_id"] == 2)
        assert rf["is_returned"] is True
        assert rf["bounced_comment"] == "未附整改佐证"

        # 部门负责人、管理员、督办专责均在待我处理收到 return_notice
        head_todos = tasks_flow._my_todos("head_a")
        head_nt = next(t for t in head_todos if t["kind"] == "return_notice" and t["task_id"] == 2)
        assert head_nt["comment"] == "未附整改佐证"
        assert head_nt["ref_stage_label"] == "进展填报退回"

        insp_todos = tasks_flow._my_todos("yikedeng")
        insp_nt = next(t for t in insp_todos if t["kind"] == "return_notice" and t["task_id"] == 2)

        # 批量处理一键知晓
        with patch.object(tasks_flow, "_require_browser", return_value=("yikedeng", None)):
            bh = asyncio.run(
                tasks_flow.sup_todos_batch_handle(
                    _FakeReq({"items": [{"kind": "return_notice", "notice_id": insp_nt["notice_id"]}]})
                )
            )
            assert bh["ok"] is True and bh["acked_notices"] == 1 and bh["handled_count"] == 1
        assert not any(t["kind"] == "return_notice" for t in tasks_flow._my_todos("yikedeng"))

        # 单条知晓接口
        with patch.object(tasks_flow, "_require_browser", return_value=("head_a", None)):
            ak = asyncio.run(tasks_flow.sup_notice_ack(head_nt["notice_id"], _FakeReq({})))
            assert ak["ok"] is True and ak["changed"] is True
        assert not any(t["kind"] == "return_notice" for t in tasks_flow._my_todos("head_a"))


def test_issue_leader_last_cycle_push_and_six_category_weekly_due():
    eng = _make_v31_engine()
    today = today_cn()
    ws, we = current_natural_period("weekly", today)
    far_dl = (today + datetime.timedelta(days=60)).isoformat()

    with eng.begin() as conn:
        # 任务 A：中间周期（60天后到期）+ 有牵头领导
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id, issue_leader, issue_leaders, deadline)"
                " VALUES (10, 'CODEMID00010', 1, '中间周期两级任务', 'active', 10, 'issuer_big', '[\"issuer_big\"]', :dl)"
            ),
            {"dl": far_dl},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, lead_leaders, executor, deadline, freq, line_status)"
                " VALUES (10, 10, 10, 'resp', 'head_a', '[\"ldr_1\"]', 'exec_a', :dl, 'weekly', 'active')"
            ),
            {"dl": far_dl},
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status)"
                " VALUES (1010, 10, 10, 'weekly', :ps, :pe, 'open')"
            ),
            {"ps": ws, "pe": we},
        )
        # 任务 B：最后周期（完成时限落在本周）+ 有牵头领导
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id, issue_leader, issue_leaders, deadline)"
                " VALUES (11, 'CODELAST0011', 1, '最后周期两级任务', 'active', 10, 'issuer_big', '[\"issuer_big\"]', :dl)"
            ),
            {"dl": we},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, lead_leaders, executor, deadline, freq, line_status)"
                " VALUES (11, 11, 10, 'resp', 'head_a', '[\"ldr_1\"]', 'exec_a', :dl, 'weekly', 'active')"
            ),
            {"dl": we},
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status)"
                " VALUES (1011, 11, 10, 'weekly', :ps, :pe, 'open')"
            ),
            {"ps": ws, "pe": we},
        )

    # 1) 验证填报审批链生成：任务 A（中间周期推进中）不推 issuer_big；任务 B（最后周期推进中）自动推 issuer_big！
    with eng.begin() as conn:
        t_a = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 10")).mappings().first()
        l_a = conn.execute(text("SELECT * FROM sup_task_depts WHERE id = 10")).mappings().first()
        r_a = conn.execute(text("SELECT * FROM sup_reports WHERE id = 1010")).mappings().first()
        t_b = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 11")).mappings().first()
        l_b = conn.execute(text("SELECT * FROM sup_task_depts WHERE id = 11")).mappings().first()
        r_b = conn.execute(text("SELECT * FROM sup_reports WHERE id = 1011")).mappings().first()

        with patch.object(reports, "_real_names_map", return_value={}):
            reports._submit_single_report(
                conn,
                report_row=r_a,
                task_row=t_a,
                line_row=l_a,
                actor="exec_a",
                status="推进中",
                note="按计划推进中间节点",
                pct=40,
                delay="",
                attachments=[],
            )
            reports._submit_single_report(
                conn,
                report_row=r_b,
                task_row=t_b,
                line_row=l_b,
                actor="exec_a",
                status="推进中",
                note="到期周冲刺收尾",
                pct=90,
                delay="",
                attachments=[],
            )
        steps_a = [r.role for r in conn.execute(text("SELECT role FROM sup_steps WHERE report_id = 1010")).all()]
        steps_b = [r.role for r in conn.execute(text("SELECT role FROM sup_steps WHERE report_id = 1011")).all()]
        assert "issue_leader" not in steps_a
        assert "issue_leader" in steps_b

    # 2) 验证 build_weekly_tasks：任务下达领导视角仅计入最后周期任务 B，不计入中间周期正常推进的任务 A！
    bounds = {
        "today": today.isoformat(),
        "week_start": ws,
        "week_end": we,
        "month_end": (today + datetime.timedelta(days=20)).isoformat(),
    }
    tasks_payload = [
        {
            "id": 10,
            "code": "CODEMID00010",
            "display_code": "DB-2026-010",
            "title": "中间周期两级任务",
            "category_id": 1,
            "category_name": "周月会部署任务",
            "stage": "active",
            "deadline": far_dl,
            "issue_leaders": ["issuer_big"],
            "lead_leaders": ["ldr_1"],
            "resp_dept_ids": [10],
            "resp_dept_label": "数字业务服务中心",
            "resp_branches": [
                {"dept_id": 10, "dept_name": "数字业务服务中心", "lead_leaders": ["ldr_1"], "line_status": "active", "freq": "weekly", "deadline": far_dl, "executor_name": "执行A"}
            ],
        },
        {
            "id": 11,
            "code": "CODELAST0011",
            "display_code": "DB-2026-011",
            "title": "最后周期两级任务",
            "category_id": 1,
            "category_name": "周月会部署任务",
            "stage": "active",
            "deadline": we,
            "issue_leaders": ["issuer_big"],
            "lead_leaders": ["ldr_1"],
            "resp_dept_ids": [10],
            "resp_dept_label": "数字业务服务中心",
            "resp_branches": [
                {"dept_id": 10, "dept_name": "数字业务服务中心", "lead_leaders": ["ldr_1"], "line_status": "active", "freq": "weekly", "deadline": we, "executor_name": "执行A"}
            ],
        },
        {
            "id": 12,
            "code": "CODESING0012",
            "display_code": "DB-2026-012",
            "title": "无牵头领导单级任务",
            "category_id": 1,
            "category_name": "周月会部署任务",
            "stage": "active",
            "deadline": far_dl,
            "issue_leaders": ["issuer_big"],
            "lead_leaders": [],
            "resp_dept_ids": [10],
            "resp_dept_label": "数字业务服务中心",
            "resp_branches": [
                {"dept_id": 10, "dept_name": "数字业务服务中心", "lead_leaders": [], "line_status": "active", "freq": "weekly", "deadline": far_dl, "executor_name": "执行A"}
            ],
        },
    ]
    with eng.connect() as conn:
        rep_all = conn.execute(text("SELECT * FROM sup_reports")).mappings().all()
        step_all = conn.execute(text("SELECT * FROM sup_steps")).mappings().all()

    issuer_wt = cockpit.build_weekly_tasks(
        tasks_payload,
        rep_all,
        step_all,
        [],
        bounds,
        viewer_username="issuer_big",
        viewer_role_mode="leader",
    )
    issuer_ids = [w["task_id"] for w in issuer_wt]
    assert 10 not in issuer_ids  # 中间周期正常推进不计入任务下达领导应办
    assert 11 in issuer_ids      # 最后周期（到期周）计入任务下达领导应办
    assert 12 in issuer_ids      # 无牵头领导单级任务计入任务下达领导应办

    # 督办专责/全盘视角三项均计入
    all_wt = cockpit.build_weekly_tasks(
        tasks_payload, rep_all, step_all, [], bounds, viewer_role_mode="all"
    )
    assert {w["task_id"] for w in all_wt} == {10, 11, 12}


def test_directed_task_links_bidirectional_and_equal_only_sync():
    eng = _make_v31_engine()
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id)"
                " VALUES (20, 'CODEPARENT20', 1, '年度总任务', 'active', 10),"
                "        (21, 'CODECHILD021', 1, '周会子任务', 'active', 10),"
                "        (22, 'CODEEQUAL022', 1, '同项等价任务', 'active', 10)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, executor, line_status)"
                " VALUES (20, 20, 10, 'resp', 'head_a', 'exec_a', 'active'),"
                "        (21, 21, 10, 'resp', 'head_a', 'exec_a', 'active'),"
                "        (22, 22, 10, 'resp', 'head_a', 'exec_a', 'active')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, status) VALUES (2020, 20, 10, 'open'), (2021, 21, 10, 'open'), (2022, 22, 10, 'open')"
            )
        )

    with ExitStack() as st:
        st.enter_context(patch.object(tasks_flow, "engine", eng))
        st.enter_context(patch.object(reports, "_real_names_map", return_value={}))
        st.enter_context(patch.object(tasks_flow, "_require_browser", return_value=("yikedeng", None)))
        st.enter_context(patch.object(tasks_flow, "_inspectors", return_value={"yikedeng"}))
        st.enter_context(patch.object(tasks_flow, "_is_inspector", return_value=True))
        st.enter_context(patch.object(tasks_flow, "_my_dept_roles", return_value=set()))

        # 20 包含 21；20 等于 22
        r1 = asyncio.run(tasks_flow.sup_link_create(20, _FakeReq({"other_code": "CODECHILD021", "relation": "contains"})))
        assert r1["ok"] is True and r1["relation"] == "contains" and r1["relation_label"] == "包含"
        r2 = asyncio.run(tasks_flow.sup_link_create(20, _FakeReq({"other_code": "CODEEQUAL022", "relation": "equal"})))
        assert r2["ok"] is True and r2["relation"] == "equal"

        with eng.connect() as conn:
            links_20 = {lk["code"]: lk["relation"] for lk in tasks_flow._linked_tasks_for_code(conn, "CODEPARENT20")}
            links_21 = {lk["code"]: lk["relation"] for lk in tasks_flow._linked_tasks_for_code(conn, "CODECHILD021")}
            links_22 = {lk["code"]: lk["relation"] for lk in tasks_flow._linked_tasks_for_code(conn, "CODEEQUAL022")}
            assert links_20 == {"CODECHILD021": "contains", "CODEEQUAL022": "equal"}
            assert links_21 == {"CODEPARENT20": "contained_by"}
            assert links_22 == {"CODEPARENT20": "equal"}

        # 在 20 提交填报并勾选 sync_linked：仅 equal 关系的 22 被同步，contains 关系的 21 不被覆盖！
        with eng.begin() as conn:
            t20 = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 20")).mappings().first()
            synced = reports._sync_linked_reports_in_tx(
                conn,
                task=t20,
                dept_id=10,
                actor="exec_a",
                status="推进中",
                note="统一同步进展",
                pct=60.0,
                delay="",
                attachments=[],
                qc_jobs=[],
            )
            assert synced == ["CODEEQUAL022"]
            assert conn.execute(text("SELECT progress_note FROM sup_reports WHERE id = 2022")).scalar() == "统一同步进展"
            assert conn.execute(text("SELECT progress_note FROM sup_reports WHERE id = 2021")).scalar() in ("", None)

        # 反向解绑（在 21 上删除与 20 的关系）正常清理
        rd = asyncio.run(tasks_flow.sup_link_delete(21, "CODEPARENT20", _FakeReq({}, method="DELETE")))
        assert rd["ok"] is True
        with eng.connect() as conn:
            assert tasks_flow._linked_tasks_for_code(conn, "CODECHILD021") == []


def test_frontend_leader_display_parallel_no_arrows_and_return_notice_batch_spec():
    plugin_dir = (REPO_ROOT / "plugin" / "dsh-web-supervision").resolve()
    helpers_path = (plugin_dir / "src" / "lib" / "helpers.js").resolve()
    script = f"""
import assert from 'node:assert/strict';
import esbuild from 'esbuild';

const built = await esbuild.build({{
  entryPoints: [{json.dumps(str(helpers_path))}],
  bundle: true,
  write: false,
  format: 'esm',
  plugins: [{{
    name: 'mock-ui',
    setup(build) {{
      build.onResolve({{ filter: /^@dsh-web\\/ui$/ }}, () => ({{ path: 'mock-ui', namespace: 'mock-ui' }}));
      build.onLoad({{ filter: /.*/, namespace: 'mock-ui' }}, () => ({{
        contents: 'export function fmtTime(v) {{ return String(v || ""); }}',
        loader: 'js',
      }}));
    }},
  }}],
}});
const modUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const h = await import(modUrl);

h.setDirectoryUsers([
  {{ username: 'xlj', real_name: '谢禄江' }},
  {{ username: 'dc', real_name: '戴诚' }},
  {{ username: 'zyb', real_name: '郑元兵' }},
]);
const formatted = h.uSerialNames(['xlj', 'dc', 'zyb']);
assert.equal(formatted, '谢禄江、戴诚、郑元兵');
assert.ok(!formatted.includes('①') && !formatted.includes('→'), 'Must not contain circled numbers or arrows');

const spec = h.getTodoBatchSpec({{ kind: 'return_notice', notice_id: 42 }});
assert.deepEqual(spec, {{ key: 'return_notice:42', kind: 'return_notice', notice_id: 42 }});
console.log('FRONTEND_V222_HELPERS_PASS');
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=str(plugin_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"node failed: {proc.stderr}\n{proc.stdout}"
    assert "FRONTEND_V222_HELPERS_PASS" in proc.stdout


def test_parallel_completion_bounce_and_all_pass_and_return_isolation():
    """验证审查整改项 #1/#3/#4/#6/#7：
    1) 多下达领导并行会签销项评定时，首位评「未完成」立即作废同层其余步骤、局部退回并推知晓且执行人待办 is_returned=True；
    2) 多部门 accept 退回 A 不连坐 B；change 退回须推执行人/申请人；删除任务级联清理 sup_task_notices；
    3) _rebuild_unapproved_chain_steps 保留最后周期填报的 issue_leader；
    4) _sync_plan_similar_links 保留已有手工关联 reason/created_by 并对非法 relation 返回 400。
    """
    eng = _make_v31_engine()
    today = today_cn()
    ws, we = current_natural_period("weekly", today)
    with eng.begin() as conn:
        # 任务 30：两位下达领导并行会签销项评定（dept 10 & dept 20）
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id, issue_leader, issue_leaders, deadline)"
                " VALUES (30, 'CODECOMP0030', 1, '双下达领导销项会签任务', 'active', 10, 'il_1', '[\"il_1\",\"il_2\"]', :dl)"
            ),
            {"dl": we},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, dept_admin, lead_leaders, executor, deadline, freq, line_status)"
                " VALUES (301, 30, 10, 'resp', 'head_a', 'admin_a', '[\"ldr_1\"]', 'exec_a', :dl, 'weekly', 'line_completed'),"
                "        (302, 30, 20, 'resp', 'head_b', NULL, '[\"ldr_2\"]', 'exec_b', :dl, 'weekly', 'line_completed')"
            ),
            {"dl": we},
        )
        conn.execute(
            text(
                "INSERT INTO sup_steps (id, task_id, stage, step_group, round, step_no, role, approver, kind, status)"
                " VALUES (901, 30, 'completion', 'summary', 1, 1, 'issue_leader', 'il_1', 'approve', 'active'),"
                "        (902, 30, 'completion', 'summary', 1, 2, 'issue_leader', 'il_2', 'approve', 'active')"
            )
        )
        # 任务 31：多部门 accept 汇总仅退回 dept 10，不得连坐 dept 20
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id, issue_leader, issue_leaders)"
                " VALUES (31, 'CODEACC00031', 1, '多部门承接退回隔离', 'pending_accept', 10, 'il_1', '[\"il_1\"]')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, executor, line_status)"
                " VALUES (311, 31, 10, 'resp', 'head_a', 'exec_a', 'pending_accept'),"
                "        (312, 31, 20, 'resp', 'head_b', 'exec_b', 'pending_plan')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_steps (id, task_id, stage, dept_id, step_group, round, step_no, role, approver, kind, status)"
                " VALUES (911, 31, 'accept', NULL, 'summary', 1, 1, 'issue_leader', 'il_1', 'approve', 'active')"
            )
        )
        # 任务 32：任务变更退回（须通知执行人/变更申请人）+ 最后周期填报链路重建 + 手工关联保留
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, code, category_id, title, stage, dept_id, issue_leader, issue_leaders, deadline)"
                " VALUES (32, 'CODECHG00032', 1, '变更退回与链路重建任务', 'active', 10, 'il_1', '[\"il_1\"]', :dl)"
            ),
            {"dl": we},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, lead_leaders, executor, deadline, freq, line_status)"
                " VALUES (321, 32, 10, 'resp', 'head_a', '[\"ldr_1\"]', 'exec_a', :dl, 'weekly', 'active')"
            ),
            {"dl": we},
        )
        conn.execute(
            text(
                "INSERT INTO sup_changes (id, task_id, dept_id, reason, submitted_by, status)"
                " VALUES (501, 32, 10, '申请顺延', 'exec_a', 'flow')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, report_status)"
                " VALUES (502, 32, 10, 'weekly', :ps, :pe, 'flow', '推进中')"
            ),
            {"ps": ws, "pe": we},
        )
        conn.execute(
            text(
                "INSERT INTO sup_steps (id, task_id, stage, report_id, dept_id, step_group, round, step_no, role, approver, kind, status)"
                " VALUES (921, 32, 'change', 501, 10, 'branch', 1, 1, 'lead_leader', 'ldr_1', 'approve', 'active'),"
                "        (922, 32, 'report', 502, 10, 'branch', 1, 1, 'dept_head', 'head_a', 'approve', 'active')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_links (code_a, code_b, relation_type, reason, created_by)"
                " VALUES ('CODEACC00031', 'CODECHG00032', 'contains', '专责手工关联', 'yikedeng')"
            )
        )

    with ExitStack() as st:
        st.enter_context(patch.object(tasks_flow, "engine", eng))
        st.enter_context(patch.object(tasks_flow, "_inspectors", return_value={"yikedeng"}))
        st.enter_context(patch.object(tasks_flow, "_is_inspector", side_effect=lambda u: u == "yikedeng"))
        st.enter_context(patch.object(tasks_flow, "_is_admin", return_value=False))
        st.enter_context(patch.object(tasks_flow, "_is_sup_admin", return_value=False))
        st.enter_context(patch.object(tasks_flow, "_has_leader_role", return_value=False))
        st.enter_context(patch.object(tasks_flow, "_my_dept_roles", side_effect=lambda u: {10} if u in ("head_a", "admin_a") else ({20} if u == "head_b" else {})))
        st.enter_context(patch.object(tasks_flow, "_user_member_depts", side_effect=lambda u: {10} if u in ("head_a", "admin_a", "exec_a") else ({20} if u in ("head_b", "exec_b") else set())))
        st.enter_context(patch.object(tasks_flow, "_my_leader_depts", return_value=set()))
        st.enter_context(patch.object(tasks_flow, "_my_supervisor_depts", return_value=set()))
        st.enter_context(patch.object(tasks_flow, "_has_task_leadership", return_value=True))
        st.enter_context(patch.object(tasks_flow, "_has_task_execution", return_value=True))
        st.enter_context(patch.object(tasks_flow, "_real_names_map", return_value={"il_1": "下达一", "il_2": "下达二", "ldr_1": "牵头一", "exec_a": "执行A"}))

        # 1) 首位下达领导 il_1 评 dept 10「未完成」、dept 20「优秀」-> 立即作废 il_2 会签步，局部退回 dept 10，执行人 exec_a 看到 is_returned=True
        with patch.object(tasks_flow, "_require_browser", return_value=("il_1", None)):
            r_b = asyncio.run(
                tasks_flow.sup_step_act(
                    901,
                    _FakeReq({"action": "approve", "branch_scores": {"10": "未完成", "20": "优秀"}, "comment": "10部门佐证不足"}),
                )
            )
            assert r_b["ok"] is True and r_b.get("bounced") is True
        with eng.connect() as conn:
            assert conn.execute(text("SELECT status FROM sup_steps WHERE id = 902")).scalar() == "voided"
            assert conn.execute(text("SELECT score FROM sup_task_depts WHERE id = 301")).scalar() == "未完成"
            assert conn.execute(text("SELECT score FROM sup_task_depts WHERE id = 302")).scalar() == "优秀"
            nt_30 = {r.target_username for r in conn.execute(text("SELECT target_username FROM sup_task_notices WHERE task_id = 30")).all()}
            assert {"head_a", "admin_a", "ldr_1", "yikedeng"}.issubset(nt_30)
            assert "ldr_2" not in nt_30  # 绝不误推未退回的 dept 20 牵头领导
        exec_a_todos = tasks_flow._my_todos("exec_a")
        rf_30 = next(t for t in exec_a_todos if t["kind"] == "report_fill" and t["task_id"] == 30)
        assert rf_30["is_returned"] is True and "10部门佐证不足" in rf_30["bounced_comment"]

        # 2) 多部门 accept 汇总仅退回 dept 10 -> dept 10 is_returned=True，dept 20 is_returned=False
        with patch.object(tasks_flow, "_require_browser", return_value=("il_1", None)):
            r_acc = asyncio.run(
                tasks_flow.sup_step_act(
                    911,
                    _FakeReq({"action": "reject", "reject_dept_ids": [10], "comment": "仅10部门需补充标准"}),
                )
            )
            assert r_acc["ok"] is True
        bp_a = next(t for t in tasks_flow._my_todos("exec_a") if t["kind"] == "branch_plan" and t["task_id"] == 31)
        bp_b = next(t for t in tasks_flow._my_todos("exec_b") if t["kind"] == "branch_plan" and t["task_id"] == 31)
        assert bp_a["is_returned"] is True and "仅10部门" in bp_a["bounced_comment"]
        assert bp_b["is_returned"] is False and bp_b["bounced_comment"] == ""

        # 3) 任务变更退回 -> 执行人 exec_a 亦收到 return_notice
        with patch.object(tasks_flow, "_require_browser", return_value=("ldr_1", None)):
            r_ch = asyncio.run(
                tasks_flow.sup_step_act(921, _FakeReq({"action": "reject", "comment": "延期理由不充分"}))
            )
            assert r_ch["ok"] is True
        with eng.connect() as conn:
            nt_32 = {r.target_username for r in conn.execute(text("SELECT target_username FROM sup_task_notices WHERE task_id = 32")).all()}
            assert "exec_a" in nt_32 and "head_a" in nt_32 and "yikedeng" in nt_32

        # 4) _rebuild_unapproved_chain_steps 对最后周期填报保留 issue_leader
        with eng.begin() as conn:
            t32 = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 32")).mappings().first()
            l32 = tasks_flow._task_lines(conn, 32)
            tasks_flow._rebuild_unapproved_chain_steps(
                conn, t32, {"dept_head": True, "lead_leader": True, "issue_leader": True}, l32, ["il_1"]
            )
            roles_502 = [
                r.role
                for r in conn.execute(
                    text("SELECT role FROM sup_steps WHERE task_id = 32 AND report_id = 502 ORDER BY step_no")
                ).all()
            ]
            assert "issue_leader" in roles_502

        # 5) _sync_plan_similar_links 保留已有手工关联 reason/created_by，并对非法 relation 返回 400
        with patch.object(tasks_flow, "_require_browser", return_value=("exec_a", None)):
            bad_res = asyncio.run(
                tasks_flow.sup_branch_plan(
                    31,
                    10,
                    _FakeReq({"draft": True, "similar_codes": [{"code": "CODECHG00032", "relation": "invalid_rel"}]}),
                )
            )
            assert getattr(bad_res, "status_code", 200) == 400
            ok_res = asyncio.run(
                tasks_flow.sup_branch_plan(
                    31,
                    10,
                    _FakeReq({"draft": True, "similar_codes": [{"code": "CODECHG00032", "relation": "contains"}]}),
                )
            )
            assert ok_res["ok"] is True
        with eng.connect() as conn:
            lk_row = conn.execute(
                text("SELECT reason, created_by FROM sup_task_links WHERE code_a = 'CODEACC00031' AND code_b = 'CODECHG00032'")
            ).mappings().first()
            assert lk_row["reason"] == "专责手工关联" and lk_row["created_by"] == "yikedeng"

        # 6) _delete_task_cascade 清理 sup_task_notices
        with eng.begin() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM sup_task_notices WHERE task_id = 32")).scalar() > 0
            assert tasks_flow._delete_task_cascade(conn, 32) is True
            assert conn.execute(text("SELECT COUNT(*) FROM sup_task_notices WHERE task_id = 32")).scalar() == 0
