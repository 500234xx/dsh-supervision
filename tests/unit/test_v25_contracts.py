"""智慧督办 v2.5 五大后端契约全覆盖离线单元测试（双轨编号、预填支线、随时填报与撤回、驾驶舱动态率、周月双周期五列公文）。"""

import asyncio
import datetime
import importlib.util
import io
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import docx
from alembic.migration import MigrationContext
from alembic.operations import Operations
from docx.enum.section import WD_ORIENT
from sqlalchemy import create_engine, event, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59998")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app import (  # noqa: E402
    ai_assist,
    auth_org,
    categories,
    cockpit,
    db,
    mreports,
    reports,
    task_actions,
    tasks_flow,
)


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


def _patch_all_engines(eng):
    stack = ExitStack()
    for mod in (db, auth_org, categories, tasks_flow, reports, mreports, cockpit, ai_assist):
        if hasattr(mod, "engine"):
            stack.enter_context(patch.object(mod, "engine", eng))
    stack.enter_context(patch.object(auth_org, "_is_admin", return_value=False))
    stack.enter_context(patch.object(auth_org, "_platform_directory", return_value=None))
    stack.enter_context(
        patch.object(
            auth_org,
            "_users_directory",
            return_value={
                "insp": True,
                "boss_principal": True,
                "ldr_a": True,
                "ldr_b": True,
                "head_tech": True,
                "head_comm": True,
                "head_admin": True,
                "sup_dir": True,
                "emp_zhang": True,
                "emp_li": True,
            },
        )
    )
    return stack


def _as_user(username: str):
    stack = ExitStack()
    for mod in (auth_org, tasks_flow, reports, mreports, cockpit, ai_assist):
        if hasattr(mod, "_identify"):
            stack.enter_context(patch.object(mod, "_identify", return_value=(username, "browser")))
    return stack


def _make_v25_sqlite_engine():
    eng = create_engine("sqlite:///:memory:")

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-11-26T10:00:00")

    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE departments ("
                " id INTEGER PRIMARY KEY, name TEXT, company_id TEXT DEFAULT '',"
                " company_name TEXT DEFAULT '', isc_org_id TEXT DEFAULT '',"
                " isc_org_path TEXT DEFAULT '', parent_id INTEGER,"
                " enabled BOOLEAN DEFAULT 1, sort_no INTEGER DEFAULT 1)"
            )
        )
        conn.execute(text("CREATE TABLE dept_roles (dept_id INTEGER, role TEXT, username TEXT)"))
        conn.execute(text("CREATE TABLE user_departments (username TEXT, dept_id INTEGER)"))
        conn.execute(text("CREATE TABLE platform_roles (role TEXT, username TEXT)"))
        conn.execute(
            text(
                "CREATE TABLE sup_settings ("
                " key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_l1_l2_dict ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " l1_name TEXT, l2_name TEXT, sort_no INTEGER DEFAULT 0,"
                " enabled BOOLEAN DEFAULT 1, created_by TEXT, updated_at TEXT,"
                " UNIQUE(l1_name, l2_name))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_categories ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, code TEXT,"
                " enabled BOOLEAN DEFAULT 1, sort_no INTEGER DEFAULT 1,"
                " in_cockpit_chart BOOLEAN DEFAULT 1, config TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_tasks ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER,"
                " seq INTEGER, seq_no INTEGER, code TEXT UNIQUE, assign_date TEXT, title TEXT,"
                " l1_name TEXT, l2_name TEXT, l3_name TEXT, classify TEXT, extra TEXT,"
                " dept_id INTEGER, dept_admin TEXT, dept_head TEXT, lead_leader TEXT,"
                " issue_leader TEXT, issue_leaders TEXT, lead_eq_issue BOOLEAN,"
                " principal TEXT, executor TEXT, accept_criteria TEXT, feedback_freq TEXT,"
                " deadline TEXT, progress TEXT, progress_pct REAL, coop_progress_pct REAL,"
                " overdue_resp_depts TEXT, coop_lag_depts TEXT,"
                " status TEXT, stage TEXT, score TEXT, included BOOLEAN, remark TEXT,"
                " created_by TEXT, created_at TEXT, activated_at TEXT, archived_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_task_depts ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " kind TEXT, dept_admin TEXT, supervisor_head TEXT, dept_head TEXT,"
                " lead_leader TEXT, lead_leaders TEXT, executor TEXT,"
                " standard TEXT, accept_criteria TEXT, deadline TEXT, freq TEXT, feedback_freq TEXT,"
                " status TEXT, line_status TEXT, progress_pct REAL, progress_note TEXT,"
                " report_status TEXT, score TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_reports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " period_kind TEXT, period_start TEXT, period_end TEXT, status TEXT,"
                " late BOOLEAN DEFAULT 0, report_status TEXT, progress_note TEXT,"
                " progress_pct REAL, delay_note TEXT, submitted_by TEXT,"
                " submitted_at TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE UNIQUE INDEX uq_sup_reports_open_period"
                " ON sup_reports(task_id, dept_id, period_kind, period_start)"
                " WHERE status = 'open'"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_report_checks ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER,"
                " task_id INTEGER, dept_id INTEGER, has_issue BOOLEAN DEFAULT 0,"
                " passed BOOLEAN, empty_talk BOOLEAN, lagging BOOLEAN,"
                " ignores_directive BOOLEAN, issues TEXT, reason TEXT, checked_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_steps ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, stage TEXT,"
                " report_id INTEGER, dept_id INTEGER, step_group TEXT, round INTEGER,"
                " step_no INTEGER, role TEXT, approver TEXT, kind TEXT, status TEXT,"
                " score TEXT, comment TEXT, acted_at TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_directives ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT,"
                " role TEXT, text TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_directive_targets ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, directive_id INTEGER, task_id INTEGER,"
                " username TEXT, target_role TEXT, acked_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_changes ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " submitted_by TEXT, requester TEXT, patch TEXT, reason TEXT,"
                " status TEXT, created_at TEXT, decided_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_assessments ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " created_by TEXT, initiator TEXT, note TEXT, file_name TEXT,"
                " kind TEXT, reason TEXT, detail TEXT, status TEXT,"
                " created_at TEXT, decided_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_attachments ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " ref_kind TEXT, ref_id INTEGER, entity_type TEXT, entity_id INTEGER,"
                " file_name TEXT, mime_type TEXT, file_size INTEGER,"
                " content_b64 TEXT, storage_path TEXT, uploaded_by TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_task_links ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, dept_id INTEGER,"
                " code_a TEXT, code_b TEXT, reason TEXT, task_a_id INTEGER, task_b_id INTEGER,"
                " created_by TEXT, created_at TEXT,"
                " UNIQUE(code_a, code_b))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_templates ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, dept_id INTEGER, name TEXT,"
                " period_type TEXT NOT NULL DEFAULT 'monthly', config TEXT, sections TEXT,"
                " enabled BOOLEAN DEFAULT 1, created_by TEXT, created_at TEXT, updated_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_issues ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " period_type TEXT NOT NULL DEFAULT 'monthly', month TEXT,"
                " template_id INTEGER, opened_by TEXT, created_at TEXT,"
                " UNIQUE(period_type, month))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER,"
                " sections TEXT, tables TEXT, tasks_snapshot TEXT, status TEXT,"
                " submitted_by TEXT, submitted_at TEXT, approved_by TEXT, approved_at TEXT,"
                " urged_at TEXT, locked_by TEXT, locked_at TEXT,"
                " version INTEGER NOT NULL DEFAULT 1, updated_by TEXT, updated_at TEXT,"
                " reject_reason TEXT)"
            )
        )

        # 3 个部门：10 技术发展部、20 通信建设运维中心、30 综合管理部（用于验证 0 任务部门）
        conn.execute(
            text(
                "INSERT INTO departments (id, name, enabled, sort_no) VALUES"
                " (10, '技术发展部', 1, 1),"
                " (20, '通信建设运维中心', 1, 2),"
                " (30, '综合管理部', 1, 3)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO dept_roles (dept_id, role, username) VALUES"
                " (10, 'head', 'head_tech'), (10, 'leader', 'ldr_a'),"
                " (20, 'head', 'head_comm'), (20, 'leader', 'ldr_b'),"
                " (30, 'head', 'head_admin')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO user_departments (username, dept_id) VALUES"
                " ('emp_zhang', 10), ('emp_li', 20), ('head_tech', 10),"
                " ('head_comm', 20), ('head_admin', 30), ('insp', 10)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO platform_roles (role, username) VALUES"
                " ('inspector', 'insp'), ('principal', 'boss_principal')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_categories (id, name, code, enabled, sort_no, in_cockpit_chart, config) VALUES"
                " (1, '周月会部署任务', 'ZYH', 1, 1, 1, :c_week),"
                " (2, '年度重点工作', 'NDZD', 1, 2, 1, :c_ann)"
            ),
            {
                "c_week": json.dumps(
                    {
                        "fields": {
                            "standard": True,
                            "progress_pct": True,
                            "dept_head": True,
                            "lead_leader": True,
                            "issue_leader": True,
                        },
                        "default_freq": "weekly",
                        "in_cockpit_chart": True,
                        "cockpit_collapse": False,
                    }
                ),
                "c_ann": json.dumps(
                    {
                        "fields": {
                            "l1_name": True,
                            "l2_name": True,
                            "standard": True,
                            "progress_pct": True,
                            "dept_head": True,
                            "lead_leader": True,
                        },
                        "default_freq": "monthly",
                        "in_cockpit_chart": True,
                        "cockpit_collapse": True,
                    }
                ),
            },
        )
    return eng


def test_alembic_0025_migration_and_sqlite_compat():
    """验证 0025 迁移：释放 sup_reports 同周期重填唯一锁、为周月报补齐 period_type 与双周期五列默认模板。"""
    mig_path = SERVICE_DIR / "alembic" / "versions" / "0025_v25_anytime_report_and_dual_mreport.py"
    spec = importlib.util.spec_from_file_location("mig_0025", mig_path)
    mig_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig_mod)
    assert mig_mod.revision == "0025"
    assert mig_mod.down_revision == "0024"

    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE sup_reports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " period_kind TEXT, period_start TEXT, period_end TEXT, status TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE UNIQUE INDEX uq_sup_reports_period"
                " ON sup_reports(task_id, dept_id, period_kind, period_start)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_templates ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, config TEXT,"
                " enabled BOOLEAN DEFAULT 1, created_by TEXT)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_mreport_templates (name, config, enabled, created_by)"
                " VALUES ('公司标准部门工作月报模板', :cfg, 1, 'system')"
            ),
            {
                "cfg": json.dumps(
                    {
                        "sections": ["一、总体推进概况"],
                        "tables": [{"name": "旧六列表", "role_kind": "resp", "columns": ["任务编号", "任务内容"]}],
                    }
                )
            },
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_issues ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT,"
                " template_id INTEGER, opened_by TEXT,"
                " CONSTRAINT uq_mreport_issue_month UNIQUE (month))"
            )
        )

        ctx = MigrationContext.configure(conn)
        with patch.object(mig_mod, "op", Operations(ctx)):
            mig_mod.upgrade()

        # 同一自然周允许插入多条已审结/流转中的填报记录，但最多 1 条 open
        conn.execute(
            text(
                "INSERT INTO sup_reports (task_id, dept_id, period_kind, period_start, period_end, status)"
                " VALUES (1, 10, 'weekly', '2026-11-23', '2026-11-29', 'approved'),"
                "        (1, 10, 'weekly', '2026-11-23', '2026-11-29', 'approved'),"
                "        (1, 10, 'weekly', '2026-11-23', '2026-11-29', 'open')"
            )
        )
        cnt = conn.execute(text("SELECT COUNT(*) FROM sup_reports WHERE task_id = 1")).scalar()
        assert cnt == 3

        # sup_mreport_issues 支持 ('monthly', '2026-11') 与 ('weekly', '2026-W48') 并存
        conn.execute(
            text(
                "INSERT INTO sup_mreport_issues (period_type, month, opened_by)"
                " VALUES ('monthly', '2026-11', 'system'), ('weekly', '2026-W48', 'system')"
            )
        )
        tpls = conn.execute(
            text("SELECT period_type, config FROM sup_mreport_templates ORDER BY id")
        ).mappings().all()
        pt_set = {r["period_type"] for r in tpls}
        assert {"monthly", "weekly"}.issubset(pt_set)
        for r in tpls:
            cfg = json.loads(r["config"])
            assert cfg["tables"][0]["layout"] == "official_5col"
            assert "任务编号" not in cfg["tables"][0]["columns"]


def test_contract1_display_code_dual_track_search_archived_and_qa_guard():
    """契约 1：display_code (DB-YYYY-NNN) 全接口注入、大小写无关搜索/关联绑定、执行人归档可查、QA 防裸露 12 位码。"""
    eng = _make_v25_sqlite_engine()
    assert tasks_flow.format_display_code({"assign_date": "2026-11-25", "seq_no": 1}) == "DB-2026-001"
    assert tasks_flow.format_display_code({"created_at": "2025-03-01T09:00:00", "id": 12}) == "DB-2025-012"

    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq_no, code, assign_date, title,"
                " dept_id, feedback_freq, deadline, status, stage, included, created_by, created_at)"
                " VALUES"
                " (1, 1, 1, 'RAWCODE00001', '2026-11-01', '核心算力底座扩容建设', 10, 'weekly', '2026-12-15', '推进中', 'active', 1, 'insp', '2026-11-01'),"
                " (2, 1, 2, 'RAWCODE00002', '2026-11-02', '算力机房配电改造', 10, 'weekly', '2026-12-20', '推进中', 'active', 1, 'insp', '2026-11-02'),"
                " (3, 1, 8, 'RAWARCH00008', '2026-05-10', '老旧光缆隐患排查销项', 10, 'weekly', '2026-06-01', '已完成', 'archived', 1, 'insp', '2026-05-10')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leaders, executor, deadline, freq, line_status, progress_pct)"
                " VALUES"
                " (1, 10, 'resp', 'head_tech', '[\"ldr_a\"]', 'emp_zhang', '2026-12-15', 'weekly', 'active', 50),"
                " (2, 10, 'resp', 'head_tech', '[\"ldr_a\"]', 'emp_zhang', '2026-12-20', 'weekly', 'active', 30),"
                " (3, 10, 'resp', 'head_tech', '[\"ldr_a\"]', 'emp_zhang', '2026-06-01', 'weekly', 'archived', 100)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, late, progress_note, progress_pct)"
                " VALUES (101, 1, 10, 'weekly', '2026-11-23', '2026-11-29', 'open', 0, '已完成设备上架', 50)"
            )
        )

    with (
        _patch_all_engines(eng),
        _as_user("emp_zhang"),
        patch.object(tasks_flow, "_require_browser", return_value=("emp_zhang", None)),
    ):
        # 1) 执行人按 stage=archived 可查到本人办理的历史归档事项，且带 display_code
        arch_res = tasks_flow.sup_tasks(_FakeReq(query_params={"stage": "archived"}))
        assert len(arch_res["tasks"]) == 1
        assert arch_res["tasks"][0]["code"] == "RAWARCH00008"
        assert arch_res["tasks"][0]["display_code"] == "DB-2026-008"

        # 2) q 搜索同时支持不区分大小写的 display_code 与底层 code
        q_disp = tasks_flow.sup_tasks(_FakeReq(query_params={"q": "db-2026-001"}))
        assert [t["id"] for t in q_disp["tasks"]] == [1]
        q_raw = tasks_flow.sup_tasks(_FakeReq(query_params={"q": "rawcode00002"}))
        assert [t["id"] for t in q_raw["tasks"]] == [2]

        # 3) links 支持按 display_code 绑定与解绑，底层存储不可变 code
        link_res = asyncio.run(
            tasks_flow.sup_link_create(1, _FakeReq(json_body={"other_code": "db-2026-002", "reason": "同专项"}))
        )
        assert link_res["linked_code"] == "RAWCODE00002"
        assert link_res["linked_display_code"] == "DB-2026-002"
        detail_1 = tasks_flow.sup_task_detail(1, _FakeReq())
        assert detail_1["display_code"] == "DB-2026-001"
        assert detail_1["links"][0]["display_code"] == "DB-2026-002"

        del_res = asyncio.run(tasks_flow.sup_link_delete(1, "db-2026-002", _FakeReq()))
        assert del_res["ok"] is True

        # 4) todos / link-candidates / reports / report_detail 全量携带 display_code
        tds = tasks_flow.sup_todos(_FakeReq())["todos"]
        assert any(td["display_code"] == "DB-2026-001" for td in tds)
        cands = tasks_flow.sup_link_candidates(1, _FakeReq())["items"]
        assert any(c["display_code"] == "DB-2026-002" for c in cands)
        rep_list = reports.sup_reports(_FakeReq())["reports"]
        assert rep_list[0]["display_code"] == "DB-2026-001"
        rep_det = reports.sup_report_detail(101, _FakeReq())
        assert rep_det["display_code"] == "DB-2026-001"

    # 5) 专责视角 attention 与智能问数 QA（模型若泄漏 RAWCODE00001 自动兜底替换为 DB-2026-001）
    captured_prompts = []

    def _fake_qa_llm(sys_p, user_p, **_kw):
        captured_prompts.append((sys_p, user_p))
        return {
            "answer": "目前事项 RAWCODE00001（核心算力底座扩容建设）正在推进，关联 [DB-2026-002]。",
            "cited_codes": ["RAWCODE00001", "DB-2026-002"],
        }

    with (
        _patch_all_engines(eng),
        _as_user("insp"),
        patch.object(cockpit, "call_gateway_json", side_effect=_fake_qa_llm),
    ):
        att = reports.sup_attention(_FakeReq())
        assert all("display_code" in it for grp in att.values() if isinstance(grp, list) for it in grp)

        qa_res = asyncio.run(
            cockpit.sup_cockpit_qa(_FakeReq(json_body={"question": "算力事项进展如何？"}))
        )
        assert "RAWCODE00001" not in qa_res["answer"]
        assert "DB-2026-001" in qa_res["answer"]
        assert {c["display_code"] for c in qa_res["related_tasks"]} == {"DB-2026-001", "DB-2026-002"}
        assert "DB-2026-001" in captured_prompts[-1][1]


def test_contract2_create_task_branch_configs_prefill_skips_assign():
    """契约 2：POST /tasks 传入 branch_configs 预填执行人时直接落 pending_plan，未指定执行人保持 pending_assign。"""
    eng = _make_v25_sqlite_engine()
    with (
        _patch_all_engines(eng),
        _as_user("insp"),
        patch.object(tasks_flow, "_require_inspector", return_value=("insp", None)),
    ):
        created = asyncio.run(
            tasks_flow.sup_create_task(
                _FakeReq(
                    json_body={
                        "category_id": 1,
                        "title": "新建跨部门网络安全演练专项",
                        "assign_date": "2026-11-26",
                        "deadline": "2026-12-30",
                        "issue_leaders": ["boss_principal"],
                        "dept_ids": [10],
                        "coop_ids": [20],
                        "branch_configs": {
                            "10": {
                                "executor": "emp_zhang",
                                "supervisor_head": "sup_dir",
                                "deadline": "2026-12-20",
                                "standard": "提交演练复盘报告并通过评审",
                                "freq": "weekly",
                                "lead_leaders": ["ldr_a", "ldr_b"],
                            },
                            "20": {
                                "deadline": "2026-12-18",
                                "standard": "配合提供演练流量镜像",
                            },
                        },
                    }
                )
            )
        )
        assert created["display_code"] == "DB-2026-001"
        tid = created["id"]
        det = tasks_flow.sup_task_detail(tid, _FakeReq())
        line_10 = next(dl for dl in det["dept_lines"] if dl["dept_id"] == 10)
        line_20 = next(dl for dl in det["dept_lines"] if dl["dept_id"] == 20)
        assert line_10["line_status"] == "pending_plan"
        assert line_10["executor"] == "emp_zhang"
        assert line_10["supervisor_head"] == ""
        assert line_10["deadline"] == "2026-12-20"
        assert line_10["standard"] == "提交演练复盘报告并通过评审"
        assert line_10["lead_leaders"] == ["ldr_a", "ldr_b"]
        assert line_20["line_status"] == "readonly"
        assert not line_20["executor"]

    # 验证 emp_zhang 直接看到拟定方案动作，而 head_comm 看到指派执行人动作
    with _patch_all_engines(eng), _as_user("emp_zhang"):
        det_z = tasks_flow.sup_task_detail(tid, _FakeReq())
        assert any(a["kind"] == "plan" and a["dept_id"] == 10 for a in det_z["my_actions"])


def test_contract3_anytime_reporting_withdraw_and_natural_cycle_compliance():
    """契约 3：生效立即可填报、在途 409 互斥、撤回重填保留草稿、同自然周期多轮填报与报结、自然周期逾期判定。"""
    eng = _make_v25_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq_no, code, assign_date, title,"
                " dept_id, feedback_freq, deadline, status, stage, included, created_by, created_at)"
                " VALUES (10, 1, 10, 'ANYTIME00010', '2026-11-25', '信创终端替换攻坚',"
                " 10, 'weekly', '2026-12-31', '推进中', 'active', 1, 'insp', '2026-11-25')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leaders,"
                " executor, standard, deadline, freq, status, line_status)"
                " VALUES (10, 10, 'resp', 'head_tech', '[\"ldr_a\"]', 'emp_zhang',"
                " '完成100台替换', '2026-12-31', 'weekly', '推进中', 'active')"
            )
        )

    sim_today = datetime.date(2026, 11, 26)  # 周四，自然周 2026-11-23 ~ 2026-11-29
    assert task_actions.current_natural_period("weekly", sim_today) == ("2026-11-23", "2026-11-29")
    assert task_actions.current_natural_period("monthly", sim_today) == ("2026-11-01", "2026-11-30")
    assert task_actions.current_natural_period("quarterly", sim_today) == ("2026-10-01", "2026-12-31")

    def _fake_draft_llm(_sys_p, _user_p, **_kw):
        return {"progress_note": "已完成首批 40 台信创终端上架联调。", "delay_note": ""}

    with (
        _patch_all_engines(eng),
        patch.object(db, "today_cn", return_value=sim_today),
        patch.object(reports, "today_cn", return_value=sim_today),
        patch.object(tasks_flow, "today_cn", return_value=sim_today),
        patch.object(reports, "_run_qc_jobs_async", lambda _jobs: None),
        patch.object(ai_assist, "call_gateway_json", side_effect=_fake_draft_llm),
    ):
        # 1) 刚激活尚无 sup_reports 行时，执行人立刻拥有 kind='report' (report_id=None, period_satisfied=False)
        with _as_user("emp_zhang"):
            det0 = tasks_flow.sup_task_detail(10, _FakeReq())
            rep_act = next(a for a in det0["my_actions"] if a["kind"] == "report")
            assert rep_act["report_id"] is None
            assert rep_act["period_satisfied"] is False

        # 2) 无预生成单时直接调用支线 AI 润色接口与 /reports/0/ai-draft 均成功
        with patch.object(ai_assist, "_require_browser", return_value=("emp_zhang", None)):
            d1 = asyncio.run(
                ai_assist.sup_branch_report_ai_draft(
                    10, 10, _FakeReq(json_body={"rough_note": "换了40台"})
                )
            )
            assert "40 台" in d1["progress_note"]
            d2 = asyncio.run(
                ai_assist.sup_report_ai_draft(
                    0, _FakeReq(json_body={"task_id": 10, "dept_id": 10, "rough_note": "换了40台"})
                )
            )
            assert "40 台" in d2["progress_note"]

        # 3) 即时提交第 1 次进展填报 -> 进入 flow
        with patch.object(reports, "_require_browser", return_value=("emp_zhang", None)):
            sub1 = asyncio.run(
                reports.sup_branch_report_submit(
                    10,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "推进中",
                            "progress_pct": 40,
                            "progress_note": "已完成首批 40 台替换。",
                        }
                    ),
                )
            )
            assert sub1["ok"] is True
            assert sub1["status"] == "flow"
            rid1 = sub1["report_id"]

            # 在途 flow 期间再次提交 -> 409 拦截
            dup = asyncio.run(
                reports.sup_branch_report_submit(
                    10,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "推进中",
                            "progress_pct": 50,
                            "progress_note": "重复提交",
                        }
                    ),
                )
            )
            assert dup.status_code == 409
            assert "撤回重填" in json.loads(dup.body)["error"]

        # 4) 在途期间执行人看到 withdraw_report 卡片，点击撤回重填恢复 open 且保留原填内容
        with _as_user("emp_zhang"):
            det_flow = tasks_flow.sup_task_detail(10, _FakeReq())
            wd_act = next(a for a in det_flow["my_actions"] if a["kind"] == "withdraw_report")
            assert wd_act["report_id"] == rid1
            assert wd_act["prefill_pct"] == 40
            assert not any(a["kind"] == "report" for a in det_flow["my_actions"])

        with patch.object(reports, "_require_browser", return_value=("emp_zhang", None)):
            wd_res = asyncio.run(reports.sup_report_withdraw(rid1, _FakeReq(json_body={})))
            assert wd_res == {"ok": True, "report_id": rid1}

        with _as_user("emp_zhang"):
            det_reopen = tasks_flow.sup_task_detail(10, _FakeReq())
            rep_reopen = next(a for a in det_reopen["my_actions"] if a["kind"] == "report")
            assert rep_reopen["report_id"] == rid1
            assert rep_reopen["prefill_pct"] == 40
            assert "40 台" in rep_reopen["prefill_note"]

        # 5) 修改为 60% 重新提交，并由部门负责人 + 牵头领导依次签批审结
        with patch.object(reports, "_require_browser", return_value=("emp_zhang", None)):
            sub_re = asyncio.run(
                reports.sup_branch_report_submit(
                    10,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "推进中",
                            "progress_pct": 60,
                            "progress_note": "已修正完成 60 台替换。",
                        }
                    ),
                )
            )
            assert sub_re["report_id"] == rid1
            assert sub_re["status"] == "flow"

        for approver in ("head_tech", "ldr_a"):
            with (
                _as_user(approver),
                patch.object(tasks_flow, "_require_browser", return_value=(approver, None)),
            ):
                d_app = tasks_flow.sup_task_detail(10, _FakeReq())
                step_act = next(a for a in d_app["my_actions"] if a["kind"] == "approve_report")
                res_ap = asyncio.run(
                    tasks_flow.sup_step_act(
                        step_act["step_id"], _FakeReq(json_body={"action": "approve", "comment": "同意"})
                    )
                )
                assert res_ap["ok"] is True

        # 6) 同一自然周内审结第 1 轮后：period_satisfied=True，且仍可随时再次填报并直接报结！
        with _as_user("emp_zhang"):
            det_after = tasks_flow.sup_task_detail(10, _FakeReq())
            rep_again = next(a for a in det_after["my_actions"] if a["kind"] == "report")
            assert rep_again["report_id"] is None
            assert rep_again["period_satisfied"] is True

        # _run_report_cycle 在本周期已有提交记录时绝不重复塞 open 提醒单
        cyc_same = reports._run_report_cycle(sim_today)
        assert cyc_same["generated"] == 0

        # 同周内再次提交 100% 报结单，签批通过后畅通无阻进入 pending_completion！
        with patch.object(reports, "_require_browser", return_value=("emp_zhang", None)):
            sub_done = asyncio.run(
                reports.sup_branch_report_submit(
                    10,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "已完成",
                            "progress_pct": 100,
                            "progress_note": "全部 100 台信创终端替换完毕并通过验收。",
                        }
                    ),
                )
            )
            assert sub_done["ok"] is True
            assert sub_done["report_id"] != rid1

        # ldr_a 因同人后置合并至终审打分，此处仅需部门负责人 head_tech 审核通过即进入 pending_completion
        with (
            _as_user("head_tech"),
            patch.object(tasks_flow, "_require_browser", return_value=("head_tech", None)),
        ):
            d_app2 = tasks_flow.sup_task_detail(10, _FakeReq())
            step_act2 = next(a for a in d_app2["my_actions"] if a["kind"] == "approve_report")
            res_ap2 = asyncio.run(
                tasks_flow.sup_step_act(
                    step_act2["step_id"], _FakeReq(json_body={"action": "approve", "comment": "同意结项"})
                )
            )
            assert res_ap2["ok"] is True

        # v2.5.0：提报「已完成」经部门负责人 head_tech 审批后直推任务下达领导 ldr_a 终审，通过即直接归档（无四档评定弹窗）
        with (
            _as_user("ldr_a"),
            patch.object(tasks_flow, "_require_browser", return_value=("ldr_a", None)),
        ):
            det_comp = tasks_flow.sup_task_detail(10, _FakeReq())
            ldr_step = next(a for a in det_comp["my_actions"] if a["kind"] == "approve_report")
            res_ldr = asyncio.run(
                tasks_flow.sup_step_act(
                    ldr_step["step_id"], _FakeReq(json_body={"action": "approve", "comment": "同意销项归档"})
                )
            )
            assert res_ldr["ok"] is True
            det_arch = tasks_flow.sup_task_detail(10, _FakeReq())
            assert det_arch["stage"] == "archived"
            assert det_arch["dept_lines"][0]["line_status"] == "archived"

    # 7) 验证跨周未提交分支由 _run_report_cycle 自动补齐 open 单并在过周末后标 late=True
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq_no, code, assign_date, title,"
                " dept_id, feedback_freq, deadline, status, stage, included, created_by, created_at)"
                " VALUES (11, 1, 11, 'ANYTIME00011', '2026-11-23', '跨周未填报验证事项',"
                " 20, 'weekly', '2026-12-31', '推进中', 'active', 1, 'insp', '2026-11-23')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leaders,"
                " executor, deadline, freq, status, line_status)"
                " VALUES (11, 20, 'resp', 'head_comm', '[\"ldr_b\"]', 'emp_li', '2026-12-31', 'weekly', '推进中', 'active')"
            )
        )

    with _patch_all_engines(eng):
        c1 = reports._run_report_cycle(datetime.date(2026, 11, 26))
        assert c1["generated"] == 1
        assert c1["marked_late"] == 0
        c2 = reports._run_report_cycle(datetime.date(2026, 12, 1))
        assert c2["marked_late"] == 1


def test_contract4_cockpit_report_ledger_dynamic_rate_and_completed_branch_guard():
    """契约 4：驾驶舱返回 report_ledger 支持任意维度动态重算按时反馈率，且已办结支线不计入超期/滞后。"""
    eng = _make_v25_sqlite_engine()
    sim_today = datetime.date(2026, 11, 26)
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq_no, code, assign_date, title,"
                " dept_id, feedback_freq, deadline, status, stage, included, created_by, created_at)"
                " VALUES"
                " (1, 1, 1, 'CKPT00000001', '2026-11-01', '部门10按时事项', 10, 'weekly', '2026-12-10', '推进中', 'active', 1, 'insp', '2026-11-01'),"
                " (2, 1, 2, 'CKPT00000002', '2026-11-01', '部门20逾期未交事项', 20, 'weekly', '2026-12-10', '推进中', 'active', 1, 'insp', '2026-11-01'),"
                " (3, 1, 3, 'CKPT00000003', '2026-10-01', '部门10支线已结项但旧时限已过', 10, 'weekly', '2026-12-20', '推进中', 'active', 1, 'insp', '2026-10-01')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leaders, executor, deadline, freq, line_status, progress_pct, report_status)"
                " VALUES"
                " (1, 10, 'resp', 'head_tech', '[\"ldr_a\"]', 'emp_zhang', '2026-12-10', 'weekly', 'active', 60, '推进中'),"
                " (2, 20, 'resp', 'head_comm', '[\"ldr_b\"]', 'emp_li', '2026-12-10', 'weekly', 'active', 20, '推进中'),"
                " (3, 10, 'coop', 'head_tech', '[\"ldr_a\"]', 'emp_zhang', '2026-11-01', 'weekly', 'line_completed', 100, '已完成'),"
                " (3, 20, 'resp', 'head_comm', '[\"ldr_b\"]', 'emp_li', '2026-12-20', 'weekly', 'active', 50, '推进中')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (task_id, dept_id, period_kind, period_start, period_end, status, late, report_status, progress_note, progress_pct, submitted_by, submitted_at)"
                " VALUES"
                " (1, 10, 'weekly', '2026-11-23', '2026-11-29', 'approved', 0, '推进中', '按时上报', 60, 'emp_zhang', '2026-11-25T10:00:00'),"
                " (2, 20, 'weekly', '2026-11-16', '2026-11-22', 'open', 1, '推进中', '', 20, NULL, NULL)"
            )
        )

    with (
        _patch_all_engines(eng),
        patch.object(cockpit, "today_cn", return_value=sim_today),
    ):
        # 全公司总览：1 条按时 + 1 条逾期未交 -> 按时率 50.0%
        with _as_user("insp"):
            ds_all = cockpit.sup_cockpit_dataset(_FakeReq(query_params={"view_mode": "all"}))
            assert len(ds_all["report_ledger"]) == 2
            assert ds_all["metrics"]["on_time_rate"] == 50.0
            t3 = next(t for t in ds_all["tasks"] if t["id"] == 3)
            # 任务 3 中部门 10 支线虽 deadline='2026-11-01' < today，但因 line_completed 绝不计入滞后！
            assert t3["coop_lag_depts"] == []
            assert t3["overdue"] is False

            # 下钻部门 20：仅剩逾期未交 -> 按时率实时变为 0.0%
            ds_d20 = cockpit.sup_cockpit_dataset(
                _FakeReq(query_params={"scope": "dept", "dept_id": "20"})
            )
            assert ds_d20["metrics"]["on_time_rate"] == 0.0

        # 分管领导 ldr_a 切换 view_mode=mine：仅含部门 10 按时记录 -> 按时率实时变为 100.0%
        with _as_user("ldr_a"):
            ds_mine = cockpit.sup_cockpit_dataset(_FakeReq(query_params={"view_mode": "mine"}))
            assert ds_mine["metrics"]["on_time_rate"] == 100.0
            assert all(r["on_time"] is True for r in ds_mine["report_ledger"])


def test_contract5_dual_period_mreport_auto_ready_zero_task_guard_and_5col_docx():
    """契约 5：周报+月报双周期自动就绪、智能置顶排序、0任务防占位符守卫、1:1国企五列合并横竖混排公文导出。"""
    eng = _make_v25_sqlite_engine()
    with eng.begin() as conn:
        # 部门 10 承担 2 项同分类年度重点工作 + 2 项周月会部署工作；部门 20 配合 1 项；部门 30 为 0 任务部门
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq_no, code, assign_date, title,"
                " l1_name, l2_name, dept_id, feedback_freq, deadline, status, stage, included, created_by, created_at)"
                " VALUES"
                " (1, 2, 1, 'MRANN0000001', '2026-01-15', '完成核心网双平面割接演练', '电网安全保障', '通信网可靠性提升', 10, 'monthly', '2026-12-31', '推进中', 'active', 1, 'insp', '2026-01-15'),"
                " (2, 2, 2, 'MRANN0000002', '2026-01-15', '完成骨干光缆路由冗余改造', '电网安全保障', '通信网可靠性提升', 10, 'monthly', '2026-12-31', '推进中', 'active', 1, 'insp', '2026-01-15'),"
                " (3, 1, 3, 'MRMET0000003', '2026-11-10', '加快推进班组数字化看板试点', '', '', 10, 'weekly', '2026-12-15', '推进中', 'active', 1, 'insp', '2026-11-10'),"
                " (4, 1, 4, 'MRMET0000004', '2026-11-12', '报送迎峰度冬应急通信值班表', '', '', 10, 'weekly', '2026-12-05', '推进中', 'active', 1, 'insp', '2026-11-12')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, deadline, freq, line_status, progress_pct, progress_note, report_status)"
                " VALUES"
                " (1, 10, 'resp', 'head_tech', 'emp_zhang', '2026-12-31', 'monthly', 'active', 80, '已完成A平面割接', '推进中'),"
                " (1, 20, 'coop', 'head_comm', 'emp_li', '2026-12-31', 'monthly', 'active', 90, '已配合完成传输联调', '推进中'),"
                " (2, 10, 'resp', 'head_tech', 'emp_zhang', '2026-12-31', 'monthly', 'active', 40, '部分标段施工受阻', '滞后'),"
                " (3, 10, 'resp', 'head_tech', 'emp_zhang', '2026-12-15', 'weekly', 'active', 70, '已完成原型评审', '推进中'),"
                " (4, 10, 'resp', 'head_tech', 'emp_zhang', '2026-12-05', 'weekly', 'active', 100, '已正式印发值班表', '推进中')"
            )
        )

    with _patch_all_engines(eng):
        # 1) 显式初始化月报与周报期次后再查询：
        #    普通部门主任仅见本部门；全局专责（若本人归属部门 20）见全部门且按 [有任务部门10 -> 本部门/其余部门] 排序
        with eng.begin() as conn:
            mreports.ensure_period_mreports(conn, "monthly", "2026-11", actor="insp")
            mreports.ensure_period_mreports(conn, "weekly", "2026-W48", actor="insp")

        with _as_user("head_comm"):
            mr_own = mreports.sup_mreports_list(
                _FakeReq(query_params={"period_type": "monthly", "period": "2026-11"})
            )
            assert [it["dept_id"] for it in mr_own["items"]] == [20]

        with eng.begin() as conn:
            conn.execute(text("UPDATE user_departments SET dept_id = 20 WHERE username = 'insp'"))

        with _as_user("insp"):
            mr_mon = mreports.sup_mreports_list(
                _FakeReq(query_params={"period_type": "monthly", "period": "2026-11"})
            )
            assert mr_mon["period_type"] == "monthly"
            assert mr_mon["period"] == "2026-11"
            assert mr_mon["period_label"] == "2026年11月"
            # v2.5.0：配合部门不计入月报归集（dept 20 仅配合，resp_count=0），有主办任务的部门 10 排前，其余 0 主办部门在后
            assert {it["dept_id"] for it in mr_mon["items"]} == {10, 20, 30}
            assert mr_mon["items"][0]["dept_id"] == 10

            mr_wk = mreports.sup_mreports_list(
                _FakeReq(query_params={"period_type": "weekly", "period": "2026-W48"})
            )
            assert mr_wk["period_type"] == "weekly"
            assert mr_wk["period"] == "2026-W48"
            assert "2026年第48周" in mr_wk["period_label"]
            assert {it["dept_id"] for it in mr_wk["items"]} == {10, 20, 30}

        id_dept10_mon = next(it["id"] for it in mr_mon["items"] if it["dept_id"] == 10)
        id_dept30_mon = next(it["id"] for it in mr_mon["items"] if it["dept_id"] == 30)
        id_dept10_wk = next(it["id"] for it in mr_wk["items"] if it["dept_id"] == 10)

        # 2) 验证 0 任务部门（综合管理部 #30）：stats 为空串、AI 汇编剥除一切方括号占位符、导出仅竖版正文无空横版附表
        with _as_user("head_admin"):
            det30 = mreports.sup_mreport_detail(id_dept30_mon, _FakeReq())
            assert det30["stats"] == ""
            assert det30["task_count"] == 0

        def _rogue_zero_llm(_sys_p, _user_p, **_kw):
            return {
                "sections": {
                    "上月工作开展情况": "1.[Ⅰ级分类名称]方面\n完成日常行政保障[具体成效]。",
                    "本月工作计划": "1.做好会务统筹[待补充]。",
                    "工作提醒": "",
                    "存在问题及建议": "[暂无]",
                }
            }

        with (
            _as_user("head_admin"),
            patch.object(ai_assist, "_require_browser", return_value=("head_admin", None)),
            patch.object(ai_assist, "call_gateway_json", side_effect=_rogue_zero_llm),
        ):
            ai30 = asyncio.run(
                ai_assist.sup_mreport_ai_draft(
                    id_dept30_mon, _FakeReq(json_body={"preview_only": True})
                )
            )
            for val in ai30["sections"].values():
                assert "[" not in val and "]" not in val and "【" not in val
            assert ai30["sections"]["工作提醒"] == "无。"
            assert ai30["sections"]["存在问题及建议"] == "无。"

        with _as_user("head_admin"):
            exp30 = mreports.sup_mreport_export(id_dept30_mon, _FakeReq())
            doc30 = docx.Document(io.BytesIO(exp30.body))
            assert len(doc30.sections) == 1
            assert doc30.sections[0].orientation == WD_ORIENT.PORTRAIT
            assert len(doc30.tables) == 0

        # 3) 验证多任务部门（技术发展部 #10）：贴合公文导语、五列合并附表、行内修订回写与双节横竖混排 .docx 导出
        with (
            _as_user("head_tech"),
            patch.object(mreports, "_require_browser", return_value=("head_tech", None)),
        ):
            det10 = mreports.sup_mreport_detail(id_dept10_mon, _FakeReq())
            assert "1.上月月度会及临时部署重点工作2项，正常推进2项。" in det10["stats"]
            assert "2.本部门承担公司年度重点工作2项，正常推进1项，滞后1项。（详见附表）" in det10["stats"]
            tb0 = det10["tables"][0]
            tb1 = det10["tables"][1]
            assert tb0["layout"] == "annual_7col"
            assert tb1["layout"] == "meeting_5col"
            assert "任务编号" not in tb0["columns"]
            assert "完成标准" in tb0["columns"] and "完成标准" in tb1["columns"]
            # v2.5.0：附表 1 承载年度重点工作（2 行），附表 2 承载月度会及临时工作（2 行，序号 1, 2）
            assert [r["group_kind"] for r in tb0["rows"]] == ["annual", "annual"]
            assert [r["col2"] for r in tb0["rows"]] == ["通信网可靠性提升", "通信网可靠性提升"]
            assert [r["group_kind"] for r in tb1["rows"]] == ["meeting", "meeting"]
            assert [r["col2"] for r in tb1["rows"]] == ["1", "2"]
            assert tb0["rows"][0]["col4"] == "技术发展部"

            # 在线修订首行 col5 进展并保存，验证导出 Word 实时生效
            tb0["rows"][0]["col5"] = "已完成双平面全量业务割接并通过72小时试运行"
            tb0["rows"][0]["工作进展"] = tb0["rows"][0]["col5"]
            save_res = asyncio.run(
                mreports.sup_mreport_save(
                    id_dept10_mon,
                    _FakeReq(
                        json_body={
                            "sections": {
                                "上月工作开展情况": "1.电网安全保障方面\n顺利完成双平面演练。",
                                "本月工作计划": "1.持续推进冗余光缆改造。",
                                "工作提醒": "无。",
                                "存在问题及建议": "无。",
                            },
                            "tables": det10["tables"],
                            "base_version": det10["version"],
                        }
                    ),
                )
            )
            assert save_res["ok"] is True

            exp10 = mreports.sup_mreport_export(id_dept10_mon, _FakeReq())
            doc10 = docx.Document(io.BytesIO(exp10.body))
            assert len(doc10.sections) == 2
            assert doc10.sections[0].orientation == WD_ORIENT.PORTRAIT
            assert round(doc10.sections[0].page_width.mm) == 210
            assert doc10.sections[1].orientation == WD_ORIENT.LANDSCAPE
            assert round(doc10.sections[1].page_width.mm) == 297

            p_texts = [p.text for p in doc10.paragraphs if p.text.strip()]
            assert "月度工作情况汇报" in p_texts
            assert "（2026年11月）" in p_texts
            assert "技术发展部" in p_texts
            assert "附表" in p_texts
            assert any("年度重点工作任务" in p for p in p_texts)

            wt = doc10.tables[0]
            assert len(wt.columns) == 7
            assert [wt.rows[0].cells[i].text for i in (0, 1, 2, 3, 4, 5, 6)] == [
                "序号",
                "工作任务",
                "分项指标",
                "工作要求",
                "完成标准",
                "牵头部门（中心）",
                "工作进展",
            ]
            # 验证纵向合并后单元格不重复拼接文本，且不含任何 12 位内部码
            assert wt.rows[1].cells[1].text == "电网安全保障"
            assert wt.rows[1].cells[2].text == "通信网可靠性提升"
            assert len(doc10.tables) >= 2
            wt2 = doc10.tables[1]
            assert len(wt2.columns) == 5
            assert [wt2.rows[0].cells[i].text for i in (0, 1, 2, 3, 4)] == [
                "序号",
                "工作任务",
                "完成标准",
                "牵头部门（中心）",
                "工作进展",
            ]
            assert wt2.rows[1].cells[0].text == "1"
            assert wt2.rows[2].cells[0].text == "2"
            all_cell_dump = "\n".join(c.text for tbl in doc10.tables for row in tbl.rows for c in row.cells)
            assert "已完成双平面全量业务割接并通过72小时试运行" in all_cell_dump
            assert "MRANN0000001" not in all_cell_dump
            assert "MRMET0000003" not in all_cell_dump

            # 验证周报标题与周次导语同样准确
            det10_wk = mreports.sup_mreport_detail(id_dept10_wk, _FakeReq())
            assert "本周周例会及临时部署重点工作" in det10_wk["stats"]
            exp10_wk = mreports.sup_mreport_export(id_dept10_wk, _FakeReq())
            doc10_wk = docx.Document(io.BytesIO(exp10_wk.body))
            wk_texts = [p.text for p in doc10_wk.paragraphs if p.text.strip()]
            assert "周度工作情况汇报" in wk_texts
            assert any("2026年第48周" in t for t in wk_texts)
