"""智慧督办 2.0 终审收官契约与状态机回归测试套件（无需 Docker，纯 SQLite 内存库与前端静态契约核验）。

覆盖验证：
1. 2.1 四档销项打分第 2+ 轮前轮达标支线锁分保护（绝不被 default_score 或错误传参覆盖/连坐退回）；
2. sup_step_act 在 completion 阶段将评定等次持久化写入 sup_steps.score；
3. 免抢锁周月报允许本部门管理员（dept_roles.role='admin'）与部门负责人提交，非授权人严格 403；
4. Excel 重导或编辑部门时 COALESCE 保留 1.2 第 1 步指派的任务监管主任（supervisor_head），显式清空时置空；
5. 无下达/牵头领导的多部门任务（如领导指示批示任务），单支线率先填报「已完成」时绝不跳过本线部门负责人审批；
6. 2.3 督办考核佐证文件单写去重（sup_assessments.file_data 为 NULL，二进制仅存 sup_attachments 且正常流式读取）；
7. 1.2 第 2 步承接方案拟定前置门禁（未指派执行人时 409 拒绝，绝不将专责误写为 executor）。
"""
import asyncio
import base64
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://dsh.500234.cn")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app import mreports, reports, tasks_flow  # noqa: E402


class _FakeReq:
    def __init__(self, *, json_body=None, query_params=None, headers=None, cookies=None):
        self._json = json_body
        self.query_params = query_params or {}
        self.headers = headers or {}
        self.cookies = cookies or {}

    async def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


def _make_full_sqlite_engine():
    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY, name TEXT, enabled BOOLEAN
            )
        """))
        conn.execute(text("INSERT INTO departments VALUES (10, '技术发展部', 1), (20, '通信建设运维中心', 1)"))
        conn.execute(text("""
            CREATE TABLE dept_roles (
                dept_id INTEGER, role TEXT, username TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_categories (
                id INTEGER PRIMARY KEY, name TEXT, code TEXT, enabled BOOLEAN,
                sort_no INTEGER, in_cockpit_chart BOOLEAN, config TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, seq INTEGER, seq_no INTEGER,
                code TEXT, assign_date TEXT, title TEXT,
                l1_name TEXT, l2_name TEXT, l3_name TEXT, classify TEXT, extra TEXT,
                dept_id INTEGER, dept_admin TEXT, dept_head TEXT, lead_leader TEXT,
                issue_leader TEXT, issue_leaders TEXT, lead_eq_issue BOOLEAN,
                principal TEXT, executor TEXT, accept_criteria TEXT, feedback_freq TEXT,
                deadline TEXT, progress TEXT, progress_pct REAL, coop_progress_pct REAL,
                overdue_resp_depts TEXT, coop_lag_depts TEXT,
                status TEXT, stage TEXT, score TEXT, included BOOLEAN, remark TEXT,
                created_by TEXT, created_at TEXT, activated_at TEXT, archived_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                kind TEXT, dept_admin TEXT, supervisor_head TEXT, dept_head TEXT,
                lead_leader TEXT, lead_leaders TEXT, executor TEXT,
                standard TEXT, accept_criteria TEXT, deadline TEXT, freq TEXT, feedback_freq TEXT,
                status TEXT, line_status TEXT, progress_pct REAL, progress_note TEXT,
                report_status TEXT, score TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                period_kind TEXT, period_start TEXT, period_end TEXT, status TEXT,
                late BOOLEAN, report_status TEXT, progress_note TEXT, progress_pct REAL,
                delay_note TEXT, submitted_by TEXT, submitted_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, stage TEXT,
                report_id INTEGER, dept_id INTEGER, step_group TEXT, round INTEGER,
                step_no INTEGER, role TEXT, approver TEXT, kind TEXT, status TEXT,
                score TEXT, comment TEXT, acted_at TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT,
                role TEXT, text TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, task_code TEXT,
                entity_type TEXT, entity_id INTEGER, file_name TEXT, mime_type TEXT,
                file_size INTEGER, file_data TEXT, uploaded_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER,
                note TEXT, file_name TEXT, file_data TEXT,
                status TEXT, created_by TEXT, created_at TEXT, decided_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, template_id INTEGER
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER,
                status TEXT, urged_at TEXT, submitted_by TEXT, submitted_at TEXT,
                sections TEXT, tables TEXT
            )
        """))
        conn.execute(
            text("INSERT INTO sup_categories VALUES (1, '周月会部署任务', 'ZYH', 1, 1, 1, :cfg)"),
            {"cfg": json.dumps({
                "fields": {
                    "standard": True, "progress_pct": True,
                    "dept_head": True, "lead_leader": True, "issue_leader": True,
                },
                "in_cockpit_chart": True,
                "default_freq": "weekly",
            })},
        )
        conn.execute(
            text("INSERT INTO sup_categories VALUES (5, '领导指示批示任务', 'LDPS', 1, 5, 1, :cfg)"),
            {"cfg": json.dumps({
                "fields": {
                    "standard": False, "progress_pct": False,
                    "dept_head": True, "lead_leader": False, "issue_leader": False,
                },
                "in_cockpit_chart": True,
                "default_freq": "weekly",
            })},
        )
    return eng


def test_four_tier_round2_locks_qualified_branch_and_persists_step_score():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, issue_leaders, included)
            VALUES (100, 1, 1, 1, 'GLOCKROUND02', '主干光缆覆冰监测联调', 'active', '推进中', '["heyingchun"]', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, line_status, progress_pct, score)
            VALUES
              (100, 10, 'resp', 'lidehui', 'liwenxin', 'line_completed', 100, NULL),
              (100, 20, 'coop', 'liyou', 'zhouhang', 'line_completed', 100, NULL)
        """))
        conn.execute(text("""
            INSERT INTO sup_steps (id, task_id, stage, step_group, round, step_no, role, approver, kind, status)
            VALUES (501, 100, 'completion', 'summary', 1, 1, 'issue_leader', 'heyingchun', 'approve', 'active')
        """))

    # 第 1 轮：主办(10)评「优秀」，配合(20)评「未完成」单独退回
    req_r1 = _FakeReq(json_body={
        "action": "approve",
        "score": "优秀",
        "branch_scores": {"10": "优秀", "20": "未完成"},
        "comment": "通信中心告警北向未闭环，退回配合支线重整",
    })
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_browser", return_value=("heyingchun", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=False):
        out1 = asyncio.run(tasks_flow.sup_step_act(501, req_r1))
    assert out1["ok"] is True

    with eng.begin() as conn:
        st1 = conn.execute(text("SELECT status, score FROM sup_steps WHERE id = 501")).mappings().first()
        assert st1["status"] == "approved"
        assert st1["score"] == "优秀", "sup_step_act 必须将评定等次持久化到 sup_steps.score"

        b10 = conn.execute(text("SELECT line_status, score FROM sup_task_depts WHERE task_id = 100 AND dept_id = 10")).mappings().first()
        b20 = conn.execute(text("SELECT line_status, score FROM sup_task_depts WHERE task_id = 100 AND dept_id = 20")).mappings().first()
        tk = conn.execute(text("SELECT stage, status, score FROM sup_tasks WHERE id = 100")).mappings().first()
        assert b10["line_status"] == "line_completed" and b10["score"] == "优秀"
        assert b20["line_status"] == "active" and b20["score"] == "未完成"
        assert tk["stage"] == "active" and tk["score"] == "未完成"

        # 模拟配合支线(20)完成二次整改并重新到达 line_completed，进入第 2 轮汇总打分
        conn.execute(text("UPDATE sup_task_depts SET line_status = 'line_completed' WHERE task_id = 100 AND dept_id = 20"))
        conn.execute(text("""
            INSERT INTO sup_steps (id, task_id, stage, step_group, round, step_no, role, approver, kind, status)
            VALUES (502, 100, 'completion', 'summary', 2, 1, 'issue_leader', 'heyingchun', 'approve', 'active')
        """))

    # 第 2 轮：即便前端/调用方只传配合支线「良好」且 default_score='合格'（甚至误给 10 传 '未完成'），前轮已达标的 10 号支线仍锁定「优秀」！
    req_r2 = _FakeReq(json_body={
        "action": "approve",
        "score": "合格",
        "branch_scores": {"10": "未完成", "20": "良好"},
    })
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_browser", return_value=("heyingchun", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=False):
        out2 = asyncio.run(tasks_flow.sup_step_act(502, req_r2))
    assert out2["ok"] is True

    with eng.connect() as conn:
        b10_r2 = conn.execute(text("SELECT line_status, score FROM sup_task_depts WHERE task_id = 100 AND dept_id = 10")).mappings().first()
        b20_r2 = conn.execute(text("SELECT line_status, score FROM sup_task_depts WHERE task_id = 100 AND dept_id = 20")).mappings().first()
        tk_r2 = conn.execute(text("SELECT stage, status, score, archived_at FROM sup_tasks WHERE id = 100")).mappings().first()
        assert b10_r2["score"] == "优秀", "前轮已达标支线的评分必须严格锁定，绝不被二轮覆盖"
        assert b20_r2["score"] == "良好"
        assert b10_r2["line_status"] == "archived" and b20_r2["line_status"] == "archived"
        assert tk_r2["stage"] == "archived" and tk_r2["status"] == "已完成" and tk_r2["score"] == "优秀"
        assert tk_r2["archived_at"]


def test_dept_admin_can_submit_mreport_while_outsider_gets_403():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO sup_mreport_issues (id, month) VALUES (1, '2026-11')"))
        conn.execute(text("INSERT INTO sup_mreports (id, issue_id, dept_id, status) VALUES (11, 1, 10, 'editing')"))
        conn.execute(text("INSERT INTO dept_roles (dept_id, role, username) VALUES (10, 'admin', 'dept_admin_only')"))

    req = _FakeReq(json_body={"action": "submit"})
    # 非本部门负责人/管理员且非专责 -> 403
    with patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_browser", return_value=("liwenxin", None)), \
         patch.object(mreports, "_is_inspector", return_value=False), \
         patch.object(mreports, "_is_sup_admin", return_value=False), \
         patch.object(mreports, "_is_admin", return_value=False):
        denied = asyncio.run(mreports.sup_mreport_submit(11, req))
    assert getattr(denied, "status_code", None) == 403

    # 本部门管理员（role='admin'）-> 200 正常提交
    with patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_browser", return_value=("dept_admin_only", None)), \
         patch.object(mreports, "_is_inspector", return_value=False), \
         patch.object(mreports, "_is_sup_admin", return_value=False), \
         patch.object(mreports, "_is_admin", return_value=False):
        ok_res = asyncio.run(mreports.sup_mreport_submit(11, req))
    assert ok_res == {"ok": True}
    with eng.connect() as conn:
        mr = conn.execute(text("SELECT status, submitted_by FROM sup_mreports WHERE id = 11")).mappings().first()
        assert mr["status"] == "submitted"
        assert mr["submitted_by"] == "dept_admin_only"


def test_coalesce_preserves_supervisor_head_on_reimport_and_clears_when_explicit():
    eng = _make_full_sqlite_engine()
    depts_by_id = {
        10: {"id": 10, "name": "技术发展部", "enabled": True, "admin": "lidehui", "head": "lidehui", "leader": "hechuang"},
    }
    with eng.begin() as conn:
        cat = tasks_flow.get_category_row(conn, 1)
        rec, err = tasks_flow.create_or_update_task_record(
            conn,
            actor="yikedeng",
            cat=cat,
            depts_by_id=depts_by_id,
            principal_user="heyingchun",
            payload={"title": "跨部门监管测试", "dept_ids": [10], "issue_leaders": ["heyingchun"]},
        )
        assert err is None
        tid, code = rec["id"], rec["code"]
        # 模拟 1.2 第 1 步指派了任务监管主任 shenzhenghua
        conn.execute(
            text("UPDATE sup_task_depts SET executor = 'liwenxin', supervisor_head = 'shenzhenghua', line_status = 'pending_plan' WHERE task_id = :t"),
            {"t": tid},
        )
        # 场景 A：Excel 幂等重导仅传 dept_ids（未带 supervisor_head）-> 必须保留 shenzhenghua
        rec2, err2 = tasks_flow.create_or_update_task_record(
            conn,
            actor="yikedeng",
            cat=cat,
            depts_by_id=depts_by_id,
            principal_user="heyingchun",
            payload={"title": "跨部门监管测试（重导更新标题）", "dept_ids": [10], "issue_leaders": ["heyingchun"]},
            existing_code=code,
        )
        assert err2 is None and rec2["updated"] is True
        sh_after_reimport = conn.execute(
            text("SELECT supervisor_head FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
            {"t": tid},
        ).scalar()
        assert sh_after_reimport == "shenzhenghua", "未传 supervisor_head 时必须通过 COALESCE 保留原监管主任"

        # 场景 B：专责直改显式传 supervisor_head="" 清空 -> 置为 NULL
        task_row = conn.execute(text("SELECT * FROM sup_tasks WHERE id = :t"), {"t": tid}).mappings().first()
        resp_specs, _ = tasks_flow._normalize_branch_specs(
            [{"dept_id": 10, "supervisor_head": ""}], [10], depts_by_id, "weekly"
        )
        tasks_flow._sync_task_branches_on_edit(conn, task_row, resp_specs, [], "")
        sh_after_clear = conn.execute(
            text("SELECT supervisor_head FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
            {"t": tid},
        ).scalar()
        assert sh_after_clear is None


def test_multidept_no_leader_task_does_not_skip_dept_head_before_other_branches_done():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, included)
            VALUES (200, 5, 1, 1, 'GLDPSMULTI01', '寒潮机房消防联合抽查', 'active', '推进中', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (id, task_id, dept_id, kind, dept_head, executor, line_status)
            VALUES
              (201, 200, 10, 'resp', 'chenyu', 'wangrui', 'active'),
              (202, 200, 20, 'coop', 'liyou', 'zhouhang', 'active')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, late)
            VALUES (301, 200, 10, 'weekly', '2026-11-23', '2026-11-29', 'open', 0)
        """))
        task_row = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 200")).mappings().first()
        line_row = conn.execute(text("SELECT * FROM sup_task_depts WHERE id = 201")).mappings().first()
        rep_row = conn.execute(text("SELECT * FROM sup_reports WHERE id = 301")).mappings().first()

        new_status, actionable, _ = reports._submit_single_report(
            conn,
            actor="wangrui",
            task_row=task_row,
            line_row=line_row,
            report_row=rep_row,
            status="已完成",
            note="已完成安监抽查",
            pct=None,
            delay="",
        )
        steps = conn.execute(
            text("SELECT role, approver, status FROM sup_steps WHERE report_id = 301")
        ).mappings().all()

    assert new_status == "flow"
    assert actionable == 1
    assert [(s["role"], s["approver"], s["status"]) for s in steps] == [
        ("dept_head", "chenyu", "active")
    ]


def test_assessment_single_write_attachment_and_plan_executor_guard():
    eng = _make_full_sqlite_engine()
    raw_pdf = b"%PDF-1.4 supervision-assessment-evidence"
    b64_pdf = base64.b64encode(raw_pdf).decode("ascii")
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, issue_leaders, included)
            VALUES (300, 1, 1, 1, 'GASSESSDEDUP', '考核去重与承接门禁验证', 'pending_accept', '待承接', '["heyingchun"]', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, line_status)
            VALUES (300, 10, 'resp', 'lidehui', NULL, 'pending_assign')
        """))

    # 1) 未完成第 1 步指派执行人时，即使专责调用 sup_branch_plan 也必须 409 拒绝且不污染 executor
    plan_req = _FakeReq(json_body={
        "dept_id": 10,
        "standard": "100%达标",
        "deadline": "2026-12-20",
        "freq": "weekly",
    })
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_browser", return_value=("yikedeng", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=True):
        plan_res = asyncio.run(tasks_flow.sup_branch_plan(300, 10, plan_req))
    assert getattr(plan_res, "status_code", None) == 409

    # 2) 2.3 督办考核单写去重：sup_assessments.file_data 置 NULL，二进制仅存 sup_attachments
    assess_req = _FakeReq(json_body={
        "note": "未按期报送整改闭环佐证",
        "attachments": [{
            "file_name": "考核通报依据.pdf",
            "mime_type": "application/pdf",
            "file_data": b64_pdf,
        }],
    })
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
        created = asyncio.run(tasks_flow.sup_assess_create(300, assess_req))
    assert getattr(created, "status_code", None) == 201
    aid = json.loads(created.body.decode("utf-8"))["id"]

    with eng.connect() as conn:
        arow = conn.execute(text("SELECT file_name, file_data FROM sup_assessments WHERE id = :i"), {"i": aid}).mappings().first()
        att_cnt = conn.execute(text("SELECT COUNT(*) FROM sup_attachments WHERE entity_type = 'assessment' AND entity_id = :i"), {"i": aid}).scalar()
        assert arow["file_name"] == "考核通报依据.pdf"
        assert arow["file_data"] is None, "禁止在 sup_assessments.file_data 重复存储第二份 Base64"
        assert att_cnt == 1

    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)), \
         patch.object(tasks_flow, "_inspectors", return_value={"yikedeng"}), \
         patch.object(tasks_flow, "_my_dept_roles", return_value=set()):
        served = tasks_flow.sup_assessment_file(aid, _FakeReq())
    assert served.status_code == 200
    assert served.body == raw_pdf
