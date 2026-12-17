"""智慧督办 2.0 独立审查第一轮修复契约回归单元测试（覆盖全部 9 项必改与 3 项优化）。"""
import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import httpx
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app import ai_assist, auth_org, cockpit, llm, mreports, tasks_flow  # noqa: E402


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


def _make_sqlite_engine():
    from sqlalchemy import event

    eng = create_engine("sqlite:///:memory:")

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-11-26T00:00:00")

    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE sup_categories (
                id INTEGER PRIMARY KEY, name TEXT, code TEXT, enabled BOOLEAN,
                sort_no INTEGER, in_cockpit_chart BOOLEAN, config TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY, category_id INTEGER, seq INTEGER, seq_no INTEGER,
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
            CREATE TABLE sup_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT,
                role TEXT, text TEXT, created_at TEXT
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
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, template_id INTEGER
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER,
                status TEXT, urged_at TEXT
            )
        """))
        conn.execute(
            text("INSERT INTO sup_categories VALUES (1, '周月会部署任务', 'ZYH', 1, 1, 1, :cfg)"),
            {
                "cfg": json.dumps({
                    "fields": {
                        "standard": True,
                        "progress_pct": True,
                        "dept_head": True,
                        "lead_leader": True,
                        "issue_leader": True,
                    },
                    "in_cockpit_chart": True,
                    "default_freq": "weekly",
                })
            },
        )
    return eng


def test_item1_report_ai_draft_rough_note_and_flat_plus_nested_response():
    eng = _make_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, included)
            VALUES (10, 1, 1, 1, 'G11122233344', '核心机房双电源改造', 'active', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, standard, deadline, freq, line_status)
            VALUES (10, 2, 'resp', 'huy', '切换成功率100%', '2026-12-20', 'weekly', 'active')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, late)
            VALUES (55, 10, 2, 'weekly', '2026-11-23', '2026-11-29', 'open', 0)
        """))

    captured_prompts = []

    def _fake_gw(_sys_p, user_p, **_kw):
        captured_prompts.append(user_p)
        return {
            "report_status": "推进中",
            "progress_note": "本周已完成14套机房双电源ATS开关实测与2处老化接触器更换，蓄电池核容达85%。",
            "progress_pct": 85,
            "delay_note": "",
        }

    req = _FakeReq(json_body={"rough_note": "测了14套ATS开关，核容85%"})
    with patch.object(ai_assist, "engine", eng), \
         patch.object(ai_assist, "_require_browser", return_value=("huy", None)), \
         patch.object(ai_assist, "call_gateway_json", side_effect=_fake_gw):
        res = asyncio.run(ai_assist.sup_report_ai_draft(55, req))

    assert len(captured_prompts) == 1
    assert "测了14套ATS开关，核容85%" in captured_prompts[0]
    assert res["ok"] is True
    assert res["progress_note"].startswith("本周已完成14套机房")
    assert res["draft"]["progress_note"] == res["progress_note"]
    assert "progress_pct" not in res["draft"]
    assert "report_status" not in res["draft"]

    # 前端解包契约检查
    parts_jsx = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/task/actions/ReportForm.jsx").read_text(encoding="utf-8")
    assert "const d = b?.draft || b" in parts_jsx


def test_item2_llm_reasoning_effort_minimal_and_400_retry(monkeypatch):
    monkeypatch.setenv("DSH_LLM_GATEWAY_URL", "http://mock-gw:4000/v1")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test")
    monkeypatch.setenv("DSH_PLATFORM_MODEL", "doubao-seed-2.1-lite")
    monkeypatch.setenv("DSH_LLM_REASONING_EFFORT", "minimal")
    monkeypatch.delenv("DSH_LLM_READ_TIMEOUT", raising=False)

    calls = []

    def _fake_post(_url, *, headers=None, json=None, timeout=60):
        calls.append((json, timeout))
        if "reasoning_effort" in json:
            # 模拟部分不支持 reasoning_effort 的上游返回 400 -> 自动去掉该参数重试
            resp_400 = httpx.Response(
                400,
                text='{"error":{"message":"Unknown parameter: reasoning_effort"}}',
            )
            return resp_400
        return httpx.Response(
            200,
            text='{"choices":[{"message":{"content":"{\\"ok\\":true}"}}]}',
        )

    with patch("app.llm.httpx.post", side_effect=_fake_post):
        out = llm.call_gateway_json("sys", "usr")

    assert out == {"ok": True}
    assert len(calls) == 2
    assert calls[0][0]["reasoning_effort"] == "minimal"
    assert isinstance(calls[0][1], httpx.Timeout) and calls[0][1].read == 180.0
    assert "max_tokens" not in calls[0][0]
    assert "reasoning_effort" not in calls[1][0]


def test_item3_and_4_cockpit_invariants_and_qa_filters():
    ck_jsx = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/cockpit/CockpitView.jsx").read_text(encoding="utf-8")
    strip_jsx = (REPO_ROOT / "plugin/dsh-web-supervision/src/shared/CycleOverviewStrip.jsx").read_text(encoding="utf-8")
    dock_jsx = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/cockpit/DueApprovalDrawer.jsx").read_text(encoding="utf-8")

    # 1) 顶部文件夹凸耳连体总览条（v2.5.10 共享 CycleOverviewStrip + 本周/全量凸耳 + 部门排行 + 可选月日历 + 三层树批量处理）
    assert "CycleOverviewStrip" in ck_jsx
    assert "待我处理" in strip_jsx
    assert "已办 / 应办" in strip_jsx
    assert "全部任务" in strip_jsx
    assert "超期任务" in strip_jsx
    assert "批量处理" in dock_jsx and "sup-weekly-batch-approve" in dock_jsx

    # 2) 驾驶舱内嵌问答严格遵循 view_mode + role_mode + filter
    sample_slice = {
        "scope_type": "leader",
        "bounds": {"today": "2026-11-26", "month_end": "2026-11-30"},
        "tasks": [
            {
                "id": 1, "code": "G001", "title": "我的分管安监配合滞后项",
                "category_id": 2, "category_name": "年度目标任务",
                "l1_name": "安全生产", "l2_name": "网络安全", "l3_name": "",
                "resp_dept_ids": [10], "coop_dept_ids": [20],
                "resp_dept_label": "技发部", "coop_dept_label": "安监部",
                "resp_branches": [{"dept_id": 10, "executor": "maj"}],
                "coop_branches": [{"dept_id": 20, "executor": "zhaop"}],
                "deadline": "2026-11-28", "done": False, "overdue": False,
                "status": "推进中", "progress_pct": 60, "coop_progress_pct": 20,
                "overdue_resp_depts": [], "coop_lag_depts": ["安监部"],
                "progress": "推进中", "is_my_lead": True,
            },
            {
                "id": 2, "code": "G002", "title": "他人分管事项",
                "category_id": 2, "category_name": "年度目标任务",
                "l1_name": "数智赋能", "l2_name": "平台建设", "l3_name": "",
                "resp_dept_ids": [30], "coop_dept_ids": [],
                "resp_dept_label": "平台中心", "coop_dept_label": "",
                "resp_branches": [{"dept_id": 30, "executor": "wangss"}],
                "coop_branches": [],
                "deadline": "2026-12-15", "done": False, "overdue": False,
                "status": "推进中", "progress_pct": 50, "coop_progress_pct": None,
                "overdue_resp_depts": [], "coop_lag_depts": [],
                "progress": "", "is_my_lead": False,
            },
        ],
    }
    captured = []

    def _fake_qa_llm(_sys_p, usr_p, **_kw):
        captured.append(json.loads(usr_p))
        return {"answer": "配合滞后任务为 [G001]。", "cited_codes": ["G001"]}

    req = _FakeReq(json_body={
        "question": "配合滞后情况？",
        "view_mode": "mine",
        "role_mode": "coop",
        "filter": {"deptId": 20, "kpiMode": "coop_lag", "visibleCatIds": [2]},
    })
    with patch.object(cockpit, "_require_user", return_value=("daic", None)), \
         patch.object(cockpit, "_collect_cockpit_slice", return_value=sample_slice), \
         patch.object(cockpit, "call_gateway_json", side_effect=_fake_qa_llm):
        ans = asyncio.run(cockpit.sup_cockpit_qa(req))

    assert ans["ok"] is True
    assert [t["code"] for t in captured[0]["ledger_tasks"]] == ["G001"]
    assert ans["cited_codes"] == ["G001"]


def test_item5_similar_candidates_branch_kind_and_latest_note():
    eng = _make_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, code, title, status, stage, progress)
            VALUES
              (1, 1, 'GCURRENT0001', '当前任务', '推进中', 'pending_accept', ''),
              (2, 1, 'GHISTORY0002', '历史主办同源任务', '推进中', 'active', '整单默认进展')
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, progress_note, line_status)
            VALUES
              (2, 10, 'resp', '已完成技发部核心联调80%', 'active'),
              (2, 20, 'coop', '安监部配合核查完成', 'active')
        """))

    req_resp = _FakeReq(query_params={"dept_id": "10", "q": ""})
    req_coop = _FakeReq(query_params={"dept_id": "20", "q": ""})
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_user", return_value=("maj", None)), \
         patch.object(tasks_flow, "_user_member_depts", return_value={10, 20}), \
         patch.object(tasks_flow, "_my_dept_roles", return_value=set()), \
         patch.object(tasks_flow, "_is_inspector", return_value=False):
        r10 = tasks_flow.sup_link_candidates(1, req_resp)
        r20 = tasks_flow.sup_link_candidates(1, req_coop)

    assert r10["items"][0]["branch_kind"] == "resp"
    assert r10["items"][0]["latest_note"] == "已完成技发部核心联调80%"
    assert r20["items"][0]["branch_kind"] == "coop"
    assert r20["items"][0]["latest_note"] == "安监部配合核查完成"


def test_item6_mreport_batch_urge_both_keys():
    eng = _make_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO sup_mreport_issues (id, month) VALUES (1, '2026-11')"))
        conn.execute(text(
            "INSERT INTO sup_mreports (issue_id, dept_id, status)"
            " VALUES (1, 10, 'draft'), (1, 20, 'editing'), (1, 30, 'submitted'), (1, 40, 'draft')"
        ))
        conn.execute(text(
            "INSERT INTO sup_tasks (id, category_id, code, title, stage, included)"
            " VALUES (1, 1, 'GURGE0000001', '有事项甲', 'active', 1),"
            " (2, 1, 'GURGE0000002', '有事项乙', 'active', 1)"
        ))
        conn.execute(text(
            "INSERT INTO sup_task_depts (task_id, dept_id, kind, line_status)"
            " VALUES (1, 10, 'resp', 'active'), (2, 20, 'resp', 'active')"
        ))

    req = _FakeReq(json_body={})
    with patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_inspector", return_value=("lim", None)):
        out = asyncio.run(mreports.sup_mreport_urge_batch(req))

    assert out == {"ok": True, "urged_count": 2, "urged": 2}
    with eng.connect() as conn:
        urged_40 = conn.execute(text("SELECT urged_at FROM sup_mreports WHERE dept_id = 40")).scalar()
    assert urged_40 is None


def test_urge_single_rejects_department_with_zero_items():
    eng = _make_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO sup_mreport_issues (id, month) VALUES (1, '2026-11')"))
        conn.execute(text(
            "INSERT INTO sup_mreports (id, issue_id, dept_id, status) VALUES (7, 1, 40, 'draft')"
        ))
    with patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_inspector", return_value=("lim", None)):
        out = asyncio.run(mreports.sup_mreport_urge(7, _FakeReq(json_body={})))
    assert out.status_code == 409
    with eng.connect() as conn:
        assert conn.execute(text("SELECT urged_at FROM sup_mreports WHERE id = 7")).scalar() is None

    list_jsx = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/mreport/MReportList.jsx").read_text(encoding="utf-8")
    view_jsx = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/mreport/MReportView.jsx").read_text(encoding="utf-8")
    assert "本期无主办督办事项" in list_jsx
    assert "listSeq" in view_jsx
    ledger = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/ledger/LedgerView.jsx").read_text(encoding="utf-8")
    assert "立项派单" in ledger
    assert "标准确认/变更" in ledger
    assert "常态推进" in ledger
    assert "销项归档" in ledger


def test_item7_and_8_labels_roles_single_view_and_catalog_endpoints():
    consts = (REPO_ROOT / "plugin/dsh-web-supervision/src/lib/status.js").read_text(encoding="utf-8")
    assert "branch_approved: '待汇总终审'" in consts

    roles_js = (REPO_ROOT / "plugin/dsh-web-supervision/src/app/useRoles.js").read_text(encoding="utf-8")
    assert "(isDeptHead || isDeptAdmin || isSupervisorHead)" in roles_js
    assert "homeView = 'todo';" in roles_js
    assert "homeView = 'dept';" in roles_js
    assert "homeView = 'leader_cockpit';" in roles_js
    assert "homeView = 'company_cockpit';" in roles_js
    assert "canConfig" in roles_js

    org_setup = (REPO_ROOT / "tools/demo-org-setup.py").read_text(encoding="utf-8")
    assert '"数字平台架构中心": {"admin": "wulinxia", "head": "wangjizhe", "leader": "xielujiang"}' in org_setup
    assert '"数据资产运营中心": {"admin": "zhuyunyou", "head": "duanli", "leader": "xielujiang"}' in org_setup

    pub_py = (REPO_ROOT / "tools/demo-toolbox-publish.py").read_text(encoding="utf-8")
    dec_py = (REPO_ROOT / "tools/demo-declare.py").read_text(encoding="utf-8")
    assert "/api/admin/catalog" in pub_py
    assert "/api/catalog/toggle" in dec_py


def test_polish2_rebuild_unapproved_steps_preserves_serial_leaders():
    eng = _make_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, code, title, stage, issue_leaders)
            VALUES (88, 1, 'GSERIAL00088', '多人串行审批变更测试', 'pending_accept', '["zhangwg","boss2"]')
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leaders, line_status)
            VALUES (88, 10, 'resp', 'liuy', '["daic","zhangwg"]', 'pending_accept')
        """))
        # 假设 dept_head (liuy) 已经签批通过，旧的 lead_leader 还在 pending/active
        conn.execute(text("""
            INSERT INTO sup_steps (task_id, stage, dept_id, step_group, round, step_no, role, approver, kind, status, acted_at)
            VALUES
              (88, 'accept', 10, 'branch', 1, 1, 'dept_head', 'liuy', 'approve', 'approved', '2026-11-26T00:00:00'),
              (88, 'accept', 10, 'branch', 1, 2, 'lead_leader', 'old_lead', 'approve', 'active', NULL)
        """))
        task_row = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 88")).mappings().first()
        lines = [dict(r) for r in conn.execute(text("SELECT * FROM sup_task_depts WHERE task_id = 88")).mappings().all()]
        cat_fields = {"supervisor_head": True, "dept_head": True, "lead_leader": True, "issue_leader": True}
        tasks_flow._rebuild_unapproved_chain_steps(conn, task_row, cat_fields, lines, ["zhangwg", "boss2"])

        rebuilt = conn.execute(
            text("SELECT step_no, role, approver, status FROM sup_steps WHERE task_id = 88 ORDER BY step_no")
        ).all()

    # liuy 保持 approved；daic 为首个未批节点标 active；zhangwg 因在 issue_leaders 中自动标 merged
    assert [(r.step_no, r.role, r.approver, r.status) for r in rebuilt] == [
        (1, "dept_head", "liuy", "approved"),
        (2, "lead_leader", "daic", "active"),
        (3, "lead_leader", "zhangwg", "merged"),
    ]


def test_polish3_whoami_probe_returns_200_when_unauthenticated():
    req_probe = _FakeReq(query_params={"probe": "1"})
    res_probe = auth_org.whoami(req_probe)
    assert res_probe == {"username": None, "authenticated": False}

    req_strict = _FakeReq(query_params={})
    res_strict = auth_org.whoami(req_strict)
    assert getattr(res_strict, "status_code", None) == 401
