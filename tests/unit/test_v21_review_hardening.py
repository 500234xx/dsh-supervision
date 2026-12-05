"""复审 P0/P1/P2 加固回归单测：
1. P0 #9 唯一「已办结 / 超期 / 协办滞后」权威口径（evaluate_task_state、/tasks、/cockpit/dataset、前端 status.js 100% 一致）；
2. P0 #10 离线 Dockerfile 构建参数与 start.sh 清理老旧 0017 兼容；
3. P1 #4 auth_org 权限读取 DB 异常 Fail-Loud 抛 HTTP 503（不再静默返回 False / 空集合）；
4. P1 全景督办台 /tasks 汇总与驾驶舱 excluded_count 对齐；
5. P1 智能问数筛选 0 命中绝不回退全量台账 + 按时反馈率分母为 0 返回 None；
6. P1 附件校验（数量/大小上限、非法 Base64 返 400、废除旧字段）；
7. P1 任务列表权限判定消除 N+1 查询；
8. P1 可配置组织名、部门简称词典与类别配置归类（零硬编码真实组织名/业务枚举）。
"""

from __future__ import annotations

import asyncio
import base64
import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://127.0.0.1:59997/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "http://127.0.0.1:31081")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "test-sup-hardening-tok")
os.environ.setdefault("DSH_PLATFORM_SECRET", "test-sup-hardening-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app import auth_org, cockpit, doc_extract, mreports, task_actions, tasks_flow  # noqa: E402


class _FakeReq:
    def __init__(self, *, query_params=None, json_body=None, headers=None):
        self.query_params = query_params or {}
        self._json = json_body
        self.headers = headers or {"origin": "http://127.0.0.1:31081"}
        self.cookies = {}

    async def json(self):
        if self._json is None:
            raise ValueError("empty json")
        return self._json


def _make_engine():
    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT)"))
        conn.execute(text("CREATE TABLE platform_roles (role TEXT, username TEXT)"))
        conn.execute(text("CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT, enabled BOOLEAN DEFAULT 1, company_name TEXT DEFAULT '', sort_no INTEGER DEFAULT 1)"))
        conn.execute(text("CREATE TABLE user_departments (username TEXT, dept_id INTEGER)"))
        conn.execute(text("CREATE TABLE dept_roles (dept_id INTEGER, role TEXT, username TEXT)"))
        conn.execute(text("CREATE TABLE sup_members (username TEXT PRIMARY KEY, display_name TEXT DEFAULT '', unit_tag TEXT DEFAULT '', dept_tag TEXT DEFAULT '', roles TEXT DEFAULT '[]', updated_by TEXT DEFAULT '', updated_at TEXT DEFAULT '')"))
        conn.execute(text("CREATE TABLE sup_categories (id INTEGER PRIMARY KEY, name TEXT, code TEXT, enabled BOOLEAN DEFAULT 1, sort_no INTEGER DEFAULT 1, in_cockpit_chart BOOLEAN DEFAULT 1, config TEXT DEFAULT '{}')"))
        conn.execute(text("CREATE TABLE sup_l1_l2_dict (id INTEGER PRIMARY KEY AUTOINCREMENT, l1_name TEXT, l2_name TEXT, l3_name TEXT DEFAULT '', sort_no INTEGER DEFAULT 1, created_by TEXT DEFAULT '', updated_at TEXT DEFAULT '')"))
        conn.execute(text(
            "CREATE TABLE sup_tasks ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, seq INTEGER, seq_no INTEGER,"
            " code TEXT, assign_date TEXT, title TEXT, l1_name TEXT, l2_name TEXT, l3_name TEXT,"
            " classify TEXT, extra TEXT DEFAULT '{}', dept_id INTEGER, dept_admin TEXT, dept_head TEXT,"
            " lead_leader TEXT, issue_leader TEXT, issue_leaders TEXT, lead_eq_issue BOOLEAN,"
            " principal TEXT, executor TEXT, accept_criteria TEXT, feedback_freq TEXT,"
            " deadline TEXT, progress TEXT, progress_pct REAL, coop_progress_pct REAL,"
            " overdue_resp_depts TEXT, coop_lag_depts TEXT, status TEXT, stage TEXT, score TEXT,"
            " included BOOLEAN DEFAULT 1, remark TEXT, created_by TEXT, created_at TEXT,"
            " activated_at TEXT, archived_at TEXT)"
        ))
        conn.execute(text(
            "CREATE TABLE sup_task_depts ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER, kind TEXT,"
            " dept_admin TEXT, supervisor_head TEXT, dept_head TEXT, lead_leader TEXT, lead_leaders TEXT,"
            " executor TEXT, standard TEXT, accept_criteria TEXT, deadline TEXT, freq TEXT,"
            " line_status TEXT, progress_pct REAL, progress_note TEXT, report_status TEXT, score TEXT)"
        ))
        conn.execute(text(
            "CREATE TABLE sup_reports ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
            " period_kind TEXT, period_start TEXT, period_end TEXT, status TEXT, late BOOLEAN DEFAULT 0,"
            " report_status TEXT, progress_note TEXT, progress_pct REAL, delay_note TEXT,"
            " offline_reported BOOLEAN DEFAULT 0, no_progress BOOLEAN DEFAULT 0,"
            " submitted_by TEXT, submitted_at TEXT)"
        ))
        conn.execute(text("CREATE TABLE sup_report_checks (id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER, task_id INTEGER, has_issue BOOLEAN DEFAULT 0)"))
        conn.execute(text("CREATE TABLE sup_steps (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, stage TEXT, report_id INTEGER, dept_id INTEGER, step_group TEXT, round INTEGER, step_no INTEGER, role TEXT, approver TEXT, kind TEXT, status TEXT)"))
        conn.execute(text("CREATE TABLE sup_directives (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT, role TEXT, text TEXT, created_at TEXT)"))
        conn.execute(text("CREATE TABLE sup_directive_targets (directive_id INTEGER, username TEXT, target_role TEXT, acked_at TEXT)"))
        conn.execute(text("CREATE TABLE sup_attachments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, task_code TEXT, entity_type TEXT, entity_id INTEGER, file_name TEXT, mime_type TEXT, file_size INTEGER, file_data TEXT, uploaded_by TEXT, created_at TEXT)"))
        conn.execute(text("CREATE TABLE sup_mreport_issues (id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, template_id INTEGER, created_by TEXT, created_at TEXT)"))
        conn.execute(text("CREATE TABLE sup_mreports (id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER, status TEXT, urged_at TEXT, submitted_by TEXT, submitted_at TEXT, sections TEXT, tables TEXT, created_at TEXT)"))
        conn.execute(text("INSERT INTO platform_roles VALUES ('inspector', 'insp')"))
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (10, '技术发展部', 1), (20, '安全监察部', 1)"))
        conn.execute(text("INSERT INTO user_departments VALUES ('emp1', 10)"))
        conn.execute(text(
            "INSERT INTO sup_categories (id, name, code, enabled, sort_no, in_cockpit_chart, config) VALUES"
            " (1, '周月会部署任务', 'ZYH', 1, 1, 1, '{\"mreport_group\":\"meeting\"}'),"
            " (2, '年度目标任务', 'NDMB', 1, 2, 1, '{\"mreport_group\":\"annual\",\"keywords\":[\"年度指标\"]}')"
        ))
    return eng


def test_p0_9_unified_done_overdue_coop_lag_across_backend_and_frontend():
    """唯一口径：progress_pct=100 但 stage!='archived' 时，后端 /tasks、驾驶舱与前端 status.js 均判 done=False。"""
    eng = _make_engine()
    sim_today = datetime.date(2026, 12, 1)
    with eng.begin() as conn:
        # 任务 1：active + progress_pct=100 + status='已完成' + 主办超期 + 协办滞后（尚未归档，绝不可前端私判 done）
        conn.execute(text(
            "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, dept_id,"
            " deadline, progress_pct, status, stage, included, created_by)"
            " VALUES (1, 1, 1, 1, 'GUNIT0000001', '2026-11-01', '未归档但填报100%事项', 10,"
            " '2026-11-20', 100.0, '已完成', 'active', 1, 'insp')"
        ))
        conn.execute(text(
            "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, deadline, freq, line_status, progress_pct, report_status)"
            " VALUES"
            " (1, 10, 'resp', 'emp1', '2026-11-20', 'weekly', 'active', 100.0, '已完成'),"
            " (1, 20, 'coop', 'emp2', '2026-11-25', 'weekly', 'active', 50.0, '推进中')"
        ))
        # 任务 2：included=0（验证 /tasks summary 与 cockpit excluded_count 一致）
        conn.execute(text(
            "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, dept_id,"
            " deadline, progress_pct, status, stage, included, created_by)"
            " VALUES (2, 1, 2, 2, 'GUNIT0000002', '2026-11-01', '未计入统计事项', 10,"
            " '2026-12-20', 20.0, '推进中', 'active', 0, 'insp')"
        ))
        conn.execute(text(
            "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, deadline, freq, line_status, progress_pct, report_status)"
            " VALUES (2, 10, 'resp', 'emp1', '2026-12-20', 'weekly', 'active', 20.0, '推进中')"
        ))

    with (
        patch.object(auth_org, "engine", eng),
        patch.object(cockpit, "engine", eng),
        patch.object(tasks_flow, "engine", eng),
        patch.object(auth_org, "_platform_directory", return_value={"users": [], "orgs": [], "companies": []}),
        patch.object(auth_org, "_is_admin", return_value=False),
        patch.object(auth_org, "_identify", return_value=("insp", "browser")),
        patch.object(tasks_flow, "today_cn", return_value=sim_today),
        patch.object(cockpit, "today_cn", return_value=sim_today),
        patch.object(task_actions, "today_cn", return_value=sim_today),
    ):
        ledger_res = tasks_flow.sup_tasks(_FakeReq())
        assert ledger_res["summary"] == {"total": 2, "included": 1, "excluded": 1}
        t1_ledger = next(t for t in ledger_res["tasks"] if t["id"] == 1)
        assert t1_ledger["done"] is False
        assert t1_ledger["overdue"] is True
        assert t1_ledger["coop_lag"] is True
        assert t1_ledger["overdue_resp_depts"] == ["技术发展部"]
        assert t1_ledger["coop_lag_depts"] == ["安全监察部"]

        ck_res = cockpit.sup_cockpit_dataset(_FakeReq())
        assert ck_res["excluded_count"] == 1
        assert len(ck_res["tasks"]) == 1
        t1_ck = ck_res["tasks"][0]
        assert (t1_ck["done"], t1_ck["overdue"], t1_ck["coop_lag"]) == (False, True, True)
        assert ck_res["metrics"]["on_time_rate"] is None
        assert ck_res["health"]["on_time_rate"] is None

    # 校验前端 status.js 严禁凭 progress_pct>=100 / status==='已完成' 推断 done
    node_bin = shutil.which("node")
    assert node_bin
    status_uri = (REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "lib" / "status.js").as_uri()
    js = f"""
import assert from 'node:assert/strict';
const st = await import({json.dumps(status_uri)});
const active100 = {{
  stage: 'active', status: '已完成', progress_pct: 100,
  done: false, overdue: true, coop_lag: true,
  overdue_resp_depts: ['技术发展部'], coop_lag_depts: ['安全监察部'],
}};
assert.equal(st.isTaskEffectivelyDone(active100), false);
assert.equal(st.isTaskRespOverdue(active100), true);
assert.equal(st.isTaskCoopLag(active100), true);
assert.deepEqual(st.getActiveCoopLagDepts(active100), ['安全监察部']);
const archived = {{ stage: 'archived', done: true, overdue: false, coop_lag: false }};
assert.equal(st.isTaskEffectivelyDone(archived), true);
assert.equal(st.isTaskRespOverdue(archived), false);
"""
    proc = subprocess.run([node_bin, "--input-type=module", "-e", js], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_p0_10_offline_dockerfile_and_no_0017_stamp():
    dockerfile = (REPO_ROOT / "service" / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG APP_BASE_IMAGE=dsh-web-platform:local" in dockerfile
    assert "ARG PIP_INDEX_URL" in dockerfile
    assert "ARG PIP_TRUSTED_HOST" in dockerfile
    start_sh = (REPO_ROOT / "service" / "start.sh").read_text(encoding="utf-8")
    assert "stamp 0017" not in start_sh


def test_p1_4_auth_org_db_errors_fail_loud_503():
    """权限数据库读取异常必须抛 HTTP 503，绝不静默返回 False 或空集合。"""
    class _BrokenEngine:
        def connect(self):
            raise RuntimeError("simulated DB outage")

    with patch.object(auth_org, "engine", _BrokenEngine()):
        for fn in (
            auth_org._get_member_only_access,
            auth_org._load_sup_members_map,
            auth_org._sup_admins,
            auth_org._inspectors,
            auth_org._get_leader_policy,
            lambda: auth_org._is_principal("alice"),
        ):
            with pytest.raises(HTTPException) as exc_info:
                fn()
            assert exc_info.value.status_code == 503


def test_p1_cockpit_qa_zero_match_never_falls_back_to_full_ledger():
    """智能问数筛选命中 0 项时，必须传空集合并标记 zero_match=True，绝不回退全量台账。"""
    eng = _make_engine()
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, dept_id,"
            " deadline, status, stage, included, created_by)"
            " VALUES (1, 1, 1, 1, 'GQA000000001', '2026-11-01', '正常推进事项', 10,"
            " '2027-01-31', '推进中', 'active', 1, 'insp')"
        ))
        conn.execute(text(
            "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, deadline, freq, line_status, report_status)"
            " VALUES (1, 10, 'resp', 'emp1', '2027-01-31', 'weekly', 'active', '推进中')"
        ))

    captured = {}

    def _fake_llm(sys_prompt, user_payload, **_kw):
        captured["sys"] = sys_prompt
        captured["payload"] = json.loads(user_payload)
        return {"answer": "当前筛选条件下命中 0 项超期事项。", "cited_codes": []}

    with (
        patch.object(auth_org, "engine", eng),
        patch.object(cockpit, "engine", eng),
        patch.object(tasks_flow, "engine", eng),
        patch.object(auth_org, "_platform_directory", return_value={"users": [], "orgs": [], "companies": []}),
        patch.object(auth_org, "_is_admin", return_value=False),
        patch.object(auth_org, "_identify", return_value=("insp", "browser")),
        patch.object(cockpit, "call_gateway_json", side_effect=_fake_llm),
        patch.dict(os.environ, {"DSH_ORG_NAME": "测试示例公司"}),
    ):
        res = asyncio.run(cockpit.sup_cockpit_qa(_FakeReq(json_body={"question": "有哪些超期任务？"})))
        assert res["matched_count"] == 0
        assert res["filter_applied"] is True
        assert captured["payload"]["ledger_tasks"] == []
        assert captured["payload"]["summary"]["zero_match"] is True
        assert captured["payload"]["summary"]["matched_filter_tasks"] == 0
        assert "测试示例公司" in captured["sys"]
        assert "国网信通公司" not in captured["sys"]


def test_p1_attachments_validation_and_env_timeouts(monkeypatch):
    """附件数量/单文件大小限制、非法 base64 抛 400（零脏数据）、废除旧字段、doc_extract 超时外置。"""
    eng = _make_engine()
    monkeypatch.setenv("DSH_SUP_ATTACHMENT_MAX_FILES", "1")
    monkeypatch.setenv("DSH_SUP_ATTACHMENT_MAX_BYTES", "10")

    with eng.begin() as conn:
        # 1) 非法 base64 立即抛 400，且不落库
        with pytest.raises(HTTPException) as bad_b64:
            tasks_flow._save_attachments(
                conn,
                task_id=1,
                task_code="GATT00000001",
                entity_type="report",
                entity_id=1,
                attachments=[{"file_name": "a.txt", "file_data": "!!!not-base64!!!"}],
                uploaded_by="emp1",
            )
        assert bad_b64.value.status_code == 400
        assert conn.execute(text("SELECT COUNT(*) FROM sup_attachments")).scalar() == 0

        # 2) 超数量上限抛 400
        good_b64 = base64.b64encode(b"12345").decode("ascii")
        with pytest.raises(HTTPException) as too_many:
            tasks_flow._save_attachments(
                conn,
                task_id=1,
                task_code="GATT00000001",
                entity_type="report",
                entity_id=1,
                attachments=[
                    {"file_name": "a.txt", "file_data": good_b64},
                    {"file_name": "b.txt", "file_data": good_b64},
                ],
                uploaded_by="emp1",
            )
        assert too_many.value.status_code == 400

        # 3) 超单文件字节上限抛 413
        big_b64 = base64.b64encode(b"0123456789ABCDEF").decode("ascii")
        with pytest.raises(HTTPException) as too_big:
            tasks_flow._save_attachments(
                conn,
                task_id=1,
                task_code="GATT00000001",
                entity_type="report",
                entity_id=1,
                attachments=[{"file_name": "big.bin", "file_data": big_b64}],
                uploaded_by="emp1",
            )
        assert too_big.value.status_code == 413

        # 4) 仅含已废弃 data_base64/filename 不再被接受
        saved_legacy = tasks_flow._save_attachments(
            conn,
            task_id=1,
            task_code="GATT00000001",
            entity_type="report",
            entity_id=1,
            attachments=[{"filename": "old.txt", "data_base64": good_b64}],
            uploaded_by="emp1",
        )
        assert saved_legacy == []

    monkeypatch.setenv("DSH_DOC_EXTRACT_TIMEOUT", "42")
    monkeypatch.setenv("DSH_DOC_CONVERT_TIMEOUT", "77")
    monkeypatch.setenv("DSH_VISION_OCR_TIMEOUT", "55")
    assert doc_extract._env_timeout("DSH_DOC_EXTRACT_TIMEOUT", 90.0) == 42.0
    assert doc_extract._env_timeout("DSH_DOC_CONVERT_TIMEOUT", 120.0) == 77.0
    assert doc_extract._env_timeout("DSH_VISION_OCR_TIMEOUT", 90.0) == 55.0


def test_p1_sup_tasks_no_n_plus_1_visibility_queries():
    """任务列表权限判定只预计算一次用户角色/部门/策略，不随任务数 N 线性增长。"""
    eng = _make_engine()
    with eng.begin() as conn:
        for i in range(1, 11):
            conn.execute(text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, dept_id,"
                " deadline, status, stage, included, created_by)"
                " VALUES (:i, 1, :i, :i, :c, '2026-11-01', :t, 10, '2026-12-31', '推进中', 'active', 1, 'insp')"
            ), {"i": i, "c": f"GNPLUS0000{i:02d}", "t": f"事项 {i}"})
            conn.execute(text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, deadline, freq, line_status, report_status)"
                " VALUES (:i, 10, 'resp', 'emp1', '2026-12-31', 'weekly', 'active', '推进中')"
            ), {"i": i})

    calls = {"leader_depts": 0, "member_depts": 0, "leader_policy": 0}
    orig_ldr = tasks_flow._my_leader_depts
    orig_mem = tasks_flow._user_member_depts
    orig_pol = tasks_flow._get_leader_policy

    def _wrap_ldr(u):
        calls["leader_depts"] += 1
        return orig_ldr(u)

    def _wrap_mem(u):
        calls["member_depts"] += 1
        return orig_mem(u)

    def _wrap_pol(*a, **kw):
        calls["leader_policy"] += 1
        return orig_pol(*a, **kw)

    with (
        patch.object(auth_org, "engine", eng),
        patch.object(tasks_flow, "engine", eng),
        patch.object(auth_org, "_platform_directory", return_value={"users": [], "orgs": [], "companies": []}),
        patch.object(auth_org, "_is_admin", return_value=False),
        patch.object(auth_org, "_identify", return_value=("emp1", "browser")),
        patch.object(tasks_flow, "_my_leader_depts", side_effect=_wrap_ldr),
        patch.object(tasks_flow, "_user_member_depts", side_effect=_wrap_mem),
        patch.object(tasks_flow, "_get_leader_policy", side_effect=_wrap_pol),
    ):
        res = tasks_flow.sup_tasks(_FakeReq())
        assert len(res["tasks"]) == 10
        assert calls["leader_depts"] == 1
        assert calls["member_depts"] == 1
        assert calls["leader_policy"] == 1


def test_p1_dynamic_dept_abbrev_and_category_group_classification(monkeypatch):
    """部门简称与周月报类别归组支持动态配置与 code 判定，无硬编码组织名依赖。"""
    monkeypatch.setenv("DSH_SUP_DEPT_ABBREV_MAP", json.dumps({"新简部": "新型业务部门"}, ensure_ascii=False))
    monkeypatch.setenv("DSH_SUP_DEPT_SHORT_MAP", json.dumps({"新型业务部门": "新简部"}, ensure_ascii=False))
    eng = _make_engine()
    with patch.object(tasks_flow, "engine", eng):
        assert tasks_flow.shorten_dept_name("新型业务部门") == "新简部"
        ids, bad = tasks_flow.resolve_dept_names(["新简部"], [{"id": 99, "name": "新型业务部门", "enabled": True}])
        assert ids == [99] and bad == []

    assert mreports._classify_branch_group_kind("CUSTOM_A", {"mreport_group": "annual"}, "") == "annual"
    assert mreports._classify_branch_group_kind("CUSTOM_B", {"mreport_group": "meeting"}, "某大类") == "meeting"
    assert mreports._classify_branch_group_kind("NDMB", {}, "") == "annual"
    assert mreports._classify_branch_group_kind("ZYH", {}, "") == "meeting"
