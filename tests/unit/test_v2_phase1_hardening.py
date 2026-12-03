"""智慧督办 2.0 精选一期（Curated Phase-1）安全隔离、状态机并发与数据口径回归测试（纯 SQLite 内存库）。

覆盖验证：
1. A4 + A10：跨单位组织硬隔离——锚定 scope_org_id='o1' 时，外部单位账号 chengxiao 访问 /api/org、
   /api/directory、/api/users/{u}/org、/api/supervision/tasks 均严格返回 403，访问根页 GET /
   返回 403 中文提示卡片；普通范围内账号 lidehui 查询 /api/directory 自动脱敏工号并裁剪外部组织；
2. A3：附件与督办考核依据文件防存储型 XSS——.html / .svg 强制 nosniff + CSP sandbox +
   attachment 下载头 + text/plain，而 .pdf / .png 保持安全 inline 预览；
3. B1 + B2：四档销项打分——第 2+ 轮整单退回（reject_dept_ids 为空）严格保留前轮已锁定「优秀」支线、
   仅退回未锁定支线；未给解锁支线显式传评定等次时返回 400（零静默默认「合格」）；
4. B3 + B4：原子 CAS 防并发双点——已处理步骤再次提交返回 409「该步骤已处理，请刷新」，已确认导入批次
   再次确认或调用 AI 抽取返回 409；
5. D1 + B6 + B12 + B13：in_cockpit_chart=False 自定义类别不计入驾驶舱环图且保持 kpi.total == 环图之和；
   支线结项自动作废(voided)在途周期单且不计入驾驶舱本周应办；月报列表主协办项数与详情双表 100% 同源一致
   且重新打开绝不覆盖用户已保存的单元格修改。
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

from app import ai_assist, auth_org, cockpit, mreports, tasks_flow  # noqa: E402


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


def _make_phase1_engine():
    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE sup_settings (
                key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE platform_roles (
                role TEXT, username TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY, name TEXT, enabled BOOLEAN,
                company_id TEXT, company_name TEXT, isc_org_id TEXT,
                isc_org_path TEXT, parent_id INTEGER, sort_no INTEGER
            )
        """))
        conn.execute(text("""
            INSERT INTO departments (id, name, enabled, company_id, company_name, isc_org_id, sort_no)
            VALUES
              (10, '技术发展部', 1, 'o1', '信息通信分公司', 'o10', 1),
              (20, '通信建设运维中心', 1, 'o1', '信息通信分公司', 'o20', 2)
        """))
        conn.execute(text("""
            CREATE TABLE user_departments (
                username TEXT PRIMARY KEY, dept_id INTEGER
            )
        """))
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
            CREATE TABLE sup_l1_l2_dict (
                id INTEGER PRIMARY KEY AUTOINCREMENT, l1_name TEXT, l2_name TEXT,
                sort_no INTEGER, created_by TEXT, updated_at TEXT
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
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT, code_a TEXT, code_b TEXT,
                created_by TEXT, created_at TEXT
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
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER, task_id INTEGER,
                has_issue BOOLEAN, reason TEXT, raw TEXT, checked_at TEXT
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
            CREATE TABLE sup_directive_targets (
                directive_id INTEGER, username TEXT, target_role TEXT, acked_at TEXT,
                PRIMARY KEY (directive_id, username)
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                applicant TEXT, new_standard TEXT, new_deadline TEXT, new_freq TEXT,
                reason TEXT, status TEXT, created_at TEXT, decided_at TEXT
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
            CREATE TABLE sup_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER,
                filename TEXT, raw_text TEXT, candidates TEXT, status TEXT,
                created_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, config TEXT,
                enabled BOOLEAN DEFAULT 1, created_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, template_id INTEGER,
                created_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER,
                status TEXT, urged_at TEXT, submitted_by TEXT, submitted_at TEXT,
                sections TEXT, tables TEXT, created_at TEXT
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
            text("INSERT INTO sup_categories VALUES (6, '迎峰度冬保供专项任务', 'YFDD', 1, 6, 0, :cfg)"),
            {"cfg": json.dumps({
                "fields": {
                    "standard": True, "progress_pct": True,
                    "dept_head": True, "lead_leader": True, "issue_leader": True,
                },
                "in_cockpit_chart": False,
                "default_freq": "weekly",
                "custom_fields": [{"key": "cf1", "label": "保供风险等级", "type": "select"}],
            })},
        )
    return eng


def test_a4_a10_cross_unit_org_isolation_blocks_chengxiao():
    eng = _make_phase1_engine()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO sup_settings (key, value) VALUES ('scope_org_id', 'o1'), ('scope_org_name', '信息通信分公司')"))
        conn.execute(text("INSERT INTO user_departments (username, dept_id) VALUES ('lidehui', 10)"))
        conn.execute(text("INSERT INTO dept_roles (dept_id, role, username) VALUES (10, 'head', 'lidehui')"))

    fake_pdir = {
        "companies": [{"id": "c1", "name": "国网重庆市电力公司"}],
        "orgs": [
            {"bizorg_id": "o1", "parent_bizorg_id": "", "bizorg_name": "信息通信分公司", "path": "信息通信分公司"},
            {"bizorg_id": "o10", "parent_bizorg_id": "o1", "bizorg_name": "技术发展部", "path": "信息通信分公司/技术发展部"},
            {"bizorg_id": "o99", "parent_bizorg_id": "", "bizorg_name": "外部营销中心", "path": "外部营销中心"},
        ],
        "users": [
            {"username": "lidehui", "real_name": "李德辉", "bizorg_id": "o10", "bizorg_ids": ["o10"], "employ_no": "EMP001", "enabled": True},
            {"username": "chengxiao", "real_name": "程晓", "bizorg_id": "o99", "bizorg_ids": ["o99"], "employ_no": "EMP999", "enabled": True},
            {"username": "dengjunlin", "real_name": "邓钧霖", "bizorg_id": "o10", "bizorg_ids": ["o10"], "employ_no": "EMP000", "enabled": True},
        ],
    }
    fake_users_dir = {"lidehui": True, "chengxiao": True, "dengjunlin": True}

    with patch.object(auth_org, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(auth_org, "_platform_directory", return_value=fake_pdir), \
         patch.object(auth_org, "_users_directory", return_value=fake_users_dir), \
         patch.object(auth_org, "_is_admin", side_effect=lambda u: u == "dengjunlin"):

        # 1) 外部单位账号 chengxiao 访问全部接口均 403，根页返回 403 中文 HTML 卡片
        with patch.object(auth_org, "_identify", return_value=("chengxiao", "browser")):
            r_org = auth_org.org_overview(_FakeReq())
            r_dir = auth_org.user_directory(_FakeReq())
            r_uorg = auth_org.user_org("chengxiao", _FakeReq())
            r_tasks = tasks_flow.sup_tasks(_FakeReq())
            r_root = auth_org.root_page(_FakeReq())

        assert r_org.status_code == 403 and "不在督办业务接入组织范围内" in json.loads(r_org.body)["error"]
        assert r_dir.status_code == 403
        assert r_uorg.status_code == 403
        assert r_tasks.status_code == 403
        assert r_root.status_code == 403
        assert "当前账号不在督办业务接入组织范围内" in r_root.body.decode("utf-8")

        # 2) 范围内非管理员 lidehui 可正常访问，但 /api/directory 自动剔除外部人员/组织且脱敏 employ_no
        with patch.object(auth_org, "_identify", return_value=("lidehui", "browser")):
            ok_root = auth_org.root_page(_FakeReq())
            ok_dir = auth_org.user_directory(_FakeReq())

        assert ok_root.status_code == 200
        assert "智慧督办服务运行正常" in ok_root.body.decode("utf-8")
        usernames = [u["username"] for u in ok_dir["users"]]
        assert "chengxiao" not in usernames
        assert "lidehui" in usernames
        assert all("employ_no" not in u for u in ok_dir["users"])
        assert all(o["bizorg_id"] != "o99" for o in ok_dir["orgs"])


def test_a3_attachment_and_assessment_xss_headers_force_download_on_html_svg():
    eng = _make_phase1_engine()
    html_bytes = b"<script>alert('xss')</script>"
    svg_bytes = b"<svg onload='alert(1)'></svg>"
    pdf_bytes = b"%PDF-1.4 safe-document"
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO platform_roles (role, username) VALUES ('inspector', 'yikedeng')"))
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, included)
            VALUES (1, 1, 1, 1, 'GATTXSS00001', '附件安全响应头核验', 'active', '推进中', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_attachments (id, task_id, task_code, entity_type, entity_id, file_name, mime_type, file_size, file_data, uploaded_by)
            VALUES
              (11, 1, 'GATTXSS00001', 'report', 1, 'evil.html', 'text/html', :s1, :d1, 'liwenxin'),
              (12, 1, 'GATTXSS00001', 'assessment', 9, 'vector.svg', 'image/svg+xml', :s2, :d2, 'yikedeng'),
              (13, 1, 'GATTXSS00001', 'report', 1, 'evidence.pdf', 'application/pdf', :s3, :d3, 'liwenxin')
        """), {
            "s1": len(html_bytes), "d1": base64.b64encode(html_bytes).decode("ascii"),
            "s2": len(svg_bytes), "d2": base64.b64encode(svg_bytes).decode("ascii"),
            "s3": len(pdf_bytes), "d3": base64.b64encode(pdf_bytes).decode("ascii"),
        })
        conn.execute(text("""
            INSERT INTO sup_assessments (id, task_id, note, file_name, file_data, status, created_by)
            VALUES (9, 1, '考核说明', 'vector.svg', NULL, 'flow', 'yikedeng')
        """))

    with patch.object(auth_org, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)), \
         patch.object(tasks_flow, "_has_global_task_view", return_value=True):
        res_html = tasks_flow.sup_attachment_serve(11, _FakeReq())
        res_svg = tasks_flow.sup_assessment_file(9, _FakeReq())
        res_pdf = tasks_flow.sup_attachment_serve(13, _FakeReq())

    for dangerous_res in (res_html, res_svg):
        assert dangerous_res.status_code == 200
        assert dangerous_res.headers.get("x-content-type-options") == "nosniff"
        assert "sandbox" in (dangerous_res.headers.get("content-security-policy") or "")
        assert (dangerous_res.headers.get("content-disposition") or "").startswith("attachment;")
        assert (dangerous_res.headers.get("content-type") or "").startswith("text/plain")

    assert res_pdf.status_code == 200
    assert res_pdf.headers.get("x-content-type-options") == "nosniff"
    assert "sandbox" in (res_pdf.headers.get("content-security-policy") or "")
    assert (res_pdf.headers.get("content-disposition") or "").startswith("inline;")
    assert (res_pdf.headers.get("content-type") or "").startswith("application/pdf")


def test_b1_b2_b4_completion_reject_locks_qualified_missing_score_400_and_cas_409():
    eng = _make_phase1_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, issue_leaders, included)
            VALUES (50, 1, 1, 1, 'GCASLOCK0050', '二审退回锁分与原子CAS测试', 'active', '推进中', '["heyingchun"]', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, line_status, progress_pct, score)
            VALUES
              (50, 10, 'resp', 'lidehui', 'liwenxin', 'line_completed', 100, '优秀'),
              (50, 20, 'coop', 'liyou', 'zhouhang', 'line_completed', 100, '未完成')
        """))
        conn.execute(text("""
            INSERT INTO sup_steps (id, task_id, stage, step_group, round, step_no, role, approver, kind, status)
            VALUES (701, 50, 'completion', 'summary', 2, 1, 'issue_leader', 'heyingchun', 'approve', 'active')
        """))

    # 1) B2：approve 时若解锁支线(20)未传评定等次 -> 必须 400 拒绝（绝不静默默认合格）
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_browser", return_value=("heyingchun", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=False):
        bad_approve = asyncio.run(tasks_flow.sup_step_act(701, _FakeReq(json_body={
            "action": "approve",
            "branch_scores": {},
        })))
    assert getattr(bad_approve, "status_code", None) == 400

    # 2) B1：completion reject（未传 reject_dept_ids）仅退回解锁支线(20)，前轮已评「优秀」的主办(10)严格锁定保持 line_completed
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_browser", return_value=("heyingchun", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=False):
        rej_out = asyncio.run(tasks_flow.sup_step_act(701, _FakeReq(json_body={
            "action": "reject",
            "comment": "配合支线佐证仍不全，退回重整",
        })))
    assert rej_out["ok"] is True

    with eng.connect() as conn:
        b10 = conn.execute(text("SELECT line_status, score FROM sup_task_depts WHERE task_id = 50 AND dept_id = 10")).mappings().first()
        b20 = conn.execute(text("SELECT line_status, score FROM sup_task_depts WHERE task_id = 50 AND dept_id = 20")).mappings().first()
        assert b10["line_status"] == "line_completed" and b10["score"] == "优秀"
        assert b20["line_status"] == "active" and b20["score"] is None

    # 3) B4：同一 step 701 再次点击提交 -> 原子 CAS 返回 409「该步骤已处理，请刷新」
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_browser", return_value=("heyingchun", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=False):
        dup_out = asyncio.run(tasks_flow.sup_step_act(701, _FakeReq(json_body={
            "action": "reject",
            "comment": "重复点击",
        })))
    assert getattr(dup_out, "status_code", None) == 409
    assert "该步骤已处理" in json.loads(dup_out.body)["error"]


def test_b3_import_confirmed_blocks_ai_reextract():
    eng = _make_phase1_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_imports (id, category_id, filename, raw_text, candidates, status, created_by)
            VALUES (88, 1, '纪要.docx', '正文内容', '[]', 'confirmed', 'yikedeng')
        """))

    with patch.object(ai_assist, "engine", eng), \
         patch.object(ai_assist, "_require_inspector", return_value=("yikedeng", None)):
        res = asyncio.run(ai_assist.sup_import_ai_extract(88, _FakeReq(json_body={})))
    assert getattr(res, "status_code", None) == 409


def test_d1_b6_b12_b13_cockpit_chart_exclusion_voided_reports_and_mreport_consistency():
    eng = _make_phase1_engine()
    today_s = tasks_flow.today_cn().isoformat()
    with eng.begin() as conn:
        # 任务 A：标准类别 1 (in_cockpit_chart=True)
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, included, created_at)
            VALUES (1, 1, 1, 1, 'GCOCKPIT0001', '标准类别入环图任务', 'active', '推进中', 1, :now)
        """), {"now": today_s})
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, line_status, progress_pct, progress_note)
            VALUES (1, 10, 'resp', 'lidehui', 'liwenxin', 'active', 60, '原始进展60%')
        """))
        # 任务 B：自定义类别 6 (in_cockpit_chart=False, included=True) + 已结项支线残留 open 周期单测试 voided
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, included, created_at)
            VALUES (2, 6, 1, 1, 'GCOCKPIT0002', '迎峰度冬不入环图专项任务', 'active', '推进中', 1, :now)
        """), {"now": today_s})
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, line_status, progress_pct, progress_note)
            VALUES
              (2, 10, 'resp', 'lidehui', 'liwenxin', 'active', 50, '技发部主办在办'),
              (2, 20, 'coop', 'liyou', 'zhouhang', 'active', 90, '通信中心配合冲刺')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, late)
            VALUES (901, 2, 20, 'weekly', :now, :now, 'open', 0)
        """), {"now": today_s})

        # B6：支线 20 审结进入 line_completed 时自动作废在途 open 周期单
        tasks_flow._void_open_reports(conn, 2, 20)
        conn.execute(text("UPDATE sup_task_depts SET line_status = 'line_completed' WHERE task_id = 2 AND dept_id = 20"))

    # 1) D1 + B6：驾驶舱严格排除 in_cockpit_chart=False 类别，确保环形图扇区之和恒等于纳入图表事项数，且排除 voided 周期单
    with patch.object(auth_org, "engine", eng), \
         patch.object(auth_org, "_platform_directory", return_value={"orgs": [], "users": []}), \
         patch.object(auth_org, "_is_admin", return_value=False), \
         patch.object(cockpit, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_is_admin", return_value=False), \
         patch.object(cockpit, "_require_user", return_value=("heyingchun", None)), \
         patch.object(cockpit, "_is_principal", return_value=True), \
         patch.object(cockpit, "_is_admin", return_value=False), \
         patch.object(cockpit, "_is_sup_admin", return_value=False):
        ck_data = cockpit.sup_cockpit_dataset(_FakeReq())

    chart_cat_ids = {c["id"] for c in ck_data["categories"] if c.get("enabled", True) and c.get("in_cockpit_chart", True)}
    donut_tasks = [t for t in ck_data["tasks"] if t["category_id"] in chart_cat_ids]
    visible_tasks = [t for t in ck_data["tasks"] if t["in_cockpit_chart"]]
    assert len(visible_tasks) == 1
    assert len(donut_tasks) == len(visible_tasks) == 1, "驾驶舱环形图类别事项之和必须恒等于 in_cockpit_chart 事项总数"
    assert 6 not in chart_cat_ids
    assert all(r["report_id"] != 901 for r in ck_data["weekly_due_reports"])

    # 2) B12 + B13：月报默认列名为「分类」，GET /mreports 自动幂等就绪，列表主协办项数与详情双表行数 100% 一致，且重新打开保留用户已存修改
    cur_month = today_s[:7]
    with patch.object(auth_org, "engine", eng), \
         patch.object(auth_org, "_platform_directory", return_value={"orgs": [], "users": []}), \
         patch.object(auth_org, "_is_admin", return_value=False), \
         patch.object(mreports, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(mreports, "_require_user", return_value=("lidehui", None)), \
         patch.object(mreports, "_require_browser", return_value=("lidehui", None)), \
         patch.object(mreports, "_identify", return_value=("lidehui", "browser")), \
         patch.object(mreports, "_is_inspector", return_value=True), \
         patch.object(mreports, "_is_sup_admin", return_value=False), \
         patch.object(mreports, "_is_admin", return_value=False), \
         patch.object(mreports, "_is_principal", return_value=False), \
         patch.object(mreports, "_user_member_depts", return_value={10}):
        listed = mreports.sup_mreports_list(_FakeReq(query_params={"month": cur_month}))
        mr10 = next(x for x in listed["items"] if x["dept_id"] == 10)
        det1 = mreports.sup_mreport_detail(mr10["id"], _FakeReq())
        assert det1["tables"][0]["layout"] == "official_5col"
        assert "任务编号" not in det1["tables"][0]["columns"]
        assert "工作进展" in det1["tables"][0]["columns"]
        assert mr10["resp_count"] == len(det1["tables"][0]["rows"]) == 2
        assert mr10["coop_count"] == len(det1["tables"][1]["rows"]) == 0

        # 用户在线修改第 1 行「工作进展」并保存，随后再次 GET 详情不得被台账原值覆盖
        edited_tables = json.loads(json.dumps(det1["tables"]))
        edited_tables[0]["rows"][0]["col5"] = "【人工精修月报定稿】已完成全量指标联调闭环"
        edited_tables[0]["rows"][0]["工作进展"] = "【人工精修月报定稿】已完成全量指标联调闭环"
        save_res = asyncio.run(mreports.sup_mreport_save(mr10["id"], _FakeReq(json_body={
            "sections": det1["sections"],
            "tables": edited_tables,
        })))
        assert save_res["ok"] is True

        det2 = mreports.sup_mreport_detail(mr10["id"], _FakeReq())
        saved_row = next(r for r in det2["tables"][0]["rows"] if r["_code"] == edited_tables[0]["rows"][0]["_code"])
        assert saved_row["工作进展"] == "【人工精修月报定稿】已完成全量指标联调闭环"
        assert saved_row["col5"] == "【人工精修月报定稿】已完成全量指标联调闭环"


def test_write_origin_csrf_guard_and_filename_path_traversal_sanitization():
    from app.doc_extract import sanitize_filename

    # 1) 文件名路径穿越、Windows 反斜杠、尾部点号绕过与控制字符注入清洗
    assert sanitize_filename("../../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\fakepath\\..\\..\\secret_plan.docx") == "secret_plan.docx"
    assert sanitize_filename("evil.html.\r\nX-Injected: 1") == "evil.html.X-Injected_ 1"
    assert sanitize_filename("..\\..\\payload.html.") == "payload.html"
    assert sanitize_filename("..") == "attachment"
    assert sanitize_filename("   /   ", "fallback.txt") == "fallback.txt"

    # 尾部带点号的危险扩展名清洗后仍强制触发 attachment + text/plain + nosniff
    resp_dot_html = tasks_flow._build_safe_file_response(
        b"<script>alert(1)</script>", "..\\..\\payload.html.", "application/octet-stream"
    )
    cd_hdr = resp_dot_html.headers.get("content-disposition") or ""
    assert cd_hdr.startswith("attachment;")
    assert "payload.html" in cd_hdr and ".." not in cd_hdr
    assert (resp_dot_html.headers.get("content-type") or "").startswith("text/plain")
    assert resp_dot_html.headers.get("x-content-type-options") == "nosniff"

    # _save_attachments 落库前剥离路径穿越前缀
    eng = _make_phase1_engine()
    with eng.begin() as conn:
        saved = tasks_flow._save_attachments(
            conn,
            task_id=1,
            task_code="GSAFEATT0001",
            entity_type="change",
            entity_id=1,
            attachments=[
                {
                    "file_name": "../../etc/延期说明函.docx",
                    "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "file_data": base64.b64encode(b"docx-bytes").decode("ascii"),
                }
            ],
            uploaded_by="liwenxin",
        )
        db_fn = conn.execute(text("SELECT file_name FROM sup_attachments WHERE id = :i"), {"i": saved[0]["id"]}).scalar()
    assert saved[0]["file_name"] == "延期说明函.docx"
    assert db_fn == "延期说明函.docx"

    # 2) 全部写接口同源校验（拦截跨站 Origin/Referer 与 null Origin，拒绝实例通道，拦截跨组织 chengxiao）
    with patch.object(auth_org, "_identify", return_value=("yikedeng", "instance")):
        _, inst_err = auth_org._require_browser(_FakeReq())
        assert inst_err is not None and inst_err.status_code == 403

    with patch.object(auth_org, "_identify", return_value=("yikedeng", "browser")), \
         patch.object(auth_org, "_is_in_supervision_scope", return_value=True), \
         patch.object(auth_org, "PUBLIC_ORIGIN", "https://dsh.500234.cn"):
        _, evil_origin_err = auth_org._require_browser(
            _FakeReq(headers={"origin": "https://evil.example.com"})
        )
        assert evil_origin_err is not None and evil_origin_err.status_code == 403

        _, null_origin_err = auth_org._require_browser(
            _FakeReq(headers={"origin": "null"})
        )
        assert null_origin_err is not None and null_origin_err.status_code == 403

        _, evil_ref_err = auth_org._require_browser(
            _FakeReq(headers={"referer": "https://evil.example.com/csrf.html"})
        )
        assert evil_ref_err is not None and evil_ref_err.status_code == 403

        ok_u, ok_err = auth_org._require_browser(
            _FakeReq(headers={"origin": "https://dsh.500234.cn"})
        )
        assert ok_err is None and ok_u == "yikedeng"

    # 外单位 chengxiao 调用写操作同样 403 拦截
    with patch.object(auth_org, "_identify", return_value=("chengxiao", "browser")), \
         patch.object(auth_org, "_is_in_supervision_scope", return_value=False), \
         patch.object(auth_org, "PUBLIC_ORIGIN", "https://dsh.500234.cn"):
        _, cx_err = auth_org._require_browser(
            _FakeReq(headers={"origin": "https://dsh.500234.cn"})
        )
        assert cx_err is not None and cx_err.status_code == 403


def test_formal_manual_no_legacy_trial_script_and_docx_integrity():
    """回归验证正式版《系统功能与操作说明书》：
    1) 退役内测产物（trial-kit / 智能督办试用资料包.zip / build_trial_kit.py）已彻底清零；
    2) docs/manual.md 与 docs/督办操作手册.docx 零残留『第 1 站 / Cqep.1234 / 测试点 1~22』等内测字眼；
    3) 完整覆盖 S-01..S-28 功能点总表，且 docx 内嵌实机截图 >= 14 张。
    """
    import docx

    assert not (REPO_ROOT / "docs/trial-kit").exists()
    assert not (REPO_ROOT / "docs/智能督办试用资料包.zip").exists()
    assert not (REPO_ROOT / "tools/build_trial_kit.py").exists()

    md_path = REPO_ROOT / "docs/manual.md"
    docx_path = REPO_ROOT / "docs/督办操作手册.docx"
    assert md_path.exists() and docx_path.exists()

    md_text = md_path.read_text(encoding="utf-8")
    banned = ["Cqep.1234", "第 1 站", "第1站", "03_会议纪要导入样件", "waibuce", "智能督办试用资料包", "测试点 1"]
    for kw in banned:
        assert kw not in md_text, f"docs/manual.md 严禁残留内测字眼: {kw}"
    for i in range(1, 29):
        assert f"S-{i:02d}" in md_text, f"docs/manual.md 缺少功能编号 S-{i:02d}"

    d = docx.Document(str(docx_path))
    full_docx_text = "\n".join(
        [p.text for p in d.paragraphs]
        + [cell.text for t in d.tables for row in t.rows for cell in row.cells]
    )
    for kw in banned:
        assert kw not in full_docx_text, f"docs/督办操作手册.docx 严禁残留内测字眼: {kw}"
    for i in range(1, 29):
        assert f"S-{i:02d}" in full_docx_text, f"docs/督办操作手册.docx 缺少功能编号 S-{i:02d}"

    image_rels = [r for r in d.part.rels.values() if "image" in r.reltype]
    assert len(image_rels) >= 14, f"docs/督办操作手册.docx 内嵌实机截图不足 14 张: {len(image_rels)}"



