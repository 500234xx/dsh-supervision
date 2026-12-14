"""督办 v2.5.0 全量核心业务与底座协同契约单测（14列台账修订与一键回滚、年度任务直入常态+定向发起填报、隐式日历、去配合流转、下达要求收窄、直接归档、纯月报与 ADR 0010 Univer 协同降级）。"""

from __future__ import annotations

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
import openpyxl
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool

os.environ.setdefault("JUPYTERHUB_API_URL", "http://127.0.0.1:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "http://testserver")
os.environ.setdefault("DSH_APP_DB_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUP_DB_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:8088")
os.environ.setdefault("DSH_OPEN_API_URL", "http://127.0.0.1:8088/api/open/v1")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from app import (  # noqa: E402
    ai_assist,
    auth_org,
    ledger_sync,
    main,
    mreport_collab,
    reports,
    tasks_flow,
)


def _load_migration(prefix: str, alias: str):
    versions_dir = SERVICE_DIR / "alembic" / "versions"
    matches = sorted(versions_dir.glob(f"{prefix}_*.py"))
    assert matches, f"缺少 Alembic {prefix} 迁移脚本"
    spec = importlib.util.spec_from_file_location(alias, matches[0])
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_v25_engine(*, run_0034: bool = True):
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-06-15T10:00:00+08:00")

    mig_0031 = _load_migration("0031", "mig_0031_v25")
    mig_0032 = _load_migration("0032", "mig_0032_v25")
    mig_0033 = _load_migration("0033", "mig_0033_v25")
    mig_0034 = _load_migration("0034", "mig_0034_v25")

    with eng.begin() as conn:
        conn.connection.executescript(
            """
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                enabled BOOLEAN DEFAULT 1,
                company_id TEXT DEFAULT '',
                company_name TEXT DEFAULT '',
                isc_org_id TEXT DEFAULT '',
                isc_org_path TEXT DEFAULT '',
                parent_id INTEGER,
                sort_no INTEGER DEFAULT 1
            );
            CREATE TABLE dept_roles (
                dept_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                username TEXT NOT NULL,
                PRIMARY KEY (dept_id, role)
            );
            CREATE TABLE user_departments (
                username TEXT PRIMARY KEY,
                dept_id INTEGER NOT NULL
            );
            CREATE TABLE platform_roles (
                role TEXT NOT NULL,
                username TEXT NOT NULL,
                PRIMARY KEY (role, username)
            );
            CREATE TABLE sup_members (
                username TEXT PRIMARY KEY,
                display_name TEXT NOT NULL DEFAULT '',
                unit_tag TEXT NOT NULL DEFAULT '',
                dept_tag TEXT NOT NULL DEFAULT '',
                roles TEXT NOT NULL DEFAULT '[]',
                updated_by TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sup_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT '',
                updated_by TEXT,
                updated_at TEXT
            );
            CREATE TABLE sup_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL UNIQUE,
                builtin BOOLEAN DEFAULT 0,
                sort_no INTEGER DEFAULT 1,
                enabled BOOLEAN DEFAULT 1,
                in_cockpit_chart BOOLEAN DEFAULT 1,
                cockpit_collapse BOOLEAN DEFAULT 0,
                config TEXT NOT NULL DEFAULT '{}',
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_l1_l2_dict (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                l1_name TEXT NOT NULL,
                l2_name TEXT NOT NULL,
                l3_name TEXT NOT NULL DEFAULT '',
                sort_no INTEGER DEFAULT 1,
                enabled BOOLEAN DEFAULT 1,
                created_by TEXT DEFAULT '',
                updated_at TEXT DEFAULT '',
                created_at TEXT DEFAULT '',
                UNIQUE (l1_name, l2_name, l3_name)
            );
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                seq INTEGER DEFAULT 0,
                seq_no INTEGER DEFAULT 0,
                code TEXT NOT NULL UNIQUE,
                assign_date TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                l1_name TEXT NOT NULL DEFAULT '',
                l2_name TEXT NOT NULL DEFAULT '',
                l3_name TEXT NOT NULL DEFAULT '',
                classify TEXT NOT NULL DEFAULT '[]',
                extra TEXT NOT NULL DEFAULT '{}',
                dept_id INTEGER,
                dept_admin TEXT,
                dept_head TEXT,
                lead_leader TEXT,
                issue_leader TEXT,
                issue_leaders TEXT NOT NULL DEFAULT '[]',
                lead_eq_issue BOOLEAN DEFAULT 0,
                principal TEXT,
                executor TEXT,
                accept_criteria TEXT NOT NULL DEFAULT '',
                feedback_freq TEXT NOT NULL DEFAULT 'weekly',
                deadline TEXT NOT NULL DEFAULT '',
                progress TEXT NOT NULL DEFAULT '',
                progress_pct REAL,
                coop_progress_pct REAL,
                overdue_resp_depts TEXT NOT NULL DEFAULT '[]',
                coop_lag_depts TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT '推进中',
                stage TEXT NOT NULL DEFAULT 'pending_accept',
                score TEXT NOT NULL DEFAULT '',
                included BOOLEAN DEFAULT 1,
                remark TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT '',
                activated_at TEXT,
                archived_at TEXT
            );
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'resp',
                dept_admin TEXT,
                supervisor_head TEXT,
                dept_head TEXT,
                lead_leader TEXT,
                lead_leaders TEXT NOT NULL DEFAULT '[]',
                executor TEXT,
                standard TEXT NOT NULL DEFAULT '',
                accept_criteria TEXT NOT NULL DEFAULT '',
                deadline TEXT NOT NULL DEFAULT '',
                freq TEXT NOT NULL DEFAULT 'weekly',
                feedback_freq TEXT NOT NULL DEFAULT 'weekly',
                progress_pct REAL,
                progress_note TEXT NOT NULL DEFAULT '',
                report_status TEXT NOT NULL DEFAULT '推进中',
                status TEXT NOT NULL DEFAULT 'active',
                line_status TEXT NOT NULL DEFAULT 'pending_assign',
                score TEXT,
                assigned_at TEXT,
                plan_submitted_at TEXT,
                acked_at TEXT,
                acked_by TEXT
            );
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                stage TEXT NOT NULL,
                report_id INTEGER,
                dept_id INTEGER,
                step_group TEXT NOT NULL DEFAULT 'branch',
                round INTEGER NOT NULL DEFAULT 1,
                step_no INTEGER NOT NULL DEFAULT 1,
                role TEXT NOT NULL,
                approver TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'approve',
                status TEXT NOT NULL DEFAULT 'pending',
                score TEXT,
                comment TEXT NOT NULL DEFAULT '',
                acted_at TEXT,
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                period_kind TEXT NOT NULL DEFAULT 'weekly',
                period_start TEXT NOT NULL DEFAULT '',
                period_end TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open',
                late BOOLEAN DEFAULT 0,
                report_status TEXT DEFAULT '',
                progress_note TEXT DEFAULT '',
                progress_pct REAL,
                completed_date TEXT NOT NULL DEFAULT '',
                delay_note TEXT NOT NULL DEFAULT '',
                offline_reported BOOLEAN DEFAULT 0,
                no_progress BOOLEAN DEFAULT 0,
                submitted_by TEXT,
                submitted_at TEXT,
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                report_id INTEGER NOT NULL,
                has_issue BOOLEAN DEFAULT 0,
                category TEXT DEFAULT '',
                opinion TEXT DEFAULT '',
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                task_code TEXT NOT NULL DEFAULT '',
                entity_type TEXT NOT NULL DEFAULT 'report',
                entity_id INTEGER NOT NULL DEFAULT 0,
                file_name TEXT NOT NULL,
                mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
                file_size INTEGER DEFAULT 0,
                file_data TEXT NOT NULL DEFAULT '',
                uploaded_by TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sup_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'lead_leader',
                text TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sup_directive_targets (
                directive_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                target_role TEXT NOT NULL,
                acked_at TEXT,
                PRIMARY KEY (directive_id, username)
            );
            CREATE TABLE sup_return_notices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER,
                ref_stage TEXT NOT NULL DEFAULT '',
                actor TEXT NOT NULL DEFAULT '',
                recipient TEXT NOT NULL,
                comment TEXT NOT NULL DEFAULT '',
                acked_at TEXT,
                created_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_a TEXT NOT NULL,
                code_b TEXT NOT NULL,
                relation TEXT NOT NULL DEFAULT 'equal',
                reason TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sup_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                new_criteria TEXT,
                new_deadline TEXT,
                new_freq TEXT,
                reason TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'flow',
                submitted_by TEXT,
                submitted_at TEXT,
                decided_at TEXT
            );
            CREATE TABLE sup_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                file_name TEXT DEFAULT '',
                file_data TEXT,
                status TEXT NOT NULL DEFAULT 'flow',
                created_by TEXT DEFAULT '',
                created_at TEXT DEFAULT '',
                decided_at TEXT
            );
            CREATE TABLE sup_leader_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                target_leaders TEXT NOT NULL DEFAULT '[]',
                summary TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                reply_comment TEXT NOT NULL DEFAULT '',
                replied_by TEXT,
                replied_at TEXT,
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                filename TEXT NOT NULL DEFAULT '',
                text TEXT NOT NULL DEFAULT '',
                normalized TEXT NOT NULL DEFAULT '{}',
                candidates TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending',
                created_by TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sup_mreport_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dept_id INTEGER,
                name TEXT NOT NULL DEFAULT '默认模板',
                period_type TEXT NOT NULL DEFAULT 'monthly',
                config TEXT NOT NULL DEFAULT '{}',
                sections TEXT NOT NULL DEFAULT '[]',
                enabled BOOLEAN DEFAULT 1,
                created_by TEXT DEFAULT 'system',
                created_at TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                period_type TEXT NOT NULL DEFAULT 'monthly',
                month TEXT NOT NULL,
                template_id INTEGER,
                opened_by TEXT DEFAULT 'system',
                created_at TEXT DEFAULT '',
                UNIQUE (period_type, month)
            );
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                sections TEXT NOT NULL DEFAULT '{}',
                tables TEXT NOT NULL DEFAULT '[]',
                tasks_snapshot TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'draft',
                submitted_by TEXT,
                submitted_at TEXT,
                approved_by TEXT,
                approved_at TEXT,
                urged_at TEXT,
                locked_by TEXT,
                locked_at TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                updated_by TEXT DEFAULT '',
                updated_at TEXT DEFAULT '',
                reject_reason TEXT,
                created_at TEXT DEFAULT ''
            );
            """
        )
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0031.upgrade()
            mig_0032.upgrade()
            mig_0033.upgrade()
            if run_0034:
                mig_0034.upgrade()
        conn.execute(
            text(
                "INSERT INTO departments (id, name, enabled, sort_no) VALUES"
                " (10, '技术发展部', 1, 1),"
                " (20, '数据中心', 1, 2),"
                " (30, '综合管理部', 1, 3)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO dept_roles (dept_id, role, username) VALUES"
                " (10, 'head', 'duanli'), (10, 'admin', 'hedong'), (10, 'leader', 'daicheng'),"
                " (20, 'head', 'wangjizhe'), (20, 'admin', 'chenlu'), (20, 'leader', 'zhengyuanbing'),"
                " (30, 'head', 'moting'), (30, 'leader', 'daicheng')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO user_departments (username, dept_id) VALUES"
                " ('duanli', 10), ('hedong', 10), ('caowenzhong', 10),"
                " ('wangjizhe', 20), ('chenlu', 20),"
                " ('moting', 30), ('yikedeng', 30)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO platform_roles (role, username) VALUES"
                " ('inspector', 'yikedeng'), ('leader', 'daicheng'), ('leader', 'zhengyuanbing'),"
                " ('principal', 'zhangjinming')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_categories (id, code, name, sort_no, enabled, cockpit_collapse, config) VALUES"
                " (1, 'ZYH', '周月会部署任务', 1, 1, 0, :c1),"
                " (2, 'NDMB', '年度目标任务', 2, 1, 1, :c2)"
            ),
            {
                "c1": json.dumps({"default_freq": "weekly", "mreport_group": "meeting", "fields": {}}, ensure_ascii=False),
                "c2": json.dumps({"default_freq": "quarterly", "mreport_group": "annual", "fields": {}}, ensure_ascii=False),
            },
        )
    return eng


def test_v25_alembic_0034_idempotent_upgrade_downgrade():
    """验证 Alembic 0034 幂等升级、降级、再升级全周期无错。"""
    eng = _make_v25_engine(run_0034=False)
    mig_0034 = _load_migration("0034", "mig_0034_cycle")
    assert mig_0034.revision == "0034"
    assert mig_0034.down_revision == "0033"
    with eng.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0034.upgrade()
            mig_0034.upgrade()  # 幂等二跑
        insp = sa.inspect(conn)
        assert "item_seq" in {c["name"] for c in insp.get_columns("sup_tasks")}
        assert "soft_deleted" in {c["name"] for c in insp.get_columns("sup_tasks")}
        assert "collab_id" in {c["name"] for c in insp.get_columns("sup_mreports")}
        assert "closed" in {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        assert insp.has_table("sup_ledger_revisions")
        with Operations.context(ctx):
            mig_0034.downgrade()
        insp2 = sa.inspect(conn)
        assert not insp2.has_table("sup_ledger_revisions")
        with Operations.context(ctx):
            mig_0034.upgrade()
        assert sa.inspect(conn).has_table("sup_ledger_revisions")


_FAKE_USERS = [
    {"username": "yikedeng", "real_name": "伊可登", "display_name": "伊可登", "authorized": True, "in_scope": True},
    {"username": "daicheng", "real_name": "戴诚", "display_name": "戴诚", "authorized": True, "in_scope": True},
    {"username": "zhengyuanbing", "real_name": "郑元兵", "display_name": "郑元兵", "authorized": True, "in_scope": True},
    {"username": "zhangjinming", "real_name": "张津铭", "display_name": "张津铭", "authorized": True, "in_scope": True},
    {"username": "duanli", "real_name": "段莉", "display_name": "段莉", "authorized": True, "in_scope": True},
    {"username": "hedong", "real_name": "何东", "display_name": "何东", "authorized": True, "in_scope": True},
    {"username": "caowenzhong", "real_name": "曹文中", "display_name": "曹文中", "authorized": True, "in_scope": True},
    {"username": "wangjizhe", "real_name": "王吉哲", "display_name": "王吉哲", "authorized": True, "in_scope": True},
    {"username": "chenlu", "real_name": "陈露", "display_name": "陈露", "authorized": True, "in_scope": True},
    {"username": "moting", "real_name": "莫婷", "display_name": "莫婷", "authorized": True, "in_scope": True},
]


def _browser_headers(user: str) -> dict[str, str]:
    pub_origin = auth_org.PUBLIC_ORIGIN or "http://testserver"
    token = auth_org.signer.dumps({"u": user})
    return {
        "Origin": pub_origin,
        "Referer": f"{pub_origin}/user/{user}/",
        "Cookie": f"{auth_org.SESSION_COOKIE}={token}",
    }


def _patch_env(eng, fixed_date: datetime.date = datetime.date(2026, 6, 15)):
    stack = ExitStack()
    for mod_name, mod_obj in list(sys.modules.items()):
        if (mod_name == "app" or mod_name.startswith("app.")) and mod_obj is not None:
            if hasattr(mod_obj, "engine"):
                stack.enter_context(patch.object(mod_obj, "engine", eng))
            if hasattr(mod_obj, "today_cn"):
                stack.enter_context(patch.object(mod_obj, "today_cn", return_value=fixed_date))
    stack.enter_context(patch.object(auth_org, "IS_MANAGED_APP", False))
    stack.enter_context(patch.object(auth_org, "_is_admin", return_value=False))
    stack.enter_context(
        patch.object(auth_org, "_platform_directory", return_value={"orgs": [], "users": list(_FAKE_USERS)})
    )
    stack.enter_context(patch.object(reports, "_run_qc_jobs_async", lambda jobs: None))
    return stack


def test_v25_flex_dates_leader_pairing_and_silent_milestones():
    """校验弹性日期规范化（含闰年）、牵头领导 1对1 / 1对多配对告警、以及完成标准后台隐式提取子标准节点。"""
    # 1. 弹性日期
    assert ledger_sync.normalize_flex_date("2026年6月") == "2026-06-30"
    assert ledger_sync.normalize_flex_date("2024年2月") == "2024-02-29"
    assert ledger_sync.normalize_flex_date("2026-09") == "2026-09-30"
    assert ledger_sync.normalize_flex_date("2026/04/12") == "2026-04-12"
    today_val = ledger_sync.normalize_flex_date("", default_today=True)
    assert len(today_val) == 10 and today_val[4] == "-"

    # 2. 领导与部门顺序 1 对 1 / 1 覆盖多 / 不等长提示
    p1, w1 = ledger_sync.pair_leaders_with_depts(["daicheng"], [10, 20, 30])
    assert p1 == {10: ["daicheng"], 20: ["daicheng"], 30: ["daicheng"]}
    assert not w1

    p2, w2 = ledger_sync.pair_leaders_with_depts(["daicheng", "zhengyuanbing"], [10, 20])
    assert p2 == {10: ["daicheng"], 20: ["zhengyuanbing"]}
    assert not w2

    p3, w3 = ledger_sync.pair_leaders_with_depts(["daicheng", "zhengyuanbing"], [10, 20, 30])
    assert p3[10] == ["daicheng"] and p3[20] == ["zhengyuanbing"] and p3[30] == []
    assert w3 and "不一致" in w3

    # 3. 后台隐式提取子标准节点
    ms = ledger_sync.extract_substandard_milestones(
        "1. 6月底前完成方案评审；2. 2026年9月15日前完成试点上线；3. 12月底前全面投运。",
        deadline="2026-12-31",
    )
    dates = [m["due_date"] for m in ms]
    assert "2026-06-30" in dates
    assert "2026-09-15" in dates
    assert "2026-12-31" in dates


def test_v25_14col_export_diff_apply_and_lossless_rollback():
    """校验标准 14 列台账导出（含可选 17 列打分）、线下增改删打分回导左右 Diff、原子应用与一键无损回滚。"""
    eng = _make_v25_engine()
    with _patch_env(eng), TestClient(main.app) as client:
        # 创建 2 条年度目标任务：确认直入 active + quarterly + 配合部门仅 readonly
        r1 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "建设全网统一数据中台",
                "l1_name": "数字化转型",
                "l2_name": "数据底座",
                "item_seq": "1.1",
                "deadline": "2026年10月",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "coop_dept_ids": [20],
                "accept_criteria": "6月底前完成架构评审；10月底前全量上线。",
                "_from_sheet": True,
            },
        )
        assert r1.status_code in (200, 201), r1.text
        t1 = r1.json()

        r2 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "开展老旧机房绿色改造",
                "l1_name": "绿色低碳",
                "l2_name": "机房节能",
                "item_seq": "2.1",
                "deadline": "2026-11-30",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [20],
                "_from_sheet": True,
            },
        )
        assert r2.status_code in (200, 201), r2.text
        t2 = r2.json()

        # 验证年度目标任务跳过确认/指派直入 active + quarterly，配合部门 readonly 且无 coop 待办
        det1 = client.get(f"/api/supervision/tasks/{t1['id']}", headers=_browser_headers("yikedeng")).json()
        assert det1["deadline"] == "2026-10-31"
        assert det1["stage"] == "active"
        assert det1["resp_lines"][0]["line_status"] == "active"
        assert det1["resp_lines"][0]["freq"] == "quarterly"
        assert det1["coop_lines"][0]["line_status"] == "readonly"
        assert det1["can_direct"] is False  # 督办专责不可下达要求
        assert det1["can_leader_report"] is False
        assert det1["can_assess"] is True  # v2.5.1：督办专责独有发起考核

        # 年度目标任务默认不被自动周巡检催办，专责勾选后可定向发起填报
        cyc = reports._run_report_cycle(datetime.date(2026, 6, 15))
        assert cyc["generated"] == 0
        r_disp = client.post(
            "/api/supervision/tasks/batch-dispatch-report",
            headers=_browser_headers("yikedeng"),
            json={"task_ids": [t1["id"]]},
        )
        assert r_disp.status_code == 200, r_disp.text
        assert r_disp.json()["dispatched_branches"] == 1

        # 导出 17 列含终评打分标准大表
        r_exp = client.get(
            "/api/supervision/ledger/export-revision?category_id=2&include_scoring=1",
            headers=_browser_headers("yikedeng"),
        )
        assert r_exp.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(r_exp.content))
        ws = wb.active
        hdrs = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
        assert hdrs[:14] == list(ledger_sync.STANDARD_14_HEADERS)
        assert hdrs[14:17] == list(ledger_sync.SCORING_EXTRA_HEADERS)
        assert ws.max_row == 3  # 1 header + 2 tasks

        # 线下修订：修改第 1 行标题 + 牵头领导 + 执行人 + 终评打分归档，删除第 2 行，新增第 3 行
        ws.cell(2, 6, "建设全网统一数据中台（修订版）")
        ws.cell(2, 9, "郑元兵")
        ws.cell(2, 12, "曹文中")
        ws.cell(2, 15, "优秀")
        ws.cell(2, 16, "超额完成年度指标")
        ws.cell(2, 17, "是")
        ws.delete_rows(3, 1)
        ws.append(
            [
                "",
                2,
                "人工智能",
                "3.1",
                "大模型应用",
                "新增重点督办智能体场景",
                "8月底前完成上线运行",
                "张津铭",
                "戴诚",
                "技术发展部",
                "",
                "曹文中",
                "",
                "2026年8月",
                "",
                "",
                "否",
            ]
        )
        buf = io.BytesIO()
        wb.save(buf)

        # 上传预览左右 Diff
        r_prev = client.post(
            "/api/supervision/ledger/import-revision/preview",
            headers=_browser_headers("yikedeng"),
            data={"category_id": "2"},
            files={
                "file": (
                    "年度目标修订打分.xlsx",
                    buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_prev.status_code == 200, r_prev.text
        prev = r_prev.json()
        assert prev["summary"] == {"added": 1, "modified": 1, "deleted": 1, "unchanged": 0}
        assert any(ch["field"] == "final_score" and ch["after"] == "优秀" for ch in prev["modified"][0]["changes"])

        # 原子应用修订（含前后端扁平计数契约 + 牵头领导/执行人真实落库 + 归档作废在途单）
        r_apply = client.post(
            "/api/supervision/ledger/import-revision/apply",
            headers=_browser_headers("yikedeng"),
            json={"preview_payload": prev["preview_payload"], "category_id": 2, "apply_deletes": True},
        )
        assert r_apply.status_code == 200, r_apply.text
        apply_body = r_apply.json()
        rev_id = apply_body["revision_id"]
        assert apply_body["added_count"] == 1
        assert apply_body["modified_count"] == 1
        assert apply_body["deleted_count"] == 1

        revs_res = client.get("/api/supervision/ledger/revisions", headers=_browser_headers("yikedeng")).json()
        assert revs_res["revisions"][0]["added_count"] == 1
        assert revs_res["revisions"][0]["modified_count"] == 1
        assert revs_res["revisions"][0]["deleted_count"] == 1

        # 核验生效结果：t1 已归档并带终评、牵头领导改为 zhengyuanbing、执行人改为 caowenzhong、原 open 填报单已作废
        listed = client.get("/api/supervision/tasks", headers=_browser_headers("yikedeng")).json()["tasks"]
        by_id = {x["id"]: x for x in listed}
        assert t2["id"] not in by_id
        assert by_id[t1["id"]]["title"] == "建设全网统一数据中台（修订版）"
        assert by_id[t1["id"]]["stage"] == "archived"
        assert any(x["title"] == "新增重点督办智能体场景" and x["deadline"] == "2026-08-31" for x in listed)
        with eng.connect() as conn:
            td1 = conn.execute(
                text("SELECT lead_leaders, executor FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
                {"t": t1["id"]},
            ).mappings().first()
            assert json.loads(td1["lead_leaders"]) == ["zhengyuanbing"]
            assert td1["executor"] == "caowenzhong"
            open_rep_cnt = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND status IN ('open', 'flow')"),
                {"t": t1["id"]},
            ).scalar()
            assert open_rep_cnt == 0

        # 一键无损回滚（同步恢复原牵头领导、执行人与被作废的在途填报单）
        r_rb = client.post(
            f"/api/supervision/ledger/revisions/{rev_id}/rollback",
            headers=_browser_headers("yikedeng"),
            json={},
        )
        assert r_rb.status_code == 200, r_rb.text
        listed_rb = client.get("/api/supervision/tasks", headers=_browser_headers("yikedeng")).json()["tasks"]
        by_id_rb = {x["id"]: x for x in listed_rb}
        assert t2["id"] in by_id_rb  # 原软删任务已无损恢复
        assert by_id_rb[t1["id"]]["title"] == "建设全网统一数据中台"
        assert by_id_rb[t1["id"]]["stage"] == "active"
        assert not any(x["title"] == "新增重点督办智能体场景" for x in listed_rb)
        with eng.connect() as conn:
            td1_rb = conn.execute(
                text("SELECT lead_leaders, executor FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
                {"t": t1["id"]},
            ).mappings().first()
            assert json.loads(td1_rb["lead_leaders"]) == ["daicheng"]
            assert not td1_rb["executor"]
            restored_open = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND status = 'open'"),
                {"t": t1["id"]},
            ).scalar()
            assert restored_open == 1


def test_v25_directive_narrowing_direct_archive_and_universal_calendar():
    """校验下达要求 403 收窄、常规任务已完成直接归档（零四档弹窗）与全角色可选月日历+上月计划。"""
    eng = _make_v25_engine()
    with _patch_env(eng, fixed_date=datetime.date(2026, 6, 15)), TestClient(main.app) as client:
        # 1. 创建常规周月会任务（执行人 caowenzhong）
        r_cr = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "完成核心业务系统等级保护测评",
                "deadline": "2026-06-25",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "branch_configs": {
                    "10": {
                        "executor": "caowenzhong",
                        "standard": "6月18日前完成漏洞扫描；6月25日前出具测评报告。",
                        "deadline": "2026-06-25",
                        "lead_leaders": ["daicheng"],
                    }
                },
            },
        )
        assert r_cr.status_code in (200, 201), r_cr.text
        tid = r_cr.json()["id"]

        # 2. 督办专责调用下达要求 -> 硬拦截 403；牵头领导/下达领导 -> 200
        assert (
            client.post(
                f"/api/supervision/tasks/{tid}/directives",
                headers=_browser_headers("yikedeng"),
                json={"text": "专责不得下达"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/supervision/tasks/{tid}/directives",
                headers=_browser_headers("daicheng"),
                json={"text": "请加快测评进度"},
            ).status_code
            in (200, 201)
        )

        # 3. 写入上月(2026-05)月报的下月计划，验证纯执行人(caowenzhong)调用 GET /calendar?month=2026-06 能拿到到期日、隐式节点与本月计划
        with eng.begin() as conn:
            conn.execute(
                text(
                    "UPDATE sup_tasks SET stage = 'active' WHERE id = :t;"
                ),
                {"t": tid},
            )
            conn.execute(
                text("UPDATE sup_task_depts SET line_status = 'active' WHERE task_id = :t"),
                {"t": tid},
            )
            conn.execute(
                text("INSERT INTO sup_mreport_issues (id, month, period_type) VALUES (50, '2026-05', 'monthly')")
            )
            conn.execute(
                text(
                    "INSERT INTO sup_mreports (id, issue_id, dept_id, status, sections)"
                    " VALUES (50, 50, 10, 'editing', :sec)"
                ),
                {"sec": json.dumps({"本月工作计划": "6月重点完成等保测评与容灾切换演练。"}, ensure_ascii=False)},
            )

        r_cal = client.get(
            "/api/supervision/calendar?month=2026-06",
            headers=_browser_headers("caowenzhong"),
        )
        assert r_cal.status_code == 200, r_cal.text
        cal = r_cal.json()
        assert "2026-06-25" in cal["by_date"]
        assert "2026-06-18" in cal["by_date"]  # 隐式子标准节点！
        assert cal["prev_month_plan"] is not None
        assert "等保测评" in cal["prev_month_plan"]["summary"]
        # 验证无关分管领导 zhengyuanbing（无部门 10 任务）看不到部门 10 的上月月报工作计划（零越权泄漏）
        r_cal_other = client.get(
            "/api/supervision/calendar?month=2026-06",
            headers=_browser_headers("zhengyuanbing"),
        )
        assert r_cal_other.status_code == 200
        assert r_cal_other.json()["prev_month_plan"] is None

        # 4. 常规任务填报「已完成」-> 经部门负责人 -> 牵头领导 -> 任务下达领导审批后直接归档，零 completion 四档评定步骤
        r_rep = client.post(
            f"/api/supervision/tasks/{tid}/branches/10/report",
            headers=_browser_headers("caowenzhong"),
            json={"report_status": "已完成", "progress_pct": 100, "progress_note": "已出具正式等保测评合格报告"},
        )
        assert r_rep.status_code == 200, r_rep.text

        with eng.connect() as conn:
            steps = conn.execute(
                text("SELECT id, role, approver FROM sup_steps WHERE task_id = :t AND stage = 'report' ORDER BY step_no"),
                {"t": tid},
            ).mappings().all()
        assert [s["role"] for s in steps] == ["dept_head", "lead_leader", "issue_leader"]
        for s in steps:
            r_act = client.post(
                f"/api/supervision/steps/{s['id']}",
                headers=_browser_headers(s["approver"]),
                json={"action": "approve", "comment": "同意"},
            )
            assert r_act.status_code == 200, r_act.text

        det_done = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("yikedeng")).json()
        assert det_done["stage"] == "archived"
        with eng.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM sup_steps WHERE task_id = :t AND stage = 'completion'"), {"t": tid}).scalar() == 0


def test_v25_pure_monthly_report_leader_hidden_collab_and_graceful_fallback():
    """校验纯月报：纯公司领导隐藏入口、传模板发起、底座 ADR 0010 协同成功与 404 透明降级、静默回写台账、封期只读 409 与 AI 对齐参考卡。"""
    eng = _make_v25_engine()
    with _patch_env(eng, fixed_date=datetime.date(2026, 6, 15)), TestClient(main.app) as client:
        # 1. 纯领导 daicheng 在 /me 中 can_mreport=False，列表返回空
        me_ldr = client.get("/api/supervision/me", headers=_browser_headers("daicheng")).json()
        assert me_ldr["can_mreport"] is False
        assert me_ldr["has_calendar"] is True
        assert client.get("/api/supervision/mreports?month=2026-06", headers=_browser_headers("daicheng")).json()["items"] == []

        # 普通部门成员 caowenzhong 可以看本部门月报
        me_mem = client.get("/api/supervision/me", headers=_browser_headers("caowenzhong")).json()
        assert me_mem["can_mreport"] is True

        # 创建一条部门 10 的在办主办任务
        r_tk = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "推进智能巡检机器人规模应用",
                "deadline": "2026-09-30",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "_from_sheet": True,
            },
        )
        tid = r_tk.json()["id"]

        # 2. 底座尚未部署 ADR 0010 协同服务（404 未知公共能力）时透明降级
        class _Resp404:
            status_code = 404
            text = '{"error":"未知的公共能力服务：collab"}'
            content = b""
            headers = {}

            def json(self):
                return {"error": "未知的公共能力服务：collab"}

        tpl_doc = docx.Document()
        tpl_doc.add_paragraph("月度工作情况汇报")
        tpl_buf = io.BytesIO()
        tpl_doc.save(tpl_buf)

        with patch.object(mreport_collab.httpx, "post", return_value=_Resp404()):
            r_init = client.post(
                "/api/supervision/mreport/initiate",
                headers=_browser_headers("yikedeng"),
                data={"month": "2026-06"},
                files={
                    "file": (
                        "6月标准母版.docx",
                        tpl_buf.getvalue(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            assert r_init.status_code == 200, r_init.text
            init_data = r_init.json()
            assert init_data["collab_available"] is False
            assert init_data["template_filename"] == "6月标准母版.docx"

        # 3. 底座已部署 ADR 0010 协同服务（mock 200）时成功创建并持久化 collab_id
        mr_list = client.get("/api/supervision/mreports?month=2026-06", headers=_browser_headers("hedong")).json()
        mr10_id = next(x["id"] for x in mr_list["items"] if x["dept_id"] == 10)

        class _RespCollab200:
            status_code = 200
            text = '{"collab_id":"clb_demo_10","rev":1,"locked":false}'
            content = b""
            headers = {}

            def json(self):
                return {"collab_id": "clb_demo_10", "rev": 1, "locked": False}

        # 越权防护：他部门成员(chenlu)与纯公司领导(daicheng)不可调用部门 10 的协同写接口
        for bad_u in ("chenlu", "daicheng"):
            assert client.post(f"/api/supervision/mreports/{mr10_id}/ensure-collab", headers=_browser_headers(bad_u), json={}).status_code == 403
            assert client.post(f"/api/supervision/mreports/{mr10_id}/sync-tasks", headers=_browser_headers(bad_u), json={}).status_code == 403
            assert client.post(f"/api/supervision/mreports/{mr10_id}/save-to-library", headers=_browser_headers(bad_u), json={}).status_code == 403

        with patch.object(mreport_collab.httpx, "post", return_value=_RespCollab200()):
            r_ec = client.post(
                f"/api/supervision/mreports/{mr10_id}/ensure-collab",
                headers=_browser_headers("hedong"),
                json={},
            )
            assert r_ec.status_code == 200
            assert r_ec.json()["collab_available"] is True
            assert r_ec.json()["collab_id"] == "clb_demo_10"

        # 4. 保存并静默回写督办台账（写 mreport_sync 留痕，不改审批流）
        det = client.get(f"/api/supervision/mreports/{mr10_id}", headers=_browser_headers("hedong")).json()
        tabs = det["tables"]
        assert all(tb["role_kind"] == "resp" for tb in tabs)
        target_tidx = next(i for i, tb in enumerate(tabs) if tb["rows"])
        tabs[target_tidx]["rows"][0]["col5"] = "已在3座变电站完成巡检机器人部署验收"
        r_save = client.put(
            f"/api/supervision/mreports/{mr10_id}",
            headers=_browser_headers("hedong"),
            json={"sections": det["sections"], "tables": tabs},
        )
        assert r_save.status_code == 200

        with eng.connect() as conn:
            prog_now = conn.execute(
                text("SELECT progress_note FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
                {"t": tid},
            ).scalar()
            ev_cnt = conn.execute(
                text("SELECT COUNT(*) FROM sup_branch_events WHERE task_id = :t AND action = 'mreport_sync'"),
                {"t": tid},
            ).scalar()
        assert prog_now == "已在3座变电站完成巡检机器人部署验收"
        assert ev_cnt >= 1

        # 5. AI 参考返回 aligned_cards 且携带可点击任务清单
        with patch.object(
            ai_assist,
            "call_gateway_json",
            return_value={
                "上月工作开展情况": "智能巡检机器人已完成3座变电站部署。",
                "本月工作计划": "扩大至10座变电站推广。",
                "工作提醒": "无。",
                "存在问题及建议": "无。",
            },
        ):
            r_ai = client.post(
                f"/api/supervision/mreports/{mr10_id}/ai-draft",
                headers=_browser_headers("hedong"),
                json={"preview_only": True},
            )
            assert r_ai.status_code == 200
            ai_body = r_ai.json()
            assert len(ai_body["aligned_cards"]) >= 4
            assert any(
                rt["task_id"] == tid
                for card in ai_body["aligned_cards"]
                for rt in (card.get("related_tasks") or [])
            )

        # 6. 关闭本期收集 -> 锁定只读（PUT / sync-tasks / ai-draft 均返回 409），重新开启 -> 恢复可编辑
        with (
            patch.object(mreport_collab.httpx, "get", return_value=_Resp404()),
            patch.object(mreport_collab.httpx, "put", return_value=_RespCollab200()),
        ):
            r_cl = client.post(
                "/api/supervision/mreport/close-period",
                headers=_browser_headers("yikedeng"),
                json={"month": "2026-06", "closed": True},
            )
            assert r_cl.status_code == 200 and r_cl.json()["closed"] is True

        assert (
            client.put(
                f"/api/supervision/mreports/{mr10_id}",
                headers=_browser_headers("hedong"),
                json={"sections": det["sections"], "tables": tabs},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/supervision/mreports/{mr10_id}/sync-tasks",
                headers=_browser_headers("hedong"),
                json={},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/supervision/mreports/{mr10_id}/ai-draft",
                headers=_browser_headers("hedong"),
                json={"preview_only": True},
            ).status_code
            == 409
        )

        with patch.object(mreport_collab.httpx, "put", return_value=_RespCollab200()):
            r_reopen = client.post(
                "/api/supervision/mreport/close-period",
                headers=_browser_headers("yikedeng"),
                json={"month": "2026-06", "closed": False},
            )
            assert r_reopen.status_code == 200 and r_reopen.json()["closed"] is False


def test_v251_assess_restore_mreport_fill_notify_dual_role_and_scoped_export():
    """校验 v2.5.1 四大核心契约：专责独有发起考核、月报发起自动推填写通知、兼任主任的领导可见本部门月报、统一选单导出权限隔离。"""
    import base64

    eng = _make_v25_engine()
    # 模拟真实场景：duanli 兼任部门10负责人+leader（类比云机 zhangdao）；daicheng 虽归口「公司领导」虚拟部门仍为纯公司领导
    with eng.begin() as conn:
        conn.execute(text("INSERT OR IGNORE INTO platform_roles (role, username) VALUES ('leader', 'duanli')"))
        conn.execute(text("INSERT OR IGNORE INTO departments (id, name, enabled, sort_no) VALUES (99, '公司领导', 1, 99)"))
        conn.execute(text("INSERT OR REPLACE INTO user_departments (username, dept_id) VALUES ('daicheng', 99)"))

    with _patch_env(eng, fixed_date=datetime.date(2026, 6, 15)), TestClient(main.app) as client:
        # 1. /me 展示中文实名 + 复合角色 can_mreport=True + 纯领导 can_mreport=False
        me_exec = client.get("/api/supervision/me", headers=_browser_headers("caowenzhong")).json()
        assert me_exec["real_name"] == "曹文中"
        assert me_exec["display_name"] == "曹文中"
        assert me_exec["can_mreport"] is True

        me_dual = client.get("/api/supervision/me", headers=_browser_headers("duanli")).json()
        assert me_dual["can_mreport"] is True

        me_pure_ldr = client.get("/api/supervision/me", headers=_browser_headers("daicheng")).json()
        assert me_pure_ldr["can_mreport"] is False

        # 创建部门 10 和部门 20 各一条任务
        r1 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "部门10年度专项攻关",
                "deadline": "2026-09-30",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "_from_sheet": True,
            },
        )
        assert r1.status_code in (200, 201), r1.text
        t1_id = r1.json()["id"]

        r2 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "部门20数据中心扩容",
                "deadline": "2026-10-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [20],
                "_from_sheet": True,
            },
        )
        assert r2.status_code in (200, 201), r2.text
        t2_id = r2.json()["id"]

        # 2. 督办专责独有「发起考核」：仅专责 can_assess=True，非专责发起返回 403
        assert client.get(f"/api/supervision/tasks/{t1_id}", headers=_browser_headers("yikedeng")).json()["can_assess"] is True
        assert client.get(f"/api/supervision/tasks/{t1_id}", headers=_browser_headers("duanli")).json()["can_assess"] is False
        assert client.get(f"/api/supervision/tasks/{t1_id}", headers=_browser_headers("daicheng")).json()["can_assess"] is False

        ev_b64 = base64.b64encode(b"evidence-pdf-bytes").decode("ascii")
        assert (
            client.post(
                f"/api/supervision/tasks/{t1_id}/assess",
                headers=_browser_headers("duanli"),
                json={"note": "非专责越权考核", "file_name": "a.txt", "file_data": ev_b64},
            ).status_code
            == 403
        )
        # 纯督办管理员/平台管理员（非督办专责）亦严格返回 403
        with patch.object(auth_org, "_is_sup_admin", return_value=True):
            assert (
                client.post(
                    f"/api/supervision/tasks/{t1_id}/assess",
                    headers=_browser_headers("duanli"),
                    json={"note": "纯管理员不可越权发起考核", "file_name": "a.txt", "file_data": ev_b64},
                ).status_code
                == 403
            )
        r_as = client.post(
            f"/api/supervision/tasks/{t1_id}/assess",
            headers=_browser_headers("yikedeng"),
            json={"note": "【正向激励】推进高效", "file_name": "proof.txt", "file_data": ev_b64},
        )
        assert r_as.status_code == 201, r_as.text
        ldr_todos = client.get("/api/supervision/todos", headers=_browser_headers("daicheng")).json()["todos"]
        assert any(td["kind"] == "assess_approve" and td["task_id"] == t1_id for td in ldr_todos)

        # 3. 统一选单导出标准台账：部门负责人仅能导出本部门任务（即使参数传他部门 ID 亦被严格隔离）
        r_exp_dept = client.get(
            f"/api/supervision/export/tasks?ids={t1_id},{t2_id}",
            headers=_browser_headers("duanli"),
        )
        assert r_exp_dept.status_code == 200, r_exp_dept.text
        wb_d = openpyxl.load_workbook(io.BytesIO(r_exp_dept.content))
        ws_d = wb_d.active
        exported_titles = [
            str(ws_d.cell(r_i, 6).value or "")
            for r_i in range(1, ws_d.max_row + 1)
        ]
        assert "部门10年度专项攻关" in exported_titles
        assert "部门20数据中心扩容" not in exported_titles

        # 4. 月报发起自动推无审批「月报填写通知」→ 部门保存或专责封期自动消解（纯公司领导不接收）
        assert not any(
            td["kind"] == "mreport_fill"
            for td in client.get("/api/supervision/todos", headers=_browser_headers("duanli")).json()["todos"]
        )

        class _Resp404:
            status_code = 404
            text = '{"error":"未知的公共能力服务：collab"}'
            content = b""
            headers = {}

            def json(self):
                return {"error": "未知的公共能力服务：collab"}

        with patch.object(mreport_collab.httpx, "post", return_value=_Resp404()):
            r_init = client.post(
                "/api/supervision/mreport/initiate",
                headers=_browser_headers("yikedeng"),
                json={"month": "2026-06"},
            )
            assert r_init.status_code == 200, r_init.text

        # 发起后：复合角色 duanli、普通成员 caowenzhong、部门20主任 wangjizhe 均收到 mreport_fill；纯领导 daicheng 为 0
        for u in ("duanli", "caowenzhong", "wangjizhe"):
            u_tds = client.get("/api/supervision/todos", headers=_browser_headers(u)).json()["todos"]
            mr_tds = [td for td in u_tds if td["kind"] == "mreport_fill"]
            assert len(mr_tds) == 1, f"{u} 应收到 1 条月报填写通知，实际：{mr_tds}"
            assert mr_tds[0]["batch_handleable"] is False

        daicheng_tds = client.get("/api/supervision/todos", headers=_browser_headers("daicheng")).json()["todos"]
        assert not any(td["kind"] == "mreport_fill" for td in daicheng_tds)

        # 复合角色 duanli 可以查看并保存自己部门 10 的月报，保存后本部门全员通知自动消解
        duanli_mrs = client.get("/api/supervision/mreports?month=2026-06", headers=_browser_headers("duanli")).json()["items"]
        assert len(duanli_mrs) == 1 and duanli_mrs[0]["dept_id"] == 10
        mr10_id = duanli_mrs[0]["id"]
        det10 = client.get(f"/api/supervision/mreports/{mr10_id}", headers=_browser_headers("duanli")).json()
        r_sv = client.put(
            f"/api/supervision/mreports/{mr10_id}",
            headers=_browser_headers("duanli"),
            json={"sections": det10["sections"], "tables": det10["tables"]},
        )
        assert r_sv.status_code == 200, r_sv.text
        for u in ("duanli", "caowenzhong"):
            u_tds_after = client.get("/api/supervision/todos", headers=_browser_headers(u)).json()["todos"]
            assert not any(td["kind"] == "mreport_fill" for td in u_tds_after)

        # 未保存的部门 20（wangjizhe）仍有通知，专责关闭本期收集后自动消解
        assert any(
            td["kind"] == "mreport_fill"
            for td in client.get("/api/supervision/todos", headers=_browser_headers("wangjizhe")).json()["todos"]
        )
        r_cls = client.post(
            "/api/supervision/mreport/close-period",
            headers=_browser_headers("yikedeng"),
            json={"month": "2026-06", "closed": True},
        )
        assert r_cls.status_code == 200
        assert not any(
            td["kind"] == "mreport_fill"
            for td in client.get("/api/supervision/todos", headers=_browser_headers("wangjizhe")).json()["todos"]
        )


def test_v252_scope_isolation_and_ux_contracts():
    """校验 v2.5.2 五大核心契约：日历按视图(cockpit/dept/todo/company)严格隔离、只读配合部门禁改关联任务、非部门管理专责免收月报通知、待办审签携带进展与标准摘要、月报统计导语零配合且主办全计。"""
    eng = _make_v25_engine()
    # duanli 兼任部门10负责人+leader（复现复合角色）；yikedeng 为纯专责+部门30普通成员（非部门管理）
    with eng.begin() as conn:
        conn.execute(text("INSERT OR IGNORE INTO platform_roles (role, username) VALUES ('leader', 'duanli')"))

    with _patch_env(eng, fixed_date=datetime.date(2026, 6, 15)), TestClient(main.app) as client:
        # 1. 创建三条任务：
        #    T_own：部门10主办、部门20只读配合，下达领导 duanli，执行人 caowenzhong，6月20日到期
        #    T_peer：部门10主办，下达领导 zhangjinming（非 duanli 下达/牵头），执行人 hedong，6月22日到期
        #    T_other：部门20主办，下达领导 daicheng，执行人 chenlu，6月25日到期
        r_own = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "本部门本人牵头核心任务",
                "deadline": "2026-06-20",
                "issue_leaders": ["duanli"],
                "lead_leaders": ["duanli"],
                "resp_dept_ids": [10],
                "coop_dept_ids": [20],
                "accept_criteria": "6月18日前完成方案定稿；6月20日前验收上线。",
            },
        )
        assert r_own.status_code in (200, 201), r_own.text
        t_own = r_own.json()

        r_peer = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "本部门他领下达年度任务",
                "deadline": "2026-06-22",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "_from_sheet": True,
            },
        )
        assert r_peer.status_code in (200, 201), r_peer.text
        t_peer = r_peer.json()

        r_other = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "他部门年度专项任务",
                "deadline": "2026-06-25",
                "issue_leaders": ["daicheng"],
                "resp_dept_ids": [20],
                "_from_sheet": True,
            },
        )
        assert r_other.status_code in (200, 201), r_other.text
        t_other = r_other.json()

        # 给 T_own 指派执行人 caowenzhong 并提交拟定完成标准，校验 duanli 待办含 branch_standard 摘要
        r_asg = client.post(
            f"/api/supervision/tasks/{t_own['id']}/branches/10/assign",
            headers=_browser_headers("duanli"),
            json={"executor": "caowenzhong"},
        )
        assert r_asg.status_code == 200, r_asg.text
        r_pln = client.post(
            f"/api/supervision/tasks/{t_own['id']}/branches/10/plan",
            headers=_browser_headers("caowenzhong"),
            json={"standard": "6月18日前完成方案定稿并评审通过", "deadline": "2026-06-20", "freq": "weekly"},
        )
        assert r_pln.status_code == 200, r_pln.text

        duanli_accept_tds = [
            td
            for td in client.get("/api/supervision/todos", headers=_browser_headers("duanli")).json()["todos"]
            if td["kind"] == "accept_approve" and td["task_id"] == t_own["id"]
        ]
        assert len(duanli_accept_tds) == 1
        assert "方案定稿" in duanli_accept_tds[0]["branch_standard"]

        # 审过 T_own 完成标准进入 active，给 T_peer 设置执行人 hedong，T_other 设置执行人 chenlu
        with eng.connect() as conn:
            acc_steps = conn.execute(
                text(
                    "SELECT id, approver FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'accept' AND status IN ('active', 'pending')"
                    " ORDER BY step_no"
                ),
                {"t": t_own["id"]},
            ).mappings().all()
        for s in acc_steps:
            assert (
                client.post(
                    f"/api/supervision/steps/{s['id']}",
                    headers=_browser_headers(s["approver"]),
                    json={"action": "approve", "comment": "同意"},
                ).status_code
                == 200
            )
        with eng.begin() as conn:
            conn.execute(
                text("UPDATE sup_task_depts SET executor = 'hedong' WHERE task_id = :t AND dept_id = 10"),
                {"t": t_peer["id"]},
            )
            conn.execute(
                text("UPDATE sup_task_depts SET executor = 'chenlu' WHERE task_id = :t AND dept_id = 20"),
                {"t": t_other["id"]},
            )
            # 写入上月(2026-05)部门10与部门20月报计划，校验按视图隔离
            conn.execute(text("INSERT INTO sup_mreport_issues (id, month, period_type) VALUES (60, '2026-05', 'monthly')"))
            conn.execute(
                text(
                    "INSERT INTO sup_mreports (id, issue_id, dept_id, status, sections) VALUES"
                    " (61, 60, 10, 'editing', :s10),"
                    " (62, 60, 20, 'editing', :s20)"
                ),
                {
                    "s10": json.dumps({"本月工作计划": "部门10六月核心计划"}, ensure_ascii=False),
                    "s20": json.dumps({"本月工作计划": "部门20六月核心计划"}, ensure_ascii=False),
                },
            )

        # 2. 验证 GET /calendar 按 view 参数严格隔离：
        def _cal_tids(cal_json):
            return {ev["task_id"] for evs in cal_json["by_date"].values() for ev in evs}

        # 2a. 复合角色 duanli 在驾驶舱(view=cockpit)：仅看自己下达/牵头的 T_own（排除 T_peer 与 T_other）
        cal_ck = client.get("/api/supervision/calendar?month=2026-06&view=cockpit", headers=_browser_headers("duanli")).json()
        assert _cal_tids(cal_ck) == {t_own["id"]}

        # 2b. 复合角色 duanli 在部门工作台(view=dept)：看部门10全部（T_own + T_peer），排除部门20（T_other）且计划仅含部门10
        cal_dept = client.get("/api/supervision/calendar?month=2026-06&view=dept", headers=_browser_headers("duanli")).json()
        assert _cal_tids(cal_dept) == {t_own["id"], t_peer["id"]}
        assert cal_dept["prev_month_plan"] is not None
        assert "部门10六月核心计划" in cal_dept["prev_month_plan"]["summary"]
        assert "部门20六月核心计划" not in cal_dept["prev_month_plan"]["summary"]

        # 2c. 执行人 caowenzhong 在个人工作台(view=todo)：仅看本人担任执行人的 T_own（排除同部门 hedong 的 T_peer 与他部门 T_other）
        cal_todo = client.get("/api/supervision/calendar?month=2026-06&view=todo", headers=_browser_headers("caowenzhong")).json()
        assert _cal_tids(cal_todo) == {t_own["id"]}

        # 2d. 督办专责 yikedeng 在全公司视图(view=company)：看全量 3 条任务
        cal_co = client.get("/api/supervision/calendar?month=2026-06&view=company", headers=_browser_headers("yikedeng")).json()
        assert _cal_tids(cal_co) == {t_own["id"], t_peer["id"], t_other["id"]}

        # 2e. 安全防越权：非全公司视野用户直接传 view=company 必须回退至自身合法视野，绝不泄漏他部门任务或计划
        cal_exec_bypass = client.get(
            "/api/supervision/calendar?month=2026-06&view=company",
            headers=_browser_headers("caowenzhong"),
        ).json()
        assert _cal_tids(cal_exec_bypass) == {t_own["id"]}
        assert cal_exec_bypass["prev_month_plan"] is not None
        assert "部门20六月核心计划" not in cal_exec_bypass["prev_month_plan"]["summary"]

        cal_duanli_bypass = client.get(
            "/api/supervision/calendar?month=2026-06&view=company",
            headers=_browser_headers("duanli"),
        ).json()
        assert t_other["id"] not in _cal_tids(cal_duanli_bypass)
        assert "部门20六月核心计划" not in (cal_duanli_bypass.get("prev_month_plan") or {}).get("summary", "")

        # 3. 验证只读配合部门(部门20 wangjizhe)对 T_own 绑定/解绑关联任务返回 403；主办部门(部门10 duanli)正常 200；
        #    同时纯公司领导(daicheng)即便在 user_departments 名义归属部门10，也不得对未兼任管理岗的部门10任务绑定或解除关联(双路 403)
        with eng.begin() as conn:
            conn.execute(text("INSERT INTO user_departments (username, dept_id) VALUES ('daicheng', 10)"))
        assert (
            client.post(
                f"/api/supervision/tasks/{t_own['id']}/links",
                headers=_browser_headers("daicheng"),
                json={"other_code": t_peer["code"], "relation": "equal"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/supervision/tasks/{t_own['id']}/links",
                headers=_browser_headers("wangjizhe"),
                json={"other_code": t_peer["code"], "relation": "equal"},
            ).status_code
            == 403
        )
        r_lk = client.post(
            f"/api/supervision/tasks/{t_own['id']}/links",
            headers=_browser_headers("duanli"),
            json={"other_code": t_peer["code"], "relation": "equal"},
        )
        assert r_lk.status_code in (200, 201), r_lk.text
        assert (
            client.delete(
                f"/api/supervision/tasks/{t_own['id']}/links/{t_peer['code']}",
                headers=_browser_headers("daicheng"),
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/supervision/tasks/{t_own['id']}/links/{t_peer['code']}",
                headers=_browser_headers("wangjizhe"),
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/supervision/tasks/{t_own['id']}/links/{t_peer['code']}",
                headers=_browser_headers("duanli"),
            ).status_code
            == 200
        )

        # 4. 验证进展待审在 /todos 中直接携带 pending 报表的 progress_pct / progress_note / report_status
        r_rep = client.post(
            f"/api/supervision/tasks/{t_own['id']}/branches/10/report",
            headers=_browser_headers("caowenzhong"),
            json={"report_status": "推进中", "progress_pct": 65, "progress_note": "已完成核心接口联调与压测"},
        )
        assert r_rep.status_code == 200, r_rep.text
        rep_tds = [
            td
            for td in client.get("/api/supervision/todos", headers=_browser_headers("duanli")).json()["todos"]
            if td["kind"] == "report_approve" and td["task_id"] == t_own["id"]
        ]
        assert len(rep_tds) == 1
        assert rep_tds[0]["progress_pct"] == 65
        assert rep_tds[0]["report_status"] == "推进中"
        assert "核心接口联调" in rep_tds[0]["progress_note"]

        # 5. 验证非部门管理层的督办专责(yikedeng)在月报发起后不收到 mreport_fill 通知，同时月报统计导语零「配合」字样且主办全计
        class _Resp404:
            status_code = 404
            text = '{"error":"unavailable"}'
            content = b""
            headers = {}

            def json(self):
                return {"error": "unavailable"}

        with patch.object(mreport_collab.httpx, "post", return_value=_Resp404()):
            r_init = client.post(
                "/api/supervision/mreport/initiate",
                headers=_browser_headers("yikedeng"),
                json={"month": "2026-06"},
            )
            assert r_init.status_code == 200, r_init.text

        insp_tds = client.get("/api/supervision/todos", headers=_browser_headers("yikedeng")).json()["todos"]
        assert not any(td["kind"] == "mreport_fill" for td in insp_tds)
        # 部门 30 负责人 moting 仍正常收到通知
        moting_tds = client.get("/api/supervision/todos", headers=_browser_headers("moting")).json()["todos"]
        assert any(td["kind"] == "mreport_fill" for td in moting_tds)

        # 验证部门 20（作为 T_own 的配合部门 + T_other 的年度主办部门）统计导语不含「配合」且年度项数准确
        from app import mreports as mreports_mod

        with eng.connect() as conn:
            sent_20 = mreports_mod._mr_stats_sentence(conn, 20, "2026-06", period_type="monthly")
            sent_10 = mreports_mod._mr_stats_sentence(conn, 10, "2026-06", period_type="monthly")
        assert "配合" not in sent_20
        assert "年度重点工作1项" in sent_20
        assert "配合" not in sent_10
        assert "月度会及临时部署重点工作1项" in sent_10
        assert "年度重点工作1项" in sent_10

        # 6. 验证 _mr_guard_stats 幂等且可自动自愈历史双写导语（修复全角括弧正则笔误）
        sample_stats = "上月月度会及临时部署重点工作13项，正常推进13项。（详见附表）"
        doubled_sec = {
            "上月工作开展情况": f"{sample_stats}\n{sample_stats}\n其余正文内容。"
        }
        healed = mreports_mod._mr_guard_stats(doubled_sec, sample_stats, "上月工作开展情况")
        healed_again = mreports_mod._mr_guard_stats(healed, sample_stats, "上月工作开展情况")
        assert healed["上月工作开展情况"].count("（详见附表）") == 1
        assert healed_again["上月工作开展情况"] == healed["上月工作开展情况"]
        assert "其余正文内容。" in healed["上月工作开展情况"]

        # 7. 验证复合角色 duanli（部门 10 负责人 + leader）在 /todos 中收到 mreport_fill，但在驾驶舱 /cockpit/dataset?view_mode=mine 中 todos 严格隔离：不含 mreport_fill 且仅限本人牵头/下达范围
        dl_all_tds = client.get("/api/supervision/todos", headers=_browser_headers("duanli")).json()["todos"]
        assert any(td["kind"] == "mreport_fill" for td in dl_all_tds)
        ck_dl = client.get("/api/supervision/cockpit/dataset?view_mode=mine", headers=_browser_headers("duanli")).json()
        ck_dl_ids = {tk["id"] for tk in ck_dl["tasks"]}
        assert t_own["id"] in ck_dl_ids and t_peer["id"] not in ck_dl_ids
        assert not any(td["kind"] == "mreport_fill" for td in ck_dl["todos"])
        assert all((not td.get("task_id")) or (td["task_id"] in ck_dl_ids) for td in ck_dl["todos"])

        # 8. 复合角色 duanli（领导 + 部门10负责人）切到「部门工作台」传 scope=dept 时，须以部门视角返回所辖部门全部任务（含非本人下达/牵头任务），消除角色冲突
        ck_dl_dept = client.get("/api/supervision/cockpit/dataset?scope=dept", headers=_browser_headers("duanli")).json()
        assert ck_dl_dept["scope"] == "dept"
        assert t_own["id"] in {tk["id"] for tk in ck_dl_dept["tasks"]}


def test_v253_admin_inspector_separation_and_pagination_contracts():
    """校验 v2.5.5 统一 4 大标准业务角色无冲突叠加：
    1) 督办管理员已统一并入督办专责（inspector 直接享有全部系统管理 + 督办业务权限）；
    2) 底座平台管理员（platform_admin）仍严格不隐式授予督办专责全景台账/全公司视野（如 leader + platform_admin）；
    3) 多角色叠加（leader + executor、platform_admin + executor、inspector + dept_head）无冲突不丢待办与月报；
    4) 全仓长列表共享分页契约完好。
    """
    eng = _make_v25_engine()
    # daicheng = leader + platform_admin（模拟何闯）；moting = 纯 platform_admin（移出部门30负责人以测纯平台管理员）；
    # zhengyuanbing = 历史 sup_admin 兼容统一归入 inspector；caowenzhong = 部门10执行人 + platform_admin
    with eng.begin() as conn:
        conn.execute(text("INSERT OR IGNORE INTO platform_roles (role, username) VALUES ('sup_admin', 'zhengyuanbing')"))
        conn.execute(text("DELETE FROM dept_roles WHERE dept_id = 30 AND username = 'moting'"))
        conn.execute(
            text(
                "INSERT INTO sup_members (username, display_name, unit_tag, dept_tag, roles, company_readonly_view, updated_by, updated_at)"
                " VALUES ('caowenzhong', '曹文忠', '', '数据中心', '[\"executor\"]', 0, 'yikedeng', '2026-06-15T00:00:00+08:00')"
                " ON CONFLICT (username) DO UPDATE SET roles = '[\"executor\"]'"
            )
        )

    with (
        _patch_env(eng, fixed_date=datetime.date(2026, 6, 15)),
        patch.object(auth_org, "_is_admin", side_effect=lambda u: u in {"daicheng", "moting", "caowenzhong"}),
        patch.object(tasks_flow, "_is_admin", side_effect=lambda u: u in {"daicheng", "moting", "caowenzhong"}),
        TestClient(main.app) as client,
    ):
        # 专责 yikedeng 创建两条任务：T1 由 daicheng 下达，T2 由 zhangjinming 下达（与 daicheng 无关）
        r1 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "戴诚下达专项任务",
                "deadline": "2026-06-20",
                "issue_leaders": ["daicheng"],
                "resp_dept_ids": [10],
                "_from_sheet": True,
            },
        )
        assert r1.status_code in (200, 201), r1.text
        t1 = r1.json()

        r2 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "他领下达无关任务",
                "deadline": "2026-06-25",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [20],
                "_from_sheet": True,
            },
        )
        assert r2.status_code in (200, 201), r2.text
        t2 = r2.json()

        # 1. leader + platform_admin (daicheng)：严格不因平台管理员身份附带全景台账或全公司任务视野
        me_al = client.get("/api/supervision/me", headers=_browser_headers("daicheng")).json()
        assert me_al["inspector"] is False
        assert me_al["company_view"] is False
        assert me_al["can_mreport"] is False
        assert me_al["is_leader"] is True

        tks_al = {tk["id"] for tk in client.get("/api/supervision/tasks", headers=_browser_headers("daicheng")).json()["tasks"]}
        assert tks_al == {t1["id"]}

        ck_al = client.get("/api/supervision/cockpit/dataset", headers=_browser_headers("daicheng")).json()
        assert ck_al["scope_type"] == "leader"
        assert {tk["id"] for tk in ck_al["tasks"]} == {t1["id"]}

        cal_comp = client.get("/api/supervision/calendar?month=2026-06&view=company", headers=_browser_headers("daicheng")).json()
        cal_ids = {ev["task_id"] for evs in (cal_comp.get("by_date") or {}).values() for ev in evs}
        assert cal_ids == {t1["id"]}

        mr_al = client.get("/api/supervision/mreports?month=2026-06", headers=_browser_headers("daicheng")).json()
        assert mr_al["items"] == []

        assert client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("daicheng"),
            json={"category_id": 2, "title": "越权新建", "deadline": "2026-06-28", "issue_leaders": ["daicheng"], "resp_dept_ids": [10]},
        ).status_code == 403
        assert client.patch(
            f"/api/supervision/tasks/{t1['id']}",
            headers=_browser_headers("daicheng"),
            json={"title": "越权直改"},
        ).status_code == 403
        assert client.delete(
            f"/api/supervision/tasks/{t1['id']}",
            headers=_browser_headers("daicheng"),
        ).status_code == 403
        assert client.post(
            "/api/supervision/tasks/batch-delete",
            headers=_browser_headers("daicheng"),
            json={"task_ids": [t1["id"]]},
        ).status_code == 403
        assert client.get("/api/supervision/imports", headers=_browser_headers("daicheng")).status_code == 403
        assert client.get("/api/supervision/attention", headers=_browser_headers("daicheng")).status_code == 403
        assert client.post(
            "/api/supervision/mreport/initiate",
            headers=_browser_headers("daicheng"),
            json={"month": "2026-06"},
        ).status_code == 403
        assert client.post(
            "/api/supervision/tasks/batch-dispatch-report",
            headers=_browser_headers("daicheng"),
            json={"task_ids": [t1["id"]]},
        ).status_code == 403

        # 底座平台管理员兜底访问「系统管理」依然可用
        assert client.get("/api/admin/members", headers=_browser_headers("daicheng")).status_code == 200
        r_dict = client.post(
            "/api/supervision/dict",
            headers=_browser_headers("daicheng"),
            json={"l1_name": "测试大类", "l2_name": "子类-daicheng", "l3_name": "", "sort_no": 10},
        )
        assert r_dict.status_code in (200, 201), r_dict.text

        # 2. 督办专责 yikedeng 直接享有完整「系统管理」（含成员组织权限 + 规则配置），且旧 sup_admin (zhengyuanbing) 统一归入 inspector
        me_insp = client.get("/api/supervision/me", headers=_browser_headers("yikedeng")).json()
        assert me_insp["inspector"] is True
        assert me_insp["company_view"] is True
        assert client.get("/api/admin/members", headers=_browser_headers("yikedeng")).status_code == 200
        snap_m = client.get("/api/admin/members", headers=_browser_headers("yikedeng")).json()
        assert [r["value"] for r in snap_m["role_options"]] == ["inspector", "leader", "dept_head", "executor"]
        # 回归防线：已配「领导」的成员即使存在 user_departments 归属，也不得被误追加「执行人」角色
        with eng.begin() as conn:
            conn.execute(text("INSERT OR IGNORE INTO user_departments (username, dept_id) VALUES ('daicheng', 10)"))
            conn.execute(
                text(
                    "INSERT INTO sup_members (username, display_name, unit_tag, dept_tag, roles, company_readonly_view, updated_by, updated_at)"
                    " VALUES ('daicheng', '戴诚', '', '数据中心', '[\"leader\"]', 0, 'yikedeng', '2026-06-15T00:00:00+08:00')"
                    " ON CONFLICT (username) DO UPDATE SET roles = '[\"leader\"]'"
                )
            )
        snap_m2 = client.get("/api/admin/members", headers=_browser_headers("yikedeng")).json()
        dc_rec = next(m for m in snap_m2["members"] if m["username"] == "daicheng")
        assert dc_rec["roles"] == ["leader"], f"领导不应被 user_departments 误追加 executor: {dc_rec}"

        me_legacy_sup = client.get("/api/supervision/me", headers=_browser_headers("zhengyuanbing")).json()
        assert me_legacy_sup["inspector"] is True
        assert me_legacy_sup["company_view"] is True
        assert {tk["id"] for tk in client.get("/api/supervision/tasks", headers=_browser_headers("zhengyuanbing")).json()["tasks"]} >= {t1["id"], t2["id"]}

        # 3. 纯平台管理员 moting（无任何业务角色）：不带全公司视野、无月报、无日历，仅系统管理
        me_pure_adm = client.get("/api/supervision/me", headers=_browser_headers("moting")).json()
        assert me_pure_adm["platform_admin"] is True
        assert me_pure_adm["inspector"] is False
        assert me_pure_adm["company_view"] is False
        assert me_pure_adm["can_mreport"] is False
        assert me_pure_adm["has_calendar"] is False
        assert client.get("/api/admin/members", headers=_browser_headers("moting")).status_code == 200
        assert client.get("/api/supervision/mreports?month=2026-06", headers=_browser_headers("moting")).json()["items"] == []

        # 4. 平台管理员 + 执行人（caowenzhong）无冲突叠加：不被锁在 pureAdmin，正常看到本部门月报与工作日历
        me_exec_adm = client.get("/api/supervision/me", headers=_browser_headers("caowenzhong")).json()
        assert me_exec_adm["platform_admin"] is True
        assert me_exec_adm["is_executor"] is True
        assert me_exec_adm["can_mreport"] is True
        assert me_exec_adm["has_calendar"] is True
        assert client.get("/api/admin/members", headers=_browser_headers("caowenzhong")).status_code == 200
        assert len(client.get("/api/supervision/mreports?month=2026-06", headers=_browser_headers("caowenzhong")).json()["items"]) >= 1

    # 5. 前端角色矩阵与全仓共享分页源码契约
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"
    use_roles_src = (src_root / "app" / "useRoles.js").read_text(encoding="utf-8")
    panel_src = (src_root / "app" / "Panel.jsx").read_text(encoding="utf-8")
    assert "if (isInspector || isAnyAdmin)" not in use_roles_src
    assert "canCreateImport: Boolean(isInspector)" in use_roles_src
    assert "const canManageOrg = Boolean(isInspector || isPlatformAdmin);" in use_roles_src
    assert "effectiveView !== 'admin'" in panel_src
    assert (src_root / "shared" / "Pagination.jsx").is_file()
    for rel in (
        "features/admin/OrgAdminView.jsx",
        "features/admin/DictConfigPanel.jsx",
        "features/ledger/LedgerView.jsx",
        "features/dept/DeptHomeView.jsx",
        "features/todo/TodoView.jsx",
        "features/todo/TodoGroup.jsx",
        "features/mreport/MReportList.jsx",
        "features/ledger/AttentionPanel.jsx",
        "features/ledger/LedgerRevisionDrawer.jsx",
    ):
        txt = (src_root / rel).read_text(encoding="utf-8")
        assert "usePagination" in txt and "<Pagination" in txt, f"{rel} 缺少统一分页接入"
